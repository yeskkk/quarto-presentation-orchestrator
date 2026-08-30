# Security model

## Dangerous launcher

`start.sh` and `start.ps1` invoke Codex in a mode that bypasses approvals and sandboxing because that is the requested operating model. Use them only inside an externally isolated VM/container or a dedicated unprivileged account containing no valuable credentials or unrelated files.

`start-safe.sh` and `start-safe.ps1` request workspace-write sandboxing and approval prompts, but exact enforcement depends on the installed Codex version and host environment.

## Repository boundaries

Role directories, task states, read-only snapshots, request numbers, logs, and audits reduce accidental interference. They are not security controls against a process with unrestricted filesystem access.

The project intentionally creates no cryptographic fingerprints except for the user-confirmed top-level `TASK.md`. It therefore does not claim tamper-evident provenance for source, request, render, approval, release, or archive files.

## Network and browser

- Reference downloads are explicit and limited in size.
- Presentation HTML must be self-contained for release.
- Chromium loads the deck through an in-memory `about:blank?print-pdf` document with an injected loopback base URL; every attempted network request is blocked and reported.
- Do not embed secrets in QMD, notebooks, browser storage, environment output, or generated HTML.

## References and licenses

Only download and reuse materials lawfully. Record source and license in the asset inventory. OCR is a last-resort extraction mechanism for references; verify formulas, figures, and quotations against the original.

## Screenshots and model vision

The workflow forbids slide screenshots, rasterized PDF review, contact sheets, and model-vision inspection. Ordinary source images used as teaching content remain allowed and must be licensed or self-generated. Temporary rasterization of a scanned reference for OCR is allowed only to recover text.
