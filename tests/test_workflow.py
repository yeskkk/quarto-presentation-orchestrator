from __future__ import annotations

from pathlib import Path

import pytest

from qpres.audit import audit_task
from qpres.state import load_state
from qpres.util import QPresError
from qpres.workflow import initialize_workflow, save_checkpoint

from .conftest import (
    complete_test_lesson,
    fill_placeholders,
    initialize_test_workflow,
    make_confirmed_task,
    write_plan,
)


def test_workflow_requires_confirmation_and_creates_parallel_lesson_roles(project_root: Path) -> None:
    from qpres.tasks import create_task

    slug, task = create_task(
        root=project_root,
        title="未确认课程",
        slug="unconfirmed",
        kind="course",
        stop_mode="all",
        pilot_mode="pause",
        sessions=2,
        minutes=90,
    )
    write_plan(project_root, slug)
    with pytest.raises(QPresError, match="confirmed"):
        initialize_workflow(project_root, slug)
    assert not (task / "work").exists()

    confirmed = make_confirmed_task(project_root, slug="parallel", pilot_mode="pause")
    task = initialize_test_workflow(project_root, confirmed, two_presentations=True)
    base = task / "work" / "presentations" / "p01"
    assert (base / "authors" / "lessons" / "l01" / "TASK-author.md").is_file()
    assert (base / "authors" / "lessons" / "l02" / "TASK-author.md").is_file()
    assert (base / "integration" / "CHANGED-SECTIONS.md").is_file()
    assert not (task / "workers").exists()
    state = load_state(project_root, confirmed)
    assert state["presentations"][0]["active"] is True
    assert state["presentations"][1]["active"] is False


def test_presentation_waits_for_all_lesson_units(project_root: Path) -> None:
    slug = make_confirmed_task(project_root)
    initialize_test_workflow(project_root, slug)
    complete_test_lesson(project_root, slug, "l01")
    state = load_state(project_root, slug)
    assert state["presentations"][0]["status"] == "lesson_authoring"
    complete_test_lesson(project_root, slug, "l02")
    state = load_state(project_root, slug)
    assert state["presentations"][0]["status"] == "integration_ready"


def test_all_logical_roles_receive_durable_checkpoints_and_policy_audits(
    project_root: Path,
) -> None:
    slug = make_confirmed_task(project_root)
    task = initialize_test_workflow(project_root, slug)
    base = task / "work" / "presentations" / "p01"
    expected = {
        base / "authors" / "lessons" / "l01" / "CHECKPOINT.json": "lesson-author",
        base / "authors" / "lessons" / "l02" / "CHECKPOINT.json": "lesson-author",
        base / "integration" / "CHECKPOINT.json": "deck-integrator",
        base / "reviews" / "coordinator" / "CHECKPOINT.json": "review-coordinator",
        base / "release" / "CHECKPOINT.json": "release-coordinator",
    }
    for channel in ("language", "domain_accuracy", "layout", "pedagogy", "audience"):
        expected[
            base / "reviews" / "specialists" / channel / "CHECKPOINT.json"
        ] = "specialist-reviewer"
    for checkpoint, role in expected.items():
        assert checkpoint.is_file()
        assert __import__("json").loads(checkpoint.read_text(encoding="utf-8"))["role"] == role

    saved = save_checkpoint(
        project_root,
        slug,
        "p01",
        role="specialist-reviewer",
        channel="language",
        status="reviewing_initial",
        last_completed_step="Read the full review bundle.",
        next_action="Write structured findings.",
    )
    assert saved["role"] == "specialist-reviewer"
    assert saved["channel"] == "language"
    result = audit_task(project_root, slug)
    assert result["ok"] is True, result["issues"]
