from __future__ import annotations

import os
from pathlib import Path

import pytest

from qpres.util import directory_inventory, virtualenv_python


def test_inventory_is_noncryptographic(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    inventory = directory_inventory(tmp_path)
    assert inventory["file_count"] == 1
    assert "sha" not in str(inventory).lower()
    assert "hash" not in str(inventory).lower()


@pytest.mark.skipif(os.name == "nt", reason="POSIX virtualenv symlink regression")
def test_virtualenv_python_preserves_venv_path(tmp_path: Path) -> None:
    base = tmp_path / "base" / "python3"
    base.parent.mkdir()
    base.touch()
    venv = tmp_path / ".venv" / "bin" / "python"
    venv.parent.mkdir(parents=True)
    venv.symlink_to(base)
    assert virtualenv_python(tmp_path) == venv.absolute()
