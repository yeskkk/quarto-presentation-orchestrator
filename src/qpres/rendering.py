from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from pypdf import PdfReader

from qpres.browser_pdf import print_revealjs_pdf
from qpres.logs import append_log
from qpres.state import get_presentation, load_state
from qpres.tasks import require_gate
from qpres.util import (
    QPresError,
    copy_source_tree,
    directory_inventory,
    ensure_within,
    executable,
    file_stat_record,
    relative_display,
    require_self_contained_source_tree,
    run_command,
    text_placeholders,
    utc_now,
    virtualenv_python,
    write_json_atomic,
)
from qpres.workflow import check_assignment, integration_paths, release_paths

HTML_TARGET = "revealjs"
PDF_TARGET = "chromium_pdf"
HTML_FORMAT_KEY = HTML_TARGET
PDF_FORMAT_KEY = PDF_TARGET
RELEASE_FORMAT_KEYS = (HTML_FORMAT_KEY, PDF_FORMAT_KEY)
RENDER_PIPELINE = "quarto-revealjs-to-playwright-chromium-pdf"


def source_and_build_paths(
    root: Path, slug: str, presentation_id: str, stage: str
) -> tuple[Path, Path]:
    if stage == "integration":
        return integration_paths(root, slug, presentation_id)
    if stage == "release":
        return release_paths(root, slug, presentation_id)
    raise QPresError("Render stage must be integration or release.")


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
        errors.append("HTML does not appear to contain a Reveal.js presentation.")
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
    references: list[str] = []
    for tag_name, attributes in resource_attributes.items():
        for tag in soup.find_all(tag_name):
            for attribute in attributes:
                value = tag.get(attribute)
                if not value:
                    continue
                references.extend(
                    part.strip().split(" ", 1)[0]
                    for part in str(value).split(",")
                    if part.strip()
                )
    for link in soup.find_all("link"):
        rel = {str(item).lower() for item in (link.get("rel") or [])}
        if rel & {"stylesheet", "icon", "preload", "modulepreload", "manifest"}:
            if link.get("href"):
                references.append(str(link.get("href")).strip())
    for style in soup.find_all("style"):
        references.extend(
            item.strip()
            for item in re.findall(
                r"url\(\s*['\"]?([^)\'\"]+)", style.get_text("", strip=False), flags=re.IGNORECASE
            )
            if item.strip()
        )

    allowed_prefixes = ("data:", "javascript:", "about:", "blob:", "#")
    unresolved = sorted(
        {item for item in references if not item.lower().startswith(allowed_prefixes)}
    )
    if any(item.lower().startswith("file://") for item in unresolved):
        errors.append("HTML contains a file:// resource reference and is not portable.")
    if unresolved:
        sample = ", ".join(unresolved[:5])
        extra = " ..." if len(unresolved) > 5 else ""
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
            f"HTML contains {len(external_links)} ordinary external hyperlinks; the deck still renders offline."
        )
    slide_ids = [str(tag.get("id")) for tag in soup.select(".reveal .slides section[id]")]
    duplicates = sorted({item for item in slide_ids if slide_ids.count(item) > 1})
    if duplicates:
        errors.append(f"Duplicate slide IDs: {', '.join(duplicates[:8])}")
    return {
        "ok": not errors,
        "size": path.stat().st_size,
        "errors": errors,
        "warnings": warnings,
        "unresolved_resource_count": len(unresolved),
        "external_hyperlink_count": len(external_links),
        "slide_id_count": len(slide_ids),
        "duplicate_slide_ids": duplicates,
    }


