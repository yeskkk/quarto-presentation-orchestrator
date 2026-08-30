from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any
from qpres.util import QPresError, run_command, virtualenv_python

PLAYWRIGHT_BROWSER_DIR = ".playwright-browsers"
BROWSER_BASE_HREF = "http://127.0.0.1:41793/"
PRINT_DOCUMENT_URL = "about:blank?print-pdf"
INSPECTION_DOCUMENT_URL = "about:blank"
_BASE_TAG_RE = re.compile(r"<base\b[^>]*>", re.IGNORECASE)
_HEAD_OPEN_RE = re.compile(r"<head(?:\s[^>]*)?>", re.IGNORECASE)


def html_with_browser_base(html_text: str) -> str:
    """Give in-memory HTML a resolvable base without navigating to the network."""

    base_tag = f'<base href="{BROWSER_BASE_HREF}">'
    if _BASE_TAG_RE.search(html_text):
        return _BASE_TAG_RE.sub(base_tag, html_text, count=1)
    head = _HEAD_OPEN_RE.search(html_text)
    if head:
        return html_text[: head.end()] + base_tag + html_text[head.end() :]
    return base_tag + html_text


def playwright_browsers_path(root: Path) -> Path:
    """Return the browser cache used by this project."""

    override = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if override:
        return Path(override).expanduser().resolve()
    return (root / PLAYWRIGHT_BROWSER_DIR).resolve()


def playwright_environment(root: Path) -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(playwright_browsers_path(root)))
    return env


def configure_playwright_environment(root: Path) -> Path:
    path = playwright_browsers_path(root)
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(path))
    return path


def install_chromium(
    root: Path,
    *,
    with_deps: bool = False,
    timeout: int = 1800,
) -> dict[str, Any]:
    """Install the Chromium build matched to the installed Playwright package."""

    python = virtualenv_python(root) or Path(sys.executable).resolve()
    command = [str(python), "-m", "playwright", "install"]
    if with_deps:
        command.append("--with-deps")
    command.append("chromium")
    env = playwright_environment(root)
    process = run_command(command, cwd=root, env=env, timeout=timeout)
    return {
        "ok": process.returncode == 0,
        "command": command,
        "returncode": process.returncode,
        "stdout": process.stdout,
        "stderr": process.stderr,
        "browsers_path": env["PLAYWRIGHT_BROWSERS_PATH"],
    }


def _configured_launch_options() -> dict[str, Any]:
    options: dict[str, Any] = {"headless": True}
    executable_path = os.environ.get("QPRES_BROWSER_EXECUTABLE")
    channel = os.environ.get("QPRES_BROWSER_CHANNEL")
    if executable_path:
        candidate = Path(executable_path).expanduser().resolve()
        if not candidate.is_file():
            raise QPresError(
                f"QPRES_BROWSER_EXECUTABLE does not point to a file: {candidate}"
            )
        options["executable_path"] = str(candidate)
    elif channel:
        options["channel"] = channel
    return options


def _system_browser_candidates() -> list[Path]:
    candidates: list[Path] = []
    for name in (
        "chromium",
        "chromium-browser",
        "google-chrome",
        "google-chrome-stable",
        "chrome",
        "msedge",
        "microsoft-edge",
        "microsoft-edge-stable",
    ):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))

    if os.name == "nt":
        for base in (
            os.environ.get("PROGRAMFILES"),
            os.environ.get("PROGRAMFILES(X86)"),
            os.environ.get("LOCALAPPDATA"),
        ):
            if not base:
                continue
            candidates.extend(
                [
                    Path(base) / "Google/Chrome/Application/chrome.exe",
                    Path(base) / "Microsoft/Edge/Application/msedge.exe",
                    Path(base) / "Chromium/Application/chrome.exe",
                ]
            )
    elif sys.platform == "darwin":
        candidates.extend(
            [
                Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
            ]
        )

    unique: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        if not candidate.is_file():
            continue
        resolved = candidate.resolve()
        key = os.path.normcase(str(resolved))
        if key not in seen:
            seen.add(key)
            unique.append(resolved)
    return unique


def _resolved_launch_options(playwright: Any) -> dict[str, Any]:
    options = _configured_launch_options()
    if "executable_path" in options or "channel" in options:
        return options
    if Path(playwright.chromium.executable_path).is_file():
        return options
    candidates = _system_browser_candidates()
    if candidates:
        options["executable_path"] = str(candidates[0])
    return options


