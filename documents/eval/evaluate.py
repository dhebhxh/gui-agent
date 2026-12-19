"""汇总 app/logs 中 20 个任务的执行日志，生成评测表格与可视化图。

用法（在仓库根目录）：
    python documents/eval/evaluate.py
"""

from __future__ import annotations

import csv
import re
import statistics
from collections import Counter
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = ROOT / "app" / "logs"
OUT_DIR = ROOT / "documents" / "images"
CSV_PATH = ROOT / "documents" / "eval" / "task_results.csv"

plt.rcParams.update(
    {
        "font.family": "Microsoft YaHei",
        "axes.unicode_minus": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "axes.edgecolor": "#d9dee5",
        "axes.labelcolor": "#30343b",
        "text.color": "#30343b",
        "xtick.color": "#5b6472",
        "ytick.color": "#5b6472",
        "axes.titleweight": "bold",
        "axes.titlesize": 14,
        "axes.labelsize": 11,
    }
)

# 任务元数据：编号、日志文件名、展示名、类别。类别用于本章的分布统计。
TASKS = [
    (1, "浏览器搜索", "浏览器搜索", "浏览器/网页"),
    (2, "删除unity项目", "删除 Unity 项目", "桌面/系统"),
    (3, "关闭开机自启动", "关闭 Calendar 开机自启动", "桌面/系统"),
    (4, "恢复回收站文件", "从回收站恢复文件", "桌面/系统"),
    (5, "计算表格总和", "Excel 计算表格总和", "Office"),
    (6, "设置幻灯片背景", "PPT 统一背景", "Office"),
    (7, "设置单元格格式", "Excel 设置货币格式", "Office"),
    (8, "图片裁剪", "图片裁剪为身份证比例", "桌面/系统"),
    (9, "下载文件", "下载并打开网页文件", "浏览器/网页"),
    (10, "删除浏览数据", "删除最近一小时浏览数据", "浏览器/网页"),
    (11, "搜索两地间路程", "查询两地驾车路线", "浏览器/网页"),
    (12, "勾选网页复选框", "勾选网页全部复选框", "浏览器/网页"),
    (13, "选择网页下拉菜单选项", "选择网页下拉菜单", "浏览器/网页"),
    (14, "将当前网页添加到收藏夹", "将网页加入收藏夹", "浏览器/网页"),
    (15, "将当前网页保存为PDF版本", "将网页保存为 PDF", "浏览器/网页"),
    (16, "翻译英文网页为中文", "翻译英文网页", "浏览器/网页"),
    (17, "在聊天框中输入你好并发送", "聊天框输入并发送消息", "浏览器/网页"),
    (18, "填写网页表单", "填写披萨订购表单", "浏览器/网页"),
    (19, "购物网站", "购物网站加入购物车", "浏览器/网页"),
    (20, "查询城市年度统计数据", "查询城市年度统计数据", "浏览器/网页"),
]

# 人工终态核验结果。只有 P12 未达成“所有复选框均已勾选”的目标。
FAILED = {"勾选网页复选框"}
FAILURE_NOTES = {
    "勾选网页复选框": "只勾选了 checkbox1，Planner 提前输出 finish，终态仍有复选框未选中。",
}

ACTION_ORDER = [
    "left_single_click",
    "type_text",
    "scroll",
    "left_double_click",
    "hot_key",
    "right_single_click",
    "left_click_drag",
    "finish",
]
ACTION_CN = {
    "left_single_click": "左键单击",
    "right_single_click": "右键单击",
    "left_double_click": "左键双击",
    "left_click_drag": "左键拖拽",
    "type_text": "文本输入",
    "hot_key": "快捷键",
    "scroll": "滚动",
    "finish": "结束任务",
}
VERDICT_ORDER = ["success", "no_change", "unexpected_change", "first_step"]
VERDICT_CN = {
    "success": "success",
    "no_change": "no_change",
    "unexpected_change": "unexpected_change",
    "first_step": "first_step",
}
COLORS = {
    "success": "#2f7d6d",
    "fail": "#c0504d",
    "primary": "#3b6ea5",
    "accent": "#d98c3f",
    "muted": "#8a94a6",
    "grid": "#e8ecf1",
    "first": "#9aa7b8",
}


