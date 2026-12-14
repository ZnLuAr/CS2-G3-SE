from __future__ import annotations

import io
import logging
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import ConflictError, InvalidInputError, InvalidState, LessonPackageNotEligible, NotFoundError, PermissionDenied, SessionNotFull
from src.errors.storage import OutcomeUnknownError
from src.models.contracts import (
    Actor,
    GymMembershipView,
    MemberInput,
    MemberQuery,
    MemberView,
    Page,
    PageRequest,
)
from src.web.main import create_app
from src.web.security import TokenManager


RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
REQUEST_ID = "550e8400-e29b-41d4-a716-446655440000"
CREATED = datetime(2026, 10, 19, 2, 0, 0, tzinfo=timezone.utc)
BIG_ID = 2**53 + 1
ALICE = MemberView(id=BIG_ID, name="Alice", phone=None, status="active", archived_at=None, created_at=CREATED, updated_at=CREATED)
EVE = MemberView(id=14, name="Eve", phone="13800000000", status="archived", archived_at=CREATED, created_at=CREATED, updated_at=CREATED)


class FakeMemberLogic:
    """记录调用参数并返回预设结果；设置 error 时抛出业务异常。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view = ALICE
        self.page = Page(items=[ALICE, EVE], total=2, page=1, page_size=20)

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def list_members(self, actor: Actor, query: MemberQuery) -> Page[MemberView]:
        self.calls.append(("list", actor, query))
        # 与服务合同一致：Page 带上实际使用的分页参数。
        page = Page(items=self.page.items, total=self.page.total, page=query.paging.page, page_size=query.paging.page_size)
        return self._reply(page)

    def create_member(self, actor: Actor, data: MemberInput, request_id: str) -> MemberView:
        self.calls.append(("create", actor, data, request_id))
        return self._reply(self.view)

    def get_member_by_request(self, actor: Actor, request_id: str) -> MemberView:
        self.calls.append(("by_request", actor, request_id))
        return self._reply(self.view)

    def get_member(self, actor: Actor, member_id: int) -> MemberView:
        self.calls.append(("get", actor, member_id))
        return self._reply(self.view)

    def update_member(self, actor: Actor, member_id: int, data: MemberInput) -> MemberView:
        self.calls.append(("update", actor, member_id, data))
        return self._reply(self.view)

    def set_member_status(self, actor: Actor, member_id: int, status: str) -> MemberView:
        self.calls.append(("set_status", actor, member_id, status))
        return self._reply(self.view)


class FakeMembershipLogic:
    """会员路由里资格摘要一条调用的替身；记录参数并返回预设结果。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.membership = GymMembershipView(
            member_id=BIG_ID, business_date=date(2026, 12, 9),
            is_member=True, eligible_card_ids=(31, 32),
        )

    def get_gym_membership(
        self, actor: Actor, member_id: int, business_date: date | None = None,
    ) -> GymMembershipView:
        self.calls.append(("membership", actor, member_id, business_date))
        if self.error is not None:
            raise self.error
        return self.membership


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(members=FakeMemberLogic(), entitlements=FakeMembershipLogic())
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


def logic() -> FakeMemberLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.members


def expected_view(view: MemberView, created: str = "2026-10-19T02:00:00Z") -> dict:
    return {
        "id": str(view.id), "name": view.name, "phone": view.phone, "status": view.status,
        "archivedAt": None if view.archived_at is None else created,
        "createdAt": created, "updatedAt": created,
    }


def test_list_maps_query_parameters_and_serializes_camel_case(client):
    response = client.get(
        "/api/members?page=2&pageSize=50&memberId=12&keyword=ali&status=active", headers=auth(RECEPTIONIST),
    )
    assert response.status_code == 200
    assert response.json() == {
        "items": [expected_view(ALICE), expected_view(EVE)], "total": 2, "page": 2, "pageSize": 50,
    }
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == RECEPTIONIST
    assert query == MemberQuery(member_id=12, keyword="ali", status="active", paging=PageRequest(page=2, page_size=50))


