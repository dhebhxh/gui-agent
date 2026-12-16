"""命令行入口：清理上次运行产物后启动一次 GUI 任务。"""

import logging

import typer

from agent import GUIAgent
from cleanup import clean_previous_run, log_cleanup_summary
from logging_config import setup_logging

app = typer.Typer()

logger = logging.getLogger(__name__)


@app.command()
def run(
    goal: str,
    clean: bool = typer.Option(
        True,
        "--clean/--no-clean",
        help="启动前清理上一次运行留下的 agent_run.log 和 screenshot 一级目录下的 png（默认开启）",
    ),
):
    """执行一条自然语言任务，例如：``python cli.py "打开浏览器"``。"""

    cleanup_result = clean_previous_run() if clean else None

    setup_logging("INFO", "agent_run.log")

    if cleanup_result is not None:
        log_cleanup_summary(cleanup_result)

    agent = GUIAgent()

    for _ in agent.run_stream(goal):
        pass


if __name__ == "__main__":
    app()
