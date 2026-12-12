"""AccessService 单元测试：三路来源校验、权限、幂等回放与锁定读取值。

仓储与幂等记录用替身对象替换；真实 SQL 与约束由 MySQL 集成用例验证。
替身按「普通读返回旧值、锁定读返回新值」配置，用于固定合同 12.4.4 的口径：
取得业务行锁之后的资格判断与返回视图都取锁定读的返回值。
"""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import src.services.access_service as access_service_module
from src.errors import StorageError
from src.errors.business import (
    ConflictError,
    GymCardNotEligible,
    InvalidInputError,
    InvalidState,
    BookingEntryNotEligible,
    NotFoundError,
    PermissionDenied,
)
from src.models.booking import Booking
from src.models.contracts import (
    Actor,
    BookingEntrySourceInput,
    DurationGymCardEntryAuthorization,
    DurationGymCardEntrySourceInput,
    EntryInput,
    VisitGymCardEntryAuthorization,
    VisitGymCardEntrySourceInput,
)
from src.models.course import CourseSession
from src.models.gym_card import DurationGymCard, GymCard, GymCardAggregate, VisitGymCard
from src.models.gym_entry import GymEntry
from src.models.member import Member
from src.models.operation import OperationRecord
from src.services.access_service import AccessService, normalize_request_id

REQUEST_ID = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"
NOW = datetime(2026, 12, 8, 3, 0, 0, tzinfo=timezone.utc)  # 门店时区 11:00，业务日期 2026-12-08
TODAY = date(2026, 12, 8)
HORIZON = date(2026, 12, 31)


def _actor(role="receptionist", account_id=10, member_id=None):
    return Actor(account_id=account_id, role=role, member_id=member_id, coach_id=None)


def _member(member_id=7, status="active"):
    return Member(
        id=member_id, name="张三", phone=None, status=status,
        archived_at=None, created_at=NOW, updated_at=NOW,
    )


def _card_root(card_id=101, member_id=7, kind="duration", status="active"):
    return GymCard(
        id=card_id, member_id=member_id, product_id=1, kind=kind,
        purchase_sale_item_id=500, gift_grant_id=None, name="年卡",
        status=status, created_at=NOW, updated_at=NOW,
    )


def _duration_row(card_id=101, valid_from=TODAY, valid_until=HORIZON):
    return DurationGymCard(
        gym_card_id=card_id, member_id=7, kind="duration", valid_days=365,
        start_policy="immediate", valid_from=valid_from, valid_until=valid_until,
    )


def _visit_row(card_id=101, member_id=7, remaining_entries=10):
    return VisitGymCard(
        gym_card_id=card_id, member_id=member_id, kind="visit",
        total_entries=10, remaining_entries=remaining_entries,
    )


def _card_aggregate(card, duration=None, visit=None):
    from src.models.contracts import PurchasedGymCardOriginView

    return GymCardAggregate(
        card=card, duration=duration, visit=visit,
        origin=PurchasedGymCardOriginView(sale_order_id=900, sale_item_id=500),
    )


def _booking(booking_id=700, member_id=7, session_id=800, status="reserved"):
    return Booking(
        id=booking_id, member_id=member_id, session_id=session_id,
        lesson_package_id=900, status=status, booked_at=NOW,
        checked_in_at=None, closed_at=None, created_at=NOW, updated_at=NOW,
    )


def _course_session(session_id=800, status="scheduled", starts_at=NOW):
    return CourseSession(
        id=session_id, course_id=60, course_name="私教体验课", kind="private",
        coach_id=20, room_id=30, starts_at=starts_at,
        ends_at=starts_at + timedelta(hours=1), capacity=1, status=status,
        created_at=NOW, updated_at=NOW,
    )


def _entry(entry_id=300, member_id=7, source_kind="visit_gym_card",
           duration_gym_card_id=None, visit_gym_card_id=101, booking_id=None,
           business_date=TODAY, entered_at=NOW, operator_id=10):
    return GymEntry(
        id=entry_id, member_id=member_id, source_kind=source_kind,
        duration_gym_card_id=duration_gym_card_id,
        visit_gym_card_id=visit_gym_card_id, booking_id=booking_id,
        business_date=business_date, entered_at=entered_at, operator_id=operator_id,
    )


