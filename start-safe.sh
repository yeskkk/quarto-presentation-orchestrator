#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$ROOT/.playwright-browsers}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
"$PYTHON_BIN" scripts/bootstrap.py
export QPRES_ROOT="$ROOT"
export QUARTO_PYTHON="$ROOT/.venv/bin/python"
export PATH="$ROOT/.venv/bin:$ROOT/.tools/quarto/bin:$PATH"
INITIAL_PROMPT='Read AGENTS.md and docs/WORKFLOW.md, run the prescribed startup checks, and continue any valid active task. If no task exists, first disclose the fixed three-round review, no-screenshot rule, medium default reasoning with a harder-talk recommendation, parallel lesson authors, and first-delivery pilot option; then conduct the presentation questionnaire. Do not create production role directories or spawn agents before the exact TASK.md version has explicit user confirmation.'
exec codex --strict-config --cd "$ROOT" --sandbox workspace-write --ask-for-approval on-request --search "$INITIAL_PROMPT"
