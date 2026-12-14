"""到课路由的替身测试：名单查询与签到、到场更正、消课、缺席映射到 Logic。"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import InvalidInputError, InvalidState, NotFoundError, PermissionDenied
from src.errors.storage import OutcomeUnknownError, StorageError
from src.models.contracts import (
    Actor,
    BookingQuery,
    BookingView,
    CoachView,
    ConsumptionView,
    CourseView,
    Page,
    PageRequest,
    RoomView,
    SessionView,
)
from src.web.main import create_app
from src.web.security import TokenManager


MEMBER = Actor(account_id=7, role="member", member_id=12, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
BIG_ID = 2**53 + 1
CREATED = datetime(2026, 11, 21, 6, 30, 0)
SESSION_START = datetime(2099, 1, 5, 2, 0, 0)
SESSION_END = datetime(2099, 1, 5, 3, 0, 0)

# 五条路由与各自路径编号字段的对应关系，供越界路径编号与 401 用例复用。
ROUTES = [
    ("GET", "/api/sessions/8001/bookings", None, "session_id"),
    ("POST", "/api/bookings/8001/check-in", None, "booking_id"),
    ("POST", "/api/bookings/8001/attendance", {"present": True}, "booking_id"),
    ("POST", "/api/bookings/8001/complete", None, "booking_id"),
    ("POST", "/api/bookings/8001/no-show", None, "booking_id"),
]


def session_view(naive: bool = False) -> SessionView:
    """课次视图，内嵌的教练带电话，用来断言名单响应里没有它。"""
    when = CREATED if naive else CREATED.replace(tzinfo=timezone.utc)
    starts_at = SESSION_START if naive else SESSION_START.replace(tzinfo=timezone.utc)
    ends_at = SESSION_END if naive else SESSION_END.replace(tzinfo=timezone.utc)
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
        starts_at=starts_at,
        ends_at=ends_at,
        capacity=1,
        occupied_count=0,
        available_count=1,
        status="scheduled",
        created_at=when,
        updated_at=when,
    )


def booking_view(naive: bool = False, booking_id: int = 8001) -> BookingView:
    booked_at = CREATED if naive else CREATED.replace(tzinfo=timezone.utc)
    return BookingView(
        id=booking_id,
        member_id=12,
        member_name="测试会员",
        lesson_package_id=55,
        session=session_view(naive),
        status="reserved",
        booked_at=booked_at,
        checked_in_at=None,
        closed_at=None,
    )


def consumption_view() -> ConsumptionView:
    return ConsumptionView(
        id=3001,
        booking_id=8001,
        lesson_package_id=55,
        lessons_used=1,
        completed_at=CREATED.replace(tzinfo=timezone.utc),
        operator_id=3,
    )


class FakeAttendanceLogic:
    """记录四个写操作收到的实参；error 不为空时抛出它。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.booking = booking_view()
        self.consumption = consumption_view()

    def _result(self, view):
        if self.error is not None:
            raise self.error
        return view

    def check_in(self, actor: Actor, booking_id: int) -> BookingView:
        self.calls.append(("check_in", actor, booking_id))
        return self._result(self.booking)

    def correct_attendance(self, actor: Actor, booking_id: int, present: bool) -> BookingView:
        self.calls.append(("correct_attendance", actor, booking_id, present))
        return self._result(self.booking)

    def complete(self, actor: Actor, booking_id: int) -> ConsumptionView:
        self.calls.append(("complete", actor, booking_id))
        return self._result(self.consumption)

    def mark_no_show(self, actor: Actor, booking_id: int) -> BookingView:
        self.calls.append(("mark_no_show", actor, booking_id))
        return self._result(self.booking)


