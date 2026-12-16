"""日志初始化：同时输出到控制台和本次运行的日志文件。"""

import logging
import os
import sys

_CONFIGURED = False

ALLOWED_PREFIXES = ("agent", "perception", "planner", "executor", "verifier")
"""只把业务模块的日志写入文件，避免第三方库刷屏。"""


class OnlyMyLogsFilter(logging.Filter):
    """仅允许项目业务模块的日志通过，供文件 handler 使用。"""

    def filter(self, record: logging.LogRecord) -> bool:
        return record.name.startswith(ALLOWED_PREFIXES)


def setup_logging(level: str = "INFO", log_file: str = None):
    """初始化根 logger；同一进程内重复调用只生效一次。"""
    global _CONFIGURED
    global _CONFIGURED
    if _CONFIGURED:
        return
    _CONFIGURED = True

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(getattr(logging, level.upper()))
    console.setFormatter(fmt)
    root.addHandler(console)

    if log_file:
        log_dir = os.path.dirname(os.path.abspath(log_file))
        os.makedirs(log_dir, exist_ok=True)
        fileh = logging.FileHandler(log_file, encoding="utf-8")
        fileh.setLevel(logging.DEBUG)
        fileh.setFormatter(fmt)
        fileh.addFilter(OnlyMyLogsFilter())
        root.addHandler(fileh)
