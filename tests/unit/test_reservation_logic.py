"""ReservationLogic 的单元测试：事务边界、1062 回放、1213 重试、候选漂移重开与提交后日志。

会话工厂、事务上下文、领域服务、日志函数与各仓储都用替身，不连接数据库；
真实回滚、行锁与并发由 MySQL 集成用例验证。cancel_session 的当前时刻用
固定时钟替换，保证开课边界判定稳定。
"""

from __future__ import annotations

import unittest
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

import src.logic.reservation_logic as reservation_logic_module
from src.errors import (
    ConflictError,
    InvalidInputError,
    InvalidState,
    NotFoundError,
    OutcomeUnknownError,
    StorageError,
)
from src.logging import Operation
from src.models.contracts import Actor, BookingInput, BookingQuery
from src.logic.reservation_logic import ReservationLogic
from src.services.course_service import _cancel_session_payload_hash

RID = str(uuid.uuid4())
SESSION_ID = 5
SESSION_START = datetime(2026, 11, 8, 8, tzinfo=timezone.utc)

MEMBER = Actor(account_id=11, role="member", member_id=1, coach_id=None)
ADMIN = Actor(account_id=16, role="admin", member_id=None, coach_id=None)

BOOKING_DATA = BookingInput(member_id=1, session_id=1, lesson_package_id=16)


class _FixedClock:
    """替换 reservation_logic.datetime 的固定时钟，早于测试课次的开始时刻。"""

    def __init__(self, start: datetime) -> None:
        self.now_value = start

    def now(self, tz=None) -> datetime:
        return self.now_value


def _session_view(session_id=7) -> SimpleNamespace:
    return SimpleNamespace(id=session_id)


def _booking_row(booking_id, member_id=1, package_id=16) -> SimpleNamespace:
    return SimpleNamespace(id=booking_id, member_id=member_id, lesson_package_id=package_id)


def _waitlist_row(entry_id) -> SimpleNamespace:
    return SimpleNamespace(id=entry_id)


def _cancel_record(
    operation="cancel_session", actor_id=16, session_id=SESSION_ID,
) -> SimpleNamespace:
    """取消课次的操作记录替身；内容摘要按合同 12.7.1 由课次编号算出。"""
    return SimpleNamespace(
        operation=operation, actor_id=actor_id,
        payload_hash=_cancel_session_payload_hash(session_id), result_id=session_id,
    )


class _Duplicate(Exception):
    """伪装的 DBAPI 异常：args[0] 模仿 MySQL 错误码。"""


def _duplicate_key_error() -> IntegrityError:
    return IntegrityError(
        "INSERT INTO operation_records ...",
        {},
        _Duplicate(1062, "Duplicate entry '...' for key 'uq_operation_request'"),
    )


def _foreign_key_error() -> IntegrityError:
    return IntegrityError(
        "INSERT INTO operation_records ...",
        {},
        _Duplicate(1452, "Cannot add or update a child row"),
    )


class _Deadlock(Exception):
    """伪装的 DBAPI 异常：带 1213 参数，模仿驱动层的死锁错误。"""


def _deadlock_error() -> OperationalError:
    return OperationalError("UPDATE bookings SET ...", {}, _Deadlock(1213, "Deadlock found"))


class _FakeSession:
    def __init__(self):
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.closed = True
        return False


class _FakeTransaction:
    def __init__(self, session, *, request_id=None, record_id=None, fail_commit=False):
        self._session = session
        self.request_id = request_id
        self.record_id = record_id
        self._fail_commit = fail_commit
        self.entered = False
        self.exited_with = None

    def __enter__(self):
        self.entered = True
        return self._session

    def __exit__(self, exc_type, exc, tb):
        self.exited_with = exc_type
        if exc_type is None and self._fail_commit:
            raise OutcomeUnknownError(
                "事务提交结果未知", request_id=self.request_id, record_id=self.record_id
            )
        return False


class _FakeBookingService:
    """预约服务替身：记录每次调用；outcomes 按调用次序消费，耗尽后重复最后一项。"""

    def __init__(self, outcomes=()):
        self.calls: list[tuple] = []
        self._outcomes = list(outcomes)

    def _handle(self, call):
        self.calls.append(call)
        if not self._outcomes:
            return None
        outcome = self._outcomes.pop(0) if len(self._outcomes) > 1 else self._outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def book(self, session, actor, data, request_id):
        return self._handle(("book", data, request_id))

    def cancel(self, session, actor, booking_id, request_id):
        return self._handle(("cancel", booking_id, request_id))

    def get_booking(self, session, actor, booking_id):
        return self._handle(("get_booking", booking_id))

    def get_booking_by_request(self, session, actor, request_id):
        return self._handle(("get_booking_by_request", request_id))

    def list_bookings(self, session, actor, query):
        return self._handle(("list_bookings",))

    def cancel_for_session(self, session, booking_id, closed_at):
        return self._handle(("cancel_for_session", booking_id, closed_at))


