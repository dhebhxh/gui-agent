from pydantic import BaseModel, Field, field_validator, ConfigDict
from typing import Annotated, Optional, List, Literal, Union
from enum import Enum


# 允许的修饰键，与 dispatcher 的 _VALID_MODIFIERS 保持一致。
# 用 Literal 而不是 str：结构化输出时 JSON Schema 会直接枚举合法值，
# 从源头阻止模型把鼠标按键（right / left / middle）写进 modifiers。
ModifierKey = Literal["ctrl", "alt", "shift", "win", "cmd", "command", "option"]


# ---------------------------------------------------------
# 1. Action type enum (covers all Dispatcher operations)
# ---------------------------------------------------------
class ActionType(str, Enum):
    # SCREENSHOT = "screenshot"
    # CURSOR_POSITION = "cursor_position"
    # MOUSE_MOVE = "mouse_move"

    LEFT_SINGLE_CLICK = "left_single_click"
    RIGHT_SINGLE_CLICK = "right_single_click"
    # MIDDLE_CLICK = "middle_click"
    LEFT_DOUBLE_CLICK = "left_double_click"

    LEFT_CLICK_DRAG = "left_click_drag"

    # LEFT_MOUSE_DOWN = "left_mouse_down"
    # LEFT_MOUSE_UP = "left_mouse_up"
    # RIGHT_MOUSE_DOWN = "right_mouse_down"
    # RIGHT_MOUSE_UP = "right_mouse_up"
    # MIDDLE_MOUSE_DOWN = "middle_mouse_down"
    # MIDDLE_MOUSE_UP = "middle_mouse_up"

    # KEY_DOWN = "key_down"
    # KEY_UP = "key_up"

    HOT_KEY = "hot_key"

    TYPE_TEXT = "type_text"
    SCROLL = "scroll"
    FINISH = "finish"


# ---------------------------------------------------------
# 2. Base action: shared fields, strict config, coord guard
# ---------------------------------------------------------
class BaseAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("x", "y", "start_x", "start_y", "end_x", "end_y", check_fields=False)
    @classmethod
    def coords_must_not_be_bool(cls, v):
        if isinstance(v, bool):
            raise ValueError("Coordinates must be integers, not booleans.")
        return v

    @field_validator("modifiers", check_fields=False, mode="before")
    @classmethod
    def normalize_modifier_case(cls, v):
        """先统一小写再做 Literal 校验：大小写不敏感，但合法取值仍受枚举约束。"""
        if isinstance(v, list):
            return [m.lower() if isinstance(m, str) else m for m in v]
        return v


# ---------------------------------------------------------
# 3. Action models
# ---------------------------------------------------------
# # 未加入最终可选择动作列表
# class ScreenshotAction(BaseAction):
#     type: Literal[ActionType.SCREENSHOT] = ActionType.SCREENSHOT

# # 未加入最终可选择动作列表
# class CursorPositionAction(BaseAction):
#     type: Literal[ActionType.CURSOR_POSITION] = ActionType.CURSOR_POSITION

# # 未加入最终可选择动作列表
# class MouseMoveAction(BaseAction):
#     type: Literal[ActionType.MOUSE_MOVE] = ActionType.MOUSE_MOVE
#     x: int = Field(description="Target X coordinate of the cursor.")
#     y: int = Field(description="Target Y coordinate of the cursor.")


class LeftSingleClickAction(BaseAction):
    type: Literal[ActionType.LEFT_SINGLE_CLICK] = ActionType.LEFT_SINGLE_CLICK
    x: int = Field(description="X coordinate to click.")
    y: int = Field(description="Y coordinate to click.")
    modifiers: Optional[List[ModifierKey]] = Field(
        default=None,
        description=(
            "Modifier keys held during the click, e.g. ['ctrl', 'shift']. "
            "Allowed values: ctrl, alt, shift, win, cmd, command, option. "
            "Never put mouse buttons (right/left/middle) here; the button is "
            "already determined by 'type'."
        ),
    )