def browser_status(root: Path, *, launch: bool = True) -> dict[str, Any]:
    """Inspect, and optionally launch, the browser used for PDF generation."""

    cache = configure_playwright_environment(root)
    result: dict[str, Any] = {
        "available": False,
        "launch_ok": False,
        "browsers_path": str(cache),
        "executable": None,
        "browser_version": None,
        "launch_options": None,
        "error": None,
    }
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # pragma: no cover - depends on local installation
        result["error"] = f"Playwright import failed: {type(exc).__name__}: {exc}"
        return result

    try:
        with sync_playwright() as playwright:
            launch_options = _resolved_launch_options(playwright)
            result["launch_options"] = launch_options
            configured_executable = launch_options.get("executable_path")
            default_executable = Path(playwright.chromium.executable_path)
            executable = (
                Path(configured_executable) if configured_executable else default_executable
            )
            result["executable"] = str(executable)
            result["available"] = bool(
                launch_options.get("channel") or executable.is_file()
            )
            if not launch:
                return result
            browser = playwright.chromium.launch(**launch_options)
            try:
                page = browser.new_page()
                page.set_content(
                    "<!doctype html><title>qpres browser check</title><p>ok</p>"
                )
                if page.title() != "qpres browser check":
                    raise RuntimeError("browser page did not load the diagnostic document")
                result["browser_version"] = browser.version
                result["launch_ok"] = True
                result["available"] = True
            finally:
                browser.close()
    except Exception as exc:  # pragma: no cover - depends on local browser/OS
        result["error"] = f"Chromium launch failed: {type(exc).__name__}: {exc}"
    return result


_READINESS_SCRIPT = r"""
async () => {
  const settleWithin = (promise, milliseconds) => Promise.race([
    Promise.resolve(promise).catch(() => undefined),
    new Promise((resolve) => setTimeout(resolve, milliseconds))
  ]);

  const waitForImages = Promise.all(
    Array.from(document.images).map((image) => {
      if (image.complete) return Promise.resolve();
      return new Promise((resolve) => {
        image.addEventListener('load', resolve, { once: true });
        image.addEventListener('error', resolve, { once: true });
      });
    })
  );

  const waits = [settleWithin(waitForImages, 15000)];
  if (document.fonts && document.fonts.ready) {
    waits.push(settleWithin(document.fonts.ready, 15000));
  }
  if (window.MathJax && window.MathJax.startup && window.MathJax.startup.promise) {
    waits.push(settleWithin(window.MathJax.startup.promise, 15000));
  }
  await Promise.all(waits);

  const deadline = Date.now() + 15000;
  while (Date.now() < deadline) {
    const plotlyReady = Array.from(document.querySelectorAll('.js-plotly-plot'))
      .every((node) => node.querySelector('.main-svg'));
    const mermaidReady = Array.from(document.querySelectorAll('.mermaid'))
      .every((node) => node.querySelector('svg') || node.dataset.processed === 'true');
    if (plotlyReady && mermaidReady) break;
    await new Promise((resolve) => setTimeout(resolve, 100));
  }

  const reveal = window.Reveal;
  if (reveal && typeof reveal.layout === 'function') reveal.layout();
  await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));

  const config = reveal && typeof reveal.getConfig === 'function' ? reveal.getConfig() : {};
  const badImages = Array.from(document.images)
    .filter((image) => image.complete && image.naturalWidth === 0)
    .map((image) => image.currentSrc || image.src || '<unknown>');
  return {
    title: document.title,
    documentUrl: document.location.href,
    slideCount: reveal && typeof reveal.getTotalSlides === 'function'
      ? reveal.getTotalSlides()
      : document.querySelectorAll('.reveal .slides section').length,
    revealReady: !!(reveal && (typeof reveal.isReady !== 'function' || reveal.isReady())),
    pdfSeparateFragments: config.pdfSeparateFragments,
    pdfMaxPagesPerSlide: config.pdfMaxPagesPerSlide,
    failedImages: badImages,
    plotlyCount: document.querySelectorAll('.js-plotly-plot').length,
    mermaidCount: document.querySelectorAll('.mermaid').length
  };
}
"""


