"""目标机 HTTP 服务的手动集成检查（需要先启动 target_server.py）。

直接运行：
    python app/tests/check_target_server.py

目标机地址默认 http://127.0.0.1:8001，可用环境变量 TARGET_SERVER_URL 覆盖。
"""

import base64
import os

import requests

BASE_URL = os.getenv("TARGET_SERVER_URL", "http://127.0.0.1:8001")


def check_connection():
    """检查目标机服务是否可达，并返回是否连接成功。"""
    try:
        resp = requests.get(f"{BASE_URL}/docs", timeout=5)
        print(f"[连接] /docs 状态码: {resp.status_code}")
        return resp.status_code == 200
    except requests.exceptions.RequestException as e:
        print(f"[连接] 失败: {e}")
        return False


def check_screenshot():
    """调用截图接口，把返回的图片保存到当前目录并返回是否成功。"""
    try:
        resp = requests.get(f"{BASE_URL}/screenshot", timeout=30)
        resp.raise_for_status()
        data = resp.json()
        if data.get("status") == "success":
            img_bytes = base64.b64decode(data["image_base64"])
            with open("test_screenshot.png", "wb") as f:
                f.write(img_bytes)
            print(
                f"[截图] 成功，已保存 test_screenshot.png，大小 {len(img_bytes)} 字节"
            )
            return True
        else:
            print(f"[截图] 返回异常: {data}")
            return False
    except requests.exceptions.RequestException as e:
        print(f"[截图] 请求失败: {e}")
        return False


def check_execute():
    """调用动作执行接口发送一个鼠标移动动作，并返回是否成功。"""
    payload = {"action": {"type": "mouse_move", "x": 100, "y": 100}}
    try:
        resp = requests.post(f"{BASE_URL}/execute", json=payload, timeout=10)
        print(f"[执行] 状态码: {resp.status_code}, 响应: {resp.text}")
        return resp.status_code == 200
    except requests.exceptions.RequestException as e:
        print(f"[执行] 请求失败: {e}")
        return False


if __name__ == "__main__":
    print("=== 测试连接 ===")
    if not check_connection():
        print("服务不可达，后续测试跳过")
        exit(1)

    print("\n=== 测试截图 ===")
    check_screenshot()

    print("\n=== 测试执行动作 ===")
    check_execute()
