"""简单演示入口：直接执行一个写死的任务目标。"""

from agent import GUIAgent


def main():
    """运行示例任务并打印最终的执行历史。"""
    agent = GUIAgent()

    goal = "Open the browser and search for today's weather"

    print(f"Starting task: {goal}\n")

    final = None
    for state in agent.run_stream(goal):
        final = state

    if final and final.get("finished"):
        print(f"\nDone. Total steps: {final.get('step')}")
        for i, h in enumerate(final.get("history", []), 1):
            print(f"  {i}. {h}")
    else:
        print("\nTask not completed.")


if __name__ == "__main__":
    main()