def _payload_hash_of(payload: dict) -> str:
    import hashlib
    import json

    return hashlib.sha256(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def _expected_hash(member_id=7, kind="visit_gym_card", source_id=101) -> str:
    if kind == "booking":
        payload = {"member_id": member_id, "source": {"kind": kind, "booking_id": source_id}}
    else:
        payload = {"member_id": member_id, "source": {"kind": kind, "gym_card_id": source_id}}
    return _payload_hash_of(payload)


def _record(operation="register_entry", actor_id=10, payload_hash=None, result_id=300):
    return OperationRecord(
        id=1, request_id=REQUEST_ID, actor_id=actor_id, operation=operation,
        payload_hash=payload_hash if payload_hash is not None else _expected_hash(),
        result_id=result_id, created_at=NOW,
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
    existing = None   # get_by_request（普通预查）返回值
    locked = None     # get_by_request_for_update（锁定复核）返回值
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


class _FakeMemberRepo:
    instances = []
    rows: dict[int, Member] = {}

    def __init__(self, session):
        self._session = session
        _FakeMemberRepo.instances.append(self)

    def lock(self, member_id):
        return _FakeMemberRepo.rows.get(member_id)


class _FakeEntryRepo:
    instances = []
    for_day = None            # get_for_day（只读查询路径）返回值
    locked_day = None         # lock_for_day（登记路径）返回值
    by_id: dict[int, GymEntry] = {}      # get（普通主键读）返回值
    locked_by_id: dict[int, GymEntry] = {}  # lock（主键锁定读）返回值
    created: list[dict] = []
    calls: list[str] = []

    def __init__(self, session):
        self._session = session
        _FakeEntryRepo.instances.append(self)

    def get_for_day(self, member_id, business_date):
        _FakeEntryRepo.calls.append(f"get_for_day:{member_id}:{business_date}")
        return _FakeEntryRepo.for_day

    def lock_for_day(self, member_id, business_date):
        _FakeEntryRepo.calls.append(f"lock_for_day:{member_id}:{business_date}")
        return _FakeEntryRepo.locked_day

    def create(self, **kwargs):
        _FakeEntryRepo.calls.append("create")
        entry_id = 300 + len(_FakeEntryRepo.created)
        _FakeEntryRepo.created.append(kwargs)
        return _entry(
            entry_id=entry_id,
            source_kind=kwargs["source_kind"],
            duration_gym_card_id=kwargs["duration_gym_card_id"],
            visit_gym_card_id=kwargs["visit_gym_card_id"],
            booking_id=kwargs["booking_id"],
            business_date=kwargs["business_date"],
            entered_at=kwargs["entered_at"],
            operator_id=kwargs["operator_id"],
        )

    def get(self, entry_id):
        _FakeEntryRepo.calls.append(f"get:{entry_id}")
        return _FakeEntryRepo.by_id.get(entry_id)

    def lock(self, entry_id):
        _FakeEntryRepo.calls.append(f"lock:{entry_id}")
        return _FakeEntryRepo.locked_by_id.get(entry_id)


class _FakeCardRepo:
    instances = []
    root = None              # lock() 返回值
    duration = None          # lock_duration() 返回值
    visit = None             # lock_visit() 返回值（锁定读）
    aggregate = None         # get() 返回值（普通读，可故意配成旧值）
    decrement_results: list = []  # 依次弹出；元素为 VisitGymCard 或异常实例
    calls: list[str] = []

    def __init__(self, session):
        self._session = session
        _FakeCardRepo.instances.append(self)

    def lock(self, gym_card_id):
        _FakeCardRepo.calls.append(f"lock:{gym_card_id}")
        return _FakeCardRepo.root

    def lock_duration(self, gym_card_id):
        _FakeCardRepo.calls.append(f"lock_duration:{gym_card_id}")
        return _FakeCardRepo.duration

    def lock_visit(self, gym_card_id):
        _FakeCardRepo.calls.append(f"lock_visit:{gym_card_id}")
        return _FakeCardRepo.visit

    def get(self, gym_card_id):
        _FakeCardRepo.calls.append(f"get:{gym_card_id}")
        return _FakeCardRepo.aggregate

    def decrement_visit_entry(self, gym_card_id):
        _FakeCardRepo.calls.append(f"decrement:{gym_card_id}")
        result = _FakeCardRepo.decrement_results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class _FakeBookingRepo:
    instances = []
    targets: dict[int, tuple[int, int]] = {}
    bookings: dict[int, Booking] = {}
    calls: list[str] = []

    def __init__(self, session):
        self._session = session
        _FakeBookingRepo.instances.append(self)

    def find_lock_targets(self, booking_id):
        _FakeBookingRepo.calls.append(f"find_lock_targets:{booking_id}")
        return _FakeBookingRepo.targets.get(booking_id)

    def lock(self, booking_id):
        _FakeBookingRepo.calls.append(f"lock:{booking_id}")
        return _FakeBookingRepo.bookings.get(booking_id)


class _FakeSessionRepo:
    instances = []
    sessions: dict[int, CourseSession] = {}

    def __init__(self, session):
        self._session = session
        _FakeSessionRepo.instances.append(self)

    def lock(self, session_id):
        return _FakeSessionRepo.sessions.get(session_id)


class _FrozenDateTime(datetime):
    """固定时刻的 datetime 替身：now() 恒返回 NOW，其余行为不变。"""

    @classmethod
    def now(cls, tz=None):
        return NOW


class AccessServiceTestBase(unittest.TestCase):
    """替身装配基类：__init__ 里逐项清空类状态，用例之间不串数据。"""

    def setUp(self):
        _FakeOperationRepo.instances.clear()
        _FakeOperationRepo.existing = None
        _FakeOperationRepo.locked = None
        _FakeOperationRepo.created.clear()
        _FakeMemberRepo.instances.clear()
        _FakeMemberRepo.rows.clear()
        _FakeEntryRepo.instances.clear()
        _FakeEntryRepo.for_day = None
        _FakeEntryRepo.locked_day = None
        _FakeEntryRepo.by_id.clear()
        _FakeEntryRepo.locked_by_id.clear()
        _FakeEntryRepo.created.clear()
        _FakeEntryRepo.calls.clear()
        _FakeCardRepo.instances.clear()
        _FakeCardRepo.root = None
        _FakeCardRepo.duration = None
        _FakeCardRepo.visit = None
        _FakeCardRepo.aggregate = None
        _FakeCardRepo.decrement_results.clear()
        _FakeCardRepo.calls.clear()
        _FakeBookingRepo.instances.clear()
        _FakeBookingRepo.targets.clear()
        _FakeBookingRepo.bookings.clear()
        _FakeBookingRepo.calls.clear()
        _FakeSessionRepo.instances.clear()
        _FakeSessionRepo.sessions.clear()

        self._patches = [
            patch.object(access_service_module, "OperationRepository", _FakeOperationRepo),
            patch.object(access_service_module, "MemberRepository", _FakeMemberRepo),
            patch.object(access_service_module, "GymEntryRepository", _FakeEntryRepo),
            patch.object(access_service_module, "GymCardRepository", _FakeCardRepo),
            patch.object(access_service_module, "BookingRepository", _FakeBookingRepo),
            patch.object(access_service_module, "SessionRepository", _FakeSessionRepo),
            patch.object(access_service_module, "datetime", _FrozenDateTime),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def _service(self):
        return AccessService(_FakeAuth(), timezone_name="Asia/Shanghai")


def _seed_visit_card(card_id=101, member_id=7, remaining=10, status="active"):
    _FakeCardRepo.root = _card_root(card_id=card_id, member_id=member_id, kind="visit", status=status)
    _FakeCardRepo.visit = _visit_row(card_id=card_id, member_id=member_id, remaining_entries=remaining)


def _seed_duration_card(card_id=101, member_id=7, status="active",
                        valid_from=TODAY, valid_until=HORIZON):
    _FakeCardRepo.root = _card_root(card_id=card_id, member_id=member_id, kind="duration", status=status)
    _FakeCardRepo.duration = _duration_row(card_id=card_id, valid_from=valid_from, valid_until=valid_until)


def _seed_booking(booking_id=700, member_id=7, session_id=800,
                  booking_status="reserved", session_status="scheduled", starts_at=NOW):
    _FakeBookingRepo.targets[booking_id] = (member_id, session_id)
    _FakeBookingRepo.bookings[booking_id] = _booking(
        booking_id=booking_id, member_id=member_id, session_id=session_id, status=booking_status,
    )
    _FakeSessionRepo.sessions[session_id] = _course_session(
        session_id=session_id, status=session_status, starts_at=starts_at,
    )


class RegisterDurationTests(AccessServiceTestBase):
    def _register(self, source=None, member_status="active", request_id=REQUEST_ID,
                  seed=True):
        _FakeMemberRepo.rows[7] = _member(status=member_status)
        if seed and _FakeCardRepo.root is None:
            _seed_duration_card()
        return self._service().register_entry(
            None, _actor(), EntryInput(member_id=7, source=source or DurationGymCardEntrySourceInput(
                kind="duration_gym_card", gym_card_id=101,
            )),
            request_id,
        )

    def test_duration_first_entry_records_source_without_decrement(self):
        view = self._register()

        self.assertIsInstance(view.authorization, DurationGymCardEntryAuthorization)
        self.assertEqual(view.id, 300)
        self.assertEqual(view.member_id, 7)
        self.assertEqual(view.authorization.gym_card_id, 101)
        self.assertEqual(view.authorization.authorized_at, NOW)
        self.assertEqual(view.operator_id, 10)
        self.assertEqual(view.business_date, TODAY)
        # 期限卡只记入场，不碰次卡余额（CARD-11 要点：期限卡和预约不扣次）。
        self.assertEqual(_FakeEntryRepo.created[0]["source_kind"], "duration_gym_card")
        self.assertEqual(_FakeEntryRepo.created[0]["duration_gym_card_id"], 101)
        self.assertNotIn("decrement:101", _FakeCardRepo.calls)
        # 幂等记录与业务写入同事务；内容摘要按规范载荷计算。
        self.assertEqual(len(_FakeOperationRepo.created), 1)
        record = _FakeOperationRepo.created[0]
        self.assertEqual(record["operation"], "register_entry")
        self.assertEqual(record["result_id"], 300)
        self.assertEqual(record["actor_id"], 10)
        self.assertEqual(record["payload_hash"], _expected_hash(
            member_id=7, kind="duration_gym_card", source_id=101,
        ))

    def test_duration_card_of_other_member_raises_not_found(self):
        _seed_duration_card(member_id=8)

        with self.assertRaises(NotFoundError) as ctx:
            self._register()

        self.assertEqual(str(ctx.exception), "健身房卡不存在")
        self.assertEqual(_FakeEntryRepo.created, [])

    def test_missing_card_raises_not_found(self):
        with self.assertRaises(NotFoundError):
            self._register(seed=False)
        self.assertEqual(_FakeEntryRepo.created, [])

    def test_card_kind_mismatch_rejected_as_not_eligible(self):
        _seed_visit_card()

        with self.assertRaises(GymCardNotEligible) as ctx:
            self._register()

        self.assertEqual(str(ctx.exception), "健身房卡种类与所选来源不符")

    def test_archived_member_card_source_rejected(self):
        _seed_duration_card()

        with self.assertRaises(InvalidState) as ctx:
            self._register(member_status="archived")

        self.assertEqual(str(ctx.exception), "会员已归档，不能使用健身房卡入场")
        self.assertEqual(_FakeEntryRepo.created, [])
        # 归档判断在锁卡之前，不泄露卡的归属信息。
        self.assertEqual(_FakeCardRepo.calls, [])

    def test_not_yet_valid_duration_card_rejected(self):
        _seed_duration_card(valid_from=date(2027, 1, 1))

        with self.assertRaises(GymCardNotEligible) as ctx:
            self._register()

        self.assertEqual(str(ctx.exception), "健身房卡不在有效期内")

    def test_duration_card_expiring_today_is_rejected(self):
        """有效期左闭右开：valid_until 当天已不可用。"""
        _seed_duration_card(valid_until=TODAY)

        with self.assertRaises(GymCardNotEligible) as ctx:
            self._register()

        self.assertEqual(str(ctx.exception), "健身房卡不在有效期内")

    def test_voided_duration_card_rejected(self):
        _seed_duration_card(status="void")

        with self.assertRaises(GymCardNotEligible) as ctx:
            self._register()

        self.assertEqual(str(ctx.exception), "健身房卡已作废")


class RegisterVisitTests(AccessServiceTestBase):
    def _register(self, source=None, card_id=101, member_status="active",
                  request_id=REQUEST_ID):
        _FakeMemberRepo.rows[7] = _member(status=member_status)
        if _FakeCardRepo.root is None:
            _seed_visit_card(card_id=card_id)
        return self._service().register_entry(
            None, _actor(), EntryInput(member_id=7, source=source or VisitGymCardEntrySourceInput(
                kind="visit_gym_card", gym_card_id=card_id,
            )),
            request_id,
        )

    def test_visit_first_entry_decrements_once_and_reports_new_balance(self):
        _FakeCardRepo.decrement_results.append(_visit_row(remaining_entries=9))
        view = self._register()

        self.assertIsInstance(view.authorization, VisitGymCardEntryAuthorization)
        self.assertEqual(view.authorization.gym_card_id, 101)
        # 剩余次数取扣减后的返回值，不是扣减前的锁定行。
        self.assertEqual(view.authorization.remaining_entries, 9)
        self.assertEqual(_FakeCardRepo.calls.count("decrement:101"), 1)
        self.assertEqual(_FakeEntryRepo.created[0]["visit_gym_card_id"], 101)
        self.assertEqual(_FakeOperationRepo.created[0]["result_id"], 300)

    def test_visit_balance_zero_rejected_and_nothing_written(self):
        _FakeCardRepo.decrement_results.append(GymCardNotEligible("次卡余额不足"))

        with self.assertRaises(GymCardNotEligible) as ctx:
            self._register()

        self.assertEqual(str(ctx.exception), "次卡余额不足")
        self.assertEqual(_FakeEntryRepo.created, [])
        self.assertEqual(_FakeOperationRepo.created, [])

    def test_same_day_same_visit_card_reuses_first_with_locked_balance(self):
        """同日重复用同一张次卡：余额已被首次入场扣至 0 仍沿用；视图取锁定读新值。"""
        _FakeEntryRepo.locked_day = _entry(entry_id=300, visit_gym_card_id=101)
        _seed_visit_card(remaining=0)
        # 普通读故意配成扣减前的旧值，锁定读是新值：视图必须取锁定读（合同 12.4.4）。
        _FakeCardRepo.aggregate = _card_aggregate(
            _card_root(kind="visit"), visit=_visit_row(remaining_entries=10),
        )

        view = self._register()

        self.assertEqual(view.id, 300)
        self.assertEqual(view.authorization.remaining_entries, 0)
        # 不再扣次；视图组装也没有走普通读。
        self.assertNotIn("decrement:101", _FakeCardRepo.calls)
        self.assertNotIn("get:101", _FakeCardRepo.calls)
        self.assertEqual(_FakeEntryRepo.created, [])
        # 为本次请求建指向首次记录的操作记录。
        self.assertEqual(_FakeOperationRepo.created[0]["result_id"], 300)

    def test_same_day_other_visit_card_with_zero_balance_rejected(self):
        """同日重复换另一张次卡：余额检查不豁免，余额 0 拒绝。"""
        _FakeEntryRepo.locked_day = _entry(entry_id=300, visit_gym_card_id=102)
        _seed_visit_card(remaining=0)

        with self.assertRaises(GymCardNotEligible) as ctx:
            self._register()

        self.assertEqual(str(ctx.exception), "次卡余额不足")
        self.assertEqual(_FakeEntryRepo.created, [])

    def test_same_day_duplicate_keeps_first_source_and_skips_new_writes(self):
        """同日改用期限卡来源：返回首次（次卡）记录，不写入新入场。"""
        _FakeMemberRepo.rows[7] = _member()
        _FakeEntryRepo.locked_day = _entry(entry_id=300, visit_gym_card_id=101)
        _seed_duration_card()
        _FakeCardRepo.aggregate = _card_aggregate(
            _card_root(kind="visit"), visit=_visit_row(remaining_entries=8),
        )

        view = self._service().register_entry(
            None, _actor(),
            EntryInput(member_id=7, source=DurationGymCardEntrySourceInput(
                kind="duration_gym_card", gym_card_id=101,
            )),
            REQUEST_ID,
        )

        self.assertEqual(view.id, 300)
        self.assertIsInstance(view.authorization, VisitGymCardEntryAuthorization)
        self.assertEqual(view.authorization.remaining_entries, 8)
        self.assertEqual(_FakeEntryRepo.created, [])
        self.assertEqual(_FakeOperationRepo.created[0]["result_id"], 300)

    def test_visit_card_of_other_member_raises_not_found(self):
        _seed_visit_card(member_id=8)

        with self.assertRaises(NotFoundError):
            self._register()
        self.assertEqual(_FakeEntryRepo.created, [])


class ReplayTests(AccessServiceTestBase):
    def _service(self):
        return super()._service()

    def test_same_request_replays_committed_result_without_new_locks(self):
        """同请求编号重试：预查命中后回放原结果，不再取业务行锁、不再写操作记录。"""
        _FakeOperationRepo.existing = _record(result_id=300)
        _FakeEntryRepo.by_id[300] = _entry(entry_id=300, visit_gym_card_id=101)
        _FakeCardRepo.aggregate = _card_aggregate(
            _card_root(kind="visit"), visit=_visit_row(remaining_entries=9),
        )

        view = self._service().register_entry(
            None, _actor(), EntryInput(member_id=7, source=VisitGymCardEntrySourceInput(
                kind="visit_gym_card", gym_card_id=101,
            )),
            REQUEST_ID,
        )

        self.assertEqual(view.id, 300)
        self.assertEqual(_FakeOperationRepo.created, [])
        self.assertEqual(_FakeEntryRepo.created, [])
        # 预查回放发生在取得业务行锁之前：按主键普通读，不走锁定读。
        self.assertIn("get:300", _FakeEntryRepo.calls)
        self.assertNotIn("lock:300", _FakeEntryRepo.calls)
        self.assertNotIn("lock_for_day:7", " ".join(_FakeEntryRepo.calls))
        # 次卡剩余次数按普通读取当前值；没有任何锁定或扣减。
        self.assertEqual(_FakeCardRepo.calls, ["get:101"])

    def test_locked_recheck_replays_via_locked_entry_read(self):
        """等锁期间胜者提交：锁定复核命中，回放按主键锁定读（快照里没有这行）。"""
        _FakeMemberRepo.rows[7] = _member()
        _seed_visit_card()
        _FakeEntryRepo.locked_day = None
        _FakeOperationRepo.locked = _record(result_id=300)
        _FakeEntryRepo.locked_by_id[300] = _entry(entry_id=300, visit_gym_card_id=101)
        # 普通读配置为空（快照不可见），锁定读有值：回放必须取锁定读。

        view = self._service().register_entry(
            None, _actor(), EntryInput(member_id=7, source=VisitGymCardEntrySourceInput(
                kind="visit_gym_card", gym_card_id=101,
            )),
            REQUEST_ID,
        )

        self.assertEqual(view.id, 300)
        self.assertIn("lock:300", _FakeEntryRepo.calls)
        self.assertNotIn("get:300", _FakeEntryRepo.calls)
        self.assertEqual(_FakeOperationRepo.created, [])

    def test_locked_recheck_conflict_skips_winner_entry_lock(self):
        """锁定复核命中但与本次请求不符：直接拒绝，不锁胜者的入场行。"""
        _FakeMemberRepo.rows[7] = _member()
        _seed_visit_card()
        _FakeEntryRepo.locked_day = None
        _FakeOperationRepo.locked = _record(actor_id=11, result_id=300)
        _FakeEntryRepo.locked_by_id[300] = _entry(entry_id=300, visit_gym_card_id=101)

        with self.assertRaises(ConflictError) as ctx:
            self._service().register_entry(
                None, _actor(), EntryInput(member_id=7, source=VisitGymCardEntrySourceInput(
                    kind="visit_gym_card", gym_card_id=101,
                )),
                REQUEST_ID,
            )

        self.assertEqual(str(ctx.exception), "该请求编号已用于其他内容，请使用新的请求编号")
        # 核对先于读取入场行：结果编号没有出现在 lock 的调用记录里；
        # lock_for_day 是同日唯一键的另一把锁，与本断言无关。
        self.assertNotIn("lock:300", _FakeEntryRepo.calls)

    def test_replay_rejects_other_operation(self):
        _FakeOperationRepo.existing = _record(operation="sell_gym_card")

        with self.assertRaises(ConflictError) as ctx:
            self._service().register_entry(
                None, _actor(), EntryInput(member_id=7, source=VisitGymCardEntrySourceInput(
                    kind="visit_gym_card", gym_card_id=101,
                )),
                REQUEST_ID,
            )

        self.assertEqual(str(ctx.exception), "该请求编号已用于其他内容，请使用新的请求编号")

    def test_replay_rejects_other_actor(self):
        _FakeOperationRepo.existing = _record(actor_id=11)

        with self.assertRaises(ConflictError):
            self._service().register_entry(
                None, _actor(), EntryInput(member_id=7, source=VisitGymCardEntrySourceInput(
                    kind="visit_gym_card", gym_card_id=101,
                )),
                REQUEST_ID,
            )

    def test_replay_rejects_other_payload(self):
        _FakeOperationRepo.existing = _record(payload_hash="0" * 64)

        with self.assertRaises(ConflictError):
            self._service().register_entry(
                None, _actor(), EntryInput(member_id=7, source=VisitGymCardEntrySourceInput(
                    kind="visit_gym_card", gym_card_id=202,
                )),
                REQUEST_ID,
            )

    def test_replay_missing_entry_raises_storage_error(self):
        _FakeOperationRepo.existing = _record(result_id=300)

        with self.assertRaises(StorageError) as ctx:
            self._service().register_entry(
                None, _actor(), EntryInput(member_id=7, source=VisitGymCardEntrySourceInput(
                    kind="visit_gym_card", gym_card_id=101,
                )),
                REQUEST_ID,
            )

        self.assertEqual(str(ctx.exception), "原请求的入场记录不存在，无法重放结果")


class RegisterBookingTests(AccessServiceTestBase):
    def _register(self, booking_id=700, member_status="active", request_id=REQUEST_ID,
                  seed=True, booking_status="reserved", session_status="scheduled",
                  starts_at=NOW):
        _FakeMemberRepo.rows[7] = _member(status=member_status)
        if seed:
            _seed_booking(booking_id=booking_id, member_id=7,
                          booking_status=booking_status, session_status=session_status,
                          starts_at=starts_at)
        return self._service().register_entry(
            None, _actor(), EntryInput(member_id=7, source=BookingEntrySourceInput(
                kind="booking", booking_id=booking_id,
            )),
            request_id,
        )

    def test_booking_source_creates_entry_without_touching_balance(self):
        view = self._register()

        self.assertEqual(view.id, 300)
        self.assertEqual(view.authorization.kind, "booking")
        self.assertEqual(view.authorization.booking_id, 700)
        created = _FakeEntryRepo.created[0]
        self.assertEqual(created["booking_id"], 700)
        self.assertIsNone(created["visit_gym_card_id"])
        self.assertEqual(_FakeCardRepo.calls, [])
        self.assertEqual(_FakeOperationRepo.created[0]["result_id"], 300)
        self.assertEqual(
            _FakeOperationRepo.created[0]["payload_hash"],
            _expected_hash(member_id=7, kind="booking", source_id=700),
        )

    def test_missing_booking_raises_not_found(self):
        with self.assertRaises(NotFoundError):
            self._register(seed=False)
        self.assertEqual(_FakeEntryRepo.created, [])

    def test_booking_of_other_member_raises_not_found(self):
        _seed_booking(member_id=8)

        with self.assertRaises(NotFoundError) as ctx:
            self._register(seed=False)

        self.assertEqual(str(ctx.exception), "预约不存在")

    def test_cancelled_session_rejected(self):
        with self.assertRaises(BookingEntryNotEligible) as ctx:
            self._register(session_status="cancelled")

        self.assertEqual(str(ctx.exception), "预约课次已取消")

    def test_booking_session_on_another_day_rejected(self):
        with self.assertRaises(BookingEntryNotEligible) as ctx:
            self._register(starts_at=NOW + timedelta(days=2))

        self.assertEqual(str(ctx.exception), "预约课次不在今天")

    def test_booking_session_later_today_allowed(self):
        """课次开始时刻晚于当前时刻、同属当天：该业务日期全天可登记（合同 12.3.7）。"""
        starts_later_today = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)  # 门店 20:00

        view = self._register(starts_at=starts_later_today)

        self.assertEqual(view.authorization.kind, "booking")
        self.assertEqual(view.authorization.booking_id, 700)
        self.assertEqual(_FakeEntryRepo.created[0]["booking_id"], 700)

    def test_completed_booking_allowed_for_active_member(self):
        view = self._register(booking_status="completed", session_status="completed")

        self.assertEqual(view.authorization.booking_id, 700)

    def test_archived_member_reserved_booking_allowed(self):
        """归档会员的归档前开放预约仍可作当日来源（合同 13.5.1）。"""
        view = self._register(member_status="archived")

        self.assertEqual(view.authorization.booking_id, 700)
        self.assertEqual(_FakeEntryRepo.created[0]["booking_id"], 700)

    def test_archived_member_completed_booking_rejected(self):
        with self.assertRaises(BookingEntryNotEligible) as ctx:
            self._register(member_status="archived",
                           booking_status="completed", session_status="completed")

        self.assertEqual(str(ctx.exception), "预约状态不允许作为入场来源")

    def test_archived_member_cancelled_session_rejected(self):
        with self.assertRaises(BookingEntryNotEligible) as ctx:
            self._register(member_status="archived", session_status="cancelled")

        self.assertEqual(str(ctx.exception), "预约课次已取消")


class RegisterRoleAndInputTests(AccessServiceTestBase):
    def test_member_role_cannot_register(self):
        with self.assertRaises(PermissionDenied) as ctx:
            self._service().register_entry(
                None, _actor(role="member", member_id=7),
                EntryInput(member_id=7, source=VisitGymCardEntrySourceInput(
                    kind="visit_gym_card", gym_card_id=101,
                )),
                REQUEST_ID,
            )

        self.assertEqual(str(ctx.exception), "只有前台和管理员可以登记入场")

    def test_coach_role_cannot_register(self):
        with self.assertRaises(PermissionDenied):
            self._service().register_entry(
                None, _actor(role="coach"),
                EntryInput(member_id=7, source=VisitGymCardEntrySourceInput(
                    kind="visit_gym_card", gym_card_id=101,
                )),
                REQUEST_ID,
            )

    def test_invalid_inputs_rejected_before_locks(self):
        cases = [
            EntryInput(member_id=0, source=VisitGymCardEntrySourceInput(
                kind="visit_gym_card", gym_card_id=101)),
            EntryInput(member_id=7, source=VisitGymCardEntrySourceInput(
                kind="visit_gym_card", gym_card_id=0)),
            EntryInput(member_id=7, source=DurationGymCardEntrySourceInput(
                kind="visit_gym_card", gym_card_id=101)),  # kind 与类型配错
            EntryInput(member_id=7, source="visit_gym_card"),  # 不是来源对象
            EntryInput(member_id=7, source=VisitGymCardEntrySourceInput(
                kind="visit_gym_card", gym_card_id=101)),
        ]
        for index, data in enumerate(cases):
            request_id = REQUEST_ID if index < len(cases) - 1 else "not-a-uuid"
            with self.subTest(index=index), self.assertRaises(InvalidInputError):
                self._service().register_entry(None, _actor(), data, request_id)
        self.assertEqual(_FakeEntryRepo.created, [])
        self.assertEqual(_FakeCardRepo.calls, [])

    def test_uppercase_request_id_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().register_entry(
                None, _actor(), EntryInput(member_id=7, source=VisitGymCardEntrySourceInput(
                    kind="visit_gym_card", gym_card_id=101,
                )),
                REQUEST_ID.upper(),
            )

    def test_normalize_request_id_accepts_canonical_and_rejects_rest(self):
        self.assertEqual(normalize_request_id(REQUEST_ID), REQUEST_ID)
        with self.assertRaises(InvalidInputError):
            normalize_request_id(REQUEST_ID[:-1] + "F")  # 大写结尾
        with self.assertRaises(InvalidInputError):
            normalize_request_id(123)
        with self.assertRaises(InvalidInputError):
            normalize_request_id("abc")


class GetTodayEntryTests(AccessServiceTestBase):
    def test_returns_entry_for_today(self):
        _FakeEntryRepo.for_day = _entry(entry_id=300)
        _FakeCardRepo.aggregate = _card_aggregate(
            _card_root(kind="visit"), visit=_visit_row(remaining_entries=9),
        )
        view = self._service().get_today_entry(None, _actor(), 7)

        self.assertEqual(view.id, 300)
        self.assertEqual(view.authorization.remaining_entries, 9)
        self.assertIn(f"get_for_day:7:{TODAY}", _FakeEntryRepo.calls)

    def test_no_record_raises_not_found(self):
        with self.assertRaises(NotFoundError) as ctx:
            self._service().get_today_entry(None, _actor(), 7)

        self.assertEqual(str(ctx.exception), "该会员今日尚无入场记录")

    def test_coach_cannot_query(self):
        with self.assertRaises(PermissionDenied) as ctx:
            self._service().get_today_entry(None, _actor(role="coach"), 7)

        self.assertEqual(str(ctx.exception), "教练不能查询门禁记录")

    def test_member_cannot_query_others(self):
        with self.assertRaises(NotFoundError) as ctx:
            self._service().get_today_entry(
                None, _actor(role="member", member_id=7), 8,
            )

        self.assertEqual(str(ctx.exception), "会员档案不存在")

    def test_member_queries_self(self):
        _FakeEntryRepo.for_day = _entry(entry_id=300)
        _FakeCardRepo.aggregate = _card_aggregate(
            _card_root(kind="visit"), visit=_visit_row(remaining_entries=9),
        )
        view = self._service().get_today_entry(
            None, _actor(role="member", member_id=7), 7,
        )

        self.assertEqual(view.id, 300)

    def test_member_query_with_invalid_id_rejected_before_scope_check(self):
        """会员编号的格式校验先于查询范围判断，非法编号不读任何仓储。"""
        with self.assertRaises(InvalidInputError):
            self._service().get_today_entry(None, _actor(role="member", member_id=7), 0)

        self.assertEqual(_FakeEntryRepo.calls, [])

    def test_receptionist_invalid_member_id_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().get_today_entry(None, _actor(), 0)


class GetEntryByRequestTests(AccessServiceTestBase):
    def test_returns_original_entry_for_owner(self):
        _FakeOperationRepo.existing = _record(operation="register_entry", actor_id=10, result_id=300)
        _FakeEntryRepo.by_id[300] = _entry(entry_id=300)
        _FakeCardRepo.aggregate = _card_aggregate(
            _card_root(kind="visit"), visit=_visit_row(remaining_entries=9),
        )

        view = self._service().get_entry_by_request(None, _actor(), REQUEST_ID)

        self.assertEqual(view.id, 300)
        self.assertEqual(view.authorization.remaining_entries, 9)

    def test_unknown_request_raises_not_found(self):
        with self.assertRaises(NotFoundError) as ctx:
            self._service().get_entry_by_request(None, _actor(), REQUEST_ID)

        self.assertEqual(str(ctx.exception), "该请求编号没有对应的入场结果")

    def test_other_operation_raises_conflict(self):
        _FakeOperationRepo.existing = _record(operation="sell_gym_card")

        with self.assertRaises(ConflictError) as ctx:
            self._service().get_entry_by_request(None, _actor(), REQUEST_ID)

        self.assertEqual(str(ctx.exception), "该请求编号对应其他操作")

    def test_other_actor_gets_not_found(self):
        """仅原操作者可核实（合同 13.5.2，不设管理员例外），且不泄露存在性。"""
        _FakeOperationRepo.existing = _record(actor_id=11)

        with self.assertRaises(NotFoundError) as ctx:
            self._service().get_entry_by_request(None, _actor(), REQUEST_ID)

        self.assertEqual(str(ctx.exception), "该请求编号没有对应的入场结果")

    def test_other_actor_other_operation_gets_not_found(self):
        """别人的、属于其他操作的请求编号先按操作者判断，不泄露编号存在（合同 12.7.1）。"""
        _FakeOperationRepo.existing = _record(operation="sell_gym_card", actor_id=11)

        with self.assertRaises(NotFoundError) as ctx:
            self._service().get_entry_by_request(None, _actor(), REQUEST_ID)

        self.assertEqual(str(ctx.exception), "该请求编号没有对应的入场结果")

    def test_missing_entry_row_raises_storage_error(self):
        _FakeOperationRepo.existing = _record(result_id=300)

        with self.assertRaises(StorageError) as ctx:
            self._service().get_entry_by_request(None, _actor(), REQUEST_ID)

        self.assertEqual(str(ctx.exception), "原请求的入场记录不存在")

    def test_malformed_request_id_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._service().get_entry_by_request(None, _actor(), "nope")


if __name__ == "__main__":
    unittest.main(verbosity=2)
