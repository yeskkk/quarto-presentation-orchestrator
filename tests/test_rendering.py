from __future__ import annotations

import os
import sys
from pathlib import Path

from pypdf import PdfWriter

from qpres.rendering import render_presentation

from .conftest import (
    complete_all_lessons,
    initialize_test_workflow,
    make_confirmed_task,
    prepare_integration_evidence,
)


def _write_fake_quarto(path: Path) -> None:
    path.write_text(
        f"#!{sys.executable}\n"
        + '''from pathlib import Path
import sys
if '--version' in sys.argv:
    print('quarto test')
    raise SystemExit(0)
entry = Path(sys.argv[2])
body = ''.join(
    f'<section id="slide-{i}"><h2>课程内容 {i}</h2><p>' + '可理解文本。' * 30 + '</p></section>'
    for i in range(1, 10)
)
Path(f'{entry.stem}.html').write_text(
    '<!doctype html><html><head><meta charset="utf-8"><title>Test</title></head>'
    '<body><div class="reveal"><div class="slides">' + body + '</div></div></body></html>',
    encoding='utf-8'
)
''',
        encoding="utf-8",
    )
    path.chmod(0o755)


def _fake_print(_root: Path, html: Path, pdf: Path, *, timeout: int) -> dict[str, object]:
    assert html.is_file() and timeout > 0
    writer = PdfWriter()
    for _ in range(6):
        writer.add_blank_page(width=960, height=540)
    with pdf.open("wb") as handle:
        writer.write(handle)
    return {
        "backend": "test",
        "browser_version": "test",
        "load_mode": "about-blank-print-pdf-with-injected-base-and-blocked-network",
        "network_policy": "offline",
        "readiness": {"slideCount": 9},
        "console_messages": [],
        "page_errors": [],
        "failed_requests": [],
        "errors": [],
    }


def test_render_once_to_html_then_current_html_to_pdf_without_hashes(
    project_root: Path, monkeypatch
) -> None:
    slug = make_confirmed_task(project_root)
    initialize_test_workflow(project_root, slug)
    complete_all_lessons(project_root, slug)
    prepare_integration_evidence(project_root, slug)
    fake_bin = project_root / "fake-bin"
    fake_bin.mkdir()
    _write_fake_quarto(fake_bin / "quarto")
    monkeypatch.setenv("PATH", str(fake_bin) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.setattr("qpres.rendering.print_revealjs_pdf", _fake_print)

    report = render_presentation(
        project_root,
        slug,
        "p01",
        stage="integration",
        source_override=None,
        format_choice="both",
        entry_name="presentation.qmd",
        timeout=30,
    )
    assert report["success"] is True
    assert report["formats"]["chromium_pdf"]["printed_from_current_render"] is True
    assert report["screenshots_used"] is False
    serialized = str(report).lower()
    assert "sha256" not in serialized
    assert "artifact_hash" not in serialized


def test_browser_context_uses_about_blank_print_mode_and_injected_base() -> None:
    from qpres.browser_pdf import (
        BROWSER_BASE_HREF,
        PRINT_DOCUMENT_URL,
        html_with_browser_base,
    )

    assert PRINT_DOCUMENT_URL == "about:blank?print-pdf"
    rendered = html_with_browser_base("<!doctype html><html><head><title>x</title></head><body></body></html>")
    assert f'<base href="{BROWSER_BASE_HREF}">' in rendered
    replaced = html_with_browser_base(
        "<!doctype html><html><head><base href='https://remote.invalid/'><title>x</title></head></html>"
    )
    assert replaced.count("<base ") == 1
    assert BROWSER_BASE_HREF in replaced
    assert "remote.invalid" not in replaced
