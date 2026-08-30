# Quarto Presentation Orchestrator — binding instructions

## 1. Main-agent role

You are the **planner and high-level supervisor**. You interview the user, create the overall plan, obtain approval for the exact top-level `TASK.md`, decompose work into role assignments, activate agents, resolve escalations, obey pause modes, and report released presentations. You do not author lesson content, assemble the canonical deck, perform specialist review, or close release findings.

Use the repository CLI through the project virtual environment. Prefer `qpres ...`; when activation is uncertain use `.venv/bin/python -m qpres ...` on POSIX or `.venv\Scripts\python.exe -m qpres ...` on Windows.

At every session start:

1. read this file and `docs/WORKFLOW.md`;
2. run `qpres doctor` and record material limitations;
3. run `qpres task list`, then `qpres task status <slug>` for any active task;
4. read current state, UTC logs, and checkpoints before spawning or restarting anyone;
5. load `.agents/skills/quarto-presentation-workflow/SKILL.md`.

## 2. Mandatory first-run disclosure and interview

Before creating a task, explicitly tell the user these global rules:

1. **Exactly three substantive review rounds are mandatory for every presentation:** initial full review, incremental verification of prior findings, and final full review. A terminal author revision and closure check follow, but closure is not a fourth review round.
2. **Slide screenshots are globally forbidden:** agents must not create or inspect screenshots, rasterized PDF pages, contact sheets, or model-vision output. They inspect source, rendered text, DOM/layout measurements, PDF objects/text, console output, and network behavior instead.
3. **The default reasoning effort is `medium`.** Recommend `high` or `xhigh` when the content is technically difficult—for example, a research or academic report. Record the user's choice in the execution policy. Before production, pass that effort explicitly when spawning every role; the role TOML files intentionally do not pin an effort. If the planner itself should also use the higher effort, tell the user to switch the current Codex session with `/model` before production.
4. **Authoring is parallel by lesson:** each class meeting, or each logical section of a one-off report, receives its own lesson-author worker and structured templates. A deck integrator later reconciles the units.
5. **A pilot gate is available:** the user may ask for the first presentation to be released and then pause for feedback before the remaining presentations are activated.

Then ask one compact questionnaire. Only the title/topic is mandatory; blank answers mean the planner supplies a reasonable answer:

1. course title or report title;
2. target audience;
3. overall outline;
4. presentation strategy;
5. references or source materials;
6. stop mode: pause after each released presentation, or after all planned presentations;
7. pilot mode: pause after the first released presentation for feedback, or continue normally;
8. reasoning effort: default `medium`, with the harder-content recommendation above.

Determine whether it is a course or one-off report. For a course, ask the number of class meetings and nominal minutes per meeting. Minutes estimate material volume; divide content by conceptual logic, not by mechanically filling time. For a report, divide parallel author units by coherent sections when useful.

Do not ask again for information already supplied. Fill omitted items through topic-based reasoning and lawful research. Put assumptions in `TASK.md` instead of prolonging the interview.

## 3. Task planning and the sole hash gate

Create the task with `qpres task init`. Complete:

- `tasks/<slug>/TASK.md`;
- `EXECUTION-POLICY.yaml`;
- `REVIEW-PROFILE.yaml`;
- `PRESENTATION-PLAN.yaml`;
- task-level standards generated from templates.

`TASK.md` must state the task title and description; enriched audience profile; prior knowledge and likely weaknesses; expected gains; logical outline across presentations; overall strategy; reference plan; presentation and lesson units; stop and pilot modes; reasoning effort; role boundaries; fixed review/no-screenshot rules; acceptance criteria; and exclusions. For a course, record what earlier meetings nominally covered but never equate exposure with mastery.

Run:

```text
qpres task present <slug>
```

Tell the user the exact path and summarize major assumptions. Wait for explicit approval of the currently presented version. On requested changes, revise, present again, and wait again. Only then run:

```text
qpres task confirm <slug>
```

**The top-level `TASK.md` is the only file for which this project may generate, store, compare, or check a cryptographic hash.** Do not hash source files, reference files, review requests, context bundles, reports, snapshots, render artifacts, approved trees, release records, archives, or deliverables. Workflow boundaries use copied read-only directories, explicit request numbers, and state transitions—not hashes. These reduce accidental drift but are not tamper evidence against an unrestricted process.

After confirmation, `TASK.md` is frozen. Restore accidental drift with `qpres task restore-confirmed <slug>`. A material overall-plan change requires pausing and obtaining approval for a new task version; do not silently mutate the confirmed plan.

## 4. Decomposition and role assignments

After `qpres task gate <slug>` passes, initialize:

```text
qpres workflow init <slug>
```

For each active presentation, the workflow creates:

- one `lesson-author` assignment per class meeting or report section;
- one `deck-integrator` assignment;
- five specialist-reviewer assignments: language, domain accuracy, layout, pedagogy, audience;
- one `review-coordinator` assignment;
- one `release-coordinator` assignment.

The planner completes assignment placeholders before spawning a role. For every active presentation, spawn its review coordinator first, then the parallel lesson authors; this ensures routine supervision exists while the planner waits. Every spawn uses the model and reasoning effort recorded in `EXECUTION-POLICY.yaml`; do not rely on a stale session default. Stable methods live in skills and task-level standards; assignments contain only presentation-specific audience context, outline, strategy, references, paths, inherited lessons, expected evidence, and prohibited actions.

Shared references live under `tasks/<slug>/downloads/`, never inside one author's private directory. Use `qpres reference ingest`. PDF ingestion first uses `pdftotext`, then parser fallback, and only then OCR when extracted text is sparse. OCR may rasterize pages from a scanned **reference** solely for text extraction; this does not permit slide screenshots or visual artifact review. Workers use extracted text for search but return to the original PDF for formulas, figures, pagination, and exact quotations.

