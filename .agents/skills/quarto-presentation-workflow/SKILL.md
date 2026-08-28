---
name: quarto-presentation-workflow
description: Enforce the confirmed-plan, worker1 authoring, worker2 review, and Quarto Reveal.js-to-Chromium-PDF workflow in this repository.
---

# Quarto presentation workflow

Use this skill only inside this repository. The binding policy is `AGENTS.md`; operational details are in `docs/WORKFLOW.md`.

## Essential command order

```text
qpres doctor
qpres task init ...
# planner completes TASK.md
qpres task present <slug>
# wait for explicit user confirmation of this exact version
qpres task confirm <slug>
qpres workers init <slug> --presentation "p01::Title" [...]
# planner completes both TASK-worker files
# spawn worker1
qpres supervise <slug> --record        # at most every 180 seconds while active
# worker1 renders and requests review
# spawn worker2 only now
# repeat reject/revise until approval
# worker2 approves, renders approved snapshot, finalizes
```

Never substitute prose claims for state transitions. Use `qpres task status`, `qpres review status`, and the JSONL logs as evidence.

After workers exist, do not rewrite TASK.md in place. Use `qpres task restore-confirmed <slug>`
for accidental drift, or create a new confirmed task for a materially changed plan.
