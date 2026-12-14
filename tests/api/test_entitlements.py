from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import InvalidState, NotFoundError, PermissionDenied
from src.errors.storage import OutcomeUnknownError, StorageError
from src.models.contracts import (
    Actor,
    DurationGymCardView,
    GiftedGymCardOriginView,
    GymCardQuery,
    GymMembershipView,
    GymCardView,
    LessonPackageQuery,
    LessonPackageView,
    Page,
    PageRequest,
    PurchasedGymCardOriginView,
    VisitGymCardView,
)
from src.web.main import create_app
from src.web.security import TokenManager


MEMBER = Actor(account_id=7, role="member", member_id=12, coach_id=None)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
STAMP = datetime(2026, 11, 1, 2, 0, 0, tzinfo=timezone.utc)
BIG_ID = 2**53 + 1

PURCHASE_ORIGIN = PurchasedGymCardOriginView(sale_order_id=88, sale_item_id=101)
GIFT_ORIGIN = GiftedGymCardOriginView(
    gift_grant_id=15, trigger_sale_order_id=88, trigger_sale_item_id=102, gift_rule_id=3,
)
DURATION_CARD = DurationGymCardView(
    kind="duration",
    id=31, member_id=12, product_id=5, name="标准年卡", valid_days=365,
    start_policy="immediate", valid_from=date(2026, 11, 1), valid_until=date(2027, 10, 31),
    status="active", origin=PURCHASE_ORIGIN, created_at=STAMP, updated_at=STAMP,
)
GIFTED_DURATION_CARD = DurationGymCardView(
    kind="duration",
    id=33, member_id=12, product_id=5, name="赠送月卡", valid_days=30,
    start_policy="immediate", valid_from=date(2026, 11, 1), valid_until=date(2026, 12, 1),
    status="active", origin=GIFT_ORIGIN, created_at=STAMP, updated_at=STAMP,
)
VISIT_CARD = VisitGymCardView(
    kind="visit",
    id=32, member_id=12, product_id=6, name="30 次卡", total_entries=30,
    remaining_entries=27, status="active", origin=PURCHASE_ORIGIN,
    created_at=STAMP, updated_at=STAMP,
)
VOIDED_VISIT_CARD = VisitGymCardView(
    kind="visit",
    id=32, member_id=12, product_id=6, name="30 次卡", total_entries=30,
    remaining_entries=27, status="void", origin=PURCHASE_ORIGIN,
    created_at=STAMP, updated_at=STAMP,
)
PACKAGE = LessonPackageView(
    id=41, member_id=12, product_id=7, sale_order_id=91, sale_item_id=104,
    name="私教 10 节", total_lessons=10, remaining_lessons=8, reserved_lessons=2,
    valid_from=date(2026, 11, 1), valid_until=None, status="active",
    created_at=STAMP, updated_at=STAMP,
)
PACKAGE_WITH_DEADLINE = LessonPackageView(
    id=42, member_id=12, product_id=7, sale_order_id=91, sale_item_id=105,
    name="限期私教 10 节", total_lessons=10, remaining_lessons=10, reserved_lessons=0,
    valid_from=date(2026, 11, 1), valid_until=date(2027, 5, 1), status="active",
    created_at=STAMP, updated_at=STAMP,
)
VOIDED_PACKAGE = LessonPackageView(
    id=42, member_id=12, product_id=7, sale_order_id=91, sale_item_id=105,
    name="限期私教 10 节", total_lessons=10, remaining_lessons=10, reserved_lessons=0,
    valid_from=date(2026, 11, 1), valid_until=date(2027, 5, 1), status="void",
    created_at=STAMP, updated_at=STAMP,
)
MEMBERSHIP = GymMembershipView(
    member_id=12, business_date=date(2026, 12, 9), is_member=True, eligible_card_ids=(31, 32),
)


