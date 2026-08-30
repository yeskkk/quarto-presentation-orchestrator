from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from qpres.logs import append_log
from qpres.state import REVIEW_CHANNELS, get_lesson, get_presentation, load_state, save_state
from qpres.tasks import require_gate
from qpres.util import (
    QPresError,
    read_yaml,
    relative_display,
    safe_component,
    task_path,
    text_placeholders,
    utc_now,
    write_json_atomic,
    write_yaml_atomic,
)

ID_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,31}")
REQUIRED_AUTHOR_EVIDENCE = (
    "PEDAGOGY-MAP.md",
    "EXAMPLE-MAP.md",
    "TERMINOLOGY.md",
    "SEMANTIC-OBJECTS.yaml",
    "ASSET-INVENTORY.yaml",
)


def presentation_root(root: Path, slug: str, presentation_id: str) -> Path:
    safe_component(presentation_id, label="presentation ID")
    return task_path(root, slug) / "work" / "presentations" / presentation_id


def integration_paths(root: Path, slug: str, presentation_id: str) -> tuple[Path, Path]:
    base = presentation_root(root, slug, presentation_id) / "integration"
    return base / "source", base / "build"


def release_paths(root: Path, slug: str, presentation_id: str) -> tuple[Path, Path]:
    base = presentation_root(root, slug, presentation_id) / "release" / "approved"
    return base / "source", base / "build"


def _fill(text: str, values: dict[str, str]) -> str:
    for old, new in values.items():
        text = text.replace(old, new)
    return text


def _read_template(root: Path, name: str) -> str:
    path = root / "templates" / name
    if not path.is_file():
        raise QPresError(f"Required template is missing: {path}")
    return path.read_text(encoding="utf-8")


