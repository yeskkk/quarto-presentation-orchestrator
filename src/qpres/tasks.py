from __future__ import annotations

import re
import shutil
import unicodedata
from pathlib import Path
from typing import Any

try:
    from slugify import slugify as _slugify
except ImportError:  # pragma: no cover
    _slugify = None

from qpres.logs import append_log
from qpres.state import REVIEW_CHANNELS, REVIEW_ROUNDS, SCHEMA_VERSION, load_state, save_state, state_file
from qpres.util import (
    QPresError,
    find_repo_root,
    relative_display,
    task_path,
    task_sha256,
    text_placeholders,
    utc_now,
    write_json_atomic,
)

REASONING_EFFORTS = {"minimal", "low", "medium", "high", "xhigh"}


def _select_slug(title: str, supplied: str | None) -> str:
    if supplied:
        candidate = supplied
    elif _slugify is not None:
        candidate = _slugify(title, lowercase=True, separator="-", max_length=64)
    else:
        ascii_hint = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
        candidate = re.sub(r"[^a-z0-9]+", "-", ascii_hint).strip("-")[:48]
    if not candidate:
        candidate = "presentation-task-" + utc_now().replace(":", "").replace("-", "")[:15]
    candidate = re.sub(r"[^A-Za-z0-9._-]+", "-", candidate).strip("-.")
    if not candidate:
        raise QPresError("Could not derive a filesystem-safe task slug; provide --slug.")
    return candidate


def create_task(
    *,
    root: Path,
    title: str,
    slug: str | None,
    kind: str,
    stop_mode: str,
    pilot_mode: str,
    sessions: int | None,
    minutes: int | None,
    reasoning_effort: str = "medium",
    max_parallel_lesson_authors: int = 4,
    max_active_presentations: int = 1,
) -> tuple[str, Path]:
    title = title.strip()
    if not title:
        raise QPresError("The title/topic is required.")
    if kind not in {"course", "report"}:
        raise QPresError("Task kind must be course or report.")
    if stop_mode not in {"each", "all"}:
        raise QPresError("Stop mode must be each or all.")
    if pilot_mode not in {"pause", "continue"}:
        raise QPresError("Pilot mode must be pause or continue.")
    if reasoning_effort not in REASONING_EFFORTS:
        raise QPresError(f"Unsupported reasoning effort: {reasoning_effort}")
    if kind == "course" and (sessions is None or minutes is None):
        raise QPresError("A course requires --sessions and --minutes.")
    if sessions is not None and sessions <= 0:
        raise QPresError("--sessions must be positive.")
    if minutes is not None and minutes <= 0:
        raise QPresError("--minutes must be positive.")
    if max_parallel_lesson_authors <= 0:
        raise QPresError("--max-parallel-lesson-authors must be positive.")
    if max_active_presentations <= 0:
        raise QPresError("--max-active-presentations must be positive.")

    selected_slug = _select_slug(title, slug)
    task = task_path(root, selected_slug)
    if task.exists():
        raise QPresError(f"Task directory already exists: {task}")

    for directory in [
        task / "state",
        task / "logs" / "actors",
        task / "downloads" / "originals",
        task / "downloads" / "text",
        task / "downloads" / "metadata",
        task / "downloads" / "tmp",
        task / "standards",
    ]:
        directory.mkdir(parents=True, exist_ok=True)

    common = {
        "[[TASK_TITLE]]": title,
        "[[TASK_SLUG]]": selected_slug,
        "[[TASK_KIND]]": "课程" if kind == "course" else "单次报告",
        "[[STOP_MODE]]": stop_mode,
        "[[PILOT_MODE]]": pilot_mode,
        "[[SESSION_COUNT_OR_NA]]": str(sessions) if sessions is not None else "不适用",
        "[[MINUTES_OR_NA]]": str(minutes) if minutes is not None else "不适用",
        "[[REASONING_EFFORT]]": reasoning_effort,
        "[[MAX_PARALLEL_LESSON_AUTHORS]]": str(max_parallel_lesson_authors),
        "[[MAX_ACTIVE_PRESENTATIONS]]": str(max_active_presentations),
    }
    for template_name, destination_name in [
        ("TASK.template.md", "TASK.md"),
        ("EXECUTION-POLICY.template.yaml", "EXECUTION-POLICY.yaml"),
        ("REVIEW-PROFILE.template.yaml", "REVIEW-PROFILE.yaml"),
        ("PRESENTATION-PLAN.template.yaml", "PRESENTATION-PLAN.yaml"),
        ("REVIEW-PROTOCOL.template.md", "standards/REVIEW-PROTOCOL.md"),
        ("CLASSROOM-SELF-CONTAINMENT-STANDARD.template.md", "standards/CLASSROOM-SELF-CONTAINMENT-STANDARD.md"),
        ("ROLE-ASSIGNMENT-WRITING-STANDARD.template.md", "standards/ASSIGNMENT-WRITING-STANDARD.md"),
        ("ROLE-PROMPT-PREAMBLE.template.md", "standards/ROLE-PROMPT-PREAMBLE.md"),
    ]:
        source = root / "templates" / template_name
        if not source.is_file():
            raise QPresError(f"Required template is missing: {source}")
        text = source.read_text(encoding="utf-8")
        for old, new in common.items():
            text = text.replace(old, new)
        destination = task / destination_name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8", newline="\n")

    (task / "downloads" / "INDEX.md").write_text(
        "# Shared reference index\n\n"
        "No sources have been ingested. Use `qpres reference ingest <task-slug> <source>`.\n",
        encoding="utf-8",
        newline="\n",
    )

    now = utc_now()
    state: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "task_slug": selected_slug,
        "title": title,
        "kind": kind,
        "stop_mode": stop_mode,
        "pilot_mode": pilot_mode,
        "pilot_pause_satisfied": pilot_mode == "continue",
        "sessions": sessions,
        "minutes": minutes,
        "phase": "task_draft",
        "created_utc": now,
        "updated_utc": now,
        "presented_task_sha256": None,
        "presented_utc": None,
        "confirmed_task_sha256": None,
        "confirmed_utc": None,
        "global_rules": {
            "review_rounds": list(REVIEW_ROUNDS),
            "review_channels": list(REVIEW_CHANNELS),
            "screenshots_forbidden": True,
            "only_task_md_is_hashed": True,
        },
        "execution_policy": {
            "model": "gpt-5.6-sol",
            "reasoning_effort": reasoning_effort,
            "max_parallel_lesson_authors": max_parallel_lesson_authors,
            "max_active_presentations": max_active_presentations,
            "planner_supervision_interval_seconds": 1200,
        },
        "presentations": [],
        "delivery_count": 0,
    }
    write_json_atomic(state_file(root, selected_slug), state)
    append_log(
        root,
        selected_slug,
        actor="planner",
        kind="decision",
        message="Created task planning directory; no production role directories exist yet.",
        data={
            "title": title,
            "kind": kind,
            "stop_mode": stop_mode,
            "pilot_mode": pilot_mode,
            "reasoning_effort": reasoning_effort,
            "global_review_rounds": list(REVIEW_ROUNDS),
            "screenshots_forbidden": True,
        },
    )
    return selected_slug, task