def print_revealjs_pdf(
    root: Path,
    html_path: Path,
    pdf_path: Path,
    *,
    timeout: int = 1800,
) -> dict[str, Any]:
    """Print a self-contained Quarto Reveal.js HTML artifact with Chromium."""

    html_path = html_path.resolve()
    pdf_path = pdf_path.resolve()
    if not html_path.is_file():
        raise QPresError(f"Reveal.js HTML does not exist: {html_path}")
    html_bytes = html_path.read_bytes()
    html_text = html_with_browser_base(html_bytes.decode("utf-8", errors="strict"))
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    if pdf_path.exists():
        pdf_path.unlink()

    configure_playwright_environment(root)
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        raise QPresError(
            "Playwright is unavailable. Re-run bootstrap or `qpres browser install`. "
            f"Original error: {type(exc).__name__}: {exc}"
        ) from exc

    timeout_ms = max(1, timeout) * 1000
    console_messages: list[dict[str, str]] = []
    page_errors: list[str] = []
    failed_requests: list[dict[str, str]] = []
    readiness: dict[str, Any] = {}
    browser_version: str | None = None
    options: dict[str, Any] = {}

    try:
        with sync_playwright() as playwright:
            options = _resolved_launch_options(playwright)
            browser = playwright.chromium.launch(**options)
            try:
                browser_version = browser.version
                context = browser.new_context(
                    viewport={"width": 1920, "height": 1080},
                    device_scale_factor=1,
                )
                page = context.new_page()
                page.set_default_timeout(timeout_ms)
                page.set_default_navigation_timeout(timeout_ms)
                page.on(
                    "console",
                    lambda message: console_messages.append(
                        {
                            "type": message.type,
                            "text": message.text,
                            "location": message.location,
                        }
                    ),
                )
                page.on("pageerror", lambda error: page_errors.append(str(error)))
                page.on(
                    "requestfailed",
                    lambda request: failed_requests.append(
                        {
                            "url": request.url,
                            "failure": request.failure or "unknown failure",
                        }
                    ),
                )

                # Keep the actual document URL at about:blank?print-pdf so Reveal.js
                # sees print mode without any HTTP navigation. A transient <base> tag
                # gives embedded plugins a valid URL base; all attempted network
                # requests are still blocked and reported.
                context.route("**/*", lambda route: route.abort("blockedbyclient"))
                page.goto(PRINT_DOCUMENT_URL, wait_until="load", timeout=timeout_ms)
                page.emulate_media(media="print")
                page.set_content(html_text, wait_until="load", timeout=timeout_ms)
                page.wait_for_selector(
                    ".reveal .slides", state="attached", timeout=timeout_ms
                )
                page.wait_for_function(
                    """() => {
                      const reveal = window.Reveal;
                      return !!reveal &&
                        (typeof reveal.isReady !== 'function' || reveal.isReady());
                    }""",
                    timeout=timeout_ms,
                )
                readiness = page.evaluate(_READINESS_SCRIPT)
                if readiness.get("failedImages"):
                    raise QPresError(
                        "Reveal.js print page contains images that failed to load: "
                        + ", ".join(readiness["failedImages"][:5])
                    )
                page.pdf(
                    path=str(pdf_path),
                    landscape=True,
                    print_background=True,
                    prefer_css_page_size=True,
                    display_header_footer=False,
                    margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
                    tagged=True,
                    outline=True,
                )
                context.close()
            finally:
                browser.close()
    except (PlaywrightTimeoutError, PlaywrightError) as exc:
        raise QPresError(
            "Chromium could not print the Reveal.js deck. Run `qpres doctor`, then "
            "`qpres browser install` if needed. "
            f"Original error: {type(exc).__name__}: {exc}"
        ) from exc

    if not pdf_path.is_file():
        raise QPresError("Chromium finished without creating the expected PDF artifact.")

    return {
        "backend": "playwright-chromium",
        "load_mode": "about-blank-print-pdf-with-injected-base-and-blocked-network",
        "browser_version": browser_version,
        "launch_options": options,
        "browsers_path": str(playwright_browsers_path(root)),
        "network_policy": "block-all-network-requests",
        "source_html": str(html_path),
        "pdf": str(pdf_path),
        "readiness": readiness,
        "console_messages": console_messages,
        "page_errors": page_errors,
        "failed_requests": failed_requests,
    }
