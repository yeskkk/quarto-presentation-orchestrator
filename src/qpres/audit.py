from __future__ import annotations

from pathlib import Path
from typing import Any

from qpres.rendering import _check_html, _check_pdf
from qpres.state import REVIEW_CHANNELS, REVIEW_ROUNDS, load_state
from qpres.tasks import REASONING_EFFORTS, gate_status
from qpres.util import QPresError, read_json, read_yaml, task_path
from qpres.workflow import assignment_path, presentation_root

PLANNER_SUPERVISION_SECONDS = 1200
EXPECTED_MODEL = "gpt-5.6-sol"
EXPECTED_TERMINAL_SCOPE = (
    "all_findings_still_unresolved_after_any_of_the_three_rounds_"
    "and_mechanical_release_only"
)


def _issue(issues: list[dict[str, str]], severity: str, area: str, message: str) -> None:
    issues.append({"severity": severity, "area": area, "message": message})


def _checkpoint(
    issues: list[dict[str, str]],
    *,
    path: Path,
    area: str,
    role: str,
    presentation_id: str,
    lesson_id: str | None = None,
    channel: str | None = None,
) -> None:
    if not path.is_file():
        _issue(issues, "error", area, f"Missing checkpoint: {path.name}")
        return
    try:
        data = read_json(path)
    except QPresError as exc:
        _issue(issues, "error", area, str(exc))
        return
    expected = {
        "role": role,
        "presentation_id": presentation_id,
    }
    if lesson_id is not None:
        expected["lesson_id"] = lesson_id
    if channel is not None:
        expected["channel"] = channel
    for field, value in expected.items():
        if data.get(field) != value:
            _issue(
                issues,
                "error",
                area,
                f"Checkpoint field {field!r} is {data.get(field)!r}; expected {value!r}.",
            )
    for field in ("status", "next_action", "updated_utc"):
        if not str(data.get(field, "")).strip():
            _issue(issues, "error", area, f"Checkpoint is missing non-empty {field!r}.")


