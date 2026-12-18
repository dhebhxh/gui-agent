"""根据 data/report/loss_curve.csv 绘制训练 loss 曲线。

用法（在仓库根目录）：
    python documents/eval/plot_training_loss.py
"""

from __future__ import annotations

import csv
from pathlib import Path

import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
LOSS_CSV = ROOT / "data" / "report" / "loss_curve.csv"
OUT_PNG = ROOT / "documents" / "images" / "第05周-训练损失曲线.png"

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
        "axes.titlesize": 13,
        "axes.labelsize": 10.5,
    }
)


def moving_average(values: list[float], window: int) -> list[float]:
    result = []
    for i in range(len(values)):
        start = max(0, i - window + 1)
        window_values = values[start : i + 1]
        result.append(sum(window_values) / len(window_values))
    return result


def main() -> None:
    with LOSS_CSV.open(encoding="utf-8-sig") as f:
        rows = [(int(row["step"]), float(row["loss"])) for row in csv.DictReader(f)]
    steps = [step for step, _ in rows]
    losses = [loss for _, loss in rows]
    smooth = moving_average(losses, 10)

    fig, (ax_main, ax_zoom) = plt.subplots(
        1, 2, figsize=(12.4, 5.0), gridspec_kw={"width_ratios": [1.55, 1]}
    )
    fig.subplots_adjust(top=0.77, bottom=0.15, left=0.07, right=0.97, wspace=0.22)

    ax_main.plot(steps, losses, color="#8ab4dd", linewidth=0.9, alpha=0.75, label="原始 loss")
    ax_main.plot(steps, smooth, color="#e08b3e", linewidth=2.0, label="滑动平均（窗口 10）")
    ax_main.set_xlabel("训练步数（step）")
    ax_main.set_ylabel("训练 loss")
    ax_main.set_xlim(0, 890)
    ax_main.set_ylim(0, 8.0)
    ax_main.grid(color="#e8ecf1", linewidth=0.8)
    ax_main.set_title("完整训练过程", pad=10)
    ax_main.legend(loc="lower left", frameon=False, fontsize=9)
    ax_main.annotate(
        f"首条记录 step={steps[0]}\nloss={losses[0]:.2f}",
        xy=(steps[0], losses[0]),
        xytext=(80, 6.6),
        fontsize=8.5,
        color="#4b5563",
        arrowprops={"arrowstyle": "-", "color": "#b7c0cc", "linewidth": 0.8},
    )
    ax_main.annotate(
        f"末条记录 step={steps[-1]}\nloss={losses[-1]:.3f}",
        xy=(steps[-1], losses[-1]),
        xytext=(470, 1.75),
        fontsize=8.5,
        color="#4b5563",
        arrowprops={"arrowstyle": "-", "color": "#b7c0cc", "linewidth": 0.8},
    )
    ax_main.axvline(500, color="#9aa7b8", linestyle="--", linewidth=1.0)
    ax_main.text(505, 7.2, "checkpoint-500", fontsize=8.2, color="#6b7280")
    ax_main.axvline(876, color="#9aa7b8", linestyle="--", linewidth=1.0)
    ax_main.text(795, 7.2, "最终 step 876", fontsize=8.2, color="#6b7280")

    zoom_start = 300
    zoom_losses = [loss for step, loss in rows if step >= zoom_start]
    zoom_steps = [step for step, _ in rows if step >= zoom_start]
    zoom_smooth = moving_average(zoom_losses, 10)
    ax_zoom.plot(zoom_steps, zoom_losses, color="#8ab4dd", linewidth=0.9, alpha=0.75)
    ax_zoom.plot(zoom_steps, zoom_smooth, color="#e08b3e", linewidth=2.0)
    ax_zoom.set_xlabel("训练步数（step）")
    ax_zoom.set_ylabel("训练 loss")
    ax_zoom.set_xlim(zoom_start, 890)
    ax_zoom.set_ylim(0.72, 1.02)
    ax_zoom.grid(color="#e8ecf1", linewidth=0.8)
    ax_zoom.set_title("后期收敛阶段（step ≥ 300）", pad=10)
    ax_zoom.axhline(0.827, color="#2f7d6d", linestyle=":", linewidth=1.0)
    ax_zoom.text(620, 0.84, "末条 loss = 0.827", fontsize=8.5, color="#2f7d6d")

    for ax in (ax_main, ax_zoom):
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    fig.suptitle("Qwen2.5-VL-7B-Instruct QLoRA 训练 loss 曲线", fontsize=16, weight="bold", y=0.99)
    fig.text(
        0.5,
        0.91,
        "2 epochs · 876 steps · 87 条 loss 记录（每 10 步记录一次）· 仅记录训练损失，无验证集",
        ha="center",
        fontsize=9.5,
        color="#5b6472",
    )
    fig.text(
        0.01,
        0.01,
        "数据来源：data/report/loss_curve.csv，由 data/read_trainer_state.py 从 trainer_state.json 导出。",
        fontsize=8,
        color="#7b8494",
    )
    fig.savefig(OUT_PNG, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"saved {OUT_PNG}")


if __name__ == "__main__":
    main()
