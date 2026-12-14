from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import InvalidInputError, InvalidState, NotFoundError, PermissionDenied
from src.errors.storage import OutcomeUnknownError
from src.models.contracts import (
    Actor,
    DurationGymCardProductTerms,
    DurationGymCardProductView,
    LessonPackageProductTerms,
    LessonPackageProductView,
    NamedQuery,
    Page,
    PageRequest,
    VisitGymCardProductTerms,
    VisitGymCardProductView,
)
from src.web.main import create_app
from src.web.security import TokenManager


RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
MEMBER = Actor(account_id=7, role="member", member_id=12, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
CREATED = datetime(2026, 12, 1, 2, 0, 0, tzinfo=timezone.utc)

DURATION_VIEW = DurationGymCardProductView(
    id=12,
    kind="duration",
    terms=DurationGymCardProductTerms(
        kind="duration", name="月卡", price=Decimal("199.00"), valid_days=30, start_policy="immediate",
    ),
    is_sale_enabled=True, is_gift_enabled=True, created_at=CREATED, updated_at=CREATED,
)
VISIT_VIEW = VisitGymCardProductView(
    id=13,
    kind="visit",
    terms=VisitGymCardProductTerms(kind="visit", name="10 次卡", price=Decimal("899.00"), total_entries=10),
    is_sale_enabled=False, created_at=CREATED, updated_at=CREATED,
)
PACKAGE_VIEW = LessonPackageProductView(
    id=21,
    terms=LessonPackageProductTerms(
        name="10 节入门课包", price=Decimal("3000.00"), lesson_credits=10, valid_days=None,
    ),
    is_sale_enabled=True, created_at=CREATED, updated_at=CREATED,
)


def duration_payload() -> dict:
    return {
        "id": "12", "kind": "duration", "name": "月卡", "price": "199.00",
        "validDays": 30, "startPolicy": "immediate",
        "isSaleEnabled": True, "isGiftEnabled": True,
        "createdAt": "2026-12-01T02:00:00Z", "updatedAt": "2026-12-01T02:00:00Z",
    }


def visit_payload() -> dict:
    return {
        "id": "13", "kind": "visit", "name": "10 次卡", "price": "899.00",
        "totalEntries": 10, "isSaleEnabled": False,
        "createdAt": "2026-12-01T02:00:00Z", "updatedAt": "2026-12-01T02:00:00Z",
    }


def package_payload() -> dict:
    return {
        "id": "21", "name": "10 节入门课包", "price": "3000.00",
        "lessonCredits": 10, "validDays": None, "isSaleEnabled": True,
        "createdAt": "2026-12-01T02:00:00Z", "updatedAt": "2026-12-01T02:00:00Z",
    }


class FakeProductLogic:
    """记录调用参数并返回预设结果；设置 error 时抛出业务异常。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.duration = DURATION_VIEW
        self.visit = VISIT_VIEW
        self.package = PACKAGE_VIEW
        self.gym_page = Page(items=[DURATION_VIEW, VISIT_VIEW], total=2, page=1, page_size=20)
        self.package_page = Page(items=[PACKAGE_VIEW], total=1, page=1, page_size=20)

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def list_gym_card_products(self, actor: Actor, query: NamedQuery) -> Page[DurationGymCardProductView | VisitGymCardProductView]:
        self.calls.append(("list_gym", actor, query))
        return self._reply(self.gym_page)

    def create_gym_card_product(self, actor: Actor, terms: object) -> object:
        self.calls.append(("create_gym", actor, terms))
        return self._reply(self.duration)

    def get_gym_card_product(self, actor: Actor, product_id: int) -> object:
        self.calls.append(("get_gym", actor, product_id))
        return self._reply(self.duration)

    def update_gym_card_product(self, actor: Actor, product_id: int, terms: object) -> object:
        self.calls.append(("update_gym", actor, product_id, terms))
        return self._reply(self.duration)

    def set_gym_card_product_sale_enabled(self, actor: Actor, product_id: int, enabled: bool) -> object:
        self.calls.append(("gym_sale", actor, product_id, enabled))
        return self._reply(self.duration)

    def set_gym_card_product_gift_enabled(self, actor: Actor, product_id: int, enabled: bool) -> object:
        self.calls.append(("gym_gift", actor, product_id, enabled))
        return self._reply(self.duration)

    def list_lesson_package_products(self, actor: Actor, query: NamedQuery) -> Page[LessonPackageProductView]:
        self.calls.append(("list_package", actor, query))
        return self._reply(self.package_page)

    def create_lesson_package_product(self, actor: Actor, terms: object) -> object:
        self.calls.append(("create_package", actor, terms))
        return self._reply(self.package)

    def get_lesson_package_product(self, actor: Actor, product_id: int) -> object:
        self.calls.append(("get_package", actor, product_id))
        return self._reply(self.package)

    def update_lesson_package_product(self, actor: Actor, product_id: int, terms: object) -> object:
        self.calls.append(("update_package", actor, product_id, terms))
        return self._reply(self.package)

    def set_lesson_package_product_sale_enabled(self, actor: Actor, product_id: int, enabled: bool) -> object:
        self.calls.append(("package_sale", actor, product_id, enabled))
        return self._reply(self.package)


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


def duration_terms(name: str = "月卡", price: str = "199.00", valid_days: int = 30, start_policy: str = "immediate") -> DurationGymCardProductTerms:
    return DurationGymCardProductTerms(
        kind="duration", name=name, price=Decimal(price), valid_days=valid_days, start_policy=start_policy,
    )


def visit_terms(name: str = "10 次卡", price: str = "899.00", total_entries: int = 10) -> VisitGymCardProductTerms:
    return VisitGymCardProductTerms(kind="visit", name=name, price=Decimal(price), total_entries=total_entries)


def package_terms(name: str = "10 节入门课包", price: str = "3000.00", lesson_credits: int = 10, valid_days: int | None = None) -> LessonPackageProductTerms:
    return LessonPackageProductTerms(name=name, price=Decimal(price), lesson_credits=lesson_credits, valid_days=valid_days)


# ---- 列表 ----

def test_list_gym_card_products_returns_page(client):
    response = client.get("/api/gym-card-products", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json() == {
        "items": [duration_payload(), visit_payload()], "total": 2, "page": 1, "pageSize": 20,
    }


def test_list_gym_card_products_maps_query_params(client):
    response = client.get(
        "/api/gym-card-products?page=2&pageSize=50&keyword=%E6%9C%88%E5%8D%A1&isActive=true",
        headers=auth(ADMIN),
    )
    assert response.status_code == 200
    name, actor, query = logic().calls[-1]
    assert name == "list_gym" and actor == ADMIN
    assert query == NamedQuery(
        keyword="月卡", is_active=True, paging=PageRequest(page=2, page_size=50),
    )


def test_list_gym_card_products_maps_missing_is_active_to_none(client):
    response = client.get("/api/gym-card-products?isActive=false", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert logic().calls[-1][2] == NamedQuery(
        keyword="", is_active=False, paging=PageRequest(page=1, page_size=20),
    )


def test_list_lesson_package_products_returns_page(client):
    response = client.get("/api/lesson-package-products", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json() == {
        "items": [package_payload()], "total": 1, "page": 1, "pageSize": 20,
    }
    assert logic().calls[-1] == (
        "list_package", RECEPTIONIST,
        NamedQuery(keyword="", is_active=None, paging=PageRequest(page=1, page_size=20)),
    )


def test_list_products_non_reader_role_forbidden(client):
    for path in ("/api/gym-card-products", "/api/lesson-package-products"):
        for actor in (MEMBER, COACH):
            logic().error = PermissionDenied("当前角色不能查询产品")
            response = client.get(path, headers=auth(actor))
            assert response.status_code == 403
            assert response.json()["action"] == "continue"
            assert response.json()["errorType"] == "PermissionDenied"


def test_list_products_requires_auth(client):
    for path in ("/api/gym-card-products", "/api/lesson-package-products"):
        response = client.get(path)
        assert response.status_code == 401
        assert response.json()["action"] == "login"


def test_list_products_invalid_paging_422_fields(client):
    short = client.get("/api/gym-card-products?page=0", headers=auth(RECEPTIONIST))
    assert short.status_code == 422
    assert short.json()["fields"] == ["page"]

    size = client.get("/api/lesson-package-products?pageSize=1000", headers=auth(RECEPTIONIST))
    assert size.status_code == 422
    assert size.json()["fields"] == ["pageSize"]

    flag = client.get("/api/gym-card-products?isActive=1", headers=auth(RECEPTIONIST))
    assert flag.status_code == 422
    assert flag.json()["fields"] == ["isActive"]

    # 关键词长度由 Service 判定：422 不带 fields，消息是 Service 原句。
    logic().error = InvalidInputError("查询关键词不超过 100 个字符")
    keyword = client.get(f"/api/gym-card-products?keyword={'长' * 101}", headers=auth(RECEPTIONIST))
    assert keyword.status_code == 422
    assert "fields" not in keyword.json()
    assert keyword.json()["message"] == "查询关键词不超过 100 个字符"


# ---- 详情 ----

def test_get_gym_card_product_returns_duration_with_gift_flag(client):
    response = client.get("/api/gym-card-products/12", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json() == duration_payload()
    assert logic().calls[-1] == ("get_gym", RECEPTIONIST, 12)


def test_get_gym_card_product_returns_visit_without_gift_flag(client):
    logic().visit = VISIT_VIEW
    logic().duration = VISIT_VIEW
    response = client.get("/api/gym-card-products/13", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == visit_payload()
    body = response.json()
    assert "validDays" not in body and "startPolicy" not in body and "isGiftEnabled" not in body


def test_get_lesson_package_product_returns_view(client):
    response = client.get("/api/lesson-package-products/21", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json() == package_payload()
    assert logic().calls[-1] == ("get_package", RECEPTIONIST, 21)


def test_get_gym_card_product_not_found_404(client):
    logic().error = NotFoundError("健身房卡产品不存在")
    response = client.get("/api/gym-card-products/999", headers=auth(RECEPTIONIST))
    assert response.status_code == 404
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "NotFoundError"
    assert body["message"] == "健身房卡产品不存在"


def test_get_gym_card_product_invalid_id_422_fields(client):
    for product_id in ("abc", "01", "0", "-1", "1.0", "9223372036854775808"):
        response = client.get(f"/api/gym-card-products/{product_id}", headers=auth(RECEPTIONIST))
        assert response.status_code == 422
        assert response.json()["fields"] == ["product_id"]
    assert logic().calls == []


def test_get_gym_card_product_non_reader_role_forbidden(client):
    logic().error = PermissionDenied("当前角色不能查询健身房卡产品")
    response = client.get("/api/gym-card-products/12", headers=auth(MEMBER))
    assert response.status_code == 403
    assert response.json()["message"] == "当前角色不能查询健身房卡产品"


# ---- 创建 ----

def test_create_gym_card_product_returns_duration_view(client):
    response = client.post(
        "/api/gym-card-products", headers=auth(ADMIN),
        json={"kind": "duration", "name": "季卡", "price": "399.00", "validDays": 90, "startPolicy": "append"},
    )
    assert response.status_code == 200
    assert response.json() == duration_payload()
    name, actor, terms = logic().calls[-1]
    assert name == "create_gym" and actor == ADMIN
    assert terms == duration_terms(name="季卡", price="399.00", valid_days=90, start_policy="append")


def test_create_gym_card_product_returns_visit_view(client):
    logic().duration = VISIT_VIEW
    response = client.post(
        "/api/gym-card-products", headers=auth(ADMIN),
        json={"kind": "visit", "name": "20 次卡", "price": "1599.00", "totalEntries": 20},
    )
    assert response.status_code == 200
    assert response.json() == visit_payload()
    assert logic().calls[-1][2] == visit_terms(name="20 次卡", price="1599.00", total_entries=20)


def test_create_lesson_package_product_returns_view(client):
    response = client.post(
        "/api/lesson-package-products", headers=auth(ADMIN),
        json={"name": "10 节入门课包", "price": "3000.00", "lessonCredits": 10, "validDays": None},
    )
    assert response.status_code == 200
    assert response.json() == package_payload()
    name, actor, terms = logic().calls[-1]
    assert name == "create_package" and actor == ADMIN
    assert terms == package_terms()


def test_create_gym_card_product_missing_field_422_fields(client):
    missing_name = client.post(
        "/api/gym-card-products", headers=auth(ADMIN),
        json={"kind": "duration", "price": "1.00", "validDays": 30, "startPolicy": "immediate"},
    )
    assert missing_name.status_code == 422
    assert missing_name.json()["fields"] == ["name"]

    missing_price = client.post(
        "/api/gym-card-products", headers=auth(ADMIN),
        json={"kind": "duration", "name": "月卡", "validDays": 30, "startPolicy": "immediate"},
    )
    assert missing_price.status_code == 422
    assert missing_price.json()["fields"] == ["price"]

    # 价格的格式与下限也在模型层拦下。
    for price in ("0.00", "01.00", "1", "-1.00"):
        bad = client.post(
            "/api/gym-card-products", headers=auth(ADMIN),
            json={"kind": "visit", "name": "次卡", "price": price, "totalEntries": 10},
        )
        assert bad.status_code == 422, price
        assert bad.json()["fields"] == ["price"]
    assert logic().calls == []


def test_create_gym_card_product_wrong_kind_422(client):
    response = client.post(
        "/api/gym-card-products", headers=auth(ADMIN),
        json={"kind": "monthly", "name": "月卡", "price": "199.00"},
    )
    assert response.status_code == 422
    assert response.json()["fields"] == ["kind"]
    assert logic().calls == []


def test_create_lesson_package_product_missing_validdays_422(client):
    """validDays 是必填键：键缺失按 422 处理，显式 null 才表示长期有效。"""
    response = client.post(
        "/api/lesson-package-products", headers=auth(ADMIN),
        json={"name": "课包", "price": "3000.00", "lessonCredits": 10},
    )
    assert response.status_code == 422
    assert response.json()["fields"] == ["validDays"]
    assert logic().calls == []


@pytest.mark.parametrize(("body", "message"), [
    ({"kind": "duration", "name": "月卡", "price": "199.00", "startPolicy": "immediate", "validDays": None},
     "期限卡产品需要有效天数与生效策略"),
    ({"kind": "duration", "name": "月卡", "price": "199.00", "validDays": 30, "startPolicy": "immediate", "totalEntries": 10},
     "期限卡产品不能设置入场次数"),
    ({"kind": "visit", "name": "次卡", "price": "899.00"},
     "次卡产品需要入场次数"),
    ({"kind": "visit", "name": "次卡", "price": "899.00", "totalEntries": 10, "validDays": 30},
     "次卡产品不能设置有效天数或生效策略"),
    ({"kind": "visit", "name": "次卡", "price": "899.00", "totalEntries": 10, "startPolicy": "immediate"},
     "次卡产品不能设置有效天数或生效策略"),
])
def test_create_gym_card_product_term_combination_422_without_fields(client, body, message):
    """种类与条款字段的组合约束在路由里判断：422 不带 fields，Logic 不被调用。"""
    response = client.post("/api/gym-card-products", headers=auth(ADMIN), json=body)
    assert response.status_code == 422
    assert "fields" not in response.json()
    assert response.json()["message"] == message
    assert logic().calls == []


def test_create_lesson_package_product_gym_card_body_422_with_fields(client):
    """期限卡请求体发到课包路由：在请求模型层就被拦下（多出的键与缺少的课时数列在 fields 里），Logic 不被调用。"""
    response = client.post(
        "/api/lesson-package-products", headers=auth(ADMIN),
        json={"kind": "duration", "name": "月卡", "price": "199.00", "startPolicy": "immediate", "validDays": None},
    )
    assert response.status_code == 422
    assert response.json()["fields"] == ["lessonCredits", "kind", "startPolicy"]
    assert logic().calls == []


def test_create_products_non_admin_role_forbidden(client):
    for actor in (RECEPTIONIST, MEMBER):
        logic().error = PermissionDenied("当前角色不能创建产品")
        denied = client.post(
            "/api/gym-card-products", headers=auth(actor),
            json={"kind": "visit", "name": "次卡", "price": "899.00", "totalEntries": 10},
        )
        assert denied.status_code == 403
        logic().error = PermissionDenied("当前角色不能创建产品")
        denied = client.post(
            "/api/lesson-package-products", headers=auth(actor),
            json={"name": "课包", "price": "3000.00", "lessonCredits": 10, "validDays": None},
        )
        assert denied.status_code == 403


def test_create_gym_card_product_unknown_outcome_503_verify(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=None, record_id=12)
    response = client.post(
        "/api/gym-card-products", headers=auth(ADMIN),
        json={"kind": "duration", "name": "月卡", "price": "199.00", "validDays": 30, "startPolicy": "immediate"},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] is None and body["recordId"] == "12"


def test_create_lesson_package_product_unknown_outcome_503_verify(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=None, record_id=21)
    response = client.post(
        "/api/lesson-package-products", headers=auth(ADMIN),
        json={"name": "课包", "price": "3000.00", "lessonCredits": 10, "validDays": None},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["recordId"] == "21"


# ---- 修改 ----

def test_update_gym_card_product_returns_view(client):
    response = client.put(
        "/api/gym-card-products/12", headers=auth(ADMIN),
        json={"kind": "duration", "name": "月卡改", "price": "219.00", "validDays": 31, "startPolicy": "immediate"},
    )
    assert response.status_code == 200
    assert response.json() == duration_payload()
    name, actor, product_id, terms = logic().calls[-1]
    assert name == "update_gym" and actor == ADMIN and product_id == 12
    assert terms == duration_terms(name="月卡改", price="219.00", valid_days=31)


def test_update_lesson_package_product_returns_view(client):
    response = client.put(
        "/api/lesson-package-products/21", headers=auth(ADMIN),
        json={"name": "20 节进阶课包", "price": "5800.00", "lessonCredits": 20, "validDays": 180},
    )
    assert response.status_code == 200
    assert response.json() == package_payload()
    name, actor, product_id, terms = logic().calls[-1]
    assert name == "update_package" and actor == ADMIN and product_id == 21
    assert terms == package_terms(name="20 节进阶课包", price="5800.00", lesson_credits=20, valid_days=180)


def test_update_gym_card_product_kind_conflict_422(client):
    logic().error = InvalidInputError("产品种类不能修改")
    response = client.put(
        "/api/gym-card-products/12", headers=auth(ADMIN),
        json={"kind": "visit", "name": "月卡", "price": "199.00", "totalEntries": 30},
    )
    assert response.status_code == 422
    assert "fields" not in response.json()
    assert response.json()["message"] == "产品种类不能修改"


def test_update_gym_card_product_missing_field_422_fields(client):
    response = client.put(
        "/api/gym-card-products/12", headers=auth(ADMIN),
        json={"kind": "duration", "name": "月卡", "validDays": 30, "startPolicy": "immediate"},
    )
    assert response.status_code == 422
    assert response.json()["fields"] == ["price"]
    assert logic().calls == []


def test_update_products_non_admin_role_forbidden(client):
    logic().error = PermissionDenied("当前角色不能修改健身房卡产品")
    denied = client.put(
        "/api/gym-card-products/12", headers=auth(RECEPTIONIST),
        json={"kind": "duration", "name": "月卡", "price": "199.00", "validDays": 30, "startPolicy": "immediate"},
    )
    assert denied.status_code == 403
    logic().error = PermissionDenied("当前角色不能修改私教课包产品")
    denied = client.put(
        "/api/lesson-package-products/21", headers=auth(MEMBER),
        json={"name": "课包", "price": "3000.00", "lessonCredits": 10, "validDays": None},
    )
    assert denied.status_code == 403


def test_update_gym_card_product_unknown_outcome_503_verify(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=None, record_id=12)
    response = client.put(
        "/api/gym-card-products/12", headers=auth(ADMIN),
        json={"kind": "duration", "name": "月卡", "price": "199.00", "validDays": 30, "startPolicy": "immediate"},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["recordId"] == "12"


# ---- 启停 ----

def test_set_gym_card_product_sale_enabled_returns_view(client):
    response = client.post("/api/gym-card-products/12/sale-enabled", headers=auth(ADMIN), json={"enabled": False})
    assert response.status_code == 200
    assert response.json() == duration_payload()
    assert logic().calls[-1] == ("gym_sale", ADMIN, 12, False)


def test_set_lesson_package_product_sale_enabled_returns_view(client):
    response = client.post("/api/lesson-package-products/21/sale-enabled", headers=auth(ADMIN), json={"enabled": True})
    assert response.status_code == 200
    assert response.json() == package_payload()
    assert logic().calls[-1] == ("package_sale", ADMIN, 21, True)


def test_set_gym_card_product_gift_enabled_returns_view(client):
    response = client.post("/api/gym-card-products/12/gift-enabled", headers=auth(ADMIN), json={"enabled": False})
    assert response.status_code == 200
    assert response.json() == duration_payload()
    assert logic().calls[-1] == ("gym_gift", ADMIN, 12, False)


def test_set_gym_card_product_gift_enabled_gift_rule_conflict_409(client):
    logic().error = InvalidState("该产品被启用中的赠卡规则引用，不能停用赠送")
    response = client.post("/api/gym-card-products/12/gift-enabled", headers=auth(ADMIN), json={"enabled": False})
    assert response.status_code == 409
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "InvalidState"
    assert body["message"] == "该产品被启用中的赠卡规则引用，不能停用赠送"


def test_set_gym_card_product_gift_enabled_non_duration_422(client):
    logic().error = InvalidInputError("只有期限卡产品可设置赠送状态")
    response = client.post("/api/gym-card-products/13/gift-enabled", headers=auth(ADMIN), json={"enabled": True})
    assert response.status_code == 422
    assert "fields" not in response.json()
    assert response.json()["message"] == "只有期限卡产品可设置赠送状态"


def test_set_products_enabled_invalid_body_422_fields(client):
    missing = client.post("/api/gym-card-products/12/sale-enabled", headers=auth(ADMIN), json={})
    assert missing.status_code == 422
    assert missing.json()["fields"] == ["enabled"]

    text = client.post("/api/lesson-package-products/21/sale-enabled", headers=auth(ADMIN), json={"enabled": "true"})
    assert text.status_code == 422
    assert text.json()["fields"] == ["enabled"]

    extra = client.post("/api/gym-card-products/12/gift-enabled", headers=auth(ADMIN), json={"enabled": True, "extra": 1})
    assert extra.status_code == 422
    assert extra.json()["fields"] == ["extra"]
    assert logic().calls == []


def test_set_products_non_admin_role_forbidden(client):
    for actor in (RECEPTIONIST, MEMBER):
        logic().error = PermissionDenied("当前角色不能变更产品状态")
        denied = client.post("/api/gym-card-products/12/sale-enabled", headers=auth(actor), json={"enabled": False})
        assert denied.status_code == 403
        logic().error = PermissionDenied("当前角色不能变更产品状态")
        denied = client.post("/api/gym-card-products/12/gift-enabled", headers=auth(actor), json={"enabled": False})
        assert denied.status_code == 403
        logic().error = PermissionDenied("当前角色不能变更产品状态")
        denied = client.post("/api/lesson-package-products/21/sale-enabled", headers=auth(actor), json={"enabled": True})
        assert denied.status_code == 403


def test_set_gym_card_product_sale_enabled_unknown_outcome_503_verify(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=None, record_id=12)
    response = client.post("/api/gym-card-products/12/sale-enabled", headers=auth(ADMIN), json={"enabled": False})
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["recordId"] == "12"


def test_set_gym_card_product_not_found_404(client):
    logic().error = NotFoundError("健身房卡产品不存在")
    response = client.post("/api/gym-card-products/999/sale-enabled", headers=auth(ADMIN), json={"enabled": False})
    assert response.status_code == 404
    assert response.json()["action"] == "continue"


def test_naive_datetimes_are_serialized_as_utc(client):
    naive = datetime(2026, 12, 1, 2, 0, 0)
    logic().duration = DurationGymCardProductView(
        id=12,
        kind="duration",
        terms=DurationGymCardProductTerms(
            kind="duration", name="月卡", price=Decimal("199.00"), valid_days=30, start_policy="immediate",
        ),
        is_sale_enabled=True, is_gift_enabled=True, created_at=naive, updated_at=naive,
    )
    response = client.get("/api/gym-card-products/12", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json()["createdAt"] == "2026-12-01T02:00:00Z"


def test_extra_request_keys_are_rejected_with_fields(client):
    extra = client.post(
        "/api/gym-card-products", headers=auth(ADMIN),
        json={"kind": "visit", "name": "次卡", "price": "899.00", "totalEntries": 10, "isSaleEnabled": True},
    )
    assert extra.status_code == 422
    assert extra.json()["fields"] == ["isSaleEnabled"]
    assert logic().calls == []