def _validate_plan(path: Path) -> list[dict[str, Any]]:
    if text_placeholders(path):
        raise QPresError(f"Presentation plan still contains placeholders: {text_placeholders(path)[:8]}")
    data = read_yaml(path)
    if not isinstance(data, dict) or not isinstance(data.get("presentations"), list):
        raise QPresError("PRESENTATION-PLAN.yaml must contain a presentations list.")
    result: list[dict[str, Any]] = []
    seen_presentations: set[str] = set()
    seen_lessons_global: set[tuple[str, str]] = set()
    for raw in data["presentations"]:
        if not isinstance(raw, dict):
            raise QPresError("Every presentation plan item must be a mapping.")
        pid = str(raw.get("id", "")).strip()
        title = str(raw.get("title", "")).strip()
        lessons = raw.get("lessons")
        if not ID_RE.fullmatch(pid) or not title:
            raise QPresError(f"Invalid presentation plan item: {raw!r}")
        if pid in seen_presentations:
            raise QPresError(f"Duplicate presentation ID: {pid}")
        if not isinstance(lessons, list) or not lessons:
            raise QPresError(f"Presentation {pid} must have at least one lesson/section unit.")
        seen_presentations.add(pid)
        parsed_lessons: list[dict[str, str]] = []
        for lesson in lessons:
            if not isinstance(lesson, dict):
                raise QPresError(f"Lesson in {pid} must be a mapping.")
            lid = str(lesson.get("id", "")).strip()
            lesson_title = str(lesson.get("title", "")).strip()
            if not ID_RE.fullmatch(lid) or not lesson_title:
                raise QPresError(f"Invalid lesson in {pid}: {lesson!r}")
            if (pid, lid) in seen_lessons_global:
                raise QPresError(f"Duplicate lesson ID {pid}/{lid}.")
            seen_lessons_global.add((pid, lid))
            parsed_lessons.append({"id": lid, "title": lesson_title})
        result.append({"id": pid, "title": title, "lessons": parsed_lessons})
    if not result:
        raise QPresError("The presentation plan is empty.")
    return result


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def initialize_workflow(root: Path, slug: str, *, plan_path: Path | None = None) -> dict[str, Any]:
    state = require_gate(root, slug)
    if state.get("phase") != "confirmed":
        raise QPresError(f"Expected confirmed phase, got {state.get('phase')!r}.")
    if state.get("presentations"):
        raise QPresError("The task workflow has already been initialized.")
    task = task_path(root, slug)
    plan = (plan_path or (task / "PRESENTATION-PLAN.yaml")).resolve()
    if plan.parent != task.resolve():
        raise QPresError("The presentation plan must be the task-level PRESENTATION-PLAN.yaml.")
    presentations_plan = _validate_plan(plan)

    templates = {
        "author": _read_template(root, "TASK-author.template.md"),
        "integrator": _read_template(root, "TASK-integrator.template.md"),
        "specialist": _read_template(root, "TASK-specialist-reviewer.template.md"),
        "coordinator": _read_template(root, "TASK-review-coordinator.template.md"),
        "release": _read_template(root, "TASK-release-coordinator.template.md"),
        "lesson_qmd": _read_template(root, "lesson-section.qmd"),
        "presentation_qmd": _read_template(root, "presentation.qmd"),
        "theme": _read_template(root, "theme.scss"),
    }

    max_active = int(state["execution_policy"]["max_active_presentations"])
    initial_active = 1 if state.get("pilot_mode") == "pause" else max_active
    state_presentations: list[dict[str, Any]] = []

    for index, plan_item in enumerate(presentations_plan):
        pid = plan_item["id"]
        title = plan_item["title"]
        base = presentation_root(root, slug, pid)
        active = index < initial_active
        common = {
            "[[TASK_SLUG]]": slug,
            "[[TASK_MD_PATH]]": relative_display(task / "TASK.md", root),
            "[[TASK_STANDARDS_PATH]]": relative_display(task / "standards", root),
            "[[DOWNLOADS_PATH]]": relative_display(task / "downloads", root),
            "[[PRESENTATION_ID]]": pid,
            "[[PRESENTATION_TITLE]]": title,
            "[[PRESENTATION_ROOT]]": relative_display(base, root),
        }

        # Lesson authors: one independently assigned worker per class meeting or report section.
        lessons_state: list[dict[str, Any]] = []
        for lesson in plan_item["lessons"]:
            lid = lesson["id"]
            lesson_title = lesson["title"]
            lesson_root = base / "authors" / "lessons" / lid
            values = {
                **common,
                "[[LESSON_ID]]": lid,
                "[[LESSON_TITLE]]": lesson_title,
                "[[LESSON_ROOT]]": relative_display(lesson_root, root),
                "[[LESSON_SOURCE_PATH]]": relative_display(lesson_root / "source", root),
            }
            _write_text(lesson_root / "TASK-author.md", _fill(templates["author"], values))
            _write_text(
                lesson_root / "source" / "lesson.qmd",
                _fill(templates["lesson_qmd"], values),
            )
            for evidence in REQUIRED_AUTHOR_EVIDENCE:
                template_name = {
                    "PEDAGOGY-MAP.md": "PEDAGOGY-MAP.template.md",
                    "EXAMPLE-MAP.md": "EXAMPLE-MAP.template.md",
                    "TERMINOLOGY.md": "TERMINOLOGY.template.md",
                    "SEMANTIC-OBJECTS.yaml": "SEMANTIC-OBJECTS.template.yaml",
                    "ASSET-INVENTORY.yaml": "ASSET-INVENTORY.template.yaml",
                }[evidence]
                _write_text(lesson_root / evidence, _fill(_read_template(root, template_name), values))
            write_json_atomic(
                lesson_root / "CHECKPOINT.json",
                {
                    "schema_version": 1,
                    "presentation_id": pid,
                    "lesson_id": lid,
                    "role": "lesson-author",
                    "status": "not_started",
                    "last_completed_step": None,
                    "next_action": "Read TASK-author.md and the task standards.",
                    "updated_utc": utc_now(),
                },
            )
            lessons_state.append(
                {
                    "id": lid,
                    "title": lesson_title,
                    "status": "assigned" if active else "pending",
                    "completed_utc": None,
                }
            )

        integration = base / "integration"
        values = {
            **common,
            "[[INTEGRATION_ROOT]]": relative_display(integration, root),
            "[[INTEGRATION_SOURCE_PATH]]": relative_display(integration / "source", root),
            "[[LESSON_AUTHORS_PATH]]": relative_display(base / "authors" / "lessons", root),
        }
        _write_text(integration / "TASK-integrator.md", _fill(templates["integrator"], values))
        _write_text(
            integration / "source" / "presentation.qmd",
            _fill(templates["presentation_qmd"], values),
        )
        _write_text(integration / "source" / "theme.scss", templates["theme"])
        (integration / "source" / "sections").mkdir(parents=True, exist_ok=True)
        (integration / "build").mkdir(parents=True, exist_ok=True)
        for name in (
            "DECK-MANIFEST.yaml",
            "SELF-CHECK.md",
            "FEEDBACK-RESPONSE.md",
            "CHANGED-SECTIONS.md",
            "RELEASE-RETROSPECTIVE.md",
        ):
            template_name = {
                "DECK-MANIFEST.yaml": "DECK-MANIFEST.template.yaml",
                "SELF-CHECK.md": "SELF-CHECK.template.md",
                "FEEDBACK-RESPONSE.md": "FEEDBACK-RESPONSE.template.md",
                "CHANGED-SECTIONS.md": "CHANGED-SECTIONS.template.md",
                "RELEASE-RETROSPECTIVE.md": "RELEASE-RETROSPECTIVE.template.md",
            }[name]
            _write_text(integration / name, _fill(_read_template(root, template_name), values))
        write_json_atomic(
            integration / "CHECKPOINT.json",
            {
                "schema_version": 1,
                "presentation_id": pid,
                "role": "deck-integrator",
                "status": "waiting_for_lessons",
                "last_completed_step": None,
                "next_action": "Wait for all lesson-author units, then assemble the canonical deck.",
                "updated_utc": utc_now(),
            },
        )

        reviews = base / "reviews"
        coord_values = {
            **common,
            "[[REVIEWS_ROOT]]": relative_display(reviews, root),
            "[[INTEGRATION_ROOT]]": relative_display(integration, root),
        }
        _write_text(
            reviews / "coordinator" / "TASK-review-coordinator.md",
            _fill(templates["coordinator"], coord_values),
        )
        write_json_atomic(
            reviews / "coordinator" / "CHECKPOINT.json",
            {
                "schema_version": 1,
                "presentation_id": pid,
                "role": "review-coordinator",
                "status": "waiting_for_authoring",
                "last_completed_step": None,
                "next_action": "Supervise active lesson authors and wait for integration readiness.",
                "updated_utc": utc_now(),
            },
        )
        for channel in REVIEW_CHANNELS:
            channel_values = {
                **coord_values,
                "[[REVIEW_CHANNEL]]": channel,
                "[[REVIEW_CHANNEL_GUIDE]]": relative_display(
                    root
                    / ".agents"
                    / "skills"
                    / "presentation-specialist-review"
                    / "references"
                    / f"{channel}.md",
                    root,
                ),
            }
            specialist_root = reviews / "specialists" / channel
            _write_text(
                specialist_root / "TASK-specialist-reviewer.md",
                _fill(templates["specialist"], channel_values),
            )
            write_json_atomic(
                specialist_root / "CHECKPOINT.json",
                {
                    "schema_version": 1,
                    "presentation_id": pid,
                    "role": "specialist-reviewer",
                    "channel": channel,
                    "status": "waiting_for_request",
                    "last_completed_step": None,
                    "next_action": "Wait for the review coordinator to assign a numbered read-only request bundle.",
                    "updated_utc": utc_now(),
                },
            )
        write_yaml_atomic(reviews / "finding-registry.yaml", {"schema_version": 1, "findings": []})
        (reviews / "rounds").mkdir(parents=True, exist_ok=True)

        release = base / "release"
        release_values = {
            **common,
            "[[RELEASE_ROOT]]": relative_display(release, root),
            "[[REVIEWS_ROOT]]": relative_display(reviews, root),
            "[[INTEGRATION_ROOT]]": relative_display(integration, root),
        }
        _write_text(
            release / "TASK-release-coordinator.md",
            _fill(templates["release"], release_values),
        )
        write_json_atomic(
            release / "CHECKPOINT.json",
            {
                "schema_version": 1,
                "presentation_id": pid,
                "role": "release-coordinator",
                "status": "waiting_for_terminal_request",
                "last_completed_step": None,
                "next_action": "Wait for all three review rounds and the terminal author revision.",
                "updated_utc": utc_now(),
            },
        )
        (release / "approved" / "source").mkdir(parents=True, exist_ok=True)
        (release / "approved" / "build").mkdir(parents=True, exist_ok=True)
        (task / "deliverables" / pid).mkdir(parents=True, exist_ok=True)

        state_presentations.append(
            {
                "id": pid,
                "title": title,
                "status": "lesson_authoring" if active else "planned",
                "active": active,
                "lessons": lessons_state,
                "review": {
                    "request_counter": 0,
                    "current_request": None,
                    "completed_rounds": [],
                    "round_requests": {},
                    "terminal_request": None,
                },
                "finalized_utc": None,
                "artifacts": {},
            }
        )

    state["presentations"] = state_presentations
    state["phase"] = "working"
    state["workflow_initialized_utc"] = utc_now()
    save_state(root, slug, state)
    append_log(
        root,
        slug,
        actor="planner",
        kind="decision",
        message=(
            "Initialized role-based workflow with parallel lesson-author units, a deck integrator, "
            "five specialist review channels, a review coordinator, and a release coordinator."
        ),
        data={
            "presentations": [item["id"] for item in state_presentations],
            "initial_active": [item["id"] for item in state_presentations if item["active"]],
        },
    )
    return state


