"""BOOK-01～05 与 COURSE-03 的命令行交互测试：采集步骤、请求编号提示、菜单角色过滤与脱敏。

候补的命令行入口（满员后加入、退出、详情、核实、列表与人数）的用例也放在这里。
logic 用 Mock 替身；输入用 builtins.input 的脚本序列，请求编号固定以便断言。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from src.errors import CapacityExceeded, ErrorResult, NotFoundError, ScheduleConflict
from src.models.contracts import (
    Actor,
    BookingInput,
    BookingView,
    CoachView,
    CourseView,
    Page,
    PageRequest,
    RoomView,
    SessionView,
    WaitlistInput,
    WaitlistQuery,
    WaitlistSummaryView,
    WaitlistView,
)
from src.logging import Operation
from src.ui.cli import formatters
from src.ui.cli.app import invoke_action
from src.ui.cli.handlers.booking import BookingHandler
from src.ui.cli.menus import booking_menu

NOW = datetime(2026, 11, 8, 8, tzinfo=timezone.utc)
FIXED_RID = "11111111-2222-3333-4444-555555555555"
WAITLIST_RID = "5c1d0e2a-7b3f-4c8e-9a6d-1f2e3d4c5b6a"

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


def _waitlist_view(
    entry_id=21, status="waiting", closed_at=None, booking_id=None, queue_position=None,
) -> WaitlistView:
    """候补替身返回的视图：排队中的候补默认排在第 2 位，其余状态没有队列位置。"""
    if status != "waiting":
        queue_position = None
    elif queue_position is None:
        queue_position = 2
    return WaitlistView(
        id=entry_id, member_id=1, session_id=1, lesson_package_id=16, status=status,
        booking_id=booking_id, joined_at=NOW, closed_at=closed_at, queue_position=queue_position,
    )


def _handler(logic, actor=MEMBER) -> BookingHandler:
    course = Mock()
    course.list_sessions.return_value = _empty_page()
    course.get_session.return_value = _session_view()
    # 权益入口按 src/app.py 装配传入；预约流程不再调用它，只保留构造参数。
    entitlement = Mock()
    return BookingHandler(
        logic, lambda: actor, course, entitlement, timezone_name="Asia/Shanghai",
    )


def _items(logic, actor=MEMBER, course=None) -> dict[str, object]:
    if course is None:
        handler = _handler(logic, actor)
    else:
        handler = BookingHandler(
            logic, lambda: actor, course, Mock(), timezone_name="Asia/Shanghai",
        )
    return {item.key: item for item in booking_menu(handler)}


@pytest.fixture
def fixed_uuid(monkeypatch):
    monkeypatch.setattr(
        "src.ui.cli.handlers.booking.uuid.uuid4", lambda: FIXED_RID,
    )


@pytest.fixture
def boundary(monkeypatch):
    """替换操作边界的错误处理：记录到达边界的异常，用例不去写日志。"""
    handled = Mock(return_value=ErrorResult(message="已交给操作边界", action="continue"))
    monkeypatch.setattr("src.ui.cli.app.handle_error", handled)
    return handled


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


# ===== 课次满员后加入候补（两步） =====


def test_book_full_session_confirm_joins_waitlist_with_new_request_id(
    monkeypatch, capsys, boundary,
):
    """预约因课次满员失败后经确认加入候补：候补用新的请求编号，会员、课次与课包沿用。"""
    logic = Mock()
    logic.book.side_effect = CapacityExceeded("该课次已满")
    logic.join_waitlist.return_value = _waitlist_view()
    item = _items(logic, MEMBER)["1"]
    read = Mock(side_effect=["1", "16", "y"])
    monkeypatch.setattr("builtins.input", read)
    monkeypatch.setattr(
        "src.ui.cli.handlers.booking.uuid.uuid4",
        Mock(side_effect=[FIXED_RID, WAITLIST_RID]),
    )

    invoke_action(item.action, operation=item.operation)

    boundary.assert_not_called()
    logic.book.assert_called_once_with(
        MEMBER, BookingInput(member_id=1, session_id=1, lesson_package_id=16), FIXED_RID,
    )
    logic.join_waitlist.assert_called_once_with(
        MEMBER, WaitlistInput(member_id=1, session_id=1, lesson_package_id=16), WAITLIST_RID,
    )
    # 满员之后才询问是否加入候补。
    assert read.call_args_list[2].args[0].startswith("是否加入候补队列？")
    output = capsys.readouterr().out
    assert output.index(f"本次预约请求编号：{FIXED_RID}") < output.index("该课次已满。")
    # 候补请求编号与核实提示照预约的写法，随后打印候补详情。
    assert f"本次候补请求编号：{WAITLIST_RID}" in output
    assert "请用该编号在预约菜单中核实" in output
    assert "候补编号：21" in output
    assert "状态：排队中" in output


@pytest.mark.parametrize("answer", ["n", "q"])
def test_book_full_session_declined_writes_nothing(monkeypatch, capsys, boundary, answer):
    """拒绝加入或取消输入：不提交候补，也不生成候补请求编号。"""
    logic = Mock()
    logic.book.side_effect = CapacityExceeded("该课次已满")
    item = _items(logic, MEMBER)["1"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["1", "16", answer]))

    invoke_action(item.action, operation=item.operation)

    boundary.assert_not_called()
    logic.join_waitlist.assert_not_called()
    output = capsys.readouterr().out
    assert "该课次已满。" in output
    assert "候补请求编号" not in output


def test_book_other_failure_does_not_offer_waitlist(monkeypatch, capsys, boundary):
    """预约因其他原因失败：异常交给操作边界，不询问也不提交候补。"""
    logic = Mock()
    logic.book.side_effect = ScheduleConflict("该会员在该时段已有其他预约")
    item = _items(logic, MEMBER)["1"]
    read = Mock(side_effect=["1", "16"])
    monkeypatch.setattr("builtins.input", read)

    invoke_action(item.action, operation=item.operation)

    assert isinstance(boundary.call_args.args[0], ScheduleConflict)
    assert read.call_count == 2
    logic.join_waitlist.assert_not_called()
    assert "该课次已满。" not in capsys.readouterr().out


def test_book_join_waitlist_failure_reaches_boundary(monkeypatch, capsys, boundary):
    """候补这一步失败：异常同样交给操作边界，预约没有被提交，也不打印候补详情。"""
    logic = Mock()
    logic.book.side_effect = CapacityExceeded("该课次已满")
    logic.join_waitlist.side_effect = ScheduleConflict("该会员在该时段已有其他预约")
    item = _items(logic, MEMBER)["1"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["1", "16", "y"]))

    invoke_action(item.action, operation=item.operation)

    assert isinstance(boundary.call_args.args[0], ScheduleConflict)
    assert "候补编号：" not in capsys.readouterr().out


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


# ===== 退出候补 =====


def test_leave_waitlist_shows_view_and_confirms_before_submit(monkeypatch, capsys, boundary):
    logic = Mock()
    logic.get_waitlist.return_value = _waitlist_view()
    logic.leave_waitlist.return_value = _waitlist_view(status="cancelled", closed_at=NOW)
    item = _items(logic, MEMBER)["7"]
    read = Mock(side_effect=["21", "y"])
    monkeypatch.setattr("builtins.input", read)

    invoke_action(item.action, operation=item.operation)

    boundary.assert_not_called()
    logic.get_waitlist.assert_called_once_with(MEMBER, 21)
    # 退出不带请求编号。
    logic.leave_waitlist.assert_called_once_with(MEMBER, 21)
    prompts_seen = " ".join(call.args[0] for call in read.call_args_list)
    assert "确认退出该候补？" in prompts_seen
    output = capsys.readouterr().out
    # 先展示当前记录再请求确认，退出后展示新状态；退出前的展示不附课次摘要。
    assert "状态：排队中" in output
    assert "状态：已退出" in output
    assert "请求编号" not in output
    assert "课次：" not in output


@pytest.mark.parametrize("answers", [["21", "n"], ["21", "q"], ["q"]])
def test_leave_waitlist_declined_or_cancelled_writes_nothing(monkeypatch, boundary, answers):
    logic = Mock()
    logic.get_waitlist.return_value = _waitlist_view()
    item = _items(logic, MEMBER)["7"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=answers))

    invoke_action(item.action, operation=item.operation)

    boundary.assert_not_called()
    logic.leave_waitlist.assert_not_called()


# ===== 候补详情与核实（候补详情之后组合打印课次摘要） =====


@pytest.mark.parametrize("key,method,answers,argument", [
    ("8", "get_waitlist", ["21"], 21),
    ("9", "get_waitlist_by_request", [FIXED_RID], FIXED_RID),
], ids=["detail", "by_request"])
def test_get_waitlist_prints_session_summary_after_waitlist(
    monkeypatch, capsys, boundary, key, method, answers, argument,
):
    """课次详情可见：先打印候补详情，再打印课次摘要。"""
    logic = Mock()
    course = Mock()
    course.get_session.return_value = _session_view()
    getattr(logic, method).return_value = _waitlist_view()
    item = _items(logic, MEMBER, course)[key]
    monkeypatch.setattr("builtins.input", Mock(side_effect=answers))

    invoke_action(item.action, operation=item.operation)

    boundary.assert_not_called()
    getattr(logic, method).assert_called_once_with(MEMBER, argument)
    course.get_session.assert_called_once_with(MEMBER, 1)
    output = capsys.readouterr().out
    assert output.index("候补编号：21") < output.index("课次：") < output.index("开始时刻：")


@pytest.mark.parametrize("key,method,answers", [
    ("8", "get_waitlist", ["21"]),
    ("9", "get_waitlist_by_request", [FIXED_RID]),
], ids=["detail", "by_request"])
def test_get_waitlist_prints_waitlist_only_when_session_not_visible(
    monkeypatch, capsys, boundary, key, method, answers,
):
    """课次详情对会员不可见（已开课或已取消）：只打印候补详情，不报错也不另加提示。"""
    logic = Mock()
    course = Mock()
    course.get_session.side_effect = NotFoundError("课次不存在")
    getattr(logic, method).return_value = _waitlist_view()
    item = _items(logic, MEMBER, course)[key]
    monkeypatch.setattr("builtins.input", Mock(side_effect=answers))

    invoke_action(item.action, operation=item.operation)

    boundary.assert_not_called()
    course.get_session.assert_called_once_with(MEMBER, 1)
    output = capsys.readouterr().out
    assert "候补编号：21" in output
    assert "状态：排队中" in output
    assert "课次：" not in output
    assert "开始时刻" not in output
    assert "课次不存在" not in output


def test_get_waitlist_session_other_errors_reach_boundary(monkeypatch, boundary):
    """课次详情的其他异常原样穿出到操作边界。"""
    logic = Mock()
    logic.get_waitlist.return_value = _waitlist_view()
    course = Mock()
    course.get_session.side_effect = RuntimeError("课次查询失败")
    item = _items(logic, MEMBER, course)["8"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["21"]))

    invoke_action(item.action, operation=item.operation)

    assert isinstance(boundary.call_args.args[0], RuntimeError)


@pytest.mark.parametrize("status,word,position,booking,closed", [
    ("waiting", "排队中", "第 2 位", "-", "-"),
    ("promoted", "已转正", "-", "7", "2026-11-08 16:00"),
    ("cancelled", "已退出", "-", "-", "2026-11-08 16:00"),
    ("closed", "已关闭", "-", "-", "2026-11-08 16:00"),
])
def test_format_waitlist_shows_status_position_and_minute_times(
    status, word, position, booking, closed,
):
    """状态显示中文说明；队列位置只在排队中、转正预约编号只在已转正时显示。"""
    view = _waitlist_view(
        status=status, booking_id=None if booking == "-" else int(booking),
        closed_at=None if closed == "-" else NOW,
    )

    output = formatters.format_waitlist(view, timezone_name="Asia/Shanghai")

    assert f"状态：{word}" in output
    assert f"队列位置：{position}" in output
    assert f"转正预约编号：{booking}" in output
    assert f"关闭时刻：{closed}" in output
    # 时刻由 UTC 转门店时区，展示到分钟：不带秒，也不带时区后缀。
    assert "加入时刻：2026-11-08 16:00" in output
    assert "16:00:00" not in output
    assert "+0800" not in output
    assert "电话" not in output


# ===== 候补列表 =====


def test_list_waitlist_staff_filters_and_browse_pages(monkeypatch, capsys, boundary):
    logic = Mock()
    logic.list_waitlist.return_value = _empty_page()
    item = _items(logic, DESK)["10"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["2", "3", "waiting", "0"]))

    invoke_action(item.action, operation=item.operation)

    boundary.assert_not_called()
    logic.list_waitlist.assert_called_once_with(
        DESK,
        WaitlistQuery(
            member_id=2, session_id=3, status="waiting",
            paging=PageRequest(page=1, page_size=20),
        ),
    )
    output = capsys.readouterr().out
    assert "第 1/1 页，共 0 条" in output
    assert "暂无记录。" in output


def test_list_waitlist_member_is_not_asked_for_member_id(monkeypatch, boundary):
    """会员不采集会员编号，查询范围由服务强制收口到本人。"""
    logic = Mock()
    logic.list_waitlist.return_value = _empty_page()
    item = _items(logic, MEMBER)["10"]
    read = Mock(side_effect=["", "", "0"])
    monkeypatch.setattr("builtins.input", read)

    invoke_action(item.action, operation=item.operation)

    boundary.assert_not_called()
    prompts_seen = " ".join(call.args[0] for call in read.call_args_list)
    assert read.call_count == 3
    assert "会员编号" not in prompts_seen
    logic.list_waitlist.assert_called_once_with(
        MEMBER,
        WaitlistQuery(
            member_id=None, session_id=None, status=None,
            paging=PageRequest(page=1, page_size=20),
        ),
    )


def test_list_waitlist_output_is_a_table_without_sensitive_fields(monkeypatch, capsys, boundary):
    logic = Mock()
    logic.list_waitlist.return_value = Page(
        items=[
            _waitlist_view(21),
            _waitlist_view(22, status="promoted", closed_at=NOW, booking_id=7),
        ],
        total=2, page=1, page_size=20,
    )
    item = _items(logic, DESK)["10"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["", "", "", "0"]))

    invoke_action(item.action, operation=item.operation)

    boundary.assert_not_called()
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        "第 1/1 页，共 2 条",
        "候补编号 / 会员 / 课次 / 课包 / 状态 / 队列位置 / 加入时刻",
        "21 / 1 / 1 / 16 / 排队中 / 第 2 位 / 2026-11-08 16:00",
        "22 / 1 / 1 / 16 / 已转正 / - / 2026-11-08 16:00",
    ]
    assert "电话" not in "\n".join(lines)


# ===== 候补人数（教练与管理员） =====


def test_get_waitlist_summary_flow(monkeypatch, capsys, boundary):
    logic = Mock()
    logic.get_waitlist_summary.return_value = WaitlistSummaryView(session_id=1, waiting_count=3)
    item = _items(logic, COACH)["11"]
    monkeypatch.setattr("builtins.input", Mock(side_effect=["1"]))

    invoke_action(item.action, operation=item.operation)

    boundary.assert_not_called()
    logic.get_waitlist_summary.assert_called_once_with(COACH, 1)
    # 只有一行人数，不附课次摘要。
    assert capsys.readouterr().out.splitlines() == [
        "课次 1 当前候补人数：3（按加入先后排序）",
    ]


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
    # 确认提问同时说明会关闭该课次的候补。
    assert "关闭该课次的候补" in prompts_seen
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
    (MEMBER, {"1", "2", "3", "4", "5", "7", "8", "9", "10"}),
    (DESK, {"1", "2", "3", "4", "5", "7", "8", "9", "10"}),
    (ADMIN, {str(number) for number in range(1, 12)}),
    (COACH, {"3", "4", "5", "11"}),
])
def test_booking_menu_items_by_role(actor, keys):
    handler = _handler(Mock(), actor)
    items = booking_menu(handler)
    assert {item.key for item in items} == keys
    # 菜单项按键从小到大显示。
    assert [item.key for item in items] == sorted(keys, key=int)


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
        "7": Operation.WAITLIST_LEAVE.value,
        "8": Operation.WAITLIST_QUERY.value,
        "9": Operation.WAITLIST_QUERY.value,
        "10": Operation.WAITLIST_QUERY.value,
        "11": Operation.WAITLIST_QUERY.value,
    }
    assert {item.key for item in items} == set(expected)
    for item in items:
        assert item.operation == expected[item.key]


@pytest.mark.parametrize("actor,visible", [
    (MEMBER, {"7", "8", "9", "10"}),
    (DESK, {"7", "8", "9", "10"}),
    (ADMIN, {"7", "8", "9", "10", "11"}),
    (COACH, {"11"}),
])
def test_booking_menu_waitlist_entries_are_bound_to_their_handlers(actor, visible):
    """候补的五个入口只在给定角色里出现，并各自绑定对应的处理器方法。"""
    methods = {
        "7": "leave_waitlist", "8": "get_waitlist", "9": "get_waitlist_by_request",
        "10": "list_waitlist", "11": "get_waitlist_summary",
    }
    handler = _handler(Mock(), actor)
    actions = {item.key: item.action for item in booking_menu(handler)}

    assert {key for key in actions if key in methods} == visible
    for key in visible:
        assert actions[key] == getattr(handler, methods[key])
