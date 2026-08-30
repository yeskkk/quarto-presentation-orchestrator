from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from qpres.logs import append_log
from qpres.rendering import (
    HTML_FORMAT_KEY,
    PDF_FORMAT_KEY,
    RELEASE_FORMAT_KEYS,
    RENDER_PIPELINE,
    _check_html,
    _check_pdf,
)
from qpres.state import REVIEW_CHANNELS, REVIEW_ROUNDS, get_presentation, load_state, save_state
from qpres.tasks import require_gate
from qpres.util import (
    QPresError,
    copy_source_tree,
    directory_inventory,
    file_stat_record,
    freeze_tree,
    make_tree_writable,
    read_json,
    read_yaml,
    relative_display,
    task_path,
    text_placeholders,
    utc_now,
    write_json_atomic,
    write_yaml_atomic,
)
from qpres.workflow import check_assignment, integration_paths, presentation_root, release_paths

ROUND_STATUS = {
    "initial": ("integration_ready", "initial_review_requested", "initial_reviewing"),
    "incremental": ("initial_revision", "incremental_review_requested", "incremental_reviewing"),
    "final": ("pre_final_revision", "final_review_requested", "final_reviewing"),
    "terminal": ("terminal_revision", "release_closure_requested", "release_closure_requested"),
}
CHANNEL_PREFIX = {
    "language": "LANG",
    "domain_accuracy": "DOMAIN",
    "layout": "LAYOUT",
    "pedagogy": "PED",
    "audience": "AUD",
}


def _render_template(root: Path, name: str, values: dict[str, str]) -> str:
    path = root / "templates" / name
    if not path.is_file():
        raise QPresError(f"Required template is missing: {path}")
    text = path.read_text(encoding="utf-8")
    for old, new in values.items():
        text = text.replace(old, new)
    return text


def _request_root(root: Path, slug: str, presentation_id: str, round_name: str, number: int) -> Path:
    return (
        presentation_root(root, slug, presentation_id)
        / "reviews"
        / "rounds"
        / round_name
        / f"request-{number:04d}"
    )


def _request_record(root: Path, slug: str, presentation_id: str, round_name: str, number: int) -> Path:
    return _request_root(root, slug, presentation_id, round_name, number) / "request.json"


def _load_request(root: Path, slug: str, presentation_id: str, number: int) -> tuple[Path, dict[str, Any]]:
    state = load_state(root, slug)
    presentation = get_presentation(state, presentation_id)
    round_name = None
    for name, value in presentation.get("review", {}).get("round_requests", {}).items():
        if value == number:
            round_name = name
            break
    if presentation.get("review", {}).get("terminal_request") == number:
        round_name = "terminal"
    if not round_name:
        raise QPresError(f"Request {number} is not registered for {presentation_id}.")
    path = _request_record(root, slug, presentation_id, round_name, number)
    return path, read_json(path)


def _require_render_report(report: dict[str, Any]) -> None:
    if report.get("pipeline") != RENDER_PIPELINE:
        raise QPresError(f"Unexpected render pipeline: {report.get('pipeline')!r}.")
    if report.get("screenshots_used") is not False:
        raise QPresError("Render report must explicitly record that no screenshots were used.")
    formats = report.get("formats", {})
    missing = [name for name in RELEASE_FORMAT_KEYS if name not in formats]
    if missing:
        raise QPresError(f"Render report is missing required formats: {', '.join(missing)}")
    failed = [name for name in RELEASE_FORMAT_KEYS if not formats[name].get("check", {}).get("ok")]
    if failed or not report.get("success"):
        raise QPresError(f"Render report has failing formats: {', '.join(failed) or 'unknown'}")
    pdf = formats[PDF_FORMAT_KEY]
    if not pdf.get("printed_from_current_render") or not pdf.get("input_html"):
        raise QPresError("PDF was not recorded as printed from the HTML produced in this render.")


def _source_and_evidence(root: Path, slug: str, presentation_id: str) -> tuple[Path, Path, Path]:
    source, build = integration_paths(root, slug, presentation_id)
    base = source.parent
    return source, build, base


