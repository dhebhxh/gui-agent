import logging
import time

from langchain_openai import ChatOpenAI

from state import AgentState
from config import AgentConfig
from schema import VerifierOutputSchema, FIRST_STEP_VERDICT
from prompts import VERIFIER_SYSTEM_PROMPT, VERIFIER_USER_TEMPLATE
from action_verifier import ActionVerifier
from formatters import format_action, format_diff
from llm_utils import image_block, dump_llm_input

logger = logging.getLogger(__name__)


def _boundary_result(verdict, reason):
    """边界条件下不调用 VLLM，直接给出 Verifier 的输出。"""
    return {
        "last_action_verdict": verdict,
        "verification_reason": reason,
        "screen_state": None,
        "local_diff": None,
        "global_diff": None,
    }


def build_verifier_node(cfg: AgentConfig):

    llm = ChatOpenAI(
        model=cfg.model_name,
        base_url=cfg.base_url,
        api_key=cfg.api_key,
        temperature=cfg.temperature,
        max_tokens=cfg.max_tokens,
    )
    llm_with_structure = llm.with_structured_output(VerifierOutputSchema)

    action_verifier = ActionVerifier()

    def verifier_node(state: AgentState) -> dict:

        step = state.get("step") or 1

        logger.info("node=verifier step=%d", step)

        start = time.time()

        last_action = state.get("action")
        expected_screen_state = state.get("expected_screen_state")
        old_screenshot = state.get("old_resized_screenshot")
        new_screenshot = state.get("resized_screenshot")

        # 边界条件 1：第一次循环，还没有执行过任何动作，没有可验证对象。
        # 直接跳过 VLLM 调用，由 Planner 走首次规划提示词。
        if step <= 1:
            reason = (
                "第一次循环：尚未执行任何动作，没有上一步动作可供验证，"
                "跳过 Verifier 的 VLLM 调用。"
            )
            logger.info(
                "verifier boundary | step=%d reason=first_step action=none",
                step,
            )
            logger.info(
                "verifier done | step=%d verdict=%s llm_call=skipped total_time=%.2fs",
                step,
                FIRST_STEP_VERDICT,
                time.time() - start,
            )
            return _boundary_result(FIRST_STEP_VERDICT, reason)

        # 边界条件 2：缺少上一步动作或动作执行前后的截图，无法进行前后对比。
        if not last_action or not old_screenshot or not new_screenshot:
            reason = (
                "缺少上一步动作或动作执行前后的截图，无法进行前后对比，"
                "跳过 Verifier 的 VLLM 调用。"
            )
            logger.warning(
                "verifier boundary | step=%d reason=missing_context "
                "has_action=%s has_old_screenshot=%s has_new_screenshot=%s",
                step,
                bool(last_action),
                bool(old_screenshot),
                bool(new_screenshot),
            )
            logger.info(
                "verifier done | step=%d verdict=none llm_call=skipped total_time=%.2fs",
                step,
                time.time() - start,
            )
            return _boundary_result(None, reason)

        # 1. 用 OpenCV 计算动作执行前后的全局/局部差分，作为 VLLM 的辅助证据。
        diff_start = time.time()
        diff_result = action_verifier.verify(
            old_screenshot=old_screenshot,
            new_screenshot=new_screenshot,
            elements=state.get("elements") or [],
            last_action=last_action,
        )
        local_diff = diff_result["local"]
        global_diff = diff_result["global"]

        logger.info(
            "verifier diff | step=%d local=%s global=%s latency=%.3fs",
            step,
            local_diff,
            global_diff,
            time.time() - diff_start,
        )

        # 2. 构造 Verifier 提示词：同时输入动作执行前后两张截图。
        resize_info = state.get("resize_info") or {}
        width = resize_info.get("resized_width")
        height = resize_info.get("resized_height")

        user_text = VERIFIER_USER_TEMPLATE.format(
            width=width,
            height=height,
            goal=state.get("goal"),
            last_action=format_action(last_action),
            last_expected_screen_state=(
                expected_screen_state or "（未记录上一步预期屏幕状态）"
            ),
            global_diff=format_diff(global_diff),
            local_diff=format_diff(local_diff),
        )

        llm_input = [
            {
                "role": "system",
                "content": VERIFIER_SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": user_text,
                    },
                    image_block(old_screenshot),
                    image_block(new_screenshot),
                ],
            },
        ]

        logger.debug(
            "verifier llm input | step=%d\n%s",
            step,
            dump_llm_input(llm_input),
        )

        # 3. 独立调用 VLLM，只做动作验证。
        logger.info(
            "verifier llm call start | step=%d last_action=%s",
            step,
            last_action.get("type"),
        )

        llm_start = time.time()
        llm_output: VerifierOutputSchema = llm_with_structure.invoke(llm_input)
        logger.info(
            "verifier llm call end | step=%d latency=%.2fs",
            step,
            time.time() - llm_start,
        )

        logger.info(
            "verifier llm output | step=%d\n%s",
            step,
            llm_output.model_dump_json(indent=2),
        )

        # 4. 提取结构化输出。
        verdict = llm_output.last_action_verdict.value
        verification_reason = llm_output.verification_reason
        screen_state = llm_output.screen_state

        # 5. 历史由 Verifier 写入：一条历史记录代表一个动作的完整执行结果。
        history = list(state.get("history") or [])
        history.append({
            "step": step - 1,
            "action": last_action,
            "action_verdict": verdict,
            "verification_reason": verification_reason,
            "screen_state": screen_state,
        })

        logger.info(
            "verifier done | step=%d verdict=%s history_size=%d total_time=%.2fs",
            step,
            verdict,
            len(history),
            time.time() - start,
        )

        return {
            "last_action_verdict": verdict,
            "verification_reason": verification_reason,
            "screen_state": screen_state,
            "local_diff": local_diff,
            "global_diff": global_diff,
            "history": history,
        }

    return verifier_node
