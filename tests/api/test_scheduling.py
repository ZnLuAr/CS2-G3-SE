"""课次写路由的替身测试：排课、按请求编号核实、取消与结束。

用假 Logic 记录路由交来的实参并返回预设视图，不依赖真实用例实现；
异常路径由替身抛出项目异常，经全局错误处理映射为 HTTP 状态。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import (
    ConflictError,
    InvalidInputError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
    ScheduleConflict,
)
from src.errors.storage import OutcomeUnknownError, StorageError
from src.models.contracts import (
    Actor,
    CoachView,
    CourseView,
    RoomView,
    SessionInput,
    SessionView,
)
from src.services.member_service import normalize_request_id
from src.web.main import create_app
from src.web.security import TokenManager


MEMBER = Actor(account_id=7, role="member", member_id=12, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
REQUEST_ID = "550e8400-e29b-41d4-a716-446655440000"
OTHER_REQUEST_ID = "03b8c80e-1993-4b0f-b0e9-16a359eedc53"
BIG_ID = 2**53 + 1
CREATED_AT = datetime(2026, 11, 21, 6, 30, 0, tzinfo=timezone.utc)
TZ_PLUS_8 = timezone(timedelta(hours=8))


def session_view(session_id: int = 9001, status: str = "scheduled") -> SessionView:
    """课次视图，内嵌的教练带电话，用来断言响应里没有它。"""
    return SessionView(
        id=session_id,
        course=CourseView(
            id=21, name="体态评估体验课", description="60 分钟一对一体测与动作评估",
            kind="private", duration_minutes=60, is_active=True,
            created_at=CREATED_AT, updated_at=CREATED_AT,
        ),
        coach=CoachView(
            id=13, name="李教练", phone="13800000000", is_active=True,
            created_at=CREATED_AT, updated_at=CREATED_AT,
        ),
        room=RoomView(
            id=4, name="私教室 B", location="2 层东区", is_active=True,
            created_at=CREATED_AT, updated_at=CREATED_AT,
        ),
        course_name="体态评估体验课",
        kind="private",
        duration_minutes=60,
        starts_at=datetime(2099, 1, 5, 2, 0, 0, tzinfo=timezone.utc),
        ends_at=datetime(2099, 1, 5, 3, 0, 0, tzinfo=timezone.utc),
        capacity=1,
        occupied_count=0,
        available_count=1,
        status=status,
        created_at=CREATED_AT,
        updated_at=CREATED_AT,
    )


def create_body(**overrides: object) -> dict:
    body = {
        "courseId": "21",
        "coachId": "13",
        "roomId": "4",
        "startsAt": "2099-01-05T10:00:00+08:00",
        "endsAt": "2099-01-05T11:00:00+08:00",
        "requestId": REQUEST_ID,
    }
    body.update(overrides)
    return body


def expected_view(status: str = "scheduled", session_id: int = 9001) -> dict:
    created = "2026-11-21T06:30:00Z"
    return {
        "id": str(session_id),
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
        "status": status,
        "createdAt": created,
        "updatedAt": created,
    }


class FakeSchedulingCourseLogic:
    """课程逻辑替身：记录路由交来的实参；error 不为空时抛出它，view 是成功时的返回值。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view = session_view()

    def _reply(self, result: SessionView) -> SessionView:
        if self.error is not None:
            raise self.error
        return result

    def create_session(self, actor: Actor, data: SessionInput, request_id: str) -> SessionView:
        self.calls.append(("create", actor, data, request_id))
        return self._reply(self.view)

    def get_session_by_request(self, actor: Actor, request_id: str) -> SessionView:
        self.calls.append(("by_request", actor, request_id))
        # 与真实用例同口径：编号格式校验在开启查询会话之前（合同 4.2）。
        normalize_request_id(request_id)
        return self._reply(self.view)

    def complete_session(self, actor: Actor, session_id: int) -> SessionView:
        self.calls.append(("complete", actor, session_id))
        return self._reply(self.view)


