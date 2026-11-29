"""ATT-02、ATT-03：消课与缺席处理的命令行确认提示、取消、错误输入与结果展示。"""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from src.errors import AuthenticationError, InvalidState, OutcomeUnknownError, StorageError
from src.models.contracts import (
    Actor, BookingView, CoachView, ConsumptionView, CourseView, RoomView, SessionView,
)
from src.ui.cli.app import invoke_action
from src.ui.cli.handlers.attendance import AttendanceHandler
from src.ui.cli.menus import attendance_menu


NOW = datetime(2026, 11, 8, 9, tzinfo=timezone.utc)
MEMBER = Actor(account_id=1, role="member", member_id=1, coach_id=None)
COACH = Actor(account_id=2, role="coach", member_id=None, coach_id=1)
DESK = Actor(account_id=3, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)


def _items(logic, actor=COACH):
    handler = AttendanceHandler(logic, lambda: actor, timezone_name="Asia/Shanghai")
    return {item.key: item for item in attendance_menu(handler)}


def _consumption():
    return ConsumptionView(id=5, booking_id=1, lesson_package_id=7, lessons_used=1, completed_at=NOW, operator_id=2)


def _booking():
    course = CourseView(
        id=1, name="私教", description=None, kind="private", duration_minutes=60,
        is_active=True, created_at=NOW, updated_at=NOW,
    )
    coach = CoachView(id=1, name="合成教练", phone=None, is_active=True, created_at=NOW, updated_at=NOW)
    room = RoomView(id=1, name="训练室", location=None, is_active=True, created_at=NOW, updated_at=NOW)
    session = SessionView(
        id=1, course=course, coach=coach, room=room, course_name="私教", kind="private", duration_minutes=60,
        starts_at=NOW - timedelta(hours=1), ends_at=NOW, capacity=1, occupied_count=0, available_count=1,
        status="scheduled", created_at=NOW, updated_at=NOW,
    )
    return BookingView(
        id=1, member_id=1, member_name="合成会员", lesson_package_id=7, session=session, status="no_show",
        booked_at=NOW - timedelta(days=1), checked_in_at=None, closed_at=NOW,
    )


@pytest.mark.parametrize("key, method", [("3", "complete"), ("4", "mark_no_show")])
@pytest.mark.parametrize("answers", [["q"], ["1", "q"], ["1", "n"]])
def test_cancel_or_decline_writes_nothing(monkeypatch, key, method, answers):
    logic = Mock()
    item = _items(logic)[key]
    monkeypatch.setattr("builtins.input", Mock(side_effect=answers))
    assert invoke_action(item.action, operation=item.operation).action == "continue"
    getattr(logic, method).assert_not_called()


@pytest.mark.parametrize("key, method", [("3", "complete"), ("4", "mark_no_show")])
def test_invalid_input_is_asked_again_before_writing(monkeypatch, capsys, key, method):
    logic = Mock()
    getattr(logic, method).return_value = _consumption() if method == "complete" else _booking()
    item = _items(logic)[key]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["abc", "0", "1", "maybe", "y"]))
    assert invoke_action(item.action, operation=item.operation).action == "continue"
    getattr(logic, method).assert_called_once_with(COACH, 1)
    output = capsys.readouterr().out
    assert output.count("请输入有效整数（最小 1）。") == 2
    assert "请输入 y 或 n。" in output


@pytest.mark.parametrize("key, method, required", [
    ("3", "complete", ["扣除 1 节", "不可更正"]),
    ("4", "mark_no_show", ["不扣除课节", "不可补签"]),
])
def test_confirm_prompt_states_cost_and_irreversibility(monkeypatch, key, method, required):
    logic = Mock()
    getattr(logic, method).return_value = _consumption() if method == "complete" else _booking()
    item = _items(logic)[key]
    read = Mock(side_effect=["1", "y"])
    monkeypatch.setattr("builtins.input", read)
    invoke_action(item.action, operation=item.operation)
    prompts = " ".join(call.args[0] for call in read.call_args_list)
    assert f"预约 1 消课" in prompts or f"预约 1 标记为缺席" in prompts
    for text in required:
        assert text in prompts


def test_complete_displays_consumption_in_store_timezone(monkeypatch, capsys):
    logic = Mock()
    logic.complete.return_value = _consumption()
    monkeypatch.setattr("builtins.input", Mock(side_effect=["1", "y"]))
    assert invoke_action(_items(logic)["3"].action, operation="attendance.complete").action == "continue"
    output = capsys.readouterr().out
    for line in (
        "编号：5", "预约编号：1", "私教课包编号：7", "扣除节数：1",
        "结算时刻：2026-11-08 17:00:00 +0800", "操作人编号：2",
    ):
        assert line in output


def test_no_show_displays_updated_booking(monkeypatch, capsys):
    logic = Mock()
    logic.mark_no_show.return_value = _booking()
    monkeypatch.setattr("builtins.input", Mock(side_effect=["1", "y"]))
    assert invoke_action(_items(logic)["4"].action, operation="attendance.noshow").action == "continue"
    output = capsys.readouterr().out
    assert "状态：缺席" in output
    assert "签到时刻：—" in output
    assert "结算时刻：2026-11-08 17:00:00 +0800" in output


@pytest.mark.parametrize("actor, keys", [(COACH, ["1", "2", "3", "4"]), (ADMIN, ["1", "2", "3", "4"]), (DESK, ["1"]), (MEMBER, ["1"])])
def test_menu_offers_settlement_only_to_coach_and_admin(actor, keys):
    items = _items(Mock(), actor)
    assert list(items) == keys
    if "3" in items:
        assert (items["3"].label, items["3"].operation) == ("办理消课", "attendance.complete")
        assert (items["4"].label, items["4"].operation) == ("标记缺席", "attendance.noshow")


@pytest.mark.parametrize("key, method, operation", [("3", "complete", "attendance.complete"), ("4", "mark_no_show", "attendance.noshow")])
@pytest.mark.parametrize("error, action, message", [
    (InvalidState("课次尚未结束，不能消课"), "continue", "课次尚未结束，不能消课"),
    (AuthenticationError("请重新登录"), "login", "请重新登录"),
    (StorageError("同一预约并发消课，请按预约编号核实结果"), "exit", "同一预约并发消课，请按预约编号核实结果"),
    (RuntimeError("internal details"), "exit", "操作失败，请联系维护人员检查。"),
    (OutcomeUnknownError("核实消课结果", record_id=1), "verify", "核实消课结果"),
])
def test_settlement_errors_route_through_shared_error_handler(monkeypatch, key, method, operation, error, action, message):
    logic = Mock()
    getattr(logic, method).side_effect = error
    monkeypatch.setattr("builtins.input", Mock(side_effect=["1", "y"]))
    result = invoke_action(_items(logic)[key].action, operation=operation)
    assert (result.message, result.action) == (message, action)
    assert "internal details" not in result.message
    if action == "verify":
        assert result.record_id == 1
