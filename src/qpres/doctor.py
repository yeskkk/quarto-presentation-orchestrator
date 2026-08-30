from __future__ import annotations

import importlib.metadata
import os
import platform
import sys
import tomllib
from pathlib import Path
from typing import Any

from qpres.browser_pdf import browser_status
from qpres.util import executable, run_command, virtualenv_python

REASONING_EFFORTS = {"minimal", "low", "medium", "high", "xhigh"}
EXPECTED_AGENT_ROLES = {
    "lesson-author",
    "deck-integrator",
    "specialist-reviewer",
    "review-coordinator",
    "release-coordinator",
}
AGENT_GLOBAL_KEYS = {
    "enabled",
    "max_concurrent_threads_per_session",
    "max_threads",
    "default_subagent_model",
    "default_subagent_reasoning_effort",
    "interrupt_message",
}
SANDBOX_MODES = {"read-only", "workspace-write", "danger-full-access"}


def _binary_check(name: str, root: Path, args: list[str] | None = None) -> dict[str, Any]:
    path = executable(name, root)
    result: dict[str, Any] = {"name": name, "found": bool(path), "path": path, "version": None}
    if path and args is not None:
        process = run_command([path, *args], timeout=30)
        version_text = (process.stdout or process.stderr).strip().splitlines()
        result["version"] = version_text[0] if version_text else None
        result["returncode"] = process.returncode
    return result


def _read_toml(path: Path, errors: list[str]) -> dict[str, Any] | None:
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
    except FileNotFoundError:
        errors.append(f"Missing Codex configuration file: {path}")
        return None
    except tomllib.TOMLDecodeError as exc:
        errors.append(f"Invalid TOML in {path}: {exc}")
        return None
    if not isinstance(data, dict):
        errors.append(f"Codex configuration is not a TOML table: {path}")
        return None
    return data


def _validate_effort(value: Any, *, label: str, errors: list[str]) -> None:
    if value is None:
        return
    if value not in REASONING_EFFORTS:
        errors.append(f"{label} has unsupported reasoning effort {value!r}.")