def _require_current_render_evidence(
    root: Path,
    source: Path,
    build: Path,
    presentation_id: str,
    render_report: dict[str, Any],
    inspection_report: dict[str, Any],
) -> None:
    recorded_inventory = render_report.get("source_inventory")
    current_inventory = directory_inventory(source)
    if recorded_inventory != current_inventory:
        raise QPresError(
            "Canonical source changed after the integration render. Render and inspect the current "
            "source again before requesting review."
        )

    expected_artifacts = {
        HTML_FORMAT_KEY: build / f"{presentation_id}.html",
        PDF_FORMAT_KEY: build / f"{presentation_id}.pdf",
    }
    for format_key, artifact in expected_artifacts.items():
        recorded = render_report.get("formats", {}).get(format_key, {}).get("artifact_stat")
        current = file_stat_record(artifact, root)
        if recorded != current:
            raise QPresError(
                f"The current {format_key} artifact does not match the render report. "
                "Render and inspect again before requesting review."
            )
        inspected = inspection_report.get("artifact_stats", {}).get(
            "html" if format_key == HTML_FORMAT_KEY else "pdf"
        )
        if inspected != current:
            raise QPresError(
                f"The current {format_key} artifact does not match the inspection report. "
                "Run structural inspection again before requesting review."
            )


def _registry_findings(root: Path, slug: str, presentation_id: str) -> tuple[Path, dict[str, Any]]:
    path = presentation_root(root, slug, presentation_id) / "reviews" / "finding-registry.yaml"
    data = read_yaml(path) or {"schema_version": 1, "findings": []}
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        raise QPresError("Finding registry is malformed.")
    return path, data


def _unresolved_findings(registry: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        item
        for item in registry.get("findings", [])
        if item.get("status") in {"open", "still-open", "insisted"}
    ]


