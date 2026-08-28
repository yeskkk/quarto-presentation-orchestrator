from __future__ import annotations

import os
from pathlib import Path

import pytest

from qpres.rendering import _check_html, render_presentation
from qpres.util import QPresError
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

if target == 'revealjs':
    body = '<section><h1>Test slide</h1><p>render pipeline</p></section>' * 80
    Path(f'{stem}.html').write_text(
        '<!doctype html><html><body><div class="reveal"><div class="slides">'
        + body
        + '</div></div></body></html>',
        encoding='utf-8',
    )
elif target == 'beamer':
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(12):
        writer.add_blank_page(width=960, height=540)
    writer.add_metadata({'/Title': 'Fake Quarto integration artifact', '/Producer': 'qpres test'})
    with Path(f'{stem}.pdf').open('wb') as handle:
        writer.write(handle)
else:
    print(f'unsupported target: {target}', file=sys.stderr)
    raise SystemExit(3)
""",
        encoding="utf-8",
        newline="\n",
    )
    path.chmod(0o755)


def test_render_pipeline_with_quarto_test_double(project_root: Path, monkeypatch) -> None:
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
    assert report["formats"]["beamer"]["check"]["ok"] is True
    build = task / "workers" / "worker1" / "drafts" / "p01" / "build"
    assert (build / "p01.html").stat().st_size > 2000
    assert (build / "p01.pdf").stat().st_size > 1000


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
