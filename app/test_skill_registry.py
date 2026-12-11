"""技能库与技能路由的离线测试：不需要 GPU、截图或 VLM。"""

from __future__ import annotations

import shutil
import sys
import uuid
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from formatters import (  # noqa: E402
    format_elements_section,
    format_skills,
    format_window_info,
)
from prompts import INITIAL_PLANNER_USER_TEMPLATE, PLANNER_USER_TEMPLATE  # noqa: E402
from skill_registry import (  # noqa: E402
    Skill,
    SkillMatch,
    SkillRegistry,
    resolve_skills_dir,
)
from skill_router import build_skill_router_node, select_active  # noqa: E402

_WORKSPACE_TMP = Path(__file__).resolve().parent.parent / "test_results" / "skill_tests"


@pytest.fixture
def skill_dir():
    """pytest 的 tmp_path 在本机沙箱里可能不可写，改用工作区内的临时目录。"""
    path = _WORKSPACE_TMP / uuid.uuid4().hex
    path.mkdir(parents=True, exist_ok=True)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def write_skill(root: Path, rel: str, frontmatter: str, body: str) -> Path:
    path = root / rel / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\n{frontmatter.strip()}\n---\n\n{body.strip()}\n",
        encoding="utf-8",
    )
    return path


def make_match(name: str, score: int, body: str = "body", priority: int = 50) -> SkillMatch:
    skill = Skill(
        name=name,
        description=f"{name} description",
        body=body,
        path=Path(name) / "SKILL.md",
        priority=priority,
    )
    return SkillMatch(score=score, skill=skill)


# ----------------------------------------------------------------------
# 解析 / 加载
# ----------------------------------------------------------------------
def test_load_and_match_by_goal(skill_dir):
    root = skill_dir / "skills"
    write_skill(
        root,
        "windows/task-manager",
        """
name: windows-task-manager
description: 打开任务管理器
os: [windows]
apps: ["任务管理器"]
triggers:
  goal_keywords: [任务管理器, 结束进程]
  goal_patterns: ["(结束|关闭).*(进程|任务)"]
""",
        """
## 推荐做法

按 Ctrl+Shift+Esc。

## 成功判据

出现任务管理器窗口。
""",
    )

    registry = SkillRegistry(root)
    assert [skill.name for skill in registry.skills] == ["windows-task-manager"]

    matches = registry.match("结束 WPS Office 进程", {"title": "桌面", "os": "Windows-11"})
    assert [match.skill.name for match in matches] == ["windows-task-manager"]
    assert matches[0].score >= 6


def test_invalid_skill_is_skipped(skill_dir):
    root = skill_dir / "skills"
    (root / "broken").mkdir(parents=True)
    (root / "broken" / "SKILL.md").write_text("no frontmatter", encoding="utf-8")
    write_skill(
        root,
        "valid/skill",
        """
name: valid-skill
description: 一条有效技能
triggers:
  goal_keywords: [有效]
""",
        "## 推荐做法\n\n做正确的事。\n\n## 成功判据\n\n做成了。",
    )

    registry = SkillRegistry(root)
    assert [skill.name for skill in registry.skills] == ["valid-skill"]
    assert registry.errors


def test_duplicate_name_is_skipped(skill_dir):
    root = skill_dir / "skills"
    meta = """
name: duplicate-skill
description: 重复名称
triggers:
  goal_keywords: [重复]
"""
    body = "## 推荐做法\n\nA。\n\n## 成功判据\n\nB。"
    write_skill(root, "one", meta, body)
    write_skill(root, "two", meta, body)

    registry = SkillRegistry(root)
    assert len(registry.skills) == 1
    assert any("duplicate" in error for error in registry.errors)


def test_hot_reload(skill_dir):
    root = skill_dir / "skills"
    root.mkdir(parents=True)
    registry = SkillRegistry(root)
    assert registry.skills == []

    write_skill(
        root,
        "new-skill",
        """
name: new-skill
description: 热加载测试
triggers:
  goal_keywords: [热加载]
""",
        "## 推荐做法\n\n新技能。\n\n## 成功判据\n\n已加载。",
    )

    matches = registry.match("热加载测试")
    assert [match.skill.name for match in matches] == ["new-skill"]


