from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from qpres.logs import append_log, log_file, read_log_tail
from qpres.state import load_state
from qpres.tasks import require_gate
from qpres.util import parse_utc, task_path, utc_now, write_json_atomic


def _seconds_since(value: str | None) -> float | None:
    parsed = parse_utc(value)
    if parsed is None:
        return None
    return max(0.0, (datetime.now(UTC) - parsed).total_seconds())


def _last_relevant_log(
    root: Path,
    slug: str,
    worker: str,
    presentation_id: str,
) -> dict[str, Any] | None:
    records = read_log_tail(log_file(root, slug, worker), count=100)
    relevant = [
        record
        for record in records
        if record.get("presentation_id") in {None, presentation_id} and record.get("utc")
    ]
    return relevant[-1] if relevant else None


def supervise_once(root: Path, slug: str, *, record: bool) -> dict[str, Any]:
    require_gate(root, slug)
    state = load_state(root, slug)
    checks: list[dict[str, Any]] = []
    for presentation in state.get("presentations", []):
        status = presentation.get("status")
        if status in {"finalized"}:
            continue
        if status in {"assigned", "changes_requested"}:
            worker = "worker1"
            expected = "author/revise and render"
        elif status in {"review_requested", "content_approved"}:
            worker = "worker2"
            expected = "review" if status == "review_requested" else "release render/finalize"
        else:
            worker = None
            expected = "planner action"

        if worker is None:
            checks.append(
                {
                    "presentation_id": presentation.get("id"),
                    "status": status,
                    "worker": None,
                    "recommendation": "inspect_state",
                    "reason": f"No standard worker mapping for status {status!r}.",
                }
            )
            continue
        last = _last_relevant_log(root, slug, worker, str(presentation.get("id")))
        age = _seconds_since(last.get("utc") if last else None)
        if age is None:
            recommendation = "inspect_or_spawn"
            reason = f"No {worker} log exists yet for expected action: {expected}."
        elif age > 540:
            recommendation = "inspect_then_restart_if_unresponsive"
            reason = f"Last relevant {worker} log is {int(age)} seconds old (>540)."
        elif age > 360:
            recommendation = "inspect_and_steer"
            reason = f"Last relevant {worker} log is {int(age)} seconds old (>360)."
        else:
            recommendation = "continue"
            reason = f"Last relevant {worker} log is {int(age)} seconds old."
        checks.append(
            {
                "presentation_id": presentation.get("id"),
                "status": status,
                "worker": worker,
                "expected_action": expected,
                "last_log": last,
                "log_age_seconds": int(age) if age is not None else None,
                "recommendation": recommendation,
                "reason": reason,
            }
        )

    result = {
        "checked_utc": utc_now(),
        "task_slug": slug,
        "phase": state.get("phase"),
        "checks": checks,
        "requires_attention": any(item["recommendation"] != "continue" for item in checks),
    }
    alerts = task_path(root, slug) / "state" / "supervision-latest.json"
    write_json_atomic(alerts, result)
    if record:
        summary = "; ".join(
            f"{item['presentation_id']}:{item['recommendation']}" for item in checks
        ) or "no active presentations"
        append_log(
            root,
            slug,
            actor="planner",
            kind="check",
            message=f"Three-minute supervision check: {summary}.",
            data={"result": str(alerts.relative_to(root))},
        )
    return result


def watch_supervision(root: Path, slug: str, *, interval: int, iterations: int | None) -> None:
    if interval <= 0 or interval > 180:
        raise ValueError("Supervision interval must be between 1 and 180 seconds.")
    count = 0
    while iterations is None or count < iterations:
        result = supervise_once(root, slug, record=True)
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
        count += 1
        if iterations is None or count < iterations:
            time.sleep(interval)
