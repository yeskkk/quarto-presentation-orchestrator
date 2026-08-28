from __future__ import annotations

from pathlib import Path
from typing import Any

from qpres.util import QPresError, read_json, task_path, utc_now, write_json_atomic

SCHEMA_VERSION = 1


def state_file(root: Path, slug: str) -> Path:
    return task_path(root, slug) / "state" / "task.json"


def load_state(root: Path, slug: str) -> dict[str, Any]:
    data = read_json(state_file(root, slug))
    if data.get("schema_version") != SCHEMA_VERSION:
        raise QPresError(
            f"Unsupported task state schema {data.get('schema_version')!r}; "
            f"expected {SCHEMA_VERSION}."
        )
    return data


def save_state(root: Path, slug: str, data: dict[str, Any]) -> None:
    data["updated_utc"] = utc_now()
    write_json_atomic(state_file(root, slug), data)


def get_presentation(state: dict[str, Any], presentation_id: str) -> dict[str, Any]:
    for item in state.get("presentations", []):
        if item.get("id") == presentation_id:
            return item
    raise QPresError(f"Unknown presentation ID: {presentation_id}")


def require_phase(state: dict[str, Any], *phases: str) -> None:
    if state.get("phase") not in phases:
        expected = ", ".join(phases)
        raise QPresError(f"Task phase is {state.get('phase')!r}; expected one of: {expected}.")