class RightSingleClickAction(BaseAction):
    type: Literal[ActionType.RIGHT_SINGLE_CLICK] = ActionType.RIGHT_SINGLE_CLICK
    x: int = Field(description="X coordinate to click.")
    y: int = Field(description="Y coordinate to click.")
    modifiers: Optional[List[ModifierKey]] = Field(
        default=None,
        description=(
            "Modifier keys held during the click, e.g. ['ctrl', 'shift']. "
            "Allowed values: ctrl, alt, shift, win, cmd, command, option. "
            "Never put mouse buttons (right/left/middle) here; the button is "
            "already determined by 'type'."
        ),
    )
    
class LeftDoubleClickAction(BaseAction):
    type: Literal[ActionType.LEFT_DOUBLE_CLICK] = ActionType.LEFT_DOUBLE_CLICK
    x: int = Field(description="X coordinate to double click.")
    y: int = Field(description="Y coordinate to double click.")
    modifiers: Optional[List[ModifierKey]] = Field(
        default=None,
        description=(
            "Modifier keys held during the double click, e.g. ['ctrl', 'shift']. "
            "Allowed values: ctrl, alt, shift, win, cmd, command, option. "
            "Never put mouse buttons (right/left/middle) here; the button is "
            "already determined by 'type'."
        ),
    )

# # 未加入最终可选择动作列表
# class MouseButtonAction(BaseAction):
#     type: Literal[
#         ActionType.LEFT_MOUSE_DOWN, ActionType.LEFT_MOUSE_UP,
#         ActionType.RIGHT_MOUSE_DOWN, ActionType.RIGHT_MOUSE_UP,
#         ActionType.MIDDLE_MOUSE_DOWN, ActionType.MIDDLE_MOUSE_UP,
#     ]

class LeftClickDragAction(BaseAction):
    type: Literal[ActionType.LEFT_CLICK_DRAG] = ActionType.LEFT_CLICK_DRAG
    start_x: int = Field(description="Drag start X coordinate.")
    start_y: int = Field(description="Drag start Y coordinate.")
    end_x: int = Field(description="Drag end X coordinate.")
    end_y: int = Field(description="Drag end Y coordinate.")
    modifiers: Optional[List[ModifierKey]] = Field(
        default=None,
        description=(
            "Modifier keys held during the drag. "
            "Allowed values: ctrl, alt, shift, win, cmd, command, option. "
            "Never put mouse buttons (right/left/middle) here."
        ),
    )

class TypeTextAction(BaseAction):
    type: Literal[ActionType.TYPE_TEXT] = ActionType.TYPE_TEXT
    x: int = Field(description="X coordinate of the input field to focus before typing.")
    y: int = Field(description="Y coordinate of the input field to focus before typing.")
    text: str = Field(description="Text to type. Supports unicode and newlines. Must not be empty.")

    @field_validator("text")
    @classmethod
    def text_not_empty(cls, v):
        if v == "":
            raise ValueError("text must not be empty.")
        return v

class HotKeyAction(BaseAction):
    type: Literal[ActionType.HOT_KEY] = ActionType.HOT_KEY
    key: Union[str, List[str]] = Field(
        description=(
            "A single key or a list of keys. Keys are pressed in order and "
            "released in reverse order, e.g. 'enter' or ['ctrl', 'shift', 'esc']."
        )
    )

    @field_validator("key")
    @classmethod
    def key_not_empty(cls, v):
        if isinstance(v, str):
            if v == "":
                raise ValueError("key must not be empty.")
        elif isinstance(v, list):
            if not v:
                raise ValueError("key list must not be empty.")
            if any(not isinstance(k, str) or k == "" for k in v):
                raise ValueError("key list items must be non-empty strings.")
        return v