def activate_available_presentations(root: Path, slug: str) -> dict[str, Any]:
    state = load_state(root, slug)
    if state.get("phase") != "working":
        return state
    max_active = int(state["execution_policy"]["max_active_presentations"])
    active = [p for p in state.get("presentations", []) if p.get("active") and p.get("status") != "finalized"]
    capacity = max(0, max_active - len(active))
    for presentation in state.get("presentations", []):
        if capacity <= 0:
            break
        if presentation.get("status") != "planned":
            continue
        presentation["active"] = True
        presentation["status"] = "lesson_authoring"
        for lesson in presentation.get("lessons", []):
            if lesson.get("status") == "pending":
                lesson["status"] = "assigned"
        capacity -= 1
        append_log(
            root,
            slug,
            actor="planner",
            kind="decision",
            presentation_id=presentation["id"],
            message="Activated presentation and its parallel lesson-author assignments.",
        )
    save_state(root, slug, state)
    return state


def assignment_path(
    root: Path,
    slug: str,
    role: str,
    presentation_id: str,
    *,
    lesson_id: str | None = None,
    channel: str | None = None,
) -> Path:
    base = presentation_root(root, slug, presentation_id)
    if role == "lesson-author":
        if not lesson_id:
            raise QPresError("lesson-author assignment requires --lesson.")
        return base / "authors" / "lessons" / safe_component(lesson_id, label="lesson ID") / "TASK-author.md"
    if role == "deck-integrator":
        return base / "integration" / "TASK-integrator.md"
    if role == "specialist-reviewer":
        if channel not in REVIEW_CHANNELS:
            raise QPresError(f"Reviewer channel must be one of {REVIEW_CHANNELS}.")
        return base / "reviews" / "specialists" / str(channel) / "TASK-specialist-reviewer.md"
    if role == "review-coordinator":
        return base / "reviews" / "coordinator" / "TASK-review-coordinator.md"
    if role == "release-coordinator":
        return base / "release" / "TASK-release-coordinator.md"
    raise QPresError(f"Unknown role: {role}")


