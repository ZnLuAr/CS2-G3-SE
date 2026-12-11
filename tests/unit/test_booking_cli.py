"""BOOK-01～05 与 COURSE-03 的命令行交互测试：采集步骤、请求编号提示、菜单角色过滤与脱敏。

logic 用 Mock 替身；输入用 builtins.input 的脚本序列，请求编号固定以便断言。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from src.models.contracts import (
    Actor,
    BookingInput,
    BookingView,
    CoachView,
    CourseView,
    Page,
    RoomView,
    SessionView,
)
from src.logging import Operation
from src.ui.cli.app import invoke_action
from src.ui.cli.handlers.booking import BookingHandler
from src.ui.cli.menus import booking_menu

NOW = datetime(2026, 11, 8, 8, tzinfo=timezone.utc)
FIXED_RID = "11111111-2222-3333-4444-555555555555"

MEMBER = Actor(account_id=11, role="member", member_id=1, coach_id=None)
COACH = Actor(account_id=13, role="coach", member_id=None, coach_id=1)
DESK = Actor(account_id=15, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=16, role="admin", member_id=None, coach_id=None)


def _session_view(session_id=1, status="scheduled") -> SessionView:
    course = CourseView(
        id=1, name="私教", description=None, kind="private", duration_minutes=60,
        is_active=True, created_at=NOW, updated_at=NOW,
    )
    coach = CoachView(id=1, name="合成教练", phone=None, is_active=True, created_at=NOW, updated_at=NOW)
    room = RoomView(id=1, name="训练室", location=None, is_active=True, created_at=NOW, updated_at=NOW)
    return SessionView(
        id=session_id, course=course, coach=coach, room=room, course_name="私教",
        kind="private", duration_minutes=60, starts_at=NOW, ends_at=NOW + timedelta(hours=1),
        capacity=1, occupied_count=0, available_count=1, status=status,
        created_at=NOW, updated_at=NOW,
    )


def _booking_view(booking_id=1, status="reserved", closed_at=None) -> BookingView:
    return BookingView(
        id=booking_id, member_id=1, member_name="合成会员", lesson_package_id=16,
        session=_session_view(), status=status,
        booked_at=NOW - timedelta(days=1), checked_in_at=None, closed_at=closed_at,
    )


def _empty_page() -> Page:
    return Page(items=[], total=0, page=1, page_size=20)


def _handler(logic, actor=MEMBER) -> BookingHandler:
    course = Mock()
    course.list_sessions.return_value = _empty_page()
    course.get_session.return_value = _session_view()
    # 权益入口按 src/app.py 装配传入；预约流程不再调用它，只保留构造参数。
    entitlement = Mock()
    return BookingHandler(
        logic, lambda: actor, course, entitlement, timezone_name="Asia/Shanghai",
    )


def _items(logic, actor=MEMBER) -> dict[str, object]:
    handler = _handler(logic, actor)
    return {item.key: item for item in booking_menu(handler)}


@pytest.fixture
def fixed_uuid(monkeypatch):
    monkeypatch.setattr(
        "src.ui.cli.handlers.booking.uuid.uuid4", lambda: FIXED_RID,
    )


# ===== 创建预约 =====


def test_book_member_uses_own_profile_and_prints_request_id(monkeypatch, capsys, fixed_uuid):
    logic = Mock()
    logic.book.return_value = _booking_view()
    item = _items(logic, MEMBER)["1"]
    read = Mock(side_effect=["1", "16"])
    monkeypatch.setattr("builtins.input", read)

    assert invoke_action(item.action, operation=item.operation).action == "continue"

    logic.book.assert_called_once_with(
        MEMBER, BookingInput(member_id=1, session_id=1, lesson_package_id=16), FIXED_RID,
    )
    # 会员身份只被询问课次与课包两次，不询问会员编号。
    assert read.call_count == 2
    output = capsys.readouterr().out
    assert f"本次预约请求编号：{FIXED_RID}" in output
    assert "请用该编号在预约菜单中核实" in output
    assert "状态：已预约" in output


def test_book_receptionist_prompts_member_id(monkeypatch, capsys, fixed_uuid):
    logic = Mock()
    logic.book.return_value = _booking_view()
    item = _items(logic, DESK)["1"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["2", "1", "16"]))

    assert invoke_action(item.action, operation=item.operation).action == "continue"

    logic.book.assert_called_once_with(
        DESK, BookingInput(member_id=2, session_id=1, lesson_package_id=16), FIXED_RID,
    )
    assert "会员编号" in capsys.readouterr().out


@pytest.mark.parametrize("answers", [["q"], ["1", "q"]])
def test_book_cancelled_input_writes_nothing(monkeypatch, answers):
    logic = Mock()
    item = _items(logic, MEMBER)["1"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=answers))

    # 取消输入被边界吞掉回到菜单（操作结果为 continue），业务未被调用。
    invoke_action(item.action, operation=item.operation)
    logic.book.assert_not_called()


def test_book_session_list_error_propagates_and_skips_booking(monkeypatch):
    """课次参考列表查询抛出的异常不被预约入口吞掉：直接传出且不提交预约。"""
    logic = Mock()
    course = Mock()
    course.list_sessions.side_effect = NotImplementedError("课次列表未交付")
    handler = BookingHandler(
        logic, lambda: MEMBER, course, Mock(), timezone_name="Asia/Shanghai",
    )
    item = {entry.key: entry for entry in booking_menu(handler)}["1"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["1", "16"]))

    # invoke_action 对 NotImplementedError 原样抛出，不落错误处理。
    with pytest.raises(NotImplementedError):
        invoke_action(item.action, operation=item.operation)

    logic.book.assert_not_called()


# ===== 取消预约 =====


def test_cancel_shows_view_and_confirms_before_submit(monkeypatch, capsys, fixed_uuid):
    logic = Mock()
    logic.get_booking.return_value = _booking_view()
    logic.cancel.return_value = _booking_view(status="cancelled", closed_at=NOW)
    item = _items(logic, MEMBER)["2"]
    read = Mock(side_effect=["7", "y"])
    monkeypatch.setattr("builtins.input", read)

    assert invoke_action(item.action, operation=item.operation).action == "continue"

    logic.get_booking.assert_called_once_with(MEMBER, 7)
    logic.cancel.assert_called_once_with(MEMBER, 7, FIXED_RID)
    # 确认提示是 input 的询问文本；先展示预约再请求确认，取消后展示新状态。
    prompts_seen = " ".join(call.args[0] for call in read.call_args_list)
    assert "确认取消该预约？" in prompts_seen
    output = capsys.readouterr().out
    assert f"本次取消请求编号：{FIXED_RID}" in output
    assert "状态：已预约" in output
    assert "状态：已取消" in output


@pytest.mark.parametrize("answers", [["7", "n"], ["7", "q"], ["q"]])
def test_cancel_declined_or_cancelled_writes_nothing(monkeypatch, answers):
    logic = Mock()
    logic.get_booking.return_value = _booking_view()
    item = _items(logic, MEMBER)["2"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=answers))

    invoke_action(item.action, operation=item.operation)
    logic.cancel.assert_not_called()


# ===== 预约详情与核实 =====


def test_get_booking_flow(monkeypatch, capsys):
    logic = Mock()
    logic.get_booking.return_value = _booking_view()
    item = _items(logic, MEMBER)["3"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["3"]))

    assert invoke_action(item.action, operation=item.operation).action == "continue"

    logic.get_booking.assert_called_once_with(MEMBER, 3)
    assert "状态：已预约" in capsys.readouterr().out


def test_get_booking_by_request_flow(monkeypatch, capsys):
    logic = Mock()
    logic.get_booking_by_request.return_value = _booking_view()
    item = _items(logic, MEMBER)["4"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=[FIXED_RID]))

    assert invoke_action(item.action, operation=item.operation).action == "continue"

    logic.get_booking_by_request.assert_called_once_with(MEMBER, FIXED_RID)
    assert "状态：已预约" in capsys.readouterr().out


# ===== 预约列表 =====


def test_list_bookings_staff_filters_and_browse_pages(monkeypatch, capsys):
    logic = Mock()
    logic.list_bookings.return_value = _empty_page()
    item = _items(logic, DESK)["5"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["2", "", "", "0"]))

    assert invoke_action(item.action, operation=item.operation).action == "continue"

    query = logic.list_bookings.call_args[0][1]
    assert query.member_id == 2
    assert query.session_id is None
    assert query.status is None
    assert query.paging.page_size == 20
    assert "暂无记录。" in capsys.readouterr().out


def test_list_bookings_member_is_not_asked_for_member_id(monkeypatch):
    logic = Mock()
    logic.list_bookings.return_value = _empty_page()
    item = _items(logic, MEMBER)["5"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["", "", "0"]))

    assert invoke_action(item.action, operation=item.operation).action == "continue"

    query = logic.list_bookings.call_args[0][1]
    assert query.member_id is None


def test_list_bookings_status_filter_is_passed_through(monkeypatch):
    logic = Mock()
    logic.list_bookings.return_value = _empty_page()
    item = _items(logic, DESK)["5"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["", "", "cancelled", "0"]))

    assert invoke_action(item.action, operation=item.operation).action == "continue"

    query = logic.list_bookings.call_args[0][1]
    assert query.status == "cancelled"


def test_list_bookings_output_has_no_sensitive_fields(monkeypatch, capsys):
    logic = Mock()
    logic.list_bookings.return_value = Page(
        items=[_booking_view()], total=1, page=1, page_size=20,
    )
    item = _items(logic, DESK)["5"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["", "", "", "0"]))

    assert invoke_action(item.action, operation=item.operation).action == "continue"

    output = capsys.readouterr().out
    assert "电话" not in output
    assert "体测" not in output
    assert "会员编号：1" in output
    assert "合成会员" in output


# ===== 取消课次（仅管理员） =====


def test_cancel_session_confirms_scope_and_displays_result(monkeypatch, capsys, fixed_uuid):
    logic = Mock()
    logic.cancel_session.return_value = _session_view(status="cancelled")
    course = Mock()
    course.get_session.return_value = _session_view()
    entitlement = Mock()
    handler = BookingHandler(logic, lambda: ADMIN, course, entitlement, timezone_name="Asia/Shanghai")
    item = {entry.key: entry for entry in booking_menu(handler)}["6"]
    read = Mock(side_effect=["1", "y"])
    monkeypatch.setattr("builtins.input", read)

    assert invoke_action(item.action, operation=item.operation).action == "continue"

    logic.cancel_session.assert_called_once_with(ADMIN, 1, FIXED_RID)
    prompts_seen = " ".join(call.args[0] for call in read.call_args_list)
    assert "将同时取消其全部预约并释放课包占用" in prompts_seen
    output = capsys.readouterr().out
    assert f"本次取消课次请求编号：{FIXED_RID}" in output
    # 核实提示指向能查到取消课次记录的入口：课程菜单的「按请求编号核实课次」。
    assert "课程菜单的「按请求编号核实课次」" in output
    assert "状态：已取消" in output


def test_cancel_session_declined_writes_nothing(monkeypatch):
    logic = Mock()
    handler = _handler(logic, ADMIN)
    item = {entry.key: entry for entry in booking_menu(handler)}["6"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["1", "n"]))

    invoke_action(item.action, operation=item.operation)
    logic.cancel_session.assert_not_called()


# ===== 菜单角色过滤 =====


@pytest.mark.parametrize("actor,keys", [
    (MEMBER, {"1", "2", "3", "4", "5"}),
    (DESK, {"1", "2", "3", "4", "5"}),
    (ADMIN, {"1", "2", "3", "4", "5", "6"}),
    (COACH, {"3", "4", "5"}),
])
def test_booking_menu_items_by_role(actor, keys):
    handler = _handler(Mock(), actor)
    items = booking_menu(handler)
    assert {item.key for item in items} == keys


def test_booking_menu_operations_are_logging_enums():
    logic = Mock()
    handler = _handler(logic, ADMIN)
    items = booking_menu(handler)
    expected = {
        "1": Operation.BOOKING_CREATE.value,
        "2": Operation.BOOKING_CANCEL.value,
        "3": Operation.BOOKING_QUERY.value,
        "4": Operation.BOOKING_QUERY.value,
        "5": Operation.BOOKING_QUERY.value,
        "6": Operation.SESSION_CANCEL.value,
    }
    for item in items:
        assert item.operation == expected[item.key]