def test_list_defaults_to_first_page_of_twenty_without_filters(client):
    response = client.get("/api/members", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    assert logic().calls[-1][2] == MemberQuery()


def test_list_passes_overlong_keyword_to_logic_without_truncation(client):
    """路由层不截断关键词：超过上限的关键词原样交给用例层，由服务层按输入不合法拒绝。"""
    keyword = "x" * 101
    response = client.get(f"/api/members?keyword={keyword}", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert logic().calls[-1][2].keyword == keyword


def test_list_overlong_keyword_rejected_by_service_maps_to_422_continue(client):
    """服务层拒绝超长关键词时，接口返回 422、可继续，提示原样返回，不带字段清单。"""
    logic().error = InvalidInputError("搜索关键词最多 100 字")
    response = client.get(f"/api/members?keyword={'x' * 101}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "InvalidInputError"
    assert body["message"] == "搜索关键词最多 100 字"
    assert "fields" not in body


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=x", "page"), ("pageSize=0", "pageSize"), ("pageSize=101", "pageSize"),
    ("memberId=abc", "memberId"), ("memberId=01", "memberId"), ("memberId=9223372036854775808", "memberId"),
    ("status=deleted", "status"),
])
def test_list_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/members?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == []


@pytest.mark.parametrize(("method", "path", "body"), [
    ("GET", "/api/members", None),
    ("POST", "/api/members", {"name": "Alice", "phone": None, "requestId": REQUEST_ID}),
    ("GET", "/api/members/12", None),
    ("PUT", "/api/members/12", {"name": "Alice", "phone": None}),
    ("GET", f"/api/members/by-request/{REQUEST_ID}", None),
    ("POST", "/api/members/12/status", {"status": "archived"}),
])
def test_member_routes_require_login(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


def test_business_errors_keep_the_shared_contract(client):
    logic().error = PermissionDenied("当前角色不能查询会员列表")
    denied = client.get("/api/members", headers=auth(COACH))
    assert denied.status_code == 403
    assert denied.json()["action"] == "continue" and denied.json()["errorType"] == "PermissionDenied"
    assert denied.json()["message"] == "当前角色不能查询会员列表"

    logic().error = NotFoundError("会员档案不存在")
    missing = client.get("/api/members/999", headers=auth(RECEPTIONIST))
    assert missing.status_code == 404
    assert missing.json()["action"] == "continue"

    logic().error = ConflictError("该请求编号对应其他操作")
    conflict = client.get(f"/api/members/by-request/{REQUEST_ID}", headers=auth(RECEPTIONIST))
    assert conflict.status_code == 409
    assert conflict.json()["errorType"] == "ConflictError"


@pytest.mark.parametrize(("message",), [
    ("课包已作废，不能预约",),
    ("课包在该课次的上课日期不适用",),
])
def test_lesson_package_not_eligible_maps_to_409(client, message):
    logic().error = LessonPackageNotEligible(message)
    response = client.get("/api/members", headers=auth(RECEPTIONIST))
    assert response.status_code == 409
    assert response.json()["action"] == "continue"
    assert response.json()["errorType"] == "LessonPackageNotEligible"
    assert response.json()["message"] == message
    assert response.json()["requestId"] is None and response.json()["recordId"] is None


def test_session_not_full_maps_to_409_with_its_own_error_type(client):
    # SessionNotFull 继承 InvalidState：状态码仍是 409，errorType 是它自己的类名。
    logic().error = SessionNotFull("该课次尚有空位，请直接预约")
    response = client.get("/api/members", headers=auth(RECEPTIONIST))
    assert response.status_code == 409
    assert response.json()["action"] == "continue"
    assert response.json()["errorType"] == "SessionNotFull"
    assert response.json()["message"] == "该课次尚有空位，请直接预约"
    assert response.json()["requestId"] is None and response.json()["recordId"] is None


def test_create_maps_body_fields_and_request_id(client):
    response = client.post(
        "/api/members", headers=auth(RECEPTIONIST),
        json={"name": " Alice ", "phone": None, "requestId": REQUEST_ID},
    )
    assert response.status_code == 200
    assert response.json() == expected_view(ALICE)
    name, actor, data, request_id = logic().calls[-1]
    assert name == "create" and actor == RECEPTIONIST
    assert data == MemberInput(name=" Alice ", phone=None) and request_id == REQUEST_ID


def test_create_reports_unknown_outcome_with_identifiers(client, caplog):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=REQUEST_ID, record_id=12)
    # 给这个日志器挂一个只输出消息的处理器，核对实际写出的文本，而不是只看记录上的属性。
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logger = logging.getLogger("src.web.errors")
    logger.addHandler(handler)
    try:
        with caplog.at_level(logging.ERROR, logger="src.web.errors"):
            response = client.post(
                "/api/members", headers=auth(ADMIN),
                json={"name": "Alice", "phone": None, "requestId": REQUEST_ID},
            )
    finally:
        logger.removeHandler(handler)
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] == REQUEST_ID and body["recordId"] == "12"
    assert body["message"] == "请求结果尚未确认，请查询原请求"
    assert "提交结果未知" not in response.text
    log_records = [record for record in caplog.records if record.name == "src.web.errors"]
    assert len(log_records) == 1
    assert log_records[0].levelno == logging.ERROR
    assert stream.getvalue() == (
        f"提交结果未知 request_id={REQUEST_ID} record_id=12 detail=提交结果未知\n"
    )


