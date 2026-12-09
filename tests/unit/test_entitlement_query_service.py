"""EntitlementQueryService 单元测试：校验、权限、会员查询范围与作废锁序。

仓储与身份校验用替身对象替换；真实 SQL 与并发行为由 MySQL 集成用例验证。
"""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import src.services.entitlement_query_service as service_module
from src.errors import StorageError
from src.errors.business import (
    InvalidInputError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
)
from src.models.contracts import (
    Actor,
    GymCardQuery,
    LessonPackageQuery,
    Page,
    PageRequest,
    PurchasedGymCardOriginView,
)
from src.models.gym_card import (
    DurationGymCard,
    GymCard,
    GymCardAggregate,
    VisitGymCard,
)
from src.models.lesson_package import LessonPackage
from src.models.member import Member
from src.models.sale_item import SaleItem
from src.services.entitlement_query_service import EntitlementQueryService

NOW = datetime(2026, 12, 8, 3, 0, 0, tzinfo=timezone.utc)
TODAY = date(2026, 12, 8)

# 跨仓储的调用轨迹：作废锁序（会员 → 课包 → 预约）按合同 12.3.4 断言。
_TRACE: list[str] = []


def _actor(role="admin", account_id=10, member_id=None):
    return Actor(account_id=account_id, role=role, member_id=member_id, coach_id=None)


def _member(member_id=7, status="active"):
    return Member(
        id=member_id, name="张三", phone=None, status=status,
        archived_at=None, created_at=NOW, updated_at=NOW,
    )


def _duration_aggregate(card_id=101, member_id=7, status="active"):
    card = GymCard(
        id=card_id, member_id=member_id, product_id=1, kind="duration",
        purchase_sale_item_id=500, gift_grant_id=None,
        name="年卡", status=status, created_at=NOW, updated_at=NOW,
    )
    duration = DurationGymCard(
        gym_card_id=card_id, member_id=member_id, kind="duration",
        valid_days=365, start_policy="immediate",
        valid_from=TODAY, valid_until=TODAY + timedelta(days=365),
    )
    origin = PurchasedGymCardOriginView(sale_order_id=900, sale_item_id=500)
    return GymCardAggregate(card=card, duration=duration, visit=None, origin=origin)


def _visit_aggregate(card_id=102, member_id=7, remaining=5):
    card = GymCard(
        id=card_id, member_id=member_id, product_id=2, kind="visit",
        purchase_sale_item_id=501, gift_grant_id=None,
        name="次卡", status="active", created_at=NOW, updated_at=NOW,
    )
    visit = VisitGymCard(
        gym_card_id=card_id, member_id=member_id, kind="visit",
        total_entries=20, remaining_entries=remaining,
    )
    origin = PurchasedGymCardOriginView(sale_order_id=901, sale_item_id=501)
    return GymCardAggregate(card=card, duration=None, visit=visit, origin=origin)


def _package(package_id=700, member_id=7, sale_item_id=501, status="active",
             reserved=0):
    return LessonPackage(
        id=package_id, member_id=member_id, product_id=4,
        purchase_sale_item_id=sale_item_id, name="私教课包",
        total_lessons=10, remaining_lessons=10, reserved_lessons=reserved,
        available_lessons=10 - reserved, valid_from=TODAY, valid_until=None,
        status=status, created_at=NOW, updated_at=NOW,
    )


def _sale_item(item_id=501, order_id=901, kind="lesson_package"):
    return SaleItem(
        id=item_id, sale_order_id=order_id, member_id=7, kind=kind,
        product_name="私教课包", quantity=1,
        unit_price=Decimal("3000.00"), line_amount=Decimal("3000.00"),
    )


class _FakeAuth:
    def __init__(self, *, actor=None):
        self.calls = 0
        self._actor = actor

    def verify_actor(self, session, actor):
        self.calls += 1
        return self._actor if self._actor is not None else actor


