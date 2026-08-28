from __future__ import annotations

import importlib.metadata
import os
import platform
import sys
from pathlib import Path
from typing import Any

from qpres.util import executable, run_command, virtualenv_python


def _binary_check(name: str, root: Path, args: list[str] | None = None) -> dict[str, Any]:
    path = executable(name, root)
    result: dict[str, Any] = {"name": name, "found": bool(path), "path": path, "version": None}
    if path and args is not None:
        process = run_command([path, *args], timeout=30)
        version_text = (process.stdout or process.stderr).strip().splitlines()
        result["version"] = version_text[0] if version_text else None
        result["returncode"] = process.returncode
    return result


def doctor_report(root: Path) -> dict[str, Any]:
    packages: dict[str, Any] = {}
    for package in [
        "quarto-presentation-orchestrator",
        "jupyter",
        "matplotlib",
        "numpy",
        "pandas",
        "plotly",
        "pypdf",
        "PyMuPDF",
        "pytesseract",
    ]:
        try:
            packages[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            packages[package] = None

    binaries = {
        "codex": _binary_check("codex", root, ["--version"]),
        "quarto": _binary_check("quarto", root, ["--version"]),
        "pdftotext": _binary_check("pdftotext", root, ["-v"]),
        "tesseract": _binary_check("tesseract", root, ["--version"]),
        "xelatex": _binary_check("xelatex", root, ["--version"]),
        "lualatex": _binary_check("lualatex", root, ["--version"]),
        "git": _binary_check("git", root, ["--version"]),
    }
    required = {
        "python>=3.11": sys.version_info >= (3, 11),
        "codex": binaries["codex"]["found"],
        "quarto": binaries["quarto"]["found"],
        "jupyter": packages["jupyter"] is not None,
        "latex": binaries["xelatex"]["found"] or binaries["lualatex"]["found"],
        "pdftotext": binaries["pdftotext"]["found"],
        "tesseract_optional": binaries["tesseract"]["found"],
    }
    blockers = [
        key
        for key in ("python>=3.11", "codex", "quarto", "jupyter", "latex", "pdftotext")
        if not required[key]
    ]
    warnings: list[str] = []
    if not binaries["tesseract"]["found"]:
        warnings.append("Tesseract is absent; sparse/scanned PDFs cannot use OCR fallback.")
    if virtualenv_python(root) is None:
        warnings.append("Project .venv was not found; run scripts/bootstrap.py.")
    if os.environ.get("QUARTO_PYTHON"):
        warnings.append(f"QUARTO_PYTHON is externally set to {os.environ['QUARTO_PYTHON']!r}.")
    return {
        "ok": not blockers,
        "blockers": blockers,
        "warnings": warnings,
        "root": str(root),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": {
            "version": sys.version.split()[0],
            "executable": sys.executable,
            "in_project_venv": virtualenv_python(root) == Path(sys.executable).resolve(),
        },
        "packages": packages,
        "binaries": binaries,
    }
