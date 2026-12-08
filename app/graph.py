from state import AgentState
from langgraph.graph import StateGraph, END
from perception import build_perception_node
from planner import build_planner_node
from executor import build_executor_node
from verifier import build_verifier_node

def build_graph(cfg):
    """
    Agent 主循环（每个 step 包含一次 Verifier VLLM 调用和一次 Planner VLLM 调用）：

        Perception -> Verifier -> Planner -> Executor -> Perception -> ...

    - Perception：截图、缩放、元素检测，并把上一帧保存到 old_* 字段；
    - Verifier：对比动作执行前后的屏幕，独立调用 VLLM 判断上一步动作是否达到预期；
      第一次循环没有上一步动作，由 Verifier 内部走边界分支，不调用 VLLM；
    - Planner：读取 Verifier 的结论和当前屏幕，独立调用 VLLM 规划下一步动作；
    - Executor：执行 Planner 给出的动作，step + 1 后回到 Perception。
    """

    g = StateGraph(AgentState)

    g.add_node("perception", build_perception_node(cfg))
    g.add_node("verifier", build_verifier_node(cfg))
    g.add_node("planner",    build_planner_node(cfg))
    g.add_node("executor",   build_executor_node(cfg))

    g.set_entry_point("perception")

    g.add_edge("perception", "verifier")
    g.add_edge("verifier", "planner")
    g.add_edge("executor", "perception")

    def should_continue(state: AgentState) -> str:
        if state.get("finished"):
            return "end"
        if state.get("step") >= cfg.max_steps:
            return "end"
        
        return "continue"

    g.add_conditional_edges(
        "planner",
        should_continue,
        {"continue": "executor", "end": END},
    )

    return g.compile()