def present_task(root: Path, slug: str) -> dict[str, Any]:
    state = load_state(root, slug)
    if state.get("presentations"):
        raise QPresError(
            "TASK.md is frozen after workflow initialization. Restore the confirmed copy after "
            "an accidental edit, or create a new task for a materially revised plan."
        )
    task_md = task_path(root, slug) / "TASK.md"
    placeholders = text_placeholders(task_md)
    if placeholders:
        sample = ", ".join(placeholders[:8])
        extra = " ..." if len(placeholders) > 8 else ""
        raise QPresError(f"TASK.md still contains planning placeholders: {sample}{extra}")
    text = task_md.read_text(encoding="utf-8")
    if len(text.strip()) < 1200:
        raise QPresError("TASK.md is too short to contain the required planning detail.")
    digest = task_sha256(task_md)
    presented_snapshot = task_path(root, slug) / "state" / "TASK.presented.md"
    shutil.copy2(task_md, presented_snapshot)
    state["phase"] = "awaiting_user_confirmation"
    state["presented_task_sha256"] = digest
    state["presented_task_snapshot"] = relative_display(presented_snapshot, root)
    state["presented_utc"] = utc_now()
    state["confirmed_task_sha256"] = None
    state["confirmed_utc"] = None
    save_state(root, slug, state)
    append_log(
        root,
        slug,
        actor="planner",
        kind="decision",
        message="Presented the exact top-level TASK.md to the user; waiting for explicit confirmation.",
        data={"task_sha256": digest, "path": relative_display(task_md, root)},
    )
    return state