def request_review(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    round_name: str,
    source_override: Path | None,
    self_check_override: Path | None,
) -> dict[str, Any]:
    require_gate(root, slug)
    if round_name not in {*REVIEW_ROUNDS, "terminal"}:
        raise QPresError("Round must be initial, incremental, final, or terminal.")
    state = load_state(root, slug)
    if state.get("phase") != "working":
        raise QPresError(f"Cannot request review while task phase is {state.get('phase')!r}.")
    presentation = get_presentation(state, presentation_id)
    expected_before, requested_status, _ = ROUND_STATUS[round_name]
    if presentation.get("status") != expected_before:
        raise QPresError(
            f"Round {round_name} requires status {expected_before!r}, got {presentation.get('status')!r}."
        )
    review_state = presentation["review"]
    if round_name in review_state.get("round_requests", {}) or (
        round_name == "terminal" and review_state.get("terminal_request") is not None
    ):
        raise QPresError(
            f"Round {round_name} already has a request. The global workflow permits exactly one request per round."
        )
    if round_name == "initial" and not all(
        item.get("status") == "completed" for item in presentation.get("lessons", [])
    ):
        raise QPresError("All lesson-author units must be complete before initial review.")
    completed = review_state.get("completed_rounds", [])
    prerequisites = {
        "initial": [],
        "incremental": ["initial"],
        "final": ["initial", "incremental"],
        "terminal": ["initial", "incremental", "final"],
    }[round_name]
    if any(item not in completed for item in prerequisites):
        raise QPresError(f"Round {round_name} is missing completed prerequisites: {prerequisites}")

    assignment = check_assignment(root, slug, "deck-integrator", presentation_id)
    if not assignment["ready"]:
        raise QPresError(f"Deck-integrator assignment is incomplete: {assignment['placeholders'][:8]}")
    expected_source, build, integration = _source_and_evidence(root, slug, presentation_id)
    source = source_override.resolve() if source_override else expected_source.resolve()
    if source != expected_source.resolve():
        raise QPresError(f"Review source must be the canonical integration source: {expected_source}")
    render_report_path = build / "render-report-integration.json"
    render_report = read_json(render_report_path)
    _require_render_report(render_report)
    default_self_check = integration / "SELF-CHECK.md"
    self_check = self_check_override.resolve() if self_check_override else default_self_check.resolve()
    if self_check != default_self_check.resolve() or not self_check.is_file():
        raise QPresError(f"Self-check must be the integration SELF-CHECK.md: {default_self_check}")
    placeholders = text_placeholders(self_check)
    if placeholders:
        raise QPresError(f"Self-check contains placeholders: {placeholders[:8]}")
    if len(self_check.read_text(encoding="utf-8").strip()) < 300:
        raise QPresError("Self-check is too short to document actual HTML/PDF inspection.")
    if round_name != "initial":
        response = integration / "FEEDBACK-RESPONSE.md"
        if not response.is_file() or text_placeholders(response):
            raise QPresError("Later rounds require a completed FEEDBACK-RESPONSE.md.")
    if round_name == "incremental":
        changed = integration / "CHANGED-SECTIONS.md"
        if not changed.is_file() or text_placeholders(changed):
            raise QPresError("Incremental review requires a completed CHANGED-SECTIONS.md.")
        if len(changed.read_text(encoding="utf-8").strip()) < 120:
            raise QPresError("CHANGED-SECTIONS.md is too short to define incremental scope.")
    inspection_report_path = build / "inspection-report-integration.json"
    inspection_report = read_json(inspection_report_path)
    if inspection_report.get("screenshots_used") is not False:
        raise QPresError("Inspection report must explicitly record screenshots_used=false.")
    if not inspection_report.get("ok"):
        raise QPresError("Integration artifact inspection has not passed.")
    _require_current_render_evidence(
        root, source, build, presentation_id, render_report, inspection_report
    )

    number = int(review_state.get("request_counter", 0)) + 1
    request_root = _request_root(root, slug, presentation_id, round_name, number)
    if request_root.exists():
        raise QPresError(f"Request directory already exists: {request_root}")
    (request_root / "rendered").mkdir(parents=True)
    copy_source_tree(source, request_root / "source")
    shutil.copy2(self_check, request_root / "SELF-CHECK.md")
    shutil.copy2(render_report_path, request_root / "rendered" / render_report_path.name)
    shutil.copy2(inspection_report_path, request_root / "rendered" / inspection_report_path.name)
    for suffix in (".html", ".pdf"):
        artifact = build / f"{presentation_id}{suffix}"
        if not artifact.is_file():
            raise QPresError(f"Rendered artifact is missing: {artifact}")
        shutil.copy2(artifact, request_root / "rendered" / artifact.name)
    for optional in ("FEEDBACK-RESPONSE.md", "CHANGED-SECTIONS.md", "DECK-MANIFEST.yaml"):
        path = integration / optional
        if path.is_file():
            shutil.copy2(path, request_root / optional)
    if round_name == "terminal":
        (request_root / "CONTEXT.md").write_text(
            _render_template(
                root,
                "TERMINAL-CLOSURE-CONTEXT.template.md",
                {"[[PRESENTATION_ID]]": presentation_id},
            ),
            encoding="utf-8",
            newline="\n",
        )
    freeze_tree(request_root / "source")
    freeze_tree(request_root / "rendered")
    for name in (
        "SELF-CHECK.md",
        "FEEDBACK-RESPONSE.md",
        "CHANGED-SECTIONS.md",
        "DECK-MANIFEST.yaml",
        "CONTEXT.md",
    ):
        path = request_root / name
        if path.exists():
            freeze_tree(path)

    request: dict[str, Any] = {
        "schema_version": 3,
        "task_slug": slug,
        "presentation_id": presentation_id,
        "request_number": number,
        "round": round_name,
        "request_kind": "closure_only" if round_name == "terminal" else "substantive_review",
        "created_utc": utc_now(),
        "source_path": relative_display(request_root / "source", root),
        "self_check_path": relative_display(request_root / "SELF-CHECK.md", root),
        "render_report_path": relative_display(
            request_root / "rendered" / render_report_path.name, root
        ),
        "inspection_report_path": relative_display(
            request_root / "rendered" / inspection_report_path.name, root
        ),
        "html_path": relative_display(request_root / "rendered" / f"{presentation_id}.html", root),
        "pdf_path": relative_display(request_root / "rendered" / f"{presentation_id}.pdf", root),
        "render_pipeline": render_report.get("pipeline"),
        "screenshots_used": False,
        "status": "pending",
        "channels": (
            {channel: "pending" for channel in REVIEW_CHANNELS}
            if round_name != "terminal"
            else {}
        ),
    }
    write_json_atomic(request_root / "request.json", request)
    review_state["request_counter"] = number
    review_state["current_request"] = number
    if round_name == "terminal":
        review_state["terminal_request"] = number
    else:
        review_state["round_requests"][round_name] = number
    presentation["status"] = requested_status
    save_state(root, slug, state)
    append_log(
        root,
        slug,
        actor=f"deck-integrator:{presentation_id}",
        kind="review",
        presentation_id=presentation_id,
        message=f"Submitted the one allowed {round_name} request with a read-only source and artifact snapshot.",
        data={"request": relative_display(request_root / "request.json", root), "round": round_name},
    )
    return request


