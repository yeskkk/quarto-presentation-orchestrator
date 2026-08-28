from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from qpres.logs import append_log
from qpres.state import save_state
from qpres.tasks import require_gate
from qpres.util import (
    QPresError,
    directory_manifest,
    relative_display,
    task_path,
    text_placeholders,
    utc_now,
    write_json_atomic,
)

PRESENTATION_ID_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{1,31}")


def parse_presentation_specs(specs: list[str]) -> list[tuple[str, str]]:
    parsed: list[tuple[str, str]] = []
    seen: set[str] = set()
    for spec in specs:
        if "::" not in spec:
            raise QPresError(f"Presentation must use ID::Title syntax: {spec!r}")
        presentation_id, title = (part.strip() for part in spec.split("::", 1))
        if not PRESENTATION_ID_RE.fullmatch(presentation_id):
            raise QPresError(f"Invalid presentation ID: {presentation_id!r}")
        if not title:
            raise QPresError(f"Presentation title is empty for {presentation_id}.")
        if presentation_id in seen:
            raise QPresError(f"Duplicate presentation ID: {presentation_id}")
        seen.add(presentation_id)
        parsed.append((presentation_id, title))
    if not parsed:
        raise QPresError("At least one --presentation ID::Title is required.")
    return parsed


def _fill_assignment_template(
    text: str,
    *,
    task_slug: str,
    presentation_id: str,
    title: str,
    root: Path,
    worker: str,
) -> str:
    task = task_path(root, task_slug)
    common = {
        "[[PRESENTATION_ID]]": presentation_id,
        "[[PRESENTATION_TITLE]]": title,
        "[[TASK_MD_PATH]]": relative_display(task / "TASK.md", root),
        "[[DOWNLOADS_PATH]]": relative_display(task / "downloads", root),
        "[[REQUEST_PATH]]": relative_display(
            task / "workers" / "worker1" / "requests" / presentation_id, root
        ),
    }
    if worker == "worker1":
        common["[[SOURCE_PATH]]"] = relative_display(
            task / "workers" / "worker1" / "drafts" / presentation_id / "source", root
        )
    else:
        common["[[REVIEW_PATH]]"] = relative_display(
            task / "workers" / "worker2" / "reviews" / presentation_id, root
        )
        common["[[APPROVED_PATH]]"] = relative_display(
            task / "workers" / "worker2" / "approved" / presentation_id / "source", root
        )
    for old, new in common.items():
        text = text.replace(old, new)
    return text


def _worker_override(worker: str) -> str:
    if worker == "worker1":
        return (
            "# worker1 directory override\n\n"
            "- You are worker1. Read the exact assignment file named by the parent "
            "before acting.\n"
            "- Write only under this worker1 tree or through `qpres reference ingest` "
            "into the task shared downloads tree.\n"
            "- Never edit TASK.md, state, worker2, approved snapshots, or deliverables.\n"
            "- You must render the canonical Reveal.js HTML, print that exact HTML to "
            "PDF with the qpres Chromium backend, and inspect both artifacts before a "
            "review request.\n"
            "- Log UTC progress and never self-approve.\n"
        )
    return (
        "# worker2 directory override\n\n"
        "- You are worker2. Do nothing until a valid worker1 review request exists.\n"
        "- Read the exact assignment file named by the parent.\n"
        "- Do not edit worker1 files or TASK.md. Reject substantive flaws rather than "
        "fixing them silently.\n"
        "- Approve an immutable snapshot only after content and rendered artifacts "
        "pass review.\n"
        "- Final rendering after approval is mechanical only; semantic changes revoke "
        "approval.\n"
        "- Log UTC progress.\n"
    )


