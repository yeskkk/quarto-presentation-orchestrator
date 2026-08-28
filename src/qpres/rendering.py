from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from pypdf import PdfReader

from qpres.logs import append_log
from qpres.state import get_presentation, load_state
from qpres.tasks import require_gate
from qpres.util import (
    QPresError,
    copy_source_tree,
    directory_manifest,
    ensure_within,
    executable,
    require_self_contained_source_tree,
    relative_display,
    run_command,
    sha256_file,
    task_path,
    text_placeholders,
    utc_now,
    virtualenv_python,
    write_json_atomic,
)
from qpres.workers import check_assignment


def source_and_build_paths(
    root: Path, slug: str, presentation_id: str, stage: str
) -> tuple[Path, Path]:
    task = task_path(root, slug)
    if stage == "worker1":
        base = task / "workers" / "worker1" / "drafts" / presentation_id
    elif stage == "worker2":
        base = task / "workers" / "worker2" / "approved" / presentation_id
    else:
        raise QPresError("Render stage must be worker1 or worker2.")
    return base / "source", base / "build"


def _locate_output(work: Path, suffix: str, stem: str) -> Path | None:
    direct = work / f"{stem}{suffix}"
    if direct.exists():
        return direct
    candidates = [p for p in work.rglob(f"*{suffix}") if p.is_file()]
    if not candidates:
        return None
    exact = [p for p in candidates if p.stem == stem]
    return sorted(exact or candidates, key=lambda p: (len(p.parts), str(p)))[0]


