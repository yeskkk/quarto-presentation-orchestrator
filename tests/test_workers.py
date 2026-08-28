from __future__ import annotations

from pathlib import Path

import pytest

from qpres.tasks import create_task, present_task
from qpres.util import QPresError
from qpres.workers import check_assignment, initialize_workers

from .conftest import fill_placeholders, make_confirmed_task


def test_workers_cannot_exist_before_confirmation(project_root: Path) -> None:
    slug, _ = create_task(
        root=project_root,
        title="报告",
        slug="unconfirmed",
        kind="report",
        stop_mode="all",
        sessions=None,
        minutes=None,
    )
    with pytest.raises(QPresError, match="No confirmed"):
        initialize_workers(project_root, slug, ["p01::第一部分"])


def test_worker_trees_and_assignments_are_separate(project_root: Path) -> None:
    slug = make_confirmed_task(project_root)
    state = initialize_workers(
        project_root,
        slug,
        ["p01::概念与例子", "p02::主要定理"],
    )
    assert state["phase"] == "working"
    task = project_root / "tasks" / slug
    w1 = task / "workers" / "worker1"
    w2 = task / "workers" / "worker2"
    assert (w1 / "drafts" / "p01" / "source" / "presentation.qmd").exists()
    assert (w2 / "reviews" / "p01").exists()
    assert not check_assignment(project_root, slug, "worker1", "p01")["ready"]
    fill_placeholders(w1 / "assignments" / "p01" / "TASK-worker-1.md")
    assert check_assignment(project_root, slug, "worker1", "p01")["ready"]
    assert not (w2 / "approved" / "p01" / "source").exists()
    with pytest.raises(QPresError, match="frozen after worker initialization"):
        present_task(project_root, slug)
