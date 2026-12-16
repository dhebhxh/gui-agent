"""环境依赖导入检查。

手动运行：
    python app/tests/test_imports.py
"""


def test_imports():
    import torch

    print("PyTorch:", torch.__version__, "| CUDA:", torch.cuda.is_available())

    import cv2

    print("OpenCV:", cv2.__version__)

    import mss

    print("mss: OK")

    import pyautogui

    print("PyAutoGUI:", pyautogui.__version__)

    import easyocr

    print("EasyOCR: OK")

    import langchain

    print("LangChain:", langchain.__version__)

    import transformers

    print("Transformers:", transformers.__version__)

    print("\nAll imports OK")


if __name__ == "__main__":
    test_imports()
