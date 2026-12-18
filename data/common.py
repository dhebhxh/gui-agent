"""数据集清洗脚本共用的样本结构、提示词拼装和图片缩放工具。

新版 SFT 样本与在线推理保持一致：

- 系统提示词和用户提示词直接取自 ``app/prompts.py``；
- completion 为 JSON，字段对齐 ``app/schema.py`` 的 ``PlannerOutputSchema``；
- 图片按 Qwen 的 ``smart_resize`` 规则缩放，动作坐标同步缩放。
"""

from __future__ import annotations

import json
from typing import Literal, TypedDict

from PIL import Image
from pydantic import TypeAdapter
from qwen_vl_utils.vision_process import smart_resize

from datasets import Dataset, Features, Image as HFImage, List, Value

from app.formatters import format_window_info
from app.prompts import (
    AVAILABLE_ACTIONS_PROMPT,
    INITIAL_PLANNER_USER_TEMPLATE,
    PLANNER_SYSTEM_PROMPT,
)
from app.schema import Action


class TextBlock(TypedDict):
    """文本内容块。"""

    type: Literal["text"]
    text: str


class ImageBlock(TypedDict):
    """图片占位内容块。"""

    type: Literal["image"]
    text: None


ContentBlock = TextBlock | ImageBlock


class Message(TypedDict):
    """一条对话消息。"""

    role: str
    content: list[ContentBlock]


class VisionDataset(TypedDict):
    """视觉对话数据集格式：prompt 和 completion 均为消息列表。"""

    prompt: list[Message]
    completion: list[Message]
    images: list[Image.Image]


# 与推理端（app/config.py 的 AgentConfig）保持一致。
FACTOR = 28
MIN_PIXELS = 256 * 28 * 28
MAX_PIXELS = 1280 * 28 * 28

# 训练数据默认不带屏幕元素列表和窗口信息，与推理端默认配置一致。
DEFAULT_WINDOW_INFO = format_window_info(None)

_ACTION_ADAPTER = TypeAdapter(Action)

_COORD_PAIRS = (
    ("x", "y"),
    ("start_x", "start_y"),
    ("end_x", "end_y"),
)

CONTENT_FEATURE = List(
    {
        "type": Value("string"),
        "text": Value("string"),
    }
)

MESSAGE_FEATURE = {
    "role": Value("string"),
    "content": CONTENT_FEATURE,
}

DATASET_FEATURES = Features(
    {
        "prompt": List(MESSAGE_FEATURE),
        "completion": List(MESSAGE_FEATURE),
        "images": List(HFImage()),
        "goal_id": Value("string"),
        "source": Value("string"),
    }
)


def _text_content(text: str) -> list[dict]:
    """构造只包含一个文本块的 content 列表。"""
    return [{"type": "text", "text": text}]


def build_user_text(goal: str, image: Image.Image) -> str:
    """用新版 Planner 提示词渲染单步样本的用户消息。"""
    return INITIAL_PLANNER_USER_TEMPLATE.format(
        width=image.width,
        height=image.height,
        screen_elements_section="",
        window_info=DEFAULT_WINDOW_INFO,
        goal=str(goal),
        available_actions=AVAILABLE_ACTIONS_PROMPT,
    )


def build_prompt(goal: str, image: Image.Image) -> list[Message]:
    """构造 system + user 的 prompt 消息列表。"""
    return [
        {
            "role": "system",
            "content": _text_content(PLANNER_SYSTEM_PROMPT),
        },
        {
            "role": "user",
            "content": [
                {"type": "text", "text": build_user_text(goal, image)},
                {"type": "image", "text": None},
            ],
        },
    ]


def build_completion(
    action: dict,
    reasoning: str = "",
    expected_screen_state: str = "",
) -> list[Message]:
    """构造对齐 PlannerOutputSchema 的 assistant completion。"""
    completion_text = json.dumps(
        {
            "reasoning": reasoning,
            "action": action,
            "expected_screen_state": expected_screen_state,
        },
        ensure_ascii=False,
    )
    return [
        {
            "role": "assistant",
            "content": _text_content(completion_text),
        }
    ]


def resize_image_and_action(
    image: Image.Image, action: dict
) -> tuple[Image.Image, dict]:
    """按 Qwen 规则缩放图片，并把动作坐标同步缩放到新尺寸。"""
    if image.mode != "RGB":
        image = image.convert("RGB")

    orig_w, orig_h = image.size

    new_h, new_w = smart_resize(
        orig_h,
        orig_w,
        factor=FACTOR,
        min_pixels=MIN_PIXELS,
        max_pixels=MAX_PIXELS,
    )

    scale_x = new_w / orig_w
    scale_y = new_h / orig_h

    scaled_action = dict(action)

    for x_key, y_key in _COORD_PAIRS:
        if x_key not in scaled_action and y_key not in scaled_action:
            continue
        if x_key not in scaled_action or y_key not in scaled_action:
            raise ValueError(f"动作缺少成对坐标字段: {x_key}, {y_key}")

        x = float(scaled_action[x_key])
        y = float(scaled_action[y_key])

        if not (0 <= x < orig_w and 0 <= y < orig_h):
            raise ValueError("动作坐标超出原图范围")

        scaled_x = int(round(x * scale_x))
        scaled_y = int(round(y * scale_y))

        if not (0 <= scaled_x < new_w and 0 <= scaled_y < new_h):
            raise ValueError("动作坐标超出缩放后的图片范围")

        scaled_action[x_key] = scaled_x
        scaled_action[y_key] = scaled_y

    if (new_w, new_h) != (orig_w, orig_h):
        image = image.resize((new_w, new_h), Image.BICUBIC)

    return image, scaled_action


def build_sft_sample(
    *,
    goal: str,
    image: Image.Image,
    action: dict,
    goal_id: str,
    source: str,
    reasoning: str = "",
    expected_screen_state: str = "",
) -> dict:
    """把一条原始记录转换为统一的 SFT 样本。"""
    if not goal:
        raise ValueError("样本缺少任务目标")
    if not isinstance(action, dict) or not action.get("type"):
        raise ValueError("样本缺少有效动作")

    scaled_image, scaled_action = resize_image_and_action(image, action)

    # 缩放后坐标已取整，再校验动作结构与 PlannerOutputSchema 一致。
    _ACTION_ADAPTER.validate_python(scaled_action)

    return {
        "prompt": build_prompt(str(goal), scaled_image),
        "completion": build_completion(
            scaled_action,
            reasoning=reasoning,
            expected_screen_state=expected_screen_state,
        ),
        "images": [scaled_image],
        "goal_id": str(goal_id),
        "source": str(source),
    }


def save_dataset(samples: list[dict], save_path) -> Dataset:
    """把样本列表保存为 Hugging Face Dataset。"""
    dataset = Dataset.from_list(samples, features=DATASET_FEATURES)
    dataset.save_to_disk(str(save_path))
    return dataset
