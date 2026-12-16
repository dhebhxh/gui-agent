"""Agent 对外入口：编译 LangGraph 工作流并以流式方式运行任务。"""

import logging
import time
import uuid
from typing import Generator

from config import AgentConfig
from graph import build_graph

logger = logging.getLogger(__name__)


class GUIAgent:
    """桌面 GUI 智能体，负责初始化工作流并驱动任务执行。"""

    def __init__(self, agent_config: AgentConfig = None):
        self.agent_cfg = agent_config or AgentConfig()
        self.agent = build_graph(self.agent_cfg)
        logger.info(
            "Agent created | model=%s base_url=%s max_steps=%d",
            self.agent_cfg.model_name,
            self.agent_cfg.base_url,
            self.agent_cfg.max_steps,
        )

    def run_stream(
        self,
        goal: str,
        thread_id: str = None,
        stream_mode: str = "values",
    ) -> Generator[dict, None, None]:
        """流式执行任务，逐节点产出状态快照。

        thread_id 为 LangGraph 会话 ID，缺省时自动生成；
        stream_mode 为 LangGraph 的流模式，默认 values。
        """
        init_state = {
            "goal": goal,
            "window_info": None,
            "active_skills": [],
            "loaded_skill_names": [],
            "old_resized_screenshot": None,
            "old_elements": [],
            "orig_screenshot": None,
            "resized_screenshot": None,
            "resize_info": None,
            "elements": [],
            "messages": [],
            "history": [],
            "local_diff": None,
            "global_diff": None,
            "last_action_verdict": None,
            "verification_reason": None,
            "screen_state": None,
            "action": None,
            "plan_reasoning": None,
            "expected_screen_state": None,
            "step": 1,
            "finished": False,
        }

        run_config = {
            "configurable": {"thread_id": thread_id or str(uuid.uuid4())},
            "recursion_limit": self.agent_cfg.max_steps * 6 + 20,
        }

        logger.info(
            "run start | thread_id=%s goal=%r",
            thread_id,
            goal,
        )

        last_printed_step = 1
        loop_start = time.time()

        try:
            for event in self.agent.stream(
                init_state, config=run_config, stream_mode=stream_mode
            ):
                state = event
                step = state.get("step")

                if step != last_printed_step:
                    logger.info(
                        "loop done | step=%d loop_time=%.2fs",
                        last_printed_step,
                        time.time() - loop_start,
                    )

                    last_printed_step = step
                    loop_start = time.time()

                yield state
        except Exception:
            logger.exception("Agent 运行崩溃 | thread_id=%s goal=%r", thread_id, goal)
            raise
        finally:
            logger.info("Agent 运行结束 | thread_id=%s goal=%r", thread_id, goal)