def _validate_findings(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    round_name: str,
    channel: str,
    findings_path: Path,
) -> list[dict[str, Any]]:
    data = read_yaml(findings_path)
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        raise QPresError("Findings YAML must contain a findings list.")
    findings: list[dict[str, Any]] = []
    prefix = CHANNEL_PREFIX[channel] + "-"
    registry_path = presentation_root(root, slug, presentation_id) / "reviews" / "finding-registry.yaml"
    registry_data = read_yaml(registry_path) or {"findings": []}
    existing = {item.get("id"): item for item in registry_data.get("findings", [])}
    for raw in data["findings"]:
        if not isinstance(raw, dict):
            raise QPresError("Every finding must be a mapping.")
        finding_id = str(raw.get("id", "")).strip()
        if not finding_id.startswith(prefix):
            raise QPresError(f"Finding {finding_id!r} must start with {prefix!r}.")
        if round_name == "incremental":
            if finding_id not in existing:
                raise QPresError(
                    f"Incremental review cannot introduce a new finding ID: {finding_id}."
                )
            status = raw.get("status")
            if status not in {"resolved", "still-open", "withdrawn", "insisted"}:
                raise QPresError(
                    f"Incremental finding {finding_id} needs status resolved/still-open/withdrawn/insisted."
                )
            for field in ("rationale", "verification"):
                if not str(raw.get(field, "")).strip():
                    raise QPresError(f"Incremental finding {finding_id} is missing {field}.")
        else:
            if raw.get("severity") not in {"critical", "major", "minor"}:
                raise QPresError(
                    f"Finding {finding_id} needs severity critical/major/minor."
                )
            for field in (
                "location",
                "issue",
                "learner_impact",
                "acceptance_criteria",
                "verification_method",
            ):
                if not str(raw.get(field, "")).strip():
                    raise QPresError(f"Finding {finding_id} is missing {field}.")
            if finding_id in existing:
                raise QPresError(f"Finding ID is already registered: {finding_id}")
        findings.append(dict(raw))
    if round_name == "incremental":
        required_ids = {
            str(item.get("id"))
            for item in registry_data.get("findings", [])
            if item.get("channel") == channel and item.get("round_opened") == "initial"
        }
        submitted_ids = {str(item.get("id")) for item in findings}
        if submitted_ids != required_ids:
            missing = sorted(required_ids - submitted_ids)
            extra = sorted(submitted_ids - required_ids)
            raise QPresError(
                "Incremental channel report must account for every initial-round finding "
                f"in that channel; missing={missing}, extra={extra}."
            )
    return findings


