from __future__ import annotations

import importlib.metadata
import os
import platform
import sys
from pathlib import Path
from typing import Any

from qpres.browser_pdf import browser_status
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
        "playwright",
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
        "git": _binary_check("git", root, ["--version"]),
    }
    browser = browser_status(root, launch=True)
    required = {
        "python>=3.11": sys.version_info >= (3, 11),
        "codex": binaries["codex"]["found"],
        "quarto": binaries["quarto"]["found"],
        "jupyter": packages["jupyter"] is not None,
        "playwright": packages["playwright"] is not None,
        "chromium_pdf": browser["launch_ok"],
        "pdftotext": binaries["pdftotext"]["found"],
        "tesseract_optional": binaries["tesseract"]["found"],
    }
    blockers = [
        key
        for key in (
            "python>=3.11",
            "codex",
            "quarto",
            "jupyter",
            "playwright",
            "chromium_pdf",
            "pdftotext",
        )
        if not required[key]
    ]
    warnings: list[str] = []
    if not binaries["tesseract"]["found"]:
        warnings.append("Tesseract is absent; sparse/scanned PDFs cannot use OCR fallback.")
    if virtualenv_python(root) is None:
        warnings.append("Project .venv was not found; run scripts/bootstrap.py.")
    if os.environ.get("QUARTO_PYTHON"):
        warnings.append(f"QUARTO_PYTHON is externally set to {os.environ['QUARTO_PYTHON']!r}.")
    if not browser["launch_ok"]:
        warnings.append(
            "The Chromium PDF backend could not launch. Run `qpres browser install`; on a "
            "supported Linux host, `qpres browser install --with-deps` may also be needed."
        )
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
        "browser": browser,
    }
