from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from qpres.tasks import require_gate
from qpres.util import QPresError, task_path, utc_now, write_json_atomic

FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_tokens")


def _usage_path(root: Path, slug: str) -> Path:
    return task_path(root, slug) / "token-usage" / "TOKEN-USAGE.jsonl"


def record_usage(
    root: Path,
    slug: str,
    *,
    presentation_id: str | None,
    role: str,
    channel: str | None,
    round_name: str | None,
    values: dict[str, int | None],
    source: str,
) -> dict[str, Any]:
    require_gate(root, slug)
    for field in FIELDS:
        value = values.get(field)
        if value is not None and value < 0:
            raise QPresError(f"{field} must be nonnegative or unavailable.")
    record = {
        "utc": utc_now(),
        "task_slug": slug,
        "presentation_id": presentation_id,
        "role": role,
        "channel": channel,
        "round": round_name,
        "source": source,
        **{field: values.get(field) for field in FIELDS},
    }
    path = _usage_path(root, slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return record


def import_usage(root: Path, slug: str, source_path: Path) -> dict[str, Any]:
    require_gate(root, slug)
    source_path = source_path.resolve()
    if not source_path.is_file():
        raise QPresError(f"Usage import file does not exist: {source_path}")
    try:
        data = json.loads(source_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise QPresError(f"Usage import must be JSON: {exc}") from exc
    records = data if isinstance(data, list) else data.get("records") if isinstance(data, dict) else None
    if not isinstance(records, list):
        raise QPresError("Usage import JSON must be a list or an object with a records list.")
    imported = 0
    for item in records:
        if not isinstance(item, dict):
            continue
        values: dict[str, int | None] = {}
        for field in FIELDS:
            raw = item.get(field)
            values[field] = int(raw) if isinstance(raw, (int, float)) else None
        record_usage(
            root,
            slug,
            presentation_id=item.get("presentation_id"),
            role=str(item.get("role") or "unattributed"),
            channel=item.get("channel"),
            round_name=item.get("round"),
            values=values,
            source=str(item.get("source") or source_path.name),
        )
        imported += 1
    return {"imported": imported, "source": str(source_path)}


def usage_report(root: Path, slug: str) -> dict[str, Any]:
    require_gate(root, slug)
    path = _usage_path(root, slug)
    records: list[dict[str, Any]] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    groups: dict[tuple[str, str, str, str], dict[str, Any]] = defaultdict(
        lambda: {field: 0 for field in FIELDS}
    )
    unavailable: dict[tuple[str, str, str, str], set[str]] = defaultdict(set)
    for item in records:
        key = (
            str(item.get("presentation_id") or "task"),
            str(item.get("role") or "unattributed"),
            str(item.get("channel") or "-"),
            str(item.get("round") or "-"),
        )
        groups[key]["records"] = int(groups[key].get("records", 0)) + 1
        for field in FIELDS:
            value = item.get(field)
            if isinstance(value, int):
                groups[key][field] += value
            else:
                unavailable[key].add(field)
    rows: list[dict[str, Any]] = []
    for key in sorted(groups):
        presentation, role, channel, round_name = key
        rows.append(
            {
                "presentation_id": presentation,
                "role": role,
                "channel": channel,
                "round": round_name,
                **groups[key],
                "unavailable_fields": sorted(unavailable[key]),
            }
        )
    report = {"task_slug": slug, "created_utc": utc_now(), "records": len(records), "groups": rows}
    out = task_path(root, slug) / "token-usage" / "latest.json"
    write_json_atomic(out, report)
    return report
