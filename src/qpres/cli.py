from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from qpres.audit import audit_task
from qpres.browser_pdf import browser_status, install_chromium
from qpres.context_bundle import create_review_bundle
from qpres.doctor import doctor_report
from qpres.inspection import inspect_artifacts
from qpres.logs import append_log
from qpres.references import ingest_reference
from qpres.rendering import render_presentation
from qpres.review import (
    aggregate_round,
    close_terminal_revision,
    finalize_review,
    reopen_release,
    request_review,
    review_status,
    submit_channel_report,
)
from qpres.state import REVIEW_CHANNELS
from qpres.supervision import (
    PLANNER_INTERVAL_SECONDS,
    coordinator_supervise_once,
    supervise_once,
    wait_for_supervision_event,
    watch_supervision,
)
from qpres.tasks import (
    confirm_task,
    continue_task,
    create_task,
    gate_status,
    list_tasks,
    present_task,
    restore_confirmed_task,
    task_status,
)
from qpres.tokens import import_usage, record_usage, usage_report
from qpres.util import QPresError, find_repo_root, task_path
from qpres.workflow import (
    activate_available_presentations,
    check_assignment,
    complete_lesson,
    initialize_workflow,
    save_checkpoint,
)


def _json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))


def _human_doctor(report: dict[str, Any]) -> None:
    print(f"Project root: {report['root']}")
    print(f"Platform: {report['platform']}")
    print(f"Python: {report['python']['version']} ({report['python']['executable']})")
    print("\nExternal tools:")
    for name, item in report["binaries"].items():
        mark = "OK" if item["found"] else "MISSING"
        version = f" — {item['version']}" if item.get("version") else ""
        print(f"  [{mark:7}] {name}: {item.get('path') or '-'}{version}")
    codex_config = report["codex_config"]
    print("\nCodex project configuration:")
    print(
        f"  [{'OK' if codex_config['ok'] else 'INVALID':7}] "
        f"roles={len(codex_config.get('roles', {}))} "
        f"threads={codex_config.get('max_concurrent_threads_per_session') or '-'} "
        f"default_effort={codex_config.get('default_reasoning_effort') or '-'}"
    )
    for error in codex_config.get("errors", []):
        print(f"  error: {error}")
    browser = report["browser"]
    print("\nChromium PDF backend:")
    print(f"  [{'OK' if browser['launch_ok'] else 'MISSING':7}] executable: {browser.get('executable') or '-'}")
    if browser.get("error"):
        print(f"  error: {browser['error']}")
    print("\nPython packages:")
    for name, version in report["packages"].items():
        print(f"  [{'OK' if version else 'MISSING':7}] {name}: {version or '-'}")
    if report["warnings"]:
        print("\nWarnings:")
        for warning in report["warnings"]:
            print(f"  - {warning}")
    print("\nResult:", "READY" if report["ok"] else "BLOCKED")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qpres",
        description="Role-based Codex + Quarto presentation workflow.",
    )
    parser.add_argument("--root", type=Path, help="Override repository root.")
    commands = parser.add_subparsers(dest="command", required=True)

    doctor = commands.add_parser("doctor", help="Check external tools and Python environment.")
    doctor.add_argument("--json", action="store_true")
    doctor.add_argument("--strict", action="store_true")

    browser = commands.add_parser("browser", help="Manage the Chromium PDF backend.")
    browser_sub = browser.add_subparsers(dest="browser_command", required=True)
    browser_status_parser = browser_sub.add_parser("status")
    browser_status_parser.add_argument("--json", action="store_true")
    browser_install = browser_sub.add_parser("install")
    browser_install.add_argument("--with-deps", action="store_true")
    browser_install.add_argument("--timeout", type=int, default=1800)

    task = commands.add_parser("task", help="Create and manage the user-confirmed top-level plan.")
    task_sub = task.add_subparsers(dest="task_command", required=True)
    task_init = task_sub.add_parser("init")
    task_init.add_argument("--title", required=True)
    task_init.add_argument("--slug")
    task_init.add_argument("--kind", choices=["course", "report"], required=True)
    task_init.add_argument("--stop-mode", choices=["each", "all"], required=True)
    task_init.add_argument(
        "--pilot-mode",
        choices=["pause", "continue"],
        default="pause",
        help="Pause after the first delivered deck for user feedback, or continue immediately.",
    )
    task_init.add_argument("--sessions", type=int)
    task_init.add_argument("--minutes", type=int)
    task_init.add_argument(
        "--reasoning-effort",
        choices=["minimal", "low", "medium", "high", "xhigh"],
        default="medium",
    )
    task_init.add_argument(
        "--max-parallel-lesson-authors",
        "--max-parallel-authors",
        dest="max_parallel_lesson_authors",
        type=int,
        default=4,
        help="Maximum concurrently active lesson-author roles.",
    )
    task_init.add_argument("--max-active-presentations", type=int, default=1)
    task_list = task_sub.add_parser("list")
    task_list.add_argument("--json", action="store_true")
    for name in ("present", "confirm", "gate", "status", "continue", "restore-confirmed"):
        sub = task_sub.add_parser(name)
        sub.add_argument("slug")
        if name == "status":
            sub.add_argument("--json", action="store_true")

    workflow = commands.add_parser("workflow", help="Initialize and manage role-based production units.")
    workflow_sub = workflow.add_subparsers(dest="workflow_command", required=True)
    workflow_init = workflow_sub.add_parser("init")
    workflow_init.add_argument("slug")
    workflow_init.add_argument("--plan", type=Path)
    workflow_activate = workflow_sub.add_parser("activate")
    workflow_activate.add_argument("slug")
    assignment = workflow_sub.add_parser("assignment-check")
    assignment.add_argument("slug")
    assignment.add_argument(
        "--role",
        choices=[
            "lesson-author",
            "deck-integrator",
            "specialist-reviewer",
            "review-coordinator",
            "release-coordinator",
        ],
        required=True,
    )
    assignment.add_argument("--presentation", required=True)
    assignment.add_argument("--lesson")
    assignment.add_argument("--channel", choices=list(REVIEW_CHANNELS))
    lesson_complete = workflow_sub.add_parser("lesson-complete")
    lesson_complete.add_argument("slug")
    lesson_complete.add_argument("--presentation", required=True)
    lesson_complete.add_argument("--lesson", required=True)
    lesson_complete.add_argument("--summary", required=True)
    checkpoint = workflow_sub.add_parser("checkpoint")
    checkpoint.add_argument("slug")
    checkpoint.add_argument("--presentation", required=True)
    checkpoint.add_argument(
        "--role",
        choices=[
            "lesson-author",
            "deck-integrator",
            "specialist-reviewer",
            "review-coordinator",
            "release-coordinator",
        ],
        required=True,
    )
    checkpoint.add_argument("--lesson")
    checkpoint.add_argument("--channel", choices=list(REVIEW_CHANNELS))
    checkpoint.add_argument("--status", required=True)
    checkpoint.add_argument("--last-completed-step", required=True)
    checkpoint.add_argument("--next-action", required=True)
    heartbeat = workflow_sub.add_parser("heartbeat")
    heartbeat.add_argument("slug")
    heartbeat.add_argument("--actor", required=True)
    heartbeat.add_argument("--presentation")
    heartbeat.add_argument("--unit")
    heartbeat.add_argument("--channel")
    heartbeat.add_argument("--status", required=True)
    heartbeat.add_argument("--message", required=True)

    log = commands.add_parser("log", help="Append concise UTC workflow logs.")
    log_sub = log.add_subparsers(dest="log_command", required=True)
    log_add = log_sub.add_parser("add")
    log_add.add_argument("slug")
    log_add.add_argument("--actor", required=True)
    log_add.add_argument(
        "--kind",
        choices=[
            "decision",
            "progress",
            "check",
            "warning",
            "error",
            "restart",
            "review",
            "render",
            "delivery",
            "checkpoint",
        ],
        required=True,
    )
    log_add.add_argument("--presentation")
    log_add.add_argument("--unit")
    log_add.add_argument("--channel")
    log_add.add_argument("--message", required=True)
    log_add.add_argument("--data-json")

    reference = commands.add_parser("reference", help="Ingest shared reference text.")
    reference_sub = reference.add_subparsers(dest="reference_command", required=True)
    ingest = reference_sub.add_parser("ingest")
    ingest.add_argument("slug")
    ingest.add_argument("source")
    ingest.add_argument("--name")
    ingest.add_argument("--ocr", choices=["auto", "always", "never"], default="auto")
    ingest.add_argument("--max-pages", type=int, default=250)

    render = commands.add_parser("render", help="Render and mechanically validate Quarto output.")
    render.add_argument("slug")
    render.add_argument("--presentation", required=True)
    render.add_argument("--stage", choices=["integration", "release"], required=True)
    render.add_argument("--source", type=Path)
    render.add_argument("--format", choices=["both", "html", "pdf"], default="both")
    render.add_argument("--entry", default="presentation.qmd")
    render.add_argument("--timeout", type=int, default=1800)

    inspect_cmd = commands.add_parser(
        "inspect", help="Inspect HTML/PDF structurally without screenshots or model vision."
    )
    inspect_cmd.add_argument("--html", type=Path, required=True)
    inspect_cmd.add_argument("--pdf", type=Path, required=True)
    inspect_cmd.add_argument("--output", type=Path)
    inspect_cmd.add_argument("--timeout", type=int, default=120)

    review = commands.add_parser("review", help="Run the fixed three-round review and terminal closure.")
    review_sub = review.add_subparsers(dest="review_command", required=True)
    review_request = review_sub.add_parser("request")
    review_request.add_argument("slug")
    review_request.add_argument("--presentation", required=True)
    review_request.add_argument(
        "--round", choices=["initial", "incremental", "final", "terminal"], required=True
    )
    review_request.add_argument("--source", type=Path)
    review_request.add_argument("--self-check", type=Path)
    review_report = review_sub.add_parser("report")
    review_report.add_argument("slug")
    review_report.add_argument("--presentation", required=True)
    review_report.add_argument("--request", type=int, required=True)
    review_report.add_argument("--channel", choices=list(REVIEW_CHANNELS), required=True)
    review_report.add_argument("--report", type=Path, required=True)
    review_report.add_argument("--findings", type=Path, required=True)
    review_aggregate = review_sub.add_parser("aggregate")
    review_aggregate.add_argument("slug")
    review_aggregate.add_argument("--presentation", required=True)
    review_aggregate.add_argument("--request", type=int, required=True)
    review_aggregate.add_argument("--decision", choices=["revise", "advance"], required=True)
    review_aggregate.add_argument("--report", type=Path, required=True)
    review_bundle = review_sub.add_parser("bundle")
    review_bundle.add_argument("slug")
    review_bundle.add_argument("--presentation", required=True)
    review_bundle.add_argument("--request", type=int, required=True)
    review_bundle.add_argument("--channel", choices=list(REVIEW_CHANNELS), required=True)
    review_close = review_sub.add_parser("close")
    review_close.add_argument("slug")
    review_close.add_argument("--presentation", required=True)
    review_close.add_argument("--request", type=int, required=True)
    review_close.add_argument("--report", type=Path, required=True)
    review_reopen = review_sub.add_parser("reopen")
    review_reopen.add_argument("slug")
    review_reopen.add_argument("--presentation", required=True)
    review_reopen.add_argument("--reason", required=True)
    review_finalize = review_sub.add_parser("finalize")
    review_finalize.add_argument("slug")
    review_finalize.add_argument("--presentation", required=True)
    review_status_parser = review_sub.add_parser("status")
    review_status_parser.add_argument("slug")
    review_status_parser.add_argument("--presentation")

    token = commands.add_parser("token", help="Record and aggregate exact token data when available.")
    token_sub = token.add_subparsers(dest="token_command", required=True)
    token_record = token_sub.add_parser("record")
    token_record.add_argument("slug")
    token_record.add_argument("--presentation")
    token_record.add_argument("--role", required=True)
    token_record.add_argument("--channel")
    token_record.add_argument("--round")
    token_record.add_argument("--input", type=int)
    token_record.add_argument("--cached-input", type=int)
    token_record.add_argument("--output", type=int)
    token_record.add_argument("--reasoning", type=int)
    token_record.add_argument("--source", required=True)
    token_import = token_sub.add_parser("import")
    token_import.add_argument("slug")
    token_import.add_argument("path", type=Path)
    token_report = token_sub.add_parser("report")
    token_report.add_argument("slug")

    supervise = commands.add_parser(
        "supervise", help="Planner-level aggregate supervision every twenty minutes or on delivery."
    )
    supervise.add_argument("slug")
    supervise.add_argument("--record", action="store_true")
    supervise.add_argument("--json", action="store_true")
    supervise.add_argument(
        "--coordinator",
        action="store_true",
        help="Run detailed review-coordinator supervision for one active presentation.",
    )
    supervise.add_argument("--presentation")
    supervise.add_argument("--wait", action="store_true")
    supervise.add_argument("--watch", action="store_true")
    supervise.add_argument("--interval", type=int, default=PLANNER_INTERVAL_SECONDS)
    supervise.add_argument("--iterations", type=int)

    audit = commands.add_parser("audit", help="Audit workflow structure, review rounds, and releases.")
    audit.add_argument("slug")
    audit.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        root = args.root.expanduser().resolve() if args.root else find_repo_root()

        if args.command == "doctor":
            report = doctor_report(root)
            _json(report) if args.json else _human_doctor(report)
            return 1 if args.strict and not report["ok"] else 0

        if args.command == "browser":
            if args.browser_command == "status":
                result = browser_status(root, launch=True)
                _json(result) if args.json else print(
                    f"Chromium PDF backend: {'READY' if result['launch_ok'] else 'BLOCKED'}\n"
                    f"Executable: {result.get('executable') or '-'}\n"
                    f"Error: {result.get('error') or '-'}"
                )
                return 0 if result["launch_ok"] else 1
            result = install_chromium(root, with_deps=args.with_deps, timeout=args.timeout)
            _json(result)
            return 0 if result["ok"] else 1

        if args.command == "task":
            if args.task_command == "init":
                slug, path = create_task(
                    root=root,
                    title=args.title,
                    slug=args.slug,
                    kind=args.kind,
                    stop_mode=args.stop_mode,
                    pilot_mode=args.pilot_mode,
                    sessions=args.sessions,
                    minutes=args.minutes,
                    reasoning_effort=args.reasoning_effort,
                    max_parallel_lesson_authors=args.max_parallel_lesson_authors,
                    max_active_presentations=args.max_active_presentations,
                )
                _json({"task_slug": slug, "path": str(path), "task_md": str(path / "TASK.md")})
            elif args.task_command == "list":
                result = list_tasks(root)
                if args.json:
                    _json(result)
                elif not result:
                    print("No task directories have been initialized.")
                else:
                    for item in result:
                        print(
                            f"{item.get('task_slug')}: phase={item.get('phase')} "
                            f"gate={'yes' if item.get('gate_ok') else 'no'} title={item.get('title', '-')!r}"
                        )
            elif args.task_command == "present":
                state = present_task(root, args.slug)
                _json(
                    {
                        "phase": state["phase"],
                        "task_md": str(task_path(root, args.slug) / "TASK.md"),
                        "presented_task_sha256": state["presented_task_sha256"],
                    }
                )
            elif args.task_command == "confirm":
                state = confirm_task(root, args.slug)
                _json({"phase": state["phase"], "confirmed_task_sha256": state["confirmed_task_sha256"]})
            elif args.task_command == "gate":
                ok, message, _ = gate_status(root, args.slug)
                print(f"{'PASS' if ok else 'FAIL'}: {message}")
                return 0 if ok else 1
            elif args.task_command == "status":
                result = task_status(root, args.slug)
                if args.json:
                    _json(result)
                else:
                    print(f"Task: {result['task_slug']} — {result['title']}")
                    print(f"Phase: {result['phase']}")
                    print(f"Gate: {'PASS' if result['gate_ok'] else 'FAIL'} — {result['gate_message']}")
                    for item in result.get("presentations", []):
                        print(f"  {item['id']}: {item['status']} — {item['title']}")
            elif args.task_command == "continue":
                _json(continue_task(root, args.slug))
            elif args.task_command == "restore-confirmed":
                _json(restore_confirmed_task(root, args.slug))
            return 0

        if args.command == "workflow":
            if args.workflow_command == "init":
                _json(initialize_workflow(root, args.slug, plan_path=args.plan))
            elif args.workflow_command == "activate":
                _json(activate_available_presentations(root, args.slug))
            elif args.workflow_command == "assignment-check":
                result = check_assignment(
                    root,
                    args.slug,
                    args.role,
                    args.presentation,
                    lesson_id=args.lesson,
                    channel=args.channel,
                )
                _json(result)
                return 0 if result["ready"] else 1
            elif args.workflow_command == "lesson-complete":
                _json(
                    complete_lesson(
                        root,
                        args.slug,
                        args.presentation,
                        args.lesson,
                        summary=args.summary,
                    )
                )
            elif args.workflow_command == "checkpoint":
                _json(
                    save_checkpoint(
                        root,
                        args.slug,
                        args.presentation,
                        role=args.role,
                        lesson_id=args.lesson,
                        status=args.status,
                        last_completed_step=args.last_completed_step,
                        next_action=args.next_action,
                        channel=args.channel,
                    )
                )
            elif args.workflow_command == "heartbeat":
                _json(
                    append_log(
                        root,
                        args.slug,
                        actor=args.actor,
                        kind="progress",
                        presentation_id=args.presentation,
                        unit_id=args.unit,
                        channel=args.channel,
                        message=args.message,
                        data={"status": args.status},
                    )
                )
            return 0

        if args.command == "log":
            data = json.loads(args.data_json) if args.data_json else None
            _json(
                append_log(
                    root,
                    args.slug,
                    actor=args.actor,
                    kind=args.kind,
                    presentation_id=args.presentation,
                    unit_id=args.unit,
                    channel=args.channel,
                    message=args.message,
                    data=data,
                )
            )
            return 0

        if args.command == "reference":
            _json(
                ingest_reference(
                    root,
                    args.slug,
                    args.source,
                    name=args.name,
                    ocr_mode=args.ocr,
                    max_pages=args.max_pages,
                )
            )
            return 0

        if args.command == "render":
            _json(
                render_presentation(
                    root,
                    args.slug,
                    args.presentation,
                    stage=args.stage,
                    source_override=args.source,
                    format_choice=args.format,
                    entry_name=args.entry,
                    timeout=args.timeout,
                )
            )
            return 0

        if args.command == "inspect":
            result = inspect_artifacts(
                root,
                args.html,
                args.pdf,
                output=args.output,
                timeout=args.timeout,
            )
            _json(result)
            return 0 if result["ok"] else 1

        if args.command == "review":
            if args.review_command == "request":
                _json(
                    request_review(
                        root,
                        args.slug,
                        args.presentation,
                        round_name=args.round,
                        source_override=args.source,
                        self_check_override=args.self_check,
                    )
                )
            elif args.review_command == "report":
                _json(
                    submit_channel_report(
                        root,
                        args.slug,
                        args.presentation,
                        request_number=args.request,
                        channel=args.channel,
                        report_path=args.report,
                        findings_path=args.findings,
                    )
                )
            elif args.review_command == "aggregate":
                _json(
                    aggregate_round(
                        root,
                        args.slug,
                        args.presentation,
                        request_number=args.request,
                        decision=args.decision,
                        report_path=args.report,
                    )
                )
            elif args.review_command == "bundle":
                _json(
                    create_review_bundle(
                        root,
                        args.slug,
                        args.presentation,
                        request_number=args.request,
                        channel=args.channel,
                    )
                )
            elif args.review_command == "close":
                _json(
                    close_terminal_revision(
                        root,
                        args.slug,
                        args.presentation,
                        request_number=args.request,
                        report_path=args.report,
                    )
                )
            elif args.review_command == "reopen":
                _json(
                    reopen_release(root, args.slug, args.presentation, reason=args.reason)
                )
            elif args.review_command == "finalize":
                _json(finalize_review(root, args.slug, args.presentation))
            elif args.review_command == "status":
                _json(review_status(root, args.slug, args.presentation))
            return 0

        if args.command == "token":
            if args.token_command == "record":
                _json(
                    record_usage(
                        root,
                        args.slug,
                        presentation_id=args.presentation,
                        role=args.role,
                        channel=args.channel,
                        round_name=args.round,
                        values={
                            "input_tokens": args.input,
                            "cached_input_tokens": args.cached_input,
                            "output_tokens": args.output,
                            "reasoning_tokens": args.reasoning,
                        },
                        source=args.source,
                    )
                )
            elif args.token_command == "import":
                _json(import_usage(root, args.slug, args.path))
            elif args.token_command == "report":
                _json(usage_report(root, args.slug))
            return 0

        if args.command == "supervise":
            if args.coordinator:
                if args.wait or args.watch:
                    raise QPresError("Coordinator supervision is an immediate detailed check; do not combine it with --wait or --watch.")
                if not args.presentation:
                    raise QPresError("--coordinator requires --presentation.")
                result = coordinator_supervise_once(
                    root,
                    args.slug,
                    args.presentation,
                    record=args.record,
                )
            else:
                if args.presentation:
                    raise QPresError("--presentation is only valid with --coordinator.")
                if args.watch:
                    watch_supervision(root, args.slug, interval=args.interval, iterations=args.iterations)
                    return 0
                result = (
                    wait_for_supervision_event(root, args.slug, interval=args.interval, record=args.record)
                    if args.wait
                    else supervise_once(root, args.slug, record=args.record)
                )
            if args.json:
                _json(result)
            else:
                print(f"Supervision check at {result['checked_utc']} — phase {result['phase']}")
                if result.get("trigger"):
                    print(f"Trigger: {result['trigger']}")
                for item in result["checks"]:
                    print(f"  {item['presentation_id']}: {item['recommendation']} — {item['reason']}")
            return 1 if result["requires_attention"] else 0

        if args.command == "audit":
            result = audit_task(root, args.slug)
            if args.json:
                _json(result)
            else:
                print(f"Audit {'PASS' if result['ok'] else 'FAIL'} — phase {result['phase']}")
                if not result["issues"]:
                    print("  No issues found.")
                for item in result["issues"]:
                    print(f"  [{item['severity'].upper()}] {item['area']}: {item['message']}")
            return 0 if result["ok"] else 1

        parser.error("Unhandled command")
        return 2
    except (QPresError, ValueError, json.JSONDecodeError) as exc:
        print(f"qpres: error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("qpres: interrupted", file=sys.stderr)
        return 130
