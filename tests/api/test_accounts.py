from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import ConflictError, InvalidInputError, InvalidState, NotFoundError, PermissionDenied
from src.errors.storage import OutcomeUnknownError
from src.models.contracts import (
    AccountInput,
    AccountView,
    Actor,
    CoachAccountLinkInput,
    MemberAccountLinkInput,
    NamedQuery,
    Page,
    PageRequest,
)
from src.web.main import create_app
from src.web.security import TokenManager


RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
BIG_ID = 2**53 + 1
ALICE = AccountView(id=BIG_ID, username="alice", role="member", is_active=True, member_id=12, coach_id=None)
BOB = AccountView(id=7, username="bob_coach", role="coach", is_active=False, member_id=None, coach_id=13)
NEW = AccountView(id=99, username="new_user", role="receptionist", is_active=True, member_id=None, coach_id=None)
REQUEST_ID = "550e8400-e29b-41d4-a716-446655440000"
PASSWORD = "pw_12345"


class FakeAccountLogic:
    """记录调用参数并返回预设结果；设置 error 时抛出业务异常。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view = ALICE
        self.page = Page(items=[ALICE, BOB], total=2, page=1, page_size=20)

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def list_accounts(self, actor: Actor, query: NamedQuery) -> Page[AccountView]:
        self.calls.append(("list", actor, query))
        page = Page(items=self.page.items, total=self.page.total, page=query.paging.page, page_size=query.paging.page_size)
        return self._reply(page)

    def create_account(self, actor: Actor, data: AccountInput) -> AccountView:
        self.calls.append(("create", actor, data))
        return self._reply(NEW)

    def get_account(self, actor: Actor, account_id: int) -> AccountView:
        self.calls.append(("get", actor, account_id))
        return self._reply(self.view)

    def set_account_active(self, actor: Actor, account_id: int, active: bool) -> AccountView:
        self.calls.append(("set_active", actor, account_id, active))
        return self._reply(self.view)

    def link_member(self, actor: Actor, data: MemberAccountLinkInput) -> AccountView:
        self.calls.append(("link_member", actor, data))
        return self._reply(self.view)

    def link_coach(self, actor: Actor, data: CoachAccountLinkInput) -> AccountView:
        self.calls.append(("link_coach", actor, data))
        return self._reply(self.view)

    def relink_member(self, actor: Actor, account_id: int, member_id: int) -> AccountView:
        self.calls.append(("relink_member", actor, account_id, member_id))
        return self._reply(self.view)

    def relink_coach(self, actor: Actor, account_id: int, coach_id: int) -> AccountView:
        self.calls.append(("relink_coach", actor, account_id, coach_id))
        return self._reply(self.view)


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(auth=FakeAccountLogic())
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


def logic() -> FakeAccountLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.auth


def expected_view(view: AccountView) -> dict:
    return {
        "id": str(view.id),
        "username": view.username,
        "role": view.role,
        "isActive": view.is_active,
        "memberId": None if view.member_id is None else str(view.member_id),
        "coachId": None if view.coach_id is None else str(view.coach_id),
    }


def test_list_maps_query_parameters_and_serializes_camel_case(client):
    response = client.get(
        "/api/accounts?page=2&pageSize=50&keyword=ali&isActive=true", headers=auth(ADMIN),
    )
    assert response.status_code == 200
    assert response.json() == {
        "items": [expected_view(ALICE), expected_view(BOB)], "total": 2, "page": 2, "pageSize": 50,
    }
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == ADMIN
    assert query == NamedQuery(keyword="ali", is_active=True, paging=PageRequest(page=2, page_size=50))


def test_list_defaults_to_first_page_of_twenty_without_filters(client):
    response = client.get("/api/accounts", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    assert logic().calls[-1][2] == NamedQuery()


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=x", "page"), ("pageSize=0", "pageSize"), ("pageSize=101", "pageSize"),
    ("isActive=maybe", "isActive"),
])
def test_list_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/accounts?{query}", headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == []


@pytest.mark.parametrize(("method", "path", "body"), [
    ("GET", "/api/accounts", None),
    ("POST", "/api/accounts", {"username": "new_user", "password": PASSWORD, "role": "member"}),
    ("GET", "/api/accounts/12", None),
    ("POST", "/api/accounts/12/active", {"isActive": True}),
    ("POST", "/api/accounts/12/profile-link", {"memberId": "12"}),
    ("PUT", "/api/accounts/12/profile-link", {"memberId": "12"}),
])
def test_account_routes_require_login(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


def test_account_routes_reject_non_admin_with_403(client):
    logic().error = PermissionDenied("当前角色不能管理账号")
    for response in (
        client.get("/api/accounts", headers=auth(RECEPTIONIST)),
        client.get("/api/accounts/12", headers=auth(COACH)),
        client.post("/api/accounts", headers=auth(COACH), json={"username": "new_user", "password": PASSWORD, "role": "member"}),
        client.post("/api/accounts/12/active", headers=auth(COACH), json={"isActive": False}),
        client.post("/api/accounts/12/profile-link", headers=auth(COACH), json={"memberId": "12"}),
        client.put("/api/accounts/12/profile-link", headers=auth(COACH), json={"coachId": "13"}),
    ):
        assert response.status_code == 403
        assert response.json()["action"] == "continue" and response.json()["errorType"] == "PermissionDenied"


def test_storage_error_maps_to_503_exit(client):
    from src.errors.storage import StorageError

    logic().error = StorageError("查询账号列表失败")
    response = client.get("/api/accounts", headers=auth(ADMIN))
    assert response.status_code == 503
    assert response.json()["action"] == "exit"


def test_create_maps_body_fields_and_normalizes_username(client):
    response = client.post(
        "/api/accounts", headers=auth(ADMIN),
        json={"username": "  New_User ", "password": PASSWORD, "role": "receptionist"},
    )
    assert response.status_code == 200
    assert response.json() == expected_view(NEW)
    assert response.json()["memberId"] is None and response.json()["coachId"] is None
    name, actor, data = logic().calls[-1]
    assert name == "create" and actor == ADMIN
    assert data == AccountInput(username="new_user", password=PASSWORD, role="receptionist")


def test_create_reports_unknown_outcome_with_record_id(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=REQUEST_ID, record_id=99)
    response = client.post(
        "/api/accounts", headers=auth(ADMIN),
        json={"username": "new_user", "password": PASSWORD, "role": "member"},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] == REQUEST_ID and body["recordId"] == "99"


@pytest.mark.parametrize(("body", "fields"), [
    ({"password": PASSWORD, "role": "member"}, ["username"]),
    ({"username": "new_user", "role": "member"}, ["password"]),
    ({"username": "new_user", "password": PASSWORD}, ["role"]),
    ({"username": "new_user", "password": PASSWORD, "role": "member", "extra": 1}, ["extra"]),
    ({"username": "ab", "password": PASSWORD, "role": "member"}, ["username"]),
    ({"username": "a" * 51, "password": PASSWORD, "role": "member"}, ["username"]),
    ({"username": "new_user", "password": "a" * 5, "role": "member"}, ["password"]),
    ({"username": "new_user", "password": "a" * 33, "role": "member"}, ["password"]),
    ({"username": "new_user", "password": "密码密码", "role": "member"}, ["password"]),
    # ≥ 6 字符的非法字符没有长度可拦，全靠字符集分支：这两条守着 validate_password_format 的白名单。
    ({"username": "new_user", "password": "密码密码密码密码", "role": "member"}, ["password"]),
    ({"username": "new_user", "password": "abcd_1 ", "role": "member"}, ["password"]),
    ({"username": "new_user", "password": PASSWORD, "role": "boss"}, ["role"]),
])
def test_invalid_create_shape_lists_fields_without_echoing_values(client, body, fields):
    response = client.post("/api/accounts", headers=auth(ADMIN), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields
    assert PASSWORD not in response.text


def test_create_accepts_uppercase_username_after_normalization(client):
    response = client.post(
        "/api/accounts", headers=auth(ADMIN),
        json={"username": "NewUser", "password": PASSWORD, "role": "member"},
    )
    assert response.status_code == 200
    assert logic().calls[-1][2].username == "newuser"


def test_create_conflict_maps_to_409(client):
    logic().error = ConflictError("用户名已存在")
    response = client.post(
        "/api/accounts", headers=auth(ADMIN),
        json={"username": "alice", "password": PASSWORD, "role": "member"},
    )
    assert response.status_code == 409
    assert response.json()["errorType"] == "ConflictError"
    assert response.json()["message"] == "用户名已存在"


@pytest.mark.parametrize("account_id", [BIG_ID, 12])
def test_detail_passes_account_id_as_int(client, account_id):
    logic().view = ALICE if account_id == BIG_ID else BOB
    response = client.get(f"/api/accounts/{account_id}", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == expected_view(ALICE if account_id == BIG_ID else BOB)
    assert logic().calls[-1] == ("get", ADMIN, account_id)


@pytest.mark.parametrize("account_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_path_id_is_rejected_before_logic(client, account_id):
    for response in (
        client.get(f"/api/accounts/{account_id}", headers=auth(ADMIN)),
        client.post(f"/api/accounts/{account_id}/active", headers=auth(ADMIN), json={"isActive": True}),
        client.post(f"/api/accounts/{account_id}/profile-link", headers=auth(ADMIN), json={"memberId": "12"}),
        client.put(f"/api/accounts/{account_id}/profile-link", headers=auth(ADMIN), json={"coachId": "13"}),
    ):
        assert response.status_code == 422
        assert response.json()["fields"] == ["account_id"]
    assert logic().calls == []


def test_detail_not_found_maps_to_404(client):
    logic().error = NotFoundError("账号不存在")
    response = client.get("/api/accounts/999", headers=auth(ADMIN))
    assert response.status_code == 404
    assert response.json()["action"] == "continue"


@pytest.mark.parametrize("active", [True, False])
def test_set_active_maps_body_flag(client, active):
    response = client.post("/api/accounts/12/active", headers=auth(ADMIN), json={"isActive": active})
    assert response.status_code == 200
    assert logic().calls[-1] == ("set_active", ADMIN, 12, active)


@pytest.mark.parametrize(("body", "fields"), [
    ({}, ["isActive"]),
    # is_active 只接受布尔值：字符串与数字虽然能被强制转换成布尔，同样按 422 报在 isActive 上。
    ({"isActive": 5}, ["isActive"]),
    ({"isActive": "true"}, ["isActive"]),
    ({"isActive": "false"}, ["isActive"]),
    ({"isActive": 0}, ["isActive"]),
    ({"isActive": 1}, ["isActive"]),
    ({"isActive": None}, ["isActive"]),
    ({"isActive": True, "extra": 1}, ["extra"]),
])
def test_invalid_active_shape_lists_fields(client, body, fields):
    response = client.post("/api/accounts/12/active", headers=auth(ADMIN), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields


def test_set_active_reports_unknown_outcome_with_record_id(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=REQUEST_ID, record_id=12)
    response = client.post("/api/accounts/12/active", headers=auth(ADMIN), json={"isActive": False})
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["recordId"] == "12"


def test_set_active_not_found_and_conflict(client):
    logic().error = NotFoundError("账号不存在")
    missing = client.post("/api/accounts/999/active", headers=auth(ADMIN), json={"isActive": False})
    assert missing.status_code == 404

    logic().error = InvalidState("系统必须保留至少一名启用的管理员")
    conflict = client.post("/api/accounts/4/active", headers=auth(ADMIN), json={"isActive": False})
    assert conflict.status_code == 409
    assert conflict.json()["errorType"] == "InvalidState"


@pytest.mark.parametrize(("payload", "expected_call", "expected_input"), [
    ({"memberId": "12"}, "link_member", MemberAccountLinkInput(account_id=12, member_id=12)),
    ({"coachId": "13"}, "link_coach", CoachAccountLinkInput(account_id=12, coach_id=13)),
])
def test_link_dispatches_by_present_field(client, payload, expected_call, expected_input):
    response = client.post("/api/accounts/12/profile-link", headers=auth(ADMIN), json=payload)
    assert response.status_code == 200
    assert logic().calls[-1] == (expected_call, ADMIN, expected_input)


@pytest.mark.parametrize(("payload", "expected_call", "expected_args"), [
    ({"memberId": "12"}, "relink_member", (12, 12)),
    ({"coachId": "13"}, "relink_coach", (12, 13)),
])
def test_relink_dispatches_by_present_field(client, payload, expected_call, expected_args):
    response = client.put("/api/accounts/12/profile-link", headers=auth(ADMIN), json=payload)
    assert response.status_code == 200
    assert logic().calls[-1] == (expected_call, ADMIN, *expected_args)


@pytest.mark.parametrize(("method", "payload"), [
    ("POST", {"memberId": None, "coachId": None}),
    ("POST", {"memberId": "12", "coachId": "13"}),
    ("POST", {}),
    ("PUT", {"memberId": None, "coachId": None}),
    ("PUT", {"memberId": "12", "coachId": "13"}),
])
def test_link_and_relink_require_exactly_one_profile(client, method, payload):
    response = client.request(method, "/api/accounts/12/profile-link", headers=auth(ADMIN), json=payload)
    assert response.status_code == 422
    body = response.json()
    assert body["errorType"] == "InvalidInputError"
    assert body["message"] == "memberId 与 coachId 必须恰好提供一个"
    assert body["action"] == "continue"
    assert "fields" not in body
    assert logic().calls == []


def test_link_rejects_role_mismatch_and_disabled_coach_with_409(client):
    logic().error = InvalidState("目标账号不是会员账号")
    mismatch = client.post("/api/accounts/12/profile-link", headers=auth(ADMIN), json={"coachId": "13"})
    assert mismatch.status_code == 409 and mismatch.json()["errorType"] == "InvalidState"

    logic().error = InvalidState("教练档案已停用")
    disabled = client.post("/api/accounts/12/profile-link", headers=auth(ADMIN), json={"coachId": "13"})
    assert disabled.status_code == 409


def test_link_conflict_keeps_409_mapping(client):
    logic().error = ConflictError("目标账号已关联其他会员档案")
    response = client.post("/api/accounts/12/profile-link", headers=auth(ADMIN), json={"memberId": "12"})
    assert response.status_code == 409
    assert response.json()["errorType"] == "ConflictError"

    logic().error = ConflictError("会员档案已关联其他账号")
    occupied = client.post("/api/accounts/12/profile-link", headers=auth(ADMIN), json={"memberId": "12"})
    assert occupied.status_code == 409


def test_link_not_found_maps_to_404(client):
    logic().error = NotFoundError("会员档案不存在")
    response = client.post("/api/accounts/12/profile-link", headers=auth(ADMIN), json={"memberId": "999"})
    assert response.status_code == 404


@pytest.mark.parametrize("member_id", ["01", "0", "abc", "9223372036854775808"])
def test_relink_rejects_invalid_profile_ids_before_logic(client, member_id):
    response = client.put("/api/accounts/12/profile-link", headers=auth(ADMIN), json={"memberId": member_id})
    assert response.status_code == 422
    assert response.json()["fields"] == ["memberId"]
    assert logic().calls == []


def test_link_reports_unknown_outcome_with_record_id(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=REQUEST_ID, record_id=12)
    response = client.post("/api/accounts/12/profile-link", headers=auth(ADMIN), json={"memberId": "12"})
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["recordId"] == "12"


def test_response_never_contains_password_fields(client):
    response = client.get("/api/accounts", headers=auth(ADMIN))
    assert response.status_code == 200
    assert "password" not in response.text
    assert "密码" not in response.text
