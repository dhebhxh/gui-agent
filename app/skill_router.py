"""技能路由节点：在 Verifier 之后、Planner 之前决定本步注入哪些技能。

设计要点：
- 纯 Python 检索，不调用 VLM；
- 用 goal + 前台窗口 + Verifier 的 screen_state 打分；
- 已加载且仍然相关的技能保持（sticky），避免每步抖动；
- 默认只保留 1 条，按字符上限裁剪，控制上下文开销。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Optional, Sequence

from skill_registry import SkillMatch, SkillRegistry, resolve_skills_dir

if TYPE_CHECKING:
    from config import AgentConfig
    from state import AgentState

logger = logging.getLogger(__name__)

__all__ = ["build_skill_router_node", "select_active"]


def _to_state(match: SkillMatch) -> dict:
    """把 SkillMatch 转成 AgentState 里保存的轻量字典。"""
    return {
        "name": match.skill.name,
        "version": match.skill.version,
        "description": match.skill.description,
        "body": match.skill.body,
        "score": match.score,
        "reasons": list(match.reasons),
    }


def select_active(
    candidates: Sequence[SkillMatch],
    previous: Optional[Sequence[dict]],
    max_active: int = 1,
    max_chars: int = 1200,
) -> list[dict]:
    """从候选技能里选出本步要注入的技能。

    - previous 中仍然在候选里的技能优先保留（sticky）；
    - max_active=1 时，如果新候选比当前技能高 3 分以上，允许切换；
    - 按正文总字符数裁剪，但至少保留 1 条（format_skills 会负责截断）。
    """
    if max_active <= 0:
        return []

    candidates = list(candidates or [])
    if not candidates:
        return []

    candidates.sort(key=lambda item: (item.score, item.skill.priority), reverse=True)
    by_name = {match.skill.name: match for match in candidates}
    previous = list(previous or [])

    kept: list[SkillMatch] = []
    for item in previous:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        match = by_name.get(name)
        if match is not None:
            kept.append(match)

    # 切换：避免因为新候选只高 1~2 分就频繁换技能。
    if max_active == 1 and kept:
        current = kept[0]
        best_new = candidates[0]
        if (
            best_new.skill.name != current.skill.name
            and best_new.score >= current.score + 3
        ):
            logger.info(
                "skill switch | from=%s(%d) to=%s(%d)",
                current.skill.name,
                current.score,
                best_new.skill.name,
                best_new.score,
            )
            kept = [best_new]

    selected: list[SkillMatch] = []
    selected_names: set[str] = set()
    for match in kept:
        if match.skill.name in selected_names:
            continue
        selected.append(match)
        selected_names.add(match.skill.name)
        if len(selected) >= max_active:
            break

    for match in candidates:
        if len(selected) >= max_active:
            break
        if match.skill.name in selected_names:
            continue
        selected.append(match)
        selected_names.add(match.skill.name)

    # 按字符上限裁剪：优先保留高分技能；至少留一条，交给 formatters 截断。
    selected.sort(key=lambda item: (item.score, item.skill.priority), reverse=True)
    kept_state: list[dict] = []
    total_chars = 0
    for match in selected:
        size = len(match.skill.body)
        if kept_state and total_chars + size > max_chars:
            logger.info(
                "skill trim | drop=%s chars=%d total=%d max=%d",
                match.skill.name,
                size,
                total_chars,
                max_chars,
            )
            continue
        kept_state.append(_to_state(match))
        total_chars += size

    return kept_state


def build_skill_router_node(cfg: "AgentConfig"):
    """构造 LangGraph 的 skill_router 节点。"""
    skills_dir = getattr(cfg, "skills_dir", "skills")
    enabled = getattr(cfg, "skills_enabled", True)
    max_active = getattr(cfg, "skills_max_active", 1)
    max_chars = getattr(cfg, "skills_max_chars", 1200)
    min_score = getattr(cfg, "skills_min_score", 3)

    registry = SkillRegistry(resolve_skills_dir(skills_dir))

    def skill_router_node(state: "AgentState") -> dict:
        step = state.get("step")

        if not enabled:
            logger.info("skill route | step=%s disabled", step)
            return {"active_skills": [], "loaded_skill_names": []}

        goal = state.get("goal") or ""
        window = state.get("window_info") or {}
        if not isinstance(window, dict):
            window = {}
        screen_state = state.get("screen_state") or ""

        matches = registry.match_all(
            goal=goal,
            window=window,
            screen_state=screen_state,
        )
        candidates = [match for match in matches if match.score >= min_score]

        active = select_active(
            candidates=candidates,
            previous=state.get("active_skills") or [],
            max_active=max_active,
            max_chars=max_chars,
        )

        loaded = sorted(
            set(state.get("loaded_skill_names") or [])
            | {skill["name"] for skill in active}
        )

        logger.info(
            "skill route | step=%s active=%s scores=%s loaded=%s window=%r",
            step,
            [skill["name"] for skill in active],
            {match.skill.name: match.score for match in candidates},
            loaded,
            window.get("title") if isinstance(window, dict) else None,
        )

        return {
            "active_skills": active,
            "loaded_skill_names": loaded,
        }

    return skill_router_node