def submit_channel_report(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    request_number: int,
    channel: str,
    report_path: Path,
    findings_path: Path,
) -> dict[str, Any]:
    require_gate(root, slug)
    if channel not in REVIEW_CHANNELS:
        raise QPresError(f"Channel must be one of {REVIEW_CHANNELS}.")
    state = load_state(root, slug)
    presentation = get_presentation(state, presentation_id)
    request_path, request = _load_request(root, slug, presentation_id, request_number)
    round_name = request.get("round")
    if round_name not in REVIEW_ROUNDS:
        raise QPresError("Terminal closure does not accept specialist review reports.")
    if presentation["review"].get("current_request") != request_number:
        raise QPresError("Only the current request can receive reports.")
    if request.get("channels", {}).get(channel) != "pending":
        raise QPresError(f"Channel {channel} has already submitted a report.")
    assignment = check_assignment(root, slug, "specialist-reviewer", presentation_id, channel=channel)
    if not assignment["ready"]:
        raise QPresError(f"Reviewer assignment contains placeholders: {assignment['placeholders'][:8]}")
    report_path = report_path.resolve()
    findings_path = findings_path.resolve()
    if not report_path.is_file() or not findings_path.is_file():
        raise QPresError("Review report and findings YAML must both exist.")
    if text_placeholders(report_path):
        raise QPresError(f"Review report contains placeholders: {text_placeholders(report_path)[:8]}")
    if len(report_path.read_text(encoding="utf-8").strip()) < 250:
        raise QPresError("Review report is too short to document the actual checked scope.")
    findings = _validate_findings(
        root,
        slug,
        presentation_id,
        round_name=round_name,
        channel=channel,
        findings_path=findings_path,
    )

    request_root = request_path.parent
    target = request_root / "reports" / channel
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(report_path, target / "REPORT.md")
    shutil.copy2(findings_path, target / "findings.yaml")
    freeze_tree(target / "REPORT.md")
    freeze_tree(target / "findings.yaml")
    request["channels"][channel] = "submitted"
    request["status"] = "reviewing"
    write_json_atomic(request_path, request)

    registry_path = presentation_root(root, slug, presentation_id) / "reviews" / "finding-registry.yaml"
    registry = read_yaml(registry_path) or {"schema_version": 1, "findings": []}
    by_id = {item.get("id"): item for item in registry.get("findings", [])}
    if round_name in {"initial", "final"}:
        for item in findings:
            registry["findings"].append(
                {
                    **item,
                    "channel": channel,
                    "round_opened": round_name,
                    "status": "open",
                    "history": [
                        {
                            "round": round_name,
                            "status": "open",
                            "utc": utc_now(),
                            "request": request_number,
                        }
                    ],
                }
            )
    else:
        for item in findings:
            entry = by_id[item["id"]]
            entry["status"] = item["status"]
            entry.setdefault("history", []).append(
                {
                    "round": round_name,
                    "status": item["status"],
                    "rationale": item["rationale"],
                    "verification": item["verification"],
                    "utc": utc_now(),
                    "request": request_number,
                }
            )
    write_yaml_atomic(registry_path, registry)
    presentation["status"] = ROUND_STATUS[round_name][2]
    save_state(root, slug, state)
    append_log(
        root,
        slug,
        actor=f"specialist-reviewer:{presentation_id}:{channel}",
        kind="review",
        presentation_id=presentation_id,
        channel=channel,
        message=f"Submitted {channel} report for the {round_name} round.",
        data={"request": request_number, "finding_count": len(findings)},
    )
    return {"request": request_number, "round": round_name, "channel": channel, "findings": len(findings)}


