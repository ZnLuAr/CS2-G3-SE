"""排课与收尾的 CLI 交互：排课输入与请求编号、按编号核实、结束课次确认与菜单可见性。

prompts 用真实函数配合内置 input 替身，Logic 用 Mock；业务规则由服务层单元与
MySQL 集成用例验证，这里只验证采集、调用与展示。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from src.errors import NotFoundError
from src.errors.business import InputCancelled
from src.logging import Operation
from src.models.contracts import (
    Actor, CoachView, CourseView, NamedQuery, Page, RoomView, SessionInput, SessionView,
)
from src.ui.cli.handlers.course import CourseHandler
from src.ui.cli.menus import course_menu

NOW = datetime(2026, 12, 1, 3, 0, 0, tzinfo=timezone.utc)
STARTS_UTC = datetime(2026, 12, 20, 2, 0, tzinfo=timezone.utc)   # 上海 12-20 10:00
ENDS_UTC = datetime(2026, 12, 20, 3, 0, tzinfo=timezone.utc)     # 上海 12-20 11:00


def _actor(role="admin"):
    return Actor(account_id=1, role=role, member_id=None, coach_id=None)


def _coach_view(coach_id=20):
    return CoachView(id=coach_id, name="张教练", phone=None, is_active=True,
                     created_at=NOW, updated_at=NOW)


def _course_view(course_id=1):
    return CourseView(id=course_id, name="私教体验课", description=None, kind="private",
                      duration_minutes=60, is_active=True, created_at=NOW, updated_at=NOW)


def _room_view(room_id=5):
    return RoomView(id=room_id, name="一号房", location=None, is_active=True,
                    created_at=NOW, updated_at=NOW)


def _session_view(status="scheduled", available_count=1):
    return SessionView(
        id=100, course=_course_view(), coach=_coach_view(), room=_room_view(),
        course_name="私教体验课", kind="private", duration_minutes=60,
        starts_at=STARTS_UTC, ends_at=ENDS_UTC,
        capacity=1, occupied_count=0, available_count=available_count, status=status,
        created_at=NOW, updated_at=NOW,
    )


def _empty_page():
    return Page(items=[], total=0, page=1, page_size=20)


def _handler(logic, role="admin") -> CourseHandler:
    return CourseHandler(logic, lambda: _actor(role), timezone_name="Asia/Shanghai")


def _input(monkeypatch, values):
    monkeypatch.setattr("builtins.input", Mock(side_effect=values))


def _listing_logic(create_result):
    """目录列表返回空页、create_session 返回预设结果的 Logic 替身。"""
    logic = Mock()
    logic.list_courses.return_value = _empty_page()
    logic.list_coaches.return_value = _empty_page()
    logic.list_rooms.return_value = _empty_page()
    logic.create_session.return_value = create_result
    return logic


# ===== 排课 =====
CREATE_INPUTS = ["1", "20", "5", "2026-12-20 10:00", "2026-12-20 11:00"]


def test_create_session_prompts_and_prints_request_id(monkeypatch, capsys):
    logic = _listing_logic(_session_view())
    _input(monkeypatch, CREATE_INPUTS)

    _handler(logic).create_session()

    out = capsys.readouterr().out
    # 提交前打印请求编号并附核实提示；结果用课次详情展示。
    assert "本次排课请求编号：" in out
    assert "核实" in out
    assert "私教体验课" in out
    assert "可选课程模板" in out and "可选教练" in out and "可选场地" in out

    assert logic.create_session.call_count == 1
    actor, data, request_id = logic.create_session.call_args[0]
    assert actor == _actor("admin")
    assert data == SessionInput(course_id=1, coach_id=20, room_id=5,
                                starts_at=STARTS_UTC, ends_at=ENDS_UTC)
    # 请求编号是处理器生成的标准 UUID，不是用户输入。
    assert str(uuid.UUID(request_id)) == request_id
    # 三个参考列表都按启用条目查询（第一页 20 条）。
    for name in ("list_courses", "list_coaches", "list_rooms"):
        query = getattr(logic, name).call_args[0][1]
        assert isinstance(query, NamedQuery) and query.is_active is True
        assert query.paging.page == 1 and query.paging.page_size == 20


def test_create_session_cancel_writes_nothing(monkeypatch, capsys):
    for step, values in enumerate(CREATE_INPUTS):
        logic = _listing_logic(_session_view())
        cancelled_inputs = CREATE_INPUTS[:step] + ["q"]
        _input(monkeypatch, cancelled_inputs)
        with pytest.raises(InputCancelled):
            _handler(logic).create_session()
        logic.create_session.assert_not_called()
        capsys.readouterr()


# ===== 按请求编号核实 =====
def test_get_session_by_request_flow(monkeypatch, capsys):
    rid = str(uuid.uuid4())
    logic = Mock()
    logic.get_session_by_request.return_value = _session_view()
    _input(monkeypatch, [rid])

    _handler(logic).get_session_by_request()

    out = capsys.readouterr().out
    assert "私教体验课" in out
    actor, request_id = logic.get_session_by_request.call_args[0]
    assert actor == _actor("admin")
    assert request_id == rid


def test_get_session_by_request_not_found_propagates(monkeypatch):
    logic = Mock()
    logic.get_session_by_request.side_effect = NotFoundError("该请求编号没有对应的课次结果")
    _input(monkeypatch, ["00000000-0000-0000-0000-000000000000"])

    with pytest.raises(NotFoundError) as ctx:
        _handler(logic).get_session_by_request()
    assert str(ctx.value) == "该请求编号没有对应的课次结果"


# ===== 结束课次 =====
def test_complete_session_shows_view_and_confirms(monkeypatch, capsys):
    logic = Mock()
    logic.get_session.return_value = _session_view(status="scheduled", available_count=1)
    logic.complete_session.return_value = _session_view(status="completed", available_count=0)
    _input(monkeypatch, ["100", "y"])

    _handler(logic).complete_session()

    out = capsys.readouterr().out
    # 确认前展示当前课次，结束后再次展示（可用名额为 0）。
    assert out.count("可用名额") == 2
    assert "0" in out
    assert logic.get_session.call_args[0] == (_actor("admin"), 100)
    assert logic.complete_session.call_args[0] == (_actor("admin"), 100)


def test_complete_session_decline_skips_logic(monkeypatch, capsys):
    logic = Mock()
    logic.get_session.return_value = _session_view()
    _input(monkeypatch, ["100", "n"])

    _handler(logic).complete_session()

    capsys.readouterr()
    logic.complete_session.assert_not_called()


# ===== 菜单可见性 =====
_NEW_LABELS = {"排课", "按请求编号核实课次", "结束课次"}


@pytest.mark.parametrize("role, visible_labels", [
    ("admin", {"排课", "按请求编号核实课次", "结束课次"}),
    ("coach", {"结束课次"}),
    ("receptionist", set()),
    ("member", set()),
])
def test_course_menu_items_by_role(role, visible_labels):
    """排课与核实只对 admin；结束课次对 admin 与 coach；其余角色三项都不可见。"""
    handler = CourseHandler(Mock(), lambda: _actor(role), timezone_name="Asia/Shanghai")
    labels = {item.label for item in course_menu(handler)}
    assert labels & _NEW_LABELS == visible_labels


def test_course_menu_new_items_operations_and_actions():
    handler = CourseHandler(Mock(), lambda: _actor("admin"), timezone_name="Asia/Shanghai")
    items = {item.key: item for item in course_menu(handler)}
    assert items["21"].operation == Operation.SESSION_CREATE.value
    assert items["21"].action == handler.create_session
    assert items["22"].operation == Operation.SESSION_QUERY.value
    assert items["22"].action == handler.get_session_by_request
    assert items["23"].operation == Operation.SESSION_COMPLETE.value
    assert items["23"].action == handler.complete_session
    coach_handler = CourseHandler(Mock(), lambda: _actor("coach"), timezone_name="Asia/Shanghai")
    coach_items = {item.key: item for item in course_menu(coach_handler)}
    assert coach_items["9"].operation == Operation.SESSION_COMPLETE.value
    assert coach_items["9"].action == coach_handler.complete_session
