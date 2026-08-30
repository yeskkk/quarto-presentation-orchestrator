$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
if (-not $env:PLAYWRIGHT_BROWSERS_PATH) {
    $env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $Root ".playwright-browsers"
}

if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 scripts/bootstrap.py
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python scripts/bootstrap.py
} else {
    throw "Python 3.11 or newer was not found."
}

$env:QPRES_ROOT = $Root
$env:QUARTO_PYTHON = Join-Path $Root ".venv\Scripts\python.exe"
$env:PATH = "$(Join-Path $Root '.venv\Scripts');$(Join-Path $Root '.tools\quarto\bin');$env:PATH"

Write-Warning "Codex will run without approvals or sandboxing. Use only in an externally isolated VM/container or dedicated account. See docs/SECURITY.md."
$InitialPrompt = "Read AGENTS.md and docs/WORKFLOW.md, run the prescribed startup checks, and continue any valid active task. If no task exists, first disclose the fixed three-round review, no-screenshot rule, medium default reasoning with a harder-talk recommendation, parallel lesson authors, and first-delivery pilot option; then conduct the presentation questionnaire. Do not create production role directories or spawn agents before the exact TASK.md version has explicit user confirmation."
& codex --strict-config --cd $Root --dangerously-bypass-approvals-and-sandbox --search $InitialPrompt
exit $LASTEXITCODE
