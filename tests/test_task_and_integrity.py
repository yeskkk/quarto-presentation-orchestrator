from __future__ import annotations

from pathlib import Path

import pytest

from qpres.tasks import confirm_task, create_task, gate_status, present_task, restore_confirmed_task
from qpres.util import QPresError

from .conftest import fill_placeholders


def test_confirmation_is_bound_only_to_exact_top_level_task(project_root: Path) -> None:
    slug, task = create_task(
        root=project_root,
        title="几何课程",
        slug="geometry",
        kind="course",
        stop_mode="each",
        pilot_mode="pause",
        sessions=3,
        minutes=90,
    )
    fill_placeholders(task / "TASK.md")
    with (task / "TASK.md").open("a", encoding="utf-8") as handle:
        handle.write("\n" + "完整规划。" * 300)
    present_task(project_root, slug)
    with (task / "TASK.md").open("a", encoding="utf-8") as handle:
        handle.write("\n尚未确认的变化。\n")
    with pytest.raises(QPresError, match="changed after it was presented"):
        confirm_task(project_root, slug)
    present_task(project_root, slug)
    confirm_task(project_root, slug)
    assert gate_status(project_root, slug)[0]
    with (task / "TASK.md").open("a", encoding="utf-8") as handle:
        handle.write("\n确认后漂移。\n")
    assert not gate_status(project_root, slug)[0]
    assert restore_confirmed_task(project_root, slug)["gate_ok"] is True


def test_hash_helper_is_confined_to_task_confirmation_source(project_root: Path) -> None:
    source_root = Path(__file__).resolve().parents[1] / "src" / "qpres"
    call_sites: list[str] = []
    prohibited_fragments = (
        "artifact_sha",
        "source_sha",
        "manifest_sha",
        "input_html_sha",
        "release_hash",
        "approval_hash",
    )
    for path in source_root.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "task_sha256(" in text:
            call_sites.append(path.name)
        for fragment in prohibited_fragments:
            assert fragment not in text
    assert set(call_sites) == {"tasks.py", "util.py"}
