"""Agent 在 LangGraph 各节点之间共享的状态结构。"""

from typing import Annotated, List, Optional, TypedDict

from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    """一次任务执行过程中累积的状态，各节点只更新自己负责的字段。

    Perception 维护截图、缩放信息和元素列表；SkillRouter 维护当前生效的技能；
    Verifier 写入上一步动作的验证结论和屏幕描述；Planner 写入动作和预期屏幕状态。
    """

    goal: str

    window_info: Optional[dict]

    active_skills: List[dict]
    loaded_skill_names: List[str]

    old_resized_screenshot: Optional[bytes]
    old_elements: List
    orig_screenshot: Optional[bytes]
    resized_screenshot: Optional[bytes]
    resize_info: Optional[dict]
    elements: List

    messages: Annotated[list, add_messages]
    history: list[dict]

    local_diff: Optional[dict]
    global_diff: Optional[dict]

    last_action_verdict: Optional[str]
    verification_reason: Optional[str]
    screen_state: Optional[str]

    action: Optional[dict]
    plan_reasoning: Optional[str]
    expected_screen_state: Optional[str]

    step: int
    finished: bool
