"""环境功能检查：mss / PyAutoGUI / EasyOCR / OpenCV / Transformers / LangChain。

手动运行：
    python app/tests/test_functions.py

通过 pytest 运行时，需要真实桌面环境的 GUI/OCR 检查默认跳过；
设置 RUN_GUI_ENV_TESTS=1 后运行。
"""

import os
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pytest
import torch
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda
from transformers import BertConfig, BertModel

_ARTIFACT_DIR = Path(tempfile.gettempdir()) / "gui_agent_env_tests"
_ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
SCREENSHOT_PATH = str(_ARTIFACT_DIR / "test_screenshot.png")
TEST_IMG = str(_ARTIFACT_DIR / "test_cv.png")


@pytest.mark.skipif(
    os.getenv("RUN_GUI_ENV_TESTS") != "1",
    reason="需要真实桌面环境和 EasyOCR 模型；设置 RUN_GUI_ENV_TESTS=1 后运行",
)
def test_gui_ocr():
    """功能检查：屏幕截图、鼠标位置查询以及 EasyOCR 文字识别（首次运行会下载模型）。"""
    import easyocr
    import mss
    import pyautogui

    print("=" * 50)
    print("[1/5] mss + PyAutoGUI + EasyOCR")
    print("=" * 50)

    with mss.MSS() as sct:
        monitor = sct.monitors[1]
        img = np.array(sct.grab(monitor))
        print("Screenshot shape:", img.shape)
        cv2.imwrite(SCREENSHOT_PATH, img)

    print("Screen size:", pyautogui.size())
    print("Mouse position:", pyautogui.position())

    reader = easyocr.Reader(["ch_sim", "en"], gpu=torch.cuda.is_available())
    result = reader.readtext(SCREENSHOT_PATH)
    print("OCR detected", len(result), "text regions")

    print("CUDA available:", torch.cuda.is_available())
    print(
        "GPU name:",
        torch.cuda.get_device_name(0) if torch.cuda.is_available() else "N/A",
    )

    print("GUI + OCR test OK\n")


def test_opencv():
    """功能检查：OpenCV 图像创建、读写、滤波、边缘检测与轮廓分析。"""
    print("=" * 50)
    print("[2/5] OpenCV")
    print("=" * 50)

    img = np.zeros((300, 400, 3), dtype=np.uint8)
    img[:] = (200, 200, 200)
    cv2.rectangle(img, (50, 50), (200, 200), (0, 0, 255), -1)

    cv2.imwrite(TEST_IMG, img)
    loaded = cv2.imread(TEST_IMG)
    print("Image shape:", loaded.shape)

    gray = cv2.cvtColor(loaded, cv2.COLOR_BGR2GRAY)
    print("Grayscale shape:", gray.shape)

    cv2.GaussianBlur(loaded, (7, 7), 0)
    print("Gaussian blur: OK")

    edges = cv2.Canny(gray, 50, 150)
    print("Edge detection: OK, edge pixels =", int(np.sum(edges > 0)))

    mask = cv2.inRange(loaded, (0, 0, 200), (50, 50, 255))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    print("Contours detected:", len(contours))

    print("OpenCV test OK\n")


def test_transformers():
    """功能检查：本地构建小型 BERT 模型并完成一次前向计算，不访问网络。"""
    print("=" * 50)
    print("[3/5] Transformers")
    print("=" * 50)

    config = BertConfig(
        vocab_size=1000,
        hidden_size=64,
        num_hidden_layers=2,
        num_attention_heads=2,
        intermediate_size=128,
    )
    model = BertModel(config)
    model.eval()

    dummy_input = torch.randint(0, 1000, (1, 8))
    with torch.no_grad():
        output = model(dummy_input)

    print("Output shape:", output.last_hidden_state.shape)
    print("Device:", "GPU" if torch.cuda.is_available() else "CPU")

    print("Transformers test OK\n")


def test_langchain():
    """功能检查：LangChain 提示词模板、模拟模型和输出解析链，不调用真实模型。"""
    print("=" * 50)
    print("[4/5] LangChain")
    print("=" * 50)

    prompt = ChatPromptTemplate.from_template("Describe {topic} in one sentence.")

    def fake_llm(messages):

        last_message = messages.messages[-1].content
        return f'[Mock answer] An introduction to "{last_message}".'

    parser = StrOutputParser()

    chain = prompt | RunnableLambda(fake_llm) | parser

    result = chain.invoke({"topic": "GUI agents"})
    print("Chain result:", result)

    batch_result = chain.batch([{"topic": "PyTorch"}, {"topic": "OpenCV"}])
    print("Batch result count:", len(batch_result))

    print("LangChain test OK\n")


def cleanup():
    """删除功能检查过程中产生的临时截图和测试图片。"""
    print("=" * 50)
    print("[5/5] Cleanup")
    print("=" * 50)

    for path in (SCREENSHOT_PATH, TEST_IMG):
        if os.path.exists(path):
            os.remove(path)
            print("Removed:", path)


@pytest.fixture(autouse=True)
def _cleanup_artifacts():
    """pytest 运行结束后删除临时截图和测试图片。"""
    yield
    cleanup()


if __name__ == "__main__":
    try:
        test_gui_ocr()
        test_opencv()
        test_transformers()
        test_langchain()
        print("=" * 50)
        print("All functional tests passed")
        print("=" * 50)
    finally:
        cleanup()
