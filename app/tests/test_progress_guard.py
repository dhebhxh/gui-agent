"""progress_guard 单测。

覆盖日志暴露的几类问题：
- 目标身份要容忍坐标抖动，优先使用 element_id；
- 客观差分必须优先于 VLM 的文字结论；
- 桌面图标第一次重复单击要升级为双击，第二次仍无变化要停止；
- 换目标要清零重复计数，避免误伤新策略。
"""

from progress_guard import (
    GuardResult,
    apply_objective_verdict,
    detect_no_change,
    find_target_element,
    guard_action,
    is_desktop_icon,
    is_no_change,
    resolve_target_coordinates,
    target_key,
)


def _icon(element_id=None, bbox=None, element_type=None):
    return {
        "element_id": element_id,
        "type": element_type,
        "bbox": list(bbox) if bbox is not None else None,
    }


def test_target_key_tolerates_small_coordinate_jitter():
    assert target_key({"x": 830, "y": 38}) == target_key({"x": 832, "y": 40})


def test_target_key_prefers_element_id():
    by_id = target_key(
        {"type": "left_single_click", "x": 10, "y": 20, "target_id": 7}
    )
    assert by_id == ("id", 7)


def test_is_no_change_uses_both_diffs():
    unchanged = {"changed_ratio": 0.0, "mean_diff": 0.0}
    changed = {"changed_ratio": 0.3, "mean_diff": 12.0}

    assert is_no_change(unchanged, unchanged) is True
    assert is_no_change(changed, changed) is False
    assert is_no_change(changed, unchanged) is False
    assert is_no_change(None, None) is None


def test_find_target_element_returns_smallest_containing_box():
    small = _icon(2, (820, 20, 860, 60))
    large = _icon(1, (700, 0, 900, 100))

    assert find_target_element({"x": 830, "y": 38}, [large, small])["element_id"] == 2


def test_find_target_element_by_target_id():
    first = _icon(1)
    second = _icon(2, (100, 100, 160, 160))

    assert find_target_element({"target_id": 2}, [first, second])["element_id"] == 2


def test_resolve_target_coordinates_overrides_model_coordinates():
    element = _icon(3, (780, 10, 840, 70))

    resolved = resolve_target_coordinates(
        # 模型给出的坐标完全不准确；应被吸附到元素中心。
        {"type": "left_single_click", "x": 1, "y": 1, "target_id": 3},
        [element],
    )

    assert resolved["x"] == 810
    assert resolved["y"] == 40


def test_resolve_target_coordinates_keeps_coords_without_element():
    action = {"type": "left_single_click", "x": 123, "y": 456}
    resolved = resolve_target_coordinates(action, [])
    assert resolved == action


def test_desktop_icon_excludes_taskbar():
    # 桌面左侧的图标
    assert is_desktop_icon(_icon(bbox=(100, 600, 160, 660))) is True

    # 底部任务栏图标：底边进入屏幕底部 6% 区域
    assert is_desktop_icon(_icon(bbox=(1000, 1010, 1080, 1080))) is False

    # 按钮不是桌面图标
    assert is_desktop_icon(_icon(element_type="Button")) is False


def test_first_repeated_icon_click_is_upgraded_to_double_click():
    element = _icon(bbox=(780, 10, 840, 70))

    result = guard_action(
        proposed_action={"type": "left_single_click", "x": 810, "y": 40},
        last_action={"type": "left_single_click", "x": 810, "y": 40},
        last_verdict="no_change",
        observed_no_change=True,
        previous_repeat_count=0,
        target_element=element,
    )

    assert isinstance(result, GuardResult)
    assert result.stop is False
    assert result.repeat_count == 1
    assert result.upgraded_to_double_click is True
    assert result.action["type"] == "left_double_click"


def test_taskbar_icon_is_not_upgraded():
    taskbar_icon = _icon(bbox=(1000, 1010, 1080, 1080))

    result = guard_action(
        proposed_action={"type": "left_single_click", "x": 1040, "y": 1040},
        last_action={"type": "left_single_click", "x": 1040, "y": 1040},
        last_verdict="no_change",
        observed_no_change=True,
        target_element=taskbar_icon,
    )

    assert result.upgraded_to_double_click is False
    assert result.action["type"] == "left_single_click"


def test_second_no_change_on_same_target_stops_the_run():
    action = {"type": "left_double_click", "x": 810, "y": 40}

    result = guard_action(
        proposed_action=action,
        last_action=action,
        last_verdict="no_change",
        observed_no_change=True,
        previous_repeat_count=1,
        max_repeats=2,
    )

    assert result.stop is True
    assert result.repeat_count == 2
    assert "no_progress" in result.stop_reason


def test_changing_target_resets_the_repeat_counter():
    result = guard_action(
        proposed_action={"type": "left_single_click", "x": 300, "y": 600},
        last_action={"type": "left_single_click", "x": 810, "y": 40},
        last_verdict="no_change",
        observed_no_change=True,
        previous_repeat_count=5,
    )

    assert result.repeat_count == 0
    assert result.stop is False


def test_objective_change_takes_precedence_over_llm_verdict():
    # If pixels changed, an LLM "no_change" must not trigger the stop.
    result = guard_action(
        proposed_action={"type": "left_single_click", "x": 810, "y": 40},
        last_action={"type": "left_single_click", "x": 810, "y": 40},
        last_verdict="no_change",
        observed_no_change=False,
        previous_repeat_count=5,
    )

    assert result.repeat_count == 0
    assert result.stop is False


# ---------------------------------------------------------
# 额外覆盖：Verifier 的客观结论修正
# ---------------------------------------------------------
def test_apply_objective_verdict_blocks_false_success():
    verdict, note = apply_objective_verdict("success", True)
    assert verdict == "no_change"
    assert note


def test_apply_objective_verdict_marks_unexpected_change():
    verdict, note = apply_objective_verdict("no_change", False)
    assert verdict == "unexpected_change"
    assert note


def test_apply_objective_verdict_keeps_consistent_verdict():
    verdict, note = apply_objective_verdict("success", False)
    assert verdict == "success"
    assert note == ""


def test_detect_no_change_uses_window_title():
    unchanged = {"changed_ratio": 0.0, "mean_diff": 0.0}

    # 像素差分虽然很小，但前台窗口从桌面变成了 Firefox，属于有变化。
    assert (
        detect_no_change(
            unchanged,
            unchanged,
            old_window={"title": "Program Manager"},
            new_window={"title": "Mozilla Firefox"},
        )
        is False
    )
    assert (
        detect_no_change(
            unchanged,
            unchanged,
            old_window={"title": "Mozilla Firefox"},
            new_window={"title": "Mozilla Firefox"},
        )
        is True
    )