# ----------------------------------------------------------------------
# 检索信号
# ----------------------------------------------------------------------
def test_match_by_window_title(skill_dir):
    root = skill_dir / "skills"
    write_skill(
        root,
        "office/excel",
        """
name: excel-skill
description: Excel 技能
os: [windows]
apps: ["Excel", "工作簿"]
triggers:
  goal_keywords: [汇总]
""",
        "## 推荐做法\n\n新建工作表。\n\n## 成功判据\n\n汇总表存在。",
    )

    registry = SkillRegistry(root)
    matches = registry.match("汇总总额", {"title": "工作簿1 - Excel", "os": "Windows-11"})
    assert [match.skill.name for match in matches] == ["excel-skill"]
    assert any(reason.startswith("app:") for reason in matches[0].reasons)


def test_app_only_match_is_capped(skill_dir):
    root = skill_dir / "skills"
    write_skill(
        root,
        "browser",
        """
name: browser-skill
description: 浏览器通用技能
apps: ["Chrome"]
""",
        "## 推荐做法\n\n做点什么。\n\n## 成功判据\n\n做完了。",
    )

    registry = SkillRegistry(root)
    matches = registry.match(
        "下载网页文件",
        {"title": "Google Chrome", "os": "Windows-11"},
        "文件下载页面",
    )
    assert matches
    assert matches[0].score == 2
    assert registry.match(
        "下载网页文件",
        {"title": "Google Chrome", "os": "Windows-11"},
        "文件下载页面",
        min_score=3,
    ) == []


def test_match_by_screen_state(skill_dir):
    root = skill_dir / "skills"
    write_skill(
        root,
        "save-dialog",
        """
name: save-dialog
description: 另存为对话框
triggers:
  screen_keywords: [另存为, Save As]
""",
        "## 推荐做法\n\n选择路径后保存。\n\n## 成功判据\n\n文件已保存。",
    )

    registry = SkillRegistry(root)
    assert registry.match("继续", screen_state="屏幕上有另存为对话框", min_score=3) == []
    matches = registry.match("继续", screen_state="屏幕上有另存为对话框", min_score=2)
    assert [match.skill.name for match in matches] == ["save-dialog"]


def test_os_filter_uses_target_os(skill_dir):
    root = skill_dir / "skills"
    write_skill(
        root,
        "windows/only",
        """
name: windows-only
description: 仅 Windows
os: [windows]
triggers:
  goal_keywords: [任务管理器]
""",
        "## 推荐做法\n\nCtrl+Shift+Esc。\n\n## 成功判据\n\n窗口出现。",
    )

    registry = SkillRegistry(root)
    assert registry.match("任务管理器", {"title": "", "os": "Linux"}) == []
    assert registry.match("任务管理器", {"title": "", "os": "Windows-11"})
    # 拿不到目标机 OS 时不要过滤，宁可多匹配。
    assert registry.match("任务管理器", {})


def test_exclude_keywords(skill_dir):
    root = skill_dir / "skills"
    write_skill(
        root,
        "download",
        """
name: browser-download
description: 浏览器下载
triggers:
  goal_keywords: [下载]
  exclude_keywords: ["VS Code"]
""",
        "## 推荐做法\n\n点击下载。\n\n## 成功判据\n\n文件出现。",
    )

    registry = SkillRegistry(root)
    assert registry.match("下载网页文件")
    assert registry.match("下载 VS Code 安装包") == []


# ----------------------------------------------------------------------
# 校验 / 渲染
# ----------------------------------------------------------------------
def test_validate_reports_missing_sections(skill_dir):
    root = skill_dir / "skills"
    write_skill(
        root,
        "thin",
        """
name: thin-skill
description: 内容不完整
triggers:
  goal_keywords: [测试]
""",
        "只有一段说明，没有标准小节。",
    )

    issues = SkillRegistry(root).validate()
    assert any("推荐做法" in issue.message for issue in issues)
    assert any("成功判据" in issue.message for issue in issues)


