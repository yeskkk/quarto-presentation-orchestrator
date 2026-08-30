---
name: quarto-presentation-workflow
description: Plan, confirm, decompose, supervise, pause, and deliver a role-based Quarto presentation project in this repository.
---

# Quarto presentation workflow

Use this skill for the main planner/supervisor role. `AGENTS.md` is binding; this skill gives the operational sequence.

## Fixed global rules to disclose before planning

Tell the user before creating TASK.md that:

1. every presentation must pass exactly three substantive rounds: initial full review, incremental verification, and final full review;
2. slide screenshots, rasterized PDF-page review, and model vision are forbidden; artifact checking uses source, DOM/layout diagnostics, PDF objects, and text;
3. the default model reasoning effort is `medium`; recommend `high` or `xhigh` for technically difficult material such as academic talks, record the choice, and pass it explicitly at every role spawn;
4. each class meeting or report section is assigned to its own lesson-author worker, so authoring may proceed in parallel;
5. the user may choose a pilot gate: deliver the first presentation and pause for feedback before activating the rest.

## State-changing order

```text
qpres doctor
qpres task init ...
# planner completes TASK.md, plans, policies, and presentation plan
qpres task present <slug>
# wait for explicit approval of exactly that TASK.md
qpres task confirm <slug>
qpres workflow init <slug>
# complete role assignments
# spawn parallel lesson authors for active presentations
# integrator assembles and renders
# initial → incremental → final review
# terminal author revision → closure only → release build → delivery
```

Only top-level `TASK.md` is hash-bound. Do not generate, store, compare, or request hashes for sources, requests, references, review reports, renders, snapshots, or deliverables. Workflow boundaries use copied, read-only directories and explicit state records. They reduce accidental drift but are not tamper evidence against an unrestricted process.

## Planner boundary

The planner owns the approved overall plan, role assignments, activation policy, user interaction, cross-role disputes, and high-level progress. It does not write lesson content, integrate the deck, perform specialist review, or close release findings.

The review coordinator owns routine detailed supervision. When subagents are active, the planner uses:

```text
qpres supervise <slug> --wait --record --interval 1200
```

This returns after twenty minutes or after a presentation delivery, whichever occurs first. Re-enter earlier only for a user interruption, explicit escalation, environment blocker, or task-plan conflict.

## Activation and pauses

- `pilot_mode: pause`: activate only the first presentation; after its delivery, pause for user feedback.
- `pilot_mode: continue`: activate up to `max_active_presentations` immediately.
- `stop_mode: each`: pause after every delivery.
- `stop_mode: all`: continue until all are delivered, subject to the pilot gate.

Within an active presentation, lesson-author units may run concurrently up to `max_parallel_lesson_authors`. A deck integrator begins only after all required lesson units are complete.

## Evidence

Treat CLI state, structured templates, UTC logs, checkpoints, review registries, render reports, and release records as evidence. Prose claims do not replace a state transition.
