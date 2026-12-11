import logging
import time

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, AIMessage
from pydantic import ValidationError

from state import AgentState
from config import AgentConfig
from schema import PlannerOutputSchema, ActionType
from prompts import (
    PLANNER_SYSTEM_PROMPT,
    PLANNER_ELEMENTS_SYSTEM_HINT,
    PLANNER_USER_TEMPLATE,
    INITIAL_PLANNER_USER_TEMPLATE,
    AVAILABLE_ACTIONS_PROMPT,
)
from formatters import (
    format_action,
    format_elements_section,
    format_history,
    format_skills,
    format_verdict,
    format_window_info,
)
from llm_utils import image_block, dump_llm_input

logger = logging.getLogger(__name__)

# 结构化输出校验失败时的最大尝试次数（含首次调用）。
MAX_LLM_OUTPUT_ATTEMPTS = 3


def _format_validation_error(exc: ValidationError) -> str:
    """把 Pydantic 校验错误压成一行，便于写日志和回喂给模型。"""
    errors = exc.errors()
    if not errors:
        return str(exc).splitlines()[0]
    err = errors[0]
    loc = ".".join(str(part) for part in err.get("loc", ()))
    return f"{loc}: {err.get('msg')}"


def _invoke_planner_llm(llm_with_structure, llm_input, step):
    """调用结构化输出模型，输出未通过 Schema 校验时重试。

    模型偶尔会把非法取值写进动作（例如 modifiers=['right']），
    Pydantic 校验会抛 ValidationError。这里把错误信息回喂给模型重试，
    避免一次偶发输出直接让 Planner 崩溃。
    """
    last_error = None

    for attempt in range(1, MAX_LLM_OUTPUT_ATTEMPTS + 1):
        try:
            output = llm_with_structure.invoke(llm_input)
        except ValidationError as exc:
            last_error = exc
            reason = _format_validation_error(exc)
            logger.warning(
                "planner llm output invalid | step=%d attempt=%d/%d error=%s",
                step,
                attempt,
                MAX_LLM_OUTPUT_ATTEMPTS,
                reason,
            )
            if attempt == MAX_LLM_OUTPUT_ATTEMPTS:
                break
            llm_input = llm_input + [
                {
                    "role": "user",
                    "content": (
                        f"上一次输出未通过动作格式校验，错误信息：{reason}。"
                        "请重新输出，严格使用给定的动作类型和字段；"
                        "modifiers 只能取 ctrl/alt/shift/win/cmd/command/option，"
                        "不要包含鼠标按键 right/left/middle。"
                    ),
                }
            ]
        else:
            if attempt > 1:
                logger.info(
                    "planner llm output recovered | step=%d attempt=%d",
                    step,
                    attempt,
                )
            return output

    raise last_error


def _format_verification(verdict, reason, screen_state) -> dict:
    """把 Verifier 的输出整理成 Planner 提示词中的展示文本。"""
    if verdict:
        verdict_text = f"{verdict}（{format_verdict(verdict)}）"
    else:
        verdict_text = "未提供验证结果（请以当前屏幕为准重新规划）"

    return {
        "verification_verdict": verdict_text,
        "verification_reason": reason or "（Verifier 未提供判断依据）",
        "verifier_screen_state": screen_state or "（Verifier 未提供当前屏幕状态）",
    }


