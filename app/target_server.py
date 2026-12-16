"""目标机 HTTP 服务：提供截图、前台窗口信息和动作执行接口。"""

import base64
import logging
import platform
from typing import Any, Dict

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from action_dispatcher import ActionDispatcher

try:
    import pygetwindow as gw
except Exception:
    gw = None

logger = logging.getLogger(__name__)

_TARGET_OS = platform.platform()

app = FastAPI()
dispatcher = ActionDispatcher()


class ActionRequest(BaseModel):
    """/execute 接口的请求体，action 为动作字典。"""

    action: Dict[str, Any]


@app.get("/window")
def get_window():
    """返回被操作电脑的前台窗口标题和操作系统，供 Agent 做技能检索。"""
    title = ""
    if gw is not None:
        try:
            win = gw.getActiveWindow()
            title = win.title if win is not None else ""
        except Exception as exc:
            logger.warning("get active window failed | %s", exc)

    return {
        "status": "success",
        "title": title,
        "os": _TARGET_OS,
    }


@app.get("/screenshot")
def get_screenshot():
    """截取当前屏幕并以 base64 返回 PNG 图片。"""
    try:
        result = dispatcher.dispatch({"type": "screenshot"})
        if result.get("type") == "image":
            img_base64 = base64.b64encode(result["data"]).decode("utf-8")
            return {"status": "success", "image_base64": img_base64}
        else:
            raise ValueError("Unexpected return type from dispatcher")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/execute")
def execute_action(req: ActionRequest):
    """执行单个鼠标/键盘动作；参数错误返回 400，其他异常返回 500。"""
    try:
        result = dispatcher.dispatch(req.action)
        return {"status": "success", "result": result}
    except TypeError as e:
        raise HTTPException(status_code=400, detail=f"invalid type: {str(e)}")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"invalid value: {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"execution error: {str(e)}")
