"""查看 ScreenAgent 清洗后的 SFT 数据集样本。"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data.config import SCREENAGENT_OUT_DIR
from data.view_utils import load_dataset, show_sample


def main():
    parser = argparse.ArgumentParser(description="查看 ScreenAgent SFT 样本")
    parser.add_argument("--dataset", type=Path, default=None, help="数据集分片目录")
    parser.add_argument("--index", type=int, default=0, help="样本索引")
    parser.add_argument(
        "--preview",
        type=Path,
        default=Path("preview_screenagent.png"),
        help="预览图片保存路径",
    )
    args = parser.parse_args()

    dataset, _ = load_dataset(SCREENAGENT_OUT_DIR, args.dataset)
    show_sample(dataset, index=args.index, preview_path=args.preview)


if __name__ == "__main__":
    main()
