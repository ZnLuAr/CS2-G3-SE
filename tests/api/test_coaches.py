from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import InvalidInputError, InvalidState, NotFoundError, PermissionDenied
from src.errors.storage import OutcomeUnknownError, StorageError
from src.models.contracts import Actor, CoachInput, CoachView, NamedQuery, Page, PageRequest
from src.web.main import create_app
from src.web.security import TokenManager


RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
MEMBER = Actor(account_id=2, role="member", member_id=9, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
CREATED = datetime(2026, 10, 19, 2, 0, 0, tzinfo=timezone.utc)
BIG_ID = 2**53 + 1
REQUEST_ID = "3f2a1c9e-8b47-4d20-9c6f-52a1b3d4e5f6"
COACH_VIEW = CoachView(id=BIG_ID, name="林一", phone=None, is_active=True, created_at=CREATED, updated_at=CREATED)
INACTIVE_VIEW = CoachView(id=7, name="林二", phone="13800000000", is_active=False, created_at=CREATED, updated_at=CREATED)


class FakeCourseLogic:
    """记录调用参数并返回预设结果；写方法按角色模拟服务层拒绝，error 设置后抛预设异常。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view = COACH_VIEW
        self.page = Page(items=[COACH_VIEW], total=41, page=1, page_size=20)

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def _require_admin(self, actor: Actor, message: str) -> None:
        if actor.role != "admin":
            raise PermissionDenied(message)

    def list_coaches(self, actor: Actor, query: NamedQuery) -> Page[CoachView]:
        self.calls.append(("list", actor, query))
        # 与服务合同一致：Page 带上实际使用的分页参数。
        page = Page(items=self.page.items, total=self.page.total, page=query.paging.page, page_size=query.paging.page_size)
        return self._reply(page)

    def create_coach(self, actor: Actor, data: CoachInput, request_id: str) -> CoachView:
        self.calls.append(("create", actor, data, request_id))
        self._require_admin(actor, "只有管理员可以维护教练档案")
        return self._reply(self.view)

    def get_coach_by_request(self, actor: Actor, request_id: str) -> CoachView:
        self.calls.append(("get_by_request", actor, request_id))
        return self._reply(self.view)

    def get_coach(self, actor: Actor, coach_id: int) -> CoachView:
        self.calls.append(("get", actor, coach_id))
        return self._reply(self.view)

    def update_coach(self, actor: Actor, coach_id: int, data: CoachInput) -> CoachView:
        self.calls.append(("update", actor, coach_id, data))
        self._require_admin(actor, "只有管理员可以维护教练档案")
        return self._reply(self.view)

    def set_coach_active(self, actor: Actor, coach_id: int, is_active: bool) -> CoachView:
        self.calls.append(("set_active", actor, coach_id, is_active))
        self._require_admin(actor, "只有管理员可以停用或恢复教练")
        return self._reply(self.view)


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


def expected_view(view: CoachView, created: str = "2026-10-19T02:00:00Z") -> dict:
    return {
        "id": str(view.id), "name": view.name, "phone": view.phone, "isActive": view.is_active,
        "createdAt": created, "updatedAt": created,
    }


def test_list_maps_query_parameters_and_serializes_camel_case(client):
    response = client.get(
        "/api/coaches?page=2&pageSize=50&keyword=林&isActive=false", headers=auth(ADMIN),
    )
    assert response.status_code == 200
    assert response.json() == {
        "items": [expected_view(COACH_VIEW)], "total": 41, "page": 2, "pageSize": 50,
    }
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == ADMIN
    assert query == NamedQuery(keyword="林", is_active=False, paging=PageRequest(page=2, page_size=50))


def test_list_defaults_to_first_page_of_twenty_without_filters(client):
    response = client.get("/api/coaches", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    assert logic().calls[-1][2] == NamedQuery()


@pytest.mark.parametrize("actor", [RECEPTIONIST, MEMBER, COACH, ADMIN])
def test_list_serves_all_four_roles(client, actor):
    listing = client.get("/api/coaches", headers=auth(actor))
    detail = client.get("/api/coaches/12", headers=auth(actor))
    assert listing.status_code == 200
    assert detail.status_code == 200


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=abc", "page"), ("pageSize=0", "pageSize"), ("pageSize=101", "pageSize"),
    ("isActive=maybe", "isActive"),
])
def test_list_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/coaches?{query}", headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == []


@pytest.mark.parametrize(("method", "path", "body"), [
    ("GET", "/api/coaches", None),
    ("POST", "/api/coaches", {"name": "林一", "phone": None}),
    ("GET", "/api/coaches/12", None),
    ("PUT", "/api/coaches/12", {"name": "林一", "phone": None}),
    ("POST", "/api/coaches/12/active", {"isActive": False}),
])
def test_coach_routes_require_login(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


@pytest.mark.parametrize("actor", [RECEPTIONIST, MEMBER, COACH])
@pytest.mark.parametrize(("method", "path", "body", "message"), [
    ("POST", "/api/coaches", {"name": "林一", "phone": None, "requestId": REQUEST_ID}, "只有管理员可以维护教练档案"),
    ("PUT", "/api/coaches/12", {"name": "林一", "phone": None}, "只有管理员可以维护教练档案"),
    ("POST", "/api/coaches/12/active", {"isActive": False}, "只有管理员可以停用或恢复教练"),
])
def test_coach_routes_reject_non_admin_writes_with_403(client, actor, method, path, body, message):
    response = client.request(method, path, headers=auth(actor), json=body)
    assert response.status_code == 403
    detail = response.json()
    assert detail["action"] == "continue" and detail["errorType"] == "PermissionDenied"
    assert detail["message"] == message


@pytest.mark.parametrize(("method", "path", "body", "error", "status", "error_type"), [
    ("GET", "/api/coaches/999", None, NotFoundError("教练不存在"), 404, "NotFoundError"),
    ("PUT", "/api/coaches/999", {"name": "林一", "phone": None}, NotFoundError("教练不存在"), 404, "NotFoundError"),
    ("POST", "/api/coaches/999/active", {"isActive": False}, NotFoundError("教练不存在"), 404, "NotFoundError"),
    ("POST", "/api/coaches/999/active", {"isActive": False}, InvalidState("该教练仍有未结束课次，不能停用"), 409, "InvalidState"),
])
def test_each_route_maps_not_found_and_conflict(client, method, path, body, error, status, error_type):
    logic().error = error
    response = client.request(method, path, headers=auth(ADMIN), json=body)
    assert response.status_code == status
    detail = response.json()
    assert detail["action"] == "continue" and detail["errorType"] == error_type
    assert detail["message"] == error.message


def test_create_maps_body_fields_and_request_id(client):
    response = client.post(
        "/api/coaches", headers=auth(ADMIN),
        json={"name": " 林一 ", "phone": None, "requestId": REQUEST_ID},
    )
    assert response.status_code == 200
    assert response.json() == expected_view(COACH_VIEW)
    name, actor, data, request_id = logic().calls[-1]
    assert name == "create" and actor == ADMIN
    assert data == CoachInput(name=" 林一 ", phone=None)
    assert request_id == REQUEST_ID


def test_create_reports_unknown_outcome_without_identifiers(client):
    """Logic 未附核实编号时错误体两格都为空（如请求编号尚未进入事务的早期失败）。"""
    logic().error = OutcomeUnknownError("事务提交结果未知")
    response = client.post(
        "/api/coaches", headers=auth(ADMIN), json={"name": "林一", "phone": None, "requestId": REQUEST_ID},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] is None and body["recordId"] is None
    assert body["message"] == "请求结果尚未确认，请查询原请求"


def test_create_reports_unknown_outcome_with_request_and_record_id(client):
    """提交阶段结果未知时 Logic 把请求编号连同回填的档案编号带进异常（course_logic 的建档回填，与会员建档同构），这里只测 Web 层照原样输出。"""
    logic().error = OutcomeUnknownError("事务提交结果未知", request_id=REQUEST_ID, record_id=17)
    response = client.post(
        "/api/coaches", headers=auth(ADMIN), json={"name": "林一", "phone": None, "requestId": REQUEST_ID},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] == REQUEST_ID and body["recordId"] == "17"


@pytest.mark.parametrize(("method", "path", "body", "fields"), [
    ("POST", "/api/coaches", {"name": 1, "phone": None, "requestId": REQUEST_ID}, ["name"]),
    ("POST", "/api/coaches", {"phone": None, "requestId": REQUEST_ID}, ["name"]),
    ("POST", "/api/coaches", {"name": "林一", "requestId": REQUEST_ID}, ["phone"]),
    ("POST", "/api/coaches", {"phone": 2, "requestId": REQUEST_ID}, ["name", "phone"]),
    ("POST", "/api/coaches", {"name": "林一", "phone": None}, ["requestId"]),
    ("POST", "/api/coaches", {"name": "林一", "phone": None, "requestId": 5}, ["requestId"]),
    ("PUT", "/api/coaches/12", {"name": "林一", "phone": "secret_phone", "extra": 1}, ["extra"]),
    ("PUT", "/api/coaches/12", {"name": "林一", "phone": None, "requestId": REQUEST_ID}, ["requestId"]),
])
def test_invalid_create_shape_lists_fields_without_echoing_values(client, method, path, body, fields):
    response = client.request(method, path, headers=auth(ADMIN), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields
    assert "secret_phone" not in response.text and "林一" not in response.text


@pytest.mark.parametrize("coach_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_path_id_is_rejected_before_logic(client, coach_id):
    for response in (
        client.get(f"/api/coaches/{coach_id}", headers=auth(ADMIN)),
        client.put(f"/api/coaches/{coach_id}", headers=auth(ADMIN), json={"name": "林一", "phone": None}),
        client.post(f"/api/coaches/{coach_id}/active", headers=auth(ADMIN), json={"isActive": False}),
    ):
        assert response.status_code == 422
        assert response.json()["fields"] == ["coach_id"]
    assert logic().calls == []


def test_get_by_request_resolves_before_coach_id_route(client):
    """按请求编号核实的地址不被 /{coach_id} 捕获：请求编号原样到达 Logic，也不会被编号校验拒绝。"""
    response = client.get(f"/api/coaches/by-request/{REQUEST_ID}", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == expected_view(COACH_VIEW)
    assert logic().calls[-1] == ("get_by_request", ADMIN, REQUEST_ID)


def test_get_by_request_maps_not_found_to_404(client):
    logic().error = NotFoundError("没有这个请求编号对应的教练")
    response = client.get(f"/api/coaches/by-request/{REQUEST_ID}", headers=auth(ADMIN))
    assert response.status_code == 404
    detail = response.json()
    assert detail["action"] == "continue" and detail["errorType"] == "NotFoundError"
    assert detail["message"] == "没有这个请求编号对应的教练"


def test_detail_update_and_set_active_pass_bigint_id_as_int(client):
    headers = auth(ADMIN)
    detail = client.get(f"/api/coaches/{BIG_ID}", headers=headers)
    assert detail.status_code == 200 and detail.json()["id"] == str(BIG_ID)
    assert logic().calls[-1] == ("get", ADMIN, BIG_ID)

    updated = client.put(f"/api/coaches/{BIG_ID}", headers=headers, json={"name": "林二", "phone": "13800000000"})
    assert updated.status_code == 200
    assert logic().calls[-1] == ("update", ADMIN, BIG_ID, CoachInput(name="林二", phone="13800000000"))

    deactivated = client.post(f"/api/coaches/{BIG_ID}/active", headers=headers, json={"isActive": False})
    assert deactivated.status_code == 200
    assert logic().calls[-1] == ("set_active", ADMIN, BIG_ID, False)


def test_set_active_maps_body_flag(client):
    logic().view = INACTIVE_VIEW
    response = client.post("/api/coaches/7/active", headers=auth(ADMIN), json={"isActive": False})
    assert response.status_code == 200
    assert response.json() == expected_view(INACTIVE_VIEW)
    assert logic().calls[-1] == ("set_active", ADMIN, 7, False)


@pytest.mark.parametrize(("body", "fields"), [
    ({}, ["isActive"]),
    ({"isActive": None}, ["isActive"]),
    ({"isActive": "enabled"}, ["isActive"]),
    ({"isActive": []}, ["isActive"]),
    ({"isActive": False, "extra": 1}, ["extra"]),
])
def test_invalid_active_shape_lists_fields(client, body, fields):
    response = client.post("/api/coaches/7/active", headers=auth(ADMIN), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields


@pytest.mark.parametrize(("method", "path", "body"), [
    ("PUT", "/api/coaches/17", {"name": "林一", "phone": None}),
    ("POST", "/api/coaches/17/active", {"isActive": False}),
])
def test_update_and_set_active_report_unknown_outcome_with_record_id(client, method, path, body):
    logic().error = OutcomeUnknownError("事务提交结果未知", record_id=17)
    response = client.request(method, path, headers=auth(ADMIN), json=body)
    assert response.status_code == 503
    detail = response.json()
    assert detail["action"] == "verify" and detail["errorType"] == "OutcomeUnknownError"
    assert detail["recordId"] == "17" and detail["requestId"] is None


def test_storage_error_maps_to_503_exit(client):
    logic().error = StorageError("保存教练档案失败")
    response = client.post(
        "/api/coaches", headers=auth(ADMIN), json={"name": "林一", "phone": None, "requestId": REQUEST_ID},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "exit"
    assert body["message"] == "服务暂时不可用，请联系维护人员检查。"
    assert "保存教练档案失败" not in response.text


def test_service_validation_error_maps_to_422_without_fields(client):
    logic().error = InvalidInputError("教练姓名须为 1 至 100 字")
    response = client.post(
        "/api/coaches", headers=auth(ADMIN), json={"name": "", "phone": None, "requestId": REQUEST_ID},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["message"] == "教练姓名须为 1 至 100 字"
    assert body.get("fields") is None


def test_naive_datetimes_are_serialized_as_utc(client):
    logic().view = CoachView(
        id=7, name="王教练", phone="1", is_active=True,
        created_at=datetime(2026, 10, 19, 2, 0, 0),
        updated_at=datetime(2026, 10, 19, 10, 0, 0, tzinfo=timezone(timedelta(hours=8))),
    )
    response = client.get("/api/coaches/7", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["createdAt"] == "2026-10-19T02:00:00Z"
    assert response.json()["updatedAt"] == "2026-10-19T02:00:00Z"
