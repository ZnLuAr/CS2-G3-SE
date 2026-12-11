"""SalesService 单元测试：校验、权限、幂等回放、日期接续与查询范围。

仓储与幂等记录用替身对象替换；真实 SQL 与约束由 MySQL 集成用例验证。
"""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

import src.services.sales_service as sales_service_module
from src.errors import StorageError
from src.errors.business import (
    ConflictError,
    InvalidInputError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
)
from src.models.contracts import (
    Actor,
    DateWindow,
    DurationGymCardView,
    GiftedGymCardOriginView,
    GymCardSaleInput,
    LessonPackageSaleInput,
    LessonPackageView,
    PageRequest,
    PaymentView,
    PurchasedGymCardOriginView,
    SaleOrderDetailView,
    SaleOrderQuery,
    SaleOrderView,
    SaleItemView,
    VisitGymCardView,
)
from src.models.gift_grant import GiftGrant
from src.models.gym_card import DurationGymCard, GymCard, GymCardAggregate
from src.models.lesson_package import LessonPackage
from src.models.member import Member
from src.models.operation import OperationRecord
from src.models.sale_item import SaleItem
from src.models.sale_order import SaleOrder, SaleOrderAggregate
from src.services.sales_service import SalesService, normalize_request_id

REQUEST_ID = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"
NOW = datetime(2026, 12, 8, 3, 0, 0, tzinfo=timezone.utc)
TODAY = date(2026, 12, 8)


def _actor(role="receptionist", account_id=10, member_id=None):
    return Actor(account_id=account_id, role=role, member_id=member_id, coach_id=None)


def _member(member_id=7, status="active"):
    return Member(
        id=member_id, name="张三", phone=None, status=status,
        archived_at=None, created_at=NOW, updated_at=NOW,
    )


def _card_root(card_id=101, product_id=1, purchase_sale_item_id=500, gift_grant_id=None):
    return GymCard(
        id=card_id, member_id=7, product_id=product_id, kind="duration",
        purchase_sale_item_id=purchase_sale_item_id, gift_grant_id=gift_grant_id,
        name="年卡", status="active", created_at=NOW, updated_at=NOW,
    )


def _purchased_card(card_id=101, product_id=1, sale_item_id=500, valid_until=TODAY):
    card = _card_root(card_id=card_id, product_id=product_id, purchase_sale_item_id=sale_item_id)
    duration = DurationGymCard(
        gym_card_id=card_id, member_id=7, kind="duration",
        valid_days=365, start_policy="immediate",
        valid_from=TODAY, valid_until=valid_until,
    )
    origin = PurchasedGymCardOriginView(sale_order_id=900, sale_item_id=sale_item_id)
    return GymCardAggregate(card=card, duration=duration, visit=None, origin=origin)


def _order(order_id=900, kind="gym_card", member_id=7, operator_id=10,
           total_amount=Decimal("1999.00")):
    return SaleOrder(
        id=order_id, member_id=member_id, kind=kind,
        total_amount=total_amount, sold_at=NOW, operator_id=operator_id,
        created_at=NOW,
    )


def _item(item_id=500, order_id=900, kind="gym_card", product_name="年卡"):
    return SaleItem(
        id=item_id, sale_order_id=order_id, member_id=7, kind=kind,
        product_name=product_name, quantity=1,
        unit_price=Decimal("1999.00"), line_amount=Decimal("1999.00"),
    )


def _payment(order_id=900):
    return PaymentView(
        id=600, sale_order_id=order_id, member_id=7, member_name="张三",
        amount=Decimal("1999.00"), method="cash", paid_at=NOW,
        operator_id=10, operator_name="前台一号",
    )


def _package(package_id=700, sale_item_id=501, valid_until=None):
    return LessonPackage(
        id=package_id, member_id=7, product_id=4,
        purchase_sale_item_id=sale_item_id, name="私教课包",
        total_lessons=10, remaining_lessons=10, reserved_lessons=0,
        available_lessons=10, valid_from=TODAY, valid_until=valid_until,
        status="active", created_at=NOW, updated_at=NOW,
    )


def _grant(grant_id=300, sale_item_id=501, sequence=1):
    return GiftGrant(
        id=grant_id, trigger_sale_item_id=sale_item_id, trigger_product_id=4,
        gift_rule_id=2, member_id=7, reward_gym_card_product_id=8,
        gift_rule_version=1, activation_policy="immediate",
        reward_product_name="赠卡", reward_valid_days=30,
        sequence=sequence, granted_at=NOW, created_at=NOW,
    )


def _gifted_card(card_id=102, grant_id=300, sale_item_id=501, valid_from=TODAY):
    card = _card_root(
        card_id=card_id, product_id=8, purchase_sale_item_id=None, gift_grant_id=grant_id,
    )
    card = GymCard(
        id=card_id, member_id=7, product_id=8, kind="duration",
        purchase_sale_item_id=None, gift_grant_id=grant_id,
        name="赠卡", status="active", created_at=NOW, updated_at=NOW,
    )
    duration = DurationGymCard(
        gym_card_id=card_id, member_id=7, kind="duration",
        valid_days=30, start_policy="immediate",
        valid_from=valid_from, valid_until=valid_from + timedelta(days=30),
    )
    origin = GiftedGymCardOriginView(
        gift_grant_id=grant_id, trigger_sale_order_id=900,
        trigger_sale_item_id=sale_item_id, gift_rule_id=2,
    )
    return GymCardAggregate(card=card, duration=duration, visit=None, origin=origin)


def _record(operation="sell_gym_card", actor_id=10, payload_hash="a" * 64, result_id=900):
    return OperationRecord(
        id=1, request_id=REQUEST_ID, actor_id=actor_id, operation=operation,
        payload_hash=payload_hash, result_id=result_id, created_at=NOW,
    )


class _FakeAuth:
    def __init__(self, *, actor=None, error=None):
        self.calls = 0
        self._actor = actor
        self._error = error

    def verify_actor(self, session, actor):
        self.calls += 1
        if self._error is not None:
            raise self._error
        return self._actor if self._actor is not None else actor


class _FakeOperationRepo:
    instances = []
    existing = None
    created: list[dict] = []

    def __init__(self, session):
        self._session = session
        _FakeOperationRepo.instances.append(self)

    def get_by_request(self, request_id):
        return _FakeOperationRepo.existing

    def get_by_request_for_update(self, request_id):
        return _FakeOperationRepo.locked

    def create(self, **kwargs):
        _FakeOperationRepo.created.append(kwargs)
        return kwargs


_FakeOperationRepo.locked = None


class _FakeMemberRepo:
    instances = []
    rows: dict[int, Member] = {}

    def __init__(self, session):
        self._session = session
        _FakeMemberRepo.instances.append(self)

    def lock(self, member_id):
        return _FakeMemberRepo.rows.get(member_id)


