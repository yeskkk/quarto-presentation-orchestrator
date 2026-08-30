from __future__ import annotations

from pathlib import Path

import pytest

from qpres.audit import audit_task
from qpres.context_bundle import create_review_bundle
from qpres.review import (
    aggregate_round,
    close_terminal_revision,
    finalize_review,
    request_review,
    submit_channel_report,
)
from qpres.state import REVIEW_CHANNELS, load_state
from qpres.util import QPresError

from .conftest import (
    complete_all_lessons,
    initialize_test_workflow,
    make_confirmed_task,
    prepare_integration_evidence,
    prepare_release_evidence,
    write_aggregate,
    write_review_submission,
)


def _submit_round(
    root: Path,
    slug: str,
    request_number: int,
    round_name: str,
    work: Path,
    *,
    finding_channel: str | None = None,
    finding_id: str | None = None,
) -> None:
    for channel in REVIEW_CHANNELS:
        report, findings = write_review_submission(
            work,
            channel=channel,
            round_name=round_name,
            finding_id=finding_id if channel == finding_channel else None,
        )
        submit_channel_report(
            root,
            slug,
            "p01",
            request_number=request_number,
            channel=channel,
            report_path=report,
            findings_path=findings,
        )


def test_fixed_three_round_flow_and_terminal_closure(project_root: Path, tmp_path: Path) -> None:
    slug = make_confirmed_task(project_root, pilot_mode="continue")
    initialize_test_workflow(project_root, slug)
    complete_all_lessons(project_root, slug)
    prepare_integration_evidence(project_root, slug)

    initial = request_review(
        project_root,
        slug,
        "p01",
        round_name="initial",
        source_override=None,
        self_check_override=None,
    )
    assert initial["request_number"] == 1
    bundle = create_review_bundle(
        project_root, slug, "p01", request_number=1, channel="language"
    )
    bundle_path = project_root / bundle["path"]
    assert (bundle_path / "request" / "rendered" / "p01.html").is_file()
    assert bundle["scope"] == "full_source"
    assert "full substantive review" in (bundle_path / "README.md").read_text(encoding="utf-8")
    _submit_round(
        project_root,
        slug,
        1,
        "initial",
        tmp_path / "initial",
        finding_channel="language",
        finding_id="LANG-001",
    )
    aggregate_round(
        project_root,
        slug,
        "p01",
        request_number=1,
        decision="revise",
        report_path=write_aggregate(tmp_path, "initial", finding_ids=("LANG-001",)),
    )

    prepare_integration_evidence(project_root, slug)
    incremental = request_review(
        project_root,
        slug,
        "p01",
        round_name="incremental",
        source_override=None,
        self_check_override=None,
    )
    assert incremental["request_number"] == 2
    inc_bundle = create_review_bundle(
        project_root, slug, "p01", request_number=2, channel="language"
    )
    assert inc_bundle["scope"] == "incremental_only"
    inc_bundle_path = project_root / inc_bundle["path"]
    assert "Do not create a new finding ID" in (inc_bundle_path / "README.md").read_text(encoding="utf-8")
    for channel in REVIEW_CHANNELS:
        report, findings = write_review_submission(
            tmp_path / "incremental",
            channel=channel,
            round_name="incremental",
            finding_id="LANG-001" if channel == "language" else None,
        )
        submit_channel_report(
            project_root,
            slug,
            "p01",
            request_number=2,
            channel=channel,
            report_path=report,
            findings_path=findings,
        )
    aggregate_round(
        project_root,
        slug,
        "p01",
        request_number=2,
        decision="advance",
        report_path=write_aggregate(tmp_path, "incremental", finding_ids=("LANG-001",)),
    )

    prepare_integration_evidence(project_root, slug)
    final = request_review(
        project_root,
        slug,
        "p01",
        round_name="final",
        source_override=None,
        self_check_override=None,
    )
    assert final["request_number"] == 3
    _submit_round(
        project_root,
        slug,
        3,
        "final",
        tmp_path / "final",
        finding_channel="domain_accuracy",
        finding_id="DOMAIN-001",
    )
    aggregate_round(
        project_root,
        slug,
        "p01",
        request_number=3,
        decision="revise",
        report_path=write_aggregate(tmp_path, "final", finding_ids=("DOMAIN-001",)),
    )

    prepare_integration_evidence(
        project_root, slug, response_finding_ids=("DOMAIN-001",)
    )
    terminal = request_review(
        project_root,
        slug,
        "p01",
        round_name="terminal",
        source_override=None,
        self_check_override=None,
    )
    assert terminal["request_kind"] == "closure_only"
    terminal_request = (
        project_root
        / "tasks"
        / slug
        / "work"
        / "presentations"
        / "p01"
        / "reviews"
        / "rounds"
        / "terminal"
        / "request-0004"
    )
    assert "not a fourth review" in (terminal_request / "CONTEXT.md").read_text(encoding="utf-8")
    closure = tmp_path / "terminal-closure.md"
    closure.write_text(
        "# Terminal closure\n\n"
        + "DOMAIN-001 已按既有验收标准关闭；没有执行第四轮实质审核。\n" * 30,
        encoding="utf-8",
    )
    approval = close_terminal_revision(
        project_root,
        slug,
        "p01",
        request_number=4,
        report_path=closure,
    )
    assert approval["completed_review_rounds"] == ["initial", "incremental", "final"]

    release_root = prepare_release_evidence(project_root, slug)
    release_html = release_root / "build" / "p01.html"
    release_html.write_text(
        release_html.read_text(encoding="utf-8") + "\n<!-- stale release artifact -->\n",
        encoding="utf-8",
    )
    with pytest.raises(QPresError, match="does not match the render report"):
        finalize_review(project_root, slug, "p01")
    prepare_release_evidence(project_root, slug)
    release = finalize_review(project_root, slug, "p01")
    assert (project_root / release["html"]).is_file()
    assert (project_root / release["pdf"]).is_file()
    state = load_state(project_root, slug)
    assert state["phase"] == "complete"
    assert state["presentations"][0]["review"]["completed_rounds"] == [
        "initial",
        "incremental",
        "final",
    ]
    assert audit_task(project_root, slug)["ok"] is True


