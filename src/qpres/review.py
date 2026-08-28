from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from qpres.logs import append_log
from qpres.rendering import (
    HTML_FORMAT_KEY,
    PDF_FORMAT_KEY,
    RELEASE_FORMAT_KEYS,
    RENDER_PIPELINE,
    _check_html,
    _check_pdf,
    source_and_build_paths,
)
from qpres.state import get_presentation, load_state, save_state
from qpres.tasks import require_gate
from qpres.util import (
    QPresError,
    copy_source_tree,
    directory_manifest,
    ensure_within,
    read_json,
    relative_display,
    sha256_file,
    task_path,
    text_placeholders,
    utc_now,
    write_json_atomic,
)
from qpres.workers import check_assignment


def _request_root(root: Path, slug: str, presentation_id: str, number: int) -> Path:
    return (
        task_path(root, slug)
        / "workers"
        / "worker1"
        / "requests"
        / presentation_id
        / f"request-{number:04d}"
    )


def _request_record(root: Path, slug: str, presentation_id: str, number: int) -> Path:
    return _request_root(root, slug, presentation_id, number) / "request.json"


def _require_release_artifacts(report: dict[str, Any]) -> None:
    if report.get("pipeline") != RENDER_PIPELINE:
        raise QPresError(
            f"Render report uses an unexpected pipeline: {report.get('pipeline')!r}."
        )
    formats = report.get("formats", {})
    missing = [name for name in RELEASE_FORMAT_KEYS if name not in formats]
    if missing:
        raise QPresError(f"Render report is missing required formats: {', '.join(missing)}")
    failed = [
        name for name in RELEASE_FORMAT_KEYS if not formats[name].get("check", {}).get("ok")
    ]
    if failed or not report.get("success"):
        raise QPresError(f"Render report has failing formats: {', '.join(failed) or 'unknown'}")
    html_hash = formats[HTML_FORMAT_KEY].get("artifact_sha256")
    pdf_input_hash = formats[PDF_FORMAT_KEY].get("input_html_sha256")
    if not html_hash or pdf_input_hash != html_hash:
        raise QPresError(
            "PDF provenance check failed: the Chromium PDF was not recorded as being printed "
            "from the exact reviewed Reveal.js HTML artifact."
        )