class _FakeSaleOrderRepo:
    instances = []
    detail: SaleOrderAggregate | None = None
    detail_error: Exception | None = None
    detail_calls: list[int] = []
    order: SaleOrder | None = None
    list_result: tuple[list[SaleOrder], int] = ([], 0)
    last_query = None

    def __init__(self, session):
        self._session = session
        _FakeSaleOrderRepo.instances.append(self)

    def create(self, **kwargs):
        _FakeSaleOrderRepo.created.append(kwargs)
        return _order(kind=kwargs["kind"], total_amount=kwargs["total_amount"])

    def get(self, order_id):
        return _FakeSaleOrderRepo.order

    def get_detail(self, order_id):
        _FakeSaleOrderRepo.detail_calls.append(order_id)
        if _FakeSaleOrderRepo.detail_error is not None:
            raise _FakeSaleOrderRepo.detail_error
        return _FakeSaleOrderRepo.detail

    def list(self, query):
        _FakeSaleOrderRepo.last_query = query
        return _FakeSaleOrderRepo.list_result


_FakeSaleOrderRepo.created = []


class _FakeSaleItemRepo:
    created: list[tuple[str, tuple]] = []

    def __init__(self, session):
        self._session = session

    def create_gym_card_item(self, *args):
        _FakeSaleItemRepo.created.append(("gym_card", args))
        return _item()

    def create_lesson_package_item(self, *args):
        _FakeSaleItemRepo.created.append(("lesson_package", args))
        return _item(item_id=501, kind="lesson_package", product_name="私教课包")


class _FakeGymCardRepo:
    instances = []
    created: list = []
    latest_term_end: date | None = None
    calls: list[str] = []

    def __init__(self, session):
        self._session = session
        _FakeGymCardRepo.instances.append(self)

    def lock_member_duration_cards_affecting_start(self, member_id):
        _FakeGymCardRepo.calls.append("lock_member_duration_cards_affecting_start")
        return []

    def latest_term_end_locked(self, member_id):
        _FakeGymCardRepo.calls.append("latest_term_end_locked")
        return _FakeGymCardRepo.latest_term_end

    def create_purchased_duration(self, data):
        _FakeGymCardRepo.created.append(data)
        # 与真实仓储一致：回读聚合反映写入的日期与条款，而不是替身预设值。
        card = GymCard(
            id=101, member_id=data.member_id, product_id=data.product_id,
            kind="duration", purchase_sale_item_id=data.purchase_sale_item_id,
            gift_grant_id=None, name=data.name, status=data.status,
            created_at=NOW, updated_at=NOW,
        )
        duration = DurationGymCard(
            gym_card_id=101, member_id=data.member_id, kind="duration",
            valid_days=data.valid_days, start_policy=data.start_policy,
            valid_from=data.valid_from, valid_until=data.valid_until,
        )
        origin = PurchasedGymCardOriginView(
            sale_order_id=900, sale_item_id=data.purchase_sale_item_id,
        )
        return GymCardAggregate(card=card, duration=duration, visit=None, origin=origin)

    def create_purchased_visit(self, data):
        _FakeGymCardRepo.created.append(data)
        card = _card_root(card_id=101, product_id=2, purchase_sale_item_id=500)
        from src.models.gym_card import VisitGymCard

        visit = VisitGymCard(
            gym_card_id=101, member_id=7, kind="visit",
            total_entries=data.total_entries, remaining_entries=data.remaining_entries,
        )
        origin = PurchasedGymCardOriginView(sale_order_id=900, sale_item_id=500)
        return GymCardAggregate(card=card, duration=None, visit=visit, origin=origin)

    def create_gifted_duration(self, data):
        _FakeGymCardRepo.created.append(data)
        return _gifted_card(
            card_id=102 + len(_FakeGymCardRepo.created),
            grant_id=data.gift_grant_id, valid_from=data.valid_from,
        )


class _FakePaymentRepo:
    created: list[dict] = []

    def __init__(self, session):
        self._session = session

    def create(self, **kwargs):
        _FakePaymentRepo.created.append(kwargs)
        return _payment()


class _FakeGymCardProductRepo:
    root = None
    duration = None
    visit = None

    def __init__(self, session):
        self._session = session

    def lock(self, product_id):
        return _FakeGymCardProductRepo.root

    def lock_duration(self, product_id):
        return _FakeGymCardProductRepo.duration

    def lock_visit(self, product_id):
        return _FakeGymCardProductRepo.visit


class _FakeLessonPackageProductRepo:
    product = None

    def __init__(self, session):
        self._session = session

    def lock(self, product_id):
        return _FakeLessonPackageProductRepo.product


class _FakeLessonPackageGiftRuleRepo:
    rule = None

    def __init__(self, session):
        self._session = session

    def lock_active_for_trigger(self, trigger_product_id):
        return _FakeLessonPackageGiftRuleRepo.rule


class _FakeLessonPackageRepo:
    created: list = []

    def __init__(self, session):
        self._session = session

    def create(self, data):
        _FakeLessonPackageRepo.created.append(data)
        return _package(valid_until=data.valid_until)


class _FakeGiftGrantRepo:
    created: list[dict] = []

    def __init__(self, session):
        self._session = session

    def create(self, **kwargs):
        grant_id = 300 + len(_FakeGiftGrantRepo.created)
        _FakeGiftGrantRepo.created.append({**kwargs, "grant_id": grant_id})
        return _grant(grant_id=grant_id, sequence=kwargs["sequence"])


