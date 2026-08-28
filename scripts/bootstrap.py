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


def run(command: list[str], cwd: Path) -> None:
    print("+", " ".join(str(part) for part in command), flush=True)
    completed = subprocess.run(command, cwd=cwd, check=False)
    if completed.returncode:
        raise SystemExit(completed.returncode)


def main() -> int:
    parser = argparse.ArgumentParser(description="Create .venv and install qpres dependencies.")
    parser.add_argument("--recreate", action="store_true")
    parser.add_argument("--no-dev", action="store_true")
    parser.add_argument("--skip-pip-upgrade", action="store_true")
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
        run([str(python), "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"], root)
    target = ".[dev]" if not args.no_dev else "."
    run([str(python), "-m", "pip", "install", "--editable", target], root)

    marker = {
        "completed_utc": utc_now(),
        "python": str(python),
        "python_version": subprocess.check_output(
            [str(python), "-c", "import sys; print(sys.version.split()[0])"], text=True
        ).strip(),
        "development_dependencies": not args.no_dev,
    }
    (root / ".venv" / ".qpres-bootstrap.json").write_text(
        json.dumps(marker, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if not args.no_doctor:
        run([str(python), "-m", "qpres", "doctor"], root)
    print("\nPython environment is initialized.")
    print("External tools reported missing by doctor must be installed before production rendering.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
