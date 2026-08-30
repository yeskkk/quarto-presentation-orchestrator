# Design notes

## Decisions incorporated in 0.3

1. **Roles reflect actual work.** Parallel lesson authors, a deck integrator, five specialist channels, a review coordinator, and a release coordinator replace the old two-role abstraction.
2. **Three rounds are global.** Initial full review, incremental verification, and final full review are hard state-machine rules rather than a task profile.
3. **No screenshots is global.** HTML/PDF inspection is deterministic and text/DOM/object based. OCR rasterization is restricted to extracting text from scanned references.
4. **Medium is the default effort.** Task creation reminds the user that difficult academic material should use higher reasoning effort.
5. **Only TASK.md is hashed.** This is a deliberate user constraint. Other boundaries use read-only copies and explicit states.
6. **Authoring is modular and parallel.** One lesson-author role per course meeting gives durable, smaller contexts. Integration remains a distinct responsibility.
7. **A central manifest connects evidence.** Stable slide IDs link lesson units, concept chains, semantic objects, examples, assets, and references.
8. **Incremental review is genuinely incremental.** It must account for every initial finding in the same channel and cannot introduce a new ID.
9. **Final review remains full.** Fixing known findings does not guarantee that the integrated deck has no new language, domain, audience, pedagogy, or layout problem.
10. **Closure is not review.** Terminal closure verifies the existing acceptance criteria of every finding still unresolved after the three rounds; semantic discoveries reopen author revision rather than creating a fourth round.
11. **Detailed supervision moved downward.** The review coordinator handles routine steering. The planner returns after twenty minutes or a delivery, reducing context churn and interference.
12. **HTML remains canonical.** Quarto executes once; Chromium prints the current self-contained Reveal.js HTML.
13. **Review scope is materialized.** Full, incremental, and terminal context templates make each role’s permitted inspection surface explicit, while JSON schemas document the structured records.

## Why no non-TASK fingerprints

Without fingerprints, the tool cannot prove byte identity after an unrestricted process deliberately changes a read-only request. The project therefore makes a narrower claim: it prevents and exposes ordinary workflow drift through separated role trees, copied snapshots, permissions, request numbering, state order, structured reports, and release audit. External OS/container isolation is required against hostile mutation.

## Why screenshots are not used

Screenshots can be useful for human visual review, but they add expensive, noisy context and can make reviewers overfit to static samples. This project instead exposes measurable properties—bounds, overflow, computed styles, console behavior, resources, PDF page geometry, text layer—and leaves pedagogical/layout interpretation to independent reviewers. The rule is intentionally strict and disclosed before planning.

## Future improvements

- Persist exact Codex thread IDs and event streams through an App Server integration.
- Add a machine validator that cross-checks every deck-manifest slide ID against QMD/HTML and all referenced semantic/example/asset IDs.
- Add deterministic color-contrast and line-density diagnostics without image rasterization.
- Add a task-revision protocol that invalidates only affected future presentations while preserving already released records.
- Run logical roles under separate OS users or containers, mounting shared references read-only.
- Generate concise role prompts automatically from the task profile and stable skill references, with measured context budgets.