class _FakeCourseService:
    """课程服务替身：取消课次与按编号核实分别记录调用与结果队列。"""

    def __init__(self, cancel_outcomes=(), replay_outcomes=()):
        self.cancel_calls: list[tuple] = []
        self.replay_calls: list[tuple] = []
        self._cancel_outcomes = list(cancel_outcomes)
        self._replay_outcomes = list(replay_outcomes)

    def _take(self, outcomes):
        if not outcomes:
            return None
        outcome = outcomes.pop(0) if len(outcomes) > 1 else outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def cancel_session(self, session, actor, session_id, request_id):
        self.cancel_calls.append((session_id, request_id))
        return self._take(self._cancel_outcomes)

    def get_session_by_request(self, session, actor, request_id):
        self.replay_calls.append((request_id,))
        return self._take(self._replay_outcomes)


class _FakeWaitlistService:
    """候补服务替身：按队列返回课次候选，耗尽后恒返回空元组。"""

    def __init__(self, outcomes=()):
        self.calls: list[int] = []
        self._outcomes = list(outcomes)

    def list_waiting_for_session(self, session, session_id):
        self.calls.append(session_id)
        if not self._outcomes:
            return ()
        outcome = self._outcomes.pop(0) if len(self._outcomes) > 1 else self._outcomes[0]
        return outcome

    def has_waiting_for_member_session(self, session, member_id, session_id):
        return False


class _FakeLockRepo:
    """记录 lock 调用次序的仓储替身；脚本耗尽后返回 default 构造的行对象。"""

    def __init__(self, outcomes=(), default=None):
        self.lock_calls: list[int] = []
        self._outcomes = list(outcomes)
        self._default = default if default is not None else SimpleNamespace()

    def lock(self, item_id):
        self.lock_calls.append(item_id)
        if self._outcomes:
            return self._outcomes.pop(0)
        return self._default


class _FakeBookingRepo(_FakeLockRepo):
    def __init__(self, lock_outcomes=(), list_outcomes=()):
        super().__init__(lock_outcomes)
        self._list_outcomes = list(list_outcomes)

    def list_open_for_session(self, session_id):
        if self._list_outcomes:
            return self._list_outcomes.pop(0)
        return ()


class _FakeOperationRepo:
    """操作记录仓储替身；later_record 是第二次及以后按编号读取时返回的记录。

    并发场景里胜者在本事务预查之后才提交：第一次读到空，并发冲突后的回放读到胜者记录。
    """

    def __init__(self, record=None, error=None, later_record=None):
        self._record = record
        self._later_record = record if later_record is None else later_record
        self._error = error
        self._reads = 0

    def get_by_request(self, request_id):
        if self._error is not None:
            raise self._error
        self._reads += 1
        return self._record if self._reads == 1 else self._later_record

    def get_by_request_for_update(self, request_id):
        return None


class ReservationLogicTestBase(unittest.TestCase):
    def setUp(self):
        self.opened: list[_FakeSession] = []
        self.transactions: list[_FakeTransaction] = []
        self.logged: list[dict] = []
        self.reported: list[tuple] = []
        self._fail_commit = False

        def transaction_factory(session, *, request_id=None, record_id=None):
            # 提交未知只模拟在写事务上：取消课次的只读候选事务不携带请求编号。
            tx = _FakeTransaction(
                session, request_id=request_id, record_id=record_id,
                fail_commit=self._fail_commit and request_id is not None,
            )
            self.transactions.append(tx)
            return tx

        def session_factory():
            session = _FakeSession()
            self.opened.append(session)
            return session

        def log_event(level, **fields):
            self.logged.append(fields)

        def report_log_failure(operation, exc):
            self.reported.append((operation, exc))

        for patch_target, replacement in (
            ("transaction", transaction_factory),
            ("log_event", log_event),
            ("report_log_failure", report_log_failure),
        ):
            item = patch.object(reservation_logic_module, patch_target, replacement)
            item.start()
            self.addCleanup(item.stop)
        clock = _FixedClock(datetime(2026, 11, 7, 8, tzinfo=timezone.utc))
        clock_patch = patch.object(reservation_logic_module, "datetime", clock)
        clock_patch.start()
        self.addCleanup(clock_patch.stop)
        self.logic = ReservationLogic(session_factory, None, None, None, None)  # type: ignore[arg-type]

    def _wire(
        self,
        booking_outcomes=(),
        cancel_outcomes=(),
        replay_outcomes=(),
        waitlist_outcomes=(),
    ) -> tuple[_FakeBookingService, _FakeCourseService, _FakeWaitlistService]:
        booking = _FakeBookingService(booking_outcomes)
        course = _FakeCourseService(cancel_outcomes, replay_outcomes)
        waitlist = _FakeWaitlistService(waitlist_outcomes)
        self.logic._booking_service = booking
        self.logic._course_service = course
        self.logic._waitlist_service = waitlist
        return booking, course, waitlist

    def _wire_repos(
        self,
        *,
        operation=None,
        booking=None,
        member=None,
        session=None,
        packages=None,
    ) -> tuple[_FakeOperationRepo, _FakeBookingRepo, _FakeLockRepo, _FakeLockRepo, _FakeLockRepo]:
        operation = operation or _FakeOperationRepo()
        booking = booking or _FakeBookingRepo()
        member = member or _FakeLockRepo()
        session_repo = session or _FakeLockRepo(default=SimpleNamespace(starts_at=SESSION_START))
        packages = packages or _FakeLockRepo()
        for class_name, fake in (
            ("OperationRepository", operation),
            ("BookingRepository", booking),
            ("MemberRepository", member),
            ("SessionRepository", session_repo),
            ("LessonPackageRepository", packages),
        ):
            item = patch.object(reservation_logic_module, class_name, lambda s, fake=fake: fake)
            item.start()
            self.addCleanup(item.stop)
        return operation, booking, member, session_repo, packages

    def _written_request_ids(self) -> list:
        return [tx.request_id for tx in self.transactions if tx.request_id is not None]


