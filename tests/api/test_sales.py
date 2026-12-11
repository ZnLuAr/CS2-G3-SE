from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import ConflictError, InvalidInputError, InvalidState, NotFoundError, PermissionDenied
from src.errors.storage import OutcomeUnknownError, StorageError
from src.models.contracts import (
    Actor,
    DateWindow,
    DurationGymCardView,
    GiftGrantView,
    GiftedGymCardOriginView,
    GymCardSaleInput,
    GymCardSaleResultView,
    LessonPackageSaleInput,
    LessonPackageSaleResultView,
    LessonPackageView,
    Page,
    PageRequest,
    PaymentView,
    PurchasedGymCardOriginView,
    SaleItemView,
    SaleOrderDetailView,
    SaleOrderQuery,
    SaleOrderView,
    VisitGymCardView,
)
from src.services.sales_service import normalize_request_id
from src.web.main import create_app
from src.web.security import TokenManager


MEMBER = Actor(account_id=7, role="member", member_id=12, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
REQUEST_ID = "550e8400-e29b-41d4-a716-446655440000"
OTHER_REQUEST_ID = "0b1c2d3e-4f5a-6b7c-8d9e-0f1a2b3c4d5e"
BIG_ID = 2**53 + 1
STORE_TZ = ZoneInfo("Asia/Shanghai")  # 测试配置的 timezone_name 就是默认值
SOLD_AT = datetime(2026, 12, 8, 6, 30, 0, tzinfo=timezone.utc)
PRICE = Decimal("1999.5")  # 刻意用一位小数，断言输出补成两位


def _when(naive: bool) -> datetime:
    return SOLD_AT.replace(tzinfo=None) if naive else SOLD_AT


def gym_card_result(naive: bool = False) -> GymCardSaleResultView:
    """售卡结果视图：期限卡、购买来源，用于核对完整响应形状。"""
    when = _when(naive)
    return GymCardSaleResultView(
        order=SaleOrderView(
            id=9001, member_id=BIG_ID, kind="gym_card",
            total_amount=PRICE, sold_at=when, operator_id=4,
        ),
        item=SaleItemView(
            id=7101, sale_order_id=9001, kind="gym_card", product_id=31,
            product_name="一年期限卡", quantity=1,
            unit_price=PRICE, line_amount=PRICE,
        ),
        payment=PaymentView(
            id=6101, sale_order_id=9001, member_id=BIG_ID,
            amount=PRICE, method="cash", paid_at=when, operator_id=4,
            member_name="大编号会员", operator_name="前台甲",
        ),
        card=DurationGymCardView(
            kind="duration", id=5201, member_id=BIG_ID, product_id=31,
            name="一年期限卡", valid_days=365, start_policy="append",
            valid_from=date(2026, 12, 9), valid_until=date(2027, 12, 9),
            status="active",
            origin=PurchasedGymCardOriginView(sale_order_id=9001, sale_item_id=7101),
            created_at=when, updated_at=when,
        ),
    )


def lesson_package_result(naive: bool = False) -> LessonPackageSaleResultView:
    """售课包结果视图：长期课包（valid_until 为空）加一条赠送记录与一张赠卡。"""
    when = _when(naive)
    return LessonPackageSaleResultView(
        order=SaleOrderView(
            id=9002, member_id=12, kind="lesson_package",
            total_amount=PRICE, sold_at=when, operator_id=4,
        ),
        item=SaleItemView(
            id=7102, sale_order_id=9002, kind="lesson_package", product_id=41,
            product_name="10 节私教课包", quantity=1,
            unit_price=PRICE, line_amount=PRICE,
        ),
        payment=PaymentView(
            id=6102, sale_order_id=9002, member_id=12,
            amount=PRICE, method="transfer", paid_at=when, operator_id=4,
            member_name="会员乙", operator_name="前台甲",
        ),
        package=LessonPackageView(
            id=4201, member_id=12, product_id=41, sale_order_id=9002,
            sale_item_id=7102, name="10 节私教课包",
            total_lessons=10, remaining_lessons=10, reserved_lessons=0,
            valid_from=date(2026, 12, 9), valid_until=None, status="active",
            created_at=when, updated_at=when,
        ),
        gift_grants=(
            GiftGrantView(
                id=8101, member_id=12, trigger_sale_order_id=9002,
                trigger_sale_item_id=7102, gift_rule_id=101, sequence=1,
                gym_card_id=5202, granted_at=when,
            ),
        ),
        gifted_cards=(
            DurationGymCardView(
                kind="duration", id=5202, member_id=12, product_id=32,
                name="赠送 30 天期限卡", valid_days=30, start_policy="append",
                valid_from=date(2026, 12, 9), valid_until=date(2027, 1, 8),
                status="active",
                origin=GiftedGymCardOriginView(
                    gift_grant_id=8101, trigger_sale_order_id=9002,
                    trigger_sale_item_id=7102, gift_rule_id=101,
                ),
                created_at=when, updated_at=when,
            ),
        ),
    )


def detail_view(naive: bool = False) -> SaleOrderDetailView:
    """订单详情视图：同一份数据把每个分节都填上，核对全部序列化形状。

    订单编号用超过双精度安全整数的大数，顺带核对 BIGINT 的字符串往返。
    """
    when = _when(naive)
    return SaleOrderDetailView(
        order=SaleOrderView(
            id=BIG_ID, member_id=12, kind="gym_card",
            total_amount=PRICE, sold_at=when, operator_id=4,
        ),
        items=(
            SaleItemView(
                id=7103, sale_order_id=BIG_ID, kind="gym_card", product_id=31,
                product_name="一年期限卡", quantity=1,
                unit_price=PRICE, line_amount=PRICE,
            ),
            SaleItemView(
                id=7104, sale_order_id=BIG_ID, kind="lesson_package", product_id=41,
                product_name="10 节私教课包", quantity=1,
                unit_price=PRICE, line_amount=PRICE,
            ),
        ),
        payment=PaymentView(
            id=6103, sale_order_id=BIG_ID, member_id=12,
            amount=PRICE, method="card", paid_at=when, operator_id=4,
            member_name="会员乙", operator_name="前台甲",
        ),
        gym_cards=(
            DurationGymCardView(
                kind="duration", id=5203, member_id=12, product_id=31,
                name="一年期限卡", valid_days=365, start_policy="immediate",
                valid_from=date(2026, 12, 9), valid_until=date(2027, 12, 9),
                status="active",
                origin=PurchasedGymCardOriginView(sale_order_id=BIG_ID, sale_item_id=7103),
                created_at=when, updated_at=when,
            ),
            VisitGymCardView(
                kind="visit", id=5301, member_id=12, product_id=33,
                name="10 次入场卡", total_entries=10, remaining_entries=10,
                status="active",
                origin=PurchasedGymCardOriginView(sale_order_id=BIG_ID, sale_item_id=7103),
                created_at=when, updated_at=when,
            ),
            DurationGymCardView(
                kind="duration", id=5204, member_id=12, product_id=32,
                name="赠送 30 天期限卡", valid_days=30, start_policy="append",
                valid_from=date(2026, 12, 9), valid_until=date(2027, 1, 8),
                status="active",
                origin=GiftedGymCardOriginView(
                    gift_grant_id=8102, trigger_sale_order_id=BIG_ID,
                    trigger_sale_item_id=7104, gift_rule_id=102,
                ),
                created_at=when, updated_at=when,
            ),
        ),
        lesson_packages=(
            LessonPackageView(
                id=4202, member_id=12, product_id=41, sale_order_id=BIG_ID,
                sale_item_id=7104, name="10 节私教课包",
                total_lessons=10, remaining_lessons=9, reserved_lessons=1,
                valid_from=date(2026, 12, 9), valid_until=date(2027, 12, 9),
                status="active", created_at=when, updated_at=when,
            ),
        ),
        gift_grants=(
            GiftGrantView(
                id=8102, member_id=12, trigger_sale_order_id=BIG_ID,
                trigger_sale_item_id=7104, gift_rule_id=102, sequence=1,
                gym_card_id=5204, granted_at=when,
            ),
        ),
    )


class FakeSalesLogic:
    """销售逻辑替身：记录路由交来的实参；error 不为空时抛出它。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.gym_card_result = gym_card_result()
        self.lesson_package_result = lesson_package_result()
        self.detail = detail_view()
        self.page = Page(items=[self.gym_card_result.order], total=1, page=1, page_size=20)

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def sell_gym_card(self, actor: Actor, data: GymCardSaleInput, request_id: str) -> GymCardSaleResultView:
        self.calls.append(("sell_gym_card", actor, data, request_id))
        return self._reply(self.gym_card_result)

    def sell_lesson_package(self, actor: Actor, data: LessonPackageSaleInput, request_id: str) -> LessonPackageSaleResultView:
        self.calls.append(("sell_lesson_package", actor, data, request_id))
        return self._reply(self.lesson_package_result)

    def get_gym_card_sale_by_request(self, actor: Actor, request_id: str) -> GymCardSaleResultView:
        self.calls.append(("gym_card_by_request", actor, request_id))
        # 与真实用例同口径：编号格式校验在开启查询会话之前（合同 4.2）。
        normalize_request_id(request_id)
        return self._reply(self.gym_card_result)

    def get_lesson_package_sale_by_request(self, actor: Actor, request_id: str) -> LessonPackageSaleResultView:
        self.calls.append(("lesson_package_by_request", actor, request_id))
        normalize_request_id(request_id)
        return self._reply(self.lesson_package_result)

    def list_sale_orders(self, actor: Actor, query: SaleOrderQuery) -> Page[SaleOrderView]:
        self.calls.append(("list", actor, query))
        # 与服务合同一致：Page 带上实际使用的分页参数。
        page = Page(items=self.page.items, total=self.page.total, page=query.paging.page, page_size=query.paging.page_size)
        return self._reply(page)

    def get_sale_order(self, actor: Actor, sale_order_id: int) -> SaleOrderDetailView:
        self.calls.append(("get", actor, sale_order_id))
        return self._reply(self.detail)


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(sales=FakeSalesLogic())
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


def logic() -> FakeSalesLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.sales


def gym_card_body() -> dict:
    return {"memberId": str(BIG_ID), "gymCardProductId": "31", "method": "cash", "requestId": REQUEST_ID}


def lesson_package_body() -> dict:
    return {"memberId": "12", "lessonPackageProductId": "41", "method": "transfer", "requestId": REQUEST_ID}


SOLD = "2026-12-08T06:30:00Z"
MONEY = "1999.50"


def expected_order(order_id: str, member_id: str, kind: str) -> dict:
    return {
        "id": order_id, "memberId": member_id, "kind": kind,
        "totalAmount": MONEY, "soldAt": SOLD, "operatorId": "4",
    }


def expected_gym_card_result() -> dict:
    return {
        "order": expected_order("9001", str(BIG_ID), "gym_card"),
        "item": {
            "id": "7101", "saleOrderId": "9001", "kind": "gym_card",
            "productId": "31", "productName": "一年期限卡", "quantity": 1,
            "unitPrice": MONEY, "lineAmount": MONEY,
        },
        "payment": {
            "id": "6101", "saleOrderId": "9001", "memberId": str(BIG_ID),
            "amount": MONEY, "method": "cash", "paidAt": SOLD, "operatorId": "4",
        },
        "card": {
            "kind": "duration", "id": "5201", "memberId": str(BIG_ID),
            "productId": "31", "name": "一年期限卡", "validDays": 365,
            "startPolicy": "append", "validFrom": "2026-12-09",
            "validUntil": "2027-12-09", "status": "active",
            "origin": {"originKind": "purchase", "saleOrderId": "9001", "saleItemId": "7101"},
            "createdAt": SOLD, "updatedAt": SOLD,
        },
    }


def expected_lesson_package_result() -> dict:
    return {
        "order": expected_order("9002", "12", "lesson_package"),
        "item": {
            "id": "7102", "saleOrderId": "9002", "kind": "lesson_package",
            "productId": "41", "productName": "10 节私教课包", "quantity": 1,
            "unitPrice": MONEY, "lineAmount": MONEY,
        },
        "payment": {
            "id": "6102", "saleOrderId": "9002", "memberId": "12",
            "amount": MONEY, "method": "transfer", "paidAt": SOLD, "operatorId": "4",
        },
        "package": {
            "id": "4201", "memberId": "12", "productId": "41",
            "saleOrderId": "9002", "saleItemId": "7102", "name": "10 节私教课包",
            "totalLessons": 10, "remainingLessons": 10, "reservedLessons": 0,
            "availableLessons": 10, "validFrom": "2026-12-09", "validUntil": None, "status": "active",
            "createdAt": SOLD, "updatedAt": SOLD,
        },
        "giftGrants": [
            {
                "id": "8101", "memberId": "12", "triggerSaleOrderId": "9002",
                "triggerSaleItemId": "7102", "giftRuleId": "101", "sequence": 1,
                "gymCardId": "5202", "grantedAt": SOLD,
            },
        ],
        "giftedCards": [
            {
                "kind": "duration", "id": "5202", "memberId": "12",
                "productId": "32", "name": "赠送 30 天期限卡", "validDays": 30,
                "startPolicy": "append", "validFrom": "2026-12-09",
                "validUntil": "2027-01-08", "status": "active",
                "origin": {
                    "originKind": "gift", "giftGrantId": "8101",
                    "triggerSaleOrderId": "9002", "triggerSaleItemId": "7102",
                    "giftRuleId": "101",
                },
                "createdAt": SOLD, "updatedAt": SOLD,
            },
        ],
    }


def expected_detail() -> dict:
    order_id = str(BIG_ID)
    return {
        "order": expected_order(order_id, "12", "gym_card"),
        "items": [
            {
                "id": "7103", "saleOrderId": order_id, "kind": "gym_card",
                "productId": "31", "productName": "一年期限卡", "quantity": 1,
                "unitPrice": MONEY, "lineAmount": MONEY,
            },
            {
                "id": "7104", "saleOrderId": order_id, "kind": "lesson_package",
                "productId": "41", "productName": "10 节私教课包", "quantity": 1,
                "unitPrice": MONEY, "lineAmount": MONEY,
            },
        ],
        "payment": {
            "id": "6103", "saleOrderId": order_id, "memberId": "12",
            "amount": MONEY, "method": "card", "paidAt": SOLD, "operatorId": "4",
        },
        "gymCards": [
            {
                "kind": "duration", "id": "5203", "memberId": "12",
                "productId": "31", "name": "一年期限卡", "validDays": 365,
                "startPolicy": "immediate", "validFrom": "2026-12-09",
                "validUntil": "2027-12-09", "status": "active",
                "origin": {"originKind": "purchase", "saleOrderId": order_id, "saleItemId": "7103"},
                "createdAt": SOLD, "updatedAt": SOLD,
            },
            {
                "kind": "visit", "id": "5301", "memberId": "12",
                "productId": "33", "name": "10 次入场卡", "totalEntries": 10,
                "remainingEntries": 10, "status": "active",
                "origin": {"originKind": "purchase", "saleOrderId": order_id, "saleItemId": "7103"},
                "createdAt": SOLD, "updatedAt": SOLD,
            },
            {
                "kind": "duration", "id": "5204", "memberId": "12",
                "productId": "32", "name": "赠送 30 天期限卡", "validDays": 30,
                "startPolicy": "append", "validFrom": "2026-12-09",
                "validUntil": "2027-01-08", "status": "active",
                "origin": {
                    "originKind": "gift", "giftGrantId": "8102",
                    "triggerSaleOrderId": order_id, "triggerSaleItemId": "7104",
                    "giftRuleId": "102",
                },
                "createdAt": SOLD, "updatedAt": SOLD,
            },
        ],
        "lessonPackages": [
            {
                "id": "4202", "memberId": "12", "productId": "41",
                "saleOrderId": order_id, "saleItemId": "7104",
                "name": "10 节私教课包", "totalLessons": 10,
                "remainingLessons": 9, "reservedLessons": 1, "availableLessons": 8,
                "validFrom": "2026-12-09", "validUntil": "2027-12-09",
                "status": "active", "createdAt": SOLD, "updatedAt": SOLD,
            },
        ],
        "giftGrants": [
            {
                "id": "8102", "memberId": "12", "triggerSaleOrderId": order_id,
                "triggerSaleItemId": "7104", "giftRuleId": "102", "sequence": 1,
                "gymCardId": "5204", "grantedAt": SOLD,
            },
        ],
    }


# ===== 两条销售写入 =====


def test_sell_gym_card_maps_body_and_serializes_result(client):
    response = client.post("/api/sales/gym-cards", headers=auth(RECEPTIONIST), json=gym_card_body())
    assert response.status_code == 200
    assert response.json() == expected_gym_card_result()
    name, actor, data, request_id = logic().calls[-1]
    assert name == "sell_gym_card" and actor == RECEPTIONIST
    assert data == GymCardSaleInput(member_id=BIG_ID, gym_card_product_id=31, method="cash")
    assert isinstance(data.member_id, int)
    assert request_id == REQUEST_ID


def test_sell_gym_card_passes_request_id_verbatim(client):
    """HTTP 层只要求 requestId 非空字符串，UUID 格式交给 Logic 校验。"""
    response = client.post(
        "/api/sales/gym-cards", headers=auth(ADMIN),
        json={**gym_card_body(), "requestId": "not-a-uuid"},
    )
    assert response.status_code == 200
    assert logic().calls[-1][3] == "not-a-uuid"


@pytest.mark.parametrize(("body", "fields"), [
    ({"gymCardProductId": "31", "method": "cash", "requestId": REQUEST_ID}, ["memberId"]),
    ({"memberId": "12", "method": "cash", "requestId": REQUEST_ID}, ["gymCardProductId"]),
    ({"memberId": "12", "gymCardProductId": "31", "requestId": REQUEST_ID}, ["method"]),
    ({"memberId": "12", "gymCardProductId": "31", "method": "points", "requestId": REQUEST_ID}, ["method"]),
    ({"memberId": "12", "gymCardProductId": "31", "method": "cash"}, ["requestId"]),
    ({"memberId": "12", "gymCardProductId": "31", "method": "cash", "requestId": ""}, ["requestId"]),
    ({"memberId": "abc", "gymCardProductId": "31", "method": "cash", "requestId": REQUEST_ID}, ["memberId"]),
    ({"memberId": "12", "gymCardProductId": "01", "method": "cash", "requestId": REQUEST_ID}, ["gymCardProductId"]),
    ({"memberId": "12", "gymCardProductId": "31", "method": "cash", "requestId": REQUEST_ID, "totalAmount": "1.00"}, ["totalAmount"]),
])
def test_invalid_gym_card_body_lists_fields_without_calling_logic(client, body, fields):
    response = client.post("/api/sales/gym-cards", headers=auth(RECEPTIONIST), json=body)
    assert response.status_code == 422
    body_json = response.json()
    assert body_json["action"] == "continue" and body_json["errorType"] == "RequestValidationError"
    assert body_json["fields"] == fields
    assert logic().calls == []


@pytest.mark.parametrize(("body", "fields"), [
    ({"memberId": "12", "method": "transfer", "requestId": REQUEST_ID}, ["lessonPackageProductId"]),
    ({"memberId": "12", "lessonPackageProductId": "41", "method": "wechat", "requestId": REQUEST_ID}, ["method"]),
    ({"memberId": "12", "lessonPackageProductId": "41", "method": "transfer", "requestId": ""}, ["requestId"]),
])
def test_invalid_lesson_package_body_lists_fields_without_calling_logic(client, body, fields):
    response = client.post("/api/sales/lesson-packages", headers=auth(RECEPTIONIST), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields
    assert logic().calls == []


@pytest.mark.parametrize(("error", "status"), [
    (PermissionDenied("当前角色无权办理销售"), 403),
    (NotFoundError("会员不存在"), 404),
    (NotFoundError("产品不存在"), 404),
    (InvalidState("会员档案已归档，不能办理新销售"), 409),
    (InvalidState("产品已停售"), 409),
    (ConflictError("该请求编号已用于其他内容，请使用新的请求编号"), 409),
    (StorageError("保存销售订单失败"), 503),
    (InvalidInputError("请求编号必须是有效的 UUID"), 422),
])
def test_sell_gym_card_business_errors_keep_the_shared_contract(client, error, status):
    logic().error = error
    response = client.post("/api/sales/gym-cards", headers=auth(MEMBER), json=gym_card_body())
    assert response.status_code == status
    body = response.json()
    assert body["action"] == ("exit" if status == 503 else "continue")
    assert body["errorType"] == type(error).__name__
    assert "fields" not in body
    if status < 500:
        assert body["message"] == error.message
    assert body["requestId"] is None and body["recordId"] is None


def test_sell_gym_card_reports_unknown_outcome_with_identifiers(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=REQUEST_ID, record_id=9001)
    response = client.post("/api/sales/gym-cards", headers=auth(RECEPTIONIST), json=gym_card_body())
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["message"] == "请求结果尚未确认，请查询原请求"
    assert body["requestId"] == REQUEST_ID and body["recordId"] == "9001"


def test_sell_lesson_package_maps_body_and_serializes_result_with_gifts(client):
    response = client.post(
        "/api/sales/lesson-packages", headers=auth(RECEPTIONIST), json=lesson_package_body(),
    )
    assert response.status_code == 200
    assert response.json() == expected_lesson_package_result()
    name, actor, data, request_id = logic().calls[-1]
    assert name == "sell_lesson_package" and actor == RECEPTIONIST
    assert data == LessonPackageSaleInput(member_id=12, lesson_package_product_id=41, method="transfer")
    assert request_id == REQUEST_ID


@pytest.mark.parametrize(("error", "status"), [
    (PermissionDenied("当前角色无权办理销售"), 403),
    (InvalidState("启用的赠卡规则引用了不允许赠送的健身房卡产品"), 409),
    (StorageError("赠卡规则引用的健身房卡产品不存在"), 503),
    (InvalidInputError("请求编号必须是有效的 UUID"), 422),
])
def test_sell_lesson_package_errors_keep_the_shared_contract(client, error, status):
    logic().error = error
    response = client.post(
        "/api/sales/lesson-packages", headers=auth(COACH), json=lesson_package_body(),
    )
    assert response.status_code == status
    body = response.json()
    assert body["action"] == ("exit" if status == 503 else "continue")
    assert body["errorType"] == type(error).__name__
    assert "fields" not in body
    assert body["requestId"] is None and body["recordId"] is None


# ===== 按请求编号核实 =====


def test_gym_card_verification_returns_result(client):
    response = client.get(f"/api/sales/gym-cards/by-request/{REQUEST_ID}", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == expected_gym_card_result()
    assert logic().calls[-1] == ("gym_card_by_request", ADMIN, REQUEST_ID)


def test_lesson_package_verification_returns_result(client):
    response = client.get(
        f"/api/sales/lesson-packages/by-request/{REQUEST_ID}", headers=auth(RECEPTIONIST),
    )
    assert response.status_code == 200
    assert response.json() == expected_lesson_package_result()
    assert logic().calls[-1] == ("lesson_package_by_request", RECEPTIONIST, REQUEST_ID)


@pytest.mark.parametrize("path", [
    "/api/sales/gym-cards/by-request",
    "/api/sales/lesson-packages/by-request",
])
def test_verification_not_found_covers_missing_and_foreign_request_ids(client, path):
    """服务按查无结果处理时，路由对不同角色与不同编号返回同一个 404 错误体；别人的编号不做区分由服务层保证。"""
    logic().error = NotFoundError("该请求编号没有对应的销售结果")
    missing = client.get(f"{path}/{REQUEST_ID}", headers=auth(RECEPTIONIST))
    assert missing.status_code == 404
    assert missing.json()["message"] == "该请求编号没有对应的销售结果"
    foreign = client.get(f"{path}/{OTHER_REQUEST_ID}", headers=auth(ADMIN))
    assert foreign.status_code == 404
    assert foreign.json() == missing.json()


@pytest.mark.parametrize("path", [
    "/api/sales/gym-cards/by-request",
    "/api/sales/lesson-packages/by-request",
])
def test_verification_conflicting_operation_maps_to_conflict(client, path):
    logic().error = ConflictError("该请求编号对应其他操作")
    response = client.get(f"{path}/{REQUEST_ID}", headers=auth(RECEPTIONIST))
    assert response.status_code == 409
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "ConflictError"
    assert body["message"] == "该请求编号对应其他操作"


@pytest.mark.parametrize(("malformed", "message"), [
    ("not-a-uuid", "请求编号必须是有效的 UUID"),
    ("550E8400-E29B-41D4-A716-446655440000", "请求编号必须使用小写的标准 UUID 格式"),
    ("%7B245d76fe-87de-4b15-b167-d625353c90b2%7D", "请求编号必须使用小写的标准 UUID 格式"),
])
def test_verification_malformed_request_id_is_reported_as_422(client, malformed, message):
    """编号格式在查询前校验（Logic 进会话前跑 normalize_request_id）：非 UUID、大写、花括号都不合法。"""
    response = client.get(f"/api/sales/gym-cards/by-request/{malformed}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["message"] == message
    assert "fields" not in body
    # 路径参数原样交给了 Logic，HTTP 层没有自己再校验一遍。
    assert logic().calls[-1][2] == malformed.replace("%7B", "{").replace("%7D", "}")


# ===== 订单列表 =====


def test_list_maps_query_parameters_to_sale_order_query(client):
    response = client.get(
        "/api/sale-orders?page=2&pageSize=50&memberId=12&kind=gym_card&operatorId=4"
        "&start=2026-12-01&end=2026-12-08",
        headers=auth(RECEPTIONIST),
    )
    assert response.status_code == 200
    assert response.json() == {
        "items": [expected_order("9001", str(BIG_ID), "gym_card")],
        "total": 1, "page": 2, "pageSize": 50,
    }
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == RECEPTIONIST
    assert query == SaleOrderQuery(
        member_id=12,
        kind="gym_card",
        operator_id=4,
        window=DateWindow(
            start=datetime(2026, 12, 1, tzinfo=STORE_TZ),
            end=datetime(2026, 12, 8, tzinfo=STORE_TZ),
        ),
        paging=PageRequest(page=2, page_size=50),
    )


def test_list_defaults_to_first_page_of_twenty_without_filters(client):
    response = client.get("/api/sale-orders", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == MEMBER
    assert query == SaleOrderQuery()


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=x", "page"),
    ("pageSize=0", "pageSize"), ("pageSize=101", "pageSize"),
    ("memberId=abc", "memberId"), ("memberId=01", "memberId"), ("memberId=9223372036854775808", "memberId"),
    ("kind=foo", "kind"),
    ("operatorId=abc", "operatorId"), ("operatorId=9223372036854775808", "operatorId"),
    ("start=2026-1-1", "start"), ("start=2026-02-30", "start"),
    ("end=20261208", "end"), ("end=2026/12/08", "end"),
])
def test_list_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/sale-orders?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == []


@pytest.mark.parametrize("query", ["start=2026-12-01", "end=2026-12-08"])
def test_list_requires_window_dates_in_pairs(client, query):
    response = client.get(f"/api/sale-orders?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue"
    assert body["message"] == "开始日期与结束日期必须同时提供"
    assert "fields" not in body
    assert logic().calls == []


@pytest.mark.parametrize("query", ["start=2026-12-08&end=2026-12-08", "start=2026-12-08&end=2026-12-01"])
def test_list_rejects_window_start_not_before_end(client, query):
    response = client.get(f"/api/sale-orders?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue"
    assert body["message"] == "开始日期必须早于结束日期"
    assert "fields" not in body
    assert logic().calls == []


def test_list_accepts_window_end_on_max_calendar_date(client):
    """结束日期是最大日历日期 9999-12-31：按门店营业时区换成当天零点后不溢出，仍返回 200。"""
    response = client.get("/api/sale-orders?start=9999-12-30&end=9999-12-31", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json()["page"] == 1
    name, _actor, query = logic().calls[-1]
    assert name == "list"
    assert query.window == DateWindow(
        start=datetime(9999, 12, 30, tzinfo=STORE_TZ),
        end=datetime(9999, 12, 31, tzinfo=STORE_TZ),
    )


def test_list_scope_errors_keep_the_shared_contract(client):
    logic().error = PermissionDenied("当前角色无权查询销售订单")
    denied = client.get("/api/sale-orders", headers=auth(COACH))
    assert denied.status_code == 403
    assert denied.json()["message"] == "当前角色无权查询销售订单"

    # 无会员档案的账号：令牌解析侧校验 member 必须带档案编号，HTTP 层无法
    # 构造这种登录态，这里由替身直接抛服务层异常核对 403 映射。
    logic().error = PermissionDenied("当前登录身份缺少会员档案")
    profile_missing = client.get("/api/sale-orders", headers=auth(MEMBER))
    assert profile_missing.status_code == 403
    assert profile_missing.json()["errorType"] == "PermissionDenied"

    # 会员显式查询他人编号：与订单不存在统一 404，不做静默改写。
    logic().error = NotFoundError("订单不存在")
    foreign = client.get("/api/sale-orders?memberId=999", headers=auth(MEMBER))
    assert foreign.status_code == 404
    body = foreign.json()
    assert body["action"] == "continue" and body["message"] == "订单不存在"
    assert body["requestId"] is None and body["recordId"] is None


# ===== 订单详情 =====


def test_detail_serializes_all_sections_and_passes_bigint_id_as_int(client):
    response = client.get(f"/api/sale-orders/{BIG_ID}", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == expected_detail()
    assert logic().calls[-1] == ("get", ADMIN, BIG_ID)
    assert isinstance(logic().calls[-1][2], int)


@pytest.mark.parametrize(("error", "status"), [
    (PermissionDenied("当前角色无权查询销售订单"), 403),
    (NotFoundError("订单不存在"), 404),
    (StorageError("查询销售订单失败"), 503),
])
def test_detail_business_errors_keep_the_shared_contract(client, error, status):
    logic().error = error
    response = client.get("/api/sale-orders/9001", headers=auth(MEMBER))
    assert response.status_code == status
    body = response.json()
    assert body["action"] == ("exit" if status == 503 else "continue")
    assert body["errorType"] == type(error).__name__
    if status < 500:
        assert body["message"] == error.message
    assert body["requestId"] is None and body["recordId"] is None


@pytest.mark.parametrize("bad_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_path_id_is_rejected_before_logic(client, bad_id):
    response = client.get(f"/api/sale-orders/{bad_id}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    assert response.json()["fields"] == ["sale_order_id"]
    assert logic().calls == []


# ===== 登录门槛与时间序列化 =====


@pytest.mark.parametrize(("method", "path", "body"), [
    ("POST", "/api/sales/gym-cards", gym_card_body()),
    ("POST", "/api/sales/lesson-packages", lesson_package_body()),
    ("GET", f"/api/sales/gym-cards/by-request/{REQUEST_ID}", None),
    ("GET", f"/api/sales/lesson-packages/by-request/{REQUEST_ID}", None),
    ("GET", "/api/sale-orders", None),
    ("GET", "/api/sale-orders/9001", None),
])
def test_sale_routes_require_login(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


def test_naive_datetimes_are_serialized_as_utc(client):
    logic().gym_card_result = gym_card_result(naive=True)
    logic().page = Page(items=[logic().gym_card_result.order], total=1, page=1, page_size=20)
    sale = client.post("/api/sales/gym-cards", headers=auth(RECEPTIONIST), json=gym_card_body())
    assert sale.status_code == 200
    assert sale.json()["order"]["soldAt"] == SOLD
    assert sale.json()["payment"]["paidAt"] == SOLD
    assert sale.json()["card"]["createdAt"] == SOLD
    listed = client.get("/api/sale-orders", headers=auth(RECEPTIONIST))
    assert listed.status_code == 200
    assert listed.json()["items"][0]["soldAt"] == SOLD
