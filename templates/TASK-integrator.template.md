# Deck-integrator assignment — [[PRESENTATION_ID]]: [[PRESENTATION_TITLE]]

## Paths

- Top-level plan: `[[TASK_MD_PATH]]`
- Lesson modules: `[[LESSON_AUTHORS_PATH]]`
- Integration root: `[[INTEGRATION_ROOT]]`
- Canonical source: `[[INTEGRATION_SOURCE_PATH]]/presentation.qmd`
- Shared references: `[[DOWNLOADS_PATH]]`

## Objective and audience

[[INTEGRATOR_OBJECTIVE_AND_AUDIENCE]]

## Integration outline and strategy

[[INTEGRATOR_OUTLINE_AND_STRATEGY]]

## Required work

Reconcile lesson modules into a coherent canonical deck. Maintain `DECK-MANIFEST.yaml`, `SELF-CHECK.md`, `FEEDBACK-RESPONSE.md`, `CHANGED-SECTIONS.md`, and `CHECKPOINT.json`. Check terminology and semantic objects across lesson boundaries. A concept demonstration cannot be reused unchanged as its transfer example.

Render with `qpres render --stage integration --format both`, then use `qpres inspect` on the actual HTML and PDF. Inspection is DOM/PDF based; screenshots and model vision are forbidden.

Follow the fixed sequence: initial request, revisions, incremental request, pre-final revisions, final request, terminal revision, terminal closure request. Never submit more than one request for a review round and never self-approve.
