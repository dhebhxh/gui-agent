"""Verifier 与 Planner 提示词共用的格式化函数。"""

from typing import Optional


ACTION_DESCRIPTIONS = {
    "left_single_click": "左键单击",
    "right_single_click": "右键单击",
    "left_double_click": "左键双击",
    "left_click_drag": "左键拖拽",
    "type_text": "输入文本",
    "hot_key": "快捷键操作",
    "scroll": "滚动",
    "finish": "结束任务",
}

VERDICT_DESCRIPTIONS = {
    "success": "该动作产生了预期中的屏幕变化",
    "unexpected_change": "屏幕发生了变化，但与预期不符，可能出现了意外情况",
    "no_change": "屏幕几乎没有变化，该动作可能没有生效",
    "first_step": "这是任务的第一个步骤，尚未执行任何动作",
}


def format_action(action: dict) -> str:
    if not isinstance(action, dict):
        return "（无上一步动作）"

    action_type = action.get("type") or "unknown"
    if hasattr(action_type, "value"):
        action_type = action_type.value

    desc = ACTION_DESCRIPTIONS.get(action_type, action_type)

    if action_type == "type_text":
        text = action.get("text")
        if text is not None:
            return (
                f"在坐标 ({action.get('x')}, {action.get('y')}) {desc}：{text!r}"
            )

    elif action_type == "hot_key":
        key = action.get("key")
        if key is not None:
            return f"{desc}：{key!r}"

    elif action_type == "scroll":
        direction = action.get("direction")
        amount = action.get("amount")
        return (
            f"在坐标 ({action.get('x')}, {action.get('y')}) {desc}"
            f" 方向={direction} 滚动量={amount}"
        )

    start_x = action.get("start_x")
    start_y = action.get("start_y")
    if start_x is not None and start_y is not None:
        return (
            f"从坐标 ({start_x}, {start_y}) 拖拽到 ("
            f"{action.get('end_x')}, {action.get('end_y')})"
        )

    x = action.get("x")
    y = action.get("y")
    if x is not None and y is not None:
        return f"在坐标 ({x}, {y}) 执行了{desc}"

    return f"执行了{desc}"


def format_verdict(verdict) -> str:
    if hasattr(verdict, "value"):
        verdict = verdict.value
    if not verdict:
        return "未提供验证结果"
    return VERDICT_DESCRIPTIONS.get(str(verdict), f"评估结果为 {verdict}")


def format_diff(diff: Optional[dict]) -> str:
    """把 ActionVerifier 计算的差分字典格式化成提示词/日志文本。"""
    if not diff:
        return "无数据（动作不包含坐标，或截图缺失）"

    changed_ratio = diff.get("changed_ratio")
    mean_diff = diff.get("mean_diff")

    if changed_ratio is None or mean_diff is None:
        return "无数据（动作不包含坐标，或截图缺失）"

    return (
        f"变化像素占比={changed_ratio:.4f}，"
        f"平均像素差={mean_diff:.2f}"
    )


def format_window_info(window: Optional[dict]) -> str:
    """把前台窗口信息格式化成 Planner 可读的一行文本。"""
    if not isinstance(window, dict) or not window.get("title"):
        return "未知（以截图为准）"

    title = str(window.get("title")).strip()
    if len(title) > 120:
        title = title[:117] + "..."

    os_name = str(window.get("os") or "").strip()
    if os_name:
        return f"{title}（{os_name}）"
    return title


_SKILL_HEADER = (
    "<skills>\n"
    "以下是与当前任务相关的技能说明，来自项目技能库。\n"
    "技能优先于你的先验知识；当技能与你的记忆冲突时，以技能为准。\n"
    "如果当前屏幕与技能描述不一致，以当前屏幕为准。\n"
)

_SKILL_FOOTER = (
    "\n</skills>\n"
    "如果本步动作参考了技能，请在 reasoning 开头写 [skill: 技能名]。"
)

_SKILL_TRUNCATION = "\n……（技能正文已截断，请按已给部分执行）\n"


def format_skills(skills: list[dict], max_chars: int = 1200) -> str:
    """把 active_skills 渲染成注入 Planner 的 <skills> 块。

    max_chars 控制整个块的字符数上限，避免技能正文挤占截图和历史的上下文。
    """
    if not skills or max_chars <= 0:
        return ""

    fixed = len(_SKILL_HEADER) + len(_SKILL_FOOTER)
    if fixed >= max_chars:
        return ""

    parts: list[str] = []
    used = fixed

    for skill in skills:
        if not isinstance(skill, dict):
            continue

        name = skill.get("name") or "unknown"
        version = skill.get("version", 1)
        body = str(skill.get("body") or "").strip()
        if not body:
            continue

        block = f"\n## 技能：{name}（v{version}）\n{body}\n"

        if used + len(block) > max_chars:
            remain = max_chars - used - len(_SKILL_TRUNCATION)
            if remain < 200 and parts:
                break
            if remain <= 0:
                break
            block = block[:remain].rstrip() + _SKILL_TRUNCATION

        parts.append(block)
        used += len(block)

    if not parts:
        return ""

    return _SKILL_HEADER + "".join(parts) + _SKILL_FOOTER


def format_elements(elements: list[dict], max_elements: Optional[int] = None) -> str:
    if not elements:
        return "（当前屏幕未检测到可用元素）"

    lines = []
    for i, element in enumerate(elements, start=1):
        if max_elements is not None and i > max_elements:
            lines.append(
                f"……（其余 {len(elements) - max_elements} 个元素已省略）"
            )
            break

        bbox = element.get("bbox")
        if not bbox or len(bbox) != 4:
            continue

        x1, y1, x2, y2 = bbox
        cx = round((x1 + x2) / 2)
        cy = round((y1 + y2) / 2)

        lines.append(
            f"{i}. {element.get('type', 'Unknown')} 中心点=({cx}, {cy})"
        )

    return "\n".join(lines)


_ELEMENTS_SECTION_TEMPLATE = "\n当前屏幕提取出的元素包括:\n{screen_elements}\n"


def format_elements_section(
    elements: list[dict],
    max_elements: Optional[int] = None,
    enabled: bool = False,
) -> str:
    """按开关渲染 Planner 提示词中的屏幕元素区块。

    enabled=False（默认）时返回空字符串，提示词中不会出现元素列表。
    """
    if not enabled:
        return ""
    return _ELEMENTS_SECTION_TEMPLATE.format(
        screen_elements=format_elements(elements, max_elements=max_elements)
    )


def format_history_entry(entry: dict) -> str:
    step = entry.get("step")

    if step == 0:
        screen_state = entry.get("screen_state") or "（未记录屏幕状态）"
        return f"初始屏幕状态：{screen_state}"

    action_text = format_action(entry.get("action"))
    screen_state = entry.get("screen_state") or "（未记录屏幕状态）"
    verdict_text = format_verdict(entry.get("action_verdict"))
    reason = entry.get("verification_reason")

    lines = [
        f"第 {step} 步｜执行的动作：{action_text}",
        f"执行完之后的屏幕状态：{screen_state}",
        f"验证结论：{verdict_text}",
    ]

    if reason:
        lines.append(f"验证依据：{reason}")

    return "\n".join(lines)


def format_history(history: list[dict]) -> str:
    if not history:
        return "（尚无已完成并验证的动作）"

    return "\n\n".join(format_history_entry(entry) for entry in history)