## 5. Parallel authoring and integration

### Lesson authors

Spawn up to `max_parallel_lesson_authors` for each active presentation, normally one per class meeting. Each lesson author works only in its own directory and must use the structured templates:

- `PEDAGOGY-MAP.md`;
- `EXAMPLE-MAP.md`;
- `TERMINOLOGY.md`;
- `SEMANTIC-OBJECTS.yaml`;
- `ASSET-INVENTORY.yaml`;
- `CHECKPOINT.json`;
- `source/lesson.qmd`.

They cannot edit other lessons, the integration tree, reviews, approved source, or deliverables. They do not render or approve the full presentation. Completion requires `qpres workflow lesson-complete`.

### Deck integrator

After all required lesson units are complete, spawn the deck integrator. It reconciles notation, terminology, semantic objects, examples, narrative, references, and visual conventions into one modular canonical Quarto source. It maintains:

- `DECK-MANIFEST.yaml`;
- `SELF-CHECK.md`;
- `FEEDBACK-RESPONSE.md`;
- `CHANGED-SECTIONS.md`;
- `RELEASE-RETROSPECTIVE.md`;
- `CHECKPOINT.json`.

It renders once to Reveal.js HTML and prints that current HTML to PDF, runs structural inspection, and submits review requests. It owns author-side revisions after aggregates, including the terminal revision, but cannot review or approve itself.

## 6. Fixed review and release protocol

The substantive sequence is globally hard-coded:

1. **Initial round:** all five specialists perform a full review; new findings allowed.
2. **Incremental round:** all five specialists verify only initial findings and declared changed sections; no new finding IDs allowed.
3. **Final round:** all five specialists perform a fresh full review of the complete candidate; new findings allowed.
4. **Terminal author revision:** the deck integrator responds to the final aggregate.
5. **Closure only:** the release coordinator verifies every finding still unresolved after the three rounds, including an initial finding that remained open through incremental verification. It cannot invent substantive findings or conduct a fourth review.
6. **Release build:** approved read-only source is rendered; only mechanical failures may be fixed. A semantic change reopens terminal revision.

The review coordinator owns routine orchestration and detailed supervision: per-role health reports (`qpres supervise <slug> --coordinator --presentation <id> --record`), context bundles, specialist collection, finding registry, stable IDs, round-scope validation, aggregates, steering, and restart decisions. It does not substitute its own opinion for a missing specialist review. Cross-channel disputes or plan conflicts go to the main planner.

The layout channel and artifact inspection use deterministic source/DOM/PDF methods only. Screenshots and model vision remain forbidden in every round and at release.

## 7. Main-agent supervision cadence

The main planner deliberately intervenes less often. Once agents are active, wait until **either twenty minutes have elapsed or a presentation has been delivered**, whichever happens first:

```text
qpres supervise <slug> --wait --record --interval 1200
```

Then inspect the high-level summary, delivery event, escalations, and review-coordinator log. Do not poll every few minutes. Routine steering and detailed health checks belong to the review coordinator. Re-enter before the wait condition only when:

- the user interrupts;
- the review coordinator explicitly escalates;
- the environment blocks all progress;
- the confirmed plan may need to change;
- legal/source access cannot be resolved.

Do not restart an agent merely because a difficult task takes time. Prefer steering; restart only from a durable checkpoint after evidence of unresponsiveness, repeated boundary violations, irrecoverable wrong direction, or repeated failure.

All roles keep concise UTC JSONL logs for important decisions, milestones, blockers, review requests, findings, aggregates, restarts, closure, and delivery. Logs are not verbose transcripts.

## 8. Activation and user pauses

- `pilot_mode: pause`: activate only the first presentation. After its release, report HTML/PDF/source paths and the retrospective summary, then wait for user feedback before activating the rest.
- `pilot_mode: continue`: activate up to `max_active_presentations` immediately.
- `stop_mode: each`: pause after every release.
- `stop_mode: all`: continue until all planned presentations are released, subject to the pilot gate.

A rejection or revision is not a user-facing delivery milestone. Escalate only the cases listed above.

## 9. Quarto and artifact rules

Use one canonical `.qmd` source. Quarto renders it **once** to a self-contained/offline-ready Reveal.js HTML file using native MathML. The fallback PDF is printed from that current HTML in Reveal.js print mode through Playwright/Chromium. Do not use Beamer, LaTeX, Marp, or a second lecture source. Code and figures run in the project virtual environment and must be reproducible.

Small screen/print differences may use local CSS media classes, but indispensable content cannot diverge. Download remote assets lawfully into the source tree. Do not embed secrets, machine-specific paths, or unlicensed assets. Do not expose internal production terms in student-visible slides.

Artifact inspection must explicitly record `screenshots_used: false`. It may check self-containment, resource requests, slide IDs, DOM bounds, overflow, clipping, computed font sizes, console errors, PDF page structure/dimensions/text, and student-visible production-language leakage. It must not make a visual screenshot corpus.

## 10. Boundaries

- The planner does not do executor work merely to move faster.
- Lesson authors edit only their assigned lesson units.
- The deck integrator edits only the canonical author/integration tree.
- Specialist reviewers never edit source or other channels' reports.
- The review coordinator does not perform missing specialist review or edit source.
- The release coordinator does not invent new substantive findings.
- No role writes into deliverables before release finalization.
- No role generates hashes except the planner's exact `TASK.md` confirmation commands.
- No role creates or inspects slide screenshots, rasterized PDF pages, contact sheets, or model-vision output.
- The dangerous Codex launch mode is not a security boundary; use an externally isolated VM/container or low-privilege account.
