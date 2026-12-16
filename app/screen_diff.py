"""基于 OpenCV 的动作结果差分工具。

比较动作执行前后的截图，计算全局差异和动作坐标附近的局部差异，
作为 Verifier 判断上一步动作是否生效的辅助证据。
"""

from typing import Optional

import cv2
import numpy as np


class ScreenDiffer:
    """计算动作前后截图的像素差。"""

    def verify(
        self,
        old_screenshot: bytes,
        new_screenshot: bytes,
        elements: list[dict],
        last_action: dict,
    ) -> dict:
        """
        返回:
            {
                "local": {"changed_ratio": float, "mean_diff": float} | None,
                "global": {"changed_ratio": float, "mean_diff": float} | None,
            }
            截图缺失 / 解码失败时，对应值为 None。
            动作不含坐标（如 hot_key）时 local 为 None，global 仍正常计算。
        """
        old_img, new_img = self._decode_screenshots(old_screenshot, new_screenshot)
        if old_img is None:
            return {"local": None, "global": None}

        global_diff = self._compare(old_img, new_img)

        x, y = self._get_anchor_point(last_action)
        if x is None or y is None:
            return {"local": None, "global": global_diff}

        region = self._get_region(x, y, elements, old_img.shape)

        local_diff = self._compare(
            old_img[region["y1"] : region["y2"], region["x1"] : region["x2"]],
            new_img[region["y1"] : region["y2"], region["x1"] : region["x2"]],
        )

        return {"local": local_diff, "global": global_diff}

    @staticmethod
    def _decode_screenshots(
        old_screenshot: Optional[bytes], new_screenshot: Optional[bytes]
    ):
        """把 PNG 字节解码为灰度图；尺寸不一致时以旧图为准缩放新图。"""
        if old_screenshot is None or new_screenshot is None:
            return None, None

        old_img = cv2.imdecode(
            np.frombuffer(old_screenshot, np.uint8), cv2.IMREAD_GRAYSCALE
        )
        new_img = cv2.imdecode(
            np.frombuffer(new_screenshot, np.uint8), cv2.IMREAD_GRAYSCALE
        )

        if old_img is None or new_img is None:
            return None, None

        if old_img.shape != new_img.shape:
            new_img = cv2.resize(
                new_img,
                (old_img.shape[1], old_img.shape[0]),
                interpolation=cv2.INTER_AREA,
            )

        return old_img, new_img

    @staticmethod
    def _get_anchor_point(last_action: dict):
        if not isinstance(last_action, dict):
            return None, None

        x = last_action.get("x")
        y = last_action.get("y")

        if x is None or y is None:
            return None, None

        return int(x), int(y)

    def _get_region(self, x: int, y: int, elements: list[dict], shape) -> dict:
        """取动作落点附近的局部区域：优先用最小元素框，否则用固定半径。"""
        h, w = shape
        bbox = self._find_smallest_bbox(x, y, elements)
        padding = 10

        if bbox is not None:
            x1, y1, x2, y2 = bbox
        else:
            radius = 50
            x1, y1 = x - radius, y - radius
            x2, y2 = x + radius, y + radius

        return {
            "x1": max(0, int(x1) - padding),
            "y1": max(0, int(y1) - padding),
            "x2": min(w, int(x2) + padding),
            "y2": min(h, int(y2) + padding),
        }

    @staticmethod
    def _find_smallest_bbox(x: int, y: int, elements: list[dict]):
        """在包含动作坐标的元素中取面积最小的边界框。"""
        best = None
        best_area = float("inf")

        for element in elements:
            bbox = element.get("bbox")
            if not bbox or len(bbox) != 4:
                continue

            x1, y1, x2, y2 = bbox
            if not (x1 <= x <= x2 and y1 <= y <= y2):
                continue

            area = (x2 - x1) * (y2 - y1)
            if area < best_area:
                best = bbox
                best_area = area

        return best

    @staticmethod
    def _compare(old_img, new_img, threshold: int = 25) -> dict:
        """统计变化像素占比和平均像素差，threshold 为单个像素的差异阈值。"""
        if old_img.size == 0 or new_img.size == 0:
            return {"changed_ratio": 0.0, "mean_diff": 0.0}

        diff = cv2.absdiff(old_img, new_img)
        mask = diff > threshold

        return {
            "changed_ratio": float(np.mean(mask)),
            "mean_diff": float(np.mean(diff)),
        }