class FakeEntitlementLogic:
    """记录调用参数并返回预设结果；设置 error 时抛出业务异常。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view: GymCardView | LessonPackageView | GymMembershipView = DURATION_CARD
        self.card_page = Page(items=[GIFTED_DURATION_CARD, VISIT_CARD], total=2, page=1, page_size=20)
        self.package_page = Page(items=[PACKAGE], total=1, page=1, page_size=20)
        self.membership = MEMBERSHIP

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def list_gym_cards(self, actor: Actor, query: GymCardQuery) -> Page[GymCardView]:
        self.calls.append(("list_cards", actor, query))
        page = Page(
            items=self.card_page.items, total=self.card_page.total,
            page=query.paging.page, page_size=query.paging.page_size,
        )
        return self._reply(page)

    def get_gym_card(self, actor: Actor, gym_card_id: int) -> GymCardView:
        self.calls.append(("get_card", actor, gym_card_id))
        return self._reply(replace(self.view, id=gym_card_id))

    def void_gym_card(self, actor: Actor, gym_card_id: int) -> GymCardView:
        self.calls.append(("void_card", actor, gym_card_id))
        return self._reply(self.view)

    def list_lesson_packages(self, actor: Actor, query: LessonPackageQuery) -> Page[LessonPackageView]:
        self.calls.append(("list_packages", actor, query))
        page = Page(
            items=self.package_page.items, total=self.package_page.total,
            page=query.paging.page, page_size=query.paging.page_size,
        )
        return self._reply(page)

    def get_lesson_package(self, actor: Actor, lesson_package_id: int) -> LessonPackageView:
        self.calls.append(("get_package", actor, lesson_package_id))
        return self._reply(self.view)

    def void_lesson_package(self, actor: Actor, lesson_package_id: int) -> LessonPackageView:
        self.calls.append(("void_package", actor, lesson_package_id))
        return self._reply(self.view)

    def get_gym_membership(self, actor: Actor, member_id: int, business_date: date | None = None) -> GymMembershipView:
        self.calls.append(("membership", actor, member_id, business_date))
        return self._reply(replace(
            self.membership, member_id=member_id,
            business_date=business_date or self.membership.business_date,
        ))


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(entitlements=FakeEntitlementLogic())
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


def logic() -> FakeEntitlementLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.entitlements


def duration_body() -> dict:
    return {
        "kind": "duration", "id": "31", "memberId": "12", "productId": "5",
        "name": "标准年卡", "validDays": 365, "startPolicy": "immediate",
        "validFrom": "2026-11-01", "validUntil": "2027-10-31", "status": "active",
        "origin": {"originKind": "purchase", "saleOrderId": "88", "saleItemId": "101"},
        "createdAt": "2026-11-01T02:00:00Z", "updatedAt": "2026-11-01T02:00:00Z",
    }


def visit_body(card_id: str = "32", status: str = "active") -> dict:
    return {
        "kind": "visit", "id": card_id, "memberId": "12", "productId": "6",
        "name": "30 次卡", "totalEntries": 30, "remainingEntries": 27, "status": status,
        "origin": {"originKind": "purchase", "saleOrderId": "88", "saleItemId": "101"},
        "createdAt": "2026-11-01T02:00:00Z", "updatedAt": "2026-11-01T02:00:00Z",
    }


def package_body(valid_until: str | None, remaining: int = 8, reserved: int = 2) -> dict:
    return {
        "id": "41", "memberId": "12", "productId": "7", "saleOrderId": "91", "saleItemId": "104",
        "name": "私教 10 节", "totalLessons": 10, "remainingLessons": remaining,
        "reservedLessons": reserved, "availableLessons": remaining - reserved,
        "validFrom": "2026-11-01", "validUntil": valid_until, "status": "active",
        "createdAt": "2026-11-01T02:00:00Z", "updatedAt": "2026-11-01T02:00:00Z",
    }


def test_list_gym_cards_maps_query_and_returns_page(client):
    response = client.get(
        "/api/gym-cards?page=2&pageSize=50&memberId=12&kind=duration&status=active"
        "&originKind=gift&validOn=2026-12-09&expiresBefore=2026-12-31",
        headers=auth(RECEPTIONIST),
    )
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "kind": "duration", "id": "33", "memberId": "12", "productId": "5",
                "name": "赠送月卡", "validDays": 30, "startPolicy": "immediate",
                "validFrom": "2026-11-01", "validUntil": "2026-12-01", "status": "active",
                "origin": {
                    "originKind": "gift", "giftGrantId": "15", "triggerSaleOrderId": "88",
                    "triggerSaleItemId": "102", "giftRuleId": "3",
                },
                "createdAt": "2026-11-01T02:00:00Z", "updatedAt": "2026-11-01T02:00:00Z",
            },
            visit_body(),
        ],
        "total": 2, "page": 2, "pageSize": 50,
    }
    name, actor, query = logic().calls[-1]
    assert name == "list_cards" and actor == RECEPTIONIST
    assert query == GymCardQuery(
        member_id=12, kind="duration", status="active", origin_kind="gift",
        valid_on=date(2026, 12, 9), expires_before=date(2026, 12, 31),
        paging=PageRequest(page=2, page_size=50),
    )


def test_list_gym_cards_defaults_to_first_page_without_filters(client):
    response = client.get("/api/gym-cards", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    assert logic().calls[-1][2] == GymCardQuery()


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=x", "page"), ("pageSize=101", "pageSize"),
    ("memberId=abc", "memberId"), ("memberId=01", "memberId"),
    ("memberId=9223372036854775808", "memberId"),
    ("kind=monthly", "kind"), ("status=deleted", "status"), ("originKind=reward", "originKind"),
    ("validOn=2026-13-01", "validOn"), ("validOn=20261101", "validOn"),
    ("expiresBefore=2026-02-30", "expiresBefore"),
])
def test_list_gym_cards_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/gym-cards?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == []


def test_list_gym_cards_requires_login(client):
    response = client.get("/api/gym-cards")
    assert response.status_code == 401
    assert response.json()["action"] == "login"


def test_list_gym_cards_coach_forbidden(client):
    logic().error = PermissionDenied("教练不能查询健身房卡")
    response = client.get("/api/gym-cards", headers=auth(COACH))
    assert response.status_code == 403
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "PermissionDenied"
    assert body["message"] == "教练不能查询健身房卡"


def test_get_gym_card_detail_returns_both_kinds(client):
    logic().view = DURATION_CARD
    response = client.get("/api/gym-cards/31", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json() == duration_body()

    logic().view = GIFTED_DURATION_CARD
    gifted = client.get("/api/gym-cards/33", headers=auth(RECEPTIONIST))
    assert gifted.status_code == 200
    assert gifted.json()["origin"]["originKind"] == "gift"

    logic().view = VISIT_CARD
    visit = client.get("/api/gym-cards/32", headers=auth(ADMIN))
    assert visit.status_code == 200
    assert visit.json() == visit_body()
    assert logic().calls[-1] == ("get_card", ADMIN, 32)


def test_get_gym_card_not_found_and_bigint_path_id(client):
    logic().error = NotFoundError("健身房卡不存在")
    missing = client.get("/api/gym-cards/999", headers=auth(MEMBER))
    assert missing.status_code == 404
    assert missing.json()["action"] == "continue" and missing.json()["errorType"] == "NotFoundError"
    assert missing.json()["message"] == "健身房卡不存在"

    logic().error = None
    found = client.get(f"/api/gym-cards/{BIG_ID}", headers=auth(RECEPTIONIST))
    assert found.status_code == 200 and found.json()["id"] == str(BIG_ID)
    assert logic().calls[-1] == ("get_card", RECEPTIONIST, BIG_ID)


def test_get_gym_card_coach_forbidden(client):
    logic().error = PermissionDenied("教练不能查询健身房卡")
    response = client.get("/api/gym-cards/31", headers=auth(COACH))
    assert response.status_code == 403
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "PermissionDenied"
    assert body["message"] == "教练不能查询健身房卡"


@pytest.mark.parametrize("card_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_gym_card_path_id_is_rejected_before_logic(client, card_id):
    for response in (
        client.get(f"/api/gym-cards/{card_id}", headers=auth(RECEPTIONIST)),
        client.post(f"/api/gym-cards/{card_id}/void", headers=auth(ADMIN)),
    ):
        assert response.status_code == 422
        assert response.json()["fields"] == ["gym_card_id"]
    assert logic().calls == []


def test_void_gym_card_admin_ok(client):
    logic().view = VOIDED_VISIT_CARD
    response = client.post("/api/gym-cards/32/void", headers=auth(ADMIN))
    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "visit" and body["status"] == "void"
    assert logic().calls[-1] == ("void_card", ADMIN, 32)


@pytest.mark.parametrize("actor", [MEMBER, RECEPTIONIST, COACH])
def test_void_gym_card_non_admin_forbidden(client, actor):
    logic().error = PermissionDenied("当前角色不能作废健身房卡")
    response = client.post("/api/gym-cards/32/void", headers=auth(actor))
    assert response.status_code == 403
    assert response.json()["errorType"] == "PermissionDenied"


def test_void_gym_card_invalid_state_conflict(client):
    logic().error = InvalidState("健身房卡当前状态不允许作废")
    response = client.post("/api/gym-cards/32/void", headers=auth(ADMIN))
    assert response.status_code == 409
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "InvalidState"
    assert body["message"] == "健身房卡当前状态不允许作废"


def test_void_gym_card_not_found(client):
    logic().error = NotFoundError("健身房卡不存在")
    response = client.post("/api/gym-cards/999/void", headers=auth(ADMIN))
    assert response.status_code == 404
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "NotFoundError"
    assert body["message"] == "健身房卡不存在"


def test_void_gym_card_outcome_unknown_verify(client):
    logic().error = OutcomeUnknownError("提交结果未知", record_id=32)
    response = client.post("/api/gym-cards/32/void", headers=auth(ADMIN))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["recordId"] == "32"


def test_list_lesson_packages_maps_query(client):
    response = client.get(
        "/api/lesson-packages?page=3&pageSize=10&memberId=12&status=active"
        "&validOn=2026-12-09&expiresBefore=2027-01-01&availableLessonsAtMost=2",
        headers=auth(RECEPTIONIST),
    )
    assert response.status_code == 200
    assert response.json() == {
        "items": [package_body(None)], "total": 1, "page": 3, "pageSize": 10,
    }
    name, actor, query = logic().calls[-1]
    assert name == "list_packages" and actor == RECEPTIONIST
    assert query == LessonPackageQuery(
        member_id=12, status="active", valid_on=date(2026, 12, 9),
        expires_before=date(2027, 1, 1), available_lessons_at_most=2,
        paging=PageRequest(page=3, page_size=10),
    )


@pytest.mark.parametrize(("query", "field"), [
    ("memberId=abc", "memberId"), ("status=deleted", "status"),
    ("validOn=2026-13-01", "validOn"), ("expiresBefore=x", "expiresBefore"),
    ("availableLessonsAtMost=-1", "availableLessonsAtMost"),
    ("availableLessonsAtMost=x", "availableLessonsAtMost"),
])
def test_list_lesson_packages_rejects_invalid_query_parameters(client, query, field):
    response = client.get(f"/api/lesson-packages?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    assert response.json()["fields"] == [field]
    assert logic().calls == []


def test_list_lesson_packages_requires_login(client):
    response = client.get("/api/lesson-packages")
    assert response.status_code == 401
    assert response.json()["action"] == "login"


def test_list_lesson_packages_coach_forbidden(client):
    logic().error = PermissionDenied("教练不能查询课包")
    response = client.get("/api/lesson-packages", headers=auth(COACH))
    assert response.status_code == 403
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "PermissionDenied"
    assert body["message"] == "教练不能查询课包"


def test_get_lesson_package_detail_with_and_without_deadline(client):
    logic().view = PACKAGE
    response = client.get("/api/lesson-packages/41", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json() == package_body(None)
    assert response.json()["availableLessons"] == 6

    logic().view = PACKAGE_WITH_DEADLINE
    deadline = client.get("/api/lesson-packages/42", headers=auth(ADMIN))
    assert deadline.status_code == 200
    assert deadline.json()["validUntil"] == "2027-05-01"
    assert deadline.json()["availableLessons"] == 10
    assert logic().calls[-1] == ("get_package", ADMIN, 42)


@pytest.mark.parametrize("package_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_lesson_package_path_id_is_rejected_before_logic(client, package_id):
    for response in (
        client.get(f"/api/lesson-packages/{package_id}", headers=auth(RECEPTIONIST)),
        client.post(f"/api/lesson-packages/{package_id}/void", headers=auth(ADMIN)),
    ):
        assert response.status_code == 422
        assert response.json()["fields"] == ["lesson_package_id"]
    assert logic().calls == []


def test_void_lesson_package_admin_ok_and_invalid_state_conflict(client):
    logic().view = VOIDED_PACKAGE
    done = client.post("/api/lesson-packages/42/void", headers=auth(ADMIN))
    assert done.status_code == 200
    assert done.json()["status"] == "void"
    assert logic().calls[-1] == ("void_package", ADMIN, 42)

    logic().error = InvalidState("课包尚有预约占用的课节，不能作废")
    conflict = client.post("/api/lesson-packages/42/void", headers=auth(ADMIN))
    assert conflict.status_code == 409
    body = conflict.json()
    assert body["action"] == "continue" and body["errorType"] == "InvalidState"
    assert body["message"] == "课包尚有预约占用的课节，不能作废"


def test_get_lesson_package_coach_forbidden_and_not_found(client):
    logic().error = PermissionDenied("教练不能查询课包")
    denied = client.get("/api/lesson-packages/41", headers=auth(COACH))
    assert denied.status_code == 403
    body = denied.json()
    assert body["action"] == "continue" and body["errorType"] == "PermissionDenied"
    assert body["message"] == "教练不能查询课包"

    logic().error = NotFoundError("课包不存在")
    missing = client.get("/api/lesson-packages/999", headers=auth(MEMBER))
    assert missing.status_code == 404
    assert missing.json()["action"] == "continue" and missing.json()["errorType"] == "NotFoundError"
    assert missing.json()["message"] == "课包不存在"


def test_void_lesson_package_not_found(client):
    logic().error = NotFoundError("课包不存在")
    response = client.post("/api/lesson-packages/999/void", headers=auth(ADMIN))
    assert response.status_code == 404
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "NotFoundError"
    assert body["message"] == "课包不存在"


def test_void_lesson_package_non_admin_forbidden(client):
    logic().error = PermissionDenied("当前角色不能作废课包")
    response = client.post("/api/lesson-packages/42/void", headers=auth(RECEPTIONIST))
    assert response.status_code == 403
    assert response.json()["errorType"] == "PermissionDenied"


def test_void_lesson_package_outcome_unknown_verify(client):
    logic().error = OutcomeUnknownError("提交结果未知", record_id=42)
    response = client.post("/api/lesson-packages/42/void", headers=auth(ADMIN))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["recordId"] == "42"


def test_gym_membership_with_and_without_business_date(client):
    response = client.get("/api/members/12/gym-membership", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json() == {
        "memberId": "12", "businessDate": "2026-12-09", "isMember": True,
        "eligibleCardIds": ["31", "32"],
    }
    assert logic().calls[-1] == ("membership", RECEPTIONIST, 12, None)

    with_date = client.get(
        "/api/members/12/gym-membership?businessDate=2026-12-25", headers=auth(ADMIN),
    )
    assert with_date.status_code == 200
    assert with_date.json()["businessDate"] == "2026-12-25"
    assert logic().calls[-1] == ("membership", ADMIN, 12, date(2026, 12, 25))


def test_gym_membership_rejects_invalid_business_date(client):
    response = client.get(
        "/api/members/12/gym-membership?businessDate=2026-13-01", headers=auth(RECEPTIONIST),
    )
    assert response.status_code == 422
    assert response.json()["fields"] == ["businessDate"]
    assert logic().calls == []


def test_gym_membership_forbidden_and_not_found(client):
    logic().error = PermissionDenied("教练不能查询会员资格")
    denied = client.get("/api/members/12/gym-membership", headers=auth(COACH))
    assert denied.status_code == 403
    assert denied.json()["message"] == "教练不能查询会员资格"

    logic().error = NotFoundError("会员档案不存在")
    missing = client.get("/api/members/999/gym-membership", headers=auth(MEMBER))
    assert missing.status_code == 404
    assert missing.json()["message"] == "会员档案不存在"


def test_gym_membership_storage_error_exits(client):
    logic().error = StorageError("查询会员资格失败")
    response = client.get("/api/members/12/gym-membership", headers=auth(RECEPTIONIST))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "exit" and body["errorType"] == "StorageError"
