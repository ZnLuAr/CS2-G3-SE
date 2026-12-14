from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID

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
    Page,
    PageRequest,
    WaitlistInput,
    WaitlistQuery,
    WaitlistSummaryView,
    WaitlistView,
)
from src.web.main import create_app
from src.web.security import TokenManager


MEMBER = Actor(account_id=7, role="member", member_id=12, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
BIG_ID = 2**53 + 1
REQUEST_ID = "550e8400-e29b-41d4-a716-446655440000"
JOINED = datetime(2026, 12, 9, 2, 0, 0, tzinfo=timezone.utc)
CLOSED = datetime(2026, 12, 9, 8, 30, 0, tzinfo=timezone.utc)


def waitlist_view(naive: bool = False, **overrides: object) -> WaitlistView:
    """候补视图；overrides 换掉个别字段（例如退出后的 status 与 closed_at）。"""
    when = JOINED.replace(tzinfo=None) if naive else JOINED
    fields: dict = {
        "id": 5001,
        "member_id": 12,
        "session_id": 9001,
        "lesson_package_id": 34,
        "status": "waiting",
        "booking_id": None,
        "joined_at": when,
        "closed_at": None,
        "queue_position": 2,
    }
    fields.update(overrides)
    return WaitlistView(**fields)


class FakeReservationLogic:
    """记录路由交来的实参；error 不为空时抛出它，page / view 是成功时的返回值。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view: object = waitlist_view()
        self.page = Page(items=[waitlist_view()], total=1, page=1, page_size=20)
        self.summary = WaitlistSummaryView(session_id=9001, waiting_count=3)

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def join_waitlist(self, actor: Actor, data: WaitlistInput, request_id: str) -> WaitlistView:
        self.calls.append(("join", actor, data, request_id))
        # 与 Logic 合同一致：请求体编号格式不合法 422。
        _require_uuid(request_id)
        return self._reply(self.view)  # type: ignore[return-value]

    def leave_waitlist(self, actor: Actor, waitlist_id: int) -> WaitlistView:
        self.calls.append(("leave", actor, waitlist_id))
        return self._reply(self.view)  # type: ignore[return-value]

    def get_waitlist(self, actor: Actor, waitlist_id: int) -> WaitlistView:
        self.calls.append(("get", actor, waitlist_id))
        return self._reply(self.view)  # type: ignore[return-value]

    def get_waitlist_by_request(self, actor: Actor, request_id: str) -> WaitlistView:
        self.calls.append(("by_request", actor, request_id))
        # 与 Logic 合同一致：开启会话前先校验编号格式（422），查不到才 404。
        _require_uuid(request_id)
        return self._reply(self.view)  # type: ignore[return-value]

    def list_waitlist(self, actor: Actor, query: WaitlistQuery) -> Page[WaitlistView]:
        self.calls.append(("list", actor, query))
        if self.error is not None:
            raise self.error
        # 与服务合同一致：Page 带上实际使用的分页参数。
        return Page(
            items=self.page.items, total=self.page.total,
            page=query.paging.page, page_size=query.paging.page_size,
        )

    def get_waitlist_summary(self, actor: Actor, session_id: int) -> WaitlistSummaryView:
        self.calls.append(("summary", actor, session_id))
        return self._reply(self.summary)  # type: ignore[return-value]


def _require_uuid(request_id: str) -> None:
    """照 Logic 合同的口径：请求编号必须是标准小写 UUID，否则输入不合法。"""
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


def expected_view(**overrides: object) -> dict:
    """候补响应的完整形状；overrides 换掉个别字段（时间一律输出 UTC）。"""
    item: dict = {
        "id": "5001",
        "memberId": "12",
        "sessionId": "9001",
        "lessonPackageId": "34",
        "status": "waiting",
        "bookingId": None,
        "joinedAt": "2026-12-09T02:00:00Z",
        "closedAt": None,
        "queuePosition": 2,
    }
    item.update(overrides)
    return item


def join_body() -> dict:
    return {"memberId": "12", "sessionId": "9001", "lessonPackageId": "34", "requestId": REQUEST_ID}


# ===== 加入候补 =====


def test_join_maps_body_fields_and_serializes_camel_case(client):
    response = client.post("/api/waitlist", headers=auth(RECEPTIONIST), json=join_body())
    assert response.status_code == 200
    assert response.json() == expected_view()
    name, actor, data, request_id = logic().calls[-1]
    assert name == "join" and actor == RECEPTIONIST and request_id == REQUEST_ID
    assert data == WaitlistInput(member_id=12, session_id=9001, lesson_package_id=34)


def test_member_joins_for_self_and_promoted_view_links_booking(client):
    logic().view = waitlist_view(
        status="promoted", booking_id=7001, closed_at=CLOSED, queue_position=None,
    )
    response = client.post("/api/waitlist", headers=auth(MEMBER), json=join_body())
    assert response.status_code == 200
    body = response.json()
    assert body == expected_view(
        status="promoted", bookingId="7001", closedAt="2026-12-09T08:30:00Z", queuePosition=None,
    )
    assert logic().calls[-1][0] == "join" and logic().calls[-1][1] == MEMBER


@pytest.mark.parametrize(("body", "fields"), [
    ({"sessionId": "9001", "lessonPackageId": "34", "requestId": REQUEST_ID}, ["memberId"]),
    ({"memberId": "12", "lessonPackageId": "34", "requestId": REQUEST_ID}, ["sessionId"]),
    ({"memberId": "12", "sessionId": "9001", "requestId": REQUEST_ID}, ["lessonPackageId"]),
    ({"memberId": "12", "sessionId": "9001", "lessonPackageId": "34"}, ["requestId"]),
    (join_body() | {"memberId": 12}, ["memberId"]),
    (join_body() | {"extra": "unexpected_value"}, ["extra"]),
])
def test_invalid_join_shape_lists_fields_without_echoing_values(client, body, fields):
    response = client.post("/api/waitlist", headers=auth(RECEPTIONIST), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields
    assert "unexpected_value" not in response.text
    assert logic().calls == []


@pytest.mark.parametrize("actor_with_error", [("COACH", "教练不能代会员加入候补"), ("MEMBER", "只能为本人加入候补")])
def test_join_rejects_disallowed_roles_with_403(client, actor_with_error):
    role, message = actor_with_error
    actor = {"COACH": COACH, "MEMBER": MEMBER}[role]
    logic().error = PermissionDenied(message)
    response = client.post("/api/waitlist", headers=auth(actor), json=join_body())
    assert response.status_code == 403
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "PermissionDenied"
    assert body["message"] == message


@pytest.mark.parametrize("error", [
    NotFoundError("会员档案不存在"),
    NotFoundError("课次不存在"),
    NotFoundError("私教课包不存在"),
])
def test_join_maps_missing_records_to_404(client, error):
    logic().error = error
    response = client.post("/api/waitlist", headers=auth(MEMBER), json=join_body())
    assert response.status_code == 404
    assert response.json()["action"] == "continue" and response.json()["message"] == error.message


@pytest.mark.parametrize(("error", "message"), [
    (ConflictError("该会员在该课次已有预约记录"), "该会员在该课次已有预约记录"),
    (ConflictError("该会员在该课次已有候补记录"), "该会员在该课次已有候补记录"),
    (ConflictError("该请求编号已用于其他内容，请使用新的请求编号"), "该请求编号已用于其他内容，请使用新的请求编号"),
    (InsufficientLessonCredits("私教课包可用课节不足"), "私教课包可用课节不足"),
    (ScheduleConflict("该会员在该时段已有其他预约"), "该会员在该时段已有其他预约"),
    (InvalidState("会员已归档，不能加入候补"), "会员已归档，不能加入候补"),
    (InvalidState("课次不在可预约状态"), "课次不在可预约状态"),
    (InvalidState("已到开课时间，不能加入候补"), "已到开课时间，不能加入候补"),
    (InvalidState("该课次尚有空位，请直接预约"), "该课次尚有空位，请直接预约"),
    (InvalidState("该会员在该课次的候补已被关闭，不能再次加入"), "该会员在该课次的候补已被关闭，不能再次加入"),
    (CapacityExceeded("该课次已满"), "该课次已满"),
])
def test_join_maps_conflicts_to_409_with_server_message(client, error, message):
    logic().error = error
    response = client.post("/api/waitlist", headers=auth(MEMBER), json=join_body())
    assert response.status_code == 409
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == type(error).__name__
    assert body["message"] == message


def test_join_reports_unknown_outcome_with_identifiers(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=REQUEST_ID, record_id=5001)
    response = client.post("/api/waitlist", headers=auth(MEMBER), json=join_body())
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] == REQUEST_ID and body["recordId"] == "5001"


@pytest.mark.parametrize(("request_id", "message"), [
    ("not-a-uuid", "请求编号格式不合法"),
    ("245d76fe-87de-4b15-b167-D625353C90B2", "请求编号必须是标准小写 UUID"),
])
def test_join_rejects_malformed_request_id_with_422(client, request_id, message):
    response = client.post(
        "/api/waitlist", headers=auth(RECEPTIONIST), json=join_body() | {"requestId": request_id},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["message"] == message
    assert "fields" not in body


# ===== 候补列表 =====


def test_list_maps_query_parameters_to_waitlist_query(client):
    response = client.get(
        "/api/waitlist?page=2&pageSize=50&memberId=12&sessionId=9001&status=waiting",
        headers=auth(ADMIN),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["items"] == [expected_view()]
    assert body["total"] == 1 and body["page"] == 2 and body["pageSize"] == 50
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == ADMIN
    assert query == WaitlistQuery(
        member_id=12,
        session_id=9001,
        status="waiting",
        paging=PageRequest(page=2, page_size=50),
    )


def test_list_defaults_to_first_page_of_twenty_without_filters(client):
    response = client.get("/api/waitlist", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == MEMBER
    assert query == WaitlistQuery()


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=x", "page"),
    ("pageSize=0", "pageSize"), ("pageSize=101", "pageSize"),
    ("memberId=abc", "memberId"), ("memberId=01", "memberId"), ("memberId=9223372036854775808", "memberId"),
    ("sessionId=abc", "sessionId"),
    ("status=deleted", "status"),
])
def test_list_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/waitlist?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == []


def test_list_rejects_coach_with_403(client):
    logic().error = PermissionDenied("教练请使用候补人数查询")
    response = client.get("/api/waitlist", headers=auth(COACH))
    assert response.status_code == 403
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "PermissionDenied"
    assert body["message"] == "教练请使用候补人数查询"


# ===== 候补详情 =====


def test_detail_passes_bigint_waitlist_id_as_int(client):
    logic().view = waitlist_view(id=BIG_ID)
    response = client.get(f"/api/waitlist/{BIG_ID}", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["id"] == str(BIG_ID)
    assert logic().calls[-1] == ("get", ADMIN, BIG_ID)
    assert isinstance(logic().calls[-1][2], int)


def test_detail_maps_not_found_and_permission_to_shared_contract(client):
    logic().error = NotFoundError("候补记录不存在")
    missing = client.get("/api/waitlist/999", headers=auth(MEMBER))
    assert missing.status_code == 404
    assert missing.json()["action"] == "continue" and missing.json()["message"] == "候补记录不存在"

    logic().error = NotFoundError("候补记录不存在")
    coach = client.get("/api/waitlist/999", headers=auth(COACH))
    assert coach.status_code == 404


# ===== 退出候补 =====


def test_leave_has_no_body_and_returns_cancelled_view(client):
    logic().view = waitlist_view(status="cancelled", closed_at=CLOSED, queue_position=None)
    response = client.post("/api/waitlist/5001/leave", headers=auth(MEMBER))
    assert response.status_code == 200
    body = response.json()
    assert body == expected_view(status="cancelled", closedAt="2026-12-09T08:30:00Z", queuePosition=None)
    assert logic().calls[-1] == ("leave", MEMBER, 5001)
    assert isinstance(logic().calls[-1][2], int)


def test_leave_maps_missing_and_state_conflicts(client):
    logic().error = NotFoundError("候补记录不存在")
    missing = client.post("/api/waitlist/999/leave", headers=auth(RECEPTIONIST))
    assert missing.status_code == 404
    assert missing.json()["message"] == "候补记录不存在"

    logic().error = InvalidState("候补已转正为正式预约，请按取消预约流程处理")
    promoted = client.post("/api/waitlist/5001/leave", headers=auth(MEMBER))
    assert promoted.status_code == 409
    body = promoted.json()
    assert body["action"] == "continue" and body["errorType"] == "InvalidState"
    assert body["message"] == "候补已转正为正式预约，请按取消预约流程处理"


@pytest.mark.parametrize(("body", "fields"), [
    ({"requestId": REQUEST_ID}, ["requestId"]),
    ({}, []),
])
def test_leave_rejects_any_body_fields(client, body, fields):
    """退出候补没有请求体：带字段的请求 422；空对象与不带体一样按无体处理。"""
    response = client.post("/api/waitlist/5001/leave", headers=auth(MEMBER), json=body)
    if fields:
        assert response.status_code == 422
        assert response.json()["fields"] == fields
        assert logic().calls == []
    else:
        assert response.status_code == 200


def test_leave_storage_error_exits_with_503(client):
    logic().error = StorageError("退出候补失败")
    response = client.post("/api/waitlist/5001/leave", headers=auth(MEMBER))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "exit"
    assert body["message"] == "服务暂时不可用，请联系维护人员检查。"
    assert body["requestId"] is None and body["recordId"] is None


def test_leave_unknown_outcome_reports_record_id_for_verification(client):
    """退出候补没有请求编号：结果未知时响应只带候补编号，客户端按编号重读详情核实。"""
    logic().error = OutcomeUnknownError("退出结果未知", record_id=5001)
    response = client.post("/api/waitlist/5001/leave", headers=auth(MEMBER))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["message"] == "请求结果尚未确认，请查询原请求"
    assert body["requestId"] is None and body["recordId"] == "5001"


# ===== 按请求编号核实 =====


def test_by_request_returns_current_waitlist(client):
    response = client.get(f"/api/waitlist/by-request/{REQUEST_ID}", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json() == expected_view()
    assert logic().calls[-1] == ("by_request", RECEPTIONIST, REQUEST_ID)


def test_by_request_maps_missing_record_to_404(client):
    logic().error = NotFoundError("该请求编号没有对应的候补结果")
    response = client.get(f"/api/waitlist/by-request/{REQUEST_ID}", headers=auth(ADMIN))
    assert response.status_code == 404
    assert response.json()["action"] == "continue"
    assert response.json()["message"] == "该请求编号没有对应的候补结果"


@pytest.mark.parametrize("request_id", ["not-a-uuid", "含中文的编号"])
def test_by_request_rejects_malformed_request_id_with_422(client, request_id):
    """路径编号在查询前先校验格式：格式不合法返回 422，与 Logic 的口径一致。"""
    response = client.get(f"/api/waitlist/by-request/{request_id}", headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue"
    assert body["message"] == "请求编号格式不合法"
    assert "fields" not in body


def test_by_request_maps_other_operation_to_409(client):
    logic().error = ConflictError("该请求编号对应其他操作")
    response = client.get(f"/api/waitlist/by-request/{REQUEST_ID}", headers=auth(ADMIN))
    assert response.status_code == 409
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "ConflictError"
    assert body["message"] == "该请求编号对应其他操作"


# ===== 课次候补人数汇总 =====


def test_summary_returns_count_without_queue_details(client):
    response = client.get("/api/sessions/9001/waitlist-summary", headers=auth(COACH))
    assert response.status_code == 200
    assert response.json() == {"sessionId": "9001", "waitingCount": 3}
    assert logic().calls[-1] == ("summary", COACH, 9001)
    assert isinstance(logic().calls[-1][2], int)


def test_summary_maps_missing_session_to_404(client):
    logic().error = NotFoundError("课次不存在")
    member = client.get("/api/sessions/9001/waitlist-summary", headers=auth(MEMBER))
    assert member.status_code == 404
    assert member.json()["message"] == "课次不存在"

    logic().error = NotFoundError("课次不存在")
    other_coach = client.get("/api/sessions/9001/waitlist-summary", headers=auth(COACH))
    assert other_coach.status_code == 404


# ===== 公共合同 =====


@pytest.mark.parametrize(("method", "path", "body"), [
    ("POST", "/api/waitlist", join_body()),
    ("GET", "/api/waitlist", None),
    ("GET", "/api/waitlist/5001", None),
    ("POST", "/api/waitlist/5001/leave", None),
    ("GET", f"/api/waitlist/by-request/{REQUEST_ID}", None),
    ("GET", "/api/sessions/9001/waitlist-summary", None),
])
def test_waitlist_routes_require_login(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


@pytest.mark.parametrize("bad_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_path_id_is_rejected_before_logic(client, bad_id):
    detail = client.get(f"/api/waitlist/{bad_id}", headers=auth(RECEPTIONIST))
    assert detail.status_code == 422
    assert detail.json()["fields"] == ["waitlist_id"]
    leave = client.post(f"/api/waitlist/{bad_id}/leave", headers=auth(RECEPTIONIST))
    assert leave.status_code == 422
    assert leave.json()["fields"] == ["waitlist_id"]
    summary = client.get(f"/api/sessions/{bad_id}/waitlist-summary", headers=auth(COACH))
    assert summary.status_code == 422
    assert summary.json()["fields"] == ["session_id"]
    assert logic().calls == []


def test_naive_datetimes_are_serialized_as_utc(client):
    logic().view = waitlist_view(naive=True, closed_at=datetime(2026, 12, 9, 8, 30, 0))
    detail = client.get("/api/waitlist/5001", headers=auth(MEMBER))
    assert detail.status_code == 200
    body = detail.json()
    assert body["joinedAt"] == "2026-12-09T02:00:00Z"
    assert body["closedAt"] == "2026-12-09T08:30:00Z"
    listed = client.get("/api/waitlist", headers=auth(MEMBER))
    assert listed.status_code == 200
    assert listed.json()["items"][0]["joinedAt"] == "2026-12-09T02:00:00Z"