class SalesServiceTestBase(unittest.TestCase):
    """替身装配基类：__init__ 里逐项清空类状态，用例之间不串数据。"""

    def setUp(self):
        _FakeOperationRepo.instances.clear()
        _FakeOperationRepo.existing = None
        _FakeOperationRepo.locked = None
        _FakeOperationRepo.created.clear()
        _FakeMemberRepo.instances.clear()
        _FakeMemberRepo.rows.clear()
        _FakeSaleOrderRepo.instances.clear()
        _FakeSaleOrderRepo.detail = None
        _FakeSaleOrderRepo.detail_error = None
        _FakeSaleOrderRepo.detail_calls.clear()
        _FakeSaleOrderRepo.order = None
        _FakeSaleOrderRepo.list_result = ([], 0)
        _FakeSaleOrderRepo.last_query = None
        _FakeSaleOrderRepo.created.clear()
        _FakeSaleItemRepo.created.clear()
        _FakeGymCardRepo.instances.clear()
        _FakeGymCardRepo.created.clear()
        _FakeGymCardRepo.latest_term_end = None
        _FakeGymCardRepo.calls.clear()
        _FakePaymentRepo.created.clear()
        _FakeLessonPackageProductRepo.product = None
        _FakeLessonPackageGiftRuleRepo.rule = None
        _FakeLessonPackageRepo.created.clear()
        _FakeGiftGrantRepo.created.clear()
        _FakeGymCardProductRepo.root = None
        _FakeGymCardProductRepo.duration = None
        _FakeGymCardProductRepo.visit = None

        self._patches = [
            patch.object(sales_service_module, "OperationRepository", _FakeOperationRepo),
            patch.object(sales_service_module, "MemberRepository", _FakeMemberRepo),
            patch.object(sales_service_module, "SaleOrderRepository", _FakeSaleOrderRepo),
            patch.object(sales_service_module, "SaleItemRepository", _FakeSaleItemRepo),
            patch.object(sales_service_module, "GymCardRepository", _FakeGymCardRepo),
            patch.object(sales_service_module, "PaymentRepository", _FakePaymentRepo),
            patch.object(sales_service_module, "GymCardProductRepository", _FakeGymCardProductRepo),
            patch.object(sales_service_module, "LessonPackageProductRepository", _FakeLessonPackageProductRepo),
            patch.object(sales_service_module, "LessonPackageGiftRuleRepository", _FakeLessonPackageGiftRuleRepo),
            patch.object(sales_service_module, "LessonPackageRepository", _FakeLessonPackageRepo),
            patch.object(sales_service_module, "GiftGrantRepository", _FakeGiftGrantRepo),
            patch.object(sales_service_module, "datetime", _FrozenDateTime),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def _service(self):
        return SalesService(_FakeAuth(), timezone_name="Asia/Shanghai")


class _FrozenDateTime(datetime):
    """固定时刻的 datetime 替身：now() 恒返回 NOW，其余行为不变。"""

    @classmethod
    def now(cls, tz=None):
        return NOW


def _gym_card_product(duration=None, visit=None):
    """构造一个在售的卡产品根行与条款子行（duration/visit 二选一）。"""
    from src.models.gym_card_product import GymCardProduct

    root = GymCardProduct(
        id=1, kind="duration" if duration is not None else "visit",
        name="年卡", price=Decimal("1999.00"), is_sale_enabled=True,
        created_at=NOW, updated_at=NOW,
    )
    return root, duration, visit


def _lesson_product(lesson_credits=10, valid_days=90):
    from src.models.lesson_package_product import LessonPackageProduct

    return LessonPackageProduct(
        id=4, name="私教课包", price=Decimal("3000.00"),
        lesson_credits=lesson_credits, valid_days=valid_days,
        is_sale_enabled=True, created_at=NOW, updated_at=NOW,
    )


def _gift_rule(activation_policy="immediate", reward_quantity=1, version=3):
    from src.models.lesson_package_gift_rule import LessonPackageGiftRule

    return LessonPackageGiftRule(
        id=2, trigger_product_id=4, active_trigger_product_id=4,
        reward_gym_card_product_id=8, reward_quantity=reward_quantity,
        activation_policy=activation_policy, version=version,
        is_active=True, created_at=NOW, updated_at=NOW,
    )


def _duration_terms(valid_days=365, start_policy="immediate", is_gift_enabled=False):
    from src.models.gym_card_product import DurationGymCardProduct

    return DurationGymCardProduct(
        product_id=1, kind="duration", valid_days=valid_days,
        start_policy=start_policy, is_gift_enabled=is_gift_enabled,
    )


def _hash_of(payload: dict) -> str:
    import hashlib
    import json

    return hashlib.sha256(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()


class SellGymCardServiceTests(SalesServiceTestBase):
    def _sell(self, actor=None, data=None, request_id=REQUEST_ID,
              member=True, product=True):
        # 用例提前放进替身的行（归档会员、停售产品）优先，助手只补缺省值；
        # member/product 传 False 时保持缺失，供不存在路径的用例使用。
        if member and 7 not in _FakeMemberRepo.rows:
            _FakeMemberRepo.rows[7] = _member()
        if product and _FakeGymCardProductRepo.root is None:
            root, duration, _ = _gym_card_product(duration=_duration_terms())
            _FakeGymCardProductRepo.root = root
            _FakeGymCardProductRepo.duration = duration
        return self._service().sell_gym_card(
            None,
            actor if actor is not None else _actor(),
            data if data is not None else GymCardSaleInput(
                member_id=7, gym_card_product_id=1, method="cash",
            ),
            request_id,
        )

    def _stub_replayable_order(self):
        # 可回放的完整售卡订单：回放核对通过后按它组装结果，不再写任何行。
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(), items=(_item(),), payment=_payment(),
            gym_cards=(_purchased_card(),), lesson_packages=(), gift_grants=(),
        )

    def test_sell_gym_card_creates_single_order_item_payment_and_card(self):
        view = self._sell()

        self.assertIsInstance(view.order, SaleOrderView)
        self.assertEqual(view.order.id, 900)
        self.assertEqual(view.order.total_amount, Decimal("1999.00"))
        self.assertEqual(view.order.sold_at, NOW)
        self.assertIsInstance(view.item, SaleItemView)
        self.assertEqual(view.item.product_id, 1)
        self.assertEqual(view.item.product_name, "年卡")
        self.assertIsInstance(view.payment, PaymentView)
        self.assertEqual(view.payment.amount, Decimal("1999.00"))
        self.assertIsInstance(view.card, DurationGymCardView)
        self.assertEqual(view.card.origin.sale_order_id, 900)
        # 四类各写一次；金额同源：订单、项目与收款都是产品行价格。
        self.assertEqual(len(_FakeSaleOrderRepo.created), 1)
        self.assertEqual(len(_FakeSaleItemRepo.created), 1)
        self.assertEqual(len(_FakePaymentRepo.created), 1)
        self.assertEqual(len(_FakeGymCardRepo.created), 1)
        self.assertEqual(_FakeSaleOrderRepo.created[0]["total_amount"], Decimal("1999.00"))
        self.assertEqual(_FakePaymentRepo.created[0]["amount"], Decimal("1999.00"))
        # 回读不再联表会员：姓名由本事务锁定的会员行传入。
        self.assertEqual(_FakePaymentRepo.created[0]["member_name"], "张三")
        # 幂等记录与业务写入同事务，操作名与结果编号齐全。
        self.assertEqual(len(_FakeOperationRepo.created), 1)
        record = _FakeOperationRepo.created[0]
        self.assertEqual(record["operation"], "sell_gym_card")
        self.assertEqual(record["result_id"], 900)
        self.assertEqual(record["payload_hash"], _hash_of(
            {"member_id": 7, "gym_card_product_id": 1, "method": "cash"},
        ))

    def test_member_role_cannot_sell(self):
        with self.assertRaises(PermissionDenied):
            self._sell(actor=_actor(role="member", member_id=7))
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_coach_role_cannot_sell(self):
        with self.assertRaises(PermissionDenied):
            self._sell(actor=_actor(role="coach"))
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_invalid_input_rejected(self):
        cases = [
            GymCardSaleInput(member_id=0, gym_card_product_id=1, method="cash"),
            GymCardSaleInput(member_id=True, gym_card_product_id=1, method="cash"),
            GymCardSaleInput(member_id=7, gym_card_product_id=0, method="cash"),
            GymCardSaleInput(member_id=7, gym_card_product_id=1, method="wechat"),
        ]
        for data in cases:
            with self.subTest(data=data), self.assertRaises(InvalidInputError):
                self._sell(data=data)
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_missing_member_raises_not_found(self):
        _FakeMemberRepo.rows.clear()
        with self.assertRaises(NotFoundError):
            self._sell(member=False)
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_archived_member_rejected(self):
        _FakeMemberRepo.rows[7] = _member(status="archived")
        root, duration, _ = _gym_card_product(duration=_duration_terms())
        _FakeGymCardProductRepo.root = root
        _FakeGymCardProductRepo.duration = duration
        with self.assertRaises(InvalidState):
            self._sell()
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_product_not_found_raises(self):
        with self.assertRaises(NotFoundError):
            self._sell(product=False)
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_sale_disabled_product_rejected(self):
        from src.models.gym_card_product import GymCardProduct

        _FakeMemberRepo.rows[7] = _member()
        root = GymCardProduct(
            id=1, kind="duration", name="年卡", price=Decimal("1999.00"),
            is_sale_enabled=False, created_at=NOW, updated_at=NOW,
        )
        _FakeGymCardProductRepo.root = root
        _FakeGymCardProductRepo.duration = _duration_terms()
        with self.assertRaises(InvalidState):
            self._sell()
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_immediate_starts_today(self):
        view = self._sell()
        card = view.card
        self.assertEqual(card.valid_from, TODAY)
        self.assertEqual(card.valid_until, TODAY + timedelta(days=365))
        # immediate 不进入日期接续，两个接续方法都没有被调用。
        self.assertEqual(_FakeGymCardRepo.calls, [])

    def test_append_without_existing_cards_starts_today(self):
        _FakeMemberRepo.rows[7] = _member()
        root, duration, _ = _gym_card_product(
            duration=_duration_terms(start_policy="append"),
        )
        _FakeGymCardProductRepo.root = root
        _FakeGymCardProductRepo.duration = duration
        view = self._service().sell_gym_card(
            None, _actor(),
            GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
            REQUEST_ID,
        )

        self.assertEqual(view.card.valid_from, TODAY)
        # append 先锁全部未作废期限卡，再读最大到期日。
        self.assertEqual(_FakeGymCardRepo.calls, [
            "lock_member_duration_cards_affecting_start",
            "latest_term_end_locked",
        ])

    def test_append_starts_after_latest_term_end(self):
        _FakeMemberRepo.rows[7] = _member()
        root, duration, _ = _gym_card_product(
            duration=_duration_terms(start_policy="append"),
        )
        _FakeGymCardProductRepo.root = root
        _FakeGymCardProductRepo.duration = duration
        _FakeGymCardRepo.latest_term_end = date(2026, 12, 31)
        view = self._service().sell_gym_card(
            None, _actor(),
            GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
            REQUEST_ID,
        )

        # 例 2：从会员当前最大到期日接起，有效期不含开始当天已计的天。
        self.assertEqual(view.card.valid_from, date(2026, 12, 31))
        self.assertEqual(view.card.valid_until, date(2027, 12, 31))

    def test_visit_card_skips_term_query(self):
        from src.models.gym_card_product import VisitGymCardProduct

        _FakeMemberRepo.rows[7] = _member()
        root, _, visit = _gym_card_product(visit=VisitGymCardProduct(
            product_id=1, kind="visit", total_entries=20,
        ))
        _FakeGymCardProductRepo.root = root
        _FakeGymCardProductRepo.visit = visit
        view = self._service().sell_gym_card(
            None, _actor(),
            GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
            REQUEST_ID,
        )

        self.assertIsInstance(view.card, VisitGymCardView)
        self.assertEqual(view.card.total_entries, 20)
        self.assertEqual(view.card.remaining_entries, 20)
        # 次卡不进入日期接续，两个接续方法都没有被调用。
        self.assertEqual(_FakeGymCardRepo.calls, [])
        self.assertEqual(_FakePaymentRepo.created[0]["member_name"], "张三")

    def test_duration_card_valid_days_overflow_raises_storage_error(self):
        """期限卡的有效天数大到日期加法溢出：按存储错误拒绝，不抛未归类的 OverflowError。"""
        _FakeMemberRepo.rows[7] = _member()
        root, duration, _ = _gym_card_product(
            duration=_duration_terms(valid_days=2_000_000_000),
        )
        _FakeGymCardProductRepo.root = root
        _FakeGymCardProductRepo.duration = duration

        with self.assertRaises(StorageError) as ctx:
            self._sell()

        self.assertEqual(ctx.exception.message, "产品的有效期天数超出可表示的日期范围")

    def test_precheck_hit_replays_without_writes(self):
        _FakeMemberRepo.rows[7] = _member()
        card = _purchased_card()
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(), items=(_item(),), payment=_payment(),
            gym_cards=(card,), lesson_packages=(), gift_grants=(),
        )
        _FakeOperationRepo.existing = _record(
            payload_hash=_hash_of({"member_id": 7, "gym_card_product_id": 1, "method": "cash"}),
        )
        view = self._sell()

        self.assertEqual(view.order.id, 900)
        # 预查命中直接回放：不再写任何行，也不再走会员与产品锁定。
        self.assertEqual(_FakeSaleOrderRepo.created, [])
        self.assertEqual(_FakeMemberRepo.instances, [])
        self.assertEqual(_FakeOperationRepo.created, [])
        self.assertEqual(_FakePaymentRepo.created, [])

    def test_locked_recheck_replays_after_locks(self):
        _FakeMemberRepo.rows[7] = _member()
        root, duration, _ = _gym_card_product(duration=_duration_terms(start_policy="append"))
        _FakeGymCardProductRepo.root = root
        _FakeGymCardProductRepo.duration = duration
        card = _purchased_card()
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(), items=(_item(),), payment=_payment(),
            gym_cards=(card,), lesson_packages=(), gift_grants=(),
        )
        _FakeOperationRepo.locked = _record(
            payload_hash=_hash_of({"member_id": 7, "gym_card_product_id": 1, "method": "cash"}),
        )
        view = self._service().sell_gym_card(
            None, _actor(),
            GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
            REQUEST_ID,
        )

        self.assertEqual(view.order.id, 900)
        # 锁定复核在业务锁之后：此时命中即回放，不再写新行。
        self.assertEqual(_FakeSaleOrderRepo.created, [])
        self.assertEqual(_FakeGymCardRepo.created, [])
        self.assertEqual(_FakeOperationRepo.created, [])
        self.assertEqual(_FakePaymentRepo.created, [])

    def test_replay_conflict_on_different_payload(self):
        _FakeMemberRepo.rows[7] = _member()
        _FakeOperationRepo.existing = _record(payload_hash="b" * 64)
        with self.assertRaises(ConflictError):
            self._sell()
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_replay_conflict_on_different_actor(self):
        # 摘要与原请求相同，只换操作者，并备好可回放的完整订单：
        # 去掉操作者判断时会回放原订单而不是抛冲突，用例在这里失败。
        _FakeMemberRepo.rows[7] = _member()
        self._stub_replayable_order()
        _FakeOperationRepo.existing = _record(
            actor_id=99,
            payload_hash=_hash_of({"member_id": 7, "gym_card_product_id": 1, "method": "cash"}),
        )
        with self.assertRaises(ConflictError):
            self._sell()
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_replay_conflict_on_operation_mismatch(self):
        # 摘要与原请求相同，只换操作名：去掉操作名判断时会回放原订单而不是抛冲突。
        _FakeMemberRepo.rows[7] = _member()
        self._stub_replayable_order()
        _FakeOperationRepo.existing = _record(
            operation="sell_lesson_package",
            payload_hash=_hash_of({"member_id": 7, "gym_card_product_id": 1, "method": "cash"}),
        )
        with self.assertRaises(ConflictError):
            self._sell()
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_replay_missing_order_raises_storage_error(self):
        _FakeMemberRepo.rows[7] = _member()
        _FakeSaleOrderRepo.detail = None
        _FakeOperationRepo.existing = _record(
            payload_hash=_hash_of({"member_id": 7, "gym_card_product_id": 1, "method": "cash"}),
        )
        with self.assertRaises(StorageError):
            self._sell()


