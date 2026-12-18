"""清洗 WebArena 数据：原始数据缺少截图，用占位图构造统一格式样本。

输出为新版 SFT 数据集，路径由 ``data/config.py`` 管理，
提示词来自 ``app/prompts.py``。
"""

import sys
import json
from pathlib import Path

import pyarrow.parquet as pq
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data.common import build_sft_sample, save_dataset
from data.config import WEBARENA_OUT_DIR, WEBARENA_RAW_DIR


PLACEHOLDER_SIZE = (1280, 720)
PLACEHOLDER_CLICK = (640, 360)
SAVE_DIR_NAME = "part_webarena"


def create_placeholder_image(text: str) -> Image.Image:
    """因为 WebArena 没有真实截图，生成一张黑底白字的占位图。"""
    img = Image.new("RGB", PLACEHOLDER_SIZE, color="black")
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), f"WebArena Task:\n{str(text)[:100]}...", fill="white")
    return img


def clean_webarena_all(
    parquet_dir: Path | str | None = None,
    out_dir: Path | str | None = None,
):
    """读取 WebArena Parquet 数据并保存为新版 SFT 数据集。"""
    parquet_dir = Path(parquet_dir or WEBARENA_RAW_DIR)
    out_dir = Path(out_dir or WEBARENA_OUT_DIR)
    save_path = out_dir / SAVE_DIR_NAME

    if save_path.exists():
        print(f"⏭️ {save_path} 已经存在，跳过。")
        return []

    print("开始处理数据集: WebArena (全量遍历)")

    unified_samples = []

    stats = {"total_scanned": 0, "success": 0, "fail_other": 0}

    parquet_files = sorted(parquet_dir.glob("*.parquet"))
    if not parquet_files:
        print(f"错误: 在 {parquet_dir} 找不到 Parquet 文件。")
        return []

    print(f"共发现 {len(parquet_files)} 个数据分片，开始逐个读取...")

    for file_idx, target_file in enumerate(parquet_files):
        print(
            f"正在处理分片 [{file_idx + 1}/{len(parquet_files)}]: "
            f"{target_file.name}"
        )

        try:
            pf = pq.ParquetFile(target_file)

            for batch in pf.iter_batches(batch_size=50):
                rows = batch.to_pylist()

                for row in rows:
                    stats["total_scanned"] += 1

                    try:
                        task_id = str(row.get("task_id", ""))
                        intent = row.get("intent") or "Unknown Task"

                        image = create_placeholder_image(str(intent))

                        action = {
                            "type": "left_single_click",
                            "x": PLACEHOLDER_CLICK[0],
                            "y": PLACEHOLDER_CLICK[1],
                        }

                        sample = build_sft_sample(
                            goal=str(intent),
                            image=image,
                            action=action,
                            goal_id=task_id,
                            source="webarena_verified",
                        )

                        unified_samples.append(sample)
                        stats["success"] += 1

                        if stats["success"] % 500 == 0:
                            print(f"  当前已成功提取: {stats['success']} 条...")

                    except Exception:
                        stats["fail_other"] += 1
                        continue

        except Exception as e:
            print(f"读取分片 {target_file} 时发生异常: {e}")
            continue

    print("-" * 40)
    print("WebArena 全量清洗报告")
    print("-" * 40)
    print(f"共扫描样本数: {stats['total_scanned']}")
    print(f"成功处理数  : {stats['success']}")
    print(f"失败总计    : {stats['total_scanned'] - stats['success']}")
    print(f"  处理异常  : {stats['fail_other']}")
    print("-" * 40)

    if unified_samples:
        out_dir.mkdir(parents=True, exist_ok=True)
        ds = save_dataset(unified_samples, save_path)
        stats_path = out_dir / f"{SAVE_DIR_NAME}_stats.json"
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(stats, f, ensure_ascii=False, indent=2)
        print(f"✅ 全量数据已保存至: {save_path}")
        del ds
    else:
        print("警告: 未提取到任何样本，跳过保存。")

    return unified_samples


if __name__ == "__main__":
    clean_webarena_all()
