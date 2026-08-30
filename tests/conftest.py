from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from pypdf import PdfWriter

from qpres.rendering import RENDER_PIPELINE
from qpres.tasks import confirm_task, create_task, present_task
from qpres.util import directory_inventory, file_stat_record, write_json_atomic
from qpres.workflow import complete_lesson, initialize_workflow


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    source_root = Path(__file__).resolve().parents[1]
    for name in ["templates", "docs", ".codex", ".agents"]:
        source = source_root / name
        if source.is_dir():
            shutil.copytree(source, tmp_path / name)
    for name in ["AGENTS.md", "AGENT.md", "pyproject.toml"]:
        shutil.copy2(source_root / name, tmp_path / name)
    (tmp_path / "tasks").mkdir()
    return tmp_path


def fill_placeholders(path: Path, text: str = "已填写的具体任务内容") -> None:
    content = path.read_text(encoding="utf-8")
    content = re.sub(r"\[\[[A-Z0-9_]+\]\]", text, content)
    path.write_text(content, encoding="utf-8", newline="\n")


def make_confirmed_task(
    root: Path,
    *,
    stop_mode: str = "all",
    pilot_mode: str = "continue",
    slug: str = "test-course",
    sessions: int = 2,
    max_active_presentations: int = 1,
) -> str:
    slug, task = create_task(
        root=root,
        title="测试课程",
        slug=slug,
        kind="course",
        stop_mode=stop_mode,
        pilot_mode=pilot_mode,
        sessions=sessions,
        minutes=90,
        reasoning_effort="medium",
        max_parallel_lesson_authors=4,
        max_active_presentations=max_active_presentations,
    )
    fill_placeholders(task / "TASK.md")
    with (task / "TASK.md").open("a", encoding="utf-8") as handle:
        handle.write("\n\n" + "这是一份完整、具体且经过规划的课程任务说明。" * 100)
    present_task(root, slug)
    confirm_task(root, slug)
    return slug


def write_plan(root: Path, slug: str, *, two_presentations: bool = False) -> None:
    presentations: list[dict[str, Any]] = [
        {
            "id": "p01",
            "title": "第一份课件",
            "lessons": [
                {"id": "l01", "title": "第一课"},
                {"id": "l02", "title": "第二课"},
            ],
        }
    ]
    if two_presentations:
        presentations.append(
            {
                "id": "p02",
                "title": "第二份课件",
                "lessons": [{"id": "l03", "title": "第三课"}],
            }
        )
    task = root / "tasks" / slug
    (task / "PRESENTATION-PLAN.yaml").write_text(
        yaml.safe_dump(
            {"schema_version": 1, "presentations": presentations},
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )


def initialize_test_workflow(
    root: Path,
    slug: str,
    *,
    two_presentations: bool = False,
) -> Path:
    write_plan(root, slug, two_presentations=two_presentations)
    initialize_workflow(root, slug)
    task = root / "tasks" / slug
    p01 = task / "work" / "presentations" / "p01"
    for path in [
        p01 / "integration" / "TASK-integrator.md",
        p01 / "reviews" / "coordinator" / "TASK-review-coordinator.md",
        p01 / "release" / "TASK-release-coordinator.md",
        *[
            p01 / "reviews" / "specialists" / channel / "TASK-specialist-reviewer.md"
            for channel in ("language", "domain_accuracy", "layout", "pedagogy", "audience")
        ],
        *[
            p01 / "authors" / "lessons" / lesson / "TASK-author.md"
            for lesson in ("l01", "l02")
        ],
    ]:
        fill_placeholders(path)
    return task


def complete_test_lesson(root: Path, slug: str, lesson_id: str) -> None:
    lesson_root = (
        root
        / "tasks"
        / slug
        / "work"
        / "presentations"
        / "p01"
        / "authors"
        / "lessons"
        / lesson_id
    )
    for name in ["PEDAGOGY-MAP.md", "EXAMPLE-MAP.md", "TERMINOLOGY.md"]:
        fill_placeholders(lesson_root / name, f"{lesson_id} 的具体结构化内容")
    (lesson_root / "SEMANTIC-OBJECTS.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "objects": [
                    {
                        "id": f"OBJ-{lesson_id}",
                        "kind": "mathematical-object",
                        "dimensions": "2",
                        "notation": "x",
                        "coordinate_convention": "standard",
                        "units": "none",
                        "assumptions": "stated",
                        "source_or_derivation": "internal",
                        "valid_usage_range": "this lesson",
                        "used_in": [f"slide-p01-{lesson_id}-01"],
                    }
                ],
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (lesson_root / "ASSET-INVENTORY.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "assets": [
                    {
                        "id": f"ASSET-{lesson_id}",
                        "path": "generated/example.svg",
                        "kind": "svg",
                        "teaching_purpose": "explain structure",
                        "generated_by": "python",
                        "reproducible_command_or_source": "python generate.py",
                        "source_and_license": "self-generated",
                        "semantic_objects": [f"OBJ-{lesson_id}"],
                        "used_in": [f"slide-p01-{lesson_id}-01"],
                    }
                ],
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    source = lesson_root / "source" / "lesson.qmd"
    source.write_text(
        f"## {lesson_id} 的问题 {{#slide-p01-{lesson_id}-01}}\n\n"
        + ("这一课从具体对象进入概念，给出精确表述、迁移例题，并回到原问题。\n\n" * 15),
        encoding="utf-8",
    )
    complete_lesson(root, slug, "p01", lesson_id, summary=f"Completed {lesson_id}")


def complete_all_lessons(root: Path, slug: str) -> None:
    complete_test_lesson(root, slug, "l01")
    complete_test_lesson(root, slug, "l02")


def write_valid_html(path: Path, label: str = "课程内容") -> None:
    sections = "".join(
        f'<section id="slide-{i}"><h2>{label} {i}</h2><p>{"可理解的课堂文本。" * 20}</p></section>'
        for i in range(1, 9)
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "<!doctype html><html><head><meta charset='utf-8'><title>Test</title></head>"
        f"<body><div class='reveal'><div class='slides'>{sections}</div></div></body></html>",
        encoding="utf-8",
    )


def write_valid_pdf(path: Path, pages: int = 8) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=960, height=540)
    writer.add_metadata({"/Title": "Test presentation", "/Producer": "qpres test"})
    with path.open("wb") as handle:
        writer.write(handle)