class SellLessonPackageServiceTests(SalesServiceTestBase):
    def _sell(self, *, actor=None, data=None, request_id=REQUEST_ID):
        # 用例提前放进替身的行（无期限产品、赠卡规则）优先，助手只补缺省值。
        if 7 not in _FakeMemberRepo.rows:
            _FakeMemberRepo.rows[7] = _member()
        if _FakeLessonPackageProductRepo.product is None:
            _FakeLessonPackageProductRepo.product = _lesson_product()
        return self._service().sell_lesson_package(
            None,
            actor if actor is not None else _actor(),
            data if data is not None else LessonPackageSaleInput(
                member_id=7, lesson_package_product_id=4, method="card",
            ),
            request_id,
        )

    def _stub_replayable_order(self):
        # 可回放的完整售课包订单：一张购买项、一条赠送记录与一张赠卡。
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(kind="lesson_package"),
            items=(_item(item_id=501, kind="lesson_package"),),
            payment=_payment(), gym_cards=(_gifted_card(),),
            lesson_packages=(_package(),), gift_grants=(_grant(),),
        )

    def _with_gift_rule(self, rule):
        from src.models.gym_card_product import GymCardProduct

        _FakeLessonPackageGiftRuleRepo.rule = rule
        # 奖励产品是独立的赠卡产品（编号 8），锁内快照取它的名称与天数。
        root = GymCardProduct(
            id=8, kind="duration", name="赠卡", price=Decimal("299.00"),
            is_sale_enabled=True, created_at=NOW, updated_at=NOW,
        )
        _FakeGymCardProductRepo.root = root
        _FakeGymCardProductRepo.duration = _duration_terms(
            valid_days=30, is_gift_enabled=True,
        )

    def test_sell_lesson_package_creates_order_item_payment_and_package(self):
        view = self._sell()

        self.assertEqual(view.order.kind, "lesson_package")
        self.assertEqual(view.order.total_amount, Decimal("3000.00"))
        self.assertEqual(view.item.product_id, 4)
        self.assertIsInstance(view.package, LessonPackageView)
        self.assertEqual(view.package.total_lessons, 10)
        self.assertEqual(view.package.remaining_lessons, 10)
        self.assertEqual(view.package.reserved_lessons, 0)
        self.assertEqual(_FakePaymentRepo.created[0]["member_name"], "张三")
        self.assertEqual(len(_FakeOperationRepo.created), 1)
        self.assertEqual(_FakeOperationRepo.created[0]["operation"], "sell_lesson_package")

    def test_package_valid_until_from_valid_days(self):
        view = self._sell()
        self.assertEqual(view.package.valid_from, TODAY)
        self.assertEqual(view.package.valid_until, TODAY + timedelta(days=90))

    def test_package_without_valid_days_has_none(self):
        _FakeLessonPackageProductRepo.product = _lesson_product(valid_days=None)
        view = self._sell()
        self.assertIsNone(view.package.valid_until)

    def test_package_valid_days_overflow_raises_storage_error(self):
        """课包的有效天数大到日期加法溢出：按存储错误拒绝，不抛未归类的 OverflowError。"""
        _FakeLessonPackageProductRepo.product = _lesson_product(valid_days=2_000_000_000)

        with self.assertRaises(StorageError) as ctx:
            self._sell()

        self.assertEqual(ctx.exception.message, "产品的有效期天数超出可表示的日期范围")

    def test_gift_card_valid_days_overflow_raises_storage_error(self):
        """append 赠卡接续时奖励产品的有效天数溢出：整笔销售按存储错误拒绝。"""
        self._with_gift_rule(_gift_rule(activation_policy="append", reward_quantity=2))
        _FakeGymCardProductRepo.duration = _duration_terms(
            valid_days=2_000_000_000, is_gift_enabled=True,
        )

        with self.assertRaises(StorageError) as ctx:
            self._sell()

        self.assertEqual(ctx.exception.message, "产品的有效期天数超出可表示的日期范围")

    def test_gift_rule_generates_grants_and_cards(self):
        self._with_gift_rule(_gift_rule(activation_policy="append", reward_quantity=2))
        _FakeGymCardRepo.latest_term_end = date(2026, 12, 31)
        view = self._sell()

        # append 两张逐张接续：seq2 起点 = seq1 的 valid_until；起点从会员
        # 当前最大到期日接起。
        self.assertEqual(len(view.gift_grants), 2)
        self.assertEqual([grant.sequence for grant in view.gift_grants], [1, 2])
        self.assertEqual(view.gifted_cards[0].origin.gift_grant_id, 300)
        self.assertEqual(
            view.gifted_cards[1].origin.gift_grant_id, 301,
        )
        self.assertEqual(len(_FakeGiftGrantRepo.created), 2)
        self.assertEqual(
            _FakeGiftGrantRepo.created[0]["reward_product_snapshot"].product_name, "赠卡",
        )
        first_valid_from = _FakeGymCardRepo.created[0].valid_from
        second_valid_from = _FakeGymCardRepo.created[1].valid_from
        self.assertEqual(first_valid_from, date(2026, 12, 31))
        self.assertEqual(
            second_valid_from,
            first_valid_from + timedelta(days=30),
        )
        self.assertEqual(view.gifted_cards[0].valid_until, second_valid_from)

    def test_gift_immediate_single_card_from_today(self):
        self._with_gift_rule(_gift_rule(activation_policy="immediate", reward_quantity=1))
        view = self._sell()

        self.assertEqual(len(view.gift_grants), 1)
        # immediate 不进入日期接续，两个接续方法都没有被调用。
        self.assertEqual(_FakeGymCardRepo.calls, [])
        self.assertEqual(
            _FakeGymCardRepo.created[0].valid_from, TODAY,
        )

    def test_gifted_cards_no_second_payment(self):
        self._with_gift_rule(_gift_rule(activation_policy="immediate", reward_quantity=1))
        self._sell()
        # 全流程只收一次款：赠卡不产生第二笔付款（PKG-04）。
        self.assertEqual(len(_FakePaymentRepo.created), 1)

    def test_gift_rule_reward_not_gift_enabled_rejected(self):
        self._with_gift_rule(_gift_rule())
        # 奖励产品的条款把赠送关掉：锁内复核兜底拒绝整笔销售。
        _FakeGymCardProductRepo.duration = _duration_terms(valid_days=30, is_gift_enabled=False)
        with self.assertRaises(InvalidState):
            self._sell()
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_gift_rule_reward_not_sale_enabled_still_gifts(self):
        from src.models.gym_card_product import GymCardProduct

        self._with_gift_rule(_gift_rule())
        # 可销售与可赠送是两个独立的启用状态（合同 12.3.2）：只赠不卖的
        # 奖励产品不阻止赠送，整笔销售成功且照常发卡。
        _FakeGymCardProductRepo.root = GymCardProduct(
            id=8, kind="duration", name="赠卡", price=Decimal("299.00"),
            is_sale_enabled=False, created_at=NOW, updated_at=NOW,
        )
        view = self._sell()

        self.assertEqual(len(view.gift_grants), 1)
        self.assertEqual(len(_FakeGymCardRepo.created), 1)
        self.assertEqual(
            _FakeGiftGrantRepo.created[0]["reward_product_snapshot"].product_name, "赠卡",
        )

    def test_gift_rule_reward_root_missing_raises_storage_error(self):
        self._with_gift_rule(_gift_rule())
        # 启用规则引用的产品行不存在，是外键约束下的完整性错误。
        _FakeGymCardProductRepo.root = None
        with self.assertRaises(StorageError):
            self._sell()
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_gift_rule_reward_visit_kind_rejected(self):
        from src.models.gym_card_product import GymCardProduct, VisitGymCardProduct

        self._with_gift_rule(_gift_rule())
        # 次卡不能作赠品（合同 12.2.3）：奖励产品是次卡型，锁出次卡条款。
        root = GymCardProduct(
            id=8, kind="visit", name="次卡", price=Decimal("299.00"),
            is_sale_enabled=True, created_at=NOW, updated_at=NOW,
        )
        _FakeGymCardProductRepo.root = root
        _FakeGymCardProductRepo.duration = None
        _FakeGymCardProductRepo.visit = VisitGymCardProduct(
            product_id=8, kind="visit", total_entries=10,
        )
        with self.assertRaises(InvalidState):
            self._sell()
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_gift_rule_quantity_over_limit_rejected_without_writes(self):
        """启用规则的奖励数量超过业务上限 100：锁内复核拒绝整笔销售，不写任何行。"""
        self._with_gift_rule(_gift_rule(activation_policy="append", reward_quantity=101))

        with self.assertRaises(InvalidState) as ctx:
            self._sell()

        self.assertEqual(ctx.exception.message, "启用的赠卡规则奖励数量超过上限，不能用于销售")
        self.assertEqual(_FakeSaleOrderRepo.created, [])
        self.assertEqual(_FakeSaleItemRepo.created, [])
        self.assertEqual(_FakeLessonPackageRepo.created, [])
        self.assertEqual(_FakePaymentRepo.created, [])
        self.assertEqual(_FakeGiftGrantRepo.created, [])
        self.assertEqual(_FakeGymCardRepo.created, [])
        self.assertEqual(_FakeOperationRepo.created, [])

    def test_no_active_rule_no_gift_rows(self):
        _FakeLessonPackageGiftRuleRepo.rule = None
        view = self._sell()

        self.assertEqual(view.gift_grants, ())
        self.assertEqual(view.gifted_cards, ())
        self.assertEqual(_FakeGiftGrantRepo.created, [])
        self.assertEqual(_FakeGymCardRepo.created, [])

    def test_replay_conflict_on_different_payload(self):
        _FakeOperationRepo.existing = _record(
            operation="sell_lesson_package", payload_hash="b" * 64,
        )
        with self.assertRaises(ConflictError):
            self._sell()
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_replay_conflict_on_different_actor(self):
        # 摘要与原请求相同，只换操作者，并备好可回放的完整订单：
        # 去掉操作者判断时会回放原订单而不是抛冲突，用例在这里失败。
        self._stub_replayable_order()
        _FakeOperationRepo.existing = _record(
            operation="sell_lesson_package", actor_id=99,
            payload_hash=_hash_of(
                {"member_id": 7, "lesson_package_product_id": 4, "method": "card"},
            ),
        )
        with self.assertRaises(ConflictError):
            self._sell()
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_replay_conflict_on_operation_mismatch(self):
        # 摘要与原请求相同，只换操作名：去掉操作名判断时会回放原订单而不是抛冲突。
        self._stub_replayable_order()
        _FakeOperationRepo.existing = _record(
            operation="sell_gym_card",
            payload_hash=_hash_of(
                {"member_id": 7, "lesson_package_product_id": 4, "method": "card"},
            ),
        )
        with self.assertRaises(ConflictError):
            self._sell()
        self.assertEqual(_FakeSaleOrderRepo.created, [])

    def test_replay_hits_detail_without_writes(self):
        card = _gifted_card()
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(kind="lesson_package"), items=(_item(item_id=501, kind="lesson_package"),),
            payment=_payment(), gym_cards=(card,),
            lesson_packages=(_package(),), gift_grants=(_grant(),),
        )
        _FakeOperationRepo.existing = _record(
            operation="sell_lesson_package",
            payload_hash=_hash_of(
                {"member_id": 7, "lesson_package_product_id": 4, "method": "card"},
            ),
        )
        view = self._sell()

        self.assertEqual(view.order.id, 900)
        self.assertEqual(len(view.gift_grants), 1)
        self.assertEqual(view.gift_grants[0].gym_card_id, 102)
        self.assertEqual(_FakeSaleOrderRepo.created, [])
        self.assertEqual(_FakePaymentRepo.created, [])
        self.assertEqual(_FakeOperationRepo.created, [])


