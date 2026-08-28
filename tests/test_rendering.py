from __future__ import annotations

import os
from pathlib import Path

import pytest
from pypdf import PdfWriter

from qpres.rendering import PDF_FORMAT_KEY, _check_html, render_presentation
from qpres.util import QPresError, sha256_file
from qpres.workers import initialize_workers

from .conftest import fill_placeholders, make_confirmed_task


def _write_fake_quarto(path: Path) -> None:
    path.write_text(
        """#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

if '--version' in sys.argv:
    print('quarto 0.0-test-double')
    raise SystemExit(0)

if len(sys.argv) < 5 or sys.argv[1] != 'render' or '--to' not in sys.argv:
    print('unsupported fake quarto invocation', file=sys.stderr)
    raise SystemExit(2)

entry = Path(sys.argv[2])
target = sys.argv[sys.argv.index('--to') + 1]
stem = entry.stem

if target != 'revealjs':
    print(f'unsupported target: {target}', file=sys.stderr)
    raise SystemExit(3)

body = '<section><h1>Test slide</h1><p>render pipeline</p></section>' * 80
Path(f'{stem}.html').write_text(
    '<!doctype html><html><body><div class="reveal"><div class="slides">'
    + body
    + '</div></div></body></html>',
    encoding='utf-8',
)
""",
        encoding="utf-8",
        newline="\n",
    )
    path.chmod(0o755)


def _fake_browser_print(
    _root: Path,
    html_path: Path,
    pdf_path: Path,
    *,
    timeout: int,
) -> dict[str, object]:
    assert timeout > 0
    assert html_path.is_file()
    writer = PdfWriter()
    for _ in range(12):
        writer.add_blank_page(width=960, height=540)
    writer.add_metadata({"/Title": "Fake Chromium artifact", "/Producer": "qpres test"})
    with pdf_path.open("wb") as handle:
        writer.write(handle)
    return {
        "backend": "test-double",
        "browser_version": "0.0-test",
        "load_mode": "test-double",
        "source_html_sha256": sha256_file(html_path),
        "readiness": {"slideCount": 12, "pdfSeparateFragments": False},
        "console_messages": [],
        "page_errors": [],
        "failed_requests": [],
    }


def test_render_pipeline_with_quarto_and_browser_test_doubles(
    project_root: Path, monkeypatch
) -> None:
    slug = make_confirmed_task(project_root)
    initialize_workers(project_root, slug, ["p01::完整单元"])
    task = project_root / "tasks" / slug
    fill_placeholders(
        task / "workers" / "worker1" / "assignments" / "p01" / "TASK-worker-1.md"
    )
    source = task / "workers" / "worker1" / "drafts" / "p01" / "source"
    fill_placeholders(source / "presentation.qmd", "经过填写的课程内容")

    fake_bin = project_root / "fake-bin"
    fake_bin.mkdir()
    fake_quarto = fake_bin / "quarto"
    _write_fake_quarto(fake_quarto)
    monkeypatch.setenv("PATH", str(fake_bin) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.setattr("qpres.rendering.print_revealjs_pdf", _fake_browser_print)

    report = render_presentation(
        project_root,
        slug,
        "p01",
        stage="worker1",
        source_override=None,
        format_choice="both",
        entry_name="presentation.qmd",
        timeout=30,
    )

    assert report["success"] is True
    assert report["formats"]["revealjs"]["check"]["ok"] is True
    assert report["formats"][PDF_FORMAT_KEY]["check"]["ok"] is True
    assert (
        report["formats"][PDF_FORMAT_KEY]["input_html_sha256"]
        == report["formats"]["revealjs"]["artifact_sha256"]
    )
    build = task / "workers" / "worker1" / "drafts" / "p01" / "build"
    assert (build / "p01.html").stat().st_size > 2000
    assert (build / "p01.pdf").stat().st_size > 1000
    assert sha256_file(build / "p01.html") == report["formats"][PDF_FORMAT_KEY][
        "input_html_sha256"
    ]


def test_render_rejects_a_pdf_printer_hash_mismatch(
    project_root: Path, monkeypatch
) -> None:
    slug = make_confirmed_task(project_root)
    initialize_workers(project_root, slug, ["p01::完整单元"])
    task = project_root / "tasks" / slug
    fill_placeholders(
        task / "workers" / "worker1" / "assignments" / "p01" / "TASK-worker-1.md"
    )
    source = task / "workers" / "worker1" / "drafts" / "p01" / "source"
    fill_placeholders(source / "presentation.qmd", "经过填写的课程内容")

    fake_bin = project_root / "fake-bin"
    fake_bin.mkdir()
    _write_fake_quarto(fake_bin / "quarto")
    monkeypatch.setenv("PATH", str(fake_bin) + os.pathsep + os.environ.get("PATH", ""))

    def wrong_hash_printer(
        root: Path,
        html_path: Path,
        pdf_path: Path,
        *,
        timeout: int,
    ) -> dict[str, object]:
        result = _fake_browser_print(
            root,
            html_path,
            pdf_path,
            timeout=timeout,
        )
        result["source_html_sha256"] = "0" * 64
        return result

    monkeypatch.setattr("qpres.rendering.print_revealjs_pdf", wrong_hash_printer)
    with pytest.raises(QPresError, match="Render did not pass mechanical checks"):
        render_presentation(
            project_root,
            slug,
            "p01",
            stage="worker1",
            source_override=None,
            format_choice="both",
            entry_name="presentation.qmd",
            timeout=30,
        )

    report_path = (
        task
        / "workers"
        / "worker1"
        / "drafts"
        / "p01"
        / "build"
        / "render-report-worker1.json"
    )
    report_text = report_path.read_text(encoding="utf-8")
    assert "PDF input HTML hash different" in report_text


def test_html_validation_rejects_nonembedded_resources(tmp_path: Path) -> None:
    html = tmp_path / "slides.html"
    html.write_text(
        "<!doctype html><html><body><div class='reveal'>"
        + ("<section>content</section>" * 100)
        + "<img src='https://example.invalid/image.png'>"
        + "</div></body></html>",
        encoding="utf-8",
    )
    result = _check_html(html)
    assert result["ok"] is False
    assert result["unresolved_resource_count"] == 1


def test_render_rejects_source_symlinks(project_root: Path) -> None:
    slug = make_confirmed_task(project_root)
    initialize_workers(project_root, slug, ["p01::完整单元"])
    task = project_root / "tasks" / slug
    fill_placeholders(
        task / "workers" / "worker1" / "assignments" / "p01" / "TASK-worker-1.md"
    )
    source = task / "workers" / "worker1" / "drafts" / "p01" / "source"
    fill_placeholders(source / "presentation.qmd", "经过填写的课程内容")
    outside = project_root / "outside.txt"
    outside.write_text("must not be copied into the presentation snapshot", encoding="utf-8")
    (source / "linked-secret.txt").symlink_to(outside)

    with pytest.raises(QPresError, match="may not contain symlinks"):
        render_presentation(
            project_root,
            slug,
            "p01",
            stage="worker1",
            source_override=None,
            format_choice="both",
            entry_name="presentation.qmd",
            timeout=30,
        )
