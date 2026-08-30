from __future__ import annotations

from pathlib import Path

from qpres.references import ingest_reference
from qpres.supervision import (
    PLANNER_INTERVAL_SECONDS,
    coordinator_supervise_once,
    supervise_once,
)
from qpres.tokens import record_usage, usage_report

from .conftest import initialize_test_workflow, make_confirmed_task


def test_reference_metadata_contains_no_hash(project_root: Path, tmp_path: Path) -> None:
    slug = make_confirmed_task(project_root)
    source = tmp_path / "reference.md"
    source.write_text("# Reference\n\nUseful content.", encoding="utf-8")
    metadata = ingest_reference(
        project_root, slug, str(source), name=None, ocr_mode="auto", max_pages=10
    )
    assert (project_root / metadata["text_path"]).is_file()
    assert "hash" not in str(metadata).lower()
    assert "sha" not in str(metadata).lower()


def test_supervision_uses_twenty_minutes_and_ignores_inactive_presentations(
    project_root: Path,
) -> None:
    slug = make_confirmed_task(project_root, pilot_mode="pause")
    initialize_test_workflow(project_root, slug, two_presentations=True)
    result = supervise_once(project_root, slug, record=True)
    assert PLANNER_INTERVAL_SECONDS == 1200
    assert [item["presentation_id"] for item in result["checks"]] == ["p01"]
    assert all(item["responsible_supervisor"] == "review-coordinator" for item in result["checks"])



def test_review_coordinator_gets_detailed_parallel_author_health(
    project_root: Path,
) -> None:
    slug = make_confirmed_task(project_root, pilot_mode="continue")
    initialize_test_workflow(project_root, slug)
    result = coordinator_supervise_once(
        project_root, slug, "p01", record=True
    )
    assert result["status"] == "lesson_authoring"
    assert {item["unit_id"] for item in result["units"]} == {"l01", "l02"}
    assert all(item["role"] == "lesson-author" for item in result["units"])
    assert (
        project_root
        / "tasks"
        / slug
        / "work"
        / "presentations"
        / "p01"
        / "reviews"
        / "coordinator"
        / "health-latest.json"
    ).is_file()

def test_token_report_preserves_unavailable_fields(project_root: Path) -> None:
    slug = make_confirmed_task(project_root)
    record_usage(
        project_root,
        slug,
        presentation_id="p01",
        role="lesson-author",
        channel=None,
        round_name=None,
        values={
            "input_tokens": 100,
            "cached_input_tokens": None,
            "output_tokens": 20,
            "reasoning_tokens": 5,
        },
        source="session",
    )
    report = usage_report(project_root, slug)
    assert report["groups"][0]["input_tokens"] == 100
    assert "cached_input_tokens" in report["groups"][0]["unavailable_fields"]