def initialize_workers(root: Path, slug: str, specs: list[str]) -> dict[str, Any]:
    state = require_gate(root, slug)
    if state.get("presentations"):
        raise QPresError("Workers/presentation units have already been initialized for this task.")
    if state.get("phase") != "confirmed":
        raise QPresError(
            "Expected confirmed phase before worker initialization, got "
            f"{state.get('phase')!r}."
        )
    parsed = parse_presentation_specs(specs)
    task = task_path(root, slug)

    for worker in ("worker1", "worker2"):
        worker_root = task / "workers" / worker
        (worker_root / "logs").mkdir(parents=True, exist_ok=True)
        (worker_root / "AGENTS.override.md").write_text(
            _worker_override(worker), encoding="utf-8", newline="\n"
        )

    task_template_w1 = (root / "templates" / "TASK-worker-1.template.md").read_text(
        encoding="utf-8"
    )
    task_template_w2 = (root / "templates" / "TASK-worker-2.template.md").read_text(
        encoding="utf-8"
    )
    qmd_template = (root / "templates" / "presentation.qmd").read_text(encoding="utf-8")
    theme_template = (root / "templates" / "theme.scss").read_text(encoding="utf-8")

    presentations: list[dict[str, Any]] = []
    for presentation_id, title in parsed:
        w1 = task / "workers" / "worker1"
        w2 = task / "workers" / "worker2"
        assignment1 = w1 / "assignments" / presentation_id / "TASK-worker-1.md"
        assignment2 = w2 / "assignments" / presentation_id / "TASK-worker-2.md"
        source = w1 / "drafts" / presentation_id / "source"
        for directory in [
            assignment1.parent,
            assignment2.parent,
            source / "assets",
            w1 / "drafts" / presentation_id / "build",
            w1 / "requests" / presentation_id,
            w1 / "checkpoints" / presentation_id,
            w2 / "reviews" / presentation_id,
            w2 / "approved" / presentation_id,
            task / "deliverables" / presentation_id,
        ]:
            directory.mkdir(parents=True, exist_ok=True)

        assignment1.write_text(
            _fill_assignment_template(
                task_template_w1,
                task_slug=slug,
                presentation_id=presentation_id,
                title=title,
                root=root,
                worker="worker1",
            ),
            encoding="utf-8",
            newline="\n",
        )
        assignment2.write_text(
            _fill_assignment_template(
                task_template_w2,
                task_slug=slug,
                presentation_id=presentation_id,
                title=title,
                root=root,
                worker="worker2",
            ),
            encoding="utf-8",
            newline="\n",
        )
        source_qmd = qmd_template.replace("[[PRESENTATION_TITLE]]", title)
        (source / "presentation.qmd").write_text(source_qmd, encoding="utf-8", newline="\n")
        (source / "theme.scss").write_text(theme_template, encoding="utf-8", newline="\n")
        (source / "README.md").write_text(
            f"# Unreviewed source for {presentation_id}: {title}\n\n"
            "This tree belongs to worker1 and is not an approved deliverable.\n",
            encoding="utf-8",
            newline="\n",
        )
        (source.parent / "SELF-CHECK.md").write_text(
            f"# worker1 self-check — {presentation_id}: {title}\n\n"
            "## Source and render\n\n[[SELF_CHECK_SOURCE_AND_RENDER]]\n\n"
            "## HTML inspection\n\n[[SELF_CHECK_HTML]]\n\n"
            "## PDF inspection\n\n[[SELF_CHECK_PDF]]\n\n"
            "## Correctness, references, and audience fit\n\n[[SELF_CHECK_CONTENT]]\n\n"
            "## Known limitations\n\n[[SELF_CHECK_LIMITATIONS_OR_NONE]]\n",
            encoding="utf-8",
            newline="\n",
        )
        (w2 / "reviews" / presentation_id / "README.md").write_text(
            f"# Reviews for {presentation_id}: {title}\n\n"
            "Create each substantive report here. Start from "
            "`templates/review-report.template.md`.\n",
            encoding="utf-8",
            newline="\n",
        )
        presentations.append(
            {
                "id": presentation_id,
                "title": title,
                "status": "assigned",
                "request_counter": 0,
                "current_request": None,
                "current_request_record_sha256": None,
                "approved_request": None,
                "approval_record_sha256": None,
                "finalized_utc": None,
                "release_record_sha256": None,
                "artifacts": {},
            }
        )

    state["presentations"] = presentations
    state["phase"] = "working"
    state["workers_initialized_utc"] = utc_now()
    save_state(root, slug, state)

    protected_paths = [
        root / "AGENTS.md",
        root / "pyproject.toml",
        root / ".codex",
        root / "docs",
        root / "templates",
        task / "TASK.md",
    ]
    entries: list[dict[str, Any]] = []
    for path in protected_paths:
        if path.is_dir():
            manifest = directory_manifest(path, exclude_suffixes=())
            entries.append({"path": relative_display(path, root), "manifest": manifest})
        elif path.is_file():
            from qpres.util import sha256_file

            entries.append(
                {
                    "path": relative_display(path, root),
                    "sha256": sha256_file(path),
                    "size": path.stat().st_size,
                }
            )
    write_json_atomic(
        task / "state" / "protected-manifest.json",
        {"created_utc": utc_now(), "entries": entries},
    )
    append_log(
        root,
        slug,
        actor="planner",
        kind="decision",
        message="Initialized separate worker1 and worker2 trees after confirmation gate passed.",
        data={"presentations": [item[0] for item in parsed]},
    )
    return state


def assignment_path(root: Path, slug: str, worker: str, presentation_id: str) -> Path:
    if worker not in {"worker1", "worker2"}:
        raise QPresError("Worker must be worker1 or worker2.")
    return (
        task_path(root, slug)
        / "workers"
        / worker
        / "assignments"
        / presentation_id
        / f"TASK-{worker.replace('worker', 'worker-')}.md"
    )


def check_assignment(root: Path, slug: str, worker: str, presentation_id: str) -> dict[str, Any]:
    path = assignment_path(root, slug, worker, presentation_id)
    if not path.exists():
        raise QPresError(f"Assignment file is missing: {path}")
    placeholders = text_placeholders(path)
    return {
        "path": relative_display(path, root),
        "ready": not placeholders,
        "placeholders": placeholders,
    }
