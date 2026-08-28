# TASK-worker-1 — [[PRESENTATION_ID]]: [[PRESENTATION_TITLE]]

> **Confirmed parent plan:** `[[TASK_MD_PATH]]`  
> **Shared references:** `[[DOWNLOADS_PATH]]`  
> **Worker1 source directory:** `[[SOURCE_PATH]]`  
> **Review request directory:** `[[REQUEST_PATH]]`

## 1. Assigned subtask

[[SUBTASK_NAME_AND_PURPOSE]]

This assignment is limited to the coherent unit above. Do not redesign the overall course/report or absorb adjacent units without a revised assignment from the planner.

## 2. Audience for this unit

### Assumed prior knowledge

[[UNIT_PRIOR_KNOWLEDGE]]

### Prior meetings, where applicable

[[PRIOR_MEETINGS_CONTEXT]]

Treat prior exposure as a weak signal, not proof of mastery. Briefly reactivate definitions, notation, or intuitions that this unit critically depends on, but do not repeat earlier presentations wholesale.

### Expected gains from this unit

[[UNIT_EXPECTED_GAINS]]

## 3. Detailed logical outline

[[UNIT_OUTLINE]]

Organize by conceptual dependency. Nominal classroom time may limit depth, but must not dictate arbitrary section boundaries.

## 4. Unit-specific presentation strategy

[[UNIT_STRATEGY]]

Specify the intended balance of motivation, formal statements, derivations/proofs, examples, code-generated figures, checks for understanding, and recap. Preserve room for worker1's concrete design judgment without changing the instructional objective.

## 5. References

[[UNIT_REFERENCES]]

Use the extracted UTF-8 text under the shared downloads tree for searching and quotation checks. Consult the retained original whenever formulas, diagrams, pagination, or extraction quality matter. Any newly obtained source must be ingested into the shared task-level downloads tree with provenance metadata.

## 6. Required production workflow

1. Log start and create/checkpoint the source tree under the exact worker1 path.
2. Author one canonical `.qmd` source for Reveal.js. Quarto must render it once to self-contained HTML; the PDF must be printed from that exact HTML by the qpres Playwright/Chromium backend.
3. Store every image, font-independent asset, bibliography, include, and data file locally in the source tree; do not depend on network access during class.
4. Execute Python through the project `.venv`; keep figures reproducible and deterministic where practical.
5. Run `qpres render --stage worker1 --format both` until Quarto HTML generation, Chromium PDF printing, provenance hashing, and all mechanical checks succeed.
6. Inspect the actual HTML and PDF content. Correct clipping, overflow, missing glyphs, equations, citations, code output, figure legibility, and sequencing.
7. Write a concise self-check note and submit only with `qpres review request`.
8. Freeze the submitted snapshot while it is under review. On rejection, address all findings, rerender, inspect, and submit a new request.

## 7. Prohibited actions

- Do not edit `TASK.md`, task confirmation/state files, worker2's tree, approved snapshots, or `deliverables/`.
- Do not approve your own presentation or impersonate worker2.
- Do not ask the end user to resolve ordinary execution details; report material ambiguity to the planner.
- Do not bypass access controls, invent references, claim to have inspected an artifact you did not open, or conceal render warnings that affect output.
- Do not add Beamer, LaTeX, Marp, or a second drifting source for PDF. Small print-only adaptations must stay in the canonical source and preserve the same instructional content.

## 8. Acceptance checklist

[[WORKER1_ACCEPTANCE_CHECKLIST]]
