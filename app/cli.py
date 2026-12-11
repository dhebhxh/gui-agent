# cli.py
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
    # 先清理上一次的日志和截图，再配置日志，保证本次日志从空文件开始
    cleanup_result = clean_previous_run() if clean else None

    # 配置日志
    setup_logging("INFO", "agent_run.log")

    if cleanup_result is not None:
        log_cleanup_summary(cleanup_result)

    # 初始化 Agent
    agent = GUIAgent()

    # 跑 Agent 的流式输出
    for _ in agent.run_stream(goal):
        pass


if __name__ == "__main__":
    app()