def aggregate_round(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    request_number: int,
    decision: str,
    report_path: Path,
) -> dict[str, Any]:
    require_gate(root, slug)
    state = load_state(root, slug)
    presentation = get_presentation(state, presentation_id)
    request_path, request = _load_request(root, slug, presentation_id, request_number)
    round_name = request.get("round")
    if round_name not in REVIEW_ROUNDS:
        raise QPresError("Only substantive rounds can be aggregated.")
    if presentation["review"].get("current_request") != request_number:
        raise QPresError("Only the current request can be aggregated.")
    missing = [channel for channel, status in request.get("channels", {}).items() if status != "submitted"]
    if missing:
        raise QPresError(f"Cannot aggregate before all five channels report: {', '.join(missing)}")
    assignment = check_assignment(root, slug, "review-coordinator", presentation_id)
    if not assignment["ready"]:
        raise QPresError(f"Review-coordinator assignment contains placeholders: {assignment['placeholders'][:8]}")
    allowed = {
        "initial": {"revise", "advance"},
        "incremental": {"advance", "revise"},
        "final": {"revise", "advance"},
    }[round_name]
    if decision not in allowed:
        raise QPresError(f"Decision for {round_name} must be one of {sorted(allowed)}.")
    report_path = report_path.resolve()
    if not report_path.is_file() or text_placeholders(report_path):
        raise QPresError("Coordinator aggregate report is missing or contains placeholders.")
    aggregate_text = report_path.read_text(encoding="utf-8")
    if len(aggregate_text.strip()) < 300:
        raise QPresError("Coordinator aggregate report is too short.")

    _, registry = _registry_findings(root, slug, presentation_id)
    if round_name == "initial":
        round_findings = [
            item for item in registry.get("findings", []) if item.get("round_opened") == "initial"
        ]
    elif round_name == "incremental":
        round_findings = [
            item for item in registry.get("findings", []) if item.get("round_opened") == "initial"
        ]
    else:
        round_findings = [
            item for item in registry.get("findings", []) if item.get("round_opened") == "final"
        ]
    unresolved = _unresolved_findings(registry)
    expected_ids = {str(item.get("id")) for item in [*round_findings, *unresolved] if item.get("id")}
    missing_ids = sorted(item for item in expected_ids if item not in aggregate_text)
    if missing_ids:
        raise QPresError(
            "Coordinator aggregate must explicitly account for every finding in this round and every "
            f"still-unresolved finding; missing={missing_ids}."
        )
    expected_decision = "revise" if unresolved else "advance"
    if decision != expected_decision:
        raise QPresError(
            f"Aggregate decision must be {expected_decision!r} because unresolved findings are "
            f"{[item.get('id') for item in unresolved]}."
        )

    target = request_path.parent / "AGGREGATE.md"
    shutil.copy2(report_path, target)
    freeze_tree(target)
    request["status"] = "aggregated"
    request["aggregate_decision"] = decision
    request["unresolved_findings_after_round"] = [
        str(item.get("id")) for item in unresolved if item.get("id")
    ]
    request["aggregated_utc"] = utc_now()
    request["aggregate_report"] = relative_display(target, root)
    write_json_atomic(request_path, request)

    completed = presentation["review"].setdefault("completed_rounds", [])
    if round_name not in completed:
        completed.append(round_name)
    expected_prefix = list(REVIEW_ROUNDS)[: len(completed)]
    if completed != expected_prefix:
        raise QPresError(f"Review rounds must complete in fixed order: {REVIEW_ROUNDS}")
    if round_name == "initial":
        presentation["status"] = "initial_revision"
    elif round_name == "incremental":
        presentation["status"] = "pre_final_revision"
    else:
        presentation["status"] = "terminal_revision"
    save_state(root, slug, state)
    append_log(
        root,
        slug,
        actor=f"review-coordinator:{presentation_id}",
        kind="review",
        presentation_id=presentation_id,
        message=(
            f"Aggregated all five {round_name} reports. The fixed next stage is "
            f"{presentation['status']}."
        ),
        data={"request": request_number, "decision": decision},
    )
    return {
        "request": request_number,
        "round": round_name,
        "decision": decision,
        "next_status": presentation["status"],
    }


def close_terminal_revision(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    request_number: int,
    report_path: Path,
) -> dict[str, Any]:
    require_gate(root, slug)
    state = load_state(root, slug)
    presentation = get_presentation(state, presentation_id)
    request_path, request = _load_request(root, slug, presentation_id, request_number)
    if request.get("round") != "terminal" or request.get("request_kind") != "closure_only":
        raise QPresError("This command only accepts the terminal closure request.")
    if presentation.get("status") != "release_closure_requested":
        raise QPresError("Presentation is not waiting for terminal closure.")
    if presentation["review"].get("completed_rounds") != list(REVIEW_ROUNDS):
        raise QPresError("All three global review rounds must be completed before closure.")
    assignment = check_assignment(root, slug, "release-coordinator", presentation_id)
    if not assignment["ready"]:
        raise QPresError(f"Release assignment contains placeholders: {assignment['placeholders'][:8]}")
    report_path = report_path.resolve()
    if not report_path.is_file() or text_placeholders(report_path):
        raise QPresError("Terminal closure report is missing or contains placeholders.")
    closure_text = report_path.read_text(encoding="utf-8")
    if len(closure_text.strip()) < 300:
        raise QPresError("Terminal closure report is too short.")
    request_root = request_path.parent
    final_response_path = request_root / "FEEDBACK-RESPONSE.md"
    if not final_response_path.is_file():
        raise QPresError("Terminal request is missing the final author response.")
    final_response_text = final_response_path.read_text(encoding="utf-8")
    registry_path, registry = _registry_findings(root, slug, presentation_id)
    closure_findings = _unresolved_findings(registry)
    missing_response = [
        item.get("id")
        for item in closure_findings
        if str(item.get("id")) not in final_response_text
    ]
    missing_closure = [
        item.get("id") for item in closure_findings if str(item.get("id")) not in closure_text
    ]
    if missing_response or missing_closure:
        raise QPresError(
            "Terminal closure must account for every unresolved finding from all three rounds in both "
            f"the author response and closure report; missing_response={missing_response}, "
            f"missing_closure={missing_closure}."
        )

    source = root / request["source_path"]
    if not source.is_dir():
        raise QPresError("Terminal request source snapshot is missing.")
    approved_source, approved_build = release_paths(root, slug, presentation_id)
    if approved_source.exists():
        make_tree_writable(approved_source)
    copy_source_tree(source, approved_source)
    freeze_tree(approved_source)
    approved_build.mkdir(parents=True, exist_ok=True)
    release_root = approved_source.parent.parent
    shutil.copy2(report_path, release_root / "TERMINAL-CLOSURE.md")
    shutil.copy2(request_path, release_root / "terminal-request.json")
    freeze_tree(release_root / "TERMINAL-CLOSURE.md")
    freeze_tree(release_root / "terminal-request.json")
    approval = {
        "schema_version": 3,
        "task_slug": slug,
        "presentation_id": presentation_id,
        "approved_utc": utc_now(),
        "completed_review_rounds": list(REVIEW_ROUNDS),
        "terminal_request": request_number,
        "approved_source": relative_display(approved_source, root),
        "closed_finding_ids": [
            str(item.get("id")) for item in closure_findings if item.get("id")
        ],
        "screenshots_used": False,
        "status": "release_approved",
    }
    write_json_atomic(release_root / "approval.json", approval)
    for item in closure_findings:
        item["status"] = "closed_terminal"
        item.setdefault("history", []).append(
            {
                "round": "terminal",
                "status": "closed_terminal",
                "utc": utc_now(),
                "request": request_number,
            }
        )
    write_yaml_atomic(registry_path, registry)
    presentation["status"] = "release_approved"
    save_state(root, slug, state)
    append_log(
        root,
        slug,
        actor=f"release-coordinator:{presentation_id}",
        kind="review",
        presentation_id=presentation_id,
        message=(
            "Closed the terminal revision without a fourth review round and created a read-only "
            "release source snapshot."
        ),
        data={"terminal_request": request_number},
    )
    return approval


