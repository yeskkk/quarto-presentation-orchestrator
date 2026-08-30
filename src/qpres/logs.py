from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from qpres.util import QPresError, task_path, utc_now

VALID_KINDS = {
    "decision",
    "progress",
    "check",
    "warning",
    "error",
    "restart",
    "review",
    "render",
    "delivery",
    "checkpoint",
}
ACTOR_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")


def _safe_actor(actor: str) -> str:
    if not ACTOR_RE.fullmatch(actor):
        raise QPresError(f"Unsafe log actor: {actor!r}")
    return actor.replace(":", "__")


def log_file(root: Path, slug: str, actor: str) -> Path:
    task = task_path(root, slug)
    if actor in {"planner", "system"}:
        return task / "logs" / "planner.jsonl"
    return task / "logs" / "actors" / f"{_safe_actor(actor)}.jsonl"


def append_log(
    root: Path,
    slug: str,
    *,
    actor: str,
    kind: str,
    message: str,
    presentation_id: str | None = None,
    unit_id: str | None = None,
    channel: str | None = None,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    _safe_actor(actor)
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
    if unit_id:
        record["unit_id"] = unit_id
    if channel:
        record["channel"] = channel
    if data:
        record["data"] = data

    paths = [log_file(root, slug, actor), task_path(root, slug) / "logs" / "activity.jsonl"]
    for path in paths:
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
