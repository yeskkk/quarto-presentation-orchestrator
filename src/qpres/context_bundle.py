from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from qpres.review import _load_request
from qpres.state import REVIEW_CHANNELS
from qpres.tasks import require_gate
from qpres.util import (
    QPresError,
    copy_source_tree,
    freeze_tree,
    relative_display,
    task_path,
    utc_now,
    write_json_atomic,
)
from qpres.workflow import assignment_path, presentation_root


def _next_bundle(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    counter = 1
    while (root / f"bundle-{counter:04d}").exists():
        counter += 1
    return root / f"bundle-{counter:04d}"


def _render_context_template(root: Path, name: str, values: dict[str, str]) -> str:
    path = root / "templates" / name
    if not path.is_file():
        raise QPresError(f"Required context template is missing: {path}")
    text = path.read_text(encoding="utf-8")
    for old, new in values.items():
        text = text.replace(old, new)
    return text


def create_review_bundle(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    request_number: int,
    channel: str,
) -> dict[str, Any]:
    require_gate(root, slug)
    if channel not in REVIEW_CHANNELS:
        raise QPresError(f"Channel must be one of {REVIEW_CHANNELS}.")
    request_path, request = _load_request(root, slug, presentation_id, request_number)
    round_name = str(request.get("round"))
    if round_name == "terminal":
        raise QPresError("Terminal closure does not use specialist review context bundles.")
    base = (
        presentation_root(root, slug, presentation_id)
        / "reviews"
        / "context-bundles"
        / round_name
        / channel
    )
    bundle = _next_bundle(base)
    bundle.mkdir(parents=True)
    task = task_path(root, slug)
    files: list[str] = []

    def copy_file(source: Path, relative: str) -> None:
        if not source.is_file():
            return
        target = bundle / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        files.append(relative)

    copy_file(task / "standards" / "ROLE-PROMPT-PREAMBLE.md", "common/ROLE-PROMPT-PREAMBLE.md")
    copy_file(task / "standards" / "REVIEW-PROTOCOL.md", "common/REVIEW-PROTOCOL.md")
    copy_file(task / "TASK.md", "common/TASK.md")
    copy_file(
        assignment_path(root, slug, "specialist-reviewer", presentation_id, channel=channel),
        "common/TASK-specialist-reviewer.md",
    )
    copy_file(request_path, "request/request.json")
    request_root = request_path.parent
    copy_file(request_root / "SELF-CHECK.md", "request/SELF-CHECK.md")
    copy_file(request_root / "DECK-MANIFEST.yaml", "request/DECK-MANIFEST.yaml")
    copy_file(request_root / "FEEDBACK-RESPONSE.md", "request/FEEDBACK-RESPONSE.md")
    copy_file(request_root / "CHANGED-SECTIONS.md", "request/CHANGED-SECTIONS.md")
    rendered = request_root / "rendered"
    if rendered.is_dir():
        for artifact in sorted(rendered.iterdir()):
            if artifact.is_file():
                copy_file(artifact, f"request/rendered/{artifact.name}")
    copy_file(
        root
        / ".agents"
        / "skills"
        / "presentation-specialist-review"
        / "references"
        / f"{channel}.md",
        f"common/channel-{channel}.md",
    )

    if round_name in {"initial", "final"}:
        source = root / request["source_path"]
        copy_source_tree(source, bundle / "request" / "source")
        files.append("request/source/")
    else:
        integration = presentation_root(root, slug, presentation_id) / "integration"
        copy_file(integration / "FEEDBACK-RESPONSE.md", "incremental/FEEDBACK-RESPONSE.md")
        copy_file(integration / "CHANGED-SECTIONS.md", "incremental/CHANGED-SECTIONS.md")
        copy_file(
            presentation_root(root, slug, presentation_id) / "reviews" / "finding-registry.yaml",
            "incremental/finding-registry.yaml",
        )
        initial_number = request_number - 1
        try:
            initial_path, _ = _load_request(root, slug, presentation_id, initial_number)
            copy_file(
                initial_path.parent / "reports" / channel / "REPORT.md",
                f"incremental/previous-{channel}-REPORT.md",
            )
            copy_file(
                initial_path.parent / "reports" / channel / "findings.yaml",
                f"incremental/previous-{channel}-findings.yaml",
            )
        except QPresError:
            pass

    bundle_record = {
        "schema_version": 1,
        "created_utc": utc_now(),
        "task_slug": slug,
        "presentation_id": presentation_id,
        "request_number": request_number,
        "round": round_name,
        "channel": channel,
        "scope": "full_source" if round_name in {"initial", "final"} else "incremental_only",
        "screenshots_forbidden": True,
        "files": files,
    }
    write_json_atomic(bundle / "bundle.json", bundle_record)
    context_template = (
        "FULL-REVIEW-CONTEXT.template.md"
        if round_name in {"initial", "final"}
        else "INCREMENTAL-REVIEW-CONTEXT.template.md"
    )
    context_text = _render_context_template(
        root,
        context_template,
        {
            "[[PRESENTATION_ID]]": presentation_id,
            "[[REVIEW_ROUND]]": round_name,
            "[[REVIEW_CHANNEL]]": channel,
        },
    )
    (bundle / "README.md").write_text(
        context_text
        + f"\n- Request: `{request_number}`\n"
        + f"- Scope record: `{bundle_record['scope']}`\n",
        encoding="utf-8",
        newline="\n",
    )
    freeze_tree(bundle)
    return {**bundle_record, "path": relative_display(bundle, root)}