def validate_codex_configuration(root: Path) -> dict[str, Any]:
    """Validate the project-scoped Codex layer and custom logical-role files."""

    errors: list[str] = []
    warnings: list[str] = []
    config_path = root / ".codex" / "config.toml"
    config = _read_toml(config_path, errors)
    role_files: dict[str, Any] = {}
    if config is None:
        return {
            "ok": False,
            "path": str(config_path),
            "errors": errors,
            "warnings": warnings,
            "roles": role_files,
        }

    model = config.get("model")
    if not isinstance(model, str) or not model.strip():
        errors.append(".codex/config.toml must define a nonempty default model.")
    _validate_effort(
        config.get("model_reasoning_effort"),
        label=".codex/config.toml",
        errors=errors,
    )
    for integer_key in ("project_doc_max_bytes", "model_auto_compact_token_limit"):
        value = config.get(integer_key)
        if value is not None and (not isinstance(value, int) or value <= 0):
            errors.append(f"{integer_key} must be a positive integer when present.")

    agents = config.get("agents")
    if not isinstance(agents, dict):
        errors.append(".codex/config.toml must contain an [agents] table.")
        agents = {}
    if agents.get("enabled") is False:
        errors.append("Multi-agent support is disabled, but this workflow requires it.")
    limit = agents.get("max_concurrent_threads_per_session")
    if not isinstance(limit, int) or limit <= 0:
        errors.append("agents.max_concurrent_threads_per_session must be a positive integer.")
    if "max_threads" in agents:
        warnings.append(
            "agents.max_threads is a legacy alias; use max_concurrent_threads_per_session."
        )
    default_model = agents.get("default_subagent_model")
    if not isinstance(default_model, str) or not default_model.strip():
        errors.append("agents.default_subagent_model must be a nonempty string.")
    _validate_effort(
        agents.get("default_subagent_reasoning_effort"),
        label="agents.default_subagent_reasoning_effort",
        errors=errors,
    )

    configured_roles = {
        key for key, value in agents.items() if key not in AGENT_GLOBAL_KEYS and isinstance(value, dict)
    }
    missing_roles = sorted(EXPECTED_AGENT_ROLES - configured_roles)
    extra_roles = sorted(configured_roles - EXPECTED_AGENT_ROLES)
    if missing_roles:
        errors.append(f"Codex configuration is missing logical roles: {missing_roles}.")
    if extra_roles:
        warnings.append(f"Codex configuration contains additional logical roles: {extra_roles}.")

    codex_root = (root / ".codex").resolve()
    for role in sorted(configured_roles):
        entry = agents[role]
        config_file = entry.get("config_file")
        role_result: dict[str, Any] = {
            "config_file": config_file,
            "path": None,
            "ok": False,
            "errors": [],
            "warnings": [],
        }
        role_files[role] = role_result
        if not isinstance(entry.get("description"), str) or not entry["description"].strip():
            role_result["errors"].append("The [agents.<role>] description is missing.")
        if not isinstance(config_file, str) or not config_file.strip():
            role_result["errors"].append("config_file is missing.")
            errors.append(f"Role {role!r} does not define config_file.")
            continue
        role_path = (config_path.parent / config_file).resolve()
        role_result["path"] = str(role_path)
        if codex_root != role_path and codex_root not in role_path.parents:
            role_result["errors"].append("config_file escapes the project .codex directory.")
            errors.append(f"Role {role!r} config_file escapes .codex: {role_path}")
            continue
        role_config = _read_toml(role_path, role_result["errors"])
        if role_config is None:
            errors.append(f"Role {role!r} has no readable custom-agent configuration.")
            continue
        if role_config.get("name") != role:
            role_result["errors"].append(
                f"name must equal the configured role {role!r}, got {role_config.get('name')!r}."
            )
        for key in ("description", "developer_instructions", "model"):
            if not isinstance(role_config.get(key), str) or not role_config[key].strip():
                role_result["errors"].append(f"{key} must be a nonempty string.")
        if "model_reasoning_effort" in role_config:
            _validate_effort(
                role_config.get("model_reasoning_effort"),
                label=f"role {role}",
                errors=role_result["errors"],
            )
            role_result["warnings"].append(
                "This role pins model_reasoning_effort and will override the task-specific spawn effort."
            )
        sandbox = role_config.get("sandbox_mode")
        if sandbox is not None and sandbox not in SANDBOX_MODES:
            role_result["errors"].append(f"Unsupported sandbox_mode {sandbox!r}.")
        role_result["ok"] = not role_result["errors"]
        if role_result["errors"]:
            errors.append(f"Role {role!r} configuration is invalid: {role_result['errors']}")
        warnings.extend(f"Role {role!r}: {item}" for item in role_result["warnings"])

    return {
        "ok": not errors,
        "path": str(config_path),
        "errors": errors,
        "warnings": warnings,
        "default_model": model,
        "default_reasoning_effort": config.get("model_reasoning_effort"),
        "default_subagent_reasoning_effort": agents.get(
            "default_subagent_reasoning_effort"
        ),
        "max_concurrent_threads_per_session": limit,
        "roles": role_files,
    }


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
    codex_config = validate_codex_configuration(root)
    required = {
        "python>=3.11": sys.version_info >= (3, 11),
        "codex": binaries["codex"]["found"],
        "codex_config": codex_config["ok"],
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
            "codex_config",
            "quarto",
            "jupyter",
            "playwright",
            "chromium_pdf",
            "pdftotext",
        )
        if not required[key]
    ]
    warnings: list[str] = list(codex_config["warnings"])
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
            "in_project_venv": Path(sys.prefix).resolve() == (root / ".venv").resolve(),
        },
        "packages": packages,
        "binaries": binaries,
        "browser": browser,
        "codex_config": codex_config,
    }
