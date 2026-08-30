from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

PLACEHOLDER_RE = re.compile(r"\[\[[A-Z0-9_]+\]\]")
SAFE_COMPONENT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*")


class QPresError(RuntimeError):
    """A user-facing workflow error."""


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def find_repo_root(start: Path | None = None) -> Path:
    override = os.environ.get("QPRES_ROOT")
    if override:
        root = Path(override).expanduser().resolve()
        if not (root / "pyproject.toml").exists():
            raise QPresError(f"QPRES_ROOT does not look like the project root: {root}")
        return root

    candidates: list[Path] = []
    if start is not None:
        candidates.append(start.resolve())
    candidates.append(Path.cwd().resolve())
    candidates.append(Path(__file__).resolve().parents[2])

    seen: set[Path] = set()
    for base in candidates:
        for path in (base, *base.parents):
            if path in seen:
                continue
            seen.add(path)
            if (path / "pyproject.toml").exists() and (path / "templates").is_dir():
                return path
    raise QPresError("Cannot locate repository root. Run inside the project or set QPRES_ROOT.")


def task_path(root: Path, slug: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", slug):
        raise QPresError(f"Unsafe task slug: {slug!r}")
    path = (root / "tasks" / slug).resolve()
    tasks_root = (root / "tasks").resolve()
    if tasks_root not in path.parents:
        raise QPresError("Task path escaped tasks directory.")
    return path


def safe_component(value: str, *, label: str = "component") -> str:
    if not SAFE_COMPONENT_RE.fullmatch(value):
        raise QPresError(f"Unsafe {label}: {value!r}")
    return value


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise QPresError(f"Missing JSON file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise QPresError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise QPresError(f"Expected a JSON object in {path}.")
    return data


def write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False, newline="\n"
    ) as handle:
        handle.write(text)
        temp_path = Path(handle.name)
    os.replace(temp_path, path)


def read_yaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise QPresError(f"Missing YAML file: {path}") from exc
    except yaml.YAMLError as exc:
        raise QPresError(f"Invalid YAML in {path}: {exc}") from exc


def write_yaml_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False, newline="\n"
    ) as handle:
        handle.write(text)
        temp_path = Path(handle.name)
    os.replace(temp_path, path)