class FakeReservationLogic:
    """预约逻辑替身：取消课次的编排（释放预约、关闭候补）在真实用例里完成。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view = session_view(status="cancelled")

    def cancel_session(self, actor: Actor, session_id: int, request_id: str) -> SessionView:
        self.calls.append(("cancel_session", actor, session_id, request_id))
        if self.error is not None:
            raise self.error
        return self.view


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(
            courses=FakeSchedulingCourseLogic(), reservations=FakeReservationLogic(),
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
    with TestClient(create_app(settings())) as client:
        yield client


def course_logic() -> FakeSchedulingCourseLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.courses


def reservation_logic() -> FakeReservationLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.reservations


# ===== 创建课次 =====


def test_create_maps_body_fields_and_request_id(client):
    response = client.post("/api/sessions", headers=auth(ADMIN), json=create_body())
    assert response.status_code == 200
    assert response.json() == expected_view()
    name, actor, data, request_id = course_logic().calls[-1]
    assert name == "create" and actor == ADMIN and request_id == REQUEST_ID
    assert data == SessionInput(
        course_id=21,
        coach_id=13,
        room_id=4,
        starts_at=datetime(2099, 1, 5, 10, 0, tzinfo=TZ_PLUS_8),
        ends_at=datetime(2099, 1, 5, 11, 0, tzinfo=TZ_PLUS_8),
    )


def test_create_passes_bigint_ids_as_int(client):
    big = str(BIG_ID)
    response = client.post(
        "/api/sessions", headers=auth(ADMIN),
        json=create_body(courseId=big, coachId=big, roomId=big),
    )
    assert response.status_code == 200
    assert response.json()["id"] == "9001"
    _, _, data, _ = course_logic().calls[-1]
    assert data.course_id == BIG_ID and data.coach_id == BIG_ID and data.room_id == BIG_ID


def test_create_passes_naive_datetimes_through_to_logic(client):
    """路由不判断时区：无时区值原样进入用例，由 Logic 在进事务前校验并抛 422。"""
    response = client.post(
        "/api/sessions", headers=auth(ADMIN),
        json=create_body(startsAt="2099-01-05T02:00:00", endsAt="2099-01-05T03:00:00"),
    )
    assert response.status_code == 200
    _, _, data, _ = course_logic().calls[-1]
    assert data.starts_at.tzinfo is None and data.ends_at.tzinfo is None


@pytest.mark.parametrize(("overrides", "field"), [
    ({"courseId": "abc"}, "courseId"),
    ({"courseId": 21}, "courseId"),
    ({"coachId": None}, "coachId"),
    ({"roomId": ""}, "roomId"),
    ({"startsAt": "yesterday"}, "startsAt"),
    ({"endsAt": 2099}, "endsAt"),
    ({"requestId": 42}, "requestId"),
])
def test_invalid_create_values_list_fields_before_logic(client, overrides, field):
    response = client.post("/api/sessions", headers=auth(ADMIN), json=create_body(**overrides))
    assert response.status_code == 422
    body = response.json()
    assert body["errorType"] == "RequestValidationError" and body["fields"] == [field]
    assert course_logic().calls == [] and reservation_logic().calls == []


@pytest.mark.parametrize("missing", ["courseId", "coachId", "roomId", "startsAt", "endsAt", "requestId"])
def test_missing_create_fields_are_rejected_before_logic(client, missing):
    body = {key: value for key, value in create_body().items() if key != missing}
    response = client.post("/api/sessions", headers=auth(ADMIN), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == [missing]
    assert course_logic().calls == []


def test_extra_create_field_is_rejected_before_logic(client):
    response = client.post("/api/sessions", headers=auth(ADMIN), json=create_body(extra=1))
    assert response.status_code == 422
    assert response.json()["fields"] == ["extra"]
    assert course_logic().calls == []


def test_create_request_id_format_error_is_reported_as_422(client):
    """请求编号格式由 Logic 在进入事务前校验（合同 4.2），映射为 422 且不带 fields。"""
    course_logic().error = InvalidInputError("请求编号格式不合法")
    response = client.post("/api/sessions", headers=auth(ADMIN), json=create_body(requestId="not-a-uuid"))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["message"] == "请求编号格式不合法"
    assert "fields" not in body


@pytest.mark.parametrize(("error", "status", "error_type"), [
    (lambda: PermissionDenied("当前角色不能排课"), 403, "PermissionDenied"),
    (lambda: NotFoundError("课程模板不存在"), 404, "NotFoundError"),
    (lambda: NotFoundError("教练不存在"), 404, "NotFoundError"),
    (lambda: NotFoundError("场地不存在"), 404, "NotFoundError"),
    (lambda: ScheduleConflict("教练或场地在该时段已有课次"), 409, "ScheduleConflict"),
    (lambda: ConflictError("该请求编号已用于其他内容，请使用新的请求编号"), 409, "ConflictError"),
    (lambda: InvalidState("课程模板已停用，不能排课"), 409, "InvalidState"),
    (lambda: InvalidState("教练已停用，不能排课"), 409, "InvalidState"),
    (lambda: InvalidState("开始时刻已到，不能再排该课次"), 409, "InvalidState"),
    (lambda: InvalidInputError("课程类型不支持排课"), 422, "InvalidInputError"),
    (lambda: InvalidInputError("起止时间差必须等于模板时长"), 422, "InvalidInputError"),
])
def test_create_business_rejections_keep_the_shared_contract(client, error, status, error_type):
    exc = error()
    course_logic().error = exc
    response = client.post("/api/sessions", headers=auth(ADMIN), json=create_body())
    assert response.status_code == status
    body = response.json()
    assert body["action"] == "continue"
    assert body["errorType"] == error_type and body["message"] == exc.message
    assert body["requestId"] is None and body["recordId"] is None


def test_create_reports_unknown_outcome_with_identifiers(client):
    course_logic().error = OutcomeUnknownError("提交结果未知", request_id=REQUEST_ID, record_id=9002)
    response = client.post("/api/sessions", headers=auth(ADMIN), json=create_body())
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] == REQUEST_ID and body["recordId"] == "9002"


# ===== 按请求编号核实 =====


def test_verification_returns_session_view(client):
    response = client.get(f"/api/sessions/by-request/{REQUEST_ID}", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == expected_view()
    assert course_logic().calls[-1] == ("by_request", ADMIN, REQUEST_ID)


@pytest.mark.parametrize(("malformed", "message"), [
    ("not-a-uuid", "请求编号格式不合法"),
    ("550E8400-E29B-41D4-A716-446655440000", "请求编号必须是标准小写 UUID"),
    ("{550e8400-e29b-41d4-a716-446655440000}", "请求编号必须是标准小写 UUID"),
])
def test_verification_malformed_request_id_is_reported_as_422(client, malformed, message):
    """编号格式在查询前校验（Logic 进会话前跑 normalize_request_id）：非 UUID、大写、花括号都不合法。"""
    response = client.get(f"/api/sessions/by-request/{malformed}", headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["message"] == message
    assert "fields" not in body


def test_verification_unknown_valid_request_id_is_not_found(client):
    course_logic().error = NotFoundError("该请求编号没有对应的课次结果")
    response = client.get(f"/api/sessions/by-request/{OTHER_REQUEST_ID}", headers=auth(ADMIN))
    assert response.status_code == 404
    assert response.json()["message"] == "该请求编号没有对应的课次结果"


def test_verification_conflicting_operation_maps_to_conflict(client):
    course_logic().error = ConflictError("该请求编号对应其他操作")
    response = client.get(f"/api/sessions/by-request/{REQUEST_ID}", headers=auth(ADMIN))
    assert response.status_code == 409
    assert response.json()["errorType"] == "ConflictError"


# ===== 取消课次 =====


def test_cancel_routes_to_reservation_logic_with_request_id(client):
    response = client.post("/api/sessions/9001/cancel", headers=auth(ADMIN), json={"requestId": REQUEST_ID})
    assert response.status_code == 200
    assert response.json() == expected_view(status="cancelled")
    assert course_logic().calls == []
    assert reservation_logic().calls[-1] == ("cancel_session", ADMIN, 9001, REQUEST_ID)


def test_cancel_passes_bigint_session_id_as_int(client):
    response = client.post(f"/api/sessions/{BIG_ID}/cancel", headers=auth(ADMIN), json={"requestId": REQUEST_ID})
    assert response.status_code == 200
    assert reservation_logic().calls[-1] == ("cancel_session", ADMIN, BIG_ID, REQUEST_ID)
    assert isinstance(reservation_logic().calls[-1][2], int)


@pytest.mark.parametrize(("error", "status", "error_type"), [
    (lambda: PermissionDenied("只有管理员可以取消课次"), 403, "PermissionDenied"),
    (lambda: NotFoundError("课次不存在"), 404, "NotFoundError"),
    (lambda: InvalidState("课次已完成，不能取消"), 409, "InvalidState"),
    (lambda: InvalidState("课次已取消"), 409, "InvalidState"),
    (lambda: ConflictError("该请求编号已用于其他内容，请使用新的请求编号"), 409, "ConflictError"),
])
def test_cancel_rejections_keep_the_shared_contract(client, error, status, error_type):
    exc = error()
    reservation_logic().error = exc
    response = client.post("/api/sessions/9001/cancel", headers=auth(ADMIN), json={"requestId": REQUEST_ID})
    assert response.status_code == status
    body = response.json()
    assert body["errorType"] == error_type and body["message"] == exc.message


def test_cancel_reports_unknown_outcome_with_session_record_id(client):
    reservation_logic().error = OutcomeUnknownError("提交结果未知", request_id=REQUEST_ID, record_id=9001)
    response = client.post("/api/sessions/9001/cancel", headers=auth(ADMIN), json={"requestId": REQUEST_ID})
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] == REQUEST_ID and body["recordId"] == "9001"


# ===== 结束课次 =====


def test_complete_forwards_each_call_and_returns_current_view(client):
    """结束课次的幂等由 Service 的状态复核保证：这里只断言路由每次调用都转发，并返回 Logic 当前的视图。"""
    first = client.post("/api/sessions/9001/complete", headers=auth(COACH))
    assert first.status_code == 200
    assert first.json() == expected_view()
    assert course_logic().calls[-1] == ("complete", COACH, 9001)

    course_logic().view = session_view(status="completed")
    second = client.post("/api/sessions/9001/complete", headers=auth(COACH))
    assert second.status_code == 200
    assert second.json() == expected_view(status="completed")
    assert course_logic().calls[-1] == ("complete", COACH, 9001)


def test_complete_hides_missing_or_forbidden_sessions_as_not_found(client):
    """结束课次的越权与不存在统一 404，不泄露存在性（判定在 Service）。"""
    course_logic().error = NotFoundError("课次不存在")
    response = client.post("/api/sessions/9001/complete", headers=auth(RECEPTIONIST))
    assert response.status_code == 404
    assert response.json()["message"] == "课次不存在"


@pytest.mark.parametrize("message", [
    "课次已取消，不能结束",
    "课次尚未下课，不能结束",
    "仍有已预约或已签到的学员，结算后才能结束课次",
])
def test_complete_state_rejections_are_conflicts(client, message):
    course_logic().error = InvalidState(message)
    response = client.post("/api/sessions/9001/complete", headers=auth(COACH))
    assert response.status_code == 409
    body = response.json()
    assert body["errorType"] == "InvalidState" and body["message"] == message


def test_complete_reports_unknown_outcome_with_session_record_id(client):
    course_logic().error = OutcomeUnknownError("提交结果未知", record_id=9001)
    response = client.post("/api/sessions/9001/complete", headers=auth(COACH))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] is None and body["recordId"] == "9001"


# ===== 路径编号与登录门槛 =====


@pytest.mark.parametrize(("path", "payload"), [
    ("/api/sessions/abc/cancel", {"requestId": REQUEST_ID}),
    ("/api/sessions/0/complete", None),
    ("/api/sessions/1.0/cancel", {"requestId": REQUEST_ID}),
    ("/api/sessions/9223372036854775808/complete", None),
])
def test_invalid_path_id_is_rejected_before_logic(client, path, payload):
    response = client.post(path, headers=auth(ADMIN), json=payload)
    assert response.status_code == 422
    assert response.json()["fields"] == ["session_id"]
    assert course_logic().calls == [] and reservation_logic().calls == []


@pytest.mark.parametrize(("method", "path", "payload"), [
    ("POST", "/api/sessions", create_body()),
    ("GET", f"/api/sessions/by-request/{REQUEST_ID}", None),
    ("POST", "/api/sessions/9001/cancel", {"requestId": REQUEST_ID}),
    ("POST", "/api/sessions/9001/complete", None),
])
def test_scheduling_routes_require_login(client, method, path, payload):
    response = client.request(method, path, json=payload)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


def test_storage_errors_use_the_service_unavailable_exit_contract(client):
    reservation_logic().error = StorageError("取消课次失败")
    response = client.post("/api/sessions/9001/cancel", headers=auth(ADMIN), json={"requestId": REQUEST_ID})
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "exit" and body["errorType"] == "StorageError"
    assert body["message"] == "服务暂时不可用，请联系维护人员检查。"
    assert body["requestId"] is None and body["recordId"] is None
