# Workflow specification

## Task phases

```text
task_draft
  → awaiting_user_confirmation       qpres task present
  → confirmed                        qpres task confirm
  → working                          qpres workflow init
  → awaiting_first_delivery_feedback optional pilot gate
  → awaiting_user_continuation       stop_mode=each
  → complete                         all presentations finalized
```

Only the top-level `TASK.md` is bound to a cryptographic confirmation value. Every production command calls the gate. No other file uses a hash.

## Presentation states

```text
planned
  → lesson_authoring
  → integration_ready
  → initial_review_requested
  → initial_reviewing
  → initial_revision
  → incremental_review_requested
  → incremental_reviewing
  → pre_final_revision
  → final_review_requested
  → final_reviewing
  → terminal_revision
  → release_closure_requested
  → release_approved
  → finalized
```

The three substantive rounds are globally fixed and cannot be skipped, repeated, or extended. `initial_revision`, `pre_final_revision`, and `terminal_revision` are author-side stages even when a round has zero findings; this keeps the protocol predictable.

## Directory structure

```text
tasks/<slug>/
├── TASK.md
├── EXECUTION-POLICY.yaml
├── REVIEW-PROFILE.yaml
├── PRESENTATION-PLAN.yaml
├── standards/
├── downloads/
├── logs/
├── token-usage/
├── state/
├── work/presentations/<id>/
│   ├── authors/lessons/<lesson-id>/
│   │   ├── TASK-author.md
│   │   ├── PEDAGOGY-MAP.md
│   │   ├── EXAMPLE-MAP.md
│   │   ├── TERMINOLOGY.md
│   │   ├── SEMANTIC-OBJECTS.yaml
│   │   ├── ASSET-INVENTORY.yaml
│   │   ├── CHECKPOINT.json
│   │   └── source/lesson.qmd
│   ├── integration/
│   │   ├── TASK-integrator.md
│   │   ├── source/
│   │   ├── build/
│   │   ├── DECK-MANIFEST.yaml
│   │   ├── SELF-CHECK.md
│   │   ├── FEEDBACK-RESPONSE.md
│   │   ├── CHANGED-SECTIONS.md
│   │   ├── RELEASE-RETROSPECTIVE.md
│   │   └── CHECKPOINT.json
│   ├── reviews/
│   │   ├── coordinator/
│   │   │   ├── TASK-review-coordinator.md
│   │   │   ├── CHECKPOINT.json
│   │   │   └── health-latest.json
│   │   ├── specialists/<channel>/
│   │   │   ├── TASK-specialist-reviewer.md
│   │   │   └── CHECKPOINT.json
│   │   ├── finding-registry.yaml
│   │   ├── context-bundles/
│   │   └── rounds/<round>/request-####/
│   └── release/
│       ├── TASK-release-coordinator.md
│       ├── CHECKPOINT.json
│       ├── approved/source/
│       └── approved/build/
└── deliverables/<id>/
```

## Authoring concurrency

The plan explicitly lists lesson units. `max_parallel_lesson_authors` caps concurrently spawned lesson authors; it does not alter the logical decomposition. A lesson author owns exactly one directory. The integrator begins only after all lessons required by a presentation have status `completed`.

Presentations themselves may also be pipelined up to `max_active_presentations`. `pilot_mode: pause` overrides this for the initial run and activates only the first presentation.

## Structured author evidence

Lesson completion validates the source and required structured files. The evidence has complementary purposes:

- pedagogy map: concept chains, audience entry, expected gain, misconception, recovery;
- example map: example role and genuine change from demonstration;
- terminology: preferred student-visible language and notation;
- semantic objects: dimensions, symbols, coordinates, units, assumptions, validity range;
- asset inventory: provenance, license, generator, semantic link;
- checkpoint: durable status and next action.

The integrator's deck manifest is the machine-readable center linking stable slide IDs to lessons, concept chains, semantic objects, examples, assets, and sources.

## Review requests without non-TASK hashes

A request copies the current canonical source, actual HTML/PDF, render report, inspection report, self-check, and relevant author response into a numbered request directory. Source and rendered evidence are made read-only. The request record is updated only by the review state machine.

The workflow intentionally does not calculate a fingerprint for these files. Read-only snapshots, isolated role directories, stable request numbers, and state transitions provide accidental-drift protection; they are not a defense against an unrestricted malicious process.

Each specialist receives a generated scope document from one of:

```text
templates/FULL-REVIEW-CONTEXT.template.md
templates/INCREMENTAL-REVIEW-CONTEXT.template.md
```

The terminal request carries `CONTEXT.md`, generated from `TERMINAL-CLOSURE-CONTEXT.template.md`, so closure cannot be mistaken for another exploratory review. Structured record shapes are documented under `schemas/`; runtime validators remain the source of enforcement.

## Three rounds

### Initial

- scope: complete source and rendered evidence;
- five channels required;
- new findings allowed;
- every finding receives a channel-prefixed stable ID.

### Incremental

- scope: initial findings, author response, changed-sections declaration, current rendered evidence, and direct dependencies;
- every channel must account for all initial findings it opened;
- new IDs are rejected;
- statuses: `resolved`, `still-open`, `withdrawn`, `insisted`.

### Final

- scope: complete candidate again;
- five channels required;
- new findings allowed, with IDs not previously registered.

Every round requires an aggregate. Completion order must equal the prefix of:

```text
initial, incremental, final
```

## Terminal closure

After final aggregation, the integrator performs one terminal revision and submits a closure-only request. The release coordinator checks that every finding still unresolved after all three rounds appears in both the author response and the closure report. It records those findings as `closed_terminal`, copies the source to a read-only approved tree, and cannot introduce a new substantive finding.

If a semantic problem is discovered during release build, `qpres review reopen` archives the approved tree and returns to terminal revision. The process does not call that a fourth review round.

## Rendering and inspection

```text
QMD → Quarto Reveal.js HTML (once) → Playwright/Chromium PDF
```

The render report records paths, source inventory, commands, tool output, artifact sizes, the input HTML path, and whether PDF printing used the current render. It does not record a hash.

Inspection is separate and mandatory before review and release. It checks:

- self-contained HTML resources;
- Reveal structure and unique IDs;
- DOM overflow/clipping and computed text size;
- JavaScript errors and attempted external requests;
- student-visible production-language leakage;
- PDF header, page count, dimensions, and text extraction.

Every inspection report states `screenshots_used: false`.

## Supervision ownership

The review coordinator is started before lesson authors and owns detailed supervision within an active presentation. It reads per-role UTC logs, checkpoints, and durable file progress, then steers before restarting. It records the detailed snapshot with:

```text
qpres supervise <slug> --coordinator --presentation <id> --record
```

The main planner calls:

```text
qpres supervise <slug> --wait --record --interval 1200
```

The wait ends after twenty minutes or a delivery-count increase. Planner supervision only considers active presentations. Recommended high-level states include healthy progress, silent but durable progress, coordinator inspection, and checkpoint restart.

## User pauses

A delivery increments `delivery_count` and then applies:

1. if all presentations are finalized: `complete`;
2. else if first-delivery pilot has not been satisfied: `awaiting_first_delivery_feedback`;
3. else if stop mode is `each`: `awaiting_user_continuation`;
4. otherwise: `working`, followed by activation of available planned presentations.
