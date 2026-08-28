# Validation record for the packaged first version

Validation date: 2026-08-28 (UTC)

## Checks completed in the build environment

- All Python files under `src/`, `scripts/`, and `tests/` compiled successfully with Python 3.13.5.
- All project TOML files parsed successfully with Python's `tomllib`.
- POSIX launchers passed `bash -n` syntax checks.
- The CLI parser loaded and displayed the top-level, task, and review command help.
- The automated suite completed with **10 passing tests**.

The tests cover:

1. exact-hash TASK.md presentation and confirmation;
2. automatic invalidation after TASK.md drift and restoration from the confirmed snapshot;
3. refusal to create workers before confirmation and separation of worker trees;
4. freezing the overall plan after worker initialization;
5. source manifests that ignore generated build outputs;
6. plain-text and PDF reference ingestion;
7. dual-format render orchestration through a controlled fake Quarto executable;
8. rejection of non-embedded HTML resources and source-tree symlinks;
9. frozen review requests, rejection/approval, final release, and tamper detection;
10. end-to-end integrity auditing of confirmation, request, approval, release, and artifacts.

## External tools observed in the build environment

Present:

- XeLaTeX and LuaLaTeX;
- `pdftotext` 25.06.0;
- Tesseract 5.5.0;
- Git 2.47.3.

Not present:

- Codex CLI;
- Quarto CLI.

The repository's real Codex custom-agent loading and a real Quarto revealjs/Beamer render therefore could not be executed in this build environment. The render integration test verifies command construction, isolated source copying, separate revealjs/Beamer invocations, output discovery, log capture, HTML/PDF checks, reports, and review handoff by using a deterministic test executable. A first run on the target machine must still pass `qpres doctor`, Codex `--strict-config`, and a real sample dual render before the workflow is treated as production-ready.

## Reproduction commands

After bootstrapping the virtual environment:

```bash
.venv/bin/python -m compileall -q src scripts tests
.venv/bin/python -m pytest -q
.venv/bin/ruff check src tests scripts
.venv/bin/qpres doctor
```

On Windows, use the corresponding executables under `.venv\\Scripts\\`.