def check_assignment(
    root: Path,
    slug: str,
    role: str,
    presentation_id: str,
    *,
    lesson_id: str | None = None,
    channel: str | None = None,
) -> dict[str, Any]:
    path = assignment_path(
        root,
        slug,
        role,
        presentation_id,
        lesson_id=lesson_id,
        channel=channel,
    )
    if not path.is_file():
        raise QPresError(f"Assignment file is missing: {path}")
    placeholders = text_placeholders(path)
    return {"path": relative_display(path, root), "ready": not placeholders, "placeholders": placeholders}


def complete_lesson(
    root: Path,
    slug: str,
    presentation_id: str,
    lesson_id: str,
    *,
    summary: str,
) -> dict[str, Any]:
    require_gate(root, slug)
    state = load_state(root, slug)
    presentation = get_presentation(state, presentation_id)
    if not presentation.get("active"):
        raise QPresError("This presentation is not active.")
    lesson = get_lesson(presentation, lesson_id)
    if lesson.get("status") not in {"assigned", "revising"}:
        raise QPresError(f"Lesson status {lesson.get('status')!r} cannot be completed.")
    assignment = check_assignment(root, slug, "lesson-author", presentation_id, lesson_id=lesson_id)
    if not assignment["ready"]:
        raise QPresError(f"Lesson assignment contains placeholders: {assignment['placeholders'][:8]}")
    lesson_root = presentation_root(root, slug, presentation_id) / "authors" / "lessons" / lesson_id
    source = lesson_root / "source" / "lesson.qmd"
    if not source.is_file() or len(source.read_text(encoding="utf-8").strip()) < 300:
        raise QPresError("Lesson source is missing or too short to represent completed work.")
    incomplete: dict[str, list[str]] = {}
    for name in REQUIRED_AUTHOR_EVIDENCE:
        path = lesson_root / name
        if not path.is_file():
            incomplete[name] = ["missing"]
        else:
            placeholders = text_placeholders(path)
            if placeholders:
                incomplete[name] = placeholders[:8]
    if incomplete:
        raise QPresError(f"Lesson evidence is incomplete: {incomplete}")
    lesson["status"] = "completed"
    lesson["completed_utc"] = utc_now()
    lesson["summary"] = summary.strip()
    if all(item.get("status") == "completed" for item in presentation.get("lessons", [])):
        presentation["status"] = "integration_ready"
    save_state(root, slug, state)
    append_log(
        root,
        slug,
        actor=f"lesson-author:{presentation_id}:{lesson_id}",
        kind="progress",
        presentation_id=presentation_id,
        unit_id=lesson_id,
        message="Completed structured lesson unit for deck integration.",
        data={"summary": summary.strip(), "presentation_status": presentation["status"]},
    )
    return presentation


