# cleanup.py
"""清理上一次 Agent 运行留下的产物。

每次在 app 目录执行 ``python cli.py ...`` 之前调用：

- 删除 ``agent_run.log``（本次运行会重新生成，日志从空文件开始）；
- 删除 ``screenshot/`` **一级目录**下所有 ``.png`` 图片；
- 不递归、不进入 ``screenshot/`` 的子文件夹，子文件夹里的图片保持不动。

删除失败（例如文件被其他进程占用）只记录 warning 并跳过，不会中断本次运行。
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger("agent.cleanup")

DEFAULT_LOG_FILE = "agent_run.log"
DEFAULT_SCREENSHOT_DIR = "screenshot"
PNG_SUFFIX = ".png"


@dataclass
class CleanupResult:
    """一次清理的结果，便于 CLI 输出和测试断言。"""

    log_removed: bool = False
    log_error: Optional[str] = None
    screenshots_removed: list[str] = field(default_factory=list)
    screenshots_failed: dict[str, str] = field(default_factory=dict)
    screenshot_dir_missing: bool = False


def clean_previous_run(
    base_dir: Optional[str | os.PathLike] = None,
    log_file: str = DEFAULT_LOG_FILE,
    screenshot_dir: str = DEFAULT_SCREENSHOT_DIR,
) -> CleanupResult:
    """删除旧日志和 screenshot 一级目录下的 png。

    路径默认相对于当前工作目录，与 ``logging_config.setup_logging`` 和
    ``perception`` 写文件时使用的相对路径保持一致；因此请在 app 目录下运行
    ``python cli.py ...``。
    """
    base = os.path.abspath(
        os.fspath(base_dir) if base_dir is not None else os.getcwd()
    )
    result = CleanupResult()

    # 1. 旧日志文件
    log_path = os.path.join(base, log_file)
    try:
        os.remove(log_path)
    except FileNotFoundError:
        pass
    except OSError as exc:
        result.log_error = str(exc)
        logger.warning("清理旧日志失败 | path=%s error=%s", log_path, exc)
    else:
        result.log_removed = True

    # 2. screenshot 一级目录下的 png（不递归，子文件夹一律跳过）
    shot_dir = os.path.join(base, screenshot_dir)
    if not os.path.isdir(shot_dir):
        result.screenshot_dir_missing = True
        return result

    with os.scandir(shot_dir) as entries:
        for entry in entries:
            if not entry.name.lower().endswith(PNG_SUFFIX):
                continue
            # 只删普通文件：不跟随符号链接，子目录会被 is_file 排除
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
            except OSError as exc:
                result.screenshots_failed[entry.name] = str(exc)
                logger.warning("检查文件失败 | path=%s error=%s", entry.path, exc)
                continue

            try:
                os.remove(entry.path)
                result.screenshots_removed.append(entry.name)
            except OSError as exc:
                result.screenshots_failed[entry.name] = str(exc)
                logger.warning("清理截图失败 | path=%s error=%s", entry.path, exc)

    return result


def log_cleanup_summary(result: CleanupResult) -> None:
    """把清理结果写进本次运行新建的日志（同时输出到控制台）。"""
    if result.log_removed:
        log_state = "已删除"
    elif result.log_error:
        log_state = "删除失败"
    else:
        log_state = "不存在"

    logger.info(
        "已清理上一次运行产物 | 旧日志=%s | 删除截图=%d 张 | 删除失败=%d 张"
        "%s",
        log_state,
        len(result.screenshots_removed),
        len(result.screenshots_failed),
        " | screenshot 目录不存在" if result.screenshot_dir_missing else "",
    )
