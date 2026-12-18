"""将 Mind2Web 的原始 Parquet 分片清洗为新版 SFT 数据集。

流程包括读取截图、解析操作和坐标、按 Qwen 的 smart_resize 规则缩放图片
并同步调整坐标，最后把 prompt/completion 样本保存为 Hugging Face Dataset。
提示词来自 ``app/prompts.py``，数据集路径来自 ``data/config.py``。
"""

import os
import sys
import json
import argparse
from io import BytesIO
from pathlib import Path

import pyarrow.parquet as pq
from PIL import Image, ImageFile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data.common import build_sft_sample, save_dataset
from data.config import MIND2WEB_OUT_DIR, MIND2WEB_RAW_DIR


ImageFile.LOAD_TRUNCATED_IMAGES = True
Image.MAX_IMAGE_PIXELS = None

BATCH_SIZE = 32

NEEDED_COLS = [
    "screenshot",
    "operation",
    "pos_candidates",
    "annotation_id",
    "confirmed_task",
]


def parse_json(value):
    """兼容 JSON 字符串和已经解析的字典。"""

    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        return json.loads(value)
    raise ValueError("Unsupported JSON value")


def get_screenshot(row):
    """读取 Parquet 中的截图并转换为 RGB PIL Image。"""
    screenshot = row.get("screenshot")
    if not screenshot:
        return None

    if isinstance(screenshot, dict):
        img_bytes = screenshot.get("bytes")
    else:
        img_bytes = None

    if not img_bytes:
        return None

    try:
        with Image.open(BytesIO(img_bytes)) as img:
            img.load()
            image = img.convert("RGB")
        return image
    except Exception:
        return None


def parse_action(row):
    """将 Mind2Web operation 转换为新版动作字典。

    支持：
        CLICK -> left_single_click
        TYPE  -> type_text
    SELECT 暂时跳过。
    """

    try:
        operation = parse_json(row["operation"])
        op = operation.get("op", "").upper()
        value = operation.get("value", "")
    except Exception:
        return None

    if op == "CLICK":
        return {"type": "left_single_click"}
    if op == "TYPE":
        text = "" if value is None else str(value)
        if not text:
            return None
        return {"type": "type_text", "text": text}

    return None


def parse_original_target_center(row, image):
    """优先使用 original_target，其次使用 top_level_target，返回目标框中心坐标。"""

    candidates = row.get("pos_candidates")

    if not candidates:
        return None

    parsed_candidates = []

    try:
        for item in candidates:
            candidate = parse_json(item)
            parsed_candidates.append(candidate)
    except Exception:
        return None

    target = None

    for candidate in parsed_candidates:
        if candidate.get("is_original_target"):
            target = candidate
            break

    if target is None:
        for candidate in parsed_candidates:
            if candidate.get("is_top_level_target"):
                target = candidate
                break

    if target is None:
        return None

    try:
        attrs = parse_json(target["attributes"])
        rect = attrs["bounding_box_rect"]
        x_str, y_str, w_str, h_str = rect.split(",")

        x = float(x_str) + float(w_str) / 2
        y = float(y_str) + float(h_str) / 2

        if not (0 <= x < image.width and 0 <= y < image.height):
            return None

        return x, y

    except Exception:
        return None


def build_sample(row):
    """把一条 Mind2Web 记录转换成含图片、prompt 和 completion 的训练样本。"""

    image = get_screenshot(row)

    if image is None:
        return None

    action = parse_action(row)

    if action is None:
        return None

    center = parse_original_target_center(row, image)

    if center is None:
        return None
    x, y = center
    action["x"], action["y"] = x, y

    goal = row.get("confirmed_task")
    if not goal:
        return None

    return build_sft_sample(
        goal=goal,
        image=image,
        action=action,
        goal_id=str(row["annotation_id"]),
        source="multimodal-mind2web",
    )


def process_single_file(target_file, out_dir):
    """处理单个 Parquet 分片，将有效样本保存为磁盘数据集和统计文件。"""
    os.makedirs(out_dir, exist_ok=True)

    filename = os.path.basename(target_file)

    part_name = filename.replace("train-", "").replace(".parquet", "")

    save_path = os.path.join(out_dir, f"part_{part_name}")

    if os.path.exists(save_path):
        print(f"⏭️ {save_path} 已经存在，跳过。")
        return

    print(f"\n开始处理: {filename}")

    stats = {
        "scanned": 0,
        "success": 0,
        "skip": 0,
    }

    part_rows = []

    pf = pq.ParquetFile(target_file)

    for batch in pf.iter_batches(batch_size=BATCH_SIZE, columns=NEEDED_COLS):

        rows = batch.to_pylist()

        for row in rows:

            stats["scanned"] += 1

            try:

                sample = build_sample(row)

                if sample is None:

                    stats["skip"] += 1
                    continue

                part_rows.append(sample)

                stats["success"] += 1

            except Exception as e:

                stats["skip"] += 1

                if stats["skip"] <= 5:
                    print(f"⚠️ 样本处理异常: {e}")

        print(
            f"\r已扫描: {stats['scanned']} | "
            f"成功: {stats['success']} | "
            f"跳过: {stats['skip']}",
            end="",
            flush=True,
        )

    print()

    if not part_rows:

        print("⚠️ 当前分片没有有效数据。")
        return

    print(f"💾 正在保存 {len(part_rows)} 条样本...")

    ds = save_dataset(part_rows, save_path)

    stats_path = os.path.join(out_dir, f"part_{part_name}_stats.json")

    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)

    print(f"✅ 保存成功: {save_path}")
    print(f"统计: {json.dumps(stats, ensure_ascii=False)}")

    del ds
    del part_rows


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument("--index", type=int, required=True, help="要处理的分片序号")

    args = parser.parse_args()

    all_files = sorted(MIND2WEB_RAW_DIR.glob("train-*.parquet"))

    if not all_files:

        raise RuntimeError(f"没有找到 Parquet 文件: {MIND2WEB_RAW_DIR}")

    if 0 <= args.index < len(all_files):

        target_file = all_files[args.index]

        process_single_file(str(target_file), str(MIND2WEB_OUT_DIR))

    else:

        print(f"错误: index 必须在 0 到 {len(all_files) - 1} 之间")