def _check_pdf(path: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    page_sizes: list[dict[str, float]] = []
    text_characters = 0
    try:
        if path.read_bytes()[:5] != b"%PDF-":
            errors.append("File does not begin with a PDF header.")
        reader = PdfReader(str(path))
        page_count = len(reader.pages)
        if page_count < 1:
            errors.append("PDF has no pages.")
        for page in reader.pages:
            try:
                text_characters += len(page.extract_text() or "")
            except Exception:
                pass
        for page in reader.pages[:10]:
            box = page.mediabox
            page_sizes.append(
                {"width": round(float(box.width), 3), "height": round(float(box.height), 3)}
            )
        if page_sizes and any(item["width"] <= item["height"] for item in page_sizes):
            warnings.append("At least one sampled PDF page is not landscape-oriented.")
        metadata = {str(k): str(v) for k, v in (reader.metadata or {}).items()}
    except Exception as exc:
        page_count = 0
        metadata = {}
        errors.append(f"PDF parsing failed: {type(exc).__name__}: {exc}")
    if path.stat().st_size < 1000:
        errors.append("PDF is implausibly small.")
    if text_characters == 0 and not errors:
        warnings.append("PDF exposes no extractable text; check font embedding and accessibility.")
    return {
        "ok": not errors,
        "size": path.stat().st_size,
        "pages": page_count,
        "text_characters": text_characters,
        "sampled_page_sizes": page_sizes,
        "metadata": metadata,
        "errors": errors,
        "warnings": warnings,
    }


def _failed_check(message: str) -> dict[str, Any]:
    return {"ok": False, "errors": [message], "warnings": []}


def _source_status_allowed(stage: str, status: str) -> bool:
    if stage == "integration":
        return status in {
            "integration_ready",
            "initial_revision",
            "pre_final_revision",
            "terminal_revision",
        }
    return status == "release_approved"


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
    if not _source_status_allowed(stage, str(presentation.get("status"))):
        raise QPresError(
            f"Presentation status {presentation.get('status')!r} cannot render stage {stage!r}."
        )

    role = "deck-integrator" if stage == "integration" else "release-coordinator"
    assignment = check_assignment(root, slug, role, presentation_id)
    if not assignment["ready"]:
        raise QPresError(f"{role} assignment contains placeholders: {assignment['placeholders'][:8]}")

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
        raise QPresError(f"Quarto source still contains placeholders: {placeholders[:8]}")
    require_self_contained_source_tree(source)
    if format_choice not in {"html", "pdf", "both"}:
        raise QPresError("Format must be html, pdf, or both.")
    wants_pdf = format_choice in {"pdf", "both"}

    quarto = executable("quarto", root)
    if not quarto:
        raise QPresError("Quarto CLI was not found. Install Quarto and rerun `qpres doctor`.")
    build.mkdir(parents=True, exist_ok=True)
    logs_dir = build / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    source_inventory = directory_inventory(source)
    env = os.environ.copy()
    venv_python = virtualenv_python(root)
    if venv_python:
        env["QUARTO_PYTHON"] = str(venv_python)
        env["JUPYTER_PYTHON"] = str(venv_python)

    final_html = build / f"{presentation_id}.html"
    final_pdf = build / f"{presentation_id}.pdf"
    for stale in (final_html, final_pdf):
        if stale.exists():
            stale.unlink()

    report: dict[str, Any] = {
        "schema_version": 3,
        "pipeline": RENDER_PIPELINE,
        "task_slug": slug,
        "presentation_id": presentation_id,
        "stage": stage,
        "requested_format": format_choice,
        "started_utc": utc_now(),
        "source": relative_display(source, root),
        "source_inventory": source_inventory,
        "entry": entry_name,
        "quarto": quarto,
        "quarto_python": str(venv_python) if venv_python else None,
        "screenshots_used": False,
        "formats": {},
    }

    work = build / ".work" / HTML_TARGET
    copy_source_tree(source, work)
    quarto_command = [quarto, "render", entry_name, "--to", HTML_TARGET]
    process = run_command(quarto_command, cwd=work, env=env, timeout=timeout)
    reveal_stdout = logs_dir / "revealjs-stdout.log"
    reveal_stderr = logs_dir / "revealjs-stderr.log"
    reveal_stdout.write_text(process.stdout, encoding="utf-8", newline="\n")
    reveal_stderr.write_text(process.stderr, encoding="utf-8", newline="\n")
    located = _locate_output(work, ".html", Path(entry_name).stem)
    if process.returncode == 0 and located and located.exists():
        shutil.copy2(located, final_html)
        html_check = _check_html(final_html)
    else:
        html_check = _failed_check(
            "Quarto returned a nonzero exit status."
            if process.returncode
            else "Expected Reveal.js HTML artifact was not found."
        )
    report["formats"][HTML_TARGET] = {
        "command": quarto_command,
        "returncode": process.returncode,
        "stdout_log": relative_display(reveal_stdout, root),
        "stderr_log": relative_display(reveal_stderr, root),
        "artifact": relative_display(final_html, root) if final_html.exists() else None,
        "artifact_size": final_html.stat().st_size if final_html.exists() else None,
        "artifact_stat": file_stat_record(final_html, root) if final_html.exists() else None,
        "check": html_check,
    }

    if wants_pdf:
        print_log = logs_dir / "chromium-pdf.json"
        if not html_check.get("ok") or not final_html.is_file():
            print_report = {
                "ok": False,
                "errors": ["PDF printing was skipped because Reveal.js HTML did not pass validation."],
                "warnings": [],
            }
            write_json_atomic(print_log, print_report)
            pdf_check = _failed_check(print_report["errors"][0])
        else:
            before = final_html.stat()
            try:
                print_report = print_revealjs_pdf(root, final_html, final_pdf, timeout=timeout)
                print_ok = True
            except QPresError as exc:
                print_report = {
                    "backend": "playwright-chromium",
                    "errors": [str(exc)],
                    "page_errors": [],
                    "failed_requests": [],
                    "console_messages": [],
                }
                print_ok = False
            write_json_atomic(print_log, print_report)
            structural = _check_pdf(final_pdf) if final_pdf.is_file() else _failed_check(
                "Chromium did not produce a PDF artifact."
            )
            after = final_html.stat()
            provenance_errors: list[str] = []
            if before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
                provenance_errors.append("Reveal.js HTML changed while Chromium was printing the PDF.")
            page_errors = list(print_report.get("page_errors", []))
            failed_requests = list(print_report.get("failed_requests", []))
            errors = [
                *print_report.get("errors", []),
                *provenance_errors,
                *([f"The print page raised {len(page_errors)} JavaScript error(s)."] if page_errors else []),
                *([f"The print page had {len(failed_requests)} failed request(s)."] if failed_requests else []),
                *structural.get("errors", []),
            ]
            console_errors = [
                item for item in print_report.get("console_messages", []) if item.get("type") == "error"
            ]
            warnings = [
                *(
                    [f"The browser console emitted {len(console_errors)} error-level message(s)."]
                    if console_errors
                    else []
                ),
                *structural.get("warnings", []),
            ]
            pdf_check = {
                **structural,
                "ok": print_ok and bool(structural.get("ok")) and not errors,
                "errors": errors,
                "warnings": warnings,
                "browser": {
                    "backend": print_report.get("backend"),
                    "version": print_report.get("browser_version"),
                    "load_mode": print_report.get("load_mode"),
                    "network_policy": print_report.get("network_policy"),
                },
                "page": print_report.get("readiness"),
            }
        report["formats"][PDF_TARGET] = {
            "command": [
                "playwright",
                "chromium",
                "print-revealjs",
                relative_display(final_html, root),
                relative_display(final_pdf, root),
            ],
            "returncode": 0 if pdf_check.get("ok") else 1,
            "print_log": relative_display(print_log, root),
            "input_html": relative_display(final_html, root) if final_html.exists() else None,
            "printed_from_current_render": bool(final_html.exists() and final_pdf.exists()),
            "artifact": relative_display(final_pdf, root) if final_pdf.exists() else None,
            "artifact_size": final_pdf.stat().st_size if final_pdf.exists() else None,
            "artifact_stat": file_stat_record(final_pdf, root) if final_pdf.exists() else None,
            "check": pdf_check,
        }

    required = [HTML_TARGET, *([PDF_TARGET] if wants_pdf else [])]
    report["finished_utc"] = utc_now()
    report["success"] = all(
        report["formats"].get(target, {}).get("check", {}).get("ok") for target in required
    )
    report_path = build / f"render-report-{stage}.json"
    write_json_atomic(report_path, report)
    actor = f"{role}:{presentation_id}"
    append_log(
        root,
        slug,
        actor=actor,
        kind="render" if report["success"] else "error",
        presentation_id=presentation_id,
        message=(
            f"Rendered {format_choice} successfully for {stage} through the Reveal.js/Chromium pipeline."
            if report["success"]
            else f"Render failed for {stage}; see {relative_display(report_path, root)}."
        ),
        data={"report": relative_display(report_path, root), "success": report["success"]},
    )
    if not report["success"]:
        raise QPresError(f"Render did not pass mechanical checks. See {report_path}")
    return report