def _check_html(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    warnings: list[str] = []
    errors: list[str] = []
    if path.stat().st_size < 2000:
        errors.append("HTML is implausibly small.")
    if "reveal" not in text.lower():
        errors.append("HTML does not appear to contain a revealjs presentation.")
    if "file://" in text.lower():
        errors.append("HTML contains a file:// reference and is not portable.")

    soup = BeautifulSoup(text, "html.parser")
    resource_attributes = {
        "script": ("src",),
        "img": ("src", "srcset"),
        "iframe": ("src",),
        "source": ("src", "srcset"),
        "video": ("src", "poster"),
        "audio": ("src",),
        "object": ("data",),
        "embed": ("src",),
    }
    resource_references: list[str] = []
    for tag_name, attributes in resource_attributes.items():
        for tag in soup.find_all(tag_name):
            for attribute in attributes:
                value = tag.get(attribute)
                if not value:
                    continue
                values = [part.strip().split(" ", 1)[0] for part in str(value).split(",")]
                resource_references.extend(item for item in values if item)

    for link in soup.find_all("link"):
        rel = {str(item).lower() for item in (link.get("rel") or [])}
        if rel & {"stylesheet", "icon", "preload", "modulepreload", "manifest"}:
            href = link.get("href")
            if href:
                resource_references.append(str(href).strip())

    css_urls = re.findall(r"url\(\s*['\"]?([^)'\"]+)", text, flags=re.IGNORECASE)
    resource_references.extend(item.strip() for item in css_urls if item.strip())

    allowed_prefixes = ("data:", "javascript:", "about:", "blob:", "#")
    unresolved_resources = sorted(
        {
            reference
            for reference in resource_references
            if not reference.lower().startswith(allowed_prefixes)
        }
    )
    if unresolved_resources:
        sample = ", ".join(unresolved_resources[:5])
        extra = " ..." if len(unresolved_resources) > 5 else ""
        errors.append(
            "HTML contains non-embedded resource references and is not a single-file offline "
            f"artifact: {sample}{extra}"
        )

    external_links = [
        str(tag.get("href"))
        for tag in soup.find_all("a")
        if str(tag.get("href", "")).lower().startswith(("http://", "https://"))
    ]
    if external_links:
        warnings.append(
            f"HTML contains {len(external_links)} ordinary external hyperlinks; the slides still render offline."
        )
    return {
        "ok": not errors,
        "size": path.stat().st_size,
        "errors": errors,
        "warnings": warnings,
        "unresolved_resource_count": len(unresolved_resources),
        "external_hyperlink_count": len(external_links),
    }


def _check_pdf(path: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        header = path.read_bytes()[:5]
        if header != b"%PDF-":
            errors.append("File does not begin with a PDF header.")
        reader = PdfReader(str(path))
        page_count = len(reader.pages)
        if page_count < 1:
            errors.append("PDF has no pages.")
        metadata = {str(k): str(v) for k, v in (reader.metadata or {}).items()}
    except Exception as exc:
        page_count = 0
        metadata = {}
        errors.append(f"PDF parsing failed: {type(exc).__name__}: {exc}")
    if path.stat().st_size < 1000:
        errors.append("PDF is implausibly small.")
    return {
        "ok": not errors,
        "size": path.stat().st_size,
        "pages": page_count,
        "metadata": metadata,
        "errors": errors,
        "warnings": warnings,
    }


def render_presentation(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    stage: str,
    source_override: Path | None,
    format_choice: str,
    entry_name: str,
    timeout: int,
) -> dict[str, Any]:
    require_gate(root, slug)
    state = load_state(root, slug)
    presentation = get_presentation(state, presentation_id)
    if stage == "worker1" and presentation.get("status") == "content_approved":
        raise QPresError("worker1 cannot render after content approval.")
    if stage == "worker1" and presentation.get("status") == "finalized":
        raise QPresError("Presentation is already finalized.")
    if stage == "worker2" and presentation.get("status") != "content_approved":
        raise QPresError("worker2 release rendering requires content_approved status.")

    worker = "worker1" if stage == "worker1" else "worker2"
    assignment = check_assignment(root, slug, worker, presentation_id)
    if not assignment["ready"]:
        raise QPresError(
            f"{worker} assignment still contains placeholders: {', '.join(assignment['placeholders'][:8])}"
        )

    expected_source, build = source_and_build_paths(root, slug, presentation_id, stage)
    source = source_override.resolve() if source_override else expected_source.resolve()
    ensure_within(source, expected_source, label="render source")
    if source != expected_source.resolve():
        raise QPresError(f"Render source must be the stage source root: {expected_source}")
    entry = source / entry_name
    if not entry.is_file():
        raise QPresError(f"Quarto entry file does not exist: {entry}")
    placeholders = text_placeholders(entry)
    if placeholders:
        raise QPresError(f"Quarto source still contains placeholders: {', '.join(placeholders[:8])}")
    require_self_contained_source_tree(source)

    quarto = executable("quarto", root)
    if not quarto:
        raise QPresError("Quarto CLI was not found. Install Quarto and rerun `qpres doctor`.")
    formats = {
        "both": [("revealjs", ".html"), ("beamer", ".pdf")],
        "html": [("revealjs", ".html")],
        "pdf": [("beamer", ".pdf")],
    }.get(format_choice)
    if formats is None:
        raise QPresError("Format must be both, html, or pdf.")

    build.mkdir(parents=True, exist_ok=True)
    logs_dir = build / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    source_manifest = directory_manifest(source)
    env = os.environ.copy()
    venv_python = virtualenv_python(root)
    if venv_python:
        env["QUARTO_PYTHON"] = str(venv_python)
        env["JUPYTER_PYTHON"] = str(venv_python)

    report: dict[str, Any] = {
        "schema_version": 1,
        "task_slug": slug,
        "presentation_id": presentation_id,
        "stage": stage,
        "started_utc": utc_now(),
        "source": relative_display(source, root),
        "source_manifest_sha256": source_manifest["sha256"],
        "entry": entry_name,
        "quarto": quarto,
        "quarto_python": str(venv_python) if venv_python else None,
        "formats": {},
    }

    for target, suffix in formats:
        work = build / ".work" / target
        copy_source_tree(source, work)
        command = [quarto, "render", entry_name, "--to", target]
        process = run_command(command, cwd=work, env=env, timeout=timeout)
        (logs_dir / f"{target}-stdout.log").write_text(
            process.stdout, encoding="utf-8", newline="\n"
        )
        (logs_dir / f"{target}-stderr.log").write_text(
            process.stderr, encoding="utf-8", newline="\n"
        )
        located = _locate_output(work, suffix, Path(entry_name).stem)
        final = build / f"{presentation_id}{suffix}"
        if final.exists():
            final.unlink()
        if process.returncode == 0 and located and located.exists():
            shutil.copy2(located, final)
            check = _check_html(final) if suffix == ".html" else _check_pdf(final)
        else:
            check = {
                "ok": False,
                "errors": [
                    "Quarto returned a nonzero exit status."
                    if process.returncode
                    else "Expected output artifact was not found."
                ],
                "warnings": [],
            }
        report["formats"][target] = {
            "command": command,
            "returncode": process.returncode,
            "stdout_log": relative_display(logs_dir / f"{target}-stdout.log", root),
            "stderr_log": relative_display(logs_dir / f"{target}-stderr.log", root),
            "artifact": relative_display(final, root) if final.exists() else None,
            "artifact_sha256": sha256_file(final) if final.exists() else None,
            "check": check,
        }

    report["finished_utc"] = utc_now()
    report["success"] = all(item["check"].get("ok") for item in report["formats"].values())
    report_path = build / f"render-report-{stage}.json"
    write_json_atomic(report_path, report)
    append_log(
        root,
        slug,
        actor=worker,
        kind="render" if report["success"] else "error",
        presentation_id=presentation_id,
        message=(
            f"Rendered {format_choice} successfully for {stage}."
            if report["success"]
            else f"Render failed for {stage}; see {relative_display(report_path, root)}."
        ),
        data={"report": relative_display(report_path, root), "success": report["success"]},
    )
    if not report["success"]:
        raise QPresError(f"Render did not pass mechanical checks. See {report_path}")
    return report
