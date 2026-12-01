
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, AIMessage

from state import AgentState
from config import AgentConfig
from schema import AgentOutputSchema, ActionType
from prompts import SYSTEM_PROMPT, PLANNER_USER_TEMPLATE, INITIAL_PLANNER_USER_TEMPLATE

import base64
import json
import logging
import time

logger = logging.getLogger(__name__)


def _dump_llm_input(llm_input) -> str:
    lines = []

    for message in llm_input:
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


def _format_elements(elements: list[dict]) -> str:
    if not elements:
        return "（当前屏幕未检测到可用元素）"

    lines = []
    for i, element in enumerate(elements, start=1):
        bbox = element.get("bbox")
        if not bbox or len(bbox) != 4:
            continue

        x1, y1, x2, y2 = bbox
        cx = round((x1 + x2) / 2)
        cy = round((y1 + y2) / 2)

        lines.append(f"{i}. {element.get('type', 'Unknown')} 中心点=({cx}, {cy})")

    return "\n".join(lines)

ACTION_DESCRIPTIONS = {
    "left_single_click": "左键单击",
    "right_single_click": "右键单击",
    "left_double_click": "左键双击",
    "left_click_drag": "左键拖拽",
    "type_text": "输入文本",
    "hot_key": "快捷键操作",
    "scroll": "滚动",
}

VERDICT_DESCRIPTIONS = {
    "success": "该动作产生了预期中的屏幕变化",
    "unexpected_change": "屏幕发生了变化，但与预期不符，可能出现了意外情况",
    "no_change": "屏幕几乎没有变化，该动作可能没有生效",
}


def format_action(action: dict) -> str:
    if not isinstance(action, dict):
        return "执行了一个未知动作"

    action_type = action.get("type", "unknown")
    desc = ACTION_DESCRIPTIONS.get(action_type, action_type)

    x = action.get("x")
    y = action.get("y")

    if x is not None and y is not None:
        return f"在坐标 ({x}, {y}) 执行了{desc}"

    return f"执行了{desc}"


def format_verdict(verdict) -> str:
    if hasattr(verdict, "value"):
        verdict = verdict.value
    return VERDICT_DESCRIPTIONS.get(verdict, f"评估结果为 {verdict}")


def format_history_entry(entry: dict) -> str:
    step = entry.get("step")

    if step == 0:
        screen_state = entry.get("screen_state")

        return (
            f"初始屏幕状态：{screen_state}"
        )
    else:
        action_text = format_action(entry.get("action"))
        screen_state = entry.get("screen_state") or "（未记录屏幕状态）"
        verdict_text = format_verdict(entry.get("action_verdict"))

        return (
            f"第 {step} 步｜执行的动作：{action_text}\n"
            f"执行完之后的屏幕状态：{screen_state}\n"
            f"评估结果：{verdict_text}"
        )

def _format_history(history: list[dict]) -> str:
    if not history:
        return "（尚无已完成的动作）"

    return "\n\n".join(format_history_entry(entry) for entry in history)