def _validate_task_policies(
    task: Path,
    state: dict[str, Any],
    issues: list[dict[str, str]],
) -> None:
    try:
        execution = read_yaml(task / "EXECUTION-POLICY.yaml")
    except QPresError as exc:
        _issue(issues, "error", "execution_policy", str(exc))
        execution = None
    if not isinstance(execution, dict):
        _issue(issues, "error", "execution_policy", "Execution policy must be a YAML mapping.")
    else:
        state_policy = state.get("execution_policy", {})
        effort = execution.get("reasoning_effort")
        if effort not in REASONING_EFFORTS:
            _issue(issues, "error", "execution_policy", f"Invalid reasoning effort: {effort!r}.")
        if effort != state_policy.get("reasoning_effort"):
            _issue(
                issues,
                "error",
                "execution_policy",
                "Execution-policy reasoning effort differs from the task state.",
            )
        if execution.get("model") != state_policy.get("model", EXPECTED_MODEL):
            _issue(issues, "error", "execution_policy", "Execution-policy model differs from task state.")
        production = execution.get("production", {})
        expected_production = {
            "pilot_mode": state.get("pilot_mode"),
            "stop_mode": state.get("stop_mode"),
            "max_parallel_lesson_authors": state_policy.get("max_parallel_lesson_authors"),
            "max_active_presentations": state_policy.get("max_active_presentations"),
            "lesson_parallelism": True,
        }
        for field, expected in expected_production.items():
            if production.get(field) != expected:
                _issue(
                    issues,
                    "error",
                    "execution_policy",
                    f"Production field {field!r} is {production.get(field)!r}; expected {expected!r}.",
                )
        supervision = execution.get("supervision", {})
        if supervision.get("planner_wait_seconds") != PLANNER_SUPERVISION_SECONDS:
            _issue(
                issues,
                "error",
                "supervision_policy",
                "Planner supervision must wait 1200 seconds unless a presentation is delivered.",
            )
        if supervision.get("early_trigger") != "presentation_delivered":
            _issue(
                issues,
                "error",
                "supervision_policy",
                "The early planner trigger must be presentation_delivered.",
            )
        if supervision.get("detailed_supervisor") != "review-coordinator":
            _issue(
                issues,
                "error",
                "supervision_policy",
                "Detailed supervision must belong to review-coordinator.",
            )
        artifact_policy = execution.get("artifact_policy", {})
        if artifact_policy.get("screenshots_forbidden") is not True:
            _issue(issues, "error", "artifact_policy", "Execution policy permits screenshots.")
        if artifact_policy.get("model_vision_for_slides_forbidden") is not True:
            _issue(issues, "error", "artifact_policy", "Execution policy permits slide model vision.")
        integrity = execution.get("integrity", {})
        if integrity.get("only_top_level_task_md_uses_hash") is not True:
            _issue(issues, "error", "integrity_policy", "Execution policy permits non-TASK hashes.")

    try:
        review = read_yaml(task / "REVIEW-PROFILE.yaml")
    except QPresError as exc:
        _issue(issues, "error", "review_policy", str(exc))
        review = None
    if not isinstance(review, dict):
        _issue(issues, "error", "review_policy", "Review profile must be a YAML mapping.")
        return
    if review.get("hard_rule") != "exactly_three_substantive_rounds":
        _issue(issues, "error", "review_policy", "Review profile has lost the global hard rule.")
    rounds = review.get("rounds")
    if not isinstance(rounds, list) or [item.get("id") for item in rounds if isinstance(item, dict)] != list(
        REVIEW_ROUNDS
    ):
        _issue(issues, "error", "review_policy", "Review profile does not contain the exact three rounds.")
    else:
        for item in rounds:
            if item.get("channels") != list(REVIEW_CHANNELS):
                _issue(
                    issues,
                    "error",
                    "review_policy",
                    f"Round {item.get('id')!r} does not require the exact five channels.",
                )
        if rounds[0].get("new_findings_allowed") is not True:
            _issue(issues, "error", "review_policy", "Initial review must allow new findings.")
        if rounds[1].get("new_findings_allowed") is not False:
            _issue(issues, "error", "review_policy", "Incremental review must forbid new findings.")
        if rounds[2].get("new_findings_allowed") is not True:
            _issue(issues, "error", "review_policy", "Final review must allow new findings.")
    terminal_revision = review.get("terminal_revision", {})
    if terminal_revision.get("fourth_substantive_review_forbidden") is not True:
        _issue(issues, "error", "review_policy", "A fourth substantive review is not forbidden.")
    terminal_closure = review.get("terminal_closure", {})
    if terminal_closure.get("scope") != EXPECTED_TERMINAL_SCOPE:
        _issue(
            issues,
            "error",
            "review_policy",
            "Terminal closure must cover every finding still unresolved after any of the three rounds.",
        )
    artifact_review = review.get("artifact_review", {})
    if artifact_review.get("screenshots_forbidden") is not True:
        _issue(issues, "error", "artifact_policy", "Review profile permits screenshots.")