# ===== 创建预约入口 =====


class BookEntryTest(ReservationLogicTestBase):
    def test_book_rejects_malformed_request_id_before_session(self):
        self._wire()
        for bad in ("not-a-uuid", RID.upper(), ""):
            with self.subTest(request_id=bad):
                with self.assertRaises(InvalidInputError):
                    self.logic.book(MEMBER, BOOKING_DATA, bad)
        self.assertEqual(self.opened, [])
        self.assertEqual(self.transactions, [])

    def test_book_commits_and_logs_with_request_id(self):
        booking, _, _ = self._wire([_session_view()])

        result = self.logic.book(MEMBER, BOOKING_DATA, RID)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.transactions), 1)
        self.assertEqual(self.transactions[0].request_id, RID)
        self.assertTrue(self.transactions[0].entered)
        self.assertIsNone(self.transactions[0].exited_with)
        self.assertTrue(self.opened[0].closed)
        self.assertEqual(booking.calls[0][2], RID)
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.logged[0]["operation"], Operation.BOOKING_CREATE.value)
        self.assertEqual(self.logged[0]["outcome"], "success")
        self.assertEqual(self.logged[0]["actor_id"], 11)
        self.assertEqual(self.logged[0]["request_id"], RID)
        self.assertEqual(self.logged[0]["result_id"], 7)

    def test_book_duplicate_key_replays_in_new_transaction(self):
        booking, _, _ = self._wire([_duplicate_key_error(), _session_view()])

        result = self.logic.book(MEMBER, BOOKING_DATA, RID)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.opened), 2)
        self.assertEqual(self._written_request_ids(), [RID, RID])
        self.assertEqual([call[0] for call in booking.calls], ["book", "book"])
        self.assertEqual(len(self.logged), 1)

    def test_book_duplicate_key_twice_maps_to_storage(self):
        self._wire([_duplicate_key_error()])

        with self.assertRaises(StorageError) as ctx:
            self.logic.book(MEMBER, BOOKING_DATA, RID)
        self.assertEqual(str(ctx.exception), "同一请求编号并发提交，请按原编号核实结果")

    def test_book_other_integrity_error_maps_to_storage(self):
        self._wire([_foreign_key_error()])

        with self.assertRaises(StorageError) as ctx:
            self.logic.book(MEMBER, BOOKING_DATA, RID)
        self.assertEqual(str(ctx.exception), "预约失败")
        self.assertIsInstance(ctx.exception.__cause__, IntegrityError)
        self.assertEqual(len(self.opened), 1)
        self.assertEqual(self.logged, [])

    def test_book_deadlock_retries_once_same_request_id(self):
        booking, _, _ = self._wire([_deadlock_error(), _session_view()])

        result = self.logic.book(MEMBER, BOOKING_DATA, RID)

        self.assertEqual(result.id, 7)
        self.assertEqual(self._written_request_ids(), [RID, RID])
        self.assertEqual(len(self.logged), 1)

    def test_book_second_deadlock_maps_to_storage(self):
        self._wire([_deadlock_error(), _deadlock_error()])

        with self.assertRaises(StorageError) as ctx:
            self.logic.book(MEMBER, BOOKING_DATA, RID)
        self.assertEqual(str(ctx.exception), "预约失败")
        self.assertIsInstance(ctx.exception.__cause__, OperationalError)
        # 只重试一次：两次死锁后不再有第三个事务。
        self.assertEqual(len(self.transactions), 2)
        self.assertEqual(self.logged, [])

    def test_book_sqlalchemy_error_maps_to_storage(self):
        self._wire([SQLAlchemyError("boom")])

        with self.assertRaises(StorageError) as ctx:
            self.logic.book(MEMBER, BOOKING_DATA, RID)
        self.assertEqual(str(ctx.exception), "预约失败")
        self.assertIsInstance(ctx.exception.__cause__, SQLAlchemyError)
        self.assertEqual(self.logged, [])

    def test_book_commit_unknown_propagates_with_request_and_result_ids(self):
        self._wire([_session_view()])
        self._fail_commit = True

        with self.assertRaises(OutcomeUnknownError) as ctx:
            self.logic.book(MEMBER, BOOKING_DATA, RID)

        self.assertEqual(ctx.exception.request_id, RID)
        self.assertEqual(ctx.exception.record_id, 7)
        self.assertEqual(len(self.transactions), 1)
        self.assertEqual(self.logged, [])

    def test_book_business_error_propagates_without_logging(self):
        self._wire([ConflictError("该会员在该课次已有预约记录")])

        with self.assertRaises(ConflictError):
            self.logic.book(MEMBER, BOOKING_DATA, RID)
        self.assertEqual(self.transactions[0].exited_with, ConflictError)
        self.assertTrue(self.opened[0].closed)
        self.assertEqual(self.logged, [])

    def test_book_log_failure_keeps_committed_result(self):
        self._wire([_session_view()])

        def failing_log_event(level, **fields):
            raise RuntimeError("log sink down")

        with patch.object(reservation_logic_module, "log_event", failing_log_event):
            result = self.logic.book(MEMBER, BOOKING_DATA, RID)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.reported), 1)
        self.assertEqual(self.reported[0][0], Operation.BOOKING_CREATE.value)
        self.assertIsInstance(self.reported[0][1], RuntimeError)


