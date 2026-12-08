from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import (
    CapacityExceeded,
    ConflictError,
    InsufficientLessonCredits,
    InvalidInputError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
    ScheduleConflict,
)
from src.errors.storage import OutcomeUnknownError, StorageError
from src.models.contracts import (
    Actor,
    BookingInput,
    BookingQuery,
    BookingView,
    CoachView,
    CourseView,
    DateWindow,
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
STORE_TZ = ZoneInfo("Asia/Shanghai")  # 测试配置的 timezone_name 就是默认值
REQUEST_ID = "550e8400-e29b-41d4-a716-446655440000"
CREATED = datetime(2026, 11, 21, 6, 30, 0)


def session_view(naive: bool = False) -> SessionView:
    """课次视图，内嵌的教练带电话，用来断言预约响应里没有它。"""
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


def booking_view(naive: bool = False, **overrides: object) -> BookingView:
    """预约视图；overrides 换掉个别字段（例如取消后的 status 与 closed_at）。"""
    when = CREATED if naive else CREATED.replace(tzinfo=timezone.utc)
    fields: dict = {
        "id": 9001,
        "member_id": 12,
        "member_name": "测试会员",
        "lesson_package_id": 34,
        "session": session_view(naive),
        "status": "reserved",
        "booked_at": when,
        "checked_in_at": None,
        "closed_at": None,
    }
    fields.update(overrides)
    return BookingView(**fields)


class FakeReservationLogic:
    """记录路由交来的实参；error 不为空时抛出它，page / view 是成功时的返回值。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view = booking_view()
        self.page = Page(items=[self.view], total=1, page=1, page_size=20)

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def book(self, actor: Actor, data: BookingInput, request_id: str) -> BookingView:
        self.calls.append(("book", actor, data, request_id))
        _require_uuid(request_id)  # 与 Logic 合同一致：请求体编号格式不合法 422。
        return self._reply(self.view)  # type: ignore[return-value]

    def cancel(self, actor: Actor, booking_id: int, request_id: str) -> BookingView:
        self.calls.append(("cancel", actor, booking_id, request_id))
        _require_uuid(request_id)
        return self._reply(self.view)  # type: ignore[return-value]

    def get_booking(self, actor: Actor, booking_id: int) -> BookingView:
        self.calls.append(("get", actor, booking_id))
        return self._reply(self.view)  # type: ignore[return-value]

    def get_booking_by_request(self, actor: Actor, request_id: str) -> BookingView:
        self.calls.append(("by_request", actor, request_id))
        # 与合同一致：核实路径的编号格式不合法与查不到记录统一 404。
        try:
            UUID(request_id)
        except (AttributeError, TypeError, ValueError):
            raise NotFoundError("该请求编号没有对应的预约结果") from None
        return self._reply(self.view)  # type: ignore[return-value]

    def list_bookings(self, actor: Actor, query: BookingQuery) -> Page[BookingView]:
        self.calls.append(("list", actor, query))
        if self.error is not None:
            raise self.error
        # 与服务合同一致：Page 带上实际使用的分页参数。
        return Page(
            items=self.page.items, total=self.page.total,
            page=query.paging.page, page_size=query.paging.page_size,
        )


def _require_uuid(request_id: str) -> None:
    """照 Logic 合同的口径：请求体里的请求编号必须是标准小写 UUID，否则输入不合法。"""
    try:
        parsed = UUID(request_id)
    except (AttributeError, TypeError, ValueError) as exc:
        raise InvalidInputError("请求编号格式不合法") from exc
    if str(parsed) != request_id:
        raise InvalidInputError("请求编号必须是标准小写 UUID")


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(reservations=FakeReservationLogic())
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


def logic() -> FakeReservationLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.reservations


def expected_booking(**overrides: object) -> dict:
    """预约响应的完整形状；overrides 换掉个别字段（时间一律输出 UTC）。"""
    item: dict = {
        "id": "9001",
        "memberId": "12",
        "memberName": "测试会员",
        "lessonPackageId": "34",
        "session": {
            "id": "9001",
            "course": {
                "id": "21", "name": "体态评估体验课", "description": "60 分钟一对一体测与动作评估",
                "kind": "private", "durationMinutes": 60, "isActive": True,
                "createdAt": "2026-11-21T06:30:00Z", "updatedAt": "2026-11-21T06:30:00Z",
            },
            "coach": {
                "id": "13", "name": "李教练", "isActive": True,
                "createdAt": "2026-11-21T06:30:00Z", "updatedAt": "2026-11-21T06:30:00Z",
            },
            "room": {
                "id": "4", "name": "私教室 B", "location": "2 层东区", "isActive": True,
                "createdAt": "2026-11-21T06:30:00Z", "updatedAt": "2026-11-21T06:30:00Z",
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
            "createdAt": "2026-11-21T06:30:00Z",
            "updatedAt": "2026-11-21T06:30:00Z",
        },
        "status": "reserved",
        "bookedAt": "2026-11-21T06:30:00Z",
        "checkedInAt": None,
        "closedAt": None,
    }
    item.update(overrides)
    return item


def create_body() -> dict:
    return {"memberId": "12", "sessionId": "9001", "lessonPackageId": "34", "requestId": REQUEST_ID}


# ===== 创建预约 =====


def test_create_maps_body_fields_and_serializes_camel_case(client):
    response = client.post("/api/bookings", headers=auth(RECEPTIONIST), json=create_body())
    assert response.status_code == 200
    assert response.json() == expected_booking()
    assert "13800000000" not in response.text  # 内嵌教练不带联系方式
    name, actor, data, request_id = logic().calls[-1]
    assert name == "book" and actor == RECEPTIONIST and request_id == REQUEST_ID
    assert data == BookingInput(member_id=12, session_id=9001, lesson_package_id=34)


def test_member_books_for_self(client):
    response = client.post("/api/bookings", headers=auth(MEMBER), json=create_body())
    assert response.status_code == 200
    assert logic().calls[-1][0] == "book" and logic().calls[-1][1] == MEMBER


@pytest.mark.parametrize(("body", "fields"), [
    ({"sessionId": "9001", "lessonPackageId": "34", "requestId": REQUEST_ID}, ["memberId"]),
    ({"memberId": "12", "lessonPackageId": "34", "requestId": REQUEST_ID}, ["sessionId"]),
    ({"memberId": "12", "sessionId": "9001", "requestId": REQUEST_ID}, ["lessonPackageId"]),
    ({"memberId": "12", "sessionId": "9001", "lessonPackageId": "34"}, ["requestId"]),
    (create_body() | {"extra": "unexpected_value"}, ["extra"]),
])
def test_invalid_create_shape_lists_fields_without_echoing_values(client, body, fields):
    response = client.post("/api/bookings", headers=auth(RECEPTIONIST), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields
    assert "unexpected_value" not in response.text
    assert logic().calls == []


@pytest.mark.parametrize("actor_with_error", [("COACH", "教练不能代会员预约"), ("MEMBER", "只能为本人预约")])
def test_create_rejects_disallowed_roles_with_403(client, actor_with_error):
    role, message = actor_with_error
    actor = {"COACH": COACH, "MEMBER": MEMBER}[role]
    logic().error = PermissionDenied(message)
    response = client.post("/api/bookings", headers=auth(actor), json=create_body())
    assert response.status_code == 403
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "PermissionDenied"
    assert body["message"] == message


@pytest.mark.parametrize(("error", "message"), [
    (CapacityExceeded("该课次已满"), "该课次已满"),
    (ScheduleConflict("该会员在该时段已有其他预约"), "该会员在该时段已有其他预约"),
    (ConflictError("该会员在该课次已有预约记录"), "该会员在该课次已有预约记录"),
    (InsufficientLessonCredits("私教课包可用课节不足"), "私教课包可用课节不足"),
    (InvalidState("会员已归档，不能创建预约"), "会员已归档，不能创建预约"),
    (InvalidState("课次不在可预约状态"), "课次不在可预约状态"),
    (InvalidState("已到开课时间，不能预约"), "已到开课时间，不能预约"),
])
def test_create_maps_conflicts_to_409_with_server_message(client, error, message):
    logic().error = error
    response = client.post("/api/bookings", headers=auth(MEMBER), json=create_body())
    assert response.status_code == 409
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == type(error).__name__
    assert body["message"] == message


def test_create_reports_unknown_outcome_with_identifiers(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=REQUEST_ID, record_id=9001)
    response = client.post("/api/bookings", headers=auth(MEMBER), json=create_body())
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] == REQUEST_ID and body["recordId"] == "9001"


@pytest.mark.parametrize(("request_id", "message"), [
    ("not-a-uuid", "请求编号格式不合法"),
    ("245d76fe-87de-4b15-b167-D625353C90B2", "请求编号必须是标准小写 UUID"),
])
def test_create_rejects_malformed_request_id_with_422(client, request_id, message):
    response = client.post(
        "/api/bookings", headers=auth(RECEPTIONIST), json=create_body() | {"requestId": request_id},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["message"] == message
    assert "fields" not in body


# ===== 预约列表 =====


def test_list_maps_query_parameters_to_booking_query(client):
    response = client.get(
        "/api/bookings?page=2&pageSize=50&memberId=12&sessionId=9001&lessonPackageId=34"
        "&status=reserved&start=2026-12-01&end=2026-12-08",
        headers=auth(ADMIN),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["items"] == [expected_booking()]
    assert body["total"] == 1 and body["page"] == 2 and body["pageSize"] == 50
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == ADMIN
    assert query == BookingQuery(
        member_id=12,
        session_id=9001,
        lesson_package_id=34,
        window=DateWindow(
            start=datetime(2026, 12, 1, tzinfo=STORE_TZ),
            end=datetime(2026, 12, 8, tzinfo=STORE_TZ),
        ),
        status="reserved",
        paging=PageRequest(page=2, page_size=50),
    )


def test_list_defaults_to_first_page_of_twenty_without_filters(client):
    response = client.get("/api/bookings", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == MEMBER
    assert query == BookingQuery()


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=x", "page"),
    ("pageSize=0", "pageSize"), ("pageSize=101", "pageSize"),
    ("memberId=abc", "memberId"), ("memberId=01", "memberId"), ("memberId=9223372036854775808", "memberId"),
    ("sessionId=abc", "sessionId"),
    ("lessonPackageId=abc", "lessonPackageId"),
    ("status=deleted", "status"),
    ("start=2026-1-1", "start"), ("start=2026-02-30", "start"),
    ("end=20261208", "end"), ("end=2026/12/08", "end"),
])
def test_list_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/bookings?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == []


@pytest.mark.parametrize("query", ["start=2026-12-01", "end=2026-12-08"])
def test_list_requires_window_dates_in_pairs(client, query):
    response = client.get(f"/api/bookings?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue"
    assert body["message"] == "开始日期与结束日期必须同时提供"
    assert "fields" not in body
    assert logic().calls == []


@pytest.mark.parametrize("query", ["start=2026-12-08&end=2026-12-08", "start=2026-12-08&end=2026-12-01"])
def test_list_rejects_window_start_not_before_end(client, query):
    response = client.get(f"/api/bookings?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue"
    assert body["message"] == "开始日期必须早于结束日期"
    assert "fields" not in body
    assert logic().calls == []


def test_list_storage_error_exits_with_503(client):
    logic().error = StorageError("查询预约列表失败")
    response = client.get("/api/bookings", headers=auth(ADMIN))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "exit"
    assert body["message"] == "服务暂时不可用，请联系维护人员检查。"
    assert body["requestId"] is None and body["recordId"] is None


# ===== 预约详情 =====


def test_detail_passes_bigint_booking_id_as_int(client):
    logic().view = booking_view(id=BIG_ID)
    response = client.get(f"/api/bookings/{BIG_ID}", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["id"] == str(BIG_ID)
    assert logic().calls[-1] == ("get", ADMIN, BIG_ID)
    assert isinstance(logic().calls[-1][2], int)


def test_detail_maps_not_found_and_permission_to_shared_contract(client):
    logic().error = NotFoundError("预约不存在")
    missing = client.get("/api/bookings/999", headers=auth(MEMBER))
    assert missing.status_code == 404
    assert missing.json()["action"] == "continue" and missing.json()["message"] == "预约不存在"

    logic().error = PermissionDenied("会员只能查看本人的预约")
    denied = client.get("/api/bookings/999", headers=auth(COACH))
    assert denied.status_code == 403
    assert denied.json()["errorType"] == "PermissionDenied"


# ===== 取消预约 =====


def test_cancel_maps_path_and_request_id_and_returns_cancelled_view(client):
    logic().view = booking_view(status="cancelled", closed_at=CREATED.replace(tzinfo=timezone.utc))
    response = client.post(f"/api/bookings/9001/cancel", headers=auth(MEMBER), json={"requestId": REQUEST_ID})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "cancelled"
    assert body["closedAt"] == "2026-11-21T06:30:00Z"
    name, actor, booking_id, request_id = logic().calls[-1]
    assert name == "cancel" and actor == MEMBER
    assert booking_id == 9001 and isinstance(booking_id, int) and request_id == REQUEST_ID


def test_coach_cancel_maps_to_not_found(client):
    logic().error = NotFoundError("预约不存在")
    response = client.post("/api/bookings/9001/cancel", headers=auth(COACH), json={"requestId": REQUEST_ID})
    assert response.status_code == 404
    assert response.json()["message"] == "预约不存在"


@pytest.mark.parametrize(("error", "message"), [
    (InvalidState("只有未开始且未签到的预约可以取消"), "只有未开始且未签到的预约可以取消"),
    (InvalidState("已到开课时间，不能取消"), "已到开课时间，不能取消"),
    (InvalidState("该预约已用于入场，不能取消"), "该预约已用于入场，不能取消"),
    (InvalidState("预约归属已变化，请重新查询"), "预约归属已变化，请重新查询"),
    (InvalidState("课包余额或占用与预约不一致，无法取消"), "课包余额或占用与预约不一致，无法取消"),
])
def test_cancel_maps_state_conflicts_to_409(client, error, message):
    logic().error = error
    response = client.post("/api/bookings/9001/cancel", headers=auth(RECEPTIONIST), json={"requestId": REQUEST_ID})
    assert response.status_code == 409
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "InvalidState"
    assert body["message"] == message


@pytest.mark.parametrize(("body", "fields"), [
    ({}, ["requestId"]),
    ({"requestId": REQUEST_ID, "extra": "unexpected_value"}, ["extra"]),
])
def test_invalid_cancel_shape_lists_fields(client, body, fields):
    response = client.post("/api/bookings/9001/cancel", headers=auth(MEMBER), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields
    assert "unexpected_value" not in response.text
    assert logic().calls == []


def test_cancel_rejects_malformed_request_id_with_422(client):
    response = client.post("/api/bookings/9001/cancel", headers=auth(MEMBER), json={"requestId": "not-a-uuid"})
    assert response.status_code == 422
    assert response.json()["message"] == "请求编号格式不合法"


def test_cancel_reports_unknown_outcome_with_identifiers(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=REQUEST_ID, record_id=9001)
    response = client.post("/api/bookings/9001/cancel", headers=auth(MEMBER), json={"requestId": REQUEST_ID})
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] == REQUEST_ID and body["recordId"] == "9001"


# ===== 按请求编号核实 =====


def test_by_request_returns_current_booking(client):
    response = client.get(f"/api/bookings/by-request/{REQUEST_ID}", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json() == expected_booking()
    assert logic().calls[-1] == ("by_request", RECEPTIONIST, REQUEST_ID)


def test_by_request_maps_missing_record_to_404(client):
    logic().error = NotFoundError("该请求编号没有对应的预约结果")
    response = client.get(f"/api/bookings/by-request/{REQUEST_ID}", headers=auth(ADMIN))
    assert response.status_code == 404
    assert response.json()["action"] == "continue"
    assert response.json()["message"] == "该请求编号没有对应的预约结果"


@pytest.mark.parametrize("request_id", ["not-a-uuid", "含中文的编号"])
def test_by_request_maps_malformed_request_id_to_404(client, request_id):
    """核实的路径编号不做 UUID 格式校验：格式不合法与查不到统一 404。"""
    response = client.get(f"/api/bookings/by-request/{request_id}", headers=auth(ADMIN))
    assert response.status_code == 404
    assert response.json()["message"] == "该请求编号没有对应的预约结果"


def test_by_request_maps_other_operation_to_409(client):
    logic().error = ConflictError("该请求编号对应其他操作")
    response = client.get(f"/api/bookings/by-request/{REQUEST_ID}", headers=auth(ADMIN))
    assert response.status_code == 409
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "ConflictError"
    assert body["message"] == "该请求编号对应其他操作"


# ===== 公共合同 =====


@pytest.mark.parametrize(("method", "path", "body"), [
    ("GET", "/api/bookings", None),
    ("POST", "/api/bookings", {"memberId": "12", "sessionId": "9001", "lessonPackageId": "34", "requestId": REQUEST_ID}),
    ("GET", "/api/bookings/9001", None),
    ("POST", "/api/bookings/9001/cancel", {"requestId": REQUEST_ID}),
    ("GET", f"/api/bookings/by-request/{REQUEST_ID}", None),
])
def test_booking_routes_require_login(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


@pytest.mark.parametrize("bad_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_path_id_is_rejected_before_logic(client, bad_id):
    detail = client.get(f"/api/bookings/{bad_id}", headers=auth(RECEPTIONIST))
    assert detail.status_code == 422
    assert detail.json()["fields"] == ["booking_id"]
    cancel = client.post(f"/api/bookings/{bad_id}/cancel", headers=auth(RECEPTIONIST), json={"requestId": REQUEST_ID})
    assert cancel.status_code == 422
    assert cancel.json()["fields"] == ["booking_id"]
    assert logic().calls == []


def test_naive_datetimes_are_serialized_as_utc(client):
    logic().view = booking_view(naive=True, checked_in_at=datetime(2026, 11, 21, 7, 0, 0))
    detail = client.get("/api/bookings/9001", headers=auth(MEMBER))
    assert detail.status_code == 200
    body = detail.json()
    assert body["bookedAt"] == "2026-11-21T06:30:00Z"
    assert body["checkedInAt"] == "2026-11-21T07:00:00Z"
    assert body["session"]["startsAt"] == "2099-01-05T02:00:00Z"
    assert body["session"]["createdAt"] == "2026-11-21T06:30:00Z"
    listed = client.get("/api/bookings", headers=auth(MEMBER))
    assert listed.status_code == 200
    assert listed.json()["items"][0]["bookedAt"] == "2026-11-21T06:30:00Z"


def test_response_omits_coach_phone(client):
    detail = client.get("/api/bookings/9001", headers=auth(MEMBER))
    assert detail.status_code == 200
    assert set(detail.json()["session"]["coach"]) == {"id", "name", "isActive", "createdAt", "updatedAt"}
