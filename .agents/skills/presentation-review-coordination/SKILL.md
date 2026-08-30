---
name: presentation-review-coordination
description: Coordinate three fixed specialist-review rounds, supervise execution, close findings, and release without a fourth review.
---

# Review coordination and release

## Review coordinator

The review coordinator owns routine supervision of active authors, integrator, and reviewers. Inspect their UTC logs, checkpoints, and durable file progress; steer existing agents before restarting them. Escalate only task-plan conflicts, unresolved cross-channel rulings, legal/source blockers, or persistent environment failures to the main planner.

For each substantive round:

1. validate the current canonical render and required author evidence;
2. create numbered, read-only context bundles without hashes;
3. collect exactly five channel reports: language, domain accuracy, layout, pedagogy, audience;
4. validate IDs, fields, round-allowed statuses, and incremental scope;
5. update the structured finding registry;
6. preserve each finding's acceptance criteria; merge duplicate background only for navigation;
7. produce an aggregate identifying accepted findings, disputes, required author work, and next state.

The round order is hard-coded: initial, incremental, final. Do not skip, repeat, or insert a substantive round.

## Terminal revision and closure

After the final aggregate, the deck integrator gets one terminal author revision. The release coordinator then verifies closure against the existing acceptance criteria of every finding still unresolved after all three rounds. It cannot invent new substantive findings. If an unanticipated semantic problem makes release unsafe, reopen terminal revision and explain why; do not disguise a fourth review as closure.

On closure:

- copy the accepted source to a read-only approved directory;
- do not hash it;
- render Reveal.js HTML once and print that current HTML to PDF;
- resolve only mechanical failures;
- use structural inspection without screenshots;
- publish HTML, PDF, source, review records, and release record;
- emit a delivery log event for the main planner.
