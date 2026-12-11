"""课程目录 CLI 交互：菜单结构、取消路径、确认拒绝、翻页与日期窗口转换。"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from src.errors import InvalidInputError, NotFoundError
from src.errors.business import InputCancelled
from src.logging import Operation
from src.models.contracts import (
    Actor, CoachView, CourseView, DateWindow, NamedQuery, Page, RoomView, SessionView,
)
from src.ui.cli import prompts
from src.ui.cli.handlers.course import CourseHandler
from src.ui.cli.menus import course_menu

NOW = datetime(2026, 12, 1, 3, 0, 0, tzinfo=timezone.utc)


def _actor(role="admin"):
    return Actor(account_id=1, role=role, member_id=None, coach_id=None)


def _coach_view(coach_id=7):
    return CoachView(id=coach_id, name="张教练", phone=None, is_active=True,
                     created_at=NOW, updated_at=NOW)


def _course_view(course_id=3):
    return CourseView(id=course_id, name="私教体验课", description=None, kind="private",
                      duration_minutes=60, is_active=True, created_at=NOW, updated_at=NOW)


def _room_view(room_id=5):
    return RoomView(id=room_id, name="一号房", location=None, is_active=True,
                    created_at=NOW, updated_at=NOW)


def _session_view(session_id=100):
    return SessionView(
        id=session_id, course=_course_view(), coach=_coach_view(), room=_room_view(),
        course_name="私教体验课", kind="private", duration_minutes=60,
        starts_at=datetime(2026, 12, 2, 4, tzinfo=timezone.utc),
        ends_at=datetime(2026, 12, 2, 5, tzinfo=timezone.utc),
        capacity=1, occupied_count=0, available_count=1, status="scheduled",
        created_at=NOW, updated_at=NOW,
    )


def _input(monkeypatch, values):
    monkeypatch.setattr("builtins.input", Mock(side_effect=values))


# ===== 菜单结构 =====
ADMIN_ITEMS = [
    ("1", "创建教练", "coach.create"), ("2", "按请求编号核实教练", "coach.query"),
    ("3", "修改教练", "coach.update"), ("4", "教练详情", "coach.query"),
    ("5", "教练列表", "coach.query"),
    ("6", "停用教练", "coach.deactivate"), ("7", "恢复教练", "coach.activate"),
    ("8", "创建课程模板", "course.create"), ("9", "修改课程模板", "course.update"),
    ("10", "课程模板详情", "course.query"), ("11", "课程模板列表", "course.query"),
    ("12", "归档课程模板", "course.deactivate"), ("13", "恢复课程模板", "course.activate"),
    ("14", "课次详情", "session.query"), ("15", "课表浏览", "session.query"),
    ("16", "新增场地", "room.create"), ("17", "修改场地", "room.update"),
    ("18", "场地详情", "room.query"), ("19", "场地列表", "room.query"),
    ("20", "停用场地", "room.deactivate"), ("21", "恢复场地", "room.activate"),
    ("22", "排课", "session.create"), ("23", "按请求编号核实课次", "session.query"),
    ("24", "结束课次", "session.complete"),
]

MEMBER_ITEMS = [
    ("1", "教练详情", "coach.query"), ("2", "教练列表", "coach.query"),
    ("3", "课程模板详情", "course.query"), ("4", "课程模板列表", "course.query"),
    ("5", "课次详情", "session.query"), ("6", "课表浏览", "session.query"),
    ("7", "场地详情", "room.query"), ("8", "场地列表", "room.query"),
]

# 教练在查询项之外多一个结束课次入口；会员与前台只有查询项。
COACH_ITEMS = MEMBER_ITEMS + [("9", "结束课次", "session.complete")]


def test_menu_labels_separate_template_and_session():
    """模板项带「课程模板」、课次项带「课次/课表」，两类文案不混用。"""
    handler = CourseHandler(Mock(), lambda: _actor("admin"), timezone_name="Asia/Shanghai")
    items = course_menu(handler)
    assert [(item.key, item.label) for item in items] == [
        (key, label) for key, label, _ in ADMIN_ITEMS
    ]
    labels = {item.label for item in items}
    assert "课程模板详情" in labels and "课次详情" in labels


def test_menu_operations_are_operation_members():
    """每个菜单项的 operation 都是 Operation 枚举成员，且 key 不重复。"""
    known = {op.value for op in Operation}
    for role in ("member", "coach", "receptionist", "admin"):
        handler = CourseHandler(Mock(), lambda role=role: _actor(role), timezone_name="Asia/Shanghai")
        items = course_menu(handler)
        assert all(item.operation in known for item in items), role
        assert len({item.key for item in items}) == len(items)


@pytest.mark.parametrize("role, expected", [
    ("admin", ADMIN_ITEMS),
    ("receptionist", MEMBER_ITEMS),
    ("coach", COACH_ITEMS),
    ("member", MEMBER_ITEMS),
])
def test_menu_items_follow_role(role, expected):
    handler = CourseHandler(Mock(), lambda: _actor(role), timezone_name="Asia/Shanghai")
    items = course_menu(handler)
    assert [(item.key, item.label, item.operation) for item in items] == expected


def test_menu_active_items_call_handler_with_direction():
    """停用/恢复菜单项分别以 False/True 调用同一处理器。"""
    calls = []
    handler = CourseHandler(Mock(), lambda: _actor("admin"), timezone_name="Asia/Shanghai")
    handler.set_coach_active = lambda is_active: calls.append(("coach", is_active))
    handler.set_course_active = lambda is_active: calls.append(("course", is_active))
    handler.set_room_active = lambda is_active: calls.append(("room", is_active))
    for item in course_menu(handler):
        if item.label.startswith(("停用", "恢复", "归档")):
            item.action()
    assert calls == [
        ("coach", False), ("coach", True), ("course", False),
        ("course", True), ("room", False), ("room", True),
    ]


# ===== 取消与确认拒绝 =====
@pytest.mark.parametrize("answers", [["q"], ["1", "q"], ["1", "张教练", "q"]])
def test_cancel_create_coach_does_not_call_logic(monkeypatch, answers):
    logic = Mock()
    handler = CourseHandler(logic, lambda: _actor(), timezone_name="Asia/Shanghai")
    _input(monkeypatch, answers)
    with pytest.raises(InputCancelled):
        handler.create_coach()
    logic.create_coach.assert_not_called()


def test_declining_confirmation_does_not_create_coach(monkeypatch):
    logic = Mock()
    handler = CourseHandler(logic, lambda: _actor(), timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["张教练", "", "n"])
    handler.create_coach()
    logic.create_coach.assert_not_called()


def test_create_coach_collects_and_calls_logic(monkeypatch, capsys):
    logic = Mock()
    logic.create_coach.return_value = _coach_view()
    actor = _actor()
    handler = CourseHandler(logic, lambda: actor, timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["  张教练  ", " 13800 ", "y"])
    handler.create_coach()
    called_actor, data, request_id = logic.create_coach.call_args.args
    assert called_actor == actor
    assert data.name == "张教练"
    assert data.phone == "13800"
    assert request_id == str(uuid.UUID(request_id))
    assert "编号：7" in capsys.readouterr().out


def test_create_coach_prints_request_id_after_confirmation_before_submit(monkeypatch, capsys):
    """请求编号在确认之后生成、在提交之前已打印：用户否认时不留作废编号，提交结果未知时用户已握有核实凭据。"""
    import re

    logic = Mock()
    handler = CourseHandler(logic, lambda: _actor(), timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["张教练", "", "y"])

    # 确认提问与提交两处都用替身截取当时的标准输出，钉住「编号在确认之后、提交之前打印」。
    snapshots: dict[str, str] = {}

    def confirm_snapshot(message):
        snapshots["confirm"] = capsys.readouterr().out
        return True

    def create_snapshot(actor, data, request_id):
        snapshots["submit"] = capsys.readouterr().out
        return _coach_view()

    monkeypatch.setattr(prompts, "prompt_confirm", confirm_snapshot)
    logic.create_coach.side_effect = create_snapshot
    handler.create_coach()

    assert "请求编号" not in snapshots["confirm"]
    printed = re.search(r"本次教练建档请求编号：([0-9a-f-]{36})", snapshots["submit"])
    assert printed is not None
    assert "如提交后未显示结果，请用该编号在课程菜单中核实。" in snapshots["submit"]
    assert logic.create_coach.call_args.args[2] == printed.group(1)
    # 提交后的输出里有教练视图（姓名）。
    assert "张教练" in capsys.readouterr().out


def test_create_coach_declined_confirmation_prints_no_request_id(monkeypatch, capsys):
    """拒绝确认时不生成、不打印请求编号，也不提交。"""
    logic = Mock()
    handler = CourseHandler(logic, lambda: _actor(), timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["张教练", "", "n"])
    handler.create_coach()
    assert "请求编号" not in capsys.readouterr().out
    logic.create_coach.assert_not_called()


def test_get_coach_by_request_prompts_and_prints_view(monkeypatch, capsys):
    logic = Mock()
    logic.get_coach_by_request.return_value = _coach_view()
    actor = _actor()
    handler = CourseHandler(logic, lambda: actor, timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"])
    handler.get_coach_by_request()
    called_actor, request_id = logic.get_coach_by_request.call_args.args
    assert called_actor == actor
    assert request_id == "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"
    assert "张教练" in capsys.readouterr().out


def test_create_course_writes_private_kind_and_duration_bound(monkeypatch):
    logic = Mock()
    logic.create_course.return_value = _course_view()
    handler = CourseHandler(logic, lambda: _actor(), timezone_name="Asia/Shanghai")
    # 时长 0 与 151 被提示重输，151 后输入合法值 60。
    _input(monkeypatch, ["体验课", "", "0", "151", "60", "y"])
    handler.create_course()
    _, data = logic.create_course.call_args.args
    assert data.kind == "private"
    assert data.duration_minutes == 60


def test_set_coach_active_confirm_rejected(monkeypatch):
    logic = Mock()
    handler = CourseHandler(logic, lambda: _actor(), timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["7", "n"])
    handler.set_coach_active(False)
    logic.set_coach_active.assert_not_called()


def test_set_coach_active_confirms_and_calls_logic(monkeypatch, capsys):
    logic = Mock()
    logic.set_coach_active.return_value = _coach_view()
    handler = CourseHandler(logic, lambda: _actor(), timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["7", "y"])
    handler.set_coach_active(False)
    assert logic.set_coach_active.call_args.args[1:] == (7, False)
    assert "编号：7" in capsys.readouterr().out


# ===== 列表翻页 =====
def test_list_coaches_uses_browse_pages(monkeypatch):
    actor = _actor("admin")
    queries = []

    def fetch(called_actor, query):
        assert called_actor == actor
        queries.append(query)
        return Page(items=[_coach_view()], total=21, page=query.paging.page, page_size=20)

    logic = Mock(list_coaches=Mock(side_effect=fetch))
    handler = CourseHandler(logic, lambda: actor, timezone_name="Asia/Shanghai")
    # 关键词留空；管理员筛选启用状态 → 只看启用；翻页 n/p/0。
    _input(monkeypatch, ["", "y", "y", "n", "p", "0"])
    handler.list_coaches()
    assert [query.paging.page for query in queries] == [1, 2, 1]
    assert all(query.keyword == "" for query in queries)
    assert all(query.is_active is True for query in queries)


def test_list_coaches_non_admin_skips_active_filter(monkeypatch):
    actor = _actor("member")
    logic = Mock(list_coaches=Mock(return_value=Page(items=[], total=0, page=1, page_size=20)))
    handler = CourseHandler(logic, lambda: actor, timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["张", "0"])
    handler.list_coaches()
    query = logic.list_coaches.call_args.args[1]
    assert query.keyword == "张"
    assert query.is_active is None


def test_list_empty_page_prints_placeholder(monkeypatch, capsys):
    logic = Mock(list_coaches=Mock(return_value=Page(items=[], total=0, page=1, page_size=20)))
    handler = CourseHandler(logic, lambda: _actor("member"), timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["", "0"])
    handler.list_coaches()
    assert "暂无记录。" in capsys.readouterr().out


# ===== 详情与错误 =====
def test_get_coach_prompts_id_and_prints_view(monkeypatch, capsys):
    logic = Mock()
    logic.get_coach.return_value = _coach_view()
    handler = CourseHandler(logic, lambda: _actor(), timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["7"])
    handler.get_coach()
    assert logic.get_coach.call_args.args[1:] == (7,)
    out = capsys.readouterr().out
    assert "张教练" in out
    # 启用状态在详情输出中清晰可见。
    assert "启用：是" in out


def test_get_session_prompts_id_and_prints_view(monkeypatch, capsys):
    logic = Mock()
    logic.get_session.return_value = _session_view()
    handler = CourseHandler(logic, lambda: _actor("member"), timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["100"])
    handler.get_session()
    assert logic.get_session.call_args.args[1:] == (100,)
    assert "编号：100" in capsys.readouterr().out


def test_missing_course_prints_not_found(monkeypatch):
    """logic 抛 NotFoundError 时经 invoke_action 返回安全消息，由菜单层打印。"""
    from src.ui.cli.app import invoke_action
    from src.ui.cli.menus import MenuItem

    logic = Mock()
    logic.get_course.side_effect = NotFoundError("课程模板不存在")
    handler = CourseHandler(logic, lambda: _actor(), timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["9"])
    item = MenuItem(
        key="9", label="课程模板详情", operation=Operation.COURSE_QUERY.value, action=handler.get_course,
    )
    result = invoke_action(item.action, operation=item.operation, actor_id=1)
    assert result.action == "continue"
    assert "课程模板不存在" in result.message


# ===== 场地详情 + 课次日期窗口 =====
def test_get_room_with_date_lists_sessions(monkeypatch):
    actor = _actor()
    logic = Mock()
    logic.get_room.return_value = _room_view()
    queries = []

    def fetch(called_actor, query):
        queries.append(query)
        return Page(items=[_session_view()], total=1, page=1, page_size=20)

    logic.list_sessions = Mock(side_effect=fetch)
    handler = CourseHandler(logic, lambda: actor, timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["5", "y", "2026-12-02", "0"])
    handler.get_room()
    assert logic.get_room.call_args.args[1:] == (5,)
    query = queries[0]
    assert query.room_id == 5
    # 门店本地 2026-12-02 的 [00:00, 次日 00:00) 换算为 UTC 窗口。
    assert query.window.start == datetime(2026, 12, 1, 16, tzinfo=timezone.utc)
    assert query.window.end == datetime(2026, 12, 2, 16, tzinfo=timezone.utc)


def test_get_room_declining_session_view_only_shows_detail(monkeypatch):
    logic = Mock()
    logic.get_room.return_value = _room_view()
    handler = CourseHandler(logic, lambda: _actor(), timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["5", "n"])
    handler.get_room()
    logic.get_room.assert_called_once()
    logic.list_sessions.assert_not_called()


# ===== 课表浏览 =====
def test_list_sessions_filters_reach_logic_between_pages(monkeypatch):
    actor = _actor("receptionist")
    queries = []

    def fetch(called_actor, query):
        queries.append(query)
        return Page(items=[_session_view()], total=41, page=query.paging.page, page_size=20)

    logic = Mock(list_sessions=Mock(side_effect=fetch))
    handler = CourseHandler(logic, lambda: actor, timezone_name="Asia/Shanghai")
    # 日期范围 2026-12-01（含）到 2026-12-03（不含），教练与场地都筛选。
    _input(monkeypatch, [
        "y", "2026-12-01", "2026-12-03", "y", "7", "y", "5", "n", "p", "0",
    ])
    handler.list_sessions()
    assert [query.paging.page for query in queries] == [1, 2, 1]
    first = queries[0]
    assert first.coach_id == 7
    assert first.room_id == 5
    # 本地 12-01 00:00 到 12-03 00:00 的 UTC 窗口。
    assert first.window == DateWindow(
        start=datetime(2026, 11, 30, 16, tzinfo=timezone.utc),
        end=datetime(2026, 12, 2, 16, tzinfo=timezone.utc),
    )
    # 翻页沿用同一筛选。
    assert all(query.window == first.window for query in queries)


def test_list_sessions_member_is_not_asked_for_filters(monkeypatch):
    actor = _actor("member")
    logic = Mock(list_sessions=Mock(return_value=Page(items=[], total=0, page=1, page_size=20)))
    handler = CourseHandler(logic, lambda: actor, timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["n", "0"])
    handler.list_sessions()
    query = logic.list_sessions.call_args.args[1]
    assert query.coach_id is None
    assert query.room_id is None
    assert query.window is None


# ===== 日期上界 =====
def test_list_sessions_end_date_at_upper_bound_accepted(monkeypatch):
    """范围终点只用当天 00:00（不含）：9999-12-31 不计算次日，正常建窗。"""
    actor = _actor("member")
    logic = Mock(list_sessions=Mock(return_value=Page(items=[], total=0, page=1, page_size=20)))
    handler = CourseHandler(logic, lambda: actor, timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["y", "2026-12-01", "9999-12-31", "0"])
    handler.list_sessions()
    query = logic.list_sessions.call_args.args[1]
    assert query.window.start == datetime(2026, 11, 30, 16, tzinfo=timezone.utc)
    assert query.window.end == datetime(9999, 12, 30, 16, tzinfo=timezone.utc)


def test_get_room_max_date_reports_input_error(monkeypatch):
    """单日窗口需要次日 00:00：9999-12-31 没有次日，按输入错误提示而不是退出 CLI。"""
    from src.ui.cli.app import invoke_action

    logic = Mock()
    logic.get_room.return_value = _room_view()
    handler = CourseHandler(logic, lambda: _actor(), timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["5", "y", "9999-12-31"])
    result = invoke_action(handler.get_room, operation=Operation.ROOM_QUERY.value, actor_id=1)
    assert result.action == "continue"
    assert "日期超出可查询范围" in result.message
    logic.list_sessions.assert_not_called()


def test_get_room_max_date_raises_invalid_input_at_handler(monkeypatch):
    """处理器层直接抛 InvalidInputError：越界日期是可重输的输入错误，不是未知异常。"""
    logic = Mock()
    logic.get_room.return_value = _room_view()
    handler = CourseHandler(logic, lambda: _actor(), timezone_name="Asia/Shanghai")
    _input(monkeypatch, ["5", "y", "9999-12-31"])
    with pytest.raises(InvalidInputError, match="日期超出可查询范围"):
        handler.get_room()