def test_format_skills_truncates_to_budget():
    block = format_skills(
        [{"name": "long-skill", "version": 1, "body": "x" * 5000}],
        max_chars=800,
    )
    assert block.startswith("<skills>")
    assert block.endswith("[skill: 技能名]。")
    assert len(block) <= 800
    assert "已截断" in block


def test_format_skills_empty():
    assert format_skills([], 1200) == ""
    assert format_skills([{"name": "empty", "body": "   "}], 1200) == ""


def test_format_window_info():
    assert format_window_info(None) == "未知（以截图为准）"
    text = format_window_info({"title": "任务管理器", "os": "Windows-11"})
    assert "任务管理器" in text
    assert "Windows-11" in text


# ----------------------------------------------------------------------
# 技能路由选择
# ----------------------------------------------------------------------
def test_select_active_keeps_sticky_skill():
    previous = [{"name": "a"}]
    candidates = [make_match("a", 5), make_match("b", 4)]
    active = select_active(candidates, previous, max_active=1, max_chars=1200)
    assert [skill["name"] for skill in active] == ["a"]


def test_select_active_switches_on_big_gain():
    previous = [{"name": "a"}]
    candidates = [make_match("a", 3), make_match("b", 6)]
    active = select_active(candidates, previous, max_active=1, max_chars=1200)
    assert [skill["name"] for skill in active] == ["b"]


def test_select_active_does_not_switch_on_small_gain():
    previous = [{"name": "a"}]
    candidates = [make_match("a", 3), make_match("b", 5)]
    active = select_active(candidates, previous, max_active=1, max_chars=1200)
    assert [skill["name"] for skill in active] == ["a"]


def test_select_active_max_two():
    candidates = [make_match("a", 5), make_match("b", 4), make_match("c", 3)]
    active = select_active(candidates, [], max_active=2, max_chars=1200)
    assert [skill["name"] for skill in active] == ["a", "b"]


def test_select_active_char_cap():
    candidates = [
        make_match("a", 5, body="x" * 100),
        make_match("b", 4, body="x" * 100),
    ]
    active = select_active(candidates, [], max_active=2, max_chars=150)
    assert [skill["name"] for skill in active] == ["a"]


def test_select_active_empty():
    assert select_active([], [], max_active=1, max_chars=1200) == []
    assert select_active([make_match("a", 5)], [], max_active=0, max_chars=1200) == []


# ----------------------------------------------------------------------
# 仓库内真实技能
# ----------------------------------------------------------------------
def test_repository_skills_are_valid():
    registry = SkillRegistry(resolve_skills_dir())
    errors = [issue for issue in registry.validate() if issue.level == "error"]
    assert not errors
    assert registry.skills


def test_repository_task_manager_is_retrieved():
    registry = SkillRegistry(resolve_skills_dir())
    matches = registry.match(
        "结束 WPS Office 进程",
        {"title": "桌面", "os": "Windows-11-10.0.22631-SP0"},
        "",
    )
    assert matches
    assert matches[0].skill.name == "windows-task-manager"


def test_repository_task_manager_prompt_contains_shortcut():
    registry = SkillRegistry(resolve_skills_dir())
    matches = registry.match(
        "结束 WPS Office 进程",
        {"title": "桌面", "os": "Windows-11"},
        "",
    )
    active = select_active(matches, [], max_active=1, max_chars=1200)
    block = format_skills(active, max_chars=1200)
    assert "Ctrl + Shift + Esc" in block
    assert "Win + R" in block
    assert len(block) <= 1200


def test_repository_web_goal_does_not_hit_windows_skill():
    registry = SkillRegistry(resolve_skills_dir())
    matches = registry.match(
        "给视频发表评论",
        {"title": "哔哩哔哩 - Google Chrome", "os": "Windows-11"},
        "视频页面，评论区可见",
    )
    assert all(match.skill.name != "windows-task-manager" for match in matches)


