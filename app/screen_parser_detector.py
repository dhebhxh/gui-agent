# screen_parser_detector.py
from pathlib import Path

from huggingface_hub import hf_hub_download
from ultralytics import YOLO

INTERACTIVE_TYPES = {
    # 明确可交互
    "Button", "Link", "Checkbox", "Radiobox", "Switch", "Select",
    "Text Input", "Search Field", "Search Bar", "Date-Time picker",
    "Slider", "Stepper", "Toggle", "Rating Indicator",
    "Tab", "Breadcrumb", "Pagination", "Menu", "Scroll",
    "Picker", "Calendar", "Carousel", "Page control",
    "App Icon", "File Icon", "Utility Button",
}

CONTAINER_TYPES = {
    "Navigation Bar", "Tab Bar", "Bottom navigation", "Sidebar",
    "Toolbar", "Dock Menu", "Status Bar",
    "Card", "Modal", "Popup Menu", "Context Menu", "Edit Menu",
    "Window", "Screen", "Column/Browser",
}

class ScreenParserDetector:
    def __init__(
        self,
        device=None,
        conf=0.10,
        iou=0.10,
        imgsz=1280,
    ):
        base_dir = Path(__file__).resolve().parent
        model_dir = base_dir / "models" / "screenparser"
        model_dir.mkdir(parents=True, exist_ok=True)

        model_path = model_dir / "best.pt"

        if model_path.exists():
            resolved_path = model_path
        else:
            resolved_path = Path(
                hf_hub_download(
                    repo_id="docling-project/ScreenParser",
                    filename="best.pt",
                    local_dir=str(model_dir),
                )
            )

        self.model = YOLO(str(resolved_path))
        self.device = device
        self.conf = conf
        self.iou = iou
        self.imgsz = imgsz

    # element_filter = "interactive" | "interactive_and_container" | "all"
    def process_image(self, image, annotate: bool = True, element_filter: str = "interactive"):
        """
        参数:
            image: 图片路径 / ndarray / PIL.Image。
            annotate: 是否返回带框的可视化图。

        返回:
            {
                "elements": [...],
                "annotated": np.ndarray | None,  # BGR, HxWx3
            }
        """
        results = self.model.predict(
            source=image,
            imgsz=self.imgsz,
            conf=self.conf,
            iou=self.iou,
            device=self.device,
            verbose=False,
        )

        elements = []
        annotated = None

        for result in results:
            if result.boxes is not None:
                for box in result.boxes:
                    x1, y1, x2, y2 = box.xyxy[0].cpu().tolist()
                    class_id = int(box.cls[0].item())
                    confidence = float(box.conf[0].item())
                    label = result.names[class_id]
                    if label in INTERACTIVE_TYPES:
                        interactive = True
                    elif label in CONTAINER_TYPES:
                        interactive = "container"
                    else:
                        interactive = False

                    element = {
                        "bbox": [round(x1), round(y1), round(x2), round(y2)],
                        "text": "",
                        "type": label,
                        "confidence": round(confidence, 4),
                        "source": "screenparser",
                        "interactive": interactive,
                    }
                    if element_filter == "interactive" and interactive is not True:
                        continue
                    if element_filter == "interactive_and_container" and interactive is False:
                        continue
                    elements.append(element)

            if annotate:
                annotated = result.plot(
                    line_width=1,       # 边界框线条粗细
                    font_size=8,        # 标签文字大小
                    labels=True,        # 显示类别标签
                    conf=True,          # 显示置信度
                    boxes=True,         # 显示边界框
                )

        return {"elements": elements, "annotated": annotated}