class FakeReservationLogic:
    """记录名单查询收到的实参；与合同一致，Page 带上实际使用的分页参数。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.page = Page(items=[booking_view()], total=1, page=1, page_size=20)

    def list_bookings(self, actor: Actor, query: BookingQuery) -> Page[BookingView]:
        self.calls.append(("list_bookings", actor, query))
        if self.error is not None:
            raise self.error
        return Page(
            items=self.page.items, total=self.page.total,
            page=query.paging.page, page_size=query.paging.page_size,
        )


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(
            attendance=FakeAttendanceLogic(),
            reservations=FakeReservationLogic(),
        )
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
    with TestClient(create_app(settings())) as testclient:
        yield testclient


def attendance_logic() -> FakeAttendanceLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.attendance


def reservation_logic() -> FakeReservationLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.reservations


def expected_booking_item() -> dict:
    created = "2026-11-21T06:30:00Z"
    session = {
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
    return {
        "id": "8001",
        "memberId": "12",
        "memberName": "测试会员",
        "lessonPackageId": "55",
        "session": session,
        "status": "reserved",
        "bookedAt": created,
        "checkedInAt": None,
        "closedAt": None,
    }


def test_list_session_bookings_maps_query_parameters_to_booking_query(client):
    response = client.get("/api/sessions/9001/bookings?page=2&pageSize=50", headers=auth(COACH))
    assert response.status_code == 200
    body = response.json()
    assert body["items"] == [expected_booking_item()]
    assert body["total"] == 1 and body["page"] == 2 and body["pageSize"] == 50
    name, actor, query = reservation_logic().calls[-1]
    assert name == "list_bookings" and actor == COACH
    # 名单按课次维度查询：BookingQuery 只带课次编号与分页，其余字段保持默认。
    assert query == BookingQuery(session_id=9001, paging=PageRequest(page=2, page_size=50))


def test_list_defaults_to_first_page_of_twenty(client):
    response = client.get("/api/sessions/9001/bookings", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    _, _, query = reservation_logic().calls[-1]
    assert query == BookingQuery(session_id=9001)


def test_list_accepts_all_four_roles_and_passes_actor_through(client):
    for actor in (MEMBER, COACH, RECEPTIONIST, ADMIN):
        response = client.get("/api/sessions/9001/bookings", headers=auth(actor))
        assert response.status_code == 200
        assert reservation_logic().calls[-1][1] == actor


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=x", "page"),
    ("pageSize=0", "pageSize"), ("pageSize=101", "pageSize"),
])
def test_list_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/sessions/9001/bookings?{query}", headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert reservation_logic().calls == []


@pytest.mark.parametrize(("method", "path", "payload", "field"), ROUTES)
def test_invalid_path_id_is_rejected_before_logic(client, method, path, payload, field):
    response = client.request(method, path.replace("8001", "bad"), json=payload, headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["errorType"] == "RequestValidationError"
    assert field in body["fields"]
    assert attendance_logic().calls == [] and reservation_logic().calls == []


@pytest.mark.parametrize(("method", "path", "payload", "_field"), ROUTES)
def test_attendance_routes_require_login(client, method, path, payload, _field):
    response = client.request(method, path, json=payload)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


@pytest.mark.parametrize(("method", "path", "payload", "_field"), ROUTES)
def test_business_errors_keep_the_shared_contract(client, method, path, payload, _field):
    error = PermissionDenied("仅本课教练或管理员可以更正到场状态")
    attendance_logic().error = error
    reservation_logic().error = error
    response = client.request(method, path, json=payload, headers=auth(COACH))
    assert response.status_code == 403
    body = response.json()
    assert body["action"] == "continue"
    assert body["errorType"] == "PermissionDenied"
    assert body["message"] == error.message
    assert body["requestId"] is None and body["recordId"] is None


@pytest.mark.parametrize(("error", "status", "action"), [
    (InvalidState("课次或预约已经关闭"), 409, "continue"),
    (NotFoundError("这条预约不存在或当前账号无法操作"), 404, "continue"),
    (InvalidInputError("预约编号超出范围"), 422, "continue"),
    (StorageError("保存签到失败"), 503, "exit"),
])
@pytest.mark.parametrize(("method", "path", "payload"), [
    ("GET", "/api/sessions/8001/bookings", None),
    ("POST", "/api/bookings/8001/check-in", None),
    ("POST", "/api/bookings/8001/complete", None),
    ("POST", "/api/bookings/8001/no-show", None),
    ("POST", "/api/bookings/8001/attendance", {"present": True}),
])
def test_write_route_error_mapping(client, method, path, payload, error, status, action):
    attendance_logic().error = error
    reservation_logic().error = error
    response = client.request(method, path, json=payload, headers=auth(ADMIN))
    assert response.status_code == status
    body = response.json()
    assert body["action"] == action
    assert body["errorType"] == type(error).__name__
    if status < 500:
        assert body["message"] == error.message
    assert body["requestId"] is None and body["recordId"] is None


def test_outcome_unknown_error_reports_booking_id_as_record_id(client):
    """事务提交结果未知时，错误携带预约编号作为 recordId；到课操作没有请求编号。"""
    error = OutcomeUnknownError("请求结果尚未确认，请查询原请求", record_id=8001)
    attendance_logic().error = error
    response = client.post("/api/bookings/8001/check-in", headers=auth(COACH))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify"
    assert body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] is None
    assert body["recordId"] == "8001"


def test_check_in_passes_actor_and_bigint_booking_id_as_int(client):
    view = booking_view(booking_id=BIG_ID)
    attendance_logic().booking = view
    response = client.post(f"/api/bookings/{BIG_ID}/check-in", headers=auth(COACH))
    assert response.status_code == 200
    assert response.json()["id"] == str(BIG_ID)
    name, actor, booking_id = attendance_logic().calls[-1]
    assert name == "check_in" and actor == COACH
    assert booking_id == BIG_ID and isinstance(booking_id, int)


def test_correct_attendance_passes_bool_present_to_logic(client):
    for present in (True, False):
        response = client.post(
            "/api/bookings/8001/attendance", json={"present": present}, headers=auth(COACH),
        )
        assert response.status_code == 200
        assert response.json()["status"] == "reserved"
    name, actor, booking_id, received = attendance_logic().calls[-1]
    assert name == "correct_attendance" and actor == COACH and booking_id == 8001
    assert received is False and isinstance(received, bool)


@pytest.mark.parametrize("payload", [
    {"present": "true"}, {"present": 1}, {"present": None}, {},
])
def test_correct_attendance_requires_strict_bool_present(client, payload):
    response = client.post("/api/bookings/8001/attendance", json=payload, headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["errorType"] == "RequestValidationError"
    assert "present" in body["fields"]
    assert attendance_logic().calls == []


def test_correct_attendance_rejects_extra_fields(client):
    response = client.post(
        "/api/bookings/8001/attendance", json={"present": True, "note": "x"}, headers=auth(ADMIN),
    )
    assert response.status_code == 422
    assert "note" in response.json()["fields"]
    assert attendance_logic().calls == []


def test_complete_returns_consumption_shape(client):
    response = client.post("/api/bookings/8001/complete", headers=auth(COACH))
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"id", "bookingId", "lessonPackageId", "lessonsUsed", "completedAt", "operatorId"}
    assert body == {
        "id": "3001", "bookingId": "8001", "lessonPackageId": "55",
        "lessonsUsed": 1, "completedAt": "2026-11-21T06:30:00Z", "operatorId": "3",
    }
    name, actor, booking_id = attendance_logic().calls[-1]
    assert name == "complete" and actor == COACH and booking_id == 8001


def test_no_show_passes_actor_and_returns_booking_view(client):
    response = client.post("/api/bookings/8001/no-show", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["id"] == "8001"
    name, actor, booking_id = attendance_logic().calls[-1]
    assert name == "mark_no_show" and actor == ADMIN and booking_id == 8001


def test_roster_response_omits_coach_phone(client):
    response = client.get("/api/sessions/9001/bookings", headers=auth(MEMBER))
    assert response.status_code == 200
    item = response.json()["items"][0]
    assert "phone" not in item["session"]["coach"]
    assert set(item["session"]["coach"]) == {"id", "name", "isActive", "createdAt", "updatedAt"}


def test_naive_datetimes_are_serialized_as_utc(client):
    view = booking_view(naive=True)
    reservation_logic().page = Page(items=[view], total=1, page=1, page_size=20)
    attendance_logic().booking = view
    listed = client.get("/api/sessions/9001/bookings", headers=auth(ADMIN))
    assert listed.status_code == 200
    item = listed.json()["items"][0]
    assert item["bookedAt"] == "2026-11-21T06:30:00Z"
    assert item["session"]["startsAt"] == "2099-01-05T02:00:00Z"
    assert item["session"]["endsAt"] == "2099-01-05T03:00:00Z"
    assert item["session"]["coach"]["createdAt"] == "2026-11-21T06:30:00Z"
    checked_in = attendance_logic()
    checked_in.booking = BookingView(
        **{**view.__dict__, "status": "checked_in",
           "checked_in_at": datetime(2026, 11, 21, 7, 0, 0)},
    )
    response = client.post("/api/bookings/8001/check-in", headers=auth(COACH))
    assert response.status_code == 200
    assert response.json()["checkedInAt"] == "2026-11-21T07:00:00Z"
