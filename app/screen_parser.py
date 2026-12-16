"""ScreenParser 界面元素检测器：加载 YOLO 权重并输出可交互元素列表。"""

from pathlib import Path

from huggingface_hub import hf_hub_download
from ultralytics import YOLO

INTERACTIVE_TYPES = {
    "Button",
    "Link",
    "Checkbox",
    "Radiobox",
    "Switch",
    "Select",
    "Text Input",
    "Search Field",
    "Search Bar",
    "Date-Time picker",
    "Slider",
    "Stepper",
    "Toggle",
    "Rating Indicator",
    "Tab",
    "Breadcrumb",
    "Pagination",
    "Menu",
    "Scroll",
    "Picker",
    "Calendar",
    "Carousel",
    "Page control",
    "App Icon",
    "File Icon",
    "Utility Button",
}
"""明确可交互的元素类别。"""

CONTAINER_TYPES = {
    "Navigation Bar",
    "Tab Bar",
    "Bottom navigation",
    "Sidebar",
    "Toolbar",
    "Dock Menu",
    "Status Bar",
    "Card",
    "Modal",
    "Popup Menu",
    "Context Menu",
    "Edit Menu",
    "Window",
    "Screen",
    "Column/Browser",
}
"""容器类元素类别，可按过滤模式选择是否保留。"""


class ScreenParser:
    """封装 YOLO 模型，负责加载权重、推理和按类型过滤元素。"""

    def __init__(
        self,
        device=None,
        conf=0.10,
        iou=0.10,
        imgsz=1280,
    ):
        """加载本地 best.pt；缺失时自动从 Hugging Face 下载。"""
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

    def process_image(
        self, image, annotate: bool = True, element_filter: str = "interactive"
    ):
        """
        参数:
            image: 图片路径 / ndarray / PIL.Image。
            annotate: 是否返回带框的可视化图。
            element_filter: 元素过滤方式，可选 interactive、
                interactive_and_container 或 all。

        返回:
            {
                "elements": [...],
                "annotated": np.ndarray | None,
            }
            annotated 为 BGR 三通道图像。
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
                    if (
                        element_filter == "interactive_and_container"
                        and interactive is False
                    ):
                        continue
                    elements.append(element)

            if annotate:
                annotated = result.plot(
                    line_width=1,
                    font_size=8,
                    labels=True,
                    conf=True,
                    boxes=True,
                )

        return {"elements": elements, "annotated": annotated}
