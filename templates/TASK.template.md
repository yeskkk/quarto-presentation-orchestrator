# TASK — [[TASK_TITLE]]

> **Task directory:** `tasks/[[TASK_SLUG]]/`  
> **Task type:** [[TASK_KIND]]  
> **Nominal meetings:** [[SESSION_COUNT_OR_NA]]  
> **Minutes per meeting:** [[MINUTES_OR_NA]]  
> **Stop mode:** `[[STOP_MODE]]`  
> **First-delivery pilot:** `[[PILOT_MODE]]`  
> **Default role model:** `gpt-5.6-sol`  
> **Default reasoning effort:** `[[REASONING_EFFORT]]`

## Non-negotiable workflow rules disclosed before confirmation

1. Every presentation receives exactly three substantive review rounds: full initial review, incremental re-review, and full final review. After the final reports, the author makes one terminal revision and the release coordinator performs closure only; there is no fourth exploratory review.
2. Slide screenshots, rasterized slide contact sheets, and model-vision review are forbidden. Layout and artifact review use QMD, HTML DOM, computed styles, resource requests, console output, PDF object data, and text extraction only. Transient page rendering used solely for OCR of a source reference is not slide review.
3. The default reasoning effort is `[[REASONING_EFFORT]]`. For difficult material—especially a research or academic talk—the planner must explicitly recommend `high` or `xhigh` before the user confirms this TASK.
4. Only this top-level `TASK.md` is protected by a confirmation hash. No other source, request, reference, artifact, approval, release, or package file receives or checks a hash.
5. Course meetings are parallel authoring units: one lesson-author worker per meeting. A deck integrator assembles their structured modules into one canonical presentation.

## 1. Task name, directory, and content introduction

**Name:** [[TASK_TITLE]]

**Directory:** `[[TASK_SLUG]]`

[[CONTENT_INTRODUCTION]]

## 2. Target audience

### 2.1 Prior knowledge

[[AUDIENCE_PRIOR_KNOWLEDGE]]

### 2.2 Likely weaknesses and unreliable prior exposure

[[AUDIENCE_LIKELY_WEAKNESSES]]

For a course, earlier meetings may be treated as material the audience has encountered, never as material they have mastered.

### 2.3 Expected gains

[[AUDIENCE_EXPECTED_GAINS]]

## 3. Overall outline

[[OVERALL_OUTLINE]]

Time estimates determine the amount of material, not the conceptual partition. Presentation boundaries and lesson modules follow content logic rather than mechanically filling minutes.

## 4. Overall presentation strategy

[[OVERALL_PRESENTATION_STRATEGY]]

The strategy should be specific enough to guide later assignments but should leave lesson authors and the deck integrator room to make local choices.

## 5. References and intended uses

[[REFERENCE_PLAN]]

All shared references belong under `tasks/[[TASK_SLUG]]/downloads/`. Extracted text supports search; exact formulas, diagrams, quotations, and page references must be checked against the original.

## 6. Planned presentations and meeting units

[[PRESENTATION_AND_LESSON_PLAN]]

The planner must mirror this structure in `PRESENTATION-PLAN.yaml` before initializing production.

## 7. Production and stopping policy

- Stop mode: `[[STOP_MODE]]`.
- First-delivery pilot: `[[PILOT_MODE]]`. When set to `pause`, the first delivered presentation is shown to the user and production pauses for feedback even if the general stop mode is `all`.
- Maximum parallel lesson authors: [[MAX_PARALLEL_LESSON_AUTHORS]].
- Maximum simultaneously active presentation pipelines: [[MAX_ACTIVE_PRESENTATIONS]].
- Main-agent supervision occurs after twenty minutes or immediately when a presentation is delivered, whichever happens first. The review coordinator owns detailed supervision, steering, and checkpoint-based restarts inside an active presentation.

## 8. Role separation

### Planner/main agent

Plans, obtains confirmation, creates assignments, activates presentation pipelines, handles genuine plan changes and user milestones, and reads aggregate supervision reports. It does not author lesson content, conduct specialist review, or micromanage active workers.

### Lesson authors

One worker handles one meeting or report section. Each uses the required structured maps and produces a modular lesson source. Lesson authors do not merge the deck, self-review, or edit another unit.

### Deck integrator

Assembles completed lesson modules, reconciles terminology and semantic objects, builds the canonical QMD, responds to findings, and performs actual HTML/PDF self-inspection. It does not approve its own work.

### Specialist reviewers

Five independent channels review language, domain accuracy, layout/artifact behavior, pedagogy, and audience fit. Each edits only its report and structured findings.

### Review coordinator

Supervises lesson authors, the integrator, and specialist reviewers; creates context bundles; ensures all reports are complete; adjudicates ordinary duplication; asks the planner only for genuine disputes; and advances the fixed three-round state machine.

### Release coordinator

After terminal revision, verifies closure evidence, creates the read-only release snapshot, performs the final mechanical build, and publishes. It may not open a fourth substantive review round.

## 9. Acceptance criteria

[[ACCEPTANCE_CRITERIA]]

Each delivered presentation includes one canonical source tree, one self-contained Reveal.js HTML, one Chromium-printed PDF from that HTML, structured author evidence, all three review rounds, terminal closure, render/inspection reports, and concise UTC logs.

## 10. Explicit exclusions

[[EXCLUSIONS]]
