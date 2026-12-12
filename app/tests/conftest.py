"""pytest 配置：让 app/ 下的裸模块（state、progress_guard 等）可被导入。"""

import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
