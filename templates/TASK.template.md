# TASK — [[TASK_TITLE]]

> **Task directory:** `tasks/[[TASK_SLUG]]/`  
> **Task type:** [[TASK_KIND]]  
> **Stop mode:** [[STOP_MODE]]  
> **Plan status:** awaiting explicit user confirmation

## 1. Task name and introduction

**Name:** [[TASK_NAME]]

**Content introduction:**  
[[CONTENT_INTRODUCTION]]

**Scope boundaries:**  
[[SCOPE_AND_EXCLUSIONS]]

## 2. Target audience

### Prior knowledge

[[AUDIENCE_PRIOR_KNOWLEDGE]]

### Likely gaps and misconceptions

[[AUDIENCE_LIKELY_GAPS]]

### Expected gains

After the full sequence, the audience should be able to:

[[AUDIENCE_EXPECTED_GAINS]]

## 3. Course/report scale

- Number of meetings: [[SESSION_COUNT_OR_NA]]
- Nominal minutes per meeting: [[MINUTES_OR_NA]]
- Use of time estimate: it controls the amount of material only. Presentation units below are divided by conceptual logic, not by mechanically matching meeting boundaries.

## 4. Overall logical outline

[[OVERALL_OUTLINE]]

## 5. Overall presentation strategy

[[OVERALL_STRATEGY]]

The strategy should favor the audience's expected gains over exhaustive coverage. It should specify the balance among motivation, definitions, examples, proofs/derivations, computation, visual explanation, exercises, and recap without descending to slide-by-slide instructions.

## 6. Planned presentation units

| ID | Working title | Coherent instructional job | Dependencies | Intended outcome |
|---|---|---|---|---|
| [[PRESENTATION_ID]] | [[PRESENTATION_TITLE]] | [[PRESENTATION_JOB]] | [[DEPENDENCIES]] | [[OUTCOME]] |

## 7. References and source use

[[REFERENCES]]

For each source, record its bibliographic identity or lawful location, which parts of the plan it supports, and whether it must be downloaded/extracted into `downloads/` after confirmation.

## 8. Deliverables and acceptance criteria

Each approved presentation must provide:

- one canonical Quarto source tree;
- a self-contained/offline-ready revealjs HTML presentation;
- a PDF fallback printed by Chromium from the exact approved Reveal.js HTML;
- reproducible Python code and local assets;
- a worker1 render report, worker2 review report, approval record, final render report, and UTC logs.

Substantive acceptance criteria:

[[ACCEPTANCE_CRITERIA]]

## 9. Planner and worker separation

The main agent is the planner and supervisor. It writes this plan and the worker assignment documents, maintains state and logs, monitors at most every three minutes while workers are active, steers/restarts workers when justified, enforces stop mode, and communicates with the user. It does not author detailed presentation content or replace either worker.

### worker1 — author and implementer

- Model: `gpt-5.6-sol`
- Reasoning effort: `max`
- Role: create the assigned content and canonical Reveal.js source, inspect the HTML and its Chromium-printed PDF, resolve all pipeline errors, and submit a hash-bound review request.
- It may not self-approve, edit worker2 files, alter this plan, or write deliverables.

### worker2 — independent reviewer and releaser

- Model: `gpt-5.6-sol`
- Reasoning effort: `max`
- Role: remain unspawned until a valid worker1 request exists; review content independently; reject until satisfactory; approve an immutable snapshot; then perform the final HTML/PDF build while addressing only mechanical errors.
- It may not silently coauthor worker1's draft or approve a changed/unrendered source.

## 10. Workflow and stop rule

[[WORKFLOW_DETAILS]]

**Selected stop rule:** [[STOP_RULE_EXPLANATION]]

## 11. Assumptions made by the planner

[[PLANNER_ASSUMPTIONS]]
