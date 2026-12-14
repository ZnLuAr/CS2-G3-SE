"""会员 CLI 交互：建档、详情、列表筛选、修改、归档恢复与按请求编号核实。

Logic 用替身记录调用；输入用 monkeypatch 模拟，输出用 capsys 断言。
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from src.models.contracts import Actor, MemberInput, MemberQuery, MemberView, Page
from src.ui.cli.handlers.member import MemberHandler
from src.ui.cli.menus import member_menu

NOW = datetime(2026, 10, 23, 3, 0, 0, tzinfo=timezone.utc)


def _actor(role="receptionist"):
    return Actor(account_id=1, role=role, member_id=None, coach_id=None)


def _view(member_id=7, status="active", archived_at=None):
    return MemberView(
        id=member_id, name="张三", phone="13800000000", status=status,
        archived_at=archived_at, created_at=NOW, updated_at=NOW,
    )


def _input(monkeypatch, values):
    monkeypatch.setattr("builtins.input", Mock(side_effect=values))


def _handler(logic, role="receptionist"):
    actor = _actor(role)
    return MemberHandler(logic, lambda: actor, timezone_name="Asia/Shanghai")


def test_create_prints_request_id_and_member_view(monkeypatch, capsys):
    calls = []
    logic = Mock()
    logic.create_member.side_effect = lambda actor, data, request_id: (
        calls.append((actor, data, request_id)) or _view()
    )
    handler = _handler(logic)
    _input(monkeypatch, ["张三", "13800000000", "y"])

    handler.create()

    actor, data, request_id = calls[0]
    assert (data.name, data.phone) == ("张三", "13800000000")
    # 请求编号是标准小写 UUID，界面在提交前打印出来供核实。
    assert len(request_id) == 36 and request_id == request_id.lower()
    assert request_id.count("-") == 4
    out = capsys.readouterr().out
    assert f"本次请求编号：{request_id}" in out
    assert "编号：7" in out


def test_create_repeats_on_blank_name(monkeypatch, capsys):
    calls = []
    logic = Mock()
    logic.create_member.side_effect = lambda actor, data, request_id: (
        calls.append((data, request_id)) or _view()
    )
    handler = _handler(logic)
    _input(monkeypatch, ["", "张三", "", "y"])

    handler.create()

    assert len(calls) == 1
    assert calls[0][0].name == "张三"
    assert calls[0][0].phone is None
    assert "此项不能为空" in capsys.readouterr().out


def test_create_confirm_no_leaves_no_call(monkeypatch):
    logic = Mock()
    handler = _handler(logic)
    _input(monkeypatch, ["张三", "", "n"])

    handler.create()

    assert not logic.mock_calls


def test_show_prints_details_and_pending_entries_hint(monkeypatch, capsys):
    logic = Mock(get_member=Mock(return_value=_view()))
    handler = _handler(logic)
    _input(monkeypatch, ["7"])

    handler.show()

    logic.get_member.assert_called_once_with(_actor(), 7)
    out = capsys.readouterr().out
    assert "编号：7" in out and "状态：有效" in out
    assert "查询入口将随对应功能开放" in out


def test_list_uses_filters_and_browse_pages(monkeypatch, capsys):
    queries = []
    logic = Mock()
    logic.list_members.side_effect = lambda actor, query: (
        queries.append(query) or Page(items=[], total=0, page=query.paging.page, page_size=20)
    )
    handler = _handler(logic)
    _input(monkeypatch, ["7", "张", "2", "0"])

    handler.list()

    assert [query.paging.page for query in queries] == [1]
    query = queries[0]
    assert (query.member_id, query.keyword, query.status) == (7, "张", "archived")
    assert "暂无记录。" in capsys.readouterr().out


def test_list_filters_kept_between_pages(monkeypatch, capsys):
    queries = []
    logic = Mock()
    logic.list_members.side_effect = lambda actor, query: (
        queries.append(query) or Page(items=[_view()], total=21, page=query.paging.page, page_size=20)
    )
    handler = _handler(logic)
    _input(monkeypatch, ["", "", "0", "n", "0"])

    handler.list()

    assert [query.paging.page for query in queries] == [1, 2]
    assert all(query.member_id is None and query.keyword == "" and query.status is None for query in queries)
    assert "编号：7" in capsys.readouterr().out


def test_list_member_role_skips_member_id_prompt(monkeypatch, capsys):
    queries = []
    logic = Mock()
    logic.list_members.side_effect = lambda actor, query: (
        queries.append(query) or Page(items=[], total=0, page=1, page_size=20)
    )
    handler = _handler(logic, role="member")
    _input(monkeypatch, ["", "0", "0"])

    handler.list()

    assert queries[0].member_id is None
    assert "会员身份仅查询本人档案" in capsys.readouterr().out


def test_edit_shows_current_then_submits_full_input(monkeypatch, capsys):
    logic = Mock()
    logic.get_member.return_value = _view()
    logic.update_member.return_value = _view(member_id=7)
    handler = _handler(logic)
    _input(monkeypatch, ["7", "李四", "13900000000", "y"])

    handler.edit()

    logic.get_member.assert_called_once_with(_actor(), 7)
    logic.update_member.assert_called_once_with(_actor(), 7, MemberInput(name="李四", phone="13900000000"))
    assert "编号：7" in capsys.readouterr().out


def test_edit_cancel_does_not_call_update(monkeypatch):
    logic = Mock()
    logic.get_member.return_value = _view()
    handler = _handler(logic)
    _input(monkeypatch, ["7", "李四", "", "n"])

    handler.edit()

    logic.get_member.assert_called_once()
    assert logic.update_member.call_count == 0


def test_set_active_archive_flow(monkeypatch, capsys):
    logic = Mock()
    logic.set_member_status.return_value = _view(status="archived", archived_at=NOW)
    handler = _handler(logic, role="admin")
    _input(monkeypatch, ["7", "1", "y"])

    handler.set_active()

    logic.set_member_status.assert_called_once_with(_actor(role="admin"), 7, "archived")
    assert "状态：已归档" in capsys.readouterr().out


def test_set_active_restore_flow(monkeypatch):
    logic = Mock()
    logic.set_member_status.return_value = _view()
    handler = _handler(logic, role="admin")
    _input(monkeypatch, ["7", "2", "y"])

    handler.set_active()

    logic.set_member_status.assert_called_once_with(_actor(role="admin"), 7, "active")


def test_set_active_cancel_does_not_call_logic(monkeypatch):
    logic = Mock()
    handler = _handler(logic, role="admin")
    _input(monkeypatch, ["7", "1", "n"])

    handler.set_active()

    assert not logic.mock_calls


def test_get_by_request_prompts_and_prints(monkeypatch, capsys):
    request_id = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"
    logic = Mock(get_member_by_request=Mock(return_value=_view()))
    handler = _handler(logic)
    _input(monkeypatch, [request_id])

    handler.get_by_request()

    logic.get_member_by_request.assert_called_once_with(_actor(), request_id)
    assert "编号：7" in capsys.readouterr().out


@pytest.mark.parametrize(
    "role, labels",
    [
        ("admin", ["会员详情", "会员列表", "登记会员", "修改会员资料", "按请求编号核实", "归档或恢复会员"]),
        ("receptionist", ["会员详情", "会员列表", "登记会员", "修改会员资料", "按请求编号核实"]),
        ("member", ["会员详情", "会员列表"]),
        ("coach", []),
    ],
)
def test_menu_items_by_role(role, labels):
    handler = _handler(Mock(), role=role)

    items = member_menu(handler)

    assert [item.label for item in items] == labels
    assert [item.key for item in items] == [str(n) for n in range(1, len(items) + 1)]
