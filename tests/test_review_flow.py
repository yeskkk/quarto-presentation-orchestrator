from __future__ import annotations

import json
from pathlib import Path

import pytest
from pypdf import PdfWriter

from qpres.audit import audit_task
from qpres.rendering import PDF_FORMAT_KEY, RENDER_PIPELINE
from qpres.review import decide_review, finalize_review, request_review
from qpres.state import load_state
from qpres.util import QPresError, directory_manifest, sha256_file, write_json_atomic
from qpres.workers import initialize_workers

from .conftest import fill_placeholders, make_confirmed_task


def _write_valid_html(path: Path, marker: str) -> None:
    slides = f"<section><h1>{marker}</h1><p>完整离线内容</p></section>" * 100
    path.write_text(
        "<!doctype html><html><body><div class='reveal'><div class='slides'>"
        f"{slides}</div></div></body></html>",
        encoding="utf-8",
    )


def _write_valid_pdf(path: Path) -> None:
    writer = PdfWriter()
    for _ in range(12):
        writer.add_blank_page(width=960, height=540)
    writer.add_metadata({"/Title": "Review flow test"})
    with path.open("wb") as handle:
        writer.write(handle)


def _prepare_worker1_render(root: Path, slug: str, presentation_id: str) -> None:
    task = root / "tasks" / slug
    source = task / "workers" / "worker1" / "drafts" / presentation_id / "source"
    build = source.parent / "build"
    fill_placeholders(source / "presentation.qmd", "具体课件内容")
    self_check = source.parent / "SELF-CHECK.md"
    fill_placeholders(self_check, "已逐页检查 HTML 与 PDF，公式、图形、引用和版面均符合要求。")
    self_check.write_text(
        self_check.read_text(encoding="utf-8") + ("\n详细检查记录。" * 80),
        encoding="utf-8",
    )
    manifest = directory_manifest(source)
    build.mkdir(parents=True, exist_ok=True)
    html = build / f"{presentation_id}.html"
    pdf = build / f"{presentation_id}.pdf"
    _write_valid_html(html, "worker1")
    _write_valid_pdf(pdf)
    report = {
        "success": True,
        "source_manifest_sha256": manifest["sha256"],
        "pipeline": RENDER_PIPELINE,
        "formats": {
            "revealjs": {"check": {"ok": True}, "artifact_sha256": sha256_file(html)},
            PDF_FORMAT_KEY: {
                "check": {"ok": True},
                "artifact_sha256": sha256_file(pdf),
                "input_html_sha256": sha256_file(html),
            },
        },
    }
    write_json_atomic(build / "render-report-worker1.json", report)


def test_review_request_rejects_pdf_from_a_different_html(project_root: Path) -> None:
    slug = make_confirmed_task(project_root)
    initialize_workers(project_root, slug, ["p01::完整单元"])
    task = project_root / "tasks" / slug
    fill_placeholders(
        task / "workers" / "worker1" / "assignments" / "p01" / "TASK-worker-1.md"
    )
    _prepare_worker1_render(project_root, slug, "p01")

    report_path = (
        task
        / "workers"
        / "worker1"
        / "drafts"
        / "p01"
        / "build"
        / "render-report-worker1.json"
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["formats"][PDF_FORMAT_KEY]["input_html_sha256"] = "0" * 64
    write_json_atomic(report_path, report)

    with pytest.raises(QPresError, match="PDF provenance check failed"):
        request_review(
            project_root,
            slug,
            "p01",
            source_override=None,
            self_check_override=None,
        )


def test_review_snapshot_approval_and_release(project_root: Path) -> None:
    slug = make_confirmed_task(project_root, stop_mode="all")
    initialize_workers(project_root, slug, ["p01::完整单元"])
    task = project_root / "tasks" / slug
    fill_placeholders(
        task / "workers" / "worker1" / "assignments" / "p01" / "TASK-worker-1.md"
    )
    fill_placeholders(
        task / "workers" / "worker2" / "assignments" / "p01" / "TASK-worker-2.md"
    )
    _prepare_worker1_render(project_root, slug, "p01")

    request = request_review(
        project_root,
        slug,
        "p01",
        source_override=None,
        self_check_override=None,
    )
    assert request["request_number"] == 1
    snapshot = project_root / request["source_path"]
    assert snapshot.exists()

    review_dir = task / "workers" / "worker2" / "reviews" / "p01"
    report = review_dir / "review.md"
    report.write_text(
        "# Independent review\n\n"
        + ("已核对正确性、参考文献、听众适配、HTML 与 PDF 版面；没有遗留的实质问题。\n" * 30),
        encoding="utf-8",
    )
    request_record = (
        task
        / "workers"
        / "worker1"
        / "requests"
        / "p01"
        / "request-0001"
        / "request.json"
    )
    original_request = request_record.read_text(encoding="utf-8")
    request_record.write_text(original_request + "\n", encoding="utf-8")
    with pytest.raises(QPresError, match="record changed after submission"):
        decide_review(
            project_root,
            slug,
            "p01",
            request_number=1,
            decision="approve",
            report_path=report,
        )
    request_record.write_text(original_request, encoding="utf-8")
    approval = decide_review(
        project_root,
        slug,
        "p01",
        request_number=1,
        decision="approve",
        report_path=report,
    )
    assert approval["status"] == "content_approved"

    approved = task / "workers" / "worker2" / "approved" / "p01"
    approved_manifest = directory_manifest(approved / "source")
    (approved / "build").mkdir(parents=True, exist_ok=True)
    approved_html = approved / "build" / "p01.html"
    approved_pdf = approved / "build" / "p01.pdf"
    _write_valid_html(approved_html, "approved")
    _write_valid_pdf(approved_pdf)
    write_json_atomic(
        approved / "build" / "render-report-worker2.json",
        {
            "success": True,
            "source_manifest_sha256": approved_manifest["sha256"],
            "pipeline": RENDER_PIPELINE,
            "formats": {
                "revealjs": {
                    "check": {"ok": True},
                    "artifact_sha256": sha256_file(approved_html),
                },
                PDF_FORMAT_KEY: {
                    "check": {"ok": True},
                    "artifact_sha256": sha256_file(approved_pdf),
                    "input_html_sha256": sha256_file(approved_html),
                },
            },
        },
    )
    approval_path = approved / "approval.json"
    original_approval = approval_path.read_text(encoding="utf-8")
    approval_path.write_text(original_approval + "\n", encoding="utf-8")
    with pytest.raises(QPresError, match="Approval record changed"):
        finalize_review(project_root, slug, "p01")
    approval_path.write_text(original_approval, encoding="utf-8")
    release = finalize_review(project_root, slug, "p01")
    assert (project_root / release["html"]).exists()
    assert (project_root / release["pdf"]).exists()
    assert load_state(project_root, slug)["phase"] == "complete"
    assert audit_task(project_root, slug)["ok"] is True