def build_planner_node(cfg: AgentConfig):

    # Initialize chat model
    llm = ChatOpenAI(
        model=cfg.model_name,
        base_url=cfg.base_url,
        api_key=cfg.api_key,
        temperature=cfg.temperature,
        max_tokens=cfg.max_tokens,
    )

    # Structured output
    llm_with_structure = llm.with_structured_output(AgentOutputSchema)

    def planner_node(state: AgentState) -> dict:

        logger.info(
            "node=planner step=%d",
            state.get("step")
        )

        start = time.time()

        # 1. Prepare previous action context
        resize_info = state.get("resize_info")
        width = resize_info.get("resized_width")
        height = resize_info.get("resized_height")

        screen_elements = _format_elements(state.get("elements"))

        goal = state.get("goal")
        history = state.get("history")
        formatted_history = _format_history(history)
        step = state.get("step")

        last_action = state.get("action")
        last_expected_screen_state = state.get("expected_screen_state")

        global_diff = state.get("global_diff")
        local_diff = state.get("local_diff")

        available_actions_prompt = "\t- left_single_click：左键单击，必须指定（x, y）坐标，按需传入修饰键。\n" \
            "\t- right_single_click：右键单击，必须指定（x, y）坐标，按需传入修饰键，用于呼出上下文菜单。\n" \
            "\t- left_double_click：左键双击，必须指定（x, y）坐标，按需传入修饰键，用于打开文件或桌面上的应用软件。\n" \
            "\t- left_click_drag：左键拖拽，必须指定起始坐标（start_x, start_y）和结束坐标（end_x, end_y），按需传入修饰键。\n" \
            "\t- type_text：在指定的（x，y）处输入文本，动作执行的时候会先用鼠标单击聚焦指定的坐标，然后输入指定的文本内容（text）。\n" \
            "\t- hot_key：按下并释放单个按键或组合快捷键，不需要坐标。key 为一个按键字符串或按键列表（如 \"enter\" 或 [\"ctrl\", \"shift\", \"esc\"]），动作会按给定顺序依次按下所有按键，再按相反顺序依次释放；适用于打开任务管理器、复制、粘贴、保存等快捷键操作。\n" \
            "\t- scroll：在指定的（x，y）处滚动，需要指定滚动方向（direction，如 up/down）和滚动量（amount）。\n" \
            "\t- finish：结束动作，无额外参数，用于表示最终目标已完成。"

        # 2. Build planner prompt
        if step == 1:
            user_text = INITIAL_PLANNER_USER_TEMPLATE.format(
                width=width,
                height=height,
                screen_elements=screen_elements,
                goal=goal,
                available_actions=available_actions_prompt,
            )
        else:
            user_text = PLANNER_USER_TEMPLATE.format(
                width=width,
                height=height,
                screen_elements=screen_elements,
                goal=goal,
                history=formatted_history,
                step=step,
                last_action=last_action,
                last_expected_screen_state=last_expected_screen_state,
                global_diff=global_diff,
                local_diff=local_diff,
                available_actions=available_actions_prompt,
            )

        # 3. Prepare screenshot
        user_image = state.get("resized_screenshot")

        if isinstance(user_image, bytes):
            b64_str = base64.b64encode(user_image).decode("utf-8")
        else:
            b64_str = user_image

        llm_input = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": user_text
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{b64_str}"
                        }
                    },
                ]
            },
        ]

        # 4. Log full LLM input
        logger.debug(
            "llm input | step=%d\n%s",
            state.get("step"),
            _dump_llm_input(llm_input)
        )

        # 5. Call LLM
        logger.info("llm call start")

        llm_start = time.time()

        llm_output: AgentOutputSchema = llm_with_structure.invoke(
            llm_input
        )

        logger.info(
            "llm call end | latency=%.2fs",
            time.time() - llm_start
        )

        # 6. Extract structured output
        screen_state = llm_output.screen_state
        last_action_verdict= llm_output.last_action_verdict
        action = llm_output.action.model_dump(exclude_none=True)
        expected_screen_state = llm_output.expected_screen_state


        history_entry = {
            "step": step - 1,
            "action": last_action,
            "action_verdict": last_action_verdict,
            "screen_state": screen_state,
        }
        history.append(history_entry)
        
        logger.info(
            "llm output | step=%d\n%s",
            state.get("step"),
            llm_output.model_dump_json(indent=2)
        )

        logger.info(
            "planner done | step=%d action=%s total_time=%.2fs",
            state.get("step"),
            action.get("type"),
            time.time() - start
        )

        # 7. Update agent state
        return {
            "action": action,
            "expected_screen_state": expected_screen_state,
            "history": history,
            "messages": [
                HumanMessage(content=user_text),
                AIMessage(content=last_action_verdict or ""),
                AIMessage(content=expected_screen_state or ""),
            ],
            "finished": (
                llm_output.action.type == ActionType.FINISH
            ),
            
        }

    return planner_node
