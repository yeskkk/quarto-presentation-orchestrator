from __future__ import annotations

from pathlib import Path

from qpres.util import directory_manifest


def test_manifest_ignores_generated_outputs(tmp_path: Path) -> None:
    (tmp_path / "presentation.qmd").write_text("content", encoding="utf-8")
    first = directory_manifest(tmp_path)["sha256"]
    (tmp_path / "presentation.html").write_text("generated", encoding="utf-8")
    (tmp_path / "presentation.pdf").write_bytes(b"generated")
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "noise.txt").write_text("noise", encoding="utf-8")
    second = directory_manifest(tmp_path)["sha256"]
    assert first == second
