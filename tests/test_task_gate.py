from __future__ import annotations

from pathlib import Path

import pytest

from qpres.tasks import (
    confirm_task,
    create_task,
    gate_status,
    present_task,
    restore_confirmed_task,
)
from qpres.util import QPresError

from .conftest import fill_placeholders


def test_confirmation_is_bound_to_exact_task_hash(project_root: Path) -> None:
    slug, task = create_task(
        root=project_root,
        title="几何拓扑课程",
        slug="geometry-course",
        kind="course",
        stop_mode="each",
        sessions=6,
        minutes=90,
    )
    assert not (task / "workers").exists()
    fill_placeholders(task / "TASK.md")
    presented = present_task(project_root, slug)
    assert presented["phase"] == "awaiting_user_confirmation"

    with (task / "TASK.md").open("a", encoding="utf-8") as handle:
        handle.write("\n用户尚未确认的新改动。\n")
    with pytest.raises(QPresError, match="changed after it was presented"):
        confirm_task(project_root, slug)

    present_task(project_root, slug)
    confirmed = confirm_task(project_root, slug)
    assert confirmed["phase"] == "confirmed"
    assert gate_status(project_root, slug)[0]

    with (task / "TASK.md").open("a", encoding="utf-8") as handle:
        handle.write("\n确认后的漂移。\n")
    ok, message, _ = gate_status(project_root, slug)
    assert not ok
    assert "differs" in message

    restored = restore_confirmed_task(project_root, slug)
    assert restored["gate_ok"] is True
    assert gate_status(project_root, slug)[0]