def request_review(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    source_override: Path | None,
    self_check_override: Path | None,
) -> dict[str, Any]:
    require_gate(root, slug)
    state = load_state(root, slug)
    if state.get("phase") != "working":
        raise QPresError(f"Cannot request review while task phase is {state.get('phase')!r}.")
    presentation = get_presentation(state, presentation_id)
    if presentation.get("status") not in {"assigned", "changes_requested"}:
        raise QPresError(
            f"Presentation status {presentation.get('status')!r} cannot submit a "
            "new review request."
        )
    assignment = check_assignment(root, slug, "worker1", presentation_id)
    if not assignment["ready"]:
        raise QPresError(f"worker1 assignment is not complete: {assignment['placeholders'][:8]}")

    expected_source, build = source_and_build_paths(root, slug, presentation_id, "worker1")
    source = source_override.resolve() if source_override else expected_source.resolve()
    ensure_within(source, expected_source, label="review source")
    if source != expected_source.resolve():
        raise QPresError(f"Review source must be the worker1 source root: {expected_source}")
    source_manifest = directory_manifest(source)

    render_report_path = build / "render-report-worker1.json"
    render_report = read_json(render_report_path)
    _require_release_artifacts(render_report)
    if render_report.get("source_manifest_sha256") != source_manifest["sha256"]:
        raise QPresError(
            "Source changed after the successful worker1 render. Rerender before review."
        )

    default_self_check = expected_source.parent / "SELF-CHECK.md"
    self_check = (
        self_check_override.resolve()
        if self_check_override
        else default_self_check.resolve()
    )
    ensure_within(self_check, expected_source.parent, label="self-check")
    if not self_check.is_file():
        raise QPresError(f"worker1 self-check is missing: {self_check}")
    placeholders = text_placeholders(self_check)
    if placeholders:
        raise QPresError(f"worker1 self-check still contains placeholders: {placeholders[:8]}")
    if len(self_check.read_text(encoding="utf-8").strip()) < 300:
        raise QPresError("worker1 self-check is too short to document actual HTML/PDF inspection.")

    number = int(presentation.get("request_counter", 0)) + 1
    request_root = _request_root(root, slug, presentation_id, number)
    if request_root.exists():
        raise QPresError(f"Request directory already exists unexpectedly: {request_root}")
    (request_root / "rendered").mkdir(parents=True, exist_ok=False)
    copy_source_tree(source, request_root / "source")
    shutil.copy2(self_check, request_root / "SELF-CHECK.md")
    shutil.copy2(render_report_path, request_root / "rendered" / render_report_path.name)
    artifact_hashes: dict[str, str] = {}
    for suffix in (".html", ".pdf"):
        artifact = build / f"{presentation_id}{suffix}"
        if not artifact.is_file():
            raise QPresError(f"Successful render report exists but artifact is missing: {artifact}")
        target = HTML_FORMAT_KEY if suffix == ".html" else PDF_FORMAT_KEY
        reported_hash = render_report["formats"][target].get("artifact_sha256")
        actual_hash = sha256_file(artifact)
        if not reported_hash or reported_hash != actual_hash:
            raise QPresError(
                f"{target} artifact changed after the successful worker1 render. "
                "Rerender before review."
            )
        shutil.copy2(artifact, request_root / "rendered" / artifact.name)
        artifact_hashes[suffix] = actual_hash

    snapshot_manifest = directory_manifest(request_root / "source")
    if snapshot_manifest["sha256"] != source_manifest["sha256"]:
        raise QPresError("Request snapshot hash differs from worker1 source hash.")
    request = {
        "schema_version": 2,
        "task_slug": slug,
        "presentation_id": presentation_id,
        "request_number": number,
        "created_utc": utc_now(),
        "task_confirmation_sha256": state.get("confirmed_task_sha256"),
        "source_path": relative_display(request_root / "source", root),
        "source_manifest_sha256": snapshot_manifest["sha256"],
        "source_manifest": snapshot_manifest["entries"],
        "self_check_path": relative_display(request_root / "SELF-CHECK.md", root),
        "render_report_path": relative_display(
            request_root / "rendered" / render_report_path.name, root
        ),
        "render_report_sha256": sha256_file(
            request_root / "rendered" / render_report_path.name
        ),
        "html_path": relative_display(request_root / "rendered" / f"{presentation_id}.html", root),
        "html_sha256": artifact_hashes[".html"],
        "pdf_path": relative_display(request_root / "rendered" / f"{presentation_id}.pdf", root),
        "pdf_sha256": artifact_hashes[".pdf"],
        "pdf_input_html_sha256": render_report["formats"][PDF_FORMAT_KEY][
            "input_html_sha256"
        ],
        "render_pipeline": render_report.get("pipeline"),
        "status": "pending",
    }
    request_record = request_root / "request.json"
    write_json_atomic(request_record, request)
    presentation["request_counter"] = number
    presentation["current_request"] = number
    presentation["current_request_record_sha256"] = sha256_file(request_record)
    presentation["status"] = "review_requested"
    save_state(root, slug, state)
    append_log(
        root,
        slug,
        actor="worker1",
        kind="review",
        presentation_id=presentation_id,
        message=f"Submitted review request {number} with frozen source and rendered artifacts.",
        data={
            "request": relative_display(request_root / "request.json", root),
            "source_sha256": snapshot_manifest["sha256"],
        },
    )
    return request


