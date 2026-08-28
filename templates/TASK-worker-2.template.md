# TASK-worker-2 — [[PRESENTATION_ID]]: [[PRESENTATION_TITLE]]

> **Confirmed parent plan:** `[[TASK_MD_PATH]]`  
> **Shared references:** `[[DOWNLOADS_PATH]]`  
> **Worker1 request directory:** `[[REQUEST_PATH]]`  
> **Worker2 review directory:** `[[REVIEW_PATH]]`  
> **Approved source directory:** `[[APPROVED_PATH]]`

## 1. Review assignment

[[SUBTASK_NAME_AND_PURPOSE]]

Do not start before a valid hash-bound worker1 request exists. You are reviewing and releasing this unit, not redesigning the overall sequence or pre-emptively helping worker1 author it.

## 2. Audience standard

### Assumed prior knowledge

[[UNIT_PRIOR_KNOWLEDGE]]

### Prior meetings, where applicable

[[PRIOR_MEETINGS_CONTEXT]]

Do not equate prior exposure with mastery. Judge whether the submitted presentation reactivates indispensable prerequisites without wasting the unit on repetition.

### Expected gains from this unit

[[UNIT_EXPECTED_GAINS]]

## 3. Required content coverage

[[UNIT_OUTLINE]]

## 4. Review strategy

[[REVIEW_STRATEGY]]

Review correctness first, then explanatory architecture, audience fit, reference fidelity, and actual artifact usability. Distinguish blocking flaws from optional refinements. Do not rewrite rejected sections yourself; describe what is wrong, why it matters, and the standard a revision must meet.

## 5. References

[[UNIT_REFERENCES]]

Check consequential claims against shared extracted text and, where formulas/figures/page context matter, against retained originals. Treat OCR output as fallible.

## 6. Required review and release workflow

1. Validate that the request and source hashes match, then log review start.
2. Inspect source, worker1 self-check, classroom HTML, Chromium-printed PDF, and render report; verify that the report binds the PDF input hash to the submitted HTML hash.
3. Review factual/mathematical correctness, completeness, sequence, examples, notation, citations, visuals, accessibility, and classroom usability.
4. Write a durable review report under worker2's review directory.
5. Reject with `qpres review decide --decision reject` whenever a substantive issue remains; stop and return the report to worker1.
6. When all substantive issues are resolved, approve with `qpres review decide --decision approve`. This creates the immutable approved snapshot.
7. Render the approved snapshot with `qpres render --stage worker2`. During this release render, fix only mechanical environment/build failures. A semantic source change requires revoking approval and returning to worker1.
8. Run `qpres review finalize` only after both approved artifacts pass mechanical checks and PDF provenance matches the approved HTML. Confirm the task's stop-mode state to the planner.

## 7. Prohibited actions

- Do not edit worker1's files, `TASK.md`, the presentation plan, or another unit.
- Do not silently coauthor or substantively repair a rejected presentation.
- Do not approve based solely on successful rendering.
- Do not introduce semantic changes after approval, conceal source-hash drift, or copy unapproved artifacts into deliverables.
- Do not continue into the next presentation; the planner owns scheduling and user pauses.

## 8. Approval checklist

[[WORKER2_APPROVAL_CHECKLIST]]
