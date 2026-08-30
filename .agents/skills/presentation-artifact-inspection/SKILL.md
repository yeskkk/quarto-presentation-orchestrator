---
name: presentation-artifact-inspection
description: Run deterministic HTML/PDF and student-visible-text checks without screenshots or model vision.
---

# Artifact inspection

Use `qpres inspect` after every author/integrator render and release render.

The inspection layer may examine:

- Reveal.js DOM, computed boxes, CSS, slide IDs, font sizes, console errors, and attempted network requests;
- HTML self-containment and forbidden local/remote resource references;
- PDF structure, page count, page dimensions, text layer, and extractability;
- student-visible text for internal production vocabulary and repeated suspicious templates.

It must never create or inspect slide screenshots, rasterized PDF pages, contact sheets, or model-vision output. It does not make aesthetic or pedagogical judgments; specialist reviewers interpret diagnostics in context. OCR rendering of pages from a scanned *reference document* is allowed only as a last-resort text-extraction step and is not presentation artifact review.

The output is structured JSON with `screenshots_used: false`. Do not add file hashes.
