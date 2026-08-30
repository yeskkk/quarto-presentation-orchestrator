from __future__ import annotations

from pathlib import Path

import qpres.doctor as doctor_module
import qpres.inspection as inspection_module
from qpres.inspection import inspect_artifacts

from .conftest import write_valid_html, write_valid_pdf


def test_inspection_records_no_screenshots(project_root: Path, tmp_path: Path, monkeypatch) -> None:
    html = tmp_path / "deck.html"
    pdf = tmp_path / "deck.pdf"
    write_valid_html(html)
    write_valid_pdf(pdf)
    monkeypatch.setattr(
        inspection_module,
        "_browser_dom_check",
        lambda root, html, timeout: {
            "ok": True,
            "errors": [],
            "warnings": [],
            "screenshots_used": False,
        },
    )
    result = inspect_artifacts(project_root, html, pdf)
    assert result["ok"] is True
    assert result["screenshots_used"] is False
    assert "screenshots_used" in result["html_dom"]


def test_doctor_accepts_quarto_and_chromium_backend(project_root: Path, monkeypatch) -> None:
    available = {"codex", "quarto", "pdftotext", "tesseract", "git"}

    def fake_binary(name: str, root: Path, args=None):
        return {
            "name": name,
            "found": name in available,
            "path": f"/fake/{name}" if name in available else None,
            "version": "test",
        }

    monkeypatch.setattr(doctor_module, "_binary_check", fake_binary)
    monkeypatch.setattr(doctor_module.importlib.metadata, "version", lambda package: "test")
    monkeypatch.setattr(
        doctor_module,
        "browser_status",
        lambda root, launch=True: {
            "available": True,
            "launch_ok": True,
            "executable": "/fake/chromium",
            "error": None,
        },
    )
    report = doctor_module.doctor_report(project_root)
    assert report["ok"] is True
    assert "chromium_pdf" not in report["blockers"]


def test_codex_configuration_supports_task_specific_spawn_effort(project_root: Path) -> None:
    report = doctor_module.validate_codex_configuration(project_root)
    assert report["ok"] is True
    assert report["default_reasoning_effort"] == "medium"
    assert report["default_subagent_reasoning_effort"] == "medium"
    assert set(report["roles"]) == {
        "lesson-author",
        "deck-integrator",
        "specialist-reviewer",
        "review-coordinator",
        "release-coordinator",
    }
    assert all(
        not any("pins model_reasoning_effort" in warning for warning in role["warnings"])
        for role in report["roles"].values()
    )


def test_codex_configuration_rejects_invalid_role_effort(project_root: Path) -> None:
    role = project_root / ".codex" / "agents" / "lesson-author.toml"
    role.write_text(role.read_text(encoding="utf-8") + '\nmodel_reasoning_effort = "impossible"\n')
    report = doctor_module.validate_codex_configuration(project_root)
    assert report["ok"] is False
    assert any("unsupported reasoning effort" in error for error in report["errors"])
