"""Planner / Verifier 与进度守卫、结束动作守卫的集成测试（使用假 LLM）。"""

import cv2
import numpy as np

import planner as planner_module
import verifier as verifier_module
from config import AgentConfig
from finish_guard import GoalCheckResult
from planner import build_planner_node
from schema import (
    ActionType,
    FinishAction,
    LastActionVerdict,
    LeftSingleClickAction,
    PlannerOutputSchema,
    TypeTextAction,
    VerifierOutputSchema,
)
from verifier import build_verifier_node


class _FakeStructured:
    def __init__(self, outputs):
        self._outputs = list(outputs)
        self.calls = []

    def invoke(self, llm_input):
        self.calls.append(llm_input)
        if not self._outputs:
            raise AssertionError("fake LLM has no output left")
        return self._outputs.pop(0)


class _FakeChat:
    outputs = []
    last_structured = None

    def __init__(self, **kwargs):
        pass

    def with_structured_output(self, schema):
        structured = _FakeStructured(_FakeChat.outputs)
        _FakeChat.last_structured = structured
        return structured


class _FakeFinishGuard:
    result = GoalCheckResult(goal_achieved=True)

    def __init__(self, cfg):
        self.cfg = cfg

    def check(self, **kwargs):
        return _FakeFinishGuard.result


def _png(color=0):
    image = np.full((100, 100, 3), color, dtype=np.uint8)
    ok, buffer = cv2.imencode(".png", image)
    assert ok
    return buffer.tobytes()


def _planner_state(**overrides):
    state = {
        "goal": "打开火狐浏览器并搜索python教程",
        "step": 2,
        "resized_screenshot": b"fake-png",
        "resize_info": {"resized_width": 1920, "resized_height": 1080},
        "window_info": {"title": "Program Manager", "os": "Windows-10"},
        "old_window_info": {"title": "Program Manager", "os": "Windows-10"},
        "elements": [],
        "history": [],
        "active_skills": [],
        "loaded_skill_names": [],
        "last_action_verdict": "no_change",
        "verification_reason": "屏幕几乎没有变化",
        "screen_state": "当前屏幕显示的是桌面背景，没有打开任何应用程序或浏览器。",
        "observed_no_change": True,
        "global_diff": {"changed_ratio": 0.0, "mean_diff": 0.0},
        "local_diff": {"changed_ratio": 0.0, "mean_diff": 0.0},
        "action": None,
        "executed_action": {"type": "left_single_click", "x": 45, "y": 292},
        "expected_screen_state": "Firefox 浏览器窗口打开",
        "repeat_count": 0,
        "guard_note": None,
    }
    state.update(overrides)
    return state


def _patch_planner(monkeypatch, outputs, finish_result):
    _FakeChat.outputs = outputs
    _FakeChat.last_structured = None
    _FakeFinishGuard.result = finish_result
    monkeypatch.setattr(planner_module, "ChatOpenAI", _FakeChat)
    monkeypatch.setattr(planner_module, "FinishGuard", _FakeFinishGuard)


def test_planner_upgrades_repeated_icon_click(monkeypatch):
    _patch_planner(
        monkeypatch,
        outputs=[
            PlannerOutputSchema(
                reasoning="重复点击桌面图标",
                action=LeftSingleClickAction(
                    type=ActionType.LEFT_SINGLE_CLICK, x=45, y=292
                ),
                expected_screen_state="Firefox 浏览器窗口打开",
            )
        ],
        finish_result=GoalCheckResult(goal_achieved=True),
    )

    node = build_planner_node(AgentConfig())
    result = node(
        _planner_state(
            elements=[
                {"element_id": 1, "type": "App Icon", "bbox": [19, 269, 80, 318]}
            ],
        )
    )

    assert result["action"]["type"] == "left_double_click"
    assert result["repeat_count"] == 1
    assert result["guard_note"]
    assert result["finished"] is False
    assert "窗口" in result["expected_screen_state"]


def test_planner_stops_after_second_no_change(monkeypatch):
    _patch_planner(
        monkeypatch,
        outputs=[
            PlannerOutputSchema(
                reasoning="再次重复",
                action=LeftSingleClickAction(
                    type=ActionType.LEFT_SINGLE_CLICK, x=45, y=292
                ),
                expected_screen_state="Firefox 浏览器窗口打开",
            )
        ],
        finish_result=GoalCheckResult(goal_achieved=True),
    )

    node = build_planner_node(AgentConfig())
    result = node(
        _planner_state(
            repeat_count=1,
            executed_action={"type": "left_double_click", "x": 50, "y": 294},
        )
    )

    assert result["finished"] is True
    assert result["goal_achieved"] is False
    assert "no_progress" in result["stop_reason"]