class GetSaleOrderServiceTests(SalesServiceTestBase):
    def _detail(self):
        card = _purchased_card()
        package = _package()
        grant = _grant()
        gifted = _gifted_card()
        return SaleOrderAggregate(
            order=_order(), items=(_item(), _item(item_id=501, kind="lesson_package")),
            payment=_payment(), gym_cards=(card, gifted),
            lesson_packages=(package,), gift_grants=(grant,),
        )

    def test_get_order_detail_assembles_all_sections(self):
        _FakeSaleOrderRepo.detail = self._detail()
        view = self._service().get_sale_order(None, _actor(), 900)

        self.assertIsInstance(view, SaleOrderDetailView)
        self.assertEqual(len(view.items), 2)
        self.assertEqual(view.items[0].product_id, 1)
        self.assertEqual(view.items[1].product_id, 4)
        self.assertEqual(len(view.gym_cards), 2)
        self.assertEqual(len(view.lesson_packages), 1)
        self.assertEqual(view.lesson_packages[0].sale_order_id, 900)
        self.assertEqual(view.lesson_packages[0].sale_item_id, 501)
        self.assertEqual(len(view.gift_grants), 1)
        self.assertEqual(view.gift_grants[0].gym_card_id, 102)

    def test_empty_collections_use_empty_tuple(self):
        # 售卡订单只带卡；课包与赠送两个集合为空元组而不是 None。
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(), items=(_item(),), payment=_payment(),
            gym_cards=(_purchased_card(),), lesson_packages=(), gift_grants=(),
        )
        view = self._service().get_sale_order(None, _actor(), 900)
        self.assertEqual(view.lesson_packages, ())
        self.assertEqual(view.gift_grants, ())

    def test_detail_grant_without_card_raises_storage_error(self):
        """订单详情遇到没有对应赠卡的赠送记录：存储不完整的订单抛 StorageError。"""
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(kind="lesson_package"),
            items=(_item(item_id=501, kind="lesson_package"),), payment=_payment(),
            gym_cards=(), lesson_packages=(_package(),), gift_grants=(_grant(),),
        )

        with self.assertRaises(StorageError) as ctx:
            self._service().get_sale_order(None, _actor(), 900)

        self.assertEqual(ctx.exception.message, "赠送记录缺少对应的赠卡")

    def test_get_order_not_found(self):
        _FakeSaleOrderRepo.detail = None
        with self.assertRaises(NotFoundError):
            self._service().get_sale_order(None, _actor(), 900)

    def test_member_views_own_order_only(self):
        _FakeSaleOrderRepo.order = _order(member_id=7)
        _FakeSaleOrderRepo.detail = self._detail()
        view = self._service().get_sale_order(None, _actor(role="member", member_id=7), 900)
        self.assertEqual(view.order.id, 900)

        _FakeSaleOrderRepo.order = _order(member_id=8)
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(member_id=8), items=(_item(),), payment=_payment(),
            gym_cards=(), lesson_packages=(), gift_grants=(),
        )
        with self.assertRaises(NotFoundError):
            self._service().get_sale_order(None, _actor(role="member", member_id=7), 900)

    def test_other_members_incomplete_order_is_not_found(self):
        """别的会员查持久化不完整的订单：与不存在同样按订单不存在处理，不装载明细。"""
        _FakeSaleOrderRepo.order = _order(member_id=8)
        _FakeSaleOrderRepo.detail_error = StorageError("订单缺少收款记录")

        with self.assertRaises(NotFoundError) as ctx:
            self._service().get_sale_order(None, _actor(role="member", member_id=7), 900)

        self.assertEqual(ctx.exception.message, "订单不存在")
        self.assertEqual(_FakeSaleOrderRepo.detail_calls, [])

    def test_incomplete_order_raises_storage_error_for_authorized_viewers(self):
        """本人、前台与管理员查持久化不完整的订单：装载明细后得到存储错误。"""
        _FakeSaleOrderRepo.order = _order(member_id=7)
        _FakeSaleOrderRepo.detail_error = StorageError("订单缺少收款记录")

        for actor in (
            _actor(role="member", member_id=7), _actor(), _actor(role="admin"),
        ):
            with self.subTest(role=actor.role), self.assertRaises(StorageError) as ctx:
                self._service().get_sale_order(None, actor, 900)
            self.assertEqual(ctx.exception.message, "订单缺少收款记录")

        self.assertEqual(_FakeSaleOrderRepo.detail_calls, [900, 900, 900])

    def test_member_missing_order_skips_detail(self):
        """会员查不存在的订单：主行就是 None，同样不装载明细。"""
        _FakeSaleOrderRepo.order = None
        _FakeSaleOrderRepo.detail_error = StorageError("订单缺少收款记录")

        with self.assertRaises(NotFoundError) as ctx:
            self._service().get_sale_order(None, _actor(role="member", member_id=7), 900)

        self.assertEqual(ctx.exception.message, "订单不存在")
        self.assertEqual(_FakeSaleOrderRepo.detail_calls, [])

    def test_coach_cannot_get_order(self):
        with self.assertRaises(PermissionDenied):
            self._service().get_sale_order(None, _actor(role="coach"), 900)
        self.assertEqual(_FakeSaleOrderRepo.instances, [])

    def test_list_orders_validates_query(self):
        cases = [
            SaleOrderQuery(kind="membership"),
            SaleOrderQuery(window=DateWindow(
                start=NOW, end=NOW - timedelta(days=1),
            )),
            SaleOrderQuery(paging=PageRequest(page=0)),
            SaleOrderQuery(member_id=-1),
        ]
        for query in cases:
            with self.subTest(query=query), self.assertRaises(InvalidInputError):
                self._service().list_sale_orders(None, _actor(), query)
        self.assertEqual(_FakeSaleOrderRepo.last_query, None)

    def test_list_orders_rejects_non_date_window(self):
        """时间窗口不是 DateWindow（例如传了字典）：按输入不合法拒绝，不抛 AttributeError。"""
        with self.assertRaises(InvalidInputError) as ctx:
            self._service().list_sale_orders(
                None, _actor(), SaleOrderQuery(window={"start": NOW}),
            )

        self.assertEqual(ctx.exception.message, "时间范围不合法")
        self.assertEqual(_FakeSaleOrderRepo.last_query, None)

    def test_window_on_dst_fall_back_is_accepted(self):
        """回拨当天跨重复时段的合法窗口通过校验，查询条件仍带原时区。"""
        ny = ZoneInfo("America/New_York")
        start = datetime(2026, 11, 1, 1, 45, tzinfo=ny)        # EDT，重复时段的第一次出现
        end = datetime(2026, 11, 1, 1, 15, fold=1, tzinfo=ny)  # EST，第二次出现
        query = SaleOrderQuery(window=DateWindow(start=start, end=end))

        self._service().list_sale_orders(None, _actor(), query)

        window = _FakeSaleOrderRepo.last_query.window
        self.assertIs(window.start.tzinfo, ny)
        self.assertIs(window.end.tzinfo, ny)
        self.assertEqual(window.end.fold, 1)

    def test_reversed_window_on_dst_days_is_rejected(self):
        """回拨当天与拨快当天的颠倒窗口：墙上时间开始早于结束，UTC 时刻却相反。"""
        ny = ZoneInfo("America/New_York")
        cases = {
            "fall_back": DateWindow(
                start=datetime(2026, 11, 1, 1, 15, fold=1, tzinfo=ny),   # EST，06:15 UTC
                end=datetime(2026, 11, 1, 1, 45, tzinfo=ny),             # EDT，05:45 UTC
            ),
            "spring_forward": DateWindow(
                start=datetime(2026, 3, 8, 2, 30, tzinfo=ny),            # 不存在的本地时刻，07:30 UTC
                end=datetime(2026, 3, 8, 3, 15, tzinfo=ny),              # EDT，07:15 UTC
            ),
        }
        for name, window in cases.items():
            with self.subTest(case=name), self.assertRaises(InvalidInputError) as ctx:
                self._service().list_sale_orders(None, _actor(), SaleOrderQuery(window=window))
            self.assertEqual(ctx.exception.message, "时间范围的开始必须早于结束")
        self.assertEqual(_FakeSaleOrderRepo.last_query, None)

    def test_list_orders_member_scope(self):
        rows, total = [_order()], 1
        _FakeSaleOrderRepo.list_result = (rows, total)

        # 未传 member_id：强制按本人查询。
        page = self._service().list_sale_orders(
            None, _actor(role="member", member_id=7), SaleOrderQuery(),
        )
        self.assertEqual(_FakeSaleOrderRepo.last_query.member_id, 7)
        self.assertEqual(page.total, 1)

        # 显式传他人编号：直接拒绝，不做静默改写。
        with self.assertRaises(NotFoundError):
            self._service().list_sale_orders(
                None, _actor(role="member", member_id=7),
                SaleOrderQuery(member_id=8),
            )

    def test_list_orders_stable_paging(self):
        _FakeSaleOrderRepo.list_result = ([_order()], 3)
        page = self._service().list_sale_orders(
            None, _actor(role="admin"),
            SaleOrderQuery(paging=PageRequest(page=2, page_size=5)),
        )
        self.assertEqual(page.page, 2)
        self.assertEqual(page.page_size, 5)
        self.assertEqual(page.total, 3)


