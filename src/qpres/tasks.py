from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

try:
    from slugify import slugify as _slugify
except ImportError:  # bootstrap installs python-slugify; fallback keeps diagnostics usable
    _slugify = None

from qpres.logs import append_log
from qpres.state import SCHEMA_VERSION, load_state, save_state, state_file
from qpres.util import (
    QPresError,
    find_repo_root,
    relative_display,
    sha256_file,
    task_path,
    text_placeholders,
    utc_now,
    write_json_atomic,
)


def create_task(
    *,
    root: Path,
    title: str,
    slug: str | None,
    kind: str,
    stop_mode: str,
    sessions: int | None,
    minutes: int | None,
) -> tuple[str, Path]:
    title = title.strip()
    if not title:
        raise QPresError("The title/topic is required.")
    if kind not in {"course", "report"}:
        raise QPresError("Task kind must be course or report.")
    if stop_mode not in {"each", "all"}:
        raise QPresError("Stop mode must be each or all.")
    if kind == "course" and (sessions is None or minutes is None):
        raise QPresError("A course requires --sessions and --minutes.")
    if sessions is not None and sessions <= 0:
        raise QPresError("--sessions must be positive.")
    if minutes is not None and minutes <= 0:
        raise QPresError("--minutes must be positive.")

    if slug:
        selected_slug = slug
    elif _slugify is not None:
        selected_slug = _slugify(title, lowercase=True, separator="-", max_length=64)
    else:
        import hashlib
        import unicodedata

        ascii_hint = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
        ascii_hint = re.sub(r"[^a-z0-9]+", "-", ascii_hint).strip("-")[:40]
        digest = hashlib.sha256(title.encode("utf-8")).hexdigest()[:10]
        selected_slug = f"{ascii_hint or 'presentation'}-{digest}"
    if not selected_slug:
        selected_slug = "presentation-task-" + utc_now().replace(":", "").replace("-", "")[:15]
    selected_slug = re.sub(r"[^A-Za-z0-9._-]+", "-", selected_slug).strip("-.")
    task = task_path(root, selected_slug)
    if task.exists():
        raise QPresError(f"Task directory already exists: {task}")

    for directory in [
        task / "state",
        task / "logs",
        task / "downloads" / "originals",
        task / "downloads" / "text",
        task / "downloads" / "metadata",
        task / "downloads" / "tmp",
    ]:
        directory.mkdir(parents=True, exist_ok=True)

    template = (root / "templates" / "TASK.template.md").read_text(encoding="utf-8")
    replacements = {
        "[[TASK_TITLE]]": title,
        "[[TASK_SLUG]]": selected_slug,
        "[[TASK_KIND]]": "课程" if kind == "course" else "单次报告",
        "[[STOP_MODE]]": stop_mode,
        "[[TASK_NAME]]": title,
        "[[SESSION_COUNT_OR_NA]]": str(sessions) if sessions is not None else "不适用",
        "[[MINUTES_OR_NA]]": str(minutes) if minutes is not None else "不适用",
    }
    for old, new in replacements.items():
        template = template.replace(old, new)
    (task / "TASK.md").write_text(template, encoding="utf-8", newline="\n")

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
        "sessions": sessions,
        "minutes": minutes,
        "phase": "task_draft",
        "created_utc": now,
        "updated_utc": now,
        "presented_task_sha256": None,
        "presented_utc": None,
        "confirmed_task_sha256": None,
        "confirmed_utc": None,
        "presentations": [],
    }
    write_json_atomic(state_file(root, selected_slug), state)
    append_log(
        root,
        selected_slug,
        actor="planner",
        kind="decision",
        message="Created task planning directory; worker directories do not yet exist.",
        data={"title": title, "kind": kind, "stop_mode": stop_mode},
    )
    return selected_slug, task


def present_task(root: Path, slug: str) -> dict[str, Any]:
    state = load_state(root, slug)
    if state.get("presentations"):
        raise QPresError(
            "TASK.md is frozen after worker initialization. Restore the confirmed copy after an "
            "accidental edit, or create a new task for a materially revised plan."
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
    digest = sha256_file(task_md)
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
        message=(
            "Presented an exact TASK.md version to the user; waiting for explicit "
            "confirmation."
        ),
        data={"task_sha256": digest, "path": relative_display(task_md, root)},
    )
    return state


def confirm_task(root: Path, slug: str) -> dict[str, Any]:
    state = load_state(root, slug)
    if state.get("phase") != "awaiting_user_confirmation":
        raise QPresError("TASK.md has not been presented for the current confirmation cycle.")
    task_md = task_path(root, slug) / "TASK.md"
    current = sha256_file(task_md)
    if current != state.get("presented_task_sha256"):
        raise QPresError(
            "TASK.md changed after it was presented. Run `qpres task present` again "
            "and obtain new approval."
        )
    presented_snapshot = task_path(root, slug) / "state" / "TASK.presented.md"
    if not presented_snapshot.is_file() or sha256_file(presented_snapshot) != current:
        raise QPresError("The stored presented TASK.md snapshot is missing or does not match.")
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
        message="Recorded explicit user confirmation for the presented TASK.md hash.",
        data={"task_sha256": current},
    )
    return state


def restore_confirmed_task(root: Path, slug: str) -> dict[str, Any]:
    """Restore TASK.md from the exact copy that passed user confirmation."""

    state = load_state(root, slug)
    expected = state.get("confirmed_task_sha256")
    if not expected:
        raise QPresError("No confirmed TASK.md snapshot exists for this task.")
    snapshot_value = state.get("confirmed_task_snapshot")
    snapshot = (
        root / snapshot_value
        if snapshot_value
        else task_path(root, slug) / "state" / "TASK.confirmed.md"
    )
    if not snapshot.is_file() or sha256_file(snapshot) != expected:
        raise QPresError("The stored confirmed TASK.md snapshot is missing or corrupted.")
    task_md = task_path(root, slug) / "TASK.md"
    shutil.copy2(snapshot, task_md)
    if sha256_file(task_md) != expected:
        raise QPresError("Restored TASK.md does not match the confirmed hash.")
    append_log(
        root,
        slug,
        actor="planner",
        kind="decision",
        message="Restored TASK.md from the exact user-confirmed snapshot.",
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
    current = sha256_file(task_md)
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
    current_hash = sha256_file(task / "TASK.md") if (task / "TASK.md").exists() else None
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
    if state.get("phase") != "awaiting_user_continuation":
        raise QPresError("Task is not paused for per-presentation user continuation.")
    state["phase"] = "working"
    save_state(root, slug, state)
    append_log(
        root,
        slug,
        actor="planner",
        kind="decision",
        message="User instructed the workflow to continue after a finalized presentation.",
    )
    return state


def repo() -> Path:
    return find_repo_root()
