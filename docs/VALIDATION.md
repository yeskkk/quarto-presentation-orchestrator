# Validation record for version 0.2.0

Validation date: 2026-08-28 (UTC)

## What changed in this version

The default PDF path is now:

```text
canonical .qmd
  -> one Quarto `--to revealjs` render
  -> self-contained Reveal.js HTML
  -> Playwright loads the exact HTML bytes into `about:blank?print-pdf`
  -> headless Chromium PDF
```

There is no default Beamer, LaTeX, or Marp branch. The browser printer hashes the exact bytes it reads. Rendering fails if that hash differs from the Reveal.js artifact hash, and review/finalization/audit repeat the same provenance check.

## Automated checks completed

- Every Python file under `src/`, `scripts/`, and `tests/` compiled successfully with Python 3.13.5.
- All project TOML files parsed successfully with Python `tomllib`.
- POSIX launchers passed `bash -n` syntax checks.
- The CLI parser loaded the top-level commands and the new `qpres browser` commands.
- The automated suite completed with **12 passing tests**.

The tests cover:

1. exact-hash TASK.md presentation and confirmation;
2. invalidation after TASK.md drift and restoration from the confirmed snapshot;
3. refusal to create workers before confirmation and separation of worker trees;
4. freezing the overall plan after worker initialization;
5. source manifests that ignore generated build outputs;
6. plain-text and PDF reference ingestion;
7. one Reveal.js Quarto invocation followed by a browser-PDF test double;
8. rejection of remote/non-embedded rendering resources and source-tree symlinks;
9. rejection when the browser reports that it printed HTML bytes with the wrong hash;
10. rejection when a review request records a PDF input hash different from its frozen HTML;
11. frozen review requests, rejection/approval, final release, and tamper detection;
12. end-to-end integrity auditing of confirmation, request, approval, release, artifacts, and HTML-to-PDF provenance.

## Real Chromium checks

The build environment contained Playwright 1.57.0 and system Chromium 144.0.7559.96. Two real browser checks succeeded:

- `qpres browser status --json` launched Chromium and loaded a diagnostic document.
- `print_revealjs_pdf` loaded a synthetic self-contained Reveal-compatible HTML document through `page.set_content` at `about:blank?print-pdf`, produced a three-page 16:9 PDF, and reported the same SHA-256 as the source HTML file.

A larger end-to-end smoke test used a controlled Quarto command-line test double **only for the Quarto step**, while using the real project browser backend and real Chromium for PDF generation. It exercised:

```text
TASK confirmation
  -> worker initialization
  -> worker1 Reveal.js render and real Chromium PDF
  -> hash-bound review request
  -> worker2 approval
  -> worker2 release render and real Chromium PDF
  -> finalization
  -> qpres audit
```

The released PDF had 12 pages, the released HTML hash equalled `pdf_input_html_sha256`, and `qpres audit` returned success.

## External tools observed in the build environment

Present:

- Playwright 1.57.0;
- Chromium 144.0.7559.96;
- `pdftotext` 25.06.0;
- Tesseract 5.5.0;
- Git 2.47.3.

Not present:

- Codex CLI;
- Quarto CLI;
- the `jupyter` metapackage in the active build Python environment.

Consequently, this environment could not verify real Codex custom-agent loading or run a real Quarto executable. The controlled Quarto test double verifies command construction, isolated source copying, the single `--to revealjs` invocation, output discovery, log capture, browser printing, mechanical checks, reports, review handoff, and release provenance. On the target machine, the first production use must still pass:

```bash
qpres doctor --strict
codex --strict-config --help
qpres browser status
```

and a small real Quarto sample render.

The Ruff executable was not installed in this build environment, and network access was unavailable when installation was attempted. Ruff remains in the project `dev` dependencies and should be run after normal bootstrap on the target machine.

## Reproduction commands

After bootstrapping the virtual environment:

```bash
.venv/bin/python -m compileall -q src scripts tests
.venv/bin/python -m pytest -q
.venv/bin/ruff check src tests scripts
.venv/bin/qpres doctor --strict
.venv/bin/qpres browser status
```

On Windows, use the corresponding executables under `.venv\\Scripts\\`.

## Distribution archive verification

The release source tree was copied without `.venv`, `.playwright-browsers`, test caches, bytecode, or package-build metadata. A `MANIFEST.sha256` covering every distributed regular file except the manifest itself was generated and verified. The release ZIP was then extracted into a clean directory, where all manifest entries passed `sha256sum -c` and the following checks passed again:

- Python bytecode compilation for `src/`, `scripts/`, and `tests/`;
- all **12 automated tests**;
- parsing of all four TOML files;
- `bash -n` for both POSIX launchers;
- loading the main CLI and browser subcommands;
- launch of the Chromium PDF backend through `qpres browser status`.

The archive contains no virtual environment, downloaded browser binary, `__pycache__`, `.pyc`, or pytest cache.
