# Design decisions and proposed future improvements

## Implemented now

1. The authoritative Codex instruction file is `AGENTS.md`; singular `AGENT.md` is only a compatibility pointer.
2. User approval is bound to the exact TASK.md hash, with retained presented/confirmed snapshots and a restore command for accidental drift.
3. Worker directories are not created before confirmation.
4. worker2 is spawned on demand rather than held idle.
5. Review requests freeze source and rendered evidence; request metadata and artifact hashes are cross-checked and the request record remains immutable.
6. Approved source is immutable; semantic post-approval changes revoke approval.
7. The standard presentation pipeline has one canonical `.qmd`, one Quarto Reveal.js render, and one Chromium print of the exact resulting HTML. There is no default Beamer/LaTeX or Marp branch.
8. The render report records the Reveal.js HTML SHA-256 as the Chromium PDF input hash. Review, finalization, and audit enforce that provenance relation.
9. Bootstrap installs Playwright and normally provisions a project-local Chromium build, with system Chromium/Chrome/Edge and explicit executable/channel overrides as fallbacks. The PDF backend loads the already-validated single-file HTML bytes into `about:blank?print-pdf`, avoiding localhost and `file:` navigation policy failures.
10. Final release requires independent worker2 approval, a successful HTML→PDF release build, repeated mechanical artifact validation, and state-bound approval/release hashes.
11. Shared reference ingestion uses `pdftotext` first and OCR only when needed.
12. UTC JSONL logs and three-minute supervision recommendations are machine-readable.
13. Stop mode is part of state, not merely prose.
14. Presentation source trees reject symlinks, and single-file HTML validation rejects non-embedded rendering resources.

## Why Chromium printing replaced Beamer

The HTML presentation is the classroom artifact and the PDF is only a fallback. Rendering a second time through Pandoc→LaTeX→Beamer caused unnecessary dependency and layout divergence:

```text
same Markdown
  ├─ Reveal.js DOM/CSS
  └─ LaTeX/Beamer boxes and fonts
```

The replacement keeps the browser layout as the source of truth:

```text
Quarto Reveal.js HTML
  ├─ classroom use
  └─ Chromium print view → PDF
```

This removes TeX installation and font-package troubleshooting, executes code only once, and makes the PDF much closer to the reviewed classroom deck. Playwright loads the validated single-file HTML with `page.set_content` on `about:blank?print-pdf`, so printing does not require localhost or `file:` navigation. It does not preserve animation or arbitrary interaction, so the instructional rules require a complete static state and human inspection of both artifacts.

## Good next iterations

### A. App Server orchestration

Replace prompt-driven spawn/restart operations with a small Codex App Server client. It could persist exact thread IDs, poll events every 180 seconds, send steer messages, restart from recorded checkpoints, and recover after TUI disconnection.

### B. Browser/PDF visual regression checks

Capture every Reveal.js slide in screen mode and every Chromium PDF page, then compare dimensions, clipping, missing-glyph boxes, and large visual discrepancies. These remain mechanical checks; worker2 still decides instructional quality.

### C. Overflow and print-readiness probes

Inject a small audit script into the print page to detect elements outside slide bounds, fragments that remain hidden, scrollable code blocks, excessively small text, and interactive widgets without a static state. This should produce warnings, not silently rewrite content.

### D. Reference-aware claim ledger

Have worker1 maintain an optional claim-to-source table and worker2 mark checked claims. This is valuable for research-level courses but may burden elementary presentations.

### E. Content-specific Quarto extensions

Add local, versioned components for theorem-proof blocks, progressive diagrams, exercises, speaker cues, and printable handouts while preserving a self-contained HTML release.

### F. OS-level worker isolation

Run worker1 and worker2 under separate containers or filesystem permissions, expose shared downloads read-only, and let worker2 read request snapshots without write access to worker1 drafts.

### G. Confirmed-plan amendment protocol

A future amendment command could identify affected future units, invalidate only their assignments and reviews, retain unaffected releases, and require confirmation of a formal plan diff. Until then, a new task is safer than mutating the old plan.