def _validate_request_snapshot(root: Path, request: dict[str, Any]) -> Path:
    source = root / request["source_path"]
    if not source.is_dir():
        raise QPresError(f"Request snapshot source is missing: {source}")
    current = directory_manifest(source)["sha256"]
    if current != request.get("source_manifest_sha256"):
        raise QPresError("Request snapshot source has changed; review decision is blocked.")
    report_path = root / request["render_report_path"]
    if not report_path.is_file() or sha256_file(report_path) != request.get("render_report_sha256"):
        raise QPresError("Request render report is missing or changed.")
    report = read_json(report_path)
    _require_release_artifacts(report)
    if report.get("source_manifest_sha256") != request.get("source_manifest_sha256"):
        raise QPresError("Request render report does not correspond to the submitted source hash.")
    for kind in ("html", "pdf"):
        artifact = root / request[f"{kind}_path"]
        expected = request.get(f"{kind}_sha256")
        if not artifact.is_file() or not expected or sha256_file(artifact) != expected:
            raise QPresError(f"Request {kind.upper()} artifact is missing or changed.")
        target = HTML_FORMAT_KEY if kind == "html" else PDF_FORMAT_KEY
        if report["formats"][target].get("artifact_sha256") != expected:
            raise QPresError(f"Request {kind.upper()} hash differs from its render report.")
    if request.get("pdf_input_html_sha256") != request.get("html_sha256"):
        raise QPresError("Request PDF provenance hash does not match the frozen HTML hash.")
    return source


def decide_review(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    request_number: int,
    decision: str,
    report_path: Path,
) -> dict[str, Any]:
    require_gate(root, slug)
    if decision not in {"reject", "approve"}:
        raise QPresError("Decision must be reject or approve.")
    state = load_state(root, slug)
    presentation = get_presentation(state, presentation_id)
    if presentation.get("status") != "review_requested":
        raise QPresError(f"Presentation is not awaiting review: {presentation.get('status')!r}")
    if presentation.get("current_request") != request_number:
        raise QPresError("Decision does not target the current review request.")
    assignment = check_assignment(root, slug, "worker2", presentation_id)
    if not assignment["ready"]:
        raise QPresError(f"worker2 assignment is not complete: {assignment['placeholders'][:8]}")

    request_path = _request_record(root, slug, presentation_id, request_number)
    expected_request_hash = presentation.get("current_request_record_sha256")
    if not expected_request_hash or not request_path.is_file():
        raise QPresError("Current review request integrity record is missing.")
    if sha256_file(request_path) != expected_request_hash:
        raise QPresError("Current review request record changed after submission.")
    request = read_json(request_path)
    source_snapshot = _validate_request_snapshot(root, request)

    review_dir = task_path(root, slug) / "workers" / "worker2" / "reviews" / presentation_id
    review_dir.mkdir(parents=True, exist_ok=True)
    report = ensure_within(report_path, review_dir, label="review report")
    if not report.is_file():
        raise QPresError(f"Review report does not exist: {report}")
    placeholders = text_placeholders(report)
    if placeholders:
        raise QPresError(f"Review report still contains placeholders: {placeholders[:8]}")
    if len(report.read_text(encoding="utf-8").strip()) < 500:
        raise QPresError("Review report is too short for a substantive independent review.")
    canonical_report = review_dir / f"review-request-{request_number:04d}.md"
    if report.resolve() != canonical_report.resolve():
        shutil.copy2(report, canonical_report)
    else:
        canonical_report = report

    decision_record: dict[str, Any] = {
        "schema_version": 2,
        "task_slug": slug,
        "presentation_id": presentation_id,
        "request_number": request_number,
        "decision": decision,
        "decided_utc": utc_now(),
        "source_manifest_sha256": request["source_manifest_sha256"],
        "review_report": relative_display(canonical_report, root),
        "review_report_sha256": sha256_file(canonical_report),
    }

    if decision == "reject":
        presentation["status"] = "changes_requested"
        presentation["current_request"] = request_number
        write_json_atomic(
            review_dir / f"decision-request-{request_number:04d}.json",
            decision_record,
        )
        save_state(root, slug, state)
        append_log(
            root,
            slug,
            actor="worker2",
            kind="review",
            presentation_id=presentation_id,
            message=f"Rejected review request {request_number}; substantive revisions required.",
            data={"report": relative_display(canonical_report, root)},
        )
        return decision_record

    approved_root = task_path(root, slug) / "workers" / "worker2" / "approved" / presentation_id
    approved_source = approved_root / "source"
    approved_build = approved_root / "build"
    if approved_source.exists():
        shutil.rmtree(approved_source)
    if approved_build.exists():
        shutil.rmtree(approved_build)
    copy_source_tree(source_snapshot, approved_source)
    approved_build.mkdir(parents=True, exist_ok=True)
    approved_manifest = directory_manifest(approved_source)
    if approved_manifest["sha256"] != request["source_manifest_sha256"]:
        raise QPresError("Approved source copy does not match the reviewed request snapshot.")
    shutil.copy2(canonical_report, approved_root / "REVIEW.md")
    shutil.copy2(
        root / request["render_report_path"], approved_root / "worker1-render-report.json"
    )
    approval = {
        **decision_record,
        "approved_source": relative_display(approved_source, root),
        "approved_source_manifest_sha256": approved_manifest["sha256"],
        "worker1_request": relative_display(request_path, root),
        "status": "content_approved",
    }
    write_json_atomic(approved_root / "approval.json", approval)
    approval_record_sha256 = sha256_file(approved_root / "approval.json")
    write_json_atomic(review_dir / f"decision-request-{request_number:04d}.json", approval)
    presentation["status"] = "content_approved"
    presentation["approved_request"] = request_number
    presentation["approval_record_sha256"] = approval_record_sha256
    presentation["current_request"] = request_number
    save_state(root, slug, state)
    append_log(
        root,
        slug,
        actor="worker2",
        kind="review",
        presentation_id=presentation_id,
        message=(
            f"Approved request {request_number} and created an immutable approved "
            "source snapshot."
        ),
        data={
            "approval": relative_display(approved_root / "approval.json", root),
            "source_sha256": approved_manifest["sha256"],
        },
    )
    return approval


