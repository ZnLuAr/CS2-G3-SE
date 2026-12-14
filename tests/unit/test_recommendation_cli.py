"""课程标签与推荐交互的取消、输入转换、分页与角色菜单。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from src.errors import ConflictError
from src.errors.business import InputCancelled
from src.logic.recommendation_logic import RecommendationLogic
from src.models.contracts import (
    Actor, CoachView, CourseTagInput, CourseTagRemovalView, CourseTagView, CourseView, Page, PageRequest,
    RecommendationQuery, RecommendedCourseView, RoomView, SessionView,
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


# ---- REC-01 推荐 ----

def _recommended(course_id=5, score=0.8333, *, coach_name="Lin", room_name="A"):
    course = CourseView(id=course_id, name="Zumba", description=None, kind="private", duration_minutes=60,
                        is_active=True, created_at=NOW, updated_at=NOW)
    coach = CoachView(id=2, name=coach_name, phone="13800000000", is_active=True, created_at=NOW, updated_at=NOW)
    room = RoomView(id=3, name=room_name, location=None, is_active=True, created_at=NOW, updated_at=NOW)
    session = SessionView(
        id=502, course=course, coach=coach, room=room, course_name="Zumba", kind="private", duration_minutes=60,
        starts_at=NOW + timedelta(hours=2), ends_at=NOW + timedelta(hours=3), capacity=1, occupied_count=0,
        available_count=1, status="scheduled", created_at=NOW, updated_at=NOW,
    )
    return RecommendedCourseView(
        course_id=course_id, course_name="Zumba", score=score, reason="常上《Yoga》的会员也约了《Zumba》",
        upcoming_sessions=(session,),
    )


@pytest.mark.parametrize("role, answers", [
    ("member", ["q"]), ("receptionist", ["q"]), ("receptionist", ["12", "q"]), ("admin", ["12", "q"]),
])
def test_cancel_recommend_does_not_query(monkeypatch, role, answers):
    logic = Mock()
    _input(monkeypatch, answers)
    with pytest.raises(InputCancelled):
        _handler(logic, role).recommend_courses()
    logic.recommend_courses.assert_not_called()


def test_member_recommends_self_without_prompting_member_id(monkeypatch, capsys):
    logic = Mock()
    logic.recommend_courses.return_value = Page(items=[_recommended()], total=1, page=1, page_size=3)
    actor = _actor("member")
    _input(monkeypatch, ["abc", "21", "3"])
    RecommendationHandler(logic, lambda: actor, timezone_name="Asia/Shanghai").recommend_courses()
    assert logic.recommend_courses.call_args == call(actor, RecommendationQuery(member_id=4, top_n=3))
    output = capsys.readouterr().out
    assert "第 1/1 页，共 1 条" in output
    assert "课程编号：5" in output and "课程：Zumba" in output and "推荐分数：0.83" in output
    assert "推荐理由：常上《Yoga》的会员也约了《Zumba》" in output
    assert "课次 502：2026-11-30 18:00:00 +0800，教练 Lin，场地 A，可用名额 1" in output
    assert "13800000000" not in output


def test_recommendation_makes_control_characters_in_names_visible():
    view = _recommended(coach_name="Li\x1b[2Jn", room_name="A\x07")

    output = formatters.format_recommended_course(view, timezone_name="Asia/Shanghai")

    assert "教练 Li\\x1b[2Jn，场地 A\\x07，可用名额 1" in output
    assert "\x1b" not in output and "\x07" not in output


def test_staff_recommends_for_prompted_member(monkeypatch):
    logic = Mock()
    logic.recommend_courses.return_value = Page(items=[], total=0, page=1, page_size=5)
    actor = _actor("receptionist")
    _input(monkeypatch, ["12", "5"])
    RecommendationHandler(logic, lambda: actor, timezone_name="Asia/Shanghai").recommend_courses()
    assert logic.recommend_courses.call_args == call(actor, RecommendationQuery(member_id=12, top_n=5))


def test_empty_recommendation_prints_placeholder(monkeypatch, capsys):
    logic = Mock()
    logic.recommend_courses.return_value = Page(items=[], total=0, page=1, page_size=3)
    _input(monkeypatch, ["3"])
    _handler(logic, "member").recommend_courses()
    assert capsys.readouterr().out == "暂无推荐。\n"


# ---- 菜单 ----

@pytest.mark.parametrize("role, count", [("member", 1), ("receptionist", 1), ("coach", 0), ("admin", 4)])
def test_recommendation_menu_offers_query_to_all_staff_roles_and_tags_to_admin_only(role, count):
    handler = RecommendationHandler(Mock(), lambda: _actor(role), timezone_name="Asia/Shanghai")
    items = recommendation_menu(handler)
    assert len(items) == count and len({item.key for item in items}) == count
    assert [item.key for item in items] == [str(number) for number in range(1, count + 1)]
    if role == "coach":
        return
    assert (items[0].label, items[0].operation, items[0].action) == (
        "课程推荐", "recommendation.query", handler.recommend_courses,
    )
    if role == "admin":
        assert [item.action for item in items[1:]] == [
            handler.list_course_tags, handler.add_course_tag, handler.remove_course_tag,
        ]
        assert {item.operation for item in items[1:]} == {"course_tag.list", "course_tag.add", "course_tag.remove"}


def test_cli_navigation_recommends_lists_adds_and_removes_tags(monkeypatch, capsys):
    admin = _actor()
    logic = Mock(spec=RecommendationLogic)
    logic.recommend_courses.return_value = Page(items=[_recommended()], total=1, page=1, page_size=2)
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
        "12", "1", "12", "2", "2", "4", "0", "3", "4", "yoga", "y", "3", "4", "yoga", "y",
        "4", "4", "yoga", "y", "0", "0",
    ))
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert GymCLI(handlers, lambda: admin, lambda: None).run() == 0
    output = capsys.readouterr().out
    assert "1 课程推荐" in output and "2 课程标签查询" in output
    assert "3 添加课程标签" in output and "4 删除课程标签" in output
    assert "推荐分数：0.83" in output and "共 1 条" in output
    assert "该课程已存在相同标签" in output and "标签本就不存在，无需移除" in output
    assert logic.recommend_courses.call_args == call(admin, RecommendationQuery(member_id=12, top_n=2))
    assert logic.add_course_tag.call_args_list == [call(admin, CourseTagInput(course_id=4, tag="yoga"))] * 2
    assert logic.remove_course_tag.call_args == call(admin, 4, "yoga")
    assert logic.list_course_tags.call_args == call(admin, 4, PageRequest(page=1, page_size=20))
