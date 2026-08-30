from __future__ import annotations

from pathlib import Path
from typing import Any

from qpres.util import QPresError, read_json, task_path, utc_now, write_json_atomic

SCHEMA_VERSION = 2
REVIEW_ROUNDS = ("initial", "incremental", "final")
REVIEW_CHANNELS = ("language", "domain_accuracy", "layout", "pedagogy", "audience")


def state_file(root: Path, slug: str) -> Path:
    return task_path(root, slug) / "state" / "task.json"


def load_state(root: Path, slug: str) -> dict[str, Any]:
    data = read_json(state_file(root, slug))
    version = data.get("schema_version")
    if version != SCHEMA_VERSION:
        if version == 1:
            raise QPresError(
                "This task uses the legacy two-role state schema. Finish it with the "
                "older project version or start a new v0.3 task; do not migrate a running review."
            )
        raise QPresError(f"Unsupported task state schema {version!r}; expected {SCHEMA_VERSION}.")
    return data


def save_state(root: Path, slug: str, data: dict[str, Any]) -> None:
    data["updated_utc"] = utc_now()
    write_json_atomic(state_file(root, slug), data)


def get_presentation(state: dict[str, Any], presentation_id: str) -> dict[str, Any]:
    for item in state.get("presentations", []):
        if item.get("id") == presentation_id:
            return item
    raise QPresError(f"Unknown presentation ID: {presentation_id}")


def get_lesson(presentation: dict[str, Any], lesson_id: str) -> dict[str, Any]:
    for item in presentation.get("lessons", []):
        if item.get("id") == lesson_id:
            return item
    raise QPresError(f"Unknown lesson ID {lesson_id!r} in {presentation.get('id')!r}.")


def require_phase(state: dict[str, Any], *phases: str) -> None:
    if state.get("phase") not in phases:
        expected = ", ".join(phases)
        raise QPresError(f"Task phase is {state.get('phase')!r}; expected one of: {expected}.")
