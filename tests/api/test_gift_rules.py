from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import ConflictError, InvalidState, NotFoundError, PermissionDenied
from src.errors.storage import OutcomeUnknownError
from src.models.contracts import (
    Actor,
    GiftRuleRevisionInput,
    LessonPackageGiftRuleInput,
    LessonPackageGiftRuleQuery,
    LessonPackageGiftRuleView,
    Page,
    PageRequest,
)
from src.web.main import create_app
from src.web.security import TokenManager


ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
MEMBER = Actor(account_id=7, role="member", member_id=12, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
CREATED = datetime(2026, 12, 1, 2, 0, 0, tzinfo=timezone.utc)


def rule_view(**overrides: object) -> LessonPackageGiftRuleView:
    """一条版本 1 启用中的规则视图；字段可覆盖，替换用例用它拼新版本。"""
    values: dict = {
        "id": 31,
        "trigger_product_id": 21,
        "reward_gym_card_product_id": 12,
        "reward_quantity": 1,
        "activation_policy": "immediate",
        "version": 1,
        "is_active": True,
        "created_at": CREATED,
        "updated_at": CREATED,
    }
    values.update(overrides)
    return LessonPackageGiftRuleView(**values)


RULE_VIEW = rule_view()
NEW_VERSION_VIEW = rule_view(
    id=32, reward_gym_card_product_id=13, reward_quantity=3,
    activation_policy="append", version=2, is_active=True,
)


def rule_payload(**overrides: object) -> dict:
    values = {
        "id": "31", "triggerProductId": "21", "rewardGymCardProductId": "12",
        "rewardQuantity": 1, "activationPolicy": "immediate",
        "version": 1, "isActive": True,
        "createdAt": "2026-12-01T02:00:00Z", "updatedAt": "2026-12-01T02:00:00Z",
    }
    values.update(overrides)
    return values


def create_payload(**overrides: object) -> dict:
    values = {
        "triggerProductId": "21", "rewardGymCardProductId": "12",
        "rewardQuantity": 1, "activationPolicy": "immediate",
    }
    values.update(overrides)
    return values


class FakeProductLogic:
    """记录调用参数并返回预设结果；设置 error 时抛出业务异常。只实现五个赠卡方法。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view = RULE_VIEW
        self.new_version = NEW_VERSION_VIEW
        self.page = Page(items=[RULE_VIEW], total=1, page=1, page_size=20)

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def list_gift_rules(self, actor: Actor, query: LessonPackageGiftRuleQuery) -> Page[LessonPackageGiftRuleView]:
        self.calls.append(("list", actor, query))
        return self._reply(self.page)

    def create_gift_rule(self, actor: Actor, data: LessonPackageGiftRuleInput) -> object:
        self.calls.append(("create", actor, data))
        return self._reply(self.view)

    def get_gift_rule(self, actor: Actor, rule_id: int) -> object:
        self.calls.append(("get", actor, rule_id))
        return self._reply(self.view)

    def replace_gift_rule(self, actor: Actor, rule_id: int, data: GiftRuleRevisionInput) -> object:
        self.calls.append(("replace", actor, rule_id, data))
        return self._reply(self.new_version)

    def set_gift_rule_active(self, actor: Actor, rule_id: int, active: bool) -> object:
        self.calls.append(("active", actor, rule_id, active))
        return self._reply(self.view)


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(products=FakeProductLogic())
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


def logic() -> FakeProductLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.products


# ---- 列表 ----


def test_list_gift_rules_returns_page(client):
    response = client.get("/api/gift-rules", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == {
        "items": [rule_payload()], "total": 1, "page": 1, "pageSize": 20,
    }


def test_list_gift_rules_maps_query_params(client):
    response = client.get(
        "/api/gift-rules?page=2&pageSize=50&triggerProductId=21&rewardGymCardProductId=12&isActive=true",
        headers=auth(ADMIN),
    )
    assert response.status_code == 200
    assert logic().calls[-1] == (
        "list", ADMIN,
        LessonPackageGiftRuleQuery(
            trigger_product_id=21, reward_gym_card_product_id=12, is_active=True,
            paging=PageRequest(page=2, page_size=50),
        ),
    )


def test_list_gift_rules_missing_filters_map_to_none(client):
    response = client.get("/api/gift-rules?isActive=false", headers=auth(ADMIN))
    assert response.status_code == 200
    assert logic().calls[-1][2] == LessonPackageGiftRuleQuery(
        trigger_product_id=None, reward_gym_card_product_id=None, is_active=False,
        paging=PageRequest(page=1, page_size=20),
    )


def test_list_gift_rules_requires_auth(client):
    response = client.get("/api/gift-rules")
    assert response.status_code == 401
    assert response.json()["action"] == "login"


def test_list_gift_rules_non_admin_forbidden(client):
    for actor in (RECEPTIONIST, MEMBER, COACH):
        logic().error = PermissionDenied("当前角色不能查询赠卡规则")
        response = client.get("/api/gift-rules", headers=auth(actor))
        assert response.status_code == 403
        assert response.json()["errorType"] == "PermissionDenied"
        assert response.json()["message"] == "当前角色不能查询赠卡规则"
        logic().error = None


def test_list_gift_rules_invalid_params_422_fields(client):
    cases = [
        "/api/gift-rules?page=0",
        "/api/gift-rules?pageSize=101",
        "/api/gift-rules?triggerProductId=abc",
        "/api/gift-rules?rewardGymCardProductId=0",
        "/api/gift-rules?isActive=1",
    ]
    for url in cases:
        response = client.get(url, headers=auth(ADMIN))
        assert response.status_code == 422, url
        fields = response.json()["fields"]
        assert fields == [url.split("=")[0].split("?")[-1]], url


# ---- 详情 ----


def test_get_gift_rule_returns_view(client):
    response = client.get("/api/gift-rules/31", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == rule_payload()
    assert logic().calls[-1] == ("get", ADMIN, 31)


def test_get_gift_rule_invalid_id_422_fields(client):
    for rule_id in ("abc", "0", "31x", "9223372036854775808"):
        response = client.get(f"/api/gift-rules/{rule_id}", headers=auth(ADMIN))
        assert response.status_code == 422, rule_id
        assert response.json()["fields"] == ["rule_id"]
    # 编号不合法时 Logic 不被调用。
    assert all(call[0] != "get" for call in logic().calls)


def test_get_gift_rule_not_found_404(client):
    logic().error = NotFoundError("赠卡规则不存在")
    response = client.get("/api/gift-rules/99", headers=auth(ADMIN))
    assert response.status_code == 404
    assert response.json()["message"] == "赠卡规则不存在"
    assert response.json()["action"] == "continue"


def test_get_gift_rule_non_admin_forbidden(client):
    logic().error = PermissionDenied("当前角色不能查询赠卡规则")
    response = client.get("/api/gift-rules/31", headers=auth(MEMBER))
    assert response.status_code == 403


# ---- 创建 ----


def test_create_gift_rule_returns_version_one(client):
    response = client.post("/api/gift-rules", json=create_payload(), headers=auth(ADMIN))
    assert response.status_code == 200
    body = response.json()
    assert body["version"] == 1
    assert body["isActive"] is True
    assert body["id"] == "31" and body["triggerProductId"] == "21"


def test_create_gift_rule_maps_input(client):
    response = client.post(
        "/api/gift-rules",
        json=create_payload(rewardGymCardProductId="12", rewardQuantity=3, activationPolicy="append"),
        headers=auth(ADMIN),
    )
    assert response.status_code == 200
    assert logic().calls[-1] == (
        "create", ADMIN,
        LessonPackageGiftRuleInput(
            trigger_product_id=21, reward_gym_card_product_id=12,
            reward_quantity=3, activation_policy="append",
        ),
    )


def test_create_gift_rule_missing_or_extra_field_422_fields(client):
    missing = create_payload()
    del missing["rewardQuantity"]
    response = client.post("/api/gift-rules", json=missing, headers=auth(ADMIN))
    assert response.status_code == 422
    assert response.json()["fields"] == ["rewardQuantity"]

    response = client.post(
        "/api/gift-rules", json={**create_payload(), "triggerProductId2": "21"}, headers=auth(ADMIN)
    )
    assert response.status_code == 422
    assert response.json()["fields"] == ["triggerProductId2"]


def test_create_gift_rule_immediate_quantity_422(client):
    response = client.post(
        "/api/gift-rules", json=create_payload(rewardQuantity=2), headers=auth(ADMIN)
    )
    assert response.status_code == 422
    body = response.json()
    assert body["message"] == "激活策略为立即生效时奖励数量必须为 1"
    assert body["action"] == "continue"
    assert body["errorType"] == "InvalidInputError"
    assert "fields" not in body
    # 路由层先拦，Logic 不被调用。
    assert all(call[0] != "create" for call in logic().calls)


def test_create_gift_rule_existing_versions_409(client):
    logic().error = ConflictError("该课包产品已存在赠卡规则版本，请使用替换功能")
    response = client.post("/api/gift-rules", json=create_payload(), headers=auth(ADMIN))
    assert response.status_code == 409
    body = response.json()
    assert body["message"] == "该课包产品已存在赠卡规则版本，请使用替换功能"
    assert body["action"] == "continue"


def test_create_gift_rule_ineligible_reward_409(client):
    logic().error = InvalidState("奖励产品必须是期限卡产品")
    response = client.post("/api/gift-rules", json=create_payload(), headers=auth(ADMIN))
    assert response.status_code == 409
    assert response.json()["message"] == "奖励产品必须是期限卡产品"


def test_create_gift_rule_non_admin_forbidden(client):
    logic().error = PermissionDenied("当前角色不能创建赠卡规则")
    response = client.post("/api/gift-rules", json=create_payload(), headers=auth(RECEPTIONIST))
    assert response.status_code == 403
    assert response.json()["message"] == "当前角色不能创建赠卡规则"


def test_create_gift_rule_unknown_outcome_503_verify(client):
    logic().error = OutcomeUnknownError("提交结果未知", record_id=31)
    response = client.post("/api/gift-rules", json=create_payload(), headers=auth(ADMIN))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify"
    assert body["recordId"] == "31"
    assert body["errorType"] == "OutcomeUnknownError"


# ---- 替换 ----


def test_replace_gift_rule_returns_new_version(client):
    response = client.post(
        "/api/gift-rules/31/replace",
        json={"rewardGymCardProductId": "12", "rewardQuantity": 1, "activationPolicy": "immediate"},
        headers=auth(ADMIN),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == "32"
    assert body["version"] == 2
    assert body["rewardQuantity"] == 3
    assert body["activationPolicy"] == "append"


def test_replace_gift_rule_maps_input(client):
    response = client.post(
        "/api/gift-rules/31/replace",
        json={"rewardGymCardProductId": "13", "rewardQuantity": 3, "activationPolicy": "append"},
        headers=auth(ADMIN),
    )
    assert response.status_code == 200
    assert logic().calls[-1] == (
        "replace", ADMIN, 31,
        GiftRuleRevisionInput(
            reward_gym_card_product_id=13, reward_quantity=3, activation_policy="append",
        ),
    )


def test_replace_gift_rule_body_has_no_trigger_field(client):
    response = client.post(
        "/api/gift-rules/31/replace",
        json={"triggerProductId": "21", "rewardGymCardProductId": "12", "rewardQuantity": 1, "activationPolicy": "immediate"},
        headers=auth(ADMIN),
    )
    assert response.status_code == 422
    assert response.json()["fields"] == ["triggerProductId"]


def test_replace_gift_rule_not_latest_409(client):
    logic().error = ConflictError("只能替换最新版本的赠卡规则")
    response = client.post(
        "/api/gift-rules/31/replace",
        json={"rewardGymCardProductId": "12", "rewardQuantity": 1, "activationPolicy": "immediate"},
        headers=auth(ADMIN),
    )
    assert response.status_code == 409
    assert response.json()["message"] == "只能替换最新版本的赠卡规则"


def test_replace_gift_rule_not_found_404(client):
    logic().error = NotFoundError("赠卡规则不存在")
    response = client.post(
        "/api/gift-rules/99/replace",
        json={"rewardGymCardProductId": "12", "rewardQuantity": 1, "activationPolicy": "immediate"},
        headers=auth(ADMIN),
    )
    assert response.status_code == 404


def test_replace_gift_rule_non_admin_forbidden(client):
    logic().error = PermissionDenied("当前角色不能替换赠卡规则")
    response = client.post(
        "/api/gift-rules/31/replace",
        json={"rewardGymCardProductId": "12", "rewardQuantity": 1, "activationPolicy": "immediate"},
        headers=auth(COACH),
    )
    assert response.status_code == 403


def test_replace_gift_rule_unknown_outcome_503_verify(client):
    logic().error = OutcomeUnknownError("提交结果未知", record_id=32)
    response = client.post(
        "/api/gift-rules/31/replace",
        json={"rewardGymCardProductId": "12", "rewardQuantity": 1, "activationPolicy": "immediate"},
        headers=auth(ADMIN),
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify"
    assert body["recordId"] == "32"


# ---- 启停 ----


def test_set_gift_rule_active_returns_view(client):
    response = client.post("/api/gift-rules/31/active", json={"active": False}, headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == rule_payload()
    assert logic().calls[-1] == ("active", ADMIN, 31, False)


def test_set_gift_rule_active_idempotent_reply(client):
    # 目标已是该状态时 Logic 返回当前视图，路由原样透传，不报错。
    response = client.post("/api/gift-rules/31/active", json={"active": True}, headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["isActive"] is True


def test_set_gift_rule_active_other_active_409(client):
    logic().error = ConflictError("该课包产品已有启用的赠卡规则版本")
    response = client.post("/api/gift-rules/31/active", json={"active": True}, headers=auth(ADMIN))
    assert response.status_code == 409
    assert response.json()["message"] == "该课包产品已有启用的赠卡规则版本"


def test_set_gift_rule_active_invalid_body_422_fields(client):
    response = client.post("/api/gift-rules/31/active", json={}, headers=auth(ADMIN))
    assert response.status_code == 422
    assert response.json()["fields"] == ["active"]

    response = client.post("/api/gift-rules/31/active", json={"active": "true"}, headers=auth(ADMIN))
    assert response.status_code == 422
    assert response.json()["fields"] == ["active"]


def test_set_gift_rule_active_non_admin_forbidden(client):
    logic().error = PermissionDenied("当前角色不能启停赠卡规则")
    response = client.post("/api/gift-rules/31/active", json={"active": False}, headers=auth(MEMBER))
    assert response.status_code == 403
    assert response.json()["message"] == "当前角色不能启停赠卡规则"


def test_set_gift_rule_active_unknown_outcome_503_verify(client):
    logic().error = OutcomeUnknownError("提交结果未知", record_id=31)
    response = client.post("/api/gift-rules/31/active", json={"active": False}, headers=auth(ADMIN))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify"
    # 启停的核实编号是路径里的规则编号。
    assert body["recordId"] == "31"
