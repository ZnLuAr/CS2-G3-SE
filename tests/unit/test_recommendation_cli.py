"""课程标签与推荐交互的取消、输入转换、分页与角色菜单。"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from src.errors import ConflictError
from src.errors.business import InputCancelled
from src.logic.recommendation_logic import RecommendationLogic
from src.models.contracts import (
    Actor, CourseTagInput, CourseTagRemovalView, CourseTagView, Page, PageRequest,
)
from src.ui.cli import formatters
from src.ui.cli.app import GymCLI
from src.ui.cli.handlers.recommendation import RecommendationHandler
from src.ui.cli.menus import recommendation_menu


NOW = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)


def _actor(role="admin"):
    return Actor(
        account_id=1,
        role=role,
        member_id=4 if role == "member" else None,
        coach_id=2 if role == "coach" else None,
    )


def _tag(tag="yoga", course_id=4):
    return CourseTagView(course_id=course_id, tag=tag, created_at=NOW)


def _handler(logic, role="admin"):
    return RecommendationHandler(logic, lambda: _actor(role), timezone_name="Asia/Shanghai")


def _input(monkeypatch, values):
    monkeypatch.setattr("builtins.input", Mock(side_effect=values))


# ---- TAG-02 添加 ----

@pytest.mark.parametrize("answers", [["q"], ["4", "q"], ["4", "yoga", "q"]])
def test_cancel_add_does_not_call_write_use_case(monkeypatch, answers):
    logic = Mock()
    _input(monkeypatch, answers)
    with pytest.raises(InputCancelled):
        _handler(logic).add_course_tag()
    logic.add_course_tag.assert_not_called()


def test_declining_add_confirmation_does_not_write(monkeypatch):
    logic = Mock()
    _input(monkeypatch, ["4", "yoga", "n"])
    _handler(logic).add_course_tag()
    logic.add_course_tag.assert_not_called()


def test_add_passes_actor_and_course_id_and_prints_view(monkeypatch, capsys):
    logic = Mock()
    logic.add_course_tag.return_value = _tag()
    actor = _actor()
    _input(monkeypatch, ["abc", "0", "4", "  yoga  ", "y"])
    RecommendationHandler(logic, lambda: actor, timezone_name="Asia/Shanghai").add_course_tag()
    called_actor, data = logic.add_course_tag.call_args.args
    assert called_actor == actor
    assert (data.course_id, data.tag) == (4, "yoga")
    output = capsys.readouterr().out
    assert "课程编号：4" in output and "标签：yoga" in output
    assert "创建时刻：2026-11-30 16:00:00 +0800" in output


# ---- TAG-03 删除 ----

@pytest.mark.parametrize("answers", [["q"], ["4", "q"], ["4", "yoga", "q"]])
def test_cancel_remove_does_not_call_write_use_case(monkeypatch, answers):
    logic = Mock()
    _input(monkeypatch, answers)
    with pytest.raises(InputCancelled):
        _handler(logic).remove_course_tag()
    logic.remove_course_tag.assert_not_called()


def test_declining_remove_confirmation_does_not_write(monkeypatch):
    logic = Mock()
    _input(monkeypatch, ["4", "yoga", "n"])
    _handler(logic).remove_course_tag()
    logic.remove_course_tag.assert_not_called()


@pytest.mark.parametrize("removed, expected", [(True, "结果：已移除"), (False, "结果：标签本就不存在，无需移除")])
def test_remove_passes_identifiers_and_reports_outcome(monkeypatch, capsys, removed, expected):
    logic = Mock()
    logic.remove_course_tag.return_value = CourseTagRemovalView(course_id=4, tag="yoga", removed=removed)
    actor = _actor()
    _input(monkeypatch, ["4", "yoga", "y"])
    RecommendationHandler(logic, lambda: actor, timezone_name="Asia/Shanghai").remove_course_tag()
    assert logic.remove_course_tag.call_args.args == (actor, 4, "yoga")
    output = capsys.readouterr().out
    assert "课程编号：4" in output and "标签：yoga" in output and expected in output


# ---- TAG-01 查询 ----

def test_list_browses_pages_for_fixed_course_and_actor(monkeypatch, capsys):
    actor = _actor()
    queries = []

    def fetch(called_actor, course_id, paging):
        assert called_actor == actor and course_id == 4
        queries.append(paging)
        return Page(items=[_tag("aerobics"), _tag("boxfit")], total=21, page=paging.page, page_size=paging.page_size)

    logic = Mock(list_course_tags=Mock(side_effect=fetch))
    _input(monkeypatch, ["4", "n", "p", "0"])
    RecommendationHandler(logic, lambda: actor, timezone_name="Asia/Shanghai").list_course_tags()
    assert [(paging.page, paging.page_size) for paging in queries] == [(1, 20), (2, 20), (1, 20)]
    output = capsys.readouterr().out
    assert "第 1/2 页，共 21 条" in output and "标签：aerobics" in output and "标签：boxfit" in output


def test_list_cancel_before_course_id_does_not_query(monkeypatch):
    logic = Mock()
    _input(monkeypatch, ["q"])
    with pytest.raises(InputCancelled):
        _handler(logic, "member").list_course_tags()
    logic.list_course_tags.assert_not_called()


def test_empty_tag_page_prints_placeholder():
    page = Page(items=[], total=0, page=1, page_size=20)
    output = formatters.format_course_tags(page, timezone_name="Asia/Shanghai")
    assert output == "第 1/1 页，共 0 条\n暂无记录。"


# ---- 菜单 ----

@pytest.mark.parametrize("role, count", [("member", 0), ("receptionist", 0), ("coach", 0), ("admin", 3)])
def test_recommendation_menu_shows_tag_maintenance_for_admin_only(role, count):
    handler = RecommendationHandler(Mock(), lambda: _actor(role), timezone_name="Asia/Shanghai")
    items = recommendation_menu(handler)
    assert len(items) == count and len({item.key for item in items}) == count
    assert [item.action for item in items] == (
        [handler.list_course_tags, handler.add_course_tag, handler.remove_course_tag] if role == "admin" else []
    )
    assert {item.operation for item in items} == (
        {"course_tag.list", "course_tag.add", "course_tag.remove"} if role == "admin" else set()
    )


def test_cli_navigation_lists_adds_and_removes_tags(monkeypatch, capsys):
    admin = _actor()
    logic = Mock(spec=RecommendationLogic)
    logic.list_course_tags.return_value = Page(items=[_tag()], total=1, page=1, page_size=20)
    logic.add_course_tag.side_effect = [_tag(), ConflictError("该课程已存在相同标签")]
    logic.remove_course_tag.return_value = CourseTagRemovalView(course_id=4, tag="yoga", removed=False)
    handler = RecommendationHandler(logic, lambda: admin, timezone_name="Asia/Shanghai")
    handlers = SimpleNamespace(recommendation=handler, **{
        name: Mock() for name in (
            "member", "product", "course", "booking", "attendance", "equipment",
            "measurement", "notification", "review", "report", "auth",
        )
    })
    answers = iter((
        "12", "1", "4", "0", "2", "4", "yoga", "y", "2", "4", "yoga", "y",
        "3", "4", "yoga", "y", "0", "0",
    ))
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert GymCLI(handlers, lambda: admin, lambda: None).run() == 0
    output = capsys.readouterr().out
    assert "1 课程标签查询" in output and "2 添加课程标签" in output and "3 删除课程标签" in output
    assert "共 1 条" in output and "该课程已存在相同标签" in output and "标签本就不存在，无需移除" in output
    assert logic.add_course_tag.call_args_list == [call(admin, CourseTagInput(course_id=4, tag="yoga"))] * 2
    assert logic.remove_course_tag.call_args == call(admin, 4, "yoga")
    assert logic.list_course_tags.call_args == call(admin, 4, PageRequest(page=1, page_size=20))
