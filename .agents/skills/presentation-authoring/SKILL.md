---
name: presentation-authoring
description: Author structured lesson units and integrate them into a coherent canonical Quarto Reveal.js presentation.
---

# Presentation authoring

This skill applies to both lesson authors and the deck integrator. Their write boundaries differ, but the pedagogical method is shared.

## Lesson-author sequence

1. Read the exact assignment, confirmed TASK.md, audience profile, task standards, and shared references.
2. Complete the structured planning files before or alongside source writing:
   - `PEDAGOGY-MAP.md` for concept chains and anticipated misconceptions;
   - `EXAMPLE-MAP.md` for demonstration, discrimination, boundary, transfer, application, and synthesis roles;
   - `TERMINOLOGY.md` for student-facing terminology and notation;
   - `SEMANTIC-OBJECTS.yaml` for dimensions, symbols, coordinates, units, assumptions, and usage range;
   - `ASSET-INVENTORY.yaml` for licensed/reproducible assets and generators;
   - `CHECKPOINT.json` for durable progress and next action.
3. Write a modular `source/lesson.qmd`, using stable slide IDs and the task's audience strategy.
4. Check local self-containment: sample a concept slide and a continuation slide without reading the previous slide; the current objects, conditions, units, and goal must remain identifiable.
5. Mark the lesson complete only when all structured evidence and source are substantive and consistent.

## Concept-chain rule

A major concept needs a suitable cognitive entry point, then a precise object or claim, necessary calculation/reasoning, and a return to the motivating question. The entry point may be a phenomenon, picture, action, contradiction, historical problem, failed method, or small example. Do not force a superficial everyday anecdote.

## Example rule

Do not label an unchanged replay of the teaching example as transfer. State what changes: representation, numbers, assumptions, direction of reasoning, boundary case, or application context.

## Integration sequence

The deck integrator:

1. reads every completed lesson source and its structured evidence;
2. reconciles terminology, notation, semantic objects, examples, references, and visual conventions;
3. copies/adapts lesson modules into `source/sections/` and builds one canonical `presentation.qmd`;
4. maintains `DECK-MANIFEST.yaml` linking slides to lesson units, concept chains, examples, semantic objects, assets, and sources;
5. renders once to Reveal.js HTML and prints that same current HTML to PDF;
6. runs structural artifact inspection without screenshots;
7. completes `SELF-CHECK.md` and requests the next fixed review round;
8. after review, fills `FEEDBACK-RESPONSE.md` and `CHANGED-SECTIONS.md`, revises, rerenders, and follows the fixed protocol;
9. after delivery, records reusable lessons in `RELEASE-RETROSPECTIVE.md` for later presentations.

## Prohibited actions

- Do not change TASK.md, review reports, finding decisions, approved release source, or deliverables.
- Do not review or approve your own work.
- Do not maintain divergent HTML and PDF lecture content.
- Do not create slide screenshots, rasterized PDF pages, contact sheets, or model-vision reviews.
- Do not expose production terms such as QMD, build, review request, worker, or slide quota in student-visible content.
- Do not generate hashes for any working or release file.