class ScrollAction(BaseAction):
    type: Literal[ActionType.SCROLL] = ActionType.SCROLL
    direction: Literal["up", "down", "left", "right"] = Field(
        description="Scroll direction."
    )
    amount: Optional[int] = Field(default=1, description="Scroll amount in wheel steps.")
    x: int = Field(description="X coordinate of the scroll position.")
    y: int = Field(description="Y coordinate of the scroll position.")

class FinishAction(BaseAction):
    type: Literal[ActionType.FINISH] = ActionType.FINISH

# ---------------------------------------------------------
# 4. Discriminated union
# ---------------------------------------------------------
class LastActionVerdict(str, Enum):
    SUCCESS = "success"
    """当前屏幕截图与动作执行前屏幕截图有差异，且已达到预期屏幕状态。"""

    UNEXPECTED_CHANGE = "unexpected_change"
    """当前屏幕截图与动作执行前屏幕截图有差异，但未达到预期屏幕状态（可能出错，或出现弹窗、错误跳转等意外情况）。"""

    NO_CHANGE = "no_change"
    """当前屏幕截图与动作执行前屏幕截图几乎无差异，上一步动作可能无效（动作类型、坐标或按键无效）。"""

# 第一次循环没有上一步动作，由 Verifier 的边界条件直接写入该结论，不经过 VLLM。
FIRST_STEP_VERDICT = "first_step"

Action = Annotated[
    Union[
        LeftSingleClickAction,
        RightSingleClickAction,
        LeftDoubleClickAction,
        LeftClickDragAction,
        TypeTextAction,
        HotKeyAction,
        ScrollAction,
        FinishAction,
    ],
    Field(discriminator="type"),
]

# ---------------------------------------------------------
# 5. Verifier output schema
# ---------------------------------------------------------
class VerifierOutputSchema(BaseModel):
    """Verifier 的唯一职责：判断上一步动作是否达到预期屏幕状态。"""

    screen_state: str = Field(
        description=(
            "对动作执行后（当前）屏幕截图的静态描述，包括宏观的窗口和布局，"
            "以及微观的元素和文本。只描述当前这一帧屏幕上存在或不存在的元素，"
            "禁止使用描述状态转移过程的词。该字段供 Planner 参考。"
        )
    )

    last_action_verdict: LastActionVerdict = Field(
        description=(
            "对上一步动作执行结果的判断，三选一："
            "success（两张截图有差异，且当前屏幕达到预期屏幕状态）、"
            "unexpected_change（有差异，但当前屏幕未达到预期屏幕状态）、"
            "no_change（两张截图几乎无差异，动作可能未生效）。"
        )
    )

    verification_reason: str = Field(
        description=(
            "得出该验证结论的判断依据。请结合动作执行前后的截图差异、"
            "上一步动作及其预期屏幕状态简要说明，不要提出下一步动作建议。"
        )
    )


# ---------------------------------------------------------
# 6. Planner output schema
# ---------------------------------------------------------
class PlannerOutputSchema(BaseModel):
    """Planner 的唯一职责：根据验证结论和当前屏幕规划下一步动作。"""

    reasoning: str = Field(
        description=(
            "结合 Verifier 的验证结论和当前屏幕状态，说明当前任务进展、"
            "是否需要调整策略，以及为什么选择下一步动作。"
            "不要重新判定上一步动作是否成功。"
        )
    )

    action: Action = Field(
        description=(
            "下一步要执行的动作，只能从给定的动作列表中选择；"
            "若最终目标已实现，选择结束动作。"
        )
    )

    expected_screen_state: str = Field(
        description=(
            "下一步动作执行结束后，屏幕应达到的静态状态描述。"
            "禁止使用'消失''出现''跳转'等描述状态转移过程的词，"
            "应直接陈述动作完成后那一帧截图中应存在或不存在的元素与状态，例如"
            "'屏幕中央存在标题含\"另存为\"的对话框'、'屏幕上不存在浏览器窗口'。"
            "如果最终目标已经实现，直接输出任务结束。"
        ),
    )