# ===== 取消预约入口 =====


class CancelEntryTest(ReservationLogicTestBase):
    def test_cancel_commits_and_logs_with_request_id(self):
        booking, _, _ = self._wire([_session_view()])

        result = self.logic.cancel(MEMBER, 3, RID)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.transactions), 1)
        self.assertEqual(self.transactions[0].request_id, RID)
        self.assertEqual(booking.calls[0], ("cancel", 3, RID))
        self.assertEqual(self.logged[0]["operation"], Operation.BOOKING_CANCEL.value)
        self.assertEqual(self.logged[0]["request_id"], RID)
        self.assertEqual(self.logged[0]["result_id"], 7)

    def test_cancel_duplicate_key_replays_in_new_transaction(self):
        self._wire([_duplicate_key_error(), _session_view()])

        result = self.logic.cancel(MEMBER, 3, RID)

        self.assertEqual(result.id, 7)
        self.assertEqual(self._written_request_ids(), [RID, RID])

    def test_cancel_other_integrity_error_maps_to_storage(self):
        self._wire([_foreign_key_error()])

        with self.assertRaises(StorageError) as ctx:
            self.logic.cancel(MEMBER, 3, RID)
        self.assertEqual(str(ctx.exception), "取消预约失败")
        self.assertEqual(self.logged, [])

    def test_cancel_deadlock_retries_once_same_request_id(self):
        self._wire([_deadlock_error(), _session_view()])

        result = self.logic.cancel(MEMBER, 3, RID)

        self.assertEqual(result.id, 7)
        self.assertEqual(self._written_request_ids(), [RID, RID])
        self.assertEqual(len(self.logged), 1)

    def test_cancel_second_deadlock_maps_to_storage(self):
        self._wire([_deadlock_error(), _deadlock_error()])

        with self.assertRaises(StorageError) as ctx:
            self.logic.cancel(MEMBER, 3, RID)
        self.assertEqual(str(ctx.exception), "取消预约失败")
        self.assertEqual(len(self.transactions), 2)

    def test_cancel_sqlalchemy_error_maps_to_storage(self):
        self._wire([SQLAlchemyError("boom")])

        with self.assertRaises(StorageError) as ctx:
            self.logic.cancel(MEMBER, 3, RID)
        self.assertEqual(str(ctx.exception), "取消预约失败")
        self.assertEqual(self.logged, [])

    def test_cancel_commit_unknown_propagates_with_request_and_result_ids(self):
        self._wire([_session_view()])
        self._fail_commit = True

        with self.assertRaises(OutcomeUnknownError) as ctx:
            self.logic.cancel(MEMBER, 3, RID)

        self.assertEqual(ctx.exception.request_id, RID)
        self.assertEqual(ctx.exception.record_id, 7)


# ===== 查询与核实入口 =====