def parse_log(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    goal_match = re.search(r"run start \| thread_id=None goal='(.*?)'", text)
    start_match = re.search(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d).*run start", text, re.M)
    end_match = re.search(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d).*Agent 运行结束", text, re.M)
    steps = re.findall(
        r"planner done \| step=(\d+) action=([A-Za-z_]+) finished=(\w+)", text
    )
    verdicts = re.findall(r"verifier done \| step=(\d+) verdict=(\w+)", text)

    start = datetime.strptime(start_match.group(1), "%Y-%m-%d %H:%M:%S")
    end = datetime.strptime(end_match.group(1), "%Y-%m-%d %H:%M:%S")
    return {
        "goal": goal_match.group(1) if goal_match else "",
        "start": start,
        "end": end,
        "duration_s": (end - start).total_seconds(),
        "steps": len(steps),
        "executed_steps": sum(1 for _, action, _ in steps if action != "finish"),
        "finished": any(finished == "True" for _, _, finished in steps),
        "actions": [action for _, action, _ in steps],
        "verdicts": [verdict for _, verdict in verdicts],
        "log": path.name,
    }


def build_rows() -> list[dict]:
    rows = []
    for number, stem, name, category in TASKS:
        data = parse_log(LOG_DIR / f"{stem}.log.txt")
        success = stem not in FAILED
        rows.append(
            {
                "id": number,
                "name": name,
                "category": category,
                "goal": data["goal"],
                "success": success,
                "steps": data["steps"],
                "executed_steps": data["executed_steps"],
                "duration_s": data["duration_s"],
                "finished": data["finished"],
                "actions": data["actions"],
                "verdicts": data["verdicts"],
                "log": data["log"],
                "note": FAILURE_NOTES.get(stem, ""),
            }
        )
    return rows


def write_csv(rows: list[dict]) -> None:
    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "id",
                "task",
                "category",
                "goal",
                "result",
                "planner_steps",
                "executed_actions",
                "duration_seconds",
                "finished",
                "log",
                "note",
            ]
        )
        for row in rows:
            writer.writerow(
                [
                    row["id"],
                    row["name"],
                    row["category"],
                    row["goal"],
                    "成功" if row["success"] else "失败",
                    row["steps"],
                    row["executed_steps"],
                    int(row["duration_s"]),
                    "是" if row["finished"] else "否",
                    row["log"],
                    row["note"],
                ]
            )


