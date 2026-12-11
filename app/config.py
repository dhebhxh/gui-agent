import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

@dataclass
class AgentConfig:
    model_name: str = "Qwen2.5-VL-7B-Instruct"
    base_url: str = "http://127.0.0.1:8000/v1"
    api_key: str = "EMPTY"
    temperature: float = 0.1
    max_tokens: int = 2048

    max_steps: int = 10
    max_elements_in_prompt: int = 60

    # 是否把屏幕元素列表加入 Planner 提示词
    # 基准测试表明不加入元素列表效果更好，因此默认关闭；
    # 设置 ELEMENTS_IN_PROMPT_ENABLED=1 可以重新开启，用于对比实验。
    elements_in_prompt_enabled: bool = (
        os.getenv("ELEMENTS_IN_PROMPT_ENABLED", "0") == "1"
    )

    local_server_url: str = "http://127.0.0.1:8001/"

    # skills config
    # SKILLS_ENABLED=0 可以关闭技能注入，用于基线对比
    skills_enabled: bool = os.getenv("SKILLS_ENABLED", "1") == "1"
    skills_dir: str = "skills"
    skills_max_active: int = 1
    skills_max_chars: int = 1200
    skills_min_score: int = 3

    # image resize config
    factor: int = 28
    min_pixels: int = 256 * 28 * 28
    max_pixels: int = 1280 * 28 * 28
    resampling_algorithm: str = "None"
    save_annotated: bool = True
    screen_element_filter: str = "interactive"