class _FakeGymCardRepo:
    # aggregate 是普通读（get）看到的聚合；card、duration、visit 是锁定读
    # （lock、lock_duration、lock_visit）返回的根行与子表行。两者分开设置，
    # 用于断言作废视图取锁定读返回的行而不是等锁前的普通读快照。
    instances = []
    aggregate = None
    card = None
    duration = None
    visit = None
    list_result = ([], 0)
    last_query = None
    eligible_ids = ()
    calls = []

    def __init__(self, session):
        self._session = session
        _FakeGymCardRepo.instances.append(self)

    def get(self, gym_card_id):
        _FakeGymCardRepo.calls.append("get")
        return _FakeGymCardRepo.aggregate

    def lock(self, gym_card_id):
        _FakeGymCardRepo.calls.append("lock")
        return _FakeGymCardRepo.card

    def lock_duration(self, gym_card_id):
        _FakeGymCardRepo.calls.append("lock_duration")
        return _FakeGymCardRepo.duration

    def lock_visit(self, gym_card_id):
        _FakeGymCardRepo.calls.append("lock_visit")
        return _FakeGymCardRepo.visit

    def set_status(self, gym_card_id, status):
        _FakeGymCardRepo.calls.append(f"set_status:{status}")
        # 真实仓储更新后以锁定读回读整行；替身按同样语义返回带新状态的根行。
        return replace(_FakeGymCardRepo.card, status=status)

    def list(self, query):
        _FakeGymCardRepo.calls.append("list")
        _FakeGymCardRepo.last_query = query
        return _FakeGymCardRepo.list_result

    def list_eligible_ids(self, member_id, business_date):
        _FakeGymCardRepo.calls.append("list_eligible_ids")
        _FakeGymCardRepo.last_eligible_args = (member_id, business_date)
        return _FakeGymCardRepo.eligible_ids


_FakeGymCardRepo.last_eligible_args = None


class _FakeLessonPackageRepo:
    instances = []
    get_result = None
    locked = None
    list_result = ([], 0)
    last_query = None
    set_status_result = None

    def __init__(self, session):
        self._session = session
        _FakeLessonPackageRepo.instances.append(self)

    def get(self, lesson_package_id):
        _TRACE.append("package.get")
        return _FakeLessonPackageRepo.get_result

    def lock(self, lesson_package_id):
        _TRACE.append("package.lock")
        return _FakeLessonPackageRepo.locked

    def list(self, query):
        _FakeLessonPackageRepo.last_query = query
        return _FakeLessonPackageRepo.list_result

    def set_status(self, lesson_package_id, status):
        _TRACE.append("package.set_status")
        return _FakeLessonPackageRepo.set_status_result


class _FakeSaleItemRepo:
    instances = []
    items_by_id = {}

    def __init__(self, session):
        self._session = session
        self.requested: list[list[int]] = []
        _FakeSaleItemRepo.instances.append(self)

    def list_by_ids(self, sale_item_ids):
        self.requested.append(list(sale_item_ids))
        return [
            _FakeSaleItemRepo.items_by_id[item_id]
            for item_id in sorted(sale_item_ids)
            if item_id in _FakeSaleItemRepo.items_by_id
        ]


class _FakeMemberRepo:
    rows = {}

    def __init__(self, session):
        self._session = session

    def get(self, member_id):
        return _FakeMemberRepo.rows.get(member_id)

    def lock(self, member_id):
        _TRACE.append("member.lock")
        return _FakeMemberRepo.rows.get(member_id)


class _FakeBookingRepo:
    open_result = False
    calls = []

    def __init__(self, session):
        self._session = session

    def has_open_for_package(self, lesson_package_id, member_id):
        _TRACE.append("booking.has_open")
        _FakeBookingRepo.calls.append((lesson_package_id, member_id))
        return _FakeBookingRepo.open_result


