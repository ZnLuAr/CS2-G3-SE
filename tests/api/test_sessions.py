from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.base import GymError
from src.errors.business import NotFoundError, PermissionDenied
from src.errors.storage import StorageError
from src.models.contracts import (
    Actor,
    CoachView,
    CourseView,
    DateWindow,
    Page,
    PageRequest,
    RoomView,
    SessionQuery,
    SessionView,
)
from src.web.main import create_app
from src.web.security import TokenManager


MEMBER = Actor(account_id=7, role="member", member_id=12, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
BIG_ID = 2**53 + 1
STORE_TZ = ZoneInfo("Asia/Shanghai")  # 测试配置的 timezone_name 就是默认值
CREATED = datetime(2026, 11, 21, 6, 30, 0)


def session_view(naive: bool = False) -> SessionView:
    """课次视图，内嵌的教练带电话，用来断言响应里没有它。"""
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


class FakeCourseLogic:
    """记录路由交来的实参；error 不为空时抛出它，page / view 是成功时的返回值。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view = session_view()
        self.page = Page(items=[self.view], total=1, page=1, page_size=20)

    def list_sessions(self, actor: Actor, query: SessionQuery) -> Page[SessionView]:
        self.calls.append(("list", actor, query))
        if self.error is not None:
            raise self.error
        # 与服务合同一致：Page 带上实际使用的分页参数。
        return Page(
            items=self.page.items, total=self.page.total,
            page=query.paging.page, page_size=query.paging.page_size,
        )

    def get_session(self, actor: Actor, session_id: int) -> SessionView:
        self.calls.append(("get", actor, session_id))
        if self.error is not None:
            raise self.error
        return self.view


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(courses=FakeCourseLogic())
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


def logic() -> FakeCourseLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.courses


def expected_item() -> dict:
    created = "2026-11-21T06:30:00Z"
    return {
        "id": "9001",
        "course": {
            "id": "21", "name": "体态评估体验课", "description": "60 分钟一对一体测与动作评估",
            "kind": "private", "durationMinutes": 60, "isActive": True,
            "createdAt": created, "updatedAt": created,
        },
        "coach": {
            "id": "13", "name": "李教练", "isActive": True,
            "createdAt": created, "updatedAt": created,
        },
        "room": {
            "id": "4", "name": "私教室 B", "location": "2 层东区", "isActive": True,
            "createdAt": created, "updatedAt": created,
        },
        "courseName": "体态评估体验课",
        "kind": "private",
        "durationMinutes": 60,
        "startsAt": "2099-01-05T02:00:00Z",
        "endsAt": "2099-01-05T03:00:00Z",
        "capacity": 1,
        "occupiedCount": 0,
        "availableCount": 1,
        "status": "scheduled",
        "createdAt": created,
        "updatedAt": created,
    }


def test_list_maps_query_parameters_to_session_query(client):
    response = client.get(
        "/api/sessions?page=2&pageSize=50&kind=private&coachId=13&roomId=4"
        "&start=2026-12-01&end=2026-12-08&status=scheduled",
        headers=auth(ADMIN),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["items"] == [expected_item()]
    assert body["total"] == 1 and body["page"] == 2 and body["pageSize"] == 50
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == ADMIN
    assert query == SessionQuery(
        kind="private",
        coach_id=13,
        room_id=4,
        window=DateWindow(
            start=datetime(2026, 12, 1, tzinfo=STORE_TZ),
            end=datetime(2026, 12, 8, tzinfo=STORE_TZ),
        ),
        status="scheduled",
        paging=PageRequest(page=2, page_size=50),
    )


def test_list_defaults_to_first_page_of_twenty_without_filters(client):
    response = client.get("/api/sessions", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == MEMBER
    assert query == SessionQuery()


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=x", "page"),
    ("pageSize=0", "pageSize"), ("pageSize=101", "pageSize"),
    ("kind=group", "kind"),
    ("coachId=abc", "coachId"), ("coachId=01", "coachId"), ("coachId=9223372036854775808", "coachId"),
    ("roomId=abc", "roomId"),
    ("start=2026-1-1", "start"), ("start=2026-02-30", "start"),
    ("end=20261208", "end"), ("end=2026/12/08", "end"),
    ("status=done", "status"),
])
def test_list_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/sessions?{query}", headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == []


@pytest.mark.parametrize("query", ["start=2026-12-01", "end=2026-12-08"])
def test_list_requires_window_dates_in_pairs(client, query):
    response = client.get(f"/api/sessions?{query}", headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue"
    assert body["message"] == "开始日期与结束日期必须同时提供"
    assert "fields" not in body
    assert logic().calls == []


@pytest.mark.parametrize("query", ["start=2026-12-08&end=2026-12-08", "start=2026-12-08&end=2026-12-01"])
def test_list_rejects_window_start_not_before_end(client, query):
    response = client.get(f"/api/sessions?{query}", headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue"
    assert body["message"] == "开始日期必须早于结束日期"
    assert "fields" not in body
    assert logic().calls == []


def test_list_accepts_window_end_on_max_calendar_date(client):
    """结束日期是最大日历日期 9999-12-31：按门店营业时区（东八区）换成当天零点后不溢出，仍返回 200。"""
    response = client.get("/api/sessions?start=9999-12-30&end=9999-12-31", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["page"] == 1
    _, _, query = logic().calls[-1]
    assert query.window == DateWindow(
        start=datetime(9999, 12, 30, tzinfo=STORE_TZ),
        end=datetime(9999, 12, 31, tzinfo=STORE_TZ),
    )


@pytest.mark.parametrize("path", [
    "/api/sessions",
    "/api/sessions/9001",
    "/api/coaches/13/sessions",
])
def test_session_routes_require_login(client, path):
    response = client.get(path)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


@pytest.mark.parametrize(("method", "path", "error", "status", "action"), [
    ("GET", "/api/sessions", lambda: PermissionDenied("当前角色不能查询课表"), 403, "continue"),
    ("GET", "/api/sessions/9001", lambda: NotFoundError("课次不存在"), 404, "continue"),
    ("GET", "/api/sessions", lambda: StorageError("查询课表失败"), 503, "exit"),
    ("GET", "/api/sessions", lambda: GymError("未分类的业务异常"), 500, "exit"),
])
def test_business_errors_keep_the_shared_contract(client, method, path, error, status, action):
    logic().error = error()
    response = client.request(method, path, headers=auth(COACH))
    assert response.status_code == status
    body = response.json()
    assert body["action"] == action
    assert body["errorType"] == type(logic().error).__name__
    if status < 500:
        assert body["message"] == logic().error.message
    else:
        assert body["message"] == "服务暂时不可用，请联系维护人员检查。"
    assert body["requestId"] is None and body["recordId"] is None


def test_detail_passes_bigint_session_id_as_int(client):
    logic().view = SessionView(
        id=BIG_ID,
        course=session_view().course,
        coach=session_view().coach,
        room=session_view().room,
        course_name="体态评估体验课",
        kind="private",
        duration_minutes=60,
        starts_at=session_view().starts_at,
        ends_at=session_view().ends_at,
        capacity=1,
        occupied_count=0,
        available_count=1,
        status="scheduled",
        created_at=session_view().created_at,
        updated_at=session_view().updated_at,
    )
    response = client.get(f"/api/sessions/{BIG_ID}", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["id"] == str(BIG_ID)
    assert logic().calls[-1] == ("get", ADMIN, BIG_ID)
    assert isinstance(logic().calls[-1][2], int)


def test_coach_schedule_passes_actor_and_path_coach_id_to_logic(client):
    response = client.get(f"/api/coaches/{BIG_ID}/sessions", headers=auth(COACH))
    assert response.status_code == 200
    assert response.json()["items"] == [expected_item()]
    name, actor, query = logic().calls[-1]
    assert name == "list"
    assert actor == COACH
    # 路由不自己做角色判断，也不改路径编号；覆盖发生在服务层（见 scope 用例）。
    assert query.coach_id == BIG_ID and isinstance(query.coach_id, int)
    assert query.paging == PageRequest()


def test_coach_schedule_ignores_coach_id_query_parameter(client):
    response = client.get(f"/api/coaches/{BIG_ID}/sessions?coachId=5", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    _, _, query = logic().calls[-1]
    assert query.coach_id == BIG_ID


@pytest.mark.parametrize("bad_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_path_id_is_rejected_before_logic(client, bad_id):
    for path, field in (
        (f"/api/sessions/{bad_id}", "session_id"),
        (f"/api/coaches/{bad_id}/sessions", "coach_id"),
    ):
        response = client.get(path, headers=auth(ADMIN))
        assert response.status_code == 422
        assert response.json()["fields"] == [field]
    assert logic().calls == []


def test_naive_datetimes_are_serialized_as_utc_in_session_and_nested_objects(client):
    logic().view = session_view(naive=True)
    logic().page = Page(items=[logic().view], total=1, page=1, page_size=20)
    detail = client.get("/api/sessions/9001", headers=auth(ADMIN))
    assert detail.status_code == 200
    item = detail.json()
    assert item["startsAt"] == "2099-01-05T02:00:00Z"
    assert item["endsAt"] == "2099-01-05T03:00:00Z"
    assert item["createdAt"] == "2026-11-21T06:30:00Z"
    assert item["course"]["createdAt"] == "2026-11-21T06:30:00Z"
    assert item["coach"]["updatedAt"] == "2026-11-21T06:30:00Z"
    assert item["room"]["createdAt"] == "2026-11-21T06:30:00Z"
    listed = client.get("/api/sessions", headers=auth(ADMIN))
    assert listed.status_code == 200
    assert listed.json()["items"][0]["startsAt"] == "2099-01-05T02:00:00Z"


def test_response_omits_coach_phone(client):
    detail = client.get("/api/sessions/9001", headers=auth(MEMBER))
    assert detail.status_code == 200
    assert "phone" not in detail.json()["coach"]
    assert set(detail.json()["coach"]) == {"id", "name", "isActive", "createdAt", "updatedAt"}
    listed = client.get("/api/sessions", headers=auth(MEMBER))
    assert listed.status_code == 200
    assert "phone" not in listed.json()["items"][0]["coach"]


# ===== 服务层可见范围（真实 CourseService + 记录型仓储替身） =====


class _FakeAuth:
    def verify_actor(self, session, actor):
        return actor


class _RecordingSessionRepo:
    """记录服务层算好的查询与范围；不碰数据库。"""

    calls: list[tuple] = []

    def __init__(self, session) -> None:
        pass

    def list(self, query, *, scope_coach_id, bookable_after):
        type(self).calls.append((query, scope_coach_id, bookable_after))
        return Page(items=[], total=0, page=1, page_size=20)

    def get(self, session_id):
        return None


class _ServiceBackedCourses:
    """Logic 的替身：不走事务，直接把路由交来的参数交给真实 CourseService。"""

    def __init__(self, service) -> None:
        self._service = service

    def list_sessions(self, actor, query):
        return self._service.list_sessions(object(), actor, query)

    def get_session(self, actor, session_id):
        return self._service.get_session(object(), actor, session_id)


@pytest.fixture
def scoped_client(monkeypatch):
    import src.web.main as web_main
    from src.services.course_service import CourseService

    monkeypatch.setattr("src.services.course_service.SessionRepository", _RecordingSessionRepo)
    _RecordingSessionRepo.calls = []

    class ScopedRuntime(FakeRuntime):
        """应用工厂在 lifespan 里重新构造运行时，所以替身要在构造时就带服务层。"""

        def __init__(self, settings: AppSettings) -> None:
            super().__init__(settings)
            self.logic_bundle = SimpleNamespace(
                courses=_ServiceBackedCourses(CourseService(auth=_FakeAuth())),  # type: ignore[arg-type]
            )

    monkeypatch.setenv("GYM_JWT_SECRET", "x" * 32)
    monkeypatch.setattr(web_main, "App", ScopedRuntime)
    with TestClient(create_app(settings())) as scoped:
        yield scoped


def scoped_calls() -> list[tuple]:
    return _RecordingSessionRepo.calls


def test_scope_rules_apply_through_service(scoped_client):
    # 会员：bookable_after 是带时区的当前时刻，范围不由路由或查询参数决定。
    response = scoped_client.get("/api/sessions?status=completed", headers=auth(MEMBER))
    assert response.status_code == 200
    query, scope_coach_id, bookable_after = scoped_calls()[-1]
    assert scope_coach_id is None and query.coach_id is None
    assert bookable_after is not None and bookable_after.tzinfo is not None
    assert query.status == "completed"

    # 教练走 /coaches/{id}/sessions：路径里的 99 被服务层覆盖为本人编号 13。
    response = scoped_client.get("/api/coaches/99/sessions", headers=auth(COACH))
    assert response.status_code == 200
    query, scope_coach_id, bookable_after = scoped_calls()[-1]
    assert scope_coach_id == 13 and query.coach_id == 13
    assert bookable_after is None

    # 教练走 /sessions?coachId=…：同样被覆盖。
    response = scoped_client.get("/api/sessions?coachId=99", headers=auth(COACH))
    assert response.status_code == 200
    query, scope_coach_id, _ = scoped_calls()[-1]
    assert scope_coach_id == 13 and query.coach_id == 13

    # 前台：不限制范围，教练编号原样传下去。
    response = scoped_client.get("/api/coaches/99/sessions", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    query, scope_coach_id, bookable_after = scoped_calls()[-1]
    assert scope_coach_id is None and bookable_after is None
    assert query.coach_id == 99

    # 会员查仓储查不到的课次：404「课次不存在」，不区分不存在与越权。
    response = scoped_client.get("/api/sessions/9001", headers=auth(MEMBER))
    assert response.status_code == 404
    assert response.json()["message"] == "课次不存在"
    assert response.json()["action"] == "continue"