def save_checkpoint(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    role: str,
    status: str,
    last_completed_step: str,
    next_action: str,
    lesson_id: str | None = None,
    channel: str | None = None,
) -> dict[str, Any]:
    require_gate(root, slug)
    base = presentation_root(root, slug, presentation_id)
    if role == "lesson-author":
        if not lesson_id:
            raise QPresError("lesson-author checkpoint requires --lesson.")
        path = base / "authors" / "lessons" / lesson_id / "CHECKPOINT.json"
        actor = f"lesson-author:{presentation_id}:{lesson_id}"
    elif role == "deck-integrator":
        path = base / "integration" / "CHECKPOINT.json"
        actor = f"deck-integrator:{presentation_id}"
    elif role == "review-coordinator":
        path = base / "reviews" / "coordinator" / "CHECKPOINT.json"
        actor = f"review-coordinator:{presentation_id}"
    elif role == "specialist-reviewer":
        if channel not in REVIEW_CHANNELS:
            raise QPresError(f"specialist-reviewer checkpoint requires --channel in {REVIEW_CHANNELS}.")
        path = base / "reviews" / "specialists" / str(channel) / "CHECKPOINT.json"
        actor = f"specialist-reviewer:{presentation_id}:{channel}"
    elif role == "release-coordinator":
        path = base / "release" / "CHECKPOINT.json"
        actor = f"release-coordinator:{presentation_id}"
    else:
        raise QPresError(
            "Checkpoint role must be lesson-author, deck-integrator, specialist-reviewer, "
            "review-coordinator, or release-coordinator."
        )
    record = {
        "schema_version": 1,
        "presentation_id": presentation_id,
        "lesson_id": lesson_id,
        "channel": channel,
        "role": role,
        "status": status,
        "last_completed_step": last_completed_step,
        "next_action": next_action,
        "updated_utc": utc_now(),
    }
    write_json_atomic(path, record)
    append_log(
        root,
        slug,
        actor=actor,
        kind="checkpoint",
        presentation_id=presentation_id,
        unit_id=lesson_id,
        channel=channel,
        message=f"Saved durable checkpoint: {status}.",
        data={"checkpoint": relative_display(path, root), "next_action": next_action},
    )
    return record