@pytest.mark.parametrize(("body", "fields"), [
    ({"phone": None, "requestId": REQUEST_ID}, ["name"]),
    ({"name": "Alice", "requestId": REQUEST_ID}, ["phone"]),
    ({"name": "Alice", "phone": None}, ["requestId"]),
    ({"name": "Alice", "phone": "private_phone", "requestId": REQUEST_ID, "extra": 1}, ["extra"]),
])
def test_invalid_create_shape_lists_fields_without_echoing_values(client, body, fields):
    response = client.post("/api/members", headers=auth(RECEPTIONIST), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields
    assert "private_phone" not in response.text and "Alice" not in response.text


@pytest.mark.parametrize("member_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_path_id_is_rejected_before_logic(client, member_id):
    for response in (
        client.get(f"/api/members/{member_id}", headers=auth(RECEPTIONIST)),
        client.put(f"/api/members/{member_id}", headers=auth(RECEPTIONIST), json={"name": "Alice", "phone": None}),
    ):
        assert response.status_code == 422
        assert response.json()["fields"] == ["member_id"]
    assert logic().calls == []


def test_detail_update_and_verification_pass_bigint_id_as_int(client):
    headers = auth(RECEPTIONIST)
    detail = client.get(f"/api/members/{BIG_ID}", headers=headers)
    assert detail.status_code == 200 and detail.json()["id"] == str(BIG_ID)
    assert logic().calls[-1] == ("get", RECEPTIONIST, BIG_ID)

    updated = client.put(f"/api/members/{BIG_ID}", headers=headers, json={"name": "Alice Chen", "phone": "13800000000"})
    assert updated.status_code == 200
    assert logic().calls[-1] == ("update", RECEPTIONIST, BIG_ID, MemberInput(name="Alice Chen", phone="13800000000"))

    verified = client.get(f"/api/members/by-request/{REQUEST_ID}", headers=auth(ADMIN))
    assert verified.status_code == 200
    assert logic().calls[-1] == ("by_request", ADMIN, REQUEST_ID)


def test_naive_datetimes_are_serialized_as_utc(client):
    logic().view = MemberView(
        id=7, name="Bob", phone="1", status="active", archived_at=None,
        created_at=datetime(2026, 10, 19, 2, 0, 0), updated_at=datetime(2026, 10, 19, 2, 0, 0),
    )
    response = client.get("/api/members/7", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json()["createdAt"] == "2026-10-19T02:00:00Z"


MEMBER = Actor(account_id=7, role="member", member_id=BIG_ID, coach_id=None)


def membership_logic() -> FakeMembershipLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.entitlements


def test_get_member_gym_membership_route(client):
    response = client.get(f"/api/members/{BIG_ID}/gym-membership", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json() == {
        "memberId": str(BIG_ID), "businessDate": "2026-12-09", "isMember": True,
        "eligibleCardIds": ["31", "32"],
    }
    assert membership_logic().calls[-1] == ("membership", RECEPTIONIST, BIG_ID, None)

    with_date = client.get(
        f"/api/members/{BIG_ID}/gym-membership?businessDate=2026-12-25", headers=auth(ADMIN),
    )
    assert with_date.status_code == 200
    assert membership_logic().calls[-1] == ("membership", ADMIN, BIG_ID, date(2026, 12, 25))

    invalid = client.get(
        f"/api/members/{BIG_ID}/gym-membership?businessDate=2026-13-01", headers=auth(RECEPTIONIST),
    )
    assert invalid.status_code == 422
    assert invalid.json()["fields"] == ["businessDate"]

    membership_logic().error = PermissionDenied("教练不能查询会员资格")
    denied = client.get(f"/api/members/{BIG_ID}/gym-membership", headers=auth(COACH))
    assert denied.status_code == 403
    assert denied.json()["errorType"] == "PermissionDenied"

    membership_logic().error = NotFoundError("会员档案不存在")
    missing = client.get("/api/members/999/gym-membership", headers=auth(MEMBER))
    assert missing.status_code == 404
    assert missing.json()["message"] == "会员档案不存在"
@pytest.mark.parametrize("status", ["active", "archived"])
def test_set_status_maps_body_and_returns_view(client, status):
    response = client.post(f"/api/members/{BIG_ID}/status", headers=auth(ADMIN), json={"status": status})
    assert response.status_code == 200
    assert response.json() == expected_view(ALICE)
    assert logic().calls[-1] == ("set_status", ADMIN, BIG_ID, status)


@pytest.mark.parametrize(("body", "fields"), [
    ({}, ["status"]),
    ({"status": "deleted"}, ["status"]),
    ({"status": 1}, ["status"]),
    ({"status": "archived", "extra": 1}, ["extra"]),
])
def test_invalid_status_shape_lists_fields(client, body, fields):
    response = client.post("/api/members/12/status", headers=auth(ADMIN), json=body)
    assert response.status_code == 422
    parsed = response.json()
    assert parsed["action"] == "continue" and parsed["errorType"] == "RequestValidationError"
    assert parsed["fields"] == fields
    assert logic().calls == []


@pytest.mark.parametrize("member_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_status_path_id_is_rejected_before_logic(client, member_id):
    response = client.post(f"/api/members/{member_id}/status", headers=auth(ADMIN), json={"status": "archived"})
    assert response.status_code == 422
    assert response.json()["fields"] == ["member_id"]
    assert logic().calls == []


def test_set_status_denied_and_missing(client):
    logic().error = PermissionDenied("当前角色不能归档或恢复会员")
    denied = client.post("/api/members/12/status", headers=auth(RECEPTIONIST), json={"status": "archived"})
    assert denied.status_code == 403
    assert denied.json()["action"] == "continue"
    assert denied.json()["message"] == "当前角色不能归档或恢复会员"

    logic().error = NotFoundError("会员档案不存在")
    missing = client.post("/api/members/999/status", headers=auth(ADMIN), json={"status": "archived"})
    assert missing.status_code == 404
    assert missing.json()["action"] == "continue"

    logic().error = InvalidState("会员档案状态不允许该操作")
    conflict = client.post("/api/members/12/status", headers=auth(ADMIN), json={"status": "active"})
    assert conflict.status_code == 409
    assert conflict.json()["action"] == "continue"


def test_set_status_reports_unknown_outcome_with_record_id(client):
    logic().error = OutcomeUnknownError("提交结果未知", record_id=12)
    response = client.post("/api/members/12/status", headers=auth(ADMIN), json={"status": "archived"})
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["recordId"] == "12" and body["requestId"] is None


def test_by_request_route_not_shadowed_by_status_route(client):
    response = client.get(f"/api/members/by-request/{REQUEST_ID}", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == expected_view(ALICE)
    assert logic().calls[-1] == ("by_request", ADMIN, REQUEST_ID)
