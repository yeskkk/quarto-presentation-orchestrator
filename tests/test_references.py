from __future__ import annotations

from pathlib import Path

import fitz

from qpres.references import ingest_reference

from .conftest import make_confirmed_task


def test_plain_reference_is_shared_and_indexed(project_root: Path, tmp_path: Path) -> None:
    slug = make_confirmed_task(project_root)
    source = tmp_path / "reference.md"
    source.write_text("# A reference\n\nSome mathematical content.", encoding="utf-8")
    metadata = ingest_reference(
        project_root,
        slug,
        str(source),
        name=None,
        ocr_mode="auto",
        max_pages=10,
    )
    assert (project_root / metadata["original_path"]).exists()
    text = project_root / metadata["text_path"]
    assert "mathematical content" in text.read_text(encoding="utf-8")
    assert "reference.md" in (project_root / "tasks" / slug / "downloads" / "INDEX.md").read_text(
        encoding="utf-8"
    )


def test_pdf_reference_is_extracted_to_shared_text(project_root: Path, tmp_path: Path) -> None:
    slug = make_confirmed_task(project_root)
    source = tmp_path / "reference.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "A theorem about reproducible mathematical presentations.")
    document.save(source)
    document.close()

    metadata = ingest_reference(
        project_root,
        slug,
        str(source),
        name=None,
        ocr_mode="never",
        max_pages=10,
    )
    text = (project_root / metadata["text_path"]).read_text(encoding="utf-8")
    assert "reproducible mathematical presentations" in text
    assert metadata["extraction"]["selected_method"] in {"pdftotext", "pypdf"}