def reopen_release(
    root: Path,
    slug: str,
    presentation_id: str,
    *,
    reason: str,
) -> dict[str, Any]:
    require_gate(root, slug)
    state = load_state(root, slug)
    presentation = get_presentation(state, presentation_id)
    if presentation.get("status") != "release_approved":
        raise QPresError("Only a release-approved presentation can be reopened.")
    release_root = presentation_root(root, slug, presentation_id) / "release"
    archive = release_root / "history" / f"reopened-{utc_now().replace(':', '').replace('-', '')}"
    archive.mkdir(parents=True, exist_ok=False)
    for name in ("approved", "TERMINAL-CLOSURE.md", "terminal-request.json", "approval.json"):
        path = release_root / name
        if not path.exists():
            continue
        make_tree_writable(path)
        path.rename(archive / name)
    (release_root / "approved" / "source").mkdir(parents=True, exist_ok=True)
    (release_root / "approved" / "build").mkdir(parents=True, exist_ok=True)

    registry_path, registry = _registry_findings(root, slug, presentation_id)
    for item in registry.get("findings", []):
        if item.get("status") != "closed_terminal":
            continue
        item["status"] = "open"
        item.setdefault("history", []).append(
            {
                "round": "terminal-reopen",
                "status": "open",
                "utc": utc_now(),
                "reason": reason,
            }
        )
    write_yaml_atomic(registry_path, registry)

    presentation["status"] = "terminal_revision"
    presentation["review"]["terminal_request"] = None
    presentation["review"]["terminal_reopen_count"] = int(
        presentation["review"].get("terminal_reopen_count", 0)
    ) + 1
    save_state(root, slug, state)
    record = {"utc": utc_now(), "reason": reason, "archive": relative_display(archive, root)}
    append_log(
        root,
        slug,
        actor=f"release-coordinator:{presentation_id}",
        kind="warning",
        presentation_id=presentation_id,
        message="Reopened terminal revision because a semantic source change became necessary.",
        data=record,
    )
    return record


