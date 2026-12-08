"""Verifier 与 Planner 共用的 VLLM 输入构造工具。"""

import base64


def encode_image(image) -> str:
    """把 PNG bytes 编码成 base64 字符串；已经是 base64 字符串时原样返回。"""
    if isinstance(image, bytes):
        return base64.b64encode(image).decode("utf-8")
    return image


def image_block(image) -> dict:
    """构造 OpenAI 兼容的 image_url 内容块。"""
    return {
        "type": "image_url",
        "image_url": {
            "url": f"data:image/png;base64,{encode_image(image)}"
        },
    }


def dump_llm_input(messages) -> str:
    """把 LLM 输入整理成可读文本，避免把 base64 图片整体写进日志。"""
    lines = []

    for message in messages:
        role = message.get("role")
        content = message.get("content")

        lines.append("[role] " + str(role))

        if isinstance(content, str):
            lines.append("[content] " + content)

        elif isinstance(content, list):
            for block in content:
                block_type = block.get("type")

                if block_type == "text":
                    lines.append("[text] " + str(block.get("text")))

                elif block_type == "image_url":
                    image_url = block.get("image_url", {})
                    url = image_url.get("url", "")
                    lines.append("[image] <" + str(len(url)) + " chars>")

                else:
                    lines.append("[block] type=" + str(block_type))

        lines.append("")

    return "\n".join(lines)
