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

`TASK.md` is hash-gated. `task present` records the version offered to the user. `task confirm` accepts only that exact hash. Every command that starts execution calls the gate again, so editing TASK.md later invalidates the confirmation.

The presented and confirmed texts are retained under `state/`. After worker initialization the
overall plan is frozen; `task present` refuses an in-place rewrite. Use
`qpres task restore-confirmed <slug>` after accidental drift. A materially different plan should
be a new confirmed task until an explicit amendment/migration mechanism exists.

## Directory ownership

```text
tasks/<slug>/
├── TASK.md
├── downloads/
│   ├── originals/        retained source files
│   ├── text/             shared worker corpus
│   ├── metadata/         provenance and extraction reports
│   └── INDEX.md
├── logs/
│   └── planner.jsonl
├── state/
│   └── task.json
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

The separation is procedural and auditable rather than an operating-system security boundary. Since the selected Codex launch mode removes sandboxing, the agents technically inherit broad access. The CLI validates path ownership and immutable hashes, and `qpres audit` detects common boundary drift; use an isolated VM/container to obtain a real security boundary.

## Review request integrity

A worker1 request stores:

- source directory and source manifest hash;
- render report path and hash;
- request number and UTC timestamp;
- presentation ID and task confirmation hash.

The request record, source manifest, worker1 HTML/PDF, and render report are cross-hashed. The
request record itself remains immutable; review decisions are separate records. Approval adds a
state-bound approval-record hash, and finalization adds a state-bound release-record hash.

worker2 cannot decide a request if the source has changed. Approval copies the exact request snapshot into worker2's approved tree. Finalization requires a valid approval record, successful approved-tree render report, HTML/PDF mechanical checks, and unchanged approved source.

## Three-minute supervision

`qpres supervise <slug> --record` reports log age and workflow inconsistencies. Default guidance is:

- fresh log: continue;
- more than 6 minutes without a relevant log: inspect and steer;
- more than 9 minutes without a log, or repeated identical failures: consider stop/restart from checkpoint;
- any boundary/hash violation: stop immediately, audit, and restart only after the state is repaired.

These thresholds are heuristics. The binding requirement is that the planner checks at least every 180 seconds while workers are active.

## Rendering contract

The standard source renders separately to:

- `revealjs`: offline HTML with embedded resources;
- `beamer`: PDF through XeLaTeX by default.

`qpres render` sets `QUARTO_PYTHON` to the repository virtual environment when available, captures stdout/stderr, finds the output artifacts, and validates basic structure. Mechanical validation is not content review.

The source tree must be self-contained and contain no symlinks. A revealjs release fails
mechanical validation when scripts, stylesheets, images, fonts, or other rendering resources are
not embedded in the HTML. Ordinary external hyperlinks are allowed because they do not prevent
the deck itself from rendering offline.

## Reference extraction contract

`qpres reference ingest`:

1. copies or downloads the source into `downloads/originals`;
2. for PDF, invokes `pdftotext -layout` from Python;
3. measures extraction density and falls back to `pypdf` if needed;
4. when extraction remains sparse and OCR mode is `auto`, renders pages with PyMuPDF and calls Tesseract;
5. writes UTF-8 text and provenance metadata into the shared task downloads tree.

OCR is a last resort. Mathematical formulas and diagrams require checking against the original PDF; extracted text is an access layer, not an authoritative substitute.