def task_sha256(path: Path) -> str:
    """Hash only the top-level TASK.md confirmation document.

    Project policy forbids hashes for every other source, request, artifact, reference,
    approval, release, or package file. Keep all calls to this helper inside tasks.py.
    """

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def text_placeholders(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return sorted(set(PLACEHOLDER_RE.findall(text)))


DEFAULT_COPY_EXCLUDES = {
    ".DS_Store",
    "Thumbs.db",
    ".quarto",
    ".jupyter_cache",
    "_freeze",
    "__pycache__",
    "build",
}


def directory_inventory(
    directory: Path,
    *,
    exclude_names: Iterable[str] = DEFAULT_COPY_EXCLUDES,
    exclude_suffixes: Iterable[str] = (".html", ".pdf", ".log"),
) -> dict[str, Any]:
    """Return a non-cryptographic file inventory for diagnostics only."""

    directory = directory.resolve()
    if not directory.is_dir():
        raise QPresError(f"Source directory does not exist: {directory}")
    excluded = set(exclude_names)
    suffixes = tuple(exclude_suffixes)
    entries: list[dict[str, Any]] = []
    for path in sorted(directory.rglob("*")):
        rel = path.relative_to(directory)
        if any(part in excluded or part.endswith("_files") for part in rel.parts):
            continue
        if path.is_symlink():
            entries.append(
                {"path": rel.as_posix(), "type": "symlink", "target": os.readlink(path)}
            )
            continue
        if not path.is_file():
            continue
        if path.suffix.lower() in suffixes or path.name.startswith("render-report-"):
            continue
        stat = path.stat()
        entries.append(
            {
                "path": rel.as_posix(),
                "type": "file",
                "size": stat.st_size,
                "modified_ns": stat.st_mtime_ns,
                "modified_utc": datetime.fromtimestamp(stat.st_mtime, UTC)
                .replace(microsecond=0)
                .isoformat()
                .replace("+00:00", "Z"),
            }
        )
    return {"root": str(directory), "entries": entries, "file_count": len(entries)}



def file_stat_record(path: Path, root: Path | None = None) -> dict[str, Any]:
    """Record non-cryptographic file identity evidence for freshness checks."""

    path = path.resolve()
    if not path.is_file():
        raise QPresError(f"File does not exist: {path}")
    stat = path.stat()
    return {
        "path": relative_display(path, root) if root is not None else str(path),
        "size": stat.st_size,
        "modified_ns": stat.st_mtime_ns,
        "modified_utc": datetime.fromtimestamp(stat.st_mtime, UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
    }

def source_tree_symlinks(directory: Path) -> list[str]:
    directory = directory.resolve()
    if not directory.is_dir():
        raise QPresError(f"Source directory does not exist: {directory}")
    return [
        path.relative_to(directory).as_posix()
        for path in sorted(directory.rglob("*"))
        if path.is_symlink()
    ]


def require_self_contained_source_tree(directory: Path) -> None:
    symlinks = source_tree_symlinks(directory)
    if symlinks:
        sample = ", ".join(symlinks[:8])
        extra = " ..." if len(symlinks) > 8 else ""
        raise QPresError(
            "Presentation source trees may not contain symlinks; copy the actual "
            f"files into the source tree instead: {sample}{extra}"
        )


def copy_source_tree(source: Path, destination: Path) -> None:
    require_self_contained_source_tree(source)
    if destination.exists():
        make_tree_writable(destination)
        shutil.rmtree(destination)
    excluded = set(DEFAULT_COPY_EXCLUDES)

    def ignore(directory: str, names: list[str]) -> set[str]:
        ignored: set[str] = set()
        for name in names:
            p = Path(directory) / name
            if name in excluded or name.endswith("_files"):
                ignored.add(name)
            elif p.is_file() and (
                p.suffix.lower() in {".html", ".pdf", ".log"}
                or name.startswith("render-report-")
            ):
                ignored.add(name)
        return ignored

    shutil.copytree(source, destination, ignore=ignore)


def freeze_tree(path: Path) -> None:
    """Mark a snapshot read-only without generating a cryptographic fingerprint."""

    if not path.exists():
        raise QPresError(f"Cannot freeze missing path: {path}")
    if path.is_file():
        path.chmod(0o444)
        return
    for item in sorted(path.rglob("*"), reverse=True):
        if item.is_symlink():
            raise QPresError(f"Snapshot may not contain symlinks: {item}")
        if item.is_file():
            item.chmod(0o444)
        elif item.is_dir():
            item.chmod(0o555)
    path.chmod(0o555)


def make_tree_writable(path: Path) -> None:
    if not path.exists():
        return
    if path.is_file():
        path.chmod(0o644)
        return
    path.chmod(0o755)
    for item in path.rglob("*"):
        if item.is_symlink():
            continue
        item.chmod(0o755 if item.is_dir() else 0o644)


def ensure_within(path: Path, parent: Path, *, label: str = "path") -> Path:
    resolved = path.expanduser().resolve()
    parent_resolved = parent.expanduser().resolve()
    if resolved != parent_resolved and parent_resolved not in resolved.parents:
        raise QPresError(f"{label} must be inside {parent_resolved}: {resolved}")
    return resolved


def run_command(
    command: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: int | None = None,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            cwd=cwd,
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise QPresError(f"Command not found: {command[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise QPresError(f"Command timed out after {timeout}s: {' '.join(command)}") from exc


def executable(name: str, root: Path | None = None) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    if root and name == "quarto":
        candidates = [
            root / ".tools" / "quarto" / "bin" / "quarto",
            root / ".tools" / "quarto" / "bin" / "quarto.exe",
            root / ".tools" / "quarto" / "quarto.exe",
        ]
        for candidate in candidates:
            if candidate.exists():
                return str(candidate)
    return None


def virtualenv_python(root: Path) -> Path | None:
    candidates = [root / ".venv" / "bin" / "python", root / ".venv" / "Scripts" / "python.exe"]
    for candidate in candidates:
        if candidate.exists():
            return candidate.absolute()
    return None


def relative_display(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())
