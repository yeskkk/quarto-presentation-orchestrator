# Design decisions and proposed future improvements

## Implemented now

1. The authoritative Codex instruction file is `AGENTS.md`; singular `AGENT.md` is only a compatibility pointer.
2. User approval is bound to the exact TASK.md hash, with retained presented/confirmed snapshots
   and a restore command for accidental drift.
3. Worker directories are not created before confirmation.
4. worker2 is spawned on demand rather than held idle.
5. Review requests freeze source and rendered evidence; request metadata and artifact hashes are
   cross-checked and the request record remains immutable.
6. Approved source is immutable; semantic post-approval changes revoke approval.
7. Final release requires independent worker2 approval, successful dual render, repeated
   mechanical artifact validation, and state-bound approval/release hashes.
8. Shared reference ingestion uses pdftotext first and OCR only when needed.
9. UTC JSONL logs and three-minute supervision recommendations are machine-readable.
10. Stop mode is part of state, not merely prose.
11. Presentation source trees reject symlinks, and single-file HTML validation rejects
    non-embedded rendering resources.

## Good next iterations

### A. App Server orchestration

Replace prompt-driven spawn/restart operations with a small Codex App Server client. It could persist exact thread IDs, poll events every 180 seconds, send steer messages, restart from recorded checkpoints, and recover after TUI disconnection. This is a materially larger system and should be developed only after the prompt-driven workflow is tested in real teaching projects.

### B. Browser/PDF visual regression checks

Add automated screenshots of every revealjs slide and rasterized PDF page, then compare dimensions, overflow, missing glyph boxes, and large visual discrepancies. These checks should remain mechanical; worker2 still decides instructional quality.

### C. Reference-aware claim ledger

Have worker1 maintain a compact claim-to-source table and worker2 mark checked claims. This would improve citation fidelity in research-level courses, but could burden elementary presentations, so it should be optional per TASK.md.

### D. Content-specific Quarto extensions

Add reusable filters/components for theorem-proof blocks, progressive diagrams, exercises, speaker cues, and printable handouts. Keep them local and versioned so offline HTML remains dependable.

### E. OS-level worker isolation

Run worker1 and worker2 under separate containers or filesystem permissions, exposing shared downloads read-only and allowing worker2 to read request snapshots but not worker1 drafts. This is the real solution when boundary enforcement matters; repository conventions alone cannot provide it under yolo mode.

### F. Confirmed-plan amendment protocol

The current implementation freezes TASK.md once worker trees exist. A future amendment command
could identify affected future presentation units, invalidate only their assignments and reviews,
retain unaffected releases, and require the user to confirm a formal plan diff. Until those
semantics are explicit, creating a new task is safer than mutating the old one in place.
