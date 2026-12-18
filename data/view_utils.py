"""查看清洗后 SFT 数据集的共用工具。"""

from __future__ import annotations

from pathlib import Path

from datasets import load_from_disk


def find_dataset_parts(out_dir) -> list:
    """列出输出目录下的 part_* 数据集分片目录。"""
    return sorted(path for path in Path(out_dir).glob("part_*") if path.is_dir())


def resolve_dataset_path(out_dir, dataset=None) -> Path:
    """解析要查看的数据集路径；未指定时使用输出目录下第一个 part_* 分片。"""
    if dataset:
        path = Path(dataset)
    else:
        parts = find_dataset_parts(out_dir)
        if not parts:
            raise FileNotFoundError(
                f"在 {out_dir} 下没有找到 part_* 数据集，请先运行对应的 clean 脚本。"
            )
        path = parts[0]

    if not path.exists():
        raise FileNotFoundError(f"找不到数据集目录: {path}")
    return path


def load_dataset(out_dir, dataset=None):
    """加载数据集并返回 (dataset, 数据集目录)。"""
    path = resolve_dataset_path(out_dir, dataset)
    print(f"加载数据集: {path}\n")
    return load_from_disk(str(path)), path


def _print_content(content) -> None:
    """打印消息的 content 列表。"""
    if isinstance(content, str):
        print(content)
        return

    for block in content or []:
        if block.get("type") == "text":
            print(block.get("text", ""))
        elif block.get("type") == "image":
            print("[image]")
        else:
            print(f"[{block.get('type', 'unknown')}]")


def show_sample(dataset, index: int = 0, preview_path=None) -> dict:
    """打印一条样本的 prompt/completion，并可保存第一张图片。"""
    if len(dataset) == 0:
        print("❌ 数据集中没有样本。")
        return {}

    if not (-len(dataset) <= index < len(dataset)):
        raise IndexError(f"index={index} 超出范围，数据集长度为 {len(dataset)}")

    sample = dataset[index]

    print("=" * 50)
    print(f"样本总数: {len(dataset)} | 当前索引: {index}")
    print(f"goal_id : {sample.get('goal_id')}")
    print(f"source  : {sample.get('source')}")
    print("=" * 50)

    print("\n📌 prompt")
    for message in sample.get("prompt", []):
        print(f"\n[{message.get('role')}]")
        _print_content(message.get("content"))

    print("\n🤖 completion")
    for message in sample.get("completion", []):
        print(f"\n[{message.get('role')}]")
        _print_content(message.get("content"))

    images = sample.get("images") or []
    print(f"\n🖼️ 图片数量: {len(images)}")
    if images and preview_path is not None:
        preview_path = Path(preview_path)
        preview_path.parent.mkdir(parents=True, exist_ok=True)
        image = images[0]
        if isinstance(image, dict) and image.get("bytes") is not None:
            preview_path.write_bytes(image["bytes"])
        else:
            image.save(preview_path)
        print(f"✅ 第一张图片已保存为: {preview_path}")

    return sample