def test_incremental_round_cannot_add_or_omit_initial_findings(
    project_root: Path, tmp_path: Path
) -> None:
    slug = make_confirmed_task(project_root)
    initialize_test_workflow(project_root, slug)
    complete_all_lessons(project_root, slug)
    prepare_integration_evidence(project_root, slug)
    request_review(
        project_root,
        slug,
        "p01",
        round_name="initial",
        source_override=None,
        self_check_override=None,
    )
    _submit_round(
        project_root,
        slug,
        1,
        "initial",
        tmp_path / "initial",
        finding_channel="language",
        finding_id="LANG-001",
    )
    aggregate_round(
        project_root,
        slug,
        "p01",
        request_number=1,
        decision="revise",
        report_path=write_aggregate(tmp_path, "initial", finding_ids=("LANG-001",)),
    )
    prepare_integration_evidence(project_root, slug)
    request_review(
        project_root,
        slug,
        "p01",
        round_name="incremental",
        source_override=None,
        self_check_override=None,
    )

    report, omitted = write_review_submission(
        tmp_path / "bad", channel="language", round_name="incremental", finding_id=None
    )
    with pytest.raises(QPresError, match="account for every initial-round finding"):
        submit_channel_report(
            project_root,
            slug,
            "p01",
            request_number=2,
            channel="language",
            report_path=report,
            findings_path=omitted,
        )

    report2, added = write_review_submission(
        tmp_path / "bad2", channel="language", round_name="incremental", finding_id="LANG-999"
    )
    with pytest.raises(QPresError, match="cannot introduce"):
        submit_channel_report(
            project_root,
            slug,
            "p01",
            request_number=2,
            channel="language",
            report_path=report2,
            findings_path=added,
        )