class GetSaleByRequestServiceTests(SalesServiceTestBase):
    def test_missing_request_raises_not_found(self):
        with self.assertRaises(NotFoundError):
            self._service().get_gym_card_sale_by_request(None, _actor(), REQUEST_ID)

    def test_other_actor_not_visible(self):
        _FakeOperationRepo.existing = _record(actor_id=99)
        with self.assertRaises(NotFoundError):
            self._service().get_gym_card_sale_by_request(None, _actor(), REQUEST_ID)

    def test_operation_mismatch_raises_conflict(self):
        _FakeOperationRepo.existing = _record(operation="create_member")
        with self.assertRaises(ConflictError):
            self._service().get_gym_card_sale_by_request(None, _actor(), REQUEST_ID)

    def _lesson_package_detail(self, *, grants=(), cards=(), packages=()):
        """一张课包订单的聚合：一条课包项目；课包、赠送记录与赠卡按参数给。"""
        return SaleOrderAggregate(
            order=_order(kind="lesson_package"),
            items=(_item(item_id=501, kind="lesson_package"),), payment=_payment(),
            gym_cards=cards, lesson_packages=packages, gift_grants=grants,
        )

    def test_gym_card_verify_conflict_on_lesson_package_request(self):
        """用售卡核实查售课包的编号：订单本身完好，按操作名与入口不符抛冲突。"""
        _FakeOperationRepo.existing = _record(operation="sell_lesson_package")
        _FakeSaleOrderRepo.detail = self._lesson_package_detail(
            grants=(_grant(),), cards=(_gifted_card(),), packages=(_package(),),
        )

        with self.assertRaises(ConflictError) as ctx:
            self._service().get_gym_card_sale_by_request(None, _actor(), REQUEST_ID)

        self.assertEqual(ctx.exception.message, "该请求编号对应其他操作")

    def test_lesson_package_verify_conflict_on_gym_card_request(self):
        """用售课包核实查售卡的编号：订单本身完好，按操作名与入口不符抛冲突。"""
        _FakeOperationRepo.existing = _record()
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(), items=(_item(),), payment=_payment(),
            gym_cards=(_purchased_card(),), lesson_packages=(), gift_grants=(),
        )

        with self.assertRaises(ConflictError) as ctx:
            self._service().get_lesson_package_sale_by_request(None, _actor(), REQUEST_ID)

        self.assertEqual(ctx.exception.message, "该请求编号对应其他操作")

    def test_gym_card_verify_order_without_items_raises_storage_error(self):
        """售卡核实的订单没有销售项目：存储不完整的订单抛 StorageError。"""
        _FakeOperationRepo.existing = _record()
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(), items=(), payment=_payment(),
            gym_cards=(), lesson_packages=(), gift_grants=(),
        )

        with self.assertRaises(StorageError) as ctx:
            self._service().get_gym_card_sale_by_request(None, _actor(), REQUEST_ID)

        self.assertEqual(ctx.exception.message, "销售订单不完整：没有销售项目")

    def test_gym_card_verify_item_without_purchased_card_raises_storage_error(self):
        """售卡核实的订单有销售项目，但没有以它为购买来源的卡：抛 StorageError。"""
        _FakeOperationRepo.existing = _record()
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(), items=(_item(),), payment=_payment(),
            gym_cards=(), lesson_packages=(), gift_grants=(),
        )

        with self.assertRaises(StorageError) as ctx:
            self._service().get_gym_card_sale_by_request(None, _actor(), REQUEST_ID)

        self.assertEqual(
            ctx.exception.message, "销售订单不完整：销售项目缺少对应的产品来源",
        )

    def test_lesson_package_verify_order_without_items_raises_storage_error(self):
        """售课包核实的订单没有销售项目：存储不完整的订单抛 StorageError。"""
        _FakeOperationRepo.existing = _record(operation="sell_lesson_package")
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(kind="lesson_package"), items=(), payment=_payment(),
            gym_cards=(), lesson_packages=(), gift_grants=(),
        )

        with self.assertRaises(StorageError) as ctx:
            self._service().get_lesson_package_sale_by_request(None, _actor(), REQUEST_ID)

        self.assertEqual(ctx.exception.message, "销售订单不完整：没有销售项目")

    def test_lesson_package_verify_item_without_package_raises_storage_error(self):
        """售课包核实的订单有销售项目但没有课包：抛 StorageError。"""
        _FakeOperationRepo.existing = _record(operation="sell_lesson_package")
        _FakeSaleOrderRepo.detail = self._lesson_package_detail()

        with self.assertRaises(StorageError) as ctx:
            self._service().get_lesson_package_sale_by_request(None, _actor(), REQUEST_ID)

        self.assertEqual(
            ctx.exception.message, "销售订单不完整：销售项目缺少对应的产品来源",
        )

    def test_lesson_package_verify_grant_without_card_raises_storage_error(self):
        """售课包核实的订单有两条赠送记录但只有第一张赠卡：抛 StorageError。"""
        _FakeOperationRepo.existing = _record(operation="sell_lesson_package")
        _FakeSaleOrderRepo.detail = self._lesson_package_detail(
            grants=(_grant(), _grant(grant_id=301, sequence=2)),
            cards=(_gifted_card(grant_id=300),),
            packages=(_package(),),
        )

        with self.assertRaises(StorageError) as ctx:
            self._service().get_lesson_package_sale_by_request(None, _actor(), REQUEST_ID)

        self.assertEqual(ctx.exception.message, "赠送记录缺少对应的赠卡")

    def test_replays_result_from_detail(self):
        card = _purchased_card()
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(), items=(_item(),), payment=_payment(),
            gym_cards=(card,), lesson_packages=(), gift_grants=(),
        )
        _FakeOperationRepo.existing = _record()
        view = self._service().get_gym_card_sale_by_request(None, _actor(), REQUEST_ID)
        self.assertEqual(view.order.id, 900)
        self.assertEqual(view.card.id, 101)

    def test_lesson_package_verify_replays_result(self):
        card = _gifted_card()
        _FakeSaleOrderRepo.detail = SaleOrderAggregate(
            order=_order(kind="lesson_package"),
            items=(_item(item_id=501, kind="lesson_package"),), payment=_payment(),
            gym_cards=(card,), lesson_packages=(_package(),), gift_grants=(_grant(),),
        )
        _FakeOperationRepo.existing = _record(operation="sell_lesson_package")
        view = self._service().get_lesson_package_sale_by_request(None, _actor(), REQUEST_ID)
        self.assertEqual(view.order.id, 900)
        self.assertEqual(len(view.gifted_cards), 1)

    def test_incomplete_order_raises_storage_error(self):
        _FakeOperationRepo.existing = _record()
        _FakeSaleOrderRepo.detail = None
        with self.assertRaises(StorageError):
            self._service().get_gym_card_sale_by_request(None, _actor(), REQUEST_ID)

    def test_malformed_request_id_rejected(self):
        for bad in (REQUEST_ID.upper(), "not-a-uuid", 123):
            with self.subTest(request_id=bad), self.assertRaises(InvalidInputError):
                self._service().get_gym_card_sale_by_request(None, _actor(), bad)


class NormalizeRequestIdTests(unittest.TestCase):
    def test_accepts_canonical_uuid_only(self):
        self.assertEqual(normalize_request_id(REQUEST_ID), REQUEST_ID)
        for bad in (REQUEST_ID.upper(), "23b5e8702eab45c8aeb894858b3e8cd3", "not-a-uuid", ""):
            with self.subTest(request_id=bad), self.assertRaises(InvalidInputError):
                normalize_request_id(bad)
        with self.assertRaises(InvalidInputError):
            normalize_request_id(123)


if __name__ == "__main__":
    unittest.main(verbosity=2)
