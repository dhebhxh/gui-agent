from typing import TypedDict, Annotated, List, Optional
from langgraph.graph.message import add_messages

class AgentState(TypedDict):
    goal: str

    old_resized_screenshot: bytes
    old_elements: List
    orig_screenshot: bytes
    resized_screenshot: bytes
    resize_info: dict
    elements: List

    messages: Annotated[list, add_messages]
    history: list[dict]

    local_diff: dict
    global_diff: dict

    action: dict
    expected_screen_state: str

    step: int
    finished: bool