def confirm_task(root: Path, slug: str) -> dict[str, Any]:
    state = load_state(root, slug)
    if state.get("phase") != "awaiting_user_confirmation":
        raise QPresError("TASK.md has not been presented for the current confirmation cycle.")
    task_md = task_path(root, slug) / "TASK.md"
    current = task_sha256(task_md)
    if current != state.get("presented_task_sha256"):
        raise QPresError(
            "TASK.md changed after it was presented. Run `qpres task present` again and obtain new approval."
        )
    confirmed_snapshot = task_path(root, slug) / "state" / "TASK.confirmed.md"
    shutil.copy2(task_md, confirmed_snapshot)
    state["confirmed_task_sha256"] = current
    state["confirmed_task_snapshot"] = relative_display(confirmed_snapshot, root)
    state["confirmed_utc"] = utc_now()
    state["phase"] = "confirmed"
    save_state(root, slug, state)
    append_log(
        root,
        slug,
        actor="planner",
        kind="decision",
        message="Recorded explicit user confirmation for the presented top-level TASK.md.",
        data={"task_sha256": current},
    )
    return state


def restore_confirmed_task(root: Path, slug: str) -> dict[str, Any]:
    state = load_state(root, slug)
    expected = state.get("confirmed_task_sha256")
    if not expected:
        raise QPresError("No confirmed TASK.md snapshot exists for this task.")
    snapshot = task_path(root, slug) / "state" / "TASK.confirmed.md"
    if not snapshot.is_file():
        raise QPresError("The stored confirmed TASK.md snapshot is missing.")
    task_md = task_path(root, slug) / "TASK.md"
    shutil.copy2(snapshot, task_md)
    if task_sha256(task_md) != expected:
        raise QPresError("Restored TASK.md does not match the confirmed top-level task document.")
    append_log(
        root,
        slug,
        actor="planner",
        kind="decision",
        message="Restored TASK.md from the user-confirmed snapshot.",
        data={"task_sha256": expected},
    )
    return task_status(root, slug)


def gate_status(root: Path, slug: str) -> tuple[bool, str, dict[str, Any]]:
    state = load_state(root, slug)
    task_md = task_path(root, slug) / "TASK.md"
    if not task_md.exists():
        return False, "TASK.md is missing.", state
    confirmed = state.get("confirmed_task_sha256")
    if not confirmed:
        return False, "No confirmed TASK.md hash exists.", state
    current = task_sha256(task_md)
    if current != confirmed:
        return False, "TASK.md differs from the confirmed version; confirmation is invalid.", state
    return True, "Confirmation gate passed.", state


def require_gate(root: Path, slug: str) -> dict[str, Any]:
    ok, message, state = gate_status(root, slug)
    if not ok:
        raise QPresError(message)
    return state


def task_status(root: Path, slug: str) -> dict[str, Any]:
    ok, gate_message, state = gate_status(root, slug)
    task = task_path(root, slug)
    current_hash = task_sha256(task / "TASK.md") if (task / "TASK.md").exists() else None
    return {
        **state,
        "task_path": relative_display(task, root),
        "task_md_current_sha256": current_hash,
        "gate_ok": ok,
        "gate_message": gate_message,
    }


def list_tasks(root: Path) -> list[dict[str, Any]]:
    tasks_root = root / "tasks"
    result: list[dict[str, Any]] = []
    if not tasks_root.exists():
        return result
    for path in sorted(tasks_root.iterdir()):
        if not path.is_dir() or not (path / "state" / "task.json").exists():
            continue
        try:
            result.append(task_status(root, path.name))
        except QPresError as exc:
            result.append({"task_slug": path.name, "phase": "invalid", "error": str(exc)})
    return result


def continue_task(root: Path, slug: str) -> dict[str, Any]:
    state = require_gate(root, slug)
    if state.get("phase") not in {"awaiting_first_delivery_feedback", "awaiting_user_continuation"}:
        raise QPresError("Task is not paused for user continuation.")
    if state.get("phase") == "awaiting_first_delivery_feedback":
        state["pilot_pause_satisfied"] = True
    state["phase"] = "working"
    save_state(root, slug, state)
    from qpres.workflow import activate_available_presentations

    state = activate_available_presentations(root, slug)
    append_log(
        root,
        slug,
        actor="planner",
        kind="decision",
        message="User instructed the workflow to continue after a delivered presentation.",
    )
    return state


def repo() -> Path:
    return find_repo_root()
