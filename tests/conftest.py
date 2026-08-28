from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from qpres.tasks import confirm_task, create_task, present_task


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    source_root = Path(__file__).resolve().parents[1]
    for name in ["templates", "docs", ".codex"]:
        source = source_root / name
        if source.is_dir():
            shutil.copytree(source, tmp_path / name)
    shutil.copy2(source_root / "AGENTS.md", tmp_path / "AGENTS.md")
    shutil.copy2(source_root / "pyproject.toml", tmp_path / "pyproject.toml")
    (tmp_path / "tasks").mkdir()
    return tmp_path


def fill_placeholders(path: Path, text: str = "已由规划者填写的具体内容") -> None:
    content = path.read_text(encoding="utf-8")
    content = re.sub(r"\[\[[A-Z0-9_]+\]\]", text, content)
    if path.name == "TASK.md":
        content += "\n\n" + ("这是用于测试确认门的完整规划说明。" * 100)
    path.write_text(content, encoding="utf-8", newline="\n")


def make_confirmed_task(root: Path, *, stop_mode: str = "all") -> str:
    slug, task = create_task(
        root=root,
        title="测试课程",
        slug="test-course",
        kind="course",
        stop_mode=stop_mode,
        sessions=4,
        minutes=90,
    )
    fill_placeholders(task / "TASK.md")
    present_task(root, slug)
    confirm_task(root, slug)
    return slug