class BookingQueryEntriesTest(ReservationLogicTestBase):
    def test_get_booking_uses_short_transaction_without_logging(self):
        booking, _, _ = self._wire([_session_view()])

        result = self.logic.get_booking(MEMBER, 3)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.transactions), 1)
        self.assertIsNone(self.transactions[0].request_id)
        self.assertEqual(booking.calls, [("get_booking", 3)])
        self.assertTrue(self.opened[0].closed)
        self.assertEqual(self.logged, [])

    def test_get_booking_sqlalchemy_error_maps_to_storage(self):
        self._wire([SQLAlchemyError("boom")])

        with self.assertRaises(StorageError) as ctx:
            self.logic.get_booking(MEMBER, 3)
        self.assertEqual(str(ctx.exception), "查询预约失败")
        self.assertIsInstance(ctx.exception.__cause__, SQLAlchemyError)

    def test_get_booking_by_request_validates_before_session(self):
        self._wire()
        for bad in ("not-a-uuid", ""):
            with self.subTest(request_id=bad):
                with self.assertRaises(InvalidInputError):
                    self.logic.get_booking_by_request(MEMBER, bad)
        self.assertEqual(self.opened, [])

    def test_get_booking_by_request_uses_short_transaction_without_logging(self):
        booking, _, _ = self._wire(booking_outcomes=[_session_view()])

        result = self.logic.get_booking_by_request(MEMBER, RID)

        self.assertEqual(result.id, 7)
        self.assertIsNone(self.transactions[0].request_id)
        self.assertEqual(booking.calls, [("get_booking_by_request", RID)])
        self.assertEqual(self.logged, [])

    def test_get_booking_by_request_sqlalchemy_error_maps_to_storage(self):
        self._wire(booking_outcomes=[SQLAlchemyError("boom")])

        with self.assertRaises(StorageError) as ctx:
            self.logic.get_booking_by_request(MEMBER, RID)
        self.assertEqual(str(ctx.exception), "核实预约结果失败")

    def test_list_bookings_uses_short_transaction_without_logging(self):
        booking, _, _ = self._wire([_session_view()])

        result = self.logic.list_bookings(MEMBER, BookingQuery())

        self.assertEqual(result.id, 7)
        self.assertIsNone(self.transactions[0].request_id)
        self.assertEqual(booking.calls, [("list_bookings",)])
        self.assertEqual(self.logged, [])

    def test_list_bookings_sqlalchemy_error_maps_to_storage(self):
        self._wire([SQLAlchemyError("boom")])

        with self.assertRaises(StorageError) as ctx:
            self.logic.list_bookings(MEMBER, BookingQuery())
        self.assertEqual(str(ctx.exception), "查询预约列表失败")


# ===== 取消课次编排 =====


