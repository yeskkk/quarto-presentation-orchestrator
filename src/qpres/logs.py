from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from qpres.util import QPresError, task_path, utc_now

VALID_ACTORS = {"planner", "worker1", "worker2", "system"}
VALID_KINDS = {"decision", "progress", "check", "warning", "error", "restart", "review", "render"}


def log_file(root: Path, slug: str, actor: str) -> Path:
    task = task_path(root, slug)
    if actor == "planner" or actor == "system":
        return task / "logs" / "planner.jsonl"
    if actor in {"worker1", "worker2"}:
        return task / "workers" / actor / "logs" / "activity.jsonl"
    raise QPresError(f"Unknown log actor: {actor}")


def append_log(
    root: Path,
    slug: str,
    *,
    actor: str,
    kind: str,
    message: str,
    presentation_id: str | None = None,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if actor not in VALID_ACTORS:
        raise QPresError(f"Actor must be one of {sorted(VALID_ACTORS)}")
    if kind not in VALID_KINDS:
        raise QPresError(f"Kind must be one of {sorted(VALID_KINDS)}")
    record: dict[str, Any] = {
        "utc": utc_now(),
        "actor": actor,
        "kind": kind,
        "message": message.strip(),
    }
    if presentation_id:
        record["presentation_id"] = presentation_id
    if data:
        record["data"] = data
    path = log_file(root, slug, actor)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return record


def read_log_tail(path: Path, count: int = 20) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-count:]
    records: list[dict[str, Any]] = []
    for line in lines:
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            records.append({"utc": None, "kind": "error", "message": f"Malformed log line: {line}"})
    return records
