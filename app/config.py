"""Agent 运行配置，集中管理模型、步数、技能库和截图缩放参数。"""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass
class AgentConfig:
    """Agent 运行时配置；字段默认值对应本项目的推荐运行方式。

    可通过环境变量调整的选项：
    - ELEMENTS_IN_PROMPT_ENABLED=1：把屏幕元素列表加入 Planner 提示词；
    - SKILLS_ENABLED=0：关闭技能注入，用于基线对比。
    """

    model_name: str = "Qwen2.5-VL-7B-Instruct"
    base_url: str = "http://127.0.0.1:8000/v1"
    api_key: str = "EMPTY"
    temperature: float = 0.1
    max_tokens: int = 2048

    max_steps: int = 10
    max_elements_in_prompt: int = 60

    elements_in_prompt_enabled: bool = (
        os.getenv("ELEMENTS_IN_PROMPT_ENABLED", "0") == "1"
    )

    local_server_url: str = "http://127.0.0.1:8001/"

    skills_enabled: bool = os.getenv("SKILLS_ENABLED", "1") == "1"
    skills_dir: str = "skills"
    skills_max_active: int = 1
    skills_max_chars: int = 1200
    skills_min_score: int = 3

    factor: int = 28
    min_pixels: int = 256 * 28 * 28
    max_pixels: int = 1280 * 28 * 28
    resampling_algorithm: str = "None"
    save_annotated: bool = True
    screen_element_filter: str = "interactive"