def style_axis(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(axis="both", color=COLORS["grid"], linewidth=0.8, alpha=0.9)
    ax.set_axisbelow(True)


def add_footer(fig, text: str) -> None:
    fig.text(0.01, 0.01, text, fontsize=8, color="#7b8494", ha="left", va="bottom")


def plot_overview(rows: list[dict], mean_steps: float, mean_time: float) -> None:
    success_n = sum(row["success"] for row in rows)
    fail_n = len(rows) - success_n
    categories = ["桌面/系统", "Office", "浏览器/网页"]
    cat_stats = []
    for category in categories:
        subset = [r for r in rows if r["category"] == category]
        cat_stats.append((category, sum(r["success"] for r in subset), len(subset)))

    fig, (ax_donut, ax_cat) = plt.subplots(
        1, 2, figsize=(12, 5.2), gridspec_kw={"width_ratios": [1, 1.45]}
    )
    fig.subplots_adjust(top=0.82, bottom=0.16, left=0.06, right=0.97, wspace=0.25)

    wedges, _ = ax_donut.pie(
        [success_n, fail_n],
        colors=[COLORS["success"], COLORS["fail"]],
        startangle=90,
        counterclock=False,
        wedgeprops={"width": 0.25, "edgecolor": "white", "linewidth": 2},
    )
    ax_donut.text(0, 0.08, f"{success_n / len(rows) * 100:.0f}%", ha="center", va="center", fontsize=34, weight="bold", color="#1f2a37")
    ax_donut.text(0, -0.22, f"{success_n} / {len(rows)} 成功", ha="center", va="center", fontsize=12, color="#5b6472")
    ax_donut.legend(
        wedges,
        [f"成功 {success_n}", f"失败 {fail_n}"],
        loc="lower center",
        bbox_to_anchor=(0.5, -0.15),
        ncol=2,
        frameon=False,
        fontsize=10,
    )
    ax_donut.set_title("任务成功率", pad=12)
    ax_donut.set_aspect("equal")

    names = [c for c, _, _ in cat_stats]
    rates = [ok / total * 100 for _, ok, total in cat_stats]
    y = range(len(names))
    ax_cat.barh(list(y), [100] * len(names), color="#eef2f6", edgecolor="none", height=0.56)
    colors = [COLORS["success"] if rate == 100 else COLORS["accent"] for rate in rates]
    ax_cat.barh(list(y), rates, color=colors, height=0.56)
    ax_cat.set_yticks(list(y), names, fontsize=11)
    ax_cat.invert_yaxis()
    ax_cat.set_xlim(0, 112)
    ax_cat.set_xlabel("任务成功率（%）")
    ax_cat.set_title("分类成功率", pad=12)
    for i, (_, ok, total) in enumerate(cat_stats):
        ax_cat.text(rates[i] + 2, i, f"{ok}/{total}  ({rates[i]:.0f}%)", va="center", fontsize=10, color="#30343b")
    style_axis(ax_cat)
    ax_cat.grid(axis="y", visible=False)

    fig.suptitle("20 个 GUI 任务评测结果总览", fontsize=17, weight="bold", y=0.97)
    fig.text(
        0.5,
        0.885,
        f"Qwen2.5-VL-7B-Instruct · max_steps=10 · 平均 {mean_steps:.2f} 步 / {mean_time:.1f} 秒",
        ha="center",
        fontsize=10.5,
        color="#5b6472",
    )
    add_footer(
        fig,
        "数据来源：app/logs 中 20 个任务的执行日志；成功与否按任务终态人工核验。",
    )
    fig.savefig(OUT_DIR / "第09周-评测结果总览.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def plot_steps(rows: list[dict], mean_steps: float) -> None:
    ordered = sorted(rows, key=lambda r: (-r["steps"], r["id"]))
    labels = [f"P{r['id']:02d}  {r['name']}" for r in ordered]
    values = [r["steps"] for r in ordered]
    colors = [COLORS["success"] if r["success"] else COLORS["fail"] for r in ordered]

    fig, ax = plt.subplots(figsize=(11, 8))
    fig.subplots_adjust(left=0.33, right=0.95, top=0.88, bottom=0.09)
    ax.barh(labels, values, color=colors, height=0.66)
    ax.invert_yaxis()
    ax.set_xlim(0, 11)
    ax.set_xlabel("规划步数（含最后的 finish）")
    ax.set_title("各任务执行步数", pad=14)
    ax.axvline(10, color="#7b8494", linestyle="--", linewidth=1.2)
    ax.text(9.9, -1.05, "max_steps = 10", ha="right", va="bottom", fontsize=9, color="#5b6472")
    ax.axvline(mean_steps, color=COLORS["primary"], linestyle=":", linewidth=1.3)
    ax.text(mean_steps + 0.12, -1.0, f"平均 {mean_steps:.2f} 步", fontsize=9, color=COLORS["primary"], va="bottom")
    for i, value in enumerate(values):
        ax.text(value + 0.12, i, str(value), va="center", fontsize=9.5, color="#30343b")
    style_axis(ax)
    ax.grid(axis="y", visible=False)
    ax.legend(
        handles=[
            Patch(facecolor=COLORS["success"], label="成功"),
            Patch(facecolor=COLORS["fail"], label="失败"),
        ],
        loc="lower right",
        frameon=False,
        fontsize=9,
    )
    add_footer(fig, "步数越少表示路径越短；本组任务均未触及 max_steps=10。")
    fig.savefig(OUT_DIR / "第09周-任务执行步数.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def plot_efficiency(rows: list[dict], mean_steps: float, mean_time: float) -> None:
    fig, ax = plt.subplots(figsize=(10.2, 6.2))
    fig.subplots_adjust(left=0.1, right=0.97, top=0.85, bottom=0.12)
    # 成功点先画、失败点后画，保证失败标记不被其余点遮挡。
    ordered = [r for r in rows if r["success"]] + [r for r in rows if not r["success"]]
    for row in ordered:
        color = COLORS["success"] if row["success"] else COLORS["fail"]
        ax.scatter(
            row["steps"],
            row["duration_s"],
            s=95 if row["success"] else 150,
            color=color,
            edgecolors="white",
            linewidth=1.4,
            zorder=3 if row["success"] else 5,
            marker="o" if row["success"] else "X",
        )
    ax.axvline(mean_steps, color=COLORS["muted"], linestyle=":", linewidth=1)
    ax.axhline(mean_time, color=COLORS["muted"], linestyle=":", linewidth=1)
    ax.text(mean_steps + 0.08, 140, f"平均步数 {mean_steps:.2f}", fontsize=8.5, color="#7b8494", rotation=90, va="top")
    ax.text(2.15, mean_time + 3, f"平均耗时 {mean_time:.1f} 秒", fontsize=8.5, color="#7b8494")

    # 只标注耗时最长的 5 个任务和唯一的失败任务，手工给出偏移避免重叠。
    annotations = {
        11: ("P11 查询路线", (10, 10), "left"),
        20: ("P20 城市统计", (10, -4), "left"),
        8: ("P08 图片裁剪", (10, -18), "left"),
        18: ("P18 网页表单", (8, 6), "left"),
        10: ("P10 删除浏览数据", (8, 4), "left"),
        12: ("P12 勾选复选框（失败）", (10, -24), "left"),
    }
    for row in rows:
        if row["id"] not in annotations:
            continue
        label, offset, ha = annotations[row["id"]]
        ax.annotate(
            label,
            (row["steps"], row["duration_s"]),
            xytext=offset,
            textcoords="offset points",
            fontsize=8.2,
            color="#4b5563" if row["success"] else COLORS["fail"],
            ha=ha,
            arrowprops={"arrowstyle": "-", "color": "#c3cad4", "linewidth": 0.7},
        )

    ax.set_xlabel("规划步数（含 finish）")
    ax.set_ylabel("任务耗时（秒）")
    ax.set_xlim(2, 10.6)
    ax.set_ylim(20, max(r["duration_s"] for r in rows) + 35)
    ax.set_title("执行步数与任务耗时", pad=14)
    style_axis(ax)
    ax.legend(
        handles=[
            Patch(facecolor=COLORS["success"], label="成功"),
            Patch(facecolor=COLORS["fail"], label="失败"),
        ],
        loc="upper left",
        frameon=False,
        fontsize=9,
    )
    add_footer(fig, "耗时为日志中 run start 到 Agent 运行结束的时间，包含截图、模型调用与动作等待。")
    fig.savefig(OUT_DIR / "第09周-执行步数与耗时.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def plot_actions_verdicts(rows: list[dict]) -> None:
    action_counts = Counter(a for row in rows for a in row["actions"])
    verdict_counts = Counter(v for row in rows for v in row["verdicts"])
    actions = [a for a in ACTION_ORDER if action_counts[a] > 0] + [
        a for a in ACTION_ORDER if action_counts[a] == 0
    ]
    action_vals = [action_counts[a] for a in actions]
    verdict_vals = [verdict_counts[v] for v in VERDICT_ORDER]

    fig, (ax_action, ax_verdict) = plt.subplots(
        1, 2, figsize=(12.4, 5.8), gridspec_kw={"width_ratios": [1.25, 1]}
    )
    fig.subplots_adjust(left=0.08, right=0.97, top=0.82, bottom=0.14, wspace=0.32)

    labels = [f"{ACTION_CN[a]}\n{a}" for a in actions]
    colors = [COLORS["primary"] if action_counts[a] else "#cfd6df" for a in actions]
    ax_action.barh(labels, action_vals, color=colors, height=0.62)
    ax_action.invert_yaxis()
    ax_action.set_xlabel("次数")
    ax_action.set_title("动作类型分布（共 %d 个动作）" % sum(action_vals), pad=12)
    for i, value in enumerate(action_vals):
        ax_action.text(value + 0.35, i, str(value), va="center", fontsize=9.5)
    ax_action.set_xlim(0, max(action_vals) + 5)
    style_axis(ax_action)
    ax_action.grid(axis="y", visible=False)
    ax_action.tick_params(axis="y", labelsize=8.5)

    verdict_colors = [COLORS["success"], COLORS["accent"], COLORS["fail"], COLORS["first"]]
    ax_verdict.bar(range(len(VERDICT_ORDER)), verdict_vals, color=verdict_colors, width=0.62)
    ax_verdict.set_xticks(range(len(VERDICT_ORDER)), VERDICT_ORDER, fontsize=9)
    ax_verdict.set_ylabel("次数")
    ax_verdict.set_title("Verifier 结论分布（共 %d 次判断）" % sum(verdict_vals), pad=12)
    for i, value in enumerate(verdict_vals):
        ax_verdict.text(i, value + 0.5, str(value), ha="center", fontsize=10)
    ax_verdict.set_ylim(0, max(verdict_vals) + 5)
    style_axis(ax_verdict)
    ax_verdict.grid(axis="x", visible=False)

    fig.suptitle("动作与验证结果的统计分布", fontsize=16, weight="bold", y=0.97)
    add_footer(
        fig,
        "first_step 表示每个任务的首步，此时 Verifier 不调用 VLM；其余结论为动作级的逐步校验结果。",
    )
    fig.savefig(OUT_DIR / "第09周-动作与验证分布.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = build_rows()
    write_csv(rows)

    total = len(rows)
    success_n = sum(r["success"] for r in rows)
    total_steps = sum(r["steps"] for r in rows)
    total_time = sum(r["duration_s"] for r in rows)
    mean_steps = total_steps / total
    mean_time = total_time / total
    action_counts = Counter(a for row in rows for a in row["actions"])
    verdict_counts = Counter(v for row in rows for v in row["verdicts"])

    plot_overview(rows, mean_steps, mean_time)
    plot_steps(rows, mean_steps)
    plot_efficiency(rows, mean_steps, mean_time)
    plot_actions_verdicts(rows)

    print(f"tasks={total} success={success_n} ({success_n / total:.1%})")
    print(f"total_planner_steps={total_steps} mean_steps={mean_steps:.2f}")
    print(
        f"total_executed_actions={sum(r['executed_steps'] for r in rows)} "
        f"mean_executed={sum(r['executed_steps'] for r in rows) / total:.2f}"
    )
    print(f"total_time={total_time:.0f}s mean_time={mean_time:.1f}s median_time={statistics.median(r['duration_s'] for r in rows):.1f}s")
    print("action_counts:", dict(action_counts))
    print("verdict_counts:", dict(verdict_counts))
    for category in ["桌面/系统", "Office", "浏览器/网页"]:
        subset = [r for r in rows if r["category"] == category]
        print(category, sum(r["success"] for r in subset), "/", len(subset))
    print("failure notes:", [(r["id"], r["name"], r["note"]) for r in rows if not r["success"]])


if __name__ == "__main__":
    main()
