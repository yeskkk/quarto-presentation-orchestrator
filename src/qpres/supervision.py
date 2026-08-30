from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from qpres.logs import append_log, read_log_tail
from qpres.state import load_state
from qpres.tasks import require_gate
from qpres.util import parse_utc, read_json, task_path, utc_now, write_json_atomic
from qpres.workflow import presentation_root

PLANNER_INTERVAL_SECONDS = 1200


COORDINATOR_HEALTHY_SECONDS = 600
COORDINATOR_STEER_SECONDS = 1200
COORDINATOR_RESTART_SECONDS = 2400


def _latest_activity_for(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    actor: str,
) -> dict[str, Any] | None:
    path = task_path(root, slug) / "logs" / "activity.jsonl"
    records = read_log_tail(path, count=5000)
    relevant = [
        record
        for record in records
        if record.get("presentation_id") == presentation_id
        and record.get("actor") == actor
        and record.get("utc")
    ]
    return relevant[-1] if relevant else None


def _latest_file_progress_in(base: Path, root: Path) -> dict[str, Any] | None:
    if not base.exists():
        return None
    candidates: list[tuple[float, Path]] = []
    for path in base.rglob("*"):
        if not path.is_file() or any(part in {".work", "__pycache__"} for part in path.parts):
            continue
        if path.suffix.lower() in {".log", ".html", ".pdf"}:
            continue
        stat = path.stat()
        candidates.append((stat.st_mtime, path))
    if not candidates:
        return None
    modified, path = max(candidates, key=lambda item: item[0])
    return {
        "path": path.relative_to(root).as_posix(),
        "modified_utc": datetime.fromtimestamp(modified, UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
        "size": path.stat().st_size,
    }


def _coordinator_unit_health(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    role: str,
    actor: str,
    base: Path,
    checkpoint: Path,
    unit_id: str | None = None,
    channel: str | None = None,
    workflow_status: str | None = None,
) -> dict[str, Any]:
    last_log = _latest_activity_for(
        root, slug, presentation_id, actor=actor
    )
    file_progress = _latest_file_progress_in(base, root)
    checkpoint_data = read_json(checkpoint) if checkpoint.is_file() else None
    ages = [
        age
        for age in (
            _seconds_since(last_log.get("utc") if last_log else None),
            _seconds_since(file_progress.get("modified_utc") if file_progress else None),
            _seconds_since(checkpoint_data.get("updated_utc") if checkpoint_data else None),
        )
        if age is not None
    ]
    freshest = min(ages, default=None)
    if freshest is None:
        recommendation = "start_or_recover_assignment"
        reason = "No role log, durable file progress, or checkpoint is available."
    elif freshest <= COORDINATOR_HEALTHY_SECONDS:
        recommendation = "healthy"
        reason = f"Durable evidence is {int(freshest)} seconds old."
    elif freshest <= COORDINATOR_STEER_SECONDS:
        recommendation = "silent_but_durable_progress"
        reason = f"Progress evidence is {int(freshest)} seconds old; verify the next checkpoint action."
    elif freshest <= COORDINATOR_RESTART_SECONDS:
        recommendation = "steer"
        reason = f"No durable progress for {int(freshest)} seconds; send one concrete steering message."
    else:
        recommendation = "inspect_then_restart_from_checkpoint"
        reason = (
            f"No durable progress for {int(freshest)} seconds; inspect the current thread and restart "
            "only if steering cannot recover it."
        )
    return {
        "role": role,
        "actor": actor,
        "unit_id": unit_id,
        "channel": channel,
        "workflow_status": workflow_status,
        "last_log": last_log,
        "latest_file_progress": file_progress,
        "checkpoint": checkpoint_data,
        "freshest_age_seconds": int(freshest) if freshest is not None else None,
        "recommendation": recommendation,
        "reason": reason,
    }


def coordinator_supervise_once(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    record: bool,
) -> dict[str, Any]:
    """Detailed active-role supervision owned by the review coordinator."""

    require_gate(root, slug)
    state = load_state(root, slug)
    presentation = next(
        (item for item in state.get("presentations", []) if item.get("id") == presentation_id),
        None,
    )
    if presentation is None:
        raise ValueError(f"Unknown presentation: {presentation_id}")
    if not presentation.get("active") or presentation.get("status") == "finalized":
        return {
            "checked_utc": utc_now(),
            "task_slug": slug,
            "presentation_id": presentation_id,
            "status": presentation.get("status"),
            "units": [],
            "requires_attention": False,
            "note": "Presentation is inactive or finalized; no detailed supervision was run.",
        }

    base = presentation_root(root, slug, presentation_id)
    status = str(presentation.get("status"))
    units: list[dict[str, Any]] = []
    coordinator_base = base / "reviews" / "coordinator"

    if status == "lesson_authoring":
        for lesson in presentation.get("lessons", []):
            if lesson.get("status") == "completed":
                continue
            lesson_id = str(lesson.get("id"))
            lesson_base = base / "authors" / "lessons" / lesson_id
            units.append(
                _coordinator_unit_health(
                    root,
                    slug,
                    presentation_id,
                    role="lesson-author",
                    actor=f"lesson-author:{presentation_id}:{lesson_id}",
                    base=lesson_base,
                    checkpoint=lesson_base / "CHECKPOINT.json",
                    unit_id=lesson_id,
                    workflow_status=str(lesson.get("status")),
                )
            )
    elif status in {"integration_ready", "initial_revision", "pre_final_revision", "terminal_revision"}:
        integration = base / "integration"
        units.append(
            _coordinator_unit_health(
                root,
                slug,
                presentation_id,
                role="deck-integrator",
                actor=f"deck-integrator:{presentation_id}",
                base=integration,
                checkpoint=integration / "CHECKPOINT.json",
                workflow_status=status,
            )
        )
    elif status in {
        "initial_review_requested",
        "initial_reviewing",
        "incremental_review_requested",
        "incremental_reviewing",
        "final_review_requested",
        "final_reviewing",
    }:
        current_request = presentation.get("review", {}).get("current_request")
        round_name = status.split("_review", 1)[0]
        request_path = (
            base
            / "reviews"
            / "rounds"
            / round_name
            / f"request-{int(current_request):04d}"
            / "request.json"
        )
        request = read_json(request_path) if current_request and request_path.is_file() else {}
        for channel, channel_status in request.get("channels", {}).items():
            if channel_status == "submitted":
                continue
            specialist = base / "reviews" / "specialists" / channel
            units.append(
                _coordinator_unit_health(
                    root,
                    slug,
                    presentation_id,
                    role="specialist-reviewer",
                    actor=f"specialist-reviewer:{presentation_id}:{channel}",
                    base=specialist,
                    checkpoint=specialist / "CHECKPOINT.json",
                    channel=channel,
                    workflow_status=str(channel_status),
                )
            )
    elif status in {"release_closure_requested", "release_approved"}:
        release = base / "release"
        units.append(
            _coordinator_unit_health(
                root,
                slug,
                presentation_id,
                role="release-coordinator",
                actor=f"release-coordinator:{presentation_id}",
                base=release,
                checkpoint=release / "CHECKPOINT.json",
                workflow_status=status,
            )
        )

    attention = {"start_or_recover_assignment", "steer", "inspect_then_restart_from_checkpoint"}
    result = {
        "checked_utc": utc_now(),
        "task_slug": slug,
        "presentation_id": presentation_id,
        "status": status,
        "units": units,
        "requires_attention": any(item["recommendation"] in attention for item in units),
    }
    latest = coordinator_base / "health-latest.json"
    write_json_atomic(latest, result)
    if record:
        summary = "; ".join(
            f"{item['role']}:{item.get('unit_id') or item.get('channel') or 'main'}={item['recommendation']}"
            for item in units
        )
        append_log(
            root,
            slug,
            actor=f"review-coordinator:{presentation_id}",
            kind="check",
            presentation_id=presentation_id,
            message=f"Detailed role supervision: {summary}.",
            data={"result": str(latest.relative_to(root))},
        )
    return result


def _seconds_since(value: str | None) -> float | None:
    parsed = parse_utc(value)
    if parsed is None:
        return None
    return max(0.0, (datetime.now(UTC) - parsed).total_seconds())


def _latest_activity(root: Path, slug: str, presentation_id: str) -> dict[str, Any] | None:
    path = task_path(root, slug) / "logs" / "activity.jsonl"
    records = read_log_tail(path, count=5000)
    relevant = [
        record
        for record in records
        if record.get("presentation_id") == presentation_id and record.get("utc")
    ]
    return relevant[-1] if relevant else None


def _latest_file_progress(root: Path, slug: str, presentation_id: str) -> dict[str, Any] | None:
    base = presentation_root(root, slug, presentation_id)
    if not base.exists():
        return None
    candidates: list[tuple[float, Path]] = []
    for path in base.rglob("*"):
        if not path.is_file() or any(part in {".work", "__pycache__"} for part in path.parts):
            continue
        if path.suffix.lower() in {".log", ".html", ".pdf"}:
            continue
        stat = path.stat()
        candidates.append((stat.st_mtime, path))
    if not candidates:
        return None
    modified, path = max(candidates, key=lambda item: item[0])
    return {
        "path": path.relative_to(root).as_posix(),
        "modified_utc": datetime.fromtimestamp(modified, UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
        "size": path.stat().st_size,
    }


def _owner_for_status(status: str) -> str:
    if status in {
        "lesson_authoring",
        "integration_ready",
        "initial_review_requested",
        "initial_reviewing",
        "initial_revision",
        "incremental_review_requested",
        "incremental_reviewing",
        "pre_final_revision",
        "final_review_requested",
        "final_reviewing",
        "terminal_revision",
    }:
        return "review-coordinator"
    if status in {"release_closure_requested", "release_approved"}:
        return "release-coordinator"
    return "planner"


def supervise_once(root: Path, slug: str, *, record: bool) -> dict[str, Any]:
    require_gate(root, slug)
    state = load_state(root, slug)
    checks: list[dict[str, Any]] = []
    for presentation in state.get("presentations", []):
        if not presentation.get("active") or presentation.get("status") == "finalized":
            continue
        pid = str(presentation.get("id"))
        status = str(presentation.get("status"))
        owner = _owner_for_status(status)
        last_log = _latest_activity(root, slug, pid)
        file_progress = _latest_file_progress(root, slug, pid)
        log_age = _seconds_since(last_log.get("utc") if last_log else None)
        file_age = _seconds_since(file_progress.get("modified_utc") if file_progress else None)
        freshest = min(
            [age for age in (log_age, file_age) if age is not None],
            default=None,
        )
        if freshest is None:
            recommendation = "ask_coordinator_to_start"
            reason = f"No durable activity exists for active status {status!r}."
        elif freshest <= PLANNER_INTERVAL_SECONDS:
            if log_age is not None and log_age <= PLANNER_INTERVAL_SECONDS:
                recommendation = "continue"
                reason = f"Coordinator-visible activity is {int(log_age)} seconds old."
            else:
                recommendation = "silent_but_durable_progress"
                reason = f"Files changed {int(file_age or 0)} seconds ago despite sparse logs."
        elif freshest <= PLANNER_INTERVAL_SECONDS * 2:
            recommendation = "ask_coordinator_to_inspect"
            reason = f"No durable activity for {int(freshest)} seconds; detailed intervention belongs to {owner}."
        else:
            recommendation = "coordinator_restart_from_checkpoint"
            reason = (
                f"No durable activity for {int(freshest)} seconds. Ask {owner} to inspect checkpoints, "
                "steer, or restart the affected role instance."
            )
        checks.append(
            {
                "presentation_id": pid,
                "status": status,
                "responsible_supervisor": owner,
                "last_log": last_log,
                "latest_file_progress": file_progress,
                "log_age_seconds": int(log_age) if log_age is not None else None,
                "file_age_seconds": int(file_age) if file_age is not None else None,
                "recommendation": recommendation,
                "reason": reason,
            }
        )

    attention_values = {
        "ask_coordinator_to_start",
        "ask_coordinator_to_inspect",
        "coordinator_restart_from_checkpoint",
    }
    result = {
        "checked_utc": utc_now(),
        "task_slug": slug,
        "phase": state.get("phase"),
        "delivery_count": state.get("delivery_count", 0),
        "planner_interval_seconds": PLANNER_INTERVAL_SECONDS,
        "checks": checks,
        "requires_attention": any(item["recommendation"] in attention_values for item in checks),
    }
    latest = task_path(root, slug) / "state" / "supervision-latest.json"
    write_json_atomic(latest, result)
    if record:
        summary = "; ".join(
            f"{item['presentation_id']}:{item['recommendation']}" for item in checks
        ) or "no active presentations"
        append_log(
            root,
            slug,
            actor="planner",
            kind="check",
            message=f"Twenty-minute-or-delivery supervision check: {summary}.",
            data={"result": str(latest.relative_to(root))},
        )
    return result


def wait_for_supervision_event(
    root: Path,
    slug: str,
    *,
    interval: int = PLANNER_INTERVAL_SECONDS,
    poll_seconds: int = 5,
    record: bool = True,
) -> dict[str, Any]:
    if interval <= 0 or interval > PLANNER_INTERVAL_SECONDS:
        raise ValueError(f"Supervision wait must be between 1 and {PLANNER_INTERVAL_SECONDS} seconds.")
    baseline = int(load_state(root, slug).get("delivery_count", 0))
    started = time.monotonic()
    trigger = "twenty_minute_timeout"
    while time.monotonic() - started < interval:
        current = int(load_state(root, slug).get("delivery_count", 0))
        if current > baseline:
            trigger = "presentation_delivered"
            break
        time.sleep(min(poll_seconds, max(0.1, interval - (time.monotonic() - started))))
    result = supervise_once(root, slug, record=record)
    result["trigger"] = trigger
    result["waited_seconds"] = int(time.monotonic() - started)
    return result


def watch_supervision(root: Path, slug: str, *, interval: int, iterations: int | None) -> None:
    if interval <= 0 or interval > PLANNER_INTERVAL_SECONDS:
        raise ValueError(f"Supervision interval must be between 1 and {PLANNER_INTERVAL_SECONDS} seconds.")
    count = 0
    while iterations is None or count < iterations:
        result = wait_for_supervision_event(root, slug, interval=interval, record=True)
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
        count += 1