def build_planner_node(cfg: AgentConfig):

    llm = ChatOpenAI(
        model=cfg.model_name,
        base_url=cfg.base_url,
        api_key=cfg.api_key,
        temperature=cfg.temperature,
        max_tokens=cfg.max_tokens,
    )
    llm_with_structure = llm.with_structured_output(PlannerOutputSchema)

    def planner_node(state: AgentState) -> dict:

        step = state.get("step") or 1

        logger.info("node=planner step=%d", step)

        start = time.time()

        # 1. 读取 Verifier 的验证结论。Planner 不再自行验证上一步动作。
        last_action = state.get("action")
        last_expected_screen_state = state.get("expected_screen_state")
        verification = _format_verification(
            state.get("last_action_verdict"),
            state.get("verification_reason"),
            state.get("screen_state"),
        )

        logger.info(
            "planner input | step=%d verdict=%s last_action=%s history_size=%d elements_in_prompt=%s",
            step,
            state.get("last_action_verdict"),
            (last_action or {}).get("type"),
            len(state.get("history") or []),
            cfg.elements_in_prompt_enabled,
        )

        # 2. 准备当前屏幕信息。
        resize_info = state.get("resize_info") or {}
        width = resize_info.get("resized_width")
        height = resize_info.get("resized_height")

        # 元素列表按配置决定是否加入提示词，默认关闭。
        screen_elements_section = format_elements_section(
            state.get("elements") or [],
            max_elements=cfg.max_elements_in_prompt,
            enabled=cfg.elements_in_prompt_enabled,
        )

        goal = state.get("goal")
        formatted_history = format_history(state.get("history") or [])

        # 3. 注入技能与前台窗口信息。
        #    技能放在 system prompt 中，明确其优先级高于模型先验知识；
        #    窗口信息放到 user 文本里，靠近当前截图，方便模型判断所处应用。
        skill_block = format_skills(
            state.get("active_skills") or [],
            max_chars=cfg.skills_max_chars,
        )
        system_prompt = PLANNER_SYSTEM_PROMPT
        if cfg.elements_in_prompt_enabled:
            system_prompt = system_prompt + "\n\n" + PLANNER_ELEMENTS_SYSTEM_HINT
        if skill_block:
            system_prompt = system_prompt + "\n\n" + skill_block

        window_info = format_window_info(state.get("window_info"))

        logger.info(
            "planner skills | step=%d active=%s chars=%d",
            step,
            [skill.get("name") for skill in (state.get("active_skills") or [])],
            len(skill_block),
        )

        # 4. 构造 Planner 提示词。
        #    第一次循环没有验证结果，使用初始规划模板；
        #    其余步骤都把 Verifier 的结论作为既定事实交给 Planner。
        if step <= 1:
            user_text = INITIAL_PLANNER_USER_TEMPLATE.format(
                width=width,
                height=height,
                screen_elements_section=screen_elements_section,
                goal=goal,
                window_info=window_info,
                available_actions=AVAILABLE_ACTIONS_PROMPT,
            )
        else:
            user_text = PLANNER_USER_TEMPLATE.format(
                width=width,
                height=height,
                screen_elements_section=screen_elements_section,
                goal=goal,
                window_info=window_info,
                last_action=format_action(last_action),
                last_expected_screen_state=(
                    last_expected_screen_state or "（未记录上一步预期屏幕状态）"
                ),
                verification_verdict=verification["verification_verdict"],
                verification_reason=verification["verification_reason"],
                verifier_screen_state=verification["verifier_screen_state"],
                step=step,
                history=formatted_history,
                available_actions=AVAILABLE_ACTIONS_PROMPT,
            )

        user_image = state.get("resized_screenshot")

        llm_input = [
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": user_text,
                    },
                    image_block(user_image),
                ],
            },
        ]

        logger.debug(
            "planner llm input | step=%d\n%s",
            step,
            dump_llm_input(llm_input),
        )

        # 5. 独立调用 VLLM，只做动作规划。
        logger.info("planner llm call start | step=%d", step)

        llm_start = time.time()
        llm_output: PlannerOutputSchema = _invoke_planner_llm(
            llm_with_structure, llm_input, step
        )
        logger.info(
            "planner llm call end | step=%d latency=%.2fs",
            step,
            time.time() - llm_start,
        )

        logger.info(
            "planner llm output | step=%d\n%s",
            step,
            llm_output.model_dump_json(indent=2),
        )

        # 6. 提取结构化输出。
        #    动作统一序列化成 JSON 字典（type 为字符串），
        #    与 Executor 的 action["type"] / 坐标字段格式保持一致。
        action = llm_output.action.model_dump(mode="json", exclude_none=True)
        plan_reasoning = llm_output.reasoning
        expected_screen_state = llm_output.expected_screen_state
        finished = llm_output.action.type == ActionType.FINISH

        logger.info(
            "planner done | step=%d action=%s finished=%s total_time=%.2fs",
            step,
            action.get("type"),
            finished,
            time.time() - start,
        )

        # 7. 更新状态。history 由 Verifier 写入，Planner 不再修改。
        return {
            "action": action,
            "plan_reasoning": plan_reasoning,
            "expected_screen_state": expected_screen_state,
            "messages": [
                HumanMessage(content=user_text),
                AIMessage(content=plan_reasoning or ""),
            ],
            "finished": finished,
        }

    return planner_node