def test_review_request_rejects_source_or_artifact_changed_after_evidence(
    project_root: Path,
) -> None:
    slug = make_confirmed_task(project_root)
    initialize_test_workflow(project_root, slug)
    complete_all_lessons(project_root, slug)
    integration = prepare_integration_evidence(project_root, slug)

    source = integration / "source" / "presentation.qmd"
    source.write_text(source.read_text(encoding="utf-8") + "\nChanged after render.\n")
    with pytest.raises(QPresError, match="source changed after the integration render"):
        request_review(
            project_root,
            slug,
            "p01",
            round_name="initial",
            source_override=None,
            self_check_override=None,
        )

    integration = prepare_integration_evidence(project_root, slug)
    html = integration / "build" / "p01.html"
    html.write_text(html.read_text(encoding="utf-8") + "\n<!-- changed -->\n")
    with pytest.raises(QPresError, match="does not match the render report"):
        request_review(
            project_root,
            slug,
            "p01",
            round_name="initial",
            source_override=None,
            self_check_override=None,
        )


def test_terminal_closure_covers_unresolved_findings_from_earlier_rounds(
    project_root: Path,
    tmp_path: Path,
) -> None:
    slug = make_confirmed_task(project_root)
    initialize_test_workflow(project_root, slug)
    complete_all_lessons(project_root, slug)
    prepare_integration_evidence(project_root, slug)
    request_review(
        project_root,
        slug,
        "p01",
        round_name="initial",
        source_override=None,
        self_check_override=None,
    )
    _submit_round(
        project_root,
        slug,
        1,
        "initial",
        tmp_path / "initial-persistent",
        finding_channel="language",
        finding_id="LANG-010",
    )
    aggregate_round(
        project_root,
        slug,
        "p01",
        request_number=1,
        decision="revise",
        report_path=write_aggregate(
            tmp_path,
            "initial-persistent",
            finding_ids=("LANG-010",),
        ),
    )

    prepare_integration_evidence(project_root, slug)
    request_review(
        project_root,
        slug,
        "p01",
        round_name="incremental",
        source_override=None,
        self_check_override=None,
    )
    for channel in REVIEW_CHANNELS:
        report, findings = write_review_submission(
            tmp_path / "incremental-persistent",
            channel=channel,
            round_name="incremental",
            finding_id="LANG-010" if channel == "language" else None,
            incremental_status="still-open",
        )
        submit_channel_report(
            project_root,
            slug,
            "p01",
            request_number=2,
            channel=channel,
            report_path=report,
            findings_path=findings,
        )
    aggregate_round(
        project_root,
        slug,
        "p01",
        request_number=2,
        decision="revise",
        report_path=write_aggregate(
            tmp_path,
            "incremental-persistent",
            finding_ids=("LANG-010",),
        ),
    )

    prepare_integration_evidence(project_root, slug)
    request_review(
        project_root,
        slug,
        "p01",
        round_name="final",
        source_override=None,
        self_check_override=None,
    )
    _submit_round(
        project_root,
        slug,
        3,
        "final",
        tmp_path / "final-persistent",
    )
    aggregate_round(
        project_root,
        slug,
        "p01",
        request_number=3,
        decision="revise",
        report_path=write_aggregate(
            tmp_path,
            "final-persistent",
            finding_ids=("LANG-010",),
        ),
    )

    prepare_integration_evidence(
        project_root,
        slug,
        response_finding_ids=("LANG-010",),
    )
    request_review(
        project_root,
        slug,
        "p01",
        round_name="terminal",
        source_override=None,
        self_check_override=None,
    )
    incomplete = tmp_path / "terminal-incomplete.md"
    incomplete.write_text(
        "# Closure\n\n" + "No fourth substantive review was performed.\n" * 30,
        encoding="utf-8",
    )
    with pytest.raises(QPresError, match="every unresolved finding from all three rounds"):
        close_terminal_revision(
            project_root,
            slug,
            "p01",
            request_number=4,
            report_path=incomplete,
        )

    complete = tmp_path / "terminal-complete.md"
    complete.write_text(
        "# Closure\n\n"
        + "LANG-010 satisfies its existing acceptance criteria; no fourth substantive review was performed.\n"
        * 30,
        encoding="utf-8",
    )
    approval = close_terminal_revision(
        project_root,
        slug,
        "p01",
        request_number=4,
        report_path=complete,
    )
    assert approval["closed_finding_ids"] == ["LANG-010"]