def finalize_review(root: Path, slug: str, presentation_id: str) -> dict[str, Any]:
    require_gate(root, slug)
    state = load_state(root, slug)
    presentation = get_presentation(state, presentation_id)
    if presentation.get("status") != "release_approved":
        raise QPresError("Finalization requires release_approved status.")
    task = task_path(root, slug)
    approved_source, approved_build = release_paths(root, slug, presentation_id)
    report_path = approved_build / "render-report-release.json"
    report = read_json(report_path)
    _require_render_report(report)
    inspection_path = approved_build / "inspection-report-release.json"
    inspection = read_json(inspection_path)
    if inspection.get("screenshots_used") is not False or not inspection.get("ok"):
        raise QPresError("Release artifact inspection is missing, failed, or used screenshots.")
    _require_current_render_evidence(
        root,
        approved_source,
        approved_build,
        presentation_id,
        report,
        inspection,
    )
    html = approved_build / f"{presentation_id}.html"
    pdf = approved_build / f"{presentation_id}.pdf"
    if not html.is_file() or not pdf.is_file():
        raise QPresError("Approved HTML or PDF artifact is missing.")
    if not _check_html(html)["ok"] or not _check_pdf(pdf)["ok"]:
        raise QPresError("Final artifacts no longer pass mechanical HTML/PDF validation.")
    release_root = approved_source.parent.parent
    closure = release_root / "TERMINAL-CLOSURE.md"
    if not closure.is_file():
        raise QPresError("Terminal closure report is missing.")

    deliverable = task / "deliverables" / presentation_id
    if deliverable.exists():
        make_tree_writable(deliverable)
        shutil.rmtree(deliverable)
    deliverable.mkdir(parents=True)
    shutil.copy2(html, deliverable / html.name)
    shutil.copy2(pdf, deliverable / pdf.name)
    copy_source_tree(approved_source, deliverable / "source")
    shutil.copy2(report_path, deliverable / "render-report.json")
    shutil.copy2(inspection_path, deliverable / "inspection-report.json")
    shutil.copy2(closure, deliverable / "TERMINAL-CLOSURE.md")
    reviews_root = presentation_root(root, slug, presentation_id) / "reviews"
    shutil.copytree(reviews_root, deliverable / "review-records", dirs_exist_ok=True)
    release = {
        "schema_version": 3,
        "task_slug": slug,
        "presentation_id": presentation_id,
        "title": presentation.get("title"),
        "finalized_utc": utc_now(),
        "review_rounds": list(REVIEW_ROUNDS),
        "screenshots_used": False,
        "render_pipeline": report.get("pipeline"),
        "html": relative_display(deliverable / html.name, root),
        "pdf": relative_display(deliverable / pdf.name, root),
        "source": relative_display(deliverable / "source", root),
        "review_records": relative_display(deliverable / "review-records", root),
        "inspection_report": relative_display(deliverable / "inspection-report.json", root),
    }
    write_json_atomic(deliverable / "release.json", release)
    freeze_tree(deliverable / "source")

    presentation["status"] = "finalized"
    presentation["active"] = False
    presentation["finalized_utc"] = release["finalized_utc"]
    presentation["artifacts"] = {
        "html": release["html"],
        "pdf": release["pdf"],
        "release": relative_display(deliverable / "release.json", root),
    }
    state["delivery_count"] = int(state.get("delivery_count", 0)) + 1
    remaining = [item for item in state.get("presentations", []) if item.get("status") != "finalized"]
    if not remaining:
        state["phase"] = "complete"
    elif state.get("pilot_mode") == "pause" and not state.get("pilot_pause_satisfied"):
        state["phase"] = "awaiting_first_delivery_feedback"
    elif state.get("stop_mode") == "each":
        state["phase"] = "awaiting_user_continuation"
    else:
        state["phase"] = "working"
    save_state(root, slug, state)
    if state["phase"] == "working":
        from qpres.workflow import activate_available_presentations

        state = activate_available_presentations(root, slug)
    append_log(
        root,
        slug,
        actor=f"release-coordinator:{presentation_id}",
        kind="delivery",
        presentation_id=presentation_id,
        message="Finalized the reviewed Reveal.js HTML and Chromium PDF and delivered the presentation.",
        data={"html": release["html"], "pdf": release["pdf"], "next_phase": state["phase"]},
    )
    return release


def review_status(root: Path, slug: str, presentation_id: str | None) -> dict[str, Any]:
    state = load_state(root, slug)
    items = state.get("presentations", [])
    if presentation_id:
        items = [get_presentation(state, presentation_id)]
    return {"task_slug": slug, "phase": state.get("phase"), "presentations": items}
