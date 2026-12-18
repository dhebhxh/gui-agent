"""清洗 ScreenAgent 原始 JSON 和图片，转换成新版 SFT 数据集。

数据集路径由 ``data/config.py`` 管理，提示词来自 ``app/prompts.py``。
"""

import sys
import json
from pathlib import Path
from typing import List, Optional

from PIL import Image, ImageFile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data.common import build_sft_sample, save_dataset
from data.config import (
    SCREENAGENT_OUT_DIR,
    SCREENAGENT_RAW_DIR,
    SCREENAGENT_SPLIT,
)


ImageFile.LOAD_TRUNCATED_IMAGES = True

SAVE_DIR_NAME = "part_screenagent"


def _first_present(d: dict, keys, default=None):
    """按顺序返回字典中第一个存在且非空的字段值。"""
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def _resolve_image_path(session_dir: Path, img_name: str) -> Optional[Path]:
    """在 Session 目录及其常见的图片子目录中查找图片文件。"""
    if not img_name:
        return None
    p = Path(img_name)
    if p.is_absolute() and p.exists():
        return p
    candidates = [
        session_dir / img_name,
        session_dir / "images" / Path(img_name).name,
        session_dir / "screenshots" / Path(img_name).name,
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def _get_position(raw_act: dict) -> Optional[tuple[int, int]]:
    """读取 ScreenAgent 的 mouse_position（width/height 实际存放 x/y）。"""
    pos = raw_act.get("mouse_position")
    if not isinstance(pos, dict):
        return None
    if "width" not in pos or "height" not in pos:
        return None
    try:
        return int(pos["width"]), int(pos["height"])
    except (TypeError, ValueError):
        return None


def _extract_and_map_screenagent(raw_act: dict):
    """把 ScreenAgent 的动作字典转换成新版动作字典，无法转换时返回 None。"""
    if not isinstance(raw_act, dict):
        return None

    action_type = raw_act.get("action_type", "")

    if action_type == "MouseAction":
        mouse_type = str(raw_act.get("mouse_action_type", "")).lower()
        position = _get_position(raw_act)
        if position is None:
            return None
        x, y = position

        if mouse_type == "click":
            mouse_button = str(raw_act.get("mouse_button", "left")).lower()
            if mouse_button == "right":
                return {"type": "right_single_click", "x": x, "y": y}
            return {"type": "left_single_click", "x": x, "y": y}

        if mouse_type in ("double_click", "doubleclick", "double click"):
            return {"type": "left_double_click", "x": x, "y": y}

        if mouse_type in ("right_click", "rightclick"):
            return {"type": "right_single_click", "x": x, "y": y}

        if mouse_type in ("scroll_up", "scroll_down"):
            return {
                "type": "scroll",
                "x": x,
                "y": y,
                "direction": "up" if mouse_type == "scroll_up" else "down",
                "amount": 1,
            }

        return None

    if action_type == "KeyboardAction":
        kb_type = raw_act.get("keyboard_action_type")

        if kb_type == "text":
            text = raw_act.get("keyboard_text", "")
            text = "" if text is None else str(text)
            if not text:
                return None
            return {"type": "type_text", "x": 0, "y": 0, "text": text}

        if kb_type == "press":
            raw_key = raw_act.get("keyboard_key", "")
            if isinstance(raw_key, list):
                key = [str(k).lower() for k in raw_key]
                if not key or any(not k for k in key):
                    return None
            else:
                key = str(raw_key).lower()
                if not key:
                    return None
            return {"type": "hot_key", "key": key}

    return None


def clean_screenagent_all(
    data_dir: Path | str | None = None,
    split: str | None = None,
    out_dir: Path | str | None = None,
) -> List[dict]:
    """遍历所有 Session，提取有效动作和图片，返回并保存新版 SFT 样本列表。"""
    data_dir = Path(data_dir or SCREENAGENT_RAW_DIR)
    split = split or SCREENAGENT_SPLIT
    out_dir = Path(out_dir or SCREENAGENT_OUT_DIR)
    save_path = out_dir / SAVE_DIR_NAME

    if save_path.exists():
        print(f"⏭️ {save_path} 已经存在，跳过。")
        return []

    print("开始处理数据集: ScreenAgent (全量遍历)")

    root = data_dir / split
    if not root.exists():
        print(f"错误: 找不到目录 {root}")
        return []

    unified_samples = []
    stats = {
        "total_sessions": 0,
        "total_jsons": 0,
        "success": 0,
        "fail_missing_img": 0,
        "fail_json": 0,
        "fail_invalid_action": 0,
        "fail_other": 0,
    }

    session_dirs = [d for d in sorted(root.iterdir()) if d.is_dir()]
    stats["total_sessions"] = len(session_dirs)
    print(f"共发现 {stats['total_sessions']} 个 Session 文件夹，开始逐个扫描...")

    for session_idx, session_dir in enumerate(session_dirs):
        json_files = sorted(session_dir.glob("*.json"))
        stats["total_jsons"] += len(json_files)

        goal_instruction = ""
        goal_id = session_dir.name

        for jf in json_files:
            try:
                with open(jf, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                stats["fail_json"] += 1
                continue

            if not goal_instruction:
                goal_instruction = _first_present(
                    meta, ("task_prompt_en", "task_prompt", "instruction"), ""
                )

            img_name = meta.get("saved_image_name", "")
            img_path = _resolve_image_path(session_dir, img_name)

            if not img_path or not img_path.exists():
                stats["fail_missing_img"] += 1
                continue

            try:
                with Image.open(img_path) as img:
                    img.load()
                    image = img.convert("RGB")
            except Exception:
                stats["fail_missing_img"] += 1
                continue

            raw_actions = meta.get("actions", [])
            if not isinstance(raw_actions, list):
                raw_actions = [raw_actions] if isinstance(raw_actions, dict) else []

            for act in raw_actions:
                if not isinstance(act, dict):
                    continue

                mapped_action = _extract_and_map_screenagent(act)

                if mapped_action is None:
                    stats["fail_invalid_action"] += 1
                    continue

                try:
                    sample = build_sft_sample(
                        goal=str(goal_instruction),
                        image=image,
                        action=mapped_action,
                        goal_id=goal_id,
                        source="screenagent_local",
                    )
                    unified_samples.append(sample)
                    stats["success"] += 1

                    if stats["success"] % 500 == 0:
                        print(f"  当前已成功提取: {stats['success']} 条...")

                except Exception:
                    stats["fail_other"] += 1
                    continue

        if (session_idx + 1) % 20 == 0:
            print(
                f"  已扫描 {session_idx + 1} / {stats['total_sessions']} 个 Session..."
            )

    print("-" * 40)
    print("ScreenAgent 全量清洗报告")
    print("-" * 40)
    print(f"遍历 Session 数 : {stats['total_sessions']}")
    print(f"解析 JSON 文件数: {stats['total_jsons']}")
    print(f"成功提取有效样本: {stats['success']}")
    print(
        f"失败/跳过总计   : {stats['fail_missing_img'] + stats['fail_json'] + stats['fail_invalid_action'] + stats['fail_other']}"
    )
    print(f"  - 缺失/损坏图片 : {stats['fail_missing_img']}")
    print(f"  - JSON 解析失败 : {stats['fail_json']}")
    print(f"  - 无效动作(跳过): {stats['fail_invalid_action']}")
    print(f"  - 处理异常      : {stats['fail_other']}")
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
    clean_screenagent_all()
