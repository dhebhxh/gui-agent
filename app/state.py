from typing import TypedDict, Annotated, List, Optional
from langgraph.graph.message import add_messages

class AgentState(TypedDict):
    goal: str

    old_resized_screenshot: Optional[bytes]
    old_elements: List
    orig_screenshot: Optional[bytes]
    resized_screenshot: Optional[bytes]
    resize_info: Optional[dict]
    elements: List

    messages: Annotated[list, add_messages]
    history: list[dict]

    # Perception / ActionVerifier 产出的动作执行前后差分，供 Verifier 使用
    local_diff: Optional[dict]
    global_diff: Optional[dict]

    # Verifier 输出：上一步动作验证结论、判断依据、当前屏幕静态描述
    last_action_verdict: Optional[str]
    verification_reason: Optional[str]
    screen_state: Optional[str]

    # Planner 输出：下一步动作、决策理由、动作执行后的预期屏幕状态
    action: Optional[dict]
    plan_reasoning: Optional[str]
    expected_screen_state: Optional[str]

    step: int
    finished: bool
