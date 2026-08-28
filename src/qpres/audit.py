from __future__ import annotations

from pathlib import Path
from typing import Any

from qpres.rendering import RENDER_PIPELINE
from qpres.tasks import gate_status
from qpres.util import directory_manifest, read_json, sha256_file, task_path, text_placeholders
from qpres.workers import assignment_path


def audit_task(root: Path, slug: str) -> dict[str, Any]:
    issues: list[dict[str, str]] = []
    ok, gate_message, state = gate_status(root, slug)
    if not ok:
        issues.append({"severity": "error", "area": "confirmation", "message": gate_message})
    task = task_path(root, slug)

    for presentation in state.get("presentations", []):
        pid = presentation["id"]
        for worker in ("worker1", "worker2"):
            path = assignment_path(root, slug, worker, pid)
            if not path.exists():
                issues.append(
                    {"severity": "error", "area": "assignment", "message": f"Missing {path}"}
                )
            else:
                placeholders = text_placeholders(path)
                if placeholders:
                    issues.append(
                        {
                            "severity": "warning",
                            "area": "assignment",
                            "message": f"{path} has {len(placeholders)} placeholders.",
                        }
                    )
        request_no = presentation.get("current_request")
        if request_no and presentation.get("status") in {"review_requested", "content_approved"}:
            request_path = (
                task
                / "workers"
                / "worker1"
                / "requests"
                / pid
                / f"request-{int(request_no):04d}"
                / "request.json"
            )
            if not request_path.exists():
                issues.append(
                    {
                        "severity": "error",
                        "area": "review",
                        "message": f"Missing current request record: {request_path}",
                    }
                )
            else:
                expected_request_hash = presentation.get("current_request_record_sha256")
                if not expected_request_hash or sha256_file(request_path) != expected_request_hash:
                    issues.append(
                        {
                            "severity": "error",
                            "area": "review",
                            "message": (
                                "Current request record hash mismatch for "
                                f"{pid} request {request_no}."
                            ),
                        }
                    )
                request = read_json(request_path)
                source = root / request["source_path"]
                if not source.exists() or directory_manifest(source)["sha256"] != request.get(
                    "source_manifest_sha256"
                ):
                    issues.append(
                        {
                            "severity": "error",
                            "area": "review",
                            "message": (
                                "Request snapshot hash mismatch for "
                                f"{pid} request {request_no}."
                            ),
                        }
                    )
        if presentation.get("status") in {"content_approved", "finalized"}:
            approval_path = task / "workers" / "worker2" / "approved" / pid / "approval.json"
            if not approval_path.exists() and presentation.get("status") == "content_approved":
                issues.append(
                    {
                        "severity": "error",
                        "area": "approval",
                        "message": f"Missing approval record for {pid}.",
                    }
                )
            elif approval_path.exists():
                expected_approval_hash = presentation.get("approval_record_sha256")
                if (
                    not expected_approval_hash
                    or sha256_file(approval_path) != expected_approval_hash
                ):
                    issues.append(
                        {
                            "severity": "error",
                            "area": "approval",
                            "message": f"Approval record hash mismatch for {pid}.",
                        }
                    )
                approval = read_json(approval_path)
                source = task / "workers" / "worker2" / "approved" / pid / "source"
                if directory_manifest(source)["sha256"] != approval.get(
                    "approved_source_manifest_sha256"
                ):
                    issues.append(
                        {
                            "severity": "error",
                            "area": "approval",
                            "message": f"Approved source hash mismatch for {pid}.",
                        }
                    )
        if presentation.get("status") == "finalized":
            release_path = task / "deliverables" / pid / "release.json"
            if not release_path.exists():
                issues.append(
                    {
                        "severity": "error",
                        "area": "release",
                        "message": f"Missing release record for {pid}.",
                    }
                )
            else:
                expected_release_hash = presentation.get("release_record_sha256")
                if not expected_release_hash or sha256_file(release_path) != expected_release_hash:
                    issues.append(
                        {
                            "severity": "error",
                            "area": "release",
                            "message": f"Release record hash mismatch for {pid}.",
                        }
                    )
                release = read_json(release_path)
                for kind in ("html", "pdf"):
                    artifact = root / release[kind]
                    if (
                        not artifact.exists()
                        or sha256_file(artifact) != release.get(f"{kind}_sha256")
                    ):
                        issues.append(
                            {
                                "severity": "error",
                                "area": "release",
                                "message": f"Final {kind} hash mismatch for {pid}.",
                            }
                        )
                if release.get("pdf_input_html_sha256") != release.get("html_sha256"):
                    issues.append(
                        {
                            "severity": "error",
                            "area": "release",
                            "message": (
                                "Final PDF provenance does not match the released HTML "
                                f"for {pid}."
                            ),
                        }
                    )
                if release.get("render_pipeline") != RENDER_PIPELINE:
                    issues.append(
                        {
                            "severity": "error",
                            "area": "release",
                            "message": f"Final render pipeline is unexpected for {pid}.",
                        }
                    )

    protected_path = task / "state" / "protected-manifest.json"
    if protected_path.exists():
        protected = read_json(protected_path)
        for entry in protected.get("entries", []):
            path = root / entry["path"]
            if "manifest" in entry:
                current_manifest = (
                    directory_manifest(path, exclude_suffixes=())["sha256"]
                    if path.is_dir()
                    else None
                )
                if current_manifest != entry["manifest"]["sha256"]:
                    issues.append(
                        {
                            "severity": "warning",
                            "area": "boundary",
                            "message": (
                                "Protected directory changed after worker initialization: "
                                f"{entry['path']}"
                            ),
                        }
                    )
            else:
                if not path.is_file() or sha256_file(path) != entry.get("sha256"):
                    issues.append(
                        {
                            "severity": "warning",
                            "area": "boundary",
                            "message": (
                                "Protected file changed after worker initialization: "
                                f"{entry['path']}"
                            ),
                        }
                    )

    return {
        "task_slug": slug,
        "phase": state.get("phase"),
        "gate_ok": ok,
        "issues": issues,
        "ok": not any(item["severity"] == "error" for item in issues),
    }