def test_planner_rejects_premature_finish(monkeypatch):
    _patch_planner(
        monkeypatch,
        outputs=[
            PlannerOutputSchema(
                reasoning="浏览器已打开，准备结束",
                action=FinishAction(type=ActionType.FINISH),
                expected_screen_state="Firefox 搜索页面",
            ),
            PlannerOutputSchema(
                reasoning="需要输入查询词",
                action=TypeTextAction(
                    type=ActionType.TYPE_TEXT,
                    x=500,
                    y=300,
                    text="python教程",
                ),
                expected_screen_state="搜索框中存在已输入的 python教程，屏幕上存在搜索结果列表",
            ),
        ],
        finish_result=GoalCheckResult(
            goal_achieved=False,
            missing="尚未输入查询词并提交搜索",
            reason="当前屏幕只有搜索框",
        ),
    )

    cfg = AgentConfig()
    cfg.planner_max_attempts = 2
    node = build_planner_node(cfg)
    result = node(
        _planner_state(
            step=8,
            last_action_verdict="success",
            observed_no_change=False,
            screen_state="Mozilla Firefox 窗口，搜索框中没有查询词。",
        )
    )

    assert result["action"]["type"] == "type_text"
    assert result["action"]["text"] == "python教程"
    assert result["finished"] is False
    assert result["goal_achieved"] is False
    # 第二次调用时应带上“结束动作被拒绝”的反馈
    second_call = _FakeChat.last_structured.calls[1]
    assert "结束动作被拒绝" in str(second_call[-1]["content"])


def test_planner_accepts_valid_finish(monkeypatch):
    _patch_planner(
        monkeypatch,
        outputs=[
            PlannerOutputSchema(
                reasoning="已出现搜索结果",
                action=FinishAction(type=ActionType.FINISH),
                expected_screen_state="屏幕上存在 python 教程的搜索结果列表",
            )
        ],
        finish_result=GoalCheckResult(goal_achieved=True, reason="搜索结果可见"),
    )

    node = build_planner_node(AgentConfig())
    result = node(_planner_state(step=3))

    assert result["finished"] is True
    assert result["goal_achieved"] is True
    assert result["stop_reason"] == "goal_achieved"


# ---------------------------------------------------------
# Verifier：客观差分修正 VLM 结论
# ---------------------------------------------------------
def _patch_verifier(monkeypatch, output):
    _FakeChat.outputs = [output]
    _FakeChat.last_structured = None
    monkeypatch.setattr(verifier_module, "ChatOpenAI", _FakeChat)


def _verifier_state(old_png, new_png, **overrides):
    state = {
        "goal": "打开火狐浏览器并搜索python教程",
        "step": 2,
        "action": {"type": "left_single_click", "x": 10, "y": 10},
        "executed_action": {"type": "left_single_click", "x": 10, "y": 10},
        "expected_screen_state": "Firefox 浏览器窗口打开",
        "old_resized_screenshot": old_png,
        "resized_screenshot": new_png,
        "resize_info": {"resized_width": 100, "resized_height": 100},
        "elements": [],
        "history": [],
        "window_info": {"title": "Program Manager", "os": "Windows-10"},
        "old_window_info": {"title": "Program Manager", "os": "Windows-10"},
        "guard_note": None,
    }
    state.update(overrides)
    return state


def test_verifier_overrides_false_success(monkeypatch):
    same = _png(0)
    _patch_verifier(
        monkeypatch,
        VerifierOutputSchema(
            screen_state="桌面背景",
            last_action_verdict=LastActionVerdict.SUCCESS,
            verification_reason="屏幕看起来与预期一致",
        ),
    )

    node = build_verifier_node(AgentConfig())
    result = node(_verifier_state(same, same))

    assert result["observed_no_change"] is True
    assert result["last_action_verdict"] == "no_change"
    assert "客观差分" in result["verification_reason"]
    assert result["history"][0]["observed_no_change"] is True


def test_verifier_overrides_false_no_change(monkeypatch):
    old_png = _png(0)
    new_png = _png(255)
    _patch_verifier(
        monkeypatch,
        VerifierOutputSchema(
            screen_state="Firefox 窗口",
            last_action_verdict=LastActionVerdict.NO_CHANGE,
            verification_reason="没有变化",
        ),
    )

    node = build_verifier_node(AgentConfig())
    result = node(_verifier_state(old_png, new_png))

    assert result["observed_no_change"] is False
    assert result["last_action_verdict"] == "unexpected_change"