def prepare_integration_evidence(
    root: Path,
    slug: str,
    *,
    response_finding_ids: tuple[str, ...] = (),
) -> Path:
    integration = root / "tasks" / slug / "work" / "presentations" / "p01" / "integration"
    source = integration / "source"
    source.mkdir(parents=True, exist_ok=True)
    (source / "presentation.qmd").write_text(
        "---\ntitle: Test\nformat: revealjs\n---\n\n"
        + "## 第一页 {#slide-p01-main-01}\n\n具体而准确的课程内容。\n\n" * 20,
        encoding="utf-8",
    )
    (source / "theme.scss").write_text(".reveal { font-size: 32px; }\n", encoding="utf-8")
    (integration / "DECK-MANIFEST.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "presentation_id": "p01",
                "slides": [
                    {
                        "id": "slide-p01-main-01",
                        "lesson": "l01",
                        "kind": "core",
                        "concept_chain": "C-01",
                        "semantic_objects": ["OBJ-l01"],
                        "examples": ["EX-01"],
                        "assets": [],
                        "source_refs": ["internal"],
                    }
                ],
                "counts": {"core": 1, "support": 0, "actual_total": 1},
                "validation": {
                    "qmd_slide_ids_checked": True,
                    "human_maps_cross_checked": True,
                },
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (integration / "SELF-CHECK.md").write_text(
        "# Self-check\n\n" + "已检查源文件、实际 HTML、实际 PDF、随机进入、自足性和正确性。\n" * 35,
        encoding="utf-8",
    )
    response_line = (
        " ".join(f"已处理并验证 {finding_id}。" for finding_id in response_finding_ids) + "\n"
        if response_finding_ids
        else "已逐项处理上一轮反馈。\n"
    )
    (integration / "FEEDBACK-RESPONSE.md").write_text(
        "# Feedback response\n\n" + response_line * 25,
        encoding="utf-8",
    )
    (integration / "CHANGED-SECTIONS.md").write_text(
        "# Changed sections\n\n"
        "| Finding | Changed locations | Dependencies |\n|---|---|---|\n"
        "| LANG-001 | slide-p01-main-01 | terminology |\n"
        + "已限定增量复审范围。\n" * 10,
        encoding="utf-8",
    )
    build = integration / "build"
    html = build / "p01.html"
    pdf = build / "p01.pdf"
    write_valid_html(html)
    write_valid_pdf(pdf)
    report = {
        "schema_version": 3,
        "pipeline": RENDER_PIPELINE,
        "task_slug": slug,
        "presentation_id": "p01",
        "stage": "integration",
        "screenshots_used": False,
        "success": True,
        "source_inventory": directory_inventory(source),
        "formats": {
            "revealjs": {
                "artifact": str(html),
                "artifact_stat": file_stat_record(html, root),
                "check": {"ok": True},
            },
            "chromium_pdf": {
                "artifact": str(pdf),
                "input_html": str(html),
                "printed_from_current_render": True,
                "artifact_stat": file_stat_record(pdf, root),
                "check": {"ok": True},
            },
        },
    }
    write_json_atomic(build / "render-report-integration.json", report)
    write_json_atomic(
        build / "inspection-report-integration.json",
        {
            "schema_version": 1,
            "ok": True,
            "screenshots_used": False,
            "artifact_stats": {
                "html": file_stat_record(html, root),
                "pdf": file_stat_record(pdf, root),
            },
        },
    )
    return integration


def prepare_release_evidence(root: Path, slug: str) -> Path:
    release = root / "tasks" / slug / "work" / "presentations" / "p01" / "release" / "approved"
    build = release / "build"
    html = build / "p01.html"
    pdf = build / "p01.pdf"
    write_valid_html(html, "已发布课程内容")
    write_valid_pdf(pdf)
    write_json_atomic(
        build / "render-report-release.json",
        {
            "schema_version": 3,
            "pipeline": RENDER_PIPELINE,
            "task_slug": slug,
            "presentation_id": "p01",
            "stage": "release",
            "screenshots_used": False,
            "success": True,
            "source_inventory": directory_inventory(release / "source"),
            "formats": {
                "revealjs": {
                    "artifact": str(html),
                    "artifact_stat": file_stat_record(html, root),
                    "check": {"ok": True},
                },
                "chromium_pdf": {
                    "artifact": str(pdf),
                    "input_html": str(html),
                    "printed_from_current_render": True,
                    "artifact_stat": file_stat_record(pdf, root),
                    "check": {"ok": True},
                },
            },
        },
    )
    write_json_atomic(
        build / "inspection-report-release.json",
        {
            "schema_version": 1,
            "ok": True,
            "screenshots_used": False,
            "artifact_stats": {
                "html": file_stat_record(html, root),
                "pdf": file_stat_record(pdf, root),
            },
        },
    )
    return release


def write_review_submission(
    directory: Path,
    *,
    channel: str,
    round_name: str,
    finding_id: str | None = None,
    incremental_status: str = "resolved",
) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    report = directory / f"{channel}-{round_name}.md"
    report.write_text(
        f"# {channel} {round_name} report\n\n"
        + "已按指定范围检查源文件、结构化证据、DOM/PDF 诊断以及听众影响。\n" * 30,
        encoding="utf-8",
    )
    findings = directory / f"{channel}-{round_name}.yaml"
    if finding_id is None:
        data: dict[str, Any] = {"schema_version": 1, "findings": []}
    elif round_name == "incremental":
        data = {
            "schema_version": 1,
            "findings": [
                {
                    "id": finding_id,
                    "status": incremental_status,
                    "rationale": "The requested change is present and coherent.",
                    "verification": "Checked the declared slide and direct terminology dependency.",
                }
            ],
        }
    else:
        data = {
            "schema_version": 1,
            "findings": [
                {
                    "id": finding_id,
                    "severity": "major",
                    "location": "slide-p01-main-01",
                    "issue": "A precise test issue.",
                    "learner_impact": "The audience could form an incorrect interpretation.",
                    "acceptance_criteria": "Revise the statement and make its condition explicit.",
                    "verification_method": "Read the revised slide and its dependent definition.",
                }
            ],
        }
    findings.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    return report, findings


def write_aggregate(
    directory: Path,
    round_name: str,
    *,
    finding_ids: tuple[str, ...] = (),
) -> Path:
    path = directory / f"aggregate-{round_name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    finding_text = " ".join(finding_ids) or "No finding IDs were opened in this round."
    path.write_text(
        f"# Aggregate {round_name}\n\n{finding_text}\n\n"
        + "All five reports are present; findings, obligations, duplicates, disputes, and the fixed next state are recorded.\n"
        * 25,
        encoding="utf-8",
    )
    return path