# ----------------------------------------------------------------------
# SkillRouter 节点 / Planner 模板
# ----------------------------------------------------------------------
class _FakeConfig:
    def __init__(self, **overrides):
        self.skills_dir = str(Path(__file__).resolve().parent.parent / "skills")
        self.skills_enabled = True
        self.skills_max_active = 1
        self.skills_max_chars = 1200
        self.skills_min_score = 3
        for key, value in overrides.items():
            setattr(self, key, value)


def _state(**overrides):
    state = {
        "step": 1,
        "goal": "",
        "window_info": {},
        "screen_state": None,
        "active_skills": [],
        "loaded_skill_names": [],
    }
    state.update(overrides)
    return state


def test_router_node_injects_skill():
    node = build_skill_router_node(_FakeConfig())
    result = node(
        _state(
            goal="结束 WPS Office 进程",
            window_info={"title": "桌面", "os": "Windows-11"},
        )
    )
    assert [skill["name"] for skill in result["active_skills"]] == [
        "windows-task-manager"
    ]
    assert result["loaded_skill_names"] == ["windows-task-manager"]


def test_router_node_disabled():
    node = build_skill_router_node(_FakeConfig(skills_enabled=False))
    result = node(_state(goal="结束 WPS Office 进程"))
    assert result["active_skills"] == []


def test_router_node_keeps_skill_across_steps():
    node = build_skill_router_node(_FakeConfig())
    first = node(
        _state(
            step=1,
            goal="结束 WPS Office 进程",
            window_info={"title": "桌面", "os": "Windows-11"},
        )
    )
    second = node(
        _state(
            step=2,
            goal="结束 WPS Office 进程",
            window_info={"title": "任务管理器", "os": "Windows-11"},
            screen_state="任务管理器窗口，进程列表可见",
            active_skills=first["active_skills"],
            loaded_skill_names=first["loaded_skill_names"],
        )
    )
    assert [skill["name"] for skill in second["active_skills"]] == [
        "windows-task-manager"
    ]


def test_planner_templates_include_window_info():
    common = {
        "width": 1280,
        "height": 720,
        "screen_elements_section": "当前屏幕提取出的元素包括:\n1. Button\n",
        "goal": "打开任务管理器",
        "window_info": "桌面（Windows-11）",
        "available_actions": "- hot_key",
    }

    initial = INITIAL_PLANNER_USER_TEMPLATE.format(**common)
    assert "桌面（Windows-11）" in initial
    assert "<skills>" in initial
    assert "1. Button" in initial

    normal = PLANNER_USER_TEMPLATE.format(
        **common,
        last_action="...",
        last_expected_screen_state="...",
        verification_verdict="...",
        verification_reason="...",
        verifier_screen_state="...",
        step=2,
        history="...",
    )
    assert "桌面（Windows-11）" in normal
    assert "<skills>" in normal
    assert "1. Button" in normal


def test_planner_templates_omit_elements_section_when_disabled():
    common = {
        "width": 1280,
        "height": 720,
        "screen_elements_section": "",
        "goal": "打开任务管理器",
        "window_info": "桌面（Windows-11）",
        "available_actions": "- hot_key",
    }

    initial = INITIAL_PLANNER_USER_TEMPLATE.format(**common)
    assert "当前屏幕提取出的元素包括" not in initial

    normal = PLANNER_USER_TEMPLATE.format(
        **common,
        last_action="...",
        last_expected_screen_state="...",
        verification_verdict="...",
        verification_reason="...",
        verifier_screen_state="...",
        step=2,
        history="...",
    )
    assert "当前屏幕提取出的元素包括" not in normal


def test_format_elements_section_switch():
    elements = [{"type": "Button", "bbox": [0, 0, 10, 10]}]

    assert format_elements_section(elements) == ""
    assert format_elements_section(elements, enabled=False) == ""

    section = format_elements_section(elements, enabled=True)
    assert "当前屏幕提取出的元素包括" in section
    assert "Button" in section
    assert "中心点=(5, 5)" in section

