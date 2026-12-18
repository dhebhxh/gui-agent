"""数据集与训练产物的统一路径配置。

默认沿用 AutoDL 数据盘布局，也可以通过环境变量覆盖，无需修改代码：

- ``GUI_AGENT_DATA_ROOT``：数据盘根目录，默认 ``/root/autodl-tmp``；
- ``MIND2WEB_RAW_DIR`` / ``MIND2WEB_OUT_DIR``：Mind2Web 原始分片与清洗输出；
- ``SCREENAGENT_RAW_DIR`` / ``SCREENAGENT_OUT_DIR``：ScreenAgent 原始目录与清洗输出；
- ``WEBARENA_RAW_DIR`` / ``WEBARENA_OUT_DIR``：WebArena 原始分片与清洗输出；
- ``MODEL_PATH`` / ``TRAIN_OUTPUT_DIR``：训练基座模型与 LoRA 输出目录；
- ``REPORT_DIR``：训练报告输出目录（默认 ``data/report``）。
"""

from __future__ import annotations

import os
from pathlib import Path


def _path_from_env(name: str, default: str | Path) -> Path:
    """读取路径环境变量，未设置时使用默认值。"""
    return Path(os.environ.get(name, str(default))).expanduser()


# 数据盘根目录：默认与历史 AutoDL 环境保持一致。
DATA_ROOT = _path_from_env("GUI_AGENT_DATA_ROOT", "/root/autodl-tmp")

# ---- Mind2Web ----
MIND2WEB_RAW_DIR = _path_from_env(
    "MIND2WEB_RAW_DIR", DATA_ROOT / "mind2web_raw" / "data"
)
MIND2WEB_OUT_DIR = _path_from_env("MIND2WEB_OUT_DIR", DATA_ROOT / "mind2web_sft")

# ---- ScreenAgent ----
SCREENAGENT_RAW_DIR = _path_from_env(
    "SCREENAGENT_RAW_DIR", DATA_ROOT / "screenagent_raw"
)
SCREENAGENT_SPLIT = os.environ.get("SCREENAGENT_SPLIT", "train")
SCREENAGENT_OUT_DIR = _path_from_env(
    "SCREENAGENT_OUT_DIR", DATA_ROOT / "screenagent_sft"
)

# ---- WebArena ----
WEBARENA_RAW_DIR = _path_from_env("WEBARENA_RAW_DIR", DATA_ROOT / "webarena_raw")
WEBARENA_OUT_DIR = _path_from_env("WEBARENA_OUT_DIR", DATA_ROOT / "webarena_sft")

# 三个数据集清洗后的输出根目录，train.py 会依次加载其中的 part_* 子目录。
TRAIN_DATASET_DIRS = (
    MIND2WEB_OUT_DIR,
    SCREENAGENT_OUT_DIR,
    WEBARENA_OUT_DIR,
)

# ---- 训练与报告 ----
MODEL_PATH = _path_from_env(
    "MODEL_PATH", DATA_ROOT / "Qwen2.5-VL-7B-Instruct"
)
TRAIN_OUTPUT_DIR = _path_from_env(
    "TRAIN_OUTPUT_DIR", DATA_ROOT / "qwen25vl_sft"
)

LOCAL_DIR = Path(__file__).resolve().parent
REPORT_DIR = _path_from_env("REPORT_DIR", LOCAL_DIR / "report")
