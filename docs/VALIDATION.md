# Validation record — version 0.3.0

## Scope

This record covers the role-based rewrite with parallel lesson authors, structured author evidence, fixed three-round review, terminal closure for every still-unresolved finding, no-screenshot inspection, one permitted `TASK.md` confirmation hash, and twenty-minute-or-delivery planner supervision.

## Automated tests

The repository test suite contains **21 passing tests** at packaging time. It verifies:

1. exact top-level `TASK.md` presentation, confirmation, drift rejection, and restoration;
2. confinement of cryptographic hash calls to the `TASK.md` confirmation implementation;
3. rejection of production initialization before user confirmation;
4. creation of independent lesson-author units and absence of the former numbered-role tree;
5. structured author evidence and transition to integration only after all lesson units complete;
6. creation and update of durable checkpoints for lesson authors, integrator, five specialists, review coordinator, and release coordinator;
7. execution-policy audit for `medium` default effort, parallel authors, 1200-second planner wait, delivery trigger, no screenshots, and sole-TASK hashing;
8. review-profile audit for exactly initial → incremental → final, the five channels, and no fourth substantive review;
9. full-review and incremental context bundles with explicit scope rules;
10. five-channel completeness for every substantive round;
11. rejection when incremental review omits an initial finding;
12. rejection when incremental review invents a new finding;
13. aggregate coverage of every relevant and still-unresolved finding, with a state-consistent decision;
14. a fresh full final review after incremental verification;
15. terminal closure after three rounds without a fourth substantive review;
16. terminal author response and closure evidence for findings left unresolved from any of the three rounds, including an initial finding that survives incremental review;
17. rejection when canonical source or rendered artifacts change after their render/inspection evidence;
18. Reveal.js HTML → current HTML → Chromium PDF reporting without non-`TASK.md` hashes;
19. the browser print context remains `about:blank?print-pdf`, injects only an in-memory base URL, replaces a pre-existing remote base, and blocks network requests;
20. no-screenshot artifact inspection, reference ingestion without hashes, and exact/unavailable token accounting;
21. detailed review-coordinator health checks, active-only planner supervision, release finalization, and full audit.

Run:

```bash
PYTHONPATH=src pytest -q
```

Expected result at packaging time:

```text
21 passed
```

## Static checks

At packaging time the following are also run:

```bash
PYTHONPATH=src python -m compileall -q src scripts tests
python -m tomllib <each project TOML file>
python -m json.tool <each JSON schema file>
bash -n start.sh start-safe.sh
PYTHONPATH=src python -m qpres --help
```

The source is searched for obsolete numbered role names, obsolete template names, slide-screenshot review paths, and non-`TASK.md` artifact/source hash implementations. Historical schema errors refer only to a “legacy two-role state schema” and do not restore those names as current roles.

## Environment-dependent validation

The automated rendering test uses a controlled Quarto command-line double and a controlled PDF printer so state transitions and report semantics are deterministic. In the packaging environment, system Chromium 144 was also launched through Playwright and printed a three-slide in-memory Reveal-compatible document to a three-page PDF with no failed network request. Real-machine use still requires a smoke test with the installed Quarto, Jupyter kernel, fonts, Playwright version, Chromium, and Codex CLI:

```bash
qpres doctor --strict
qpres browser status
qpres render <slug> --presentation <id> --stage integration --format both
qpres inspect --html <html> --pdf <pdf> --output <inspection-report>
```

This package does not claim that every host's fonts, browser libraries, Quarto extensions, or Codex CLI configuration have been exercised in the packaging environment. It deliberately provides no package checksum or source/artifact fingerprint because project policy permits hashes only for the user-confirmed top-level `TASK.md` inside a task.