def revoke_approval(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    reason: str,
) -> dict[str, Any]:
    require_gate(root, slug)
    state = load_state(root, slug)
    presentation = get_presentation(state, presentation_id)
    if presentation.get("status") != "content_approved":
        raise QPresError("Only a content-approved presentation can have approval revoked.")
    approved_root = task_path(root, slug) / "workers" / "worker2" / "approved" / presentation_id
    archive = approved_root.parent / f"{presentation_id}-revoked-{utc_now().replace(':', '')}"
    if approved_root.exists():
        approved_root.rename(archive)
    presentation["status"] = "changes_requested"
    presentation["approved_request"] = None
    presentation["approval_record_sha256"] = None
    save_state(root, slug, state)
    record = {
        "utc": utc_now(),
        "presentation_id": presentation_id,
        "reason": reason,
        "archive": relative_display(archive, root) if archive.exists() else None,
    }
    append_log(
        root,
        slug,
        actor="worker2",
        kind="warning",
        presentation_id=presentation_id,
        message="Revoked content approval because a semantic source change became necessary.",
        data=record,
    )
    return record


def finalize_review(root: Path, slug: str, presentation_id: str) -> dict[str, Any]:
    require_gate(root, slug)
    state = load_state(root, slug)
    presentation = get_presentation(state, presentation_id)
    if presentation.get("status") != "content_approved":
        raise QPresError("Finalization requires content_approved status.")
    task = task_path(root, slug)
    approved_root = task / "workers" / "worker2" / "approved" / presentation_id
    approval_path = approved_root / "approval.json"
    expected_approval_hash = presentation.get("approval_record_sha256")
    if not expected_approval_hash or not approval_path.is_file():
        raise QPresError("Approval integrity record is missing.")
    if sha256_file(approval_path) != expected_approval_hash:
        raise QPresError("Approval record changed after content approval.")
    approval = read_json(approval_path)
    approved_source = approved_root / "source"
    current_manifest = directory_manifest(approved_source)
    if current_manifest["sha256"] != approval.get("approved_source_manifest_sha256"):
        raise QPresError(
            "Approved source changed after content approval. Revoke approval and return to worker1."
        )
    render_report_path = approved_root / "build" / "render-report-worker2.json"
    render_report = read_json(render_report_path)
    _require_release_artifacts(render_report)
    if render_report.get("source_manifest_sha256") != current_manifest["sha256"]:
        raise QPresError("Final render report does not correspond to the approved source hash.")

    html = approved_root / "build" / f"{presentation_id}.html"
    pdf = approved_root / "build" / f"{presentation_id}.pdf"
    if not html.is_file() or not pdf.is_file():
        raise QPresError("Approved HTML or PDF artifact is missing.")
    for target, artifact in ((HTML_FORMAT_KEY, html), (PDF_FORMAT_KEY, pdf)):
        expected_artifact_hash = render_report["formats"][target].get("artifact_sha256")
        if not expected_artifact_hash or sha256_file(artifact) != expected_artifact_hash:
            raise QPresError(f"Approved {target} artifact changed after the final render.")
    html_check = _check_html(html)
    pdf_check = _check_pdf(pdf)
    if not html_check["ok"] or not pdf_check["ok"]:
        raise QPresError("Final artifacts no longer pass mechanical HTML/PDF validation.")
    approved_review = approved_root / "REVIEW.md"
    if (
        not approved_review.is_file()
        or sha256_file(approved_review) != approval.get("review_report_sha256")
    ):
        raise QPresError("Approved review report is missing or changed.")
    deliverable = task / "deliverables" / presentation_id
    if deliverable.exists():
        shutil.rmtree(deliverable)
    deliverable.mkdir(parents=True, exist_ok=True)
    shutil.copy2(html, deliverable / html.name)
    shutil.copy2(pdf, deliverable / pdf.name)
    copy_source_tree(approved_source, deliverable / "source")
    shutil.copy2(approved_root / "REVIEW.md", deliverable / "REVIEW.md")
    shutil.copy2(approval_path, deliverable / "approval.json")
    shutil.copy2(render_report_path, deliverable / "render-report.json")

    release = {
        "schema_version": 2,
        "task_slug": slug,
        "presentation_id": presentation_id,
        "title": presentation.get("title"),
        "finalized_utc": utc_now(),
        "task_confirmation_sha256": state.get("confirmed_task_sha256"),
        "approved_source_manifest_sha256": current_manifest["sha256"],
        "html": relative_display(deliverable / html.name, root),
        "html_sha256": sha256_file(deliverable / html.name),
        "pdf": relative_display(deliverable / pdf.name, root),
        "pdf_sha256": sha256_file(deliverable / pdf.name),
        "pdf_input_html_sha256": render_report["formats"][PDF_FORMAT_KEY][
            "input_html_sha256"
        ],
        "render_pipeline": render_report.get("pipeline"),
        "source": relative_display(deliverable / "source", root),
        "review": relative_display(deliverable / "REVIEW.md", root),
    }
    write_json_atomic(deliverable / "release.json", release)
    release_record_sha256 = sha256_file(deliverable / "release.json")

    presentation["status"] = "finalized"
    presentation["finalized_utc"] = release["finalized_utc"]
    presentation["artifacts"] = {
        "html": release["html"],
        "pdf": release["pdf"],
        "release": relative_display(deliverable / "release.json", root),
    }
    presentation["release_record_sha256"] = release_record_sha256
    remaining = [
        item
        for item in state.get("presentations", [])
        if item.get("status") != "finalized"
    ]
    if not remaining:
        state["phase"] = "complete"
    elif state.get("stop_mode") == "each":
        state["phase"] = "awaiting_user_continuation"
    else:
        state["phase"] = "working"
    save_state(root, slug, state)
    append_log(
        root,
        slug,
        actor="worker2",
        kind="review",
        presentation_id=presentation_id,
        message=(
            "Finalized approved Reveal.js HTML and its Chromium-printed PDF, "
            "then copied release artifacts to deliverables."
        ),
        data={"html": release["html"], "pdf": release["pdf"], "next_phase": state["phase"]},
    )
    return release


def review_status(root: Path, slug: str, presentation_id: str | None) -> dict[str, Any]:
    state = load_state(root, slug)
    items = state.get("presentations", [])
    if presentation_id:
        items = [get_presentation(state, presentation_id)]
    return {"task_slug": slug, "phase": state.get("phase"), "presentations": items}