def audit_task(root: Path, slug: str) -> dict[str, Any]:
    ok_gate, gate_message, state = gate_status(root, slug)
    issues: list[dict[str, str]] = []
    if not ok_gate:
        _issue(issues, "error", "task_gate", gate_message)
    rules = state.get("global_rules", {})
    if rules.get("review_rounds") != list(REVIEW_ROUNDS):
        _issue(issues, "error", "review_policy", "The global three-round review rule has drifted.")
    if rules.get("review_channels") != list(REVIEW_CHANNELS):
        _issue(issues, "error", "review_policy", "The five required review channels have drifted.")
    if rules.get("screenshots_forbidden") is not True:
        _issue(issues, "error", "artifact_policy", "The global no-screenshot rule is not enabled.")
    if rules.get("only_task_md_is_hashed") is not True:
        _issue(issues, "error", "integrity_policy", "Only top-level TASK.md may be hashed.")

    task = task_path(root, slug)
    for required in (
        "TASK.md",
        "EXECUTION-POLICY.yaml",
        "REVIEW-PROFILE.yaml",
        "PRESENTATION-PLAN.yaml",
        "standards/REVIEW-PROTOCOL.md",
    ):
        if not (task / required).is_file():
            _issue(issues, "error", "task_structure", f"Missing required task file: {required}")
    _validate_task_policies(task, state, issues)

    for presentation in state.get("presentations", []):
        pid = str(presentation.get("id"))
        status = str(presentation.get("status"))
        base = presentation_root(root, slug, pid)
        for role, kwargs in (
            ("deck-integrator", {}),
            ("review-coordinator", {}),
            ("release-coordinator", {}),
        ):
            try:
                path = assignment_path(root, slug, role, pid, **kwargs)
                if not path.is_file():
                    _issue(issues, "error", f"{pid}:assignment", f"Missing {role} assignment.")
            except QPresError as exc:
                _issue(issues, "error", f"{pid}:assignment", str(exc))
        for lesson in presentation.get("lessons", []):
            lesson_id = str(lesson.get("id"))
            try:
                path = assignment_path(root, slug, "lesson-author", pid, lesson_id=lesson_id)
                if not path.is_file():
                    _issue(issues, "error", f"{pid}:lesson", f"Missing assignment {path}.")
            except QPresError as exc:
                _issue(issues, "error", f"{pid}:lesson", str(exc))
            _checkpoint(
                issues,
                path=base / "authors" / "lessons" / lesson_id / "CHECKPOINT.json",
                area=f"{pid}:checkpoint:lesson:{lesson_id}",
                role="lesson-author",
                presentation_id=pid,
                lesson_id=lesson_id,
            )
        for channel in REVIEW_CHANNELS:
            try:
                path = assignment_path(root, slug, "specialist-reviewer", pid, channel=channel)
                if not path.is_file():
                    _issue(issues, "error", f"{pid}:review", f"Missing {channel} assignment.")
            except QPresError as exc:
                _issue(issues, "error", f"{pid}:review", str(exc))
            _checkpoint(
                issues,
                path=base / "reviews" / "specialists" / channel / "CHECKPOINT.json",
                area=f"{pid}:checkpoint:specialist:{channel}",
                role="specialist-reviewer",
                presentation_id=pid,
                channel=channel,
            )
        _checkpoint(
            issues,
            path=base / "integration" / "CHECKPOINT.json",
            area=f"{pid}:checkpoint:integrator",
            role="deck-integrator",
            presentation_id=pid,
        )
        _checkpoint(
            issues,
            path=base / "reviews" / "coordinator" / "CHECKPOINT.json",
            area=f"{pid}:checkpoint:review-coordinator",
            role="review-coordinator",
            presentation_id=pid,
        )
        _checkpoint(
            issues,
            path=base / "release" / "CHECKPOINT.json",
            area=f"{pid}:checkpoint:release-coordinator",
            role="release-coordinator",
            presentation_id=pid,
        )

        completed = presentation.get("review", {}).get("completed_rounds", [])
        if completed != list(REVIEW_ROUNDS)[: len(completed)]:
            _issue(issues, "error", f"{pid}:review", "Review rounds are not in fixed order.")
        if status in {"release_approved", "finalized"} and completed != list(REVIEW_ROUNDS):
            _issue(issues, "error", f"{pid}:review", "Release exists before all three rounds completed.")

        if status == "finalized":
            deliverable = task / "deliverables" / pid
            release_path = deliverable / "release.json"
            if not release_path.is_file():
                _issue(issues, "error", f"{pid}:release", "release.json is missing.")
                continue
            release = read_json(release_path)
            if release.get("review_rounds") != list(REVIEW_ROUNDS):
                _issue(issues, "error", f"{pid}:release", "Release does not record all three rounds.")
            if release.get("screenshots_used") is not False:
                _issue(issues, "error", f"{pid}:release", "Release does not record no-screenshot compliance.")
            inspection_path = root / str(release.get("inspection_report", ""))
            if not inspection_path.is_file():
                _issue(issues, "error", f"{pid}:inspection", "Release inspection report is missing.")
            else:
                inspection = read_json(inspection_path)
                if not inspection.get("ok") or inspection.get("screenshots_used") is not False:
                    _issue(issues, "error", f"{pid}:inspection", "Release inspection failed or used screenshots.")
            html = root / str(release.get("html", ""))
            pdf = root / str(release.get("pdf", ""))
            if not html.is_file() or not _check_html(html)["ok"]:
                _issue(issues, "error", f"{pid}:html", "Released HTML is missing or invalid.")
            if not pdf.is_file() or not _check_pdf(pdf)["ok"]:
                _issue(issues, "error", f"{pid}:pdf", "Released PDF is missing or invalid.")

        # A task may contain images as legitimate teaching assets, but it must not contain
        # directories dedicated to slide screenshots or rasterized review contact sheets.
        prohibited_names = {"screenshots", "slide-screenshots", "contact-sheets", "pdf-raster"}
        for path in base.rglob("*") if base.exists() else []:
            if path.is_dir() and path.name.lower() in prohibited_names:
                _issue(
                    issues,
                    "error",
                    f"{pid}:artifact_policy",
                    f"Prohibited screenshot/raster review directory exists: {path.relative_to(root)}",
                )

    return {
        "task_slug": slug,
        "phase": state.get("phase"),
        "ok": not any(item["severity"] == "error" for item in issues),
        "issues": issues,
    }
