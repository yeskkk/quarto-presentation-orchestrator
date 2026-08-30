from __future__ import annotations

from pathlib import Path
from typing import Any
from bs4 import BeautifulSoup

from qpres.browser_pdf import (
    INSPECTION_DOCUMENT_URL,
    _resolved_launch_options,
    configure_playwright_environment,
    html_with_browser_base,
)
from qpres.rendering import _check_html, _check_pdf
from qpres.util import QPresError, file_stat_record, relative_display, utc_now, write_json_atomic

DEFAULT_INTERNAL_TERMS = (
    "TASK.md",
    "QMD",
    "Quarto",
    "review request",
    "finding",
    "worker",
    "build pipeline",
    "slide budget",
    "审核通道",
    "制作流程",
    "页量规划",
)

_DOM_INSPECTION_SCRIPT = r"""
() => {
  const slides = Array.from(document.querySelectorAll('.reveal .slides section'));
  const details = slides.map((slide, index) => {
    const rect = slide.getBoundingClientRect();
    const style = getComputedStyle(slide);
    const elements = Array.from(slide.querySelectorAll('*')).filter((node) => {
      const s = getComputedStyle(node);
      return s.display !== 'none' && s.visibility !== 'hidden';
    });
    const clipped = [];
    let minFontPx = null;
    for (const node of elements) {
      const r = node.getBoundingClientRect();
      const fs = parseFloat(getComputedStyle(node).fontSize || '0');
      if (fs > 0) minFontPx = minFontPx === null ? fs : Math.min(minFontPx, fs);
      if (r.width > 1 && r.height > 1 && (
          r.left < rect.left - 1 || r.right > rect.right + 1 ||
          r.top < rect.top - 1 || r.bottom > rect.bottom + 1)) {
        clipped.push({
          tag: node.tagName,
          id: node.id || null,
          className: String(node.className || '').slice(0, 160),
          text: String(node.textContent || '').trim().slice(0, 120)
        });
      }
    }
    return {
      index: index + 1,
      id: slide.id || null,
      width: rect.width,
      height: rect.height,
      scrollWidth: slide.scrollWidth,
      scrollHeight: slide.scrollHeight,
      overflowX: style.overflowX,
      overflowY: style.overflowY,
      minFontPx,
      clipped: clipped.slice(0, 20)
    };
  });
  const reveal = window.Reveal;
  return {
    title: document.title,
    slideCount: reveal && typeof reveal.getTotalSlides === 'function'
      ? reveal.getTotalSlides()
      : slides.length,
    details,
    currentTotalText: Array.from(document.querySelectorAll('.slide-number')).map(n => n.textContent.trim()),
    fontsReady: !document.fonts || document.fonts.status === 'loaded'
  };
}
"""


def _browser_dom_check(root: Path, html: Path, timeout: int) -> dict[str, Any]:
    configure_playwright_environment(root)
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        raise QPresError(f"Playwright is unavailable for DOM inspection: {exc}") from exc
    text = html_with_browser_base(html.read_text(encoding="utf-8"))
    errors: list[str] = []
    warnings: list[str] = []
    console: list[dict[str, str]] = []
    page_errors: list[str] = []
    failed_requests: list[dict[str, str]] = []
    result: dict[str, Any] = {}
    timeout_ms = max(1, timeout) * 1000
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**_resolved_launch_options(playwright))
        try:
            context = browser.new_context(viewport={"width": 1920, "height": 1080})
            page = context.new_page()
            page.set_default_timeout(timeout_ms)
            page.on(
                "console",
                lambda message: console.append({"type": message.type, "text": message.text}),
            )
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            page.on(
                "requestfailed",
                lambda request: failed_requests.append(
                    {"url": request.url, "failure": request.failure or "unknown"}
                ),
            )

            context.route("**/*", lambda route: route.abort("blockedbyclient"))
            page.goto(INSPECTION_DOCUMENT_URL, wait_until="load", timeout=timeout_ms)
            page.set_content(text, wait_until="load", timeout=timeout_ms)
            page.wait_for_selector(".reveal .slides", state="attached", timeout=timeout_ms)
            page.wait_for_function(
                "() => !!window.Reveal && (typeof window.Reveal.isReady !== 'function' || window.Reveal.isReady())",
                timeout=timeout_ms,
            )
            page.evaluate("async () => { if (document.fonts) await document.fonts.ready; if (window.Reveal.layout) window.Reveal.layout(); }")
            result = page.evaluate(_DOM_INSPECTION_SCRIPT)
            context.close()
        finally:
            browser.close()
    overflow = [
        item
        for item in result.get("details", [])
        if item.get("scrollWidth", 0) > item.get("width", 0) + 2
        or item.get("scrollHeight", 0) > item.get("height", 0) + 2
        or item.get("clipped")
    ]
    if overflow:
        errors.append(f"{len(overflow)} slide(s) show DOM overflow or clipped visible elements.")
    tiny = [item for item in result.get("details", []) if 0 < (item.get("minFontPx") or 0) < 18]
    if tiny:
        warnings.append(f"{len(tiny)} slide(s) contain visible text below 18 CSS pixels.")
    if page_errors:
        errors.append(f"The page raised {len(page_errors)} JavaScript error(s).")
    if failed_requests:
        errors.append(f"The offline page attempted {len(failed_requests)} failed request(s).")
    if any(item.get("type") == "error" for item in console):
        warnings.append("The browser console emitted error-level messages.")
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "result": result,
        "overflow_slides": overflow,
        "tiny_text_slides": tiny,
        "console_messages": console,
        "page_errors": page_errors,
        "failed_requests": failed_requests,
        "screenshots_used": False,
    }


def _student_visible_lint(html: Path, terms: tuple[str, ...] = DEFAULT_INTERNAL_TERMS) -> dict[str, Any]:
    soup = BeautifulSoup(html.read_text(encoding="utf-8", errors="replace"), "html.parser")
    visible = "\n".join(tag.get_text(" ", strip=True) for tag in soup.select(".reveal .slides section"))
    matches = {term: visible.count(term) for term in terms if term in visible}
    return {
        "ok": not matches,
        "matches": matches,
        "warning": "Internal production language appears in student-visible slides." if matches else None,
    }


def inspect_artifacts(
    root: Path,
    html: Path,
    pdf: Path,
    *,
    output: Path | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    html = html.resolve()
    pdf = pdf.resolve()
    if not html.is_file() or not pdf.is_file():
        raise QPresError("Both HTML and PDF artifacts must exist for inspection.")
    report = {
        "schema_version": 1,
        "created_utc": utc_now(),
        "html": relative_display(html, root),
        "pdf": relative_display(pdf, root),
        "artifact_stats": {
            "html": file_stat_record(html, root),
            "pdf": file_stat_record(pdf, root),
        },
        "screenshots_used": False,
        "html_static": _check_html(html),
        "html_dom": _browser_dom_check(root, html, timeout),
        "student_visible_lint": _student_visible_lint(html),
        "pdf_structure": _check_pdf(pdf),
    }
    report["ok"] = all(
        (
            report["html_static"]["ok"],
            report["html_dom"]["ok"],
            report["student_visible_lint"]["ok"],
            report["pdf_structure"]["ok"],
        )
    )
    if output:
        write_json_atomic(output, report)
    return report
