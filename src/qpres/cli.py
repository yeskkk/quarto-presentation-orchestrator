from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from qpres.audit import audit_task
from qpres.browser_pdf import browser_status, install_chromium
from qpres.doctor import doctor_report
from qpres.logs import append_log
from qpres.references import ingest_reference
from qpres.rendering import render_presentation
from qpres.review import (
    decide_review,
    finalize_review,
    request_review,
    review_status,
    revoke_approval,
)
from qpres.state import load_state
from qpres.supervision import supervise_once, watch_supervision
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
from qpres.util import QPresError, find_repo_root, task_path, utc_now, write_json_atomic
from qpres.workers import check_assignment, initialize_workers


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
    print("\nPython packages:")
    for name, version in report["packages"].items():
        print(f"  [{'OK' if version else 'MISSING':7}] {name}: {version or '-'}")
    browser = report["browser"]
    print("\nChromium PDF backend:")
    browser_mark = "OK" if browser["launch_ok"] else "MISSING"
    print(
        f"  [{browser_mark:7}] executable: "
        f"{browser.get('executable') or '-'}"
    )
    print(f"  browsers path: {browser.get('browsers_path') or '-'}")
    if browser.get("browser_version"):
        print(f"  browser version: {browser['browser_version']}")
    if browser.get("error"):
        print(f"  error: {browser['error']}")
    if report["warnings"]:
        print("\nWarnings:")
        for warning in report["warnings"]:
            print(f"  - {warning}")
    print("\nResult:", "READY" if report["ok"] else "BLOCKED")
    if report["blockers"]:
        print("Blockers:", ", ".join(report["blockers"]))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qpres",
        description="Stateful Codex + Quarto presentation workflow.",
    )
    parser.add_argument("--root", type=Path, help="Override repository root.")
    commands = parser.add_subparsers(dest="command", required=True)

    doctor = commands.add_parser("doctor", help="Check external tools and Python environment.")
    doctor.add_argument("--json", action="store_true")
    doctor.add_argument("--strict", action="store_true", help="Exit nonzero when blockers exist.")

    browser = commands.add_parser("browser", help="Manage the Chromium PDF backend.")
    browser_sub = browser.add_subparsers(dest="browser_command", required=True)
    browser_status_parser = browser_sub.add_parser("status")
    browser_status_parser.add_argument("--json", action="store_true")
    browser_install = browser_sub.add_parser("install")
    browser_install.add_argument("--with-deps", action="store_true")
    browser_install.add_argument("--timeout", type=int, default=1800)

    task = commands.add_parser("task", help="Create and manage confirmed task plans.")
    task_sub = task.add_subparsers(dest="task_command", required=True)
    task_init = task_sub.add_parser("init")
    task_init.add_argument("--title", required=True)
    task_init.add_argument("--slug")
    task_init.add_argument("--kind", choices=["course", "report"], required=True)
    task_init.add_argument("--stop-mode", choices=["each", "all"], required=True)
    task_init.add_argument("--sessions", type=int)
    task_init.add_argument("--minutes", type=int)
    task_list = task_sub.add_parser("list")
    task_list.add_argument("--json", action="store_true")
    for name in ("present", "confirm", "gate", "status", "continue", "restore-confirmed"):
        sub = task_sub.add_parser(name)
        sub.add_argument("slug")
        if name == "status":
            sub.add_argument("--json", action="store_true")

    workers = commands.add_parser("workers", help="Initialize isolated worker trees.")
    workers_sub = workers.add_subparsers(dest="workers_command", required=True)
    workers_init = workers_sub.add_parser("init")
    workers_init.add_argument("slug")
    workers_init.add_argument(
        "--presentation",
        action="append",
        required=True,
        help='Repeat as --presentation "p01::Working title".',
    )

    worker = commands.add_parser("worker", help="Worker assignment checks and heartbeats.")
    worker_sub = worker.add_subparsers(dest="worker_command", required=True)
    worker_check = worker_sub.add_parser("assignment-check")
    worker_check.add_argument("slug")
    worker_check.add_argument("--worker", choices=["worker1", "worker2"], required=True)
    worker_check.add_argument("--presentation", required=True)
    heartbeat = worker_sub.add_parser("heartbeat")
    heartbeat.add_argument("slug")
    heartbeat.add_argument("--worker", choices=["worker1", "worker2"], required=True)
    heartbeat.add_argument("--presentation")
    heartbeat.add_argument("--status", required=True)
    heartbeat.add_argument("--message", required=True)

    log = commands.add_parser("log", help="Append concise UTC workflow logs.")
    log_sub = log.add_subparsers(dest="log_command", required=True)
    log_add = log_sub.add_parser("add")
    log_add.add_argument("slug")
    log_add.add_argument(
        "--actor",
        choices=["planner", "worker1", "worker2", "system"],
        required=True,
    )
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
        ],
        required=True,
    )
    log_add.add_argument("--presentation")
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
    render.add_argument("--stage", choices=["worker1", "worker2"], required=True)
    render.add_argument("--source", type=Path)
    render.add_argument("--format", choices=["both", "html", "pdf"], default="both")
    render.add_argument("--entry", default="presentation.qmd")
    render.add_argument("--timeout", type=int, default=1800)

    review = commands.add_parser("review", help="Hash-bound review and release operations.")
    review_sub = review.add_subparsers(dest="review_command", required=True)
    review_request = review_sub.add_parser("request")
    review_request.add_argument("slug")
    review_request.add_argument("--presentation", required=True)
    review_request.add_argument("--source", type=Path)
    review_request.add_argument("--self-check", type=Path)
    review_decide = review_sub.add_parser("decide")
    review_decide.add_argument("slug")
    review_decide.add_argument("--presentation", required=True)
    review_decide.add_argument("--request", type=int, required=True)
    review_decide.add_argument("--decision", choices=["reject", "approve"], required=True)
    review_decide.add_argument("--report", type=Path, required=True)
    review_revoke = review_sub.add_parser("revoke")
    review_revoke.add_argument("slug")
    review_revoke.add_argument("--presentation", required=True)
    review_revoke.add_argument("--reason", required=True)
    review_finalize = review_sub.add_parser("finalize")
    review_finalize.add_argument("slug")
    review_finalize.add_argument("--presentation", required=True)
    review_status_parser = review_sub.add_parser("status")
    review_status_parser.add_argument("slug")
    review_status_parser.add_argument("--presentation")

    supervise = commands.add_parser(
        "supervise",
        help="Inspect worker logs and restart/steer signals.",
    )
    supervise.add_argument("slug")
    supervise.add_argument("--record", action="store_true")
    supervise.add_argument("--json", action="store_true")
    supervise.add_argument("--watch", action="store_true")
    supervise.add_argument("--interval", type=int, default=180)
    supervise.add_argument("--iterations", type=int)

    audit = commands.add_parser("audit", help="Audit hashes, boundaries, and release records.")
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
                if args.json:
                    _json(result)
                else:
                    print(f"Chromium PDF backend: {'READY' if result['launch_ok'] else 'BLOCKED'}")
                    print(f"Executable: {result.get('executable') or '-'}")
                    print(f"Browser cache: {result.get('browsers_path') or '-'}")
                    if result.get("browser_version"):
                        print(f"Version: {result['browser_version']}")
                    if result.get("error"):
                        print(f"Error: {result['error']}")
                return 0 if result["launch_ok"] else 1
            result = install_chromium(
                root,
                with_deps=args.with_deps,
                timeout=args.timeout,
            )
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
                    sessions=args.sessions,
                    minutes=args.minutes,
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
                            f"gate={'yes' if item.get('gate_ok') else 'no'} "
                            f"title={item.get('title', '-')!r}"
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
                _json(
                    {
                        "phase": state["phase"],
                        "confirmed_task_sha256": state["confirmed_task_sha256"],
                    }
                )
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
                    gate_mark = "PASS" if result["gate_ok"] else "FAIL"
                    print(f"Gate: {gate_mark} — {result['gate_message']}")
                    for item in result.get("presentations", []):
                        print(f"  {item['id']}: {item['status']} — {item['title']}")
            elif args.task_command == "continue":
                _json(continue_task(root, args.slug))
            elif args.task_command == "restore-confirmed":
                _json(restore_confirmed_task(root, args.slug))
            return 0

        if args.command == "workers":
            state = initialize_workers(root, args.slug, args.presentation)
            _json({"phase": state["phase"], "presentations": state["presentations"]})
            return 0

        if args.command == "worker":
            if args.worker_command == "assignment-check":
                result = check_assignment(root, args.slug, args.worker, args.presentation)
                _json(result)
                return 0 if result["ready"] else 1
            if args.worker_command == "heartbeat":
                load_state(root, args.slug)
                record = append_log(
                    root,
                    args.slug,
                    actor=args.worker,
                    kind="progress",
                    presentation_id=args.presentation,
                    message=args.message,
                    data={"status": args.status},
                )
                status_path = (
                    task_path(root, args.slug)
                    / "workers"
                    / args.worker
                    / "state"
                    / "status.json"
                )
                write_json_atomic(
                    status_path,
                    {
                        "utc": utc_now(),
                        "worker": args.worker,
                        "presentation_id": args.presentation,
                        "status": args.status,
                        "message": args.message,
                    },
                )
                _json(record)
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

        if args.command == "review":
            if args.review_command == "request":
                _json(
                    request_review(
                        root,
                        args.slug,
                        args.presentation,
                        source_override=args.source,
                        self_check_override=args.self_check,
                    )
                )
            elif args.review_command == "decide":
                _json(
                    decide_review(
                        root,
                        args.slug,
                        args.presentation,
                        request_number=args.request,
                        decision=args.decision,
                        report_path=args.report,
                    )
                )
            elif args.review_command == "revoke":
                _json(
                    revoke_approval(
                        root,
                        args.slug,
                        args.presentation,
                        reason=args.reason,
                    )
                )
            elif args.review_command == "finalize":
                _json(finalize_review(root, args.slug, args.presentation))
            elif args.review_command == "status":
                _json(review_status(root, args.slug, args.presentation))
            return 0

        if args.command == "supervise":
            if args.watch:
                watch_supervision(
                    root,
                    args.slug,
                    interval=args.interval,
                    iterations=args.iterations,
                )
                return 0
            result = supervise_once(root, args.slug, record=args.record)
            if args.json:
                _json(result)
            else:
                print(f"Supervision check at {result['checked_utc']} — phase {result['phase']}")
                for item in result["checks"]:
                    print(
                        f"  {item['presentation_id']}: {item['recommendation']} — {item['reason']}"
                    )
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
