"""数据集清洗脚本共用的消息和视觉数据结构。"""

from typing import TypedDict, Literal
from PIL import Image


class TextBlock(TypedDict):
    """文本内容块。"""

    type: Literal["text"]
    text: str


class ImageBlock(TypedDict):
    """图片占位内容块。"""

    type: Literal["image"]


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
