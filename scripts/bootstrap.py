#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import venv
from datetime import UTC, datetime
from pathlib import Path


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def venv_python(root: Path) -> Path:
    if os.name == "nt":
        return root / ".venv" / "Scripts" / "python.exe"
    return root / ".venv" / "bin" / "python"


def run(command: list[str], cwd: Path, *, env: dict[str, str] | None = None) -> int:
    print("+", " ".join(str(part) for part in command), flush=True)
    completed = subprocess.run(command, cwd=cwd, env=env, check=False)
    return completed.returncode


def require(command: list[str], cwd: Path, *, env: dict[str, str] | None = None) -> None:
    returncode = run(command, cwd, env=env)
    if returncode:
        raise SystemExit(returncode)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create .venv, install qpres dependencies, and provision Chromium."
    )
    parser.add_argument("--recreate", action="store_true")
    parser.add_argument("--no-dev", action="store_true")
    parser.add_argument("--skip-pip-upgrade", action="store_true")
    parser.add_argument("--skip-browser-install", action="store_true")
    parser.add_argument(
        "--browser-with-deps",
        action="store_true",
        help="Ask Playwright to install Chromium and supported Linux system dependencies.",
    )
    parser.add_argument("--no-doctor", action="store_true")
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    if sys.version_info < (3, 11):
        raise SystemExit("Python 3.11 or newer is required.")
    environment = root / ".venv"
    if args.recreate and environment.exists():
        import shutil

        shutil.rmtree(environment)
    if not environment.exists():
        print(f"Creating virtual environment at {environment}")
        venv.EnvBuilder(with_pip=True, clear=False, symlinks=os.name != "nt").create(environment)

    python = venv_python(root)
    if not python.exists():
        raise SystemExit(f"Virtual-environment Python was not created: {python}")
    if not args.skip_pip_upgrade:
        require(
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--upgrade",
                "pip",
                "setuptools",
                "wheel",
            ],
            root,
        )
    target = ".[dev]" if not args.no_dev else "."
    require([str(python), "-m", "pip", "install", "--editable", target], root)

    browser_env = os.environ.copy()
    browser_env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(root / ".playwright-browsers"))
    browser_install_ok: bool | None = None
    browser_install_command: list[str] | None = None
    if not args.skip_browser_install:
        browser_install_command = [str(python), "-m", "playwright", "install"]
        if args.browser_with_deps:
            browser_install_command.append("--with-deps")
        browser_install_command.append("chromium")
        browser_install_ok = run(browser_install_command, root, env=browser_env) == 0
        if not browser_install_ok:
            print(
                "WARNING: Playwright Chromium installation failed. Bootstrap will continue so "
                "qpres doctor and Codex can diagnose the machine. Run `qpres browser install` "
                "after fixing network or OS dependencies.",
                file=sys.stderr,
            )

    marker = {
        "completed_utc": utc_now(),
        "python": str(python),
        "python_version": subprocess.check_output(
            [str(python), "-c", "import sys; print(sys.version.split()[0])"], text=True
        ).strip(),
        "development_dependencies": not args.no_dev,
        "playwright_browsers_path": browser_env["PLAYWRIGHT_BROWSERS_PATH"],
        "browser_install_attempted": not args.skip_browser_install,
        "browser_install_ok": browser_install_ok,
        "browser_install_command": browser_install_command,
    }
    (root / ".venv" / ".qpres-bootstrap.json").write_text(
        json.dumps(marker, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if not args.no_doctor:
        run([str(python), "-m", "qpres", "doctor"], root, env=browser_env)
    print("\nPython environment is initialized.")
    print("Quarto, Codex, pdftotext, and any missing browser OS libraries remain system concerns.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