class CancelSessionOrchestrationTest(ReservationLogicTestBase):
    def test_cancel_session_rejects_malformed_request_id_before_session(self):
        self._wire()
        for bad in ("not-a-uuid", ""):
            with self.subTest(request_id=bad):
                with self.assertRaises(InvalidInputError):
                    self.logic.cancel_session(ADMIN, SESSION_ID, bad)
        self.assertEqual(self.opened, [])

    def test_cancel_session_empty_candidates_cancels_and_logs(self):
        self._wire(cancel_outcomes=[_session_view(SESSION_ID)])
        self._wire_repos()

        result = self.logic.cancel_session(ADMIN, SESSION_ID, RID)

        self.assertEqual(result.id, SESSION_ID)
        # 只读候选事务一次、写事务一次；写事务携带请求编号与课次编号。
        self.assertEqual(len(self.transactions), 2)
        self.assertIsNone(self.transactions[0].request_id)
        self.assertEqual(self.transactions[1].request_id, RID)
        self.assertEqual(self.transactions[1].record_id, SESSION_ID)
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.logged[0]["operation"], Operation.SESSION_CANCEL.value)
        self.assertEqual(self.logged[0]["actor_id"], 16)
        self.assertEqual(self.logged[0]["request_id"], RID)
        self.assertEqual(self.logged[0]["result_id"], SESSION_ID)

    def test_cancel_session_lock_order_follows_contract(self):
        _, course, _ = self._wire(cancel_outcomes=[_session_view(SESSION_ID)])
        booking_repo = _FakeBookingRepo(
            list_outcomes=[
                (_booking_row(3, member_id=2, package_id=20), _booking_row(1), _booking_row(2)),
                (_booking_row(3, member_id=2, package_id=20), _booking_row(1), _booking_row(2)),
            ],
        )
        member_repo = _FakeLockRepo()
        session_repo = _FakeLockRepo(default=SimpleNamespace(starts_at=SESSION_START))
        packages_repo = _FakeLockRepo()
        self._wire_repos(
            booking=booking_repo, member=member_repo,
            session=session_repo, packages=packages_repo,
        )

        result = self.logic.cancel_session(ADMIN, SESSION_ID, RID)

        self.assertEqual(result.id, SESSION_ID)
        # 锁序：候选会员按 member_id 升序，课包按 lesson_package_id 升序，预约按 booking_id 升序。
        self.assertEqual(member_repo.lock_calls, [1, 2])
        self.assertEqual(packages_repo.lock_calls, [16, 20])
        self.assertEqual(booking_repo.lock_calls, [1, 2, 3])
        # 三个预约的关闭时刻是同一生成值；最后调用课程服务写状态与操作记录。
        closed_at_values = {
            call[2] for call in self.logic._booking_service.calls
            if call[0] == "cancel_for_session"
        }
        self.assertEqual(len(closed_at_values), 1)
        self.assertEqual(course.cancel_calls, [(SESSION_ID, RID)])

    def test_cancel_session_candidates_changed_retries_then_conflict(self):
        self._wire(cancel_outcomes=[])
        listing = (_booking_row(1), _booking_row(1), _booking_row(2))
        booking_repo = _FakeBookingRepo(list_outcomes=[listing, (listing[0], listing[2])] * 4)
        self._wire_repos(booking=booking_repo)

        with self.assertRaises(ConflictError) as ctx:
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)
        self.assertEqual(str(ctx.exception), "课次的预约或候补持续变化，请稍后重试")
        # 三次漂移重开加最初一次：候选读与写事务各四次。
        self.assertEqual(len(self.opened), 8)
        self.assertEqual(self.logged, [])

    def test_cancel_session_candidates_change_reopens_and_succeeds(self):
        self._wire(cancel_outcomes=[_session_view(SESSION_ID)])
        listing = (_booking_row(1),)
        booking_repo = _FakeBookingRepo(
            list_outcomes=[listing, (listing[0], _booking_row(2)), listing, listing],
        )
        self._wire_repos(booking=booking_repo)

        result = self.logic.cancel_session(ADMIN, SESSION_ID, RID)

        self.assertEqual(result.id, SESSION_ID)
        # 漂移重开一次后集合稳定：候选读两次、写事务两次。
        self.assertEqual(len(self.opened), 4)
        self.assertEqual(len(self.logged), 1)

    def test_cancel_session_deadlock_reopens_once(self):
        _, course, _ = self._wire(cancel_outcomes=[_deadlock_error(), _session_view(SESSION_ID)])
        self._wire_repos()

        result = self.logic.cancel_session(ADMIN, SESSION_ID, RID)

        self.assertEqual(result.id, SESSION_ID)
        # 1213 重开从只读候选步骤完整重开一轮：读候选两次、写事务两次。
        self.assertEqual(len(self.opened), 4)
        self.assertEqual(self._written_request_ids(), [RID, RID])
        self.assertEqual(len(self.logged), 1)

    def test_cancel_session_second_deadlock_maps_to_storage(self):
        self._wire(cancel_outcomes=[_deadlock_error(), _deadlock_error()])
        self._wire_repos()

        with self.assertRaises(StorageError) as ctx:
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)
        self.assertEqual(str(ctx.exception), "取消课次失败")
        self.assertIsInstance(ctx.exception.__cause__, OperationalError)
        self.assertEqual(len(self.opened), 4)
        self.assertEqual(self.logged, [])

    def test_cancel_session_same_request_replays_without_write(self):
        booking, course, _ = self._wire(replay_outcomes=[_session_view(SESSION_ID)])
        operation = _FakeOperationRepo(record=_cancel_record())
        self._wire_repos(operation=operation)

        result = self.logic.cancel_session(ADMIN, SESSION_ID, RID)

        self.assertEqual(result.id, SESSION_ID)
        # 只读候选事务与回放事务各一次，不开写事务。
        self.assertEqual(len(self.opened), 2)
        self.assertEqual(booking.calls, [])
        self.assertEqual(course.cancel_calls, [])
        self.assertEqual(course.replay_calls, [(RID,)])

    def test_cancel_session_reused_id_of_other_operation_rejected_before_candidates(self):
        """同编号记录是别的操作（如排课）时抛冲突：不读候选、不开写事务、不记日志。"""
        _, course, waitlist = self._wire(replay_outcomes=[_session_view(SESSION_ID)])
        self._wire_repos(operation=_FakeOperationRepo(
            record=_cancel_record(operation="create_session", session_id=SESSION_ID + 1),
        ))

        with self.assertRaises(ConflictError) as ctx:
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)

        self.assertEqual(str(ctx.exception), "该请求编号已用于其他内容，请使用新的请求编号")
        self.assertEqual(waitlist.calls, [])
        self.assertEqual(course.cancel_calls, [])
        self.assertEqual(course.replay_calls, [])
        self.assertEqual(len(self.opened), 1)
        self.assertEqual(self.logged, [])

    def test_cancel_session_reused_id_of_other_actor_rejected_before_candidates(self):
        """同编号记录属于另一个账号时抛冲突：不回放他人请求的结果，课次不被取消。"""
        _, course, waitlist = self._wire(replay_outcomes=[_session_view(SESSION_ID)])
        self._wire_repos(operation=_FakeOperationRepo(record=_cancel_record(actor_id=17)))

        with self.assertRaises(ConflictError) as ctx:
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)

        self.assertEqual(str(ctx.exception), "该请求编号已用于其他内容，请使用新的请求编号")
        self.assertEqual(waitlist.calls, [])
        self.assertEqual(course.cancel_calls, [])
        self.assertEqual(course.replay_calls, [])
        self.assertEqual(len(self.opened), 1)
        self.assertEqual(self.logged, [])

    def test_cancel_session_reused_id_of_other_session_rejected_before_candidates(self):
        """同编号记录取消的是别的课次（内容摘要不同）时抛冲突，指定的课次不被取消。"""
        _, course, waitlist = self._wire(replay_outcomes=[_session_view(SESSION_ID + 1)])
        self._wire_repos(operation=_FakeOperationRepo(
            record=_cancel_record(session_id=SESSION_ID + 1),
        ))

        with self.assertRaises(ConflictError) as ctx:
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)

        self.assertEqual(str(ctx.exception), "该请求编号已用于其他内容，请使用新的请求编号")
        self.assertEqual(waitlist.calls, [])
        self.assertEqual(course.cancel_calls, [])
        self.assertEqual(course.replay_calls, [])
        self.assertEqual(len(self.opened), 1)
        self.assertEqual(self.logged, [])

    def test_cancel_session_1062_plays_back_via_get_session_by_request(self):
        _, course, _ = self._wire(
            cancel_outcomes=[_duplicate_key_error()],
            replay_outcomes=[_session_view(SESSION_ID)],
        )
        # 预查时没有记录，写事务因胜者提交而 1062；回放前读到的胜者记录就是本请求。
        self._wire_repos(operation=_FakeOperationRepo(later_record=_cancel_record()))

        result = self.logic.cancel_session(ADMIN, SESSION_ID, RID)

        self.assertEqual(result.id, SESSION_ID)
        self.assertEqual(course.replay_calls, [(RID,)])
        self.assertEqual(len(self.opened), 3)
        self.assertEqual(len(self.logged), 1)

    def test_cancel_session_1062_replay_not_found_maps_to_storage(self):
        self._wire(
            cancel_outcomes=[_duplicate_key_error()],
            replay_outcomes=[NotFoundError("该请求编号没有对应的课次结果")],
        )
        # 胜者记录属于本请求，但回放时读不到原请求的课次：按并发提交失败处理。
        self._wire_repos(operation=_FakeOperationRepo(later_record=_cancel_record()))

        with self.assertRaises(StorageError) as ctx:
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)
        self.assertEqual(str(ctx.exception), "同一请求编号并发提交，请按原编号核实结果")

    def test_cancel_session_1062_replay_error_maps_to_storage(self):
        self._wire(
            cancel_outcomes=[_duplicate_key_error()],
            replay_outcomes=[SQLAlchemyError("boom")],
        )
        self._wire_repos(operation=_FakeOperationRepo(later_record=_cancel_record()))

        with self.assertRaises(StorageError) as ctx:
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)
        self.assertEqual(str(ctx.exception), "取消课次失败")

    def test_cancel_session_1062_record_of_other_request_rejected(self):
        """并发冲突后读到的胜者记录是别的请求（取消了另一节课次）时抛冲突，不回放、不记日志。"""
        _, course, _ = self._wire(
            cancel_outcomes=[_duplicate_key_error()],
            replay_outcomes=[_session_view(SESSION_ID + 1)],
        )
        self._wire_repos(operation=_FakeOperationRepo(
            later_record=_cancel_record(session_id=SESSION_ID + 1),
        ))

        with self.assertRaises(ConflictError) as ctx:
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)

        self.assertEqual(str(ctx.exception), "该请求编号已用于其他内容，请使用新的请求编号")
        self.assertEqual(course.replay_calls, [])
        self.assertEqual(self.logged, [])

    def test_cancel_session_1062_winner_record_missing_maps_to_storage(self):
        """并发冲突后仍读不到胜者记录时按并发提交失败处理（合同 12.7.3 第 5 步）。

        不回放、不记日志。
        """
        self._wire(
            cancel_outcomes=[_duplicate_key_error()], replay_outcomes=[_session_view(SESSION_ID)],
        )
        self._wire_repos()

        with self.assertRaises(StorageError) as ctx:
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)

        self.assertEqual(str(ctx.exception), "同一请求编号并发提交，请按原编号核实结果")
        self.assertEqual(len(self.opened), 3)
        self.assertEqual(self.logged, [])

    def test_cancel_session_replay_read_error_maps_to_storage(self):
        self._wire(replay_outcomes=[])
        operation = _FakeOperationRepo(error=SQLAlchemyError("boom"))
        self._wire_repos(operation=operation)

        with self.assertRaises(StorageError) as ctx:
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)
        self.assertEqual(str(ctx.exception), "取消课次失败")
        self.assertEqual(len(self.opened), 1)

    def test_cancel_session_replay_entry_error_maps_to_storage(self):
        self._wire(replay_outcomes=[SQLAlchemyError("boom")])
        operation = _FakeOperationRepo(record=_cancel_record())
        self._wire_repos(operation=operation)

        with self.assertRaises(StorageError) as ctx:
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)
        self.assertEqual(str(ctx.exception), "取消课次失败")

    def test_cancel_session_rejects_when_waitlist_waiting(self):
        _, course, _ = self._wire(waitlist_outcomes=[(_waitlist_row(1),)])
        self._wire_repos()

        with self.assertRaises(InvalidState, msg="该课次仍有候补记录，暂不能取消课次"):
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)
        # 课次状态与操作记录都没有写入。
        self.assertEqual(course.cancel_calls, [])
        self.assertEqual(self.logged, [])

    def test_cancel_session_after_start_rejected(self):
        _, course, _ = self._wire()
        self._wire_repos()
        clock = _FixedClock(SESSION_START)
        with patch.object(reservation_logic_module, "datetime", clock):
            with self.assertRaises(InvalidState, msg="已到开课时间，不能取消课次"):
                self.logic.cancel_session(ADMIN, SESSION_ID, RID)
        self.assertEqual(course.cancel_calls, [])
        self.assertEqual(self.logged, [])

    def test_cancel_session_missing_member_maps_to_not_found(self):
        self._wire()
        booking_repo = _FakeBookingRepo(list_outcomes=[(_booking_row(1),), (_booking_row(1),)])
        member_repo = _FakeLockRepo(outcomes=[None])
        self._wire_repos(booking=booking_repo, member=member_repo)

        with self.assertRaises(NotFoundError, msg="课次的预约会员不存在"):
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)

    def test_cancel_session_missing_session_maps_to_not_found(self):
        self._wire()
        booking_repo = _FakeBookingRepo(list_outcomes=[(_booking_row(1),), (_booking_row(1),)])
        session_repo = _FakeLockRepo(outcomes=[None])
        self._wire_repos(booking=booking_repo, session=session_repo)

        with self.assertRaises(NotFoundError, msg="课次不存在"):
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)

    def test_cancel_session_missing_package_maps_to_invalid_state(self):
        self._wire()
        listing = (_booking_row(1),)
        booking_repo = _FakeBookingRepo(list_outcomes=[listing, listing])
        packages_repo = _FakeLockRepo(outcomes=[None])
        self._wire_repos(booking=booking_repo, packages=packages_repo)

        with self.assertRaises(InvalidState, msg="预约关联的课包不存在，无法取消"):
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)

    def test_cancel_session_missing_booking_lock_maps_to_not_found(self):
        self._wire()
        listing = (_booking_row(1),)
        booking_repo = _FakeBookingRepo(lock_outcomes=[None], list_outcomes=[listing, listing])
        self._wire_repos(booking=booking_repo)

        with self.assertRaises(NotFoundError, msg="预约不存在"):
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)

    def test_cancel_session_different_request_on_cancelled_rejected(self):
        self._wire(cancel_outcomes=[InvalidState("课次已取消")])
        self._wire_repos()

        with self.assertRaises(InvalidState):
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)
        self.assertEqual(self.logged, [])

    def test_cancel_session_commit_unknown_propagates_with_ids(self):
        self._wire(cancel_outcomes=[_session_view(SESSION_ID)])
        self._wire_repos()
        self._fail_commit = True

        with self.assertRaises(OutcomeUnknownError) as ctx:
            self.logic.cancel_session(ADMIN, SESSION_ID, RID)

        self.assertEqual(ctx.exception.request_id, RID)
        self.assertEqual(ctx.exception.record_id, SESSION_ID)

    def test_cancel_session_log_failure_keeps_committed_result(self):
        self._wire(cancel_outcomes=[_session_view(SESSION_ID)])
        self._wire_repos()

        def failing_log_event(level, **fields):
            raise RuntimeError("log sink down")

        with patch.object(reservation_logic_module, "log_event", failing_log_event):
            result = self.logic.cancel_session(ADMIN, SESSION_ID, RID)

        self.assertEqual(result.id, SESSION_ID)
        self.assertEqual(len(self.reported), 1)
        self.assertEqual(self.reported[0][0], Operation.SESSION_CANCEL.value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
