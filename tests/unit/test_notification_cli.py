"""站内通知交互的筛选、取消、确认、分页与角色菜单。"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.errors import NotFoundError
from src.errors.business import InputCancelled
from src.logic.notification_logic import NotificationLogic
from src.models.contracts import (
    Actor,
    NotificationQuery,
    NotificationReadResultView,
    NotificationView,
    Page,
    PageRequest,
)
from src.ui.cli.app import GymCLI, invoke_action
from src.ui.cli.handlers.notification import NotificationHandler
from src.ui.cli.menus import notification_menu


NOW = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)
MEMBER = Actor(account_id=1, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=20)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
RECEPTIONIST = Actor(account_id=5, role="receptionist", member_id=None, coach_id=None)


def notification(notification_id=7, **changes):
    fields = dict(
        id=notification_id, member_id=10, session_id=30, kind="waitlist_promoted",
        title="候补递补成功：私教体验",
        body="您候补的课次「私教体验」（课次编号 30，开始时刻 2026-12-01 08:00 UTC）已递补成功，系统已为您创建正式预约。",
        created_at=NOW, read_at=None,
    )
    return NotificationView(**{**fields, **changes})


def _input(monkeypatch, values):
    monkeypatch.setattr("builtins.input", Mock(side_effect=values))


def _handler(logic, actor=MEMBER):
    return NotificationHandler(logic, lambda: actor, timezone_name="Asia/Shanghai")


@pytest.mark.parametrize("actor,keys", [
    (MEMBER, ["1", "2", "3"]), (COACH, []), (ADMIN, []), (RECEPTIONIST, []),
])
def test_notification_menu_is_only_for_members(actor, keys):
    handler = _handler(Mock(spec=NotificationLogic), actor)
    items = notification_menu(handler)
    assert [item.key for item in items] == keys
    assert [item.action for item in items] == [handler.list_notifications, handler.mark_read, handler.mark_all_read][:len(keys)]
    assert len({item.operation for item in items}) == len(keys)


@pytest.mark.parametrize("answer,unread_only", [("y", True), ("n", False)])
def test_list_passes_unread_filter_and_keeps_it_across_pages(monkeypatch, capsys, answer, unread_only):
    queries = []

    def fetch(called_actor, query):
        assert called_actor == MEMBER
        queries.append(query)
        return Page(items=[notification(read_at=NOW if not unread_only else None)], total=21, page=query.paging.page, page_size=20)

    logic = Mock(spec=NotificationLogic, list_notifications=Mock(side_effect=fetch))
    _input(monkeypatch, [answer, "n", "p", "0"])
    _handler(logic).list_notifications()

    assert [(query.unread_only, query.paging) for query in queries] == [
        (unread_only, PageRequest(page=1, page_size=20)),
        (unread_only, PageRequest(page=2, page_size=20)),
        (unread_only, PageRequest(page=1, page_size=20)),
    ]
    output = capsys.readouterr().out
    assert "第 1/2 页，共 21 条" in output and "第 2/2 页，共 21 条" in output
    assert "课次编号：30" in output and "类型：候补递补成功" in output
    assert ("已读时刻：2026-11-30 16:00:00 +0800" in output) is (not unread_only)
    assert ("已读时刻：—" in output) is unread_only


def test_list_cancellation_never_calls_use_case(monkeypatch):
    logic = Mock(spec=NotificationLogic)
    _input(monkeypatch, ["q"])
    result = invoke_action(_handler(logic).list_notifications, operation="notification.list")
    assert result.action == "continue"
    logic.list_notifications.assert_not_called()


def test_list_empty_page(monkeypatch, capsys):
    logic = Mock(spec=NotificationLogic)
    logic.list_notifications.return_value = Page(items=[], total=0, page=1, page_size=20)
    _input(monkeypatch, ["y", "0"])
    _handler(logic).list_notifications()
    output = capsys.readouterr().out
    assert "第 1/1 页，共 0 条" in output and "暂无记录。" in output


def test_mark_read_passes_id_and_shows_local_time(monkeypatch, capsys):
    logic = Mock(spec=NotificationLogic)
    logic.mark_read.return_value = notification(read_at=NOW)
    _input(monkeypatch, ["7"])
    _handler(logic).mark_read()
    logic.mark_read.assert_called_once_with(MEMBER, 7)
    output = capsys.readouterr().out
    assert "编号：7" in output and "会员编号：10" in output and "课次编号：30" in output
    assert "标题：候补递补成功：私教体验" in output
    assert "创建时刻：2026-11-30 16:00:00 +0800" in output
    assert "已读时刻：2026-11-30 16:00:00 +0800" in output


def test_mark_read_rejects_out_of_range_input_then_cancels(monkeypatch, capsys):
    logic = Mock(spec=NotificationLogic)
    _input(monkeypatch, ["0", "-3", "abc", "q"])
    with pytest.raises(InputCancelled):
        _handler(logic).mark_read()
    logic.mark_read.assert_not_called()
    assert capsys.readouterr().out.count("请输入有效整数（最小 1）。") == 3


def test_mark_read_missing_notification_is_reported_without_crash(monkeypatch):
    logic = Mock(spec=NotificationLogic)
    logic.mark_read.side_effect = NotFoundError("通知不存在或不可见")
    _input(monkeypatch, ["999"])
    result = invoke_action(_handler(logic).mark_read, operation="notification.read", actor_id=MEMBER.account_id)
    assert (result.action, result.message) == ("continue", "通知不存在或不可见")
    logic.mark_read.assert_called_once_with(MEMBER, 999)


@pytest.mark.parametrize("answer", ["n", "q"])
def test_mark_all_read_needs_confirmation(monkeypatch, answer):
    logic = Mock(spec=NotificationLogic)
    _input(monkeypatch, [answer])
    if answer == "q":
        with pytest.raises(InputCancelled):
            _handler(logic).mark_all_read()
    else:
        _handler(logic).mark_all_read()
    logic.mark_all_read.assert_not_called()


def test_mark_all_read_shows_updated_count_in_local_time(monkeypatch, capsys):
    logic = Mock(spec=NotificationLogic)
    logic.mark_all_read.return_value = NotificationReadResultView(member_id=10, updated_count=2, read_at=NOW)
    _input(monkeypatch, ["y"])
    _handler(logic).mark_all_read()
    logic.mark_all_read.assert_called_once_with(MEMBER)
    output = capsys.readouterr().out
    assert "会员编号：10" in output and "本次标记已读数：2" in output
    assert "已读时刻：2026-11-30 16:00:00 +0800" in output


def test_cli_navigation_lists_reads_and_returns(monkeypatch, capsys):
    logic = Mock(spec=NotificationLogic)
    logic.list_notifications.return_value = Page(items=[notification()], total=1, page=1, page_size=20)
    logic.mark_read.return_value = notification(read_at=NOW)
    logic.mark_all_read.return_value = NotificationReadResultView(member_id=10, updated_count=1, read_at=NOW)
    handlers = SimpleNamespace(notification=_handler(logic), **{
        name: Mock() for name in (
            "member", "product", "course", "booking", "attendance", "review", "equipment",
            "measurement", "report", "auth", "recommendation",
        )
    })
    cli = GymCLI(handlers, lambda: MEMBER, lambda: None)
    _input(monkeypatch, ["11", "1", "n", "0", "2", "7", "3", "y", "0", "0"])

    assert cli.run() == 0

    output = capsys.readouterr().out
    assert "站内通知\n1 通知列表\n2 单条已读\n3 全部已读\n0 返回" in output
    assert "课次编号：30" in output and "本次标记已读数：1" in output
    logic.list_notifications.assert_called_once_with(MEMBER, NotificationQuery(unread_only=False))
    logic.mark_read.assert_called_once_with(MEMBER, 7)
    logic.mark_all_read.assert_called_once_with(MEMBER)


def test_cli_hides_notification_section_for_staff(monkeypatch, capsys):
    handlers = SimpleNamespace(notification=_handler(Mock(spec=NotificationLogic), COACH), **{
        name: Mock() for name in (
            "member", "product", "course", "booking", "attendance", "review", "equipment",
            "measurement", "report", "auth", "recommendation",
        )
    })
    cli = GymCLI(handlers, lambda: COACH, lambda: None)
    _input(monkeypatch, ["11", "0"])
    assert cli.run() == 0
    output = capsys.readouterr().out
    assert "站内通知" not in output and "选择无效，请重试。" in output
