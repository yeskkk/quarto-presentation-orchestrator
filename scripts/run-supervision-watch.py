#!/usr/bin/env python3
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Wait twenty minutes or until a presentation is delivered, then run planner supervision."
    )
    parser.add_argument("task_slug")
    parser.add_argument("--interval", type=int, default=1200)
    parser.add_argument("--iterations", type=int)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    python = root / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    command = [
        str(python),
        "-m",
        "qpres",
        "supervise",
        args.task_slug,
        "--watch",
        "--record",
        "--interval",
        str(args.interval),
    ]
    if args.iterations is not None:
        command.extend(["--iterations", str(args.iterations)])
    return subprocess.call(command, cwd=root)


if __name__ == "__main__":
    raise SystemExit(main())
