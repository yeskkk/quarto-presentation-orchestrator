# Workflow and state machine

This document expands the binding rules in `AGENTS.md`. `qpres` stores machine state in `tasks/<slug>/state/task.json`; Markdown remains the human-readable source of intent.

## State sequence

```text
TASK_DRAFT
  -> AWAITING_USER_CONFIRMATION       qpres task present
  -> CONFIRMED                        qpres task confirm
  -> WORKING                          qpres workers init
  -> REVIEW_REQUESTED                 qpres review request
  -> CHANGES_REQUESTED                qpres review decide --decision reject
  -> REVIEW_REQUESTED                 revised worker1 request
  -> CONTENT_APPROVED                 qpres review decide --decision approve
  -> FINALIZED                        qpres review finalize
  -> AWAITING_USER_CONTINUATION       stop mode = each and more units remain
  -> WORKING / COMPLETE
```

`TASK.md` is hash-gated. `task present` records the version offered to the user; `task confirm` accepts only that exact hash. Every command that starts execution checks the gate again, so later edits invalidate confirmation.

Presented and confirmed texts are retained under `state/`. After worker initialization the overall plan is frozen. Use `qpres task restore-confirmed <slug>` after accidental drift. A materially different plan should become a new confirmed task until an explicit amendment protocol exists.

## Directory ownership

```text
tasks/<slug>/
├── TASK.md
├── downloads/
│   ├── originals/
│   ├── text/
│   ├── metadata/
│   └── INDEX.md
├── logs/planner.jsonl
├── state/task.json
├── workers/
│   ├── worker1/
│   │   ├── assignments/<id>/TASK-worker-1.md
│   │   ├── drafts/<id>/source/
│   │   ├── drafts/<id>/build/
│   │   ├── requests/<id>/
│   │   ├── checkpoints/<id>/
│   │   └── logs/activity.jsonl
│   └── worker2/
│       ├── assignments/<id>/TASK-worker-2.md
│       ├── reviews/<id>/
│       ├── approved/<id>/source/
│       ├── approved/<id>/build/
│       └── logs/activity.jsonl
└── deliverables/<id>/
```

This separation is procedural and auditable, not an operating-system security boundary. The selected unsandboxed Codex mode gives agents the permissions of the hosting account. Use an isolated VM/container for a real boundary.

## Review request integrity

A worker1 request stores and cross-checks:

- source directory and manifest hash;
- render report and hash;
- Reveal.js HTML and hash;
- Chromium PDF and hash;
- the HTML hash recorded as the PDF input hash;
- request number, UTC timestamp, presentation ID, and confirmed TASK.md hash.

The request record remains immutable; review decisions are separate records. Approval copies the exact reviewed source into worker2's approved tree and adds a state-bound approval-record hash. Finalization adds a state-bound release-record hash.

worker2 cannot decide a request after source or artifact drift. Finalization requires an unchanged approved source, a successful approved-tree render report, valid HTML/PDF mechanical checks, and this provenance invariant:

```text
formats.chromium_pdf.input_html_sha256
    == formats.revealjs.artifact_sha256
    == released html_sha256
```

## Three-minute supervision

`qpres supervise <slug> --record` reports log age and workflow inconsistencies. Default guidance is:

- fresh log: continue;
- more than 6 minutes without a relevant log: inspect and steer;
- more than 9 minutes without a log, or repeated identical failures: consider stop/restart from checkpoint;
- any boundary/hash violation: stop immediately, audit, and restart only after repair.

These thresholds are heuristics. The binding requirement is that the planner checks at intervals no greater than 180 seconds while workers are active.

## Rendering contract

There is one canonical presentation source and one Quarto render:

```text
presentation.qmd
  -> quarto render --to revealjs
  -> self-contained HTML
  -> Playwright loads the exact self-contained HTML bytes into
     an about:blank?print-pdf document
  -> Chromium PDF
```

The PDF is not rendered by Quarto as a second format. No Beamer, LaTeX, Marp, or second Markdown source belongs in the standard pipeline.

`qpres render`:

1. sets `QUARTO_PYTHON` and `JUPYTER_PYTHON` to the project virtual environment when available;
2. copies the reviewed source into an isolated work directory;
3. invokes Quarto exactly once with `--to revealjs`;
4. checks that the HTML is a self-contained, offline-ready Reveal.js artifact;
5. loads the exact single-file HTML with Playwright `page.set_content` on `about:blank?print-pdf`, avoiding localhost and `file:` navigation;
6. waits for Reveal.js, fonts, images, MathJax, Plotly, and Mermaid as far as the backend can observe them;
7. prints PDF with backgrounds and CSS page size;
8. validates basic PDF structure and requires the browser-read input hash to equal the Reveal.js artifact hash.

`--format pdf` still performs the HTML step and retains the HTML because it is the PDF's auditable input. `--format html` does not produce a complete reviewable pair.

The source tree must contain no symlinks. Remote scripts, stylesheets, images, fonts, videos, or other rendering resources block release; ordinary external hyperlinks are allowed because they do not prevent the deck itself from rendering offline.

The standard Quarto template sets:

```yaml
pdf-separate-fragments: false
pdf-max-pages-per-slide: 1
```

This makes the PDF a compact static fallback. It also means overfull slides can be clipped rather than continued onto another page, so human inspection remains mandatory.

`screen-only` and `print-only` CSS classes may handle small static adaptations. They must not create divergent instructional content.

## Browser contract

Bootstrap installs the Playwright Python package and normally provisions its matching Chromium build under `.playwright-browsers/`. If that browser is unavailable, the backend can use a discoverable system Chromium, Chrome, or Edge. The printer uses Playwright `set_content` on an `about:blank?print-pdf` document because the release HTML has already passed the single-file resource check; this also avoids depending on loopback HTTP or local-file navigation.

Overrides:

```text
QPRES_BROWSER_EXECUTABLE=/absolute/path/to/browser
QPRES_BROWSER_CHANNEL=chrome
PLAYWRIGHT_BROWSERS_PATH=/custom/cache
```

Commands:

```text
qpres browser status
qpres browser install
qpres browser install --with-deps
```

`--with-deps` is intended only for supported Linux hosts and may invoke a system package manager. It is not an ordinary worker action.

## Reference extraction contract

`qpres reference ingest`:

1. copies or downloads the source into `downloads/originals`;
2. for PDF, invokes `pdftotext -layout` from Python;
3. measures extraction density and falls back to `pypdf` if needed;
4. when extraction remains sparse and OCR mode is `auto`, renders pages with PyMuPDF and calls Tesseract;
5. writes UTF-8 text and provenance metadata into the shared task downloads tree.

OCR is a last resort. Mathematical formulas, diagrams, pagination, and exact quotations require checking the retained original PDF.
