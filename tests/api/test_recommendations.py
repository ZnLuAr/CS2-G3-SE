from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import NotFoundError, PermissionDenied
from src.errors.storage import StorageError
from src.models.contracts import (
    Actor,
    CoachView,
    CourseView,
    Page,
    RecommendationQuery,
    RecommendedCourseView,
    RoomView,
    SessionView,
)
from src.web.main import create_app
from src.web.security import TokenManager


MEMBER = Actor(account_id=7, role="member", member_id=12, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
BIG_MEMBER_ID = 2**53 + 1
CREATED = datetime(2026, 11, 21, 6, 30, 0)


def session_view(naive: bool = False) -> SessionView:
    """课次视图，内嵌的教练带电话，用来断言推荐响应里没有它。"""
    when = CREATED if naive else CREATED.replace(tzinfo=timezone.utc)
    return SessionView(
        id=9001,
        course=CourseView(
            id=21, name="体态评估体验课", description="60 分钟一对一体测与动作评估",
            kind="private", duration_minutes=60, is_active=True,
            created_at=when, updated_at=when,
        ),
        coach=CoachView(
            id=13, name="李教练", phone="13800000000", is_active=True,
            created_at=when, updated_at=when,
        ),
        room=RoomView(
            id=4, name="私教室 B", location="2 层东区", is_active=True,
            created_at=when, updated_at=when,
        ),
        course_name="体态评估体验课",
        kind="private",
        duration_minutes=60,
        starts_at=datetime(2099, 1, 5, 2, 0, 0) if naive else datetime(2099, 1, 5, 2, 0, 0, tzinfo=timezone.utc),
        ends_at=datetime(2099, 1, 5, 3, 0, 0) if naive else datetime(2099, 1, 5, 3, 0, 0, tzinfo=timezone.utc),
        capacity=1,
        occupied_count=0,
        available_count=1,
        status="scheduled",
        created_at=when,
        updated_at=when,
    )


def recommendation_view(naive: bool = False) -> RecommendedCourseView:
    return RecommendedCourseView(
        course_id=21,
        course_name="体态评估体验课",
        score=0.8734,
        reason="与您上过的课程相似",
        upcoming_sessions=(session_view(naive=naive),),
    )


class FakeRecommendationLogic:
    """记录路由交来的实参；error 不为空时抛出它，page 是成功时的返回值。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.page = Page(items=[recommendation_view()], total=7, page=1, page_size=3)

    def recommend_courses(self, actor: Actor, query: RecommendationQuery) -> Page[RecommendedCourseView]:
        self.calls.append(("recommend", actor, query))
        if self.error is not None:
            raise self.error
        return self.page


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(recommendations=FakeRecommendationLogic())
        FakeRuntime.last = self

    def start(self, *, with_worker: bool = False) -> None:
        assert with_worker is True

    def close(self) -> None:
        pass


def settings() -> AppSettings:
    return AppSettings(
        database=DatabaseConfig(host="localhost", port=3306, database="gym_test", username="tester", password=""),
        web=WebConfig(token_lifetime_seconds=3600),
    )


def auth(actor: Actor) -> dict[str, str]:
    token, _ = TokenManager("x" * 32, WebConfig()).issue(actor)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def client(monkeypatch):
    import src.web.main as web_main

    monkeypatch.setattr(web_main, "App", FakeRuntime)
    monkeypatch.setenv("GYM_JWT_SECRET", "x" * 32)
    with TestClient(create_app(settings())) as client:
        yield client


def logic() -> FakeRecommendationLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.recommendations


def test_list_returns_camelcase_page_with_nested_sessions(client):
    response = client.get("/api/recommendations?memberId=12", headers=auth(MEMBER))
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 7 and body["page"] == 1 and body["pageSize"] == 3
    item = body["items"][0]
    assert item["courseId"] == "21"
    assert item["courseName"] == "体态评估体验课"
    assert item["score"] == 0.8734
    assert item["reason"] == "与您上过的课程相似"
    session = item["upcomingSessions"][0]
    assert session["id"] == "9001"
    assert session["startsAt"] == "2099-01-05T02:00:00Z"
    assert session["endsAt"] == "2099-01-05T03:00:00Z"
    assert session["availableCount"] == 1
    assert session["course"]["id"] == "21"
    assert session["room"]["name"] == "私教室 B"
    assert set(session["coach"]) == {"id", "name", "isActive", "createdAt", "updatedAt"}
    assert "phone" not in session["coach"]


def test_list_maps_query_to_recommendation_query(client):
    response = client.get("/api/recommendations?memberId=12&topN=5", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    name, actor, query = logic().calls[-1]
    assert name == "recommend" and actor == RECEPTIONIST
    assert query == RecommendationQuery(member_id=12, top_n=5)
    assert isinstance(query.member_id, int) and isinstance(query.top_n, int)

    logic().calls.clear()
    default = client.get("/api/recommendations?memberId=12", headers=auth(RECEPTIONIST))
    assert default.status_code == 200
    assert logic().calls[-1][2] == RecommendationQuery(member_id=12, top_n=3)


def test_list_accepts_admin_role(client):
    """管理员可查任意会员的推荐；会员、前台、教练分别在其余用例中覆盖。"""
    response = client.get("/api/recommendations?memberId=12", headers=auth(ADMIN))
    assert response.status_code == 200
    name, actor, query = logic().calls[-1]
    assert name == "recommend" and actor == ADMIN
    assert query == RecommendationQuery(member_id=12, top_n=3)


def test_list_accepts_bigint_member_id(client):
    member = Actor(account_id=7, role="member", member_id=BIG_MEMBER_ID, coach_id=None)
    response = client.get(f"/api/recommendations?memberId={BIG_MEMBER_ID}", headers=auth(member))
    assert response.status_code == 200
    assert response.json()["items"][0]["courseId"] == "21"
    name, _, query = logic().calls[-1]
    assert name == "recommend" and query.member_id == BIG_MEMBER_ID and isinstance(query.member_id, int)


@pytest.mark.parametrize(("query", "field"), [
    ("topN=3", "memberId"),
    ("memberId=abc", "memberId"),
    ("memberId=01", "memberId"),
    ("memberId=0", "memberId"),
    ("memberId=9223372036854775808", "memberId"),
    ("memberId=12&topN=0", "topN"),
    ("memberId=12&topN=21", "topN"),
    ("memberId=12&topN=x", "topN"),
])
def test_list_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/recommendations?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == []


def test_route_requires_login(client):
    response = client.get("/api/recommendations?memberId=12")
    assert response.status_code == 401
    assert response.json()["action"] == "login"


@pytest.mark.parametrize(("error", "status", "action"), [
    (lambda: PermissionDenied("教练不能查询课程推荐"), 403, "continue"),
    (lambda: NotFoundError("会员不存在或不可见"), 404, "continue"),
    (lambda: StorageError("查询课程推荐失败"), 503, "exit"),
])
def test_business_errors_keep_the_shared_contract(client, error, status, action):
    logic().error = error()
    response = client.get("/api/recommendations?memberId=12", headers=auth(COACH))
    assert response.status_code == status
    body = response.json()
    assert body["action"] == action
    assert body["errorType"] == type(logic().error).__name__
    if status < 500:
        assert body["message"] == logic().error.message
    assert body["requestId"] is None and body["recordId"] is None


def test_non_member_role_forbidden(client):
    logic().error = PermissionDenied("教练不能查询课程推荐")
    response = client.get("/api/recommendations?memberId=12", headers=auth(COACH))
    assert response.status_code == 403
    assert response.json()["message"] == "教练不能查询课程推荐"


def test_naive_datetimes_serialized_as_utc_in_upcoming_sessions(client):
    logic().page = Page(items=[recommendation_view(naive=True)], total=1, page=1, page_size=3)
    response = client.get("/api/recommendations?memberId=12", headers=auth(MEMBER))
    assert response.status_code == 200
    session = response.json()["items"][0]["upcomingSessions"][0]
    assert session["startsAt"] == "2099-01-05T02:00:00Z"
    assert session["endsAt"] == "2099-01-05T03:00:00Z"
    assert session["coach"]["createdAt"] == "2026-11-21T06:30:00Z"
    assert session["room"]["updatedAt"] == "2026-11-21T06:30:00Z"