class EntitlementServiceTestBase(unittest.TestCase):
    """替身装配基类：__init__ 里逐项清空类状态，用例之间不串数据。"""

    def setUp(self):
        _TRACE.clear()
        _FakeGymCardRepo.instances.clear()
        _FakeGymCardRepo.aggregate = None
        _FakeGymCardRepo.card = None
        _FakeGymCardRepo.duration = None
        _FakeGymCardRepo.visit = None
        _FakeGymCardRepo.list_result = ([], 0)
        _FakeGymCardRepo.last_query = None
        _FakeGymCardRepo.eligible_ids = ()
        _FakeGymCardRepo.calls.clear()
        _FakeGymCardRepo.last_eligible_args = None
        _FakeLessonPackageRepo.instances.clear()
        _FakeLessonPackageRepo.get_result = None
        _FakeLessonPackageRepo.locked = None
        _FakeLessonPackageRepo.list_result = ([], 0)
        _FakeLessonPackageRepo.last_query = None
        _FakeLessonPackageRepo.set_status_result = None
        _FakeSaleItemRepo.instances.clear()
        _FakeSaleItemRepo.items_by_id = {}
        _FakeMemberRepo.rows = {}
        _FakeBookingRepo.open_result = False
        _FakeBookingRepo.calls.clear()

        self._patches = [
            patch.object(service_module, "GymCardRepository", _FakeGymCardRepo),
            patch.object(service_module, "LessonPackageRepository", _FakeLessonPackageRepo),
            patch.object(service_module, "SaleItemRepository", _FakeSaleItemRepo),
            patch.object(service_module, "MemberRepository", _FakeMemberRepo),
            patch.object(service_module, "BookingRepository", _FakeBookingRepo),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def _service(self):
        return EntitlementQueryService(_FakeAuth(), timezone_name="Asia/Shanghai")

    def _sale_item_lookup(self):
        """第一个 SaleItemRepository 替身实例记录的批量读取请求。"""
        return _FakeSaleItemRepo.instances and _FakeSaleItemRepo.instances[0].requested


class _FrozenDateTime(datetime):
    """固定时刻的 datetime 替身：now() 恒返回 NOW，其余行为不变。"""

    @classmethod
    def now(cls, tz=None):
        return NOW


class GetGymCardTest(EntitlementServiceTestBase):
    def setUp(self):
        super().setUp()
        _FakeGymCardRepo.aggregate = _duration_aggregate()
        _FakeGymCardRepo.card = _FakeGymCardRepo.aggregate.card

    def test_returns_duration_card_view(self):
        view = self._service().get_gym_card(None, _actor(), 101)

        self.assertEqual(view.kind, "duration")
        self.assertEqual(view.id, 101)
        self.assertEqual(view.valid_days, 365)
        self.assertEqual(view.origin.sale_order_id, 900)
        self.assertEqual(_FakeGymCardRepo.calls, ["get"])

    def test_returns_visit_card_view(self):
        _FakeGymCardRepo.aggregate = _visit_aggregate()

        view = self._service().get_gym_card(None, _actor(), 102)

        self.assertEqual(view.kind, "visit")
        self.assertEqual(view.remaining_entries, 5)
        self.assertEqual(view.total_entries, 20)

    def test_member_reads_own_card(self):
        view = self._service().get_gym_card(None, _actor("member", member_id=7), 101)
        self.assertEqual(view.id, 101)

    def test_member_other_card_not_found(self):
        with self.assertRaises(NotFoundError):
            self._service().get_gym_card(None, _actor("member", member_id=8), 101)

    def test_coach_denied(self):
        with self.assertRaises(PermissionDenied):
            self._service().get_gym_card(None, _actor("coach"), 101)
        self.assertEqual(_FakeGymCardRepo.calls, [])

    def test_missing_card_not_found(self):
        _FakeGymCardRepo.aggregate = None
        with self.assertRaises(NotFoundError):
            self._service().get_gym_card(None, _actor(), 101)

    def test_rejects_non_positive_id(self):
        with self.assertRaises(InvalidInputError):
            self._service().get_gym_card(None, _actor(), 0)
        self.assertEqual(_FakeGymCardRepo.calls, [])


class ListGymCardsTest(EntitlementServiceTestBase):
    def _page_result(self):
        return [_duration_aggregate()], 1

    def test_admin_lists_all(self):
        _FakeGymCardRepo.list_result = self._page_result()

        page = self._service().list_gym_cards(None, _actor(), GymCardQuery())

        self.assertIsInstance(page, Page)
        self.assertEqual(page.total, 1)
        self.assertEqual(page.items[0].kind, "duration")
        self.assertIsNone(_FakeGymCardRepo.last_query.member_id)

    def test_member_without_filter_scopes_to_self(self):
        _FakeGymCardRepo.list_result = self._page_result()

        self._service().list_gym_cards(None, _actor("member", member_id=7), GymCardQuery())

        self.assertEqual(_FakeGymCardRepo.last_query.member_id, 7)

    def test_member_explicit_other_not_found(self):
        with self.assertRaises(NotFoundError):
            self._service().list_gym_cards(
                None, _actor("member", member_id=7),
                GymCardQuery(member_id=8),
            )
        self.assertEqual(_FakeGymCardRepo.calls, [])

    def test_member_without_profile_denied(self):
        with self.assertRaises(PermissionDenied):
            self._service().list_gym_cards(None, _actor("member"), GymCardQuery())

    def test_coach_denied(self):
        with self.assertRaises(PermissionDenied):
            self._service().list_gym_cards(None, _actor("coach"), GymCardQuery())
        self.assertEqual(_FakeGymCardRepo.calls, [])

    def test_invalid_kind_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().list_gym_cards(
                None, _actor(), GymCardQuery(kind="monthly"),
            )

    def test_invalid_status_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().list_gym_cards(
                None, _actor(), GymCardQuery(status="archived"),
            )

    def test_invalid_origin_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().list_gym_cards(
                None, _actor(), GymCardQuery(origin_kind="trial"),
            )

    def test_datetime_filter_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().list_gym_cards(
                None, _actor(), GymCardQuery(valid_on=NOW),
            )

    def test_inverted_date_window_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().list_gym_cards(
                None, _actor(),
                GymCardQuery(valid_on=TODAY, expires_before=TODAY),
            )

    def test_invalid_page_size_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().list_gym_cards(
                None, _actor(),
                GymCardQuery(paging=PageRequest(page_size=0)),
            )

    def test_none_paging_rejected(self):
        # 显式传 paging=None 时按输入不合法拒绝，不进入仓储层取属性。
        with self.assertRaises(InvalidInputError):
            self._service().list_gym_cards(None, _actor(), GymCardQuery(paging=None))
        self.assertEqual(_FakeGymCardRepo.calls, [])

    def test_non_positive_member_filter_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().list_gym_cards(
                None, _actor(), GymCardQuery(member_id=0),
            )
        self.assertEqual(_FakeGymCardRepo.calls, [])


class GetLessonPackageTest(EntitlementServiceTestBase):
    def setUp(self):
        super().setUp()
        _FakeLessonPackageRepo.get_result = _package()
        _FakeSaleItemRepo.items_by_id = {501: _sale_item()}

    def test_returns_view_with_order_id(self):
        view = self._service().get_lesson_package(None, _actor(), 700)

        self.assertEqual(view.id, 700)
        self.assertEqual(view.sale_order_id, 901)
        self.assertEqual(view.sale_item_id, 501)
        self.assertEqual(view.available_lessons, 10)
        self.assertEqual(self._sale_item_lookup(), [[501]])

    def test_missing_sale_item_is_storage_error(self):
        _FakeSaleItemRepo.items_by_id = {}
        with self.assertRaises(StorageError):
            self._service().get_lesson_package(None, _actor(), 700)

    def test_member_reads_own_package(self):
        view = self._service().get_lesson_package(
            None, _actor("member", member_id=7), 700,
        )
        self.assertEqual(view.id, 700)

    def test_member_other_package_not_found(self):
        with self.assertRaises(NotFoundError):
            self._service().get_lesson_package(
                None, _actor("member", member_id=8), 700,
            )

    def test_coach_denied(self):
        with self.assertRaises(PermissionDenied):
            self._service().get_lesson_package(None, _actor("coach"), 700)

    def test_missing_package_not_found(self):
        _FakeLessonPackageRepo.get_result = None
        with self.assertRaises(NotFoundError):
            self._service().get_lesson_package(None, _actor(), 700)


class ListLessonPackagesTest(EntitlementServiceTestBase):
    def test_admin_lists_with_batched_sale_items(self):
        first = _package(package_id=700, sale_item_id=501)
        second = _package(package_id=701, sale_item_id=502)
        _FakeLessonPackageRepo.list_result = ([first, second], 2)
        _FakeSaleItemRepo.items_by_id = {
            501: _sale_item(item_id=501, order_id=901),
            502: _sale_item(item_id=502, order_id=902),
        }

        page = self._service().list_lesson_packages(None, _actor(), LessonPackageQuery())

        self.assertEqual(page.total, 2)
        self.assertEqual([view.sale_order_id for view in page.items], [901, 902])
        # 当页编号去重后一次批量读取，不逐行查询。
        self.assertEqual(self._sale_item_lookup(), [[501, 502]])

    def test_missing_sale_item_in_batch_is_storage_error(self):
        _FakeLessonPackageRepo.list_result = ([_package()], 1)
        _FakeSaleItemRepo.items_by_id = {}
        with self.assertRaises(StorageError):
            self._service().list_lesson_packages(None, _actor(), LessonPackageQuery())

    def test_member_without_filter_scopes_to_self(self):
        _FakeLessonPackageRepo.list_result = ([_package()], 1)
        _FakeSaleItemRepo.items_by_id = {501: _sale_item()}

        self._service().list_lesson_packages(
            None, _actor("member", member_id=7), LessonPackageQuery(),
        )

        self.assertEqual(_FakeLessonPackageRepo.last_query.member_id, 7)

    def test_member_explicit_other_not_found(self):
        with self.assertRaises(NotFoundError):
            self._service().list_lesson_packages(
                None, _actor("member", member_id=7),
                LessonPackageQuery(member_id=8),
            )
        self.assertEqual(_FakeLessonPackageRepo.last_query, None)

    def test_coach_denied(self):
        with self.assertRaises(PermissionDenied):
            self._service().list_lesson_packages(None, _actor("coach"), LessonPackageQuery())

    def test_invalid_status_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().list_lesson_packages(
                None, _actor(), LessonPackageQuery(status="archived"),
            )

    def test_negative_lessons_cap_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().list_lesson_packages(
                None, _actor(), LessonPackageQuery(available_lessons_at_most=-1),
            )
        self.assertEqual(_FakeLessonPackageRepo.last_query, None)

    def test_inverted_date_window_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().list_lesson_packages(
                None, _actor(),
                LessonPackageQuery(valid_on=TODAY, expires_before=TODAY),
            )

    def test_none_paging_rejected(self):
        # 显式传 paging=None 时按输入不合法拒绝，不进入仓储层取属性。
        with self.assertRaises(InvalidInputError):
            self._service().list_lesson_packages(
                None, _actor(), LessonPackageQuery(paging=None),
            )
        self.assertEqual(_FakeLessonPackageRepo.last_query, None)


class GetGymMembershipTest(EntitlementServiceTestBase):
    def setUp(self):
        super().setUp()
        # 资格查询在服务层校验目标档案；现有用例查询的都是会员 7。
        _FakeMemberRepo.rows = {7: _member()}

    def test_returns_eligible_ids_for_explicit_date(self):
        _FakeGymCardRepo.eligible_ids = (101, 102)

        view = self._service().get_gym_membership(
            None, _actor(), 7, business_date=TODAY,
        )

        self.assertEqual(view.member_id, 7)
        self.assertEqual(view.business_date, TODAY)
        self.assertTrue(view.is_member)
        self.assertEqual(view.eligible_card_ids, (101, 102))
        self.assertEqual(_FakeGymCardRepo.last_eligible_args, (7, TODAY))

    def test_default_date_resolved_in_store_timezone(self):
        # NOW 是 UTC 03:00，门店时区上海为当天 11:00，业务日期取门店当天。
        _FakeGymCardRepo.eligible_ids = ()
        # datetime 替身只在这个用例里需要：isinstance(datetime) 检查依赖真类。
        frozen = patch.object(service_module, "datetime", _FrozenDateTime)
        frozen.start()
        self.addCleanup(frozen.stop)

        view = self._service().get_gym_membership(None, _actor(), 7)

        self.assertEqual(view.business_date, TODAY)
        self.assertFalse(view.is_member)
        self.assertEqual(view.eligible_card_ids, ())

    def test_member_reads_self(self):
        view = self._service().get_gym_membership(
            None, _actor("member", member_id=7), 7, business_date=TODAY,
        )
        self.assertEqual(view.member_id, 7)

    def test_member_other_not_found(self):
        with self.assertRaises(NotFoundError):
            self._service().get_gym_membership(
                None, _actor("member", member_id=7), 8, business_date=TODAY,
            )
        self.assertEqual(_FakeGymCardRepo.calls, [])

    def test_missing_member_not_found(self):
        # 目标档案不存在：与会员越权同一条消息，不进入卡仓储层。
        _FakeMemberRepo.rows = {}
        with self.assertRaises(NotFoundError) as raised:
            self._service().get_gym_membership(
                None, _actor(), 7, business_date=TODAY,
            )
        self.assertEqual(raised.exception.message, "会员不存在")
        self.assertEqual(_FakeGymCardRepo.calls, [])

    def test_member_without_profile_denied(self):
        with self.assertRaises(PermissionDenied):
            self._service().get_gym_membership(None, _actor("member"), 7)

    def test_coach_denied(self):
        with self.assertRaises(PermissionDenied):
            self._service().get_gym_membership(None, _actor("coach"), 7)
        self.assertEqual(_FakeGymCardRepo.calls, [])

    def test_datetime_business_date_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().get_gym_membership(None, _actor(), 7, business_date=NOW)

    def test_non_positive_member_id_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().get_gym_membership(None, _actor(), 0)


class VoidGymCardTest(EntitlementServiceTestBase):
    def setUp(self):
        super().setUp()
        aggregate = _duration_aggregate()
        _FakeGymCardRepo.aggregate = aggregate
        _FakeGymCardRepo.card = aggregate.card
        _FakeGymCardRepo.duration = aggregate.duration

    def test_voids_duration_card_in_lock_order(self):
        view = self._service().void_gym_card(None, _actor(), 101)

        self.assertEqual(view.status, "void")
        self.assertEqual(
            _FakeGymCardRepo.calls,
            ["lock", "lock_duration", "set_status:void", "get"],
        )

    def test_voids_visit_card_by_locking_visit_row(self):
        aggregate = _visit_aggregate()
        _FakeGymCardRepo.aggregate = aggregate
        _FakeGymCardRepo.card = aggregate.card
        _FakeGymCardRepo.duration = None
        _FakeGymCardRepo.visit = aggregate.visit

        view = self._service().void_gym_card(None, _actor(), 102)

        self.assertEqual(view.status, "void")
        self.assertEqual(
            _FakeGymCardRepo.calls,
            ["lock", "lock_visit", "set_status:void", "get"],
        )

    def test_already_void_returns_without_write(self):
        aggregate = _duration_aggregate(status="void")
        _FakeGymCardRepo.aggregate = aggregate
        _FakeGymCardRepo.card = aggregate.card

        view = self._service().void_gym_card(None, _actor(), 101)

        self.assertEqual(view.status, "void")
        self.assertEqual(_FakeGymCardRepo.calls, ["lock", "lock_duration", "get"])

    def test_idempotent_branch_uses_locked_root_status(self):
        # 幂等分支：普通读还是旧快照（active），锁定读已读到已提交的 void；
        # 返回视图的状态必须取锁定行。
        _FakeGymCardRepo.card = _duration_aggregate(status="void").card

        view = self._service().void_gym_card(None, _actor(), 101)

        self.assertEqual(view.status, "void")
        self.assertNotIn("set_status:void", _FakeGymCardRepo.calls)

    def test_idempotent_branch_locks_child_row_after_root(self):
        # 幂等分支同样先锁根行再锁 kind 子表行，再取聚合读里的来源。
        _FakeGymCardRepo.card = _duration_aggregate(status="void").card

        view = self._service().void_gym_card(None, _actor(), 101)

        self.assertEqual(view.status, "void")
        self.assertEqual(_FakeGymCardRepo.calls, ["lock", "lock_duration", "get"])

    def test_write_branch_uses_locked_child_row(self):
        # 写入分支：锁定读的子表行余额 4、普通读聚合还是旧值 5，视图取锁定值；
        # 状态取 set_status 锁定回读行的状态。
        aggregate = _visit_aggregate()
        _FakeGymCardRepo.aggregate = aggregate
        _FakeGymCardRepo.card = aggregate.card
        _FakeGymCardRepo.duration = None
        _FakeGymCardRepo.visit = replace(aggregate.visit, remaining_entries=4)

        view = self._service().void_gym_card(None, _actor(), 102)

        self.assertEqual(view.remaining_entries, 4)
        self.assertEqual(view.status, "void")

    def test_missing_duration_detail_is_storage_error(self):
        _FakeGymCardRepo.duration = None
        with self.assertRaises(StorageError):
            self._service().void_gym_card(None, _actor(), 101)
        self.assertNotIn("set_status:void", _FakeGymCardRepo.calls)

    def test_missing_card_not_found(self):
        _FakeGymCardRepo.card = None
        with self.assertRaises(NotFoundError):
            self._service().void_gym_card(None, _actor(), 101)
        self.assertEqual(_FakeGymCardRepo.calls, ["lock"])

    def test_receptionist_denied(self):
        with self.assertRaises(PermissionDenied):
            self._service().void_gym_card(None, _actor("receptionist"), 101)
        self.assertEqual(_FakeGymCardRepo.calls, [])

    def test_coach_denied(self):
        with self.assertRaises(PermissionDenied):
            self._service().void_gym_card(None, _actor("coach"), 101)
        self.assertEqual(_FakeGymCardRepo.calls, [])

    def test_non_admin_with_non_positive_id_denied(self):
        # 权限判断先于编号校验：非管理员传非法编号得到 PermissionDenied。
        with self.assertRaises(PermissionDenied):
            self._service().void_gym_card(None, _actor("receptionist"), -1)
        self.assertEqual(_FakeGymCardRepo.calls, [])

    def test_non_positive_id_rejected_for_admin(self):
        with self.assertRaises(InvalidInputError):
            self._service().void_gym_card(None, _actor(), -1)
        self.assertEqual(_FakeGymCardRepo.calls, [])


class VoidLessonPackageTest(EntitlementServiceTestBase):
    def setUp(self):
        super().setUp()
        _FakeLessonPackageRepo.get_result = _package()
        _FakeLessonPackageRepo.locked = _package()
        _FakeLessonPackageRepo.set_status_result = _package(status="void")
        _FakeMemberRepo.rows = {7: _member()}
        _FakeSaleItemRepo.items_by_id = {501: _sale_item()}

    def test_voids_in_member_package_booking_lock_order(self):
        view = self._service().void_lesson_package(None, _actor(), 700)

        self.assertEqual(view.status, "void")
        self.assertEqual(_FakeBookingRepo.calls, [(700, 7)])
        self.assertEqual(
            _TRACE,
            ["package.get", "member.lock", "package.lock", "booking.has_open",
             "package.set_status"],
        )

    def test_reserved_lessons_block_void(self):
        _FakeLessonPackageRepo.locked = _package(reserved=1)
        with self.assertRaises(InvalidState):
            self._service().void_lesson_package(None, _actor(), 700)
        self.assertEqual(_FakeBookingRepo.calls, [])

    def test_open_booking_blocks_void(self):
        _FakeBookingRepo.open_result = True
        with self.assertRaises(InvalidState):
            self._service().void_lesson_package(None, _actor(), 700)

    def test_already_void_returns_current_view(self):
        _FakeLessonPackageRepo.locked = _package(status="void")

        view = self._service().void_lesson_package(None, _actor(), 700)

        self.assertEqual(view.status, "void")
        self.assertEqual(_FakeBookingRepo.calls, [])

    def test_missing_member_is_storage_error(self):
        _FakeMemberRepo.rows = {}
        with self.assertRaises(StorageError):
            self._service().void_lesson_package(None, _actor(), 700)
        self.assertEqual(_FakeBookingRepo.calls, [])

    def test_missing_package_not_found(self):
        _FakeLessonPackageRepo.get_result = None
        with self.assertRaises(NotFoundError):
            self._service().void_lesson_package(None, _actor(), 700)
        self.assertEqual(_FakeBookingRepo.calls, [])

    def test_receptionist_denied(self):
        with self.assertRaises(PermissionDenied):
            self._service().void_lesson_package(None, _actor("receptionist"), 700)
        self.assertEqual(_FakeBookingRepo.calls, [])

    def test_member_denied(self):
        with self.assertRaises(PermissionDenied):
            self._service().void_lesson_package(
                None, _actor("member", member_id=7), 700,
            )
        self.assertEqual(_FakeBookingRepo.calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
