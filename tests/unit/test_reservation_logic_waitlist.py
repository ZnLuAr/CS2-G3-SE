"""候补入口的用例层单元测试：加入与退出的事务边界、查询、取消后的递补、关闭与核对任务。

复用 test_reservation_logic.py 的测试基类与替身，不连接数据库；真实的行锁、
回滚与并发由 MySQL 集成用例验证。每个写入口都用会话与事务替身记下的事件
序列钉住「写入在事务内、日志在提交之后」；递补与关闭另用事件序列断言加锁
顺序，用每次取时都前进的时钟断言一次写入只取一次当前时刻。
"""

from __future__ import annotations

import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

import src.logic.reservation_logic as reservation_logic_module
from src.errors import (
    CapacityExceeded,
    ConflictError,
    InsufficientLessonCredits,
    InvalidInputError,
    InvalidState,
    LessonPackageNotEligible,
    NotFoundError,
    OutcomeUnknownError,
    PermissionDenied,
    ScheduleConflict,
    StorageError,
)
from src.logging import Operation
from src.logic.reservation_logic import (
    RECONCILE_MAX_SESSIONS,
    RECONCILE_TIME_BUDGET_SECONDS,
    ReservationLogic,
    _CandidatesChanged,
    _HeadIneligible,
    _NoVacancy,
    _SessionNotBookable,
)
from src.models.contracts import BookingInput, WaitlistInput, WaitlistQuery
from tests.unit.test_reservation_logic import (
    MEMBER,
    NOW,
    RID,
    SESSION_ID,
    SESSION_START,
    ReservationLogicTestBase,
    _FakeLockRepo,
    _FakeNotificationService,
    _FakeWaitlistService,
    _deadlock_error,
    _duplicate_key_error,
    _foreign_key_error,
    _scheduled_session,
    _session_view,
    _waitlist_entry,
)

WAITLIST_DATA = WaitlistInput(member_id=1, session_id=SESSION_ID, lesson_package_id=16)

# 走动时钟的第一次取时。
FIRST_TICK = NOW + timedelta(seconds=1)
# 用户写入口提交成功的事件序列：写入在事务内，成功日志在事务结束与会话关闭之后。
WRITE_THEN_LOG = [
    "session open", "transaction begin", "write", "transaction commit", "session close", "log",
]
# 写入口的写事务已回滚、尚未进入重试的事件序列。
ROLLED_BACK = [
    "session open", "transaction begin", "write", "transaction rollback", "session close",
]
# 递补定位的只读短事务的事件序列。
LOCATED = [
    "session open", "transaction begin", "session get 5", "transaction commit", "session close",
]


def _scripted(events, *outcomes):
    """生成交给 _run_system_write 的写入：每次调用记一次事件，再按脚本抛错或正常结束。

    脚本按调用次序消费，耗尽后重复最后一项。
    """
    script = list(outcomes)

    def work(session):
        events.append("write")
        outcome = script.pop(0) if len(script) > 1 else script[0]
        if isinstance(outcome, BaseException):
            raise outcome

    return work


class _TickingClock:
    """替换 reservation_logic.datetime 的走动时钟：每次取时先前进一秒。

    一次写入如果取了不止一次当前时刻，各处写入拿到的值就会不同，用例据此
    断言同一事务只用一次生成的时刻。
    """

    def __init__(self, start) -> None:
        self.now_value = start

    def now(self, tz=None):
        self.now_value += timedelta(seconds=1)
        return self.now_value


# ===== 加入候补入口 =====


class JoinWaitlistEntryTest(ReservationLogicTestBase):
    def test_join_rejects_malformed_request_id_before_session(self):
        self._wire()
        for bad in ("not-a-uuid", RID.upper(), ""):
            with self.subTest(request_id=bad):
                with self.assertRaises(InvalidInputError):
                    self.logic.join_waitlist(MEMBER, WAITLIST_DATA, bad)
        self.assertEqual(self.opened, [])

    def test_join_commits_then_logs_with_request_id(self):
        waitlist = _FakeWaitlistService(entries=[_waitlist_entry(21)])
        self._wire(waitlist=waitlist)
        self._trace(waitlist, "join_waitlist", "write")

        result = self.logic.join_waitlist(MEMBER, WAITLIST_DATA, RID)

        self.assertEqual(result.id, 21)
        self.assertEqual(waitlist.calls, [("join_waitlist", MEMBER, WAITLIST_DATA, RID)])
        self.assertEqual([tx.request_id for tx in self.transactions], [RID])
        self.assertEqual(self.events, WRITE_THEN_LOG)
        self.assertEqual(self.logged, [{
            "operation": Operation.WAITLIST_JOIN.value, "outcome": "success",
            "actor_id": 11, "request_id": RID, "result_id": 21,
        }])

    def test_join_commit_unknown_carries_waitlist_id_without_logging(self):
        waitlist = _FakeWaitlistService(entries=[_waitlist_entry(21)])
        self._wire(waitlist=waitlist)
        self._trace(waitlist, "join_waitlist", "write")
        self._fail_commit = True

        with self.assertRaises(OutcomeUnknownError) as ctx:
            self.logic.join_waitlist(MEMBER, WAITLIST_DATA, RID)

        self.assertEqual(ctx.exception.request_id, RID)
        self.assertEqual(ctx.exception.record_id, 21)
        self.assertEqual(self.events, WRITE_THEN_LOG[:-1])
        self.assertEqual(self.logged, [])

    def test_join_duplicate_key_replays_once_in_new_transaction(self):
        waitlist = _FakeWaitlistService(entries=[_duplicate_key_error(), _waitlist_entry(21)])
        self._wire(waitlist=waitlist)
        self._trace(waitlist, "join_waitlist", "write")

        result = self.logic.join_waitlist(MEMBER, WAITLIST_DATA, RID)

        self.assertEqual(result.id, 21)
        self.assertEqual([tx.request_id for tx in self.transactions], [RID, RID])
        self.assertEqual([call[0] for call in waitlist.calls], ["join_waitlist", "join_waitlist"])
        self.assertEqual(self.events, [*ROLLED_BACK, *WRITE_THEN_LOG])
        self.assertEqual(len(self.logged), 1)

    def test_join_duplicate_key_twice_maps_to_storage(self):
        self._wire(waitlist=_FakeWaitlistService(entries=[_duplicate_key_error()]))

        with self.assertRaises(StorageError) as ctx:
            self.logic.join_waitlist(MEMBER, WAITLIST_DATA, RID)

        self.assertEqual(str(ctx.exception), "同一请求编号并发提交，请按原编号核实候补结果")
        self.assertIsInstance(ctx.exception.__cause__, IntegrityError)
        # 回放只有一次：两次都撞唯一约束后不再开第三个事务。
        self.assertEqual(len(self.opened), 2)
        self.assertEqual(self.logged, [])

    def test_join_deadlock_retries_once_same_request_id(self):
        waitlist = _FakeWaitlistService(entries=[_deadlock_error(), _waitlist_entry(21)])
        self._wire(waitlist=waitlist)

        result = self.logic.join_waitlist(MEMBER, WAITLIST_DATA, RID)

        self.assertEqual(result.id, 21)
        self.assertEqual([tx.request_id for tx in self.transactions], [RID, RID])
        self.assertEqual(len(self.logged), 1)

    def test_join_second_deadlock_maps_to_storage(self):
        self._wire(waitlist=_FakeWaitlistService(entries=[_deadlock_error()]))

        with self.assertRaises(StorageError) as ctx:
            self.logic.join_waitlist(MEMBER, WAITLIST_DATA, RID)

        self.assertEqual(str(ctx.exception), "加入候补失败")
        self.assertIsInstance(ctx.exception.__cause__, OperationalError)
        self.assertEqual(len(self.transactions), 2)
        self.assertEqual(self.logged, [])

    def test_join_other_integrity_error_maps_to_storage(self):
        self._wire(waitlist=_FakeWaitlistService(entries=[_foreign_key_error()]))

        with self.assertRaises(StorageError) as ctx:
            self.logic.join_waitlist(MEMBER, WAITLIST_DATA, RID)

        self.assertEqual(str(ctx.exception), "加入候补失败")
        self.assertIsInstance(ctx.exception.__cause__, IntegrityError)
        self.assertEqual(len(self.opened), 1)
        self.assertEqual(self.logged, [])

    def test_join_sqlalchemy_error_maps_to_storage(self):
        self._wire(waitlist=_FakeWaitlistService(entries=[SQLAlchemyError("boom")]))

        with self.assertRaises(StorageError) as ctx:
            self.logic.join_waitlist(MEMBER, WAITLIST_DATA, RID)

        self.assertEqual(str(ctx.exception), "加入候补失败")
        self.assertIsInstance(ctx.exception.__cause__, SQLAlchemyError)
        self.assertEqual(self.logged, [])

    def test_join_business_error_propagates_without_logging(self):
        self._wire(waitlist=_FakeWaitlistService(entries=[ConflictError("该会员在该课次已有候补记录")]))

        with self.assertRaises(ConflictError):
            self.logic.join_waitlist(MEMBER, WAITLIST_DATA, RID)

        self.assertIs(self.transactions[0].exited_with, ConflictError)
        self.assertTrue(self.opened[0].closed)
        self.assertEqual(self.logged, [])


# ===== 退出候补入口 =====


class LeaveWaitlistEntryTest(ReservationLogicTestBase):
    def test_leave_commits_then_logs_without_request_id(self):
        waitlist = _FakeWaitlistService(entries=[_waitlist_entry(21, status="cancelled")])
        self._wire(waitlist=waitlist)
        self._trace(waitlist, "leave_waitlist", "write")

        result = self.logic.leave_waitlist(MEMBER, 21)

        self.assertEqual(result.status, "cancelled")
        self.assertEqual(waitlist.calls, [("leave_waitlist", MEMBER, 21)])
        self.assertEqual([tx.request_id for tx in self.transactions], [None])
        self.assertEqual(self.events, WRITE_THEN_LOG)
        self.assertEqual(self.logged, [{
            "operation": Operation.WAITLIST_LEAVE.value, "outcome": "success",
            "actor_id": 11, "request_id": None, "result_id": 21,
        }])

    def test_leave_commit_unknown_carries_waitlist_id(self):
        self._wire(waitlist=_FakeWaitlistService(entries=[_waitlist_entry(21)]))
        self._fail_commit = True
        self._fail_commit_unkeyed = True

        with self.assertRaises(OutcomeUnknownError) as ctx:
            self.logic.leave_waitlist(MEMBER, 21)

        self.assertIsNone(ctx.exception.request_id)
        self.assertEqual(ctx.exception.record_id, 21)
        self.assertEqual(self.logged, [])

    def test_leave_deadlock_retries_once_in_new_transaction(self):
        waitlist = _FakeWaitlistService(entries=[_deadlock_error(), _waitlist_entry(21)])
        self._wire(waitlist=waitlist)

        result = self.logic.leave_waitlist(MEMBER, 21)

        self.assertEqual(result.id, 21)
        self.assertEqual(len(self.opened), 2)
        self.assertEqual(len(self.logged), 1)

    def test_leave_second_deadlock_maps_to_storage(self):
        self._wire(waitlist=_FakeWaitlistService(entries=[_deadlock_error()]))

        with self.assertRaises(StorageError) as ctx:
            self.logic.leave_waitlist(MEMBER, 21)

        self.assertEqual(str(ctx.exception), "退出候补失败")
        self.assertIsInstance(ctx.exception.__cause__, OperationalError)
        self.assertEqual(len(self.transactions), 2)
        self.assertEqual(self.logged, [])

    def test_leave_integrity_error_maps_to_storage_without_replay(self):
        # 没有请求编号就没有回放：唯一约束冲突也按存储失败处理，只开一个事务。
        self._wire(waitlist=_FakeWaitlistService(entries=[_duplicate_key_error()]))

        with self.assertRaises(StorageError) as ctx:
            self.logic.leave_waitlist(MEMBER, 21)

        self.assertEqual(str(ctx.exception), "退出候补失败")
        self.assertEqual(len(self.opened), 1)
        self.assertEqual(self.logged, [])

    def test_leave_sqlalchemy_error_maps_to_storage(self):
        self._wire(waitlist=_FakeWaitlistService(entries=[SQLAlchemyError("boom")]))

        with self.assertRaises(StorageError) as ctx:
            self.logic.leave_waitlist(MEMBER, 21)

        self.assertEqual(str(ctx.exception), "退出候补失败")
        self.assertIsInstance(ctx.exception.__cause__, SQLAlchemyError)
        self.assertEqual(self.logged, [])


# ===== 候补查询入口 =====


class WaitlistQueryEntriesTest(ReservationLogicTestBase):
    ENTRIES = (
        ("get_waitlist", (21,), ("get_waitlist", 21)),
        ("get_waitlist_by_request", (RID,), ("get_waitlist_by_request", RID)),
        ("list_waitlist", (WaitlistQuery(),), ("list_waitlist", WaitlistQuery())),
        ("get_waitlist_summary", (SESSION_ID,), ("get_waitlist_summary", SESSION_ID)),
    )
    MESSAGES = {
        "get_waitlist": "查询候补失败",
        "get_waitlist_by_request": "核实候补结果失败",
        "list_waitlist": "查询候补列表失败",
        "get_waitlist_summary": "查询候补人数失败",
    }

    def test_query_entries_read_in_short_transaction_without_logging(self):
        for entry, args, call in self.ENTRIES:
            with self.subTest(entry=entry):
                self.events.clear()
                waitlist = _FakeWaitlistService(entries=[_waitlist_entry(21)])
                self._wire(waitlist=waitlist)
                self._trace(waitlist, entry, "read")

                result = getattr(self.logic, entry)(MEMBER, *args)

                self.assertEqual(result.id, 21)
                self.assertEqual(waitlist.calls, [call])
                self.assertIsNone(self.transactions[-1].request_id)
                self.assertTrue(self.opened[-1].closed)
                self.assertEqual(self.events, [
                    "session open", "transaction begin", "read",
                    "transaction commit", "session close",
                ])
        self.assertEqual(self.logged, [])

    def test_query_storage_errors_carry_each_entry_message(self):
        for entry, args, _ in self.ENTRIES:
            with self.subTest(entry=entry):
                self._wire(waitlist=_FakeWaitlistService(entries=[SQLAlchemyError("boom")]))

                with self.assertRaises(StorageError) as ctx:
                    getattr(self.logic, entry)(MEMBER, *args)

                self.assertEqual(str(ctx.exception), self.MESSAGES[entry])
                self.assertIsInstance(ctx.exception.__cause__, SQLAlchemyError)
                self.assertIs(self.transactions[-1].exited_with, SQLAlchemyError)
        self.assertEqual(self.logged, [])

    def test_get_waitlist_rejects_non_positive_id_before_session(self):
        self._wire()
        for bad in (0, -1):
            with self.subTest(waitlist_id=bad):
                with self.assertRaises(InvalidInputError):
                    self.logic.get_waitlist(MEMBER, bad)
        self.assertEqual(self.opened, [])

    def test_get_waitlist_by_request_validates_before_session(self):
        self._wire()
        for bad in ("not-a-uuid", ""):
            with self.subTest(request_id=bad):
                with self.assertRaises(InvalidInputError):
                    self.logic.get_waitlist_by_request(MEMBER, bad)
        self.assertEqual(self.opened, [])


# ===== 取消预约触发递补 =====


class CancelPromotionTriggerTest(ReservationLogicTestBase):
    def test_cancel_success_triggers_promotion_with_the_session(self):
        self._wire([_session_view(3)])

        result = self.logic.cancel(MEMBER, 3, RID)

        self.assertEqual(result.id, 3)
        self.assertEqual(self.promoted_sessions, [SESSION_ID])

    def test_cancel_replay_after_duplicate_key_also_triggers_promotion(self):
        self._wire([_duplicate_key_error(), _session_view(3)])

        result = self.logic.cancel(MEMBER, 3, RID)

        self.assertEqual(result.id, 3)
        self.assertEqual(self.promoted_sessions, [SESSION_ID])

    def test_cancel_commit_unknown_skips_promotion(self):
        self._wire([_session_view(3)])
        self._fail_commit = True

        with self.assertRaises(OutcomeUnknownError):
            self.logic.cancel(MEMBER, 3, RID)

        self.assertEqual(self.promoted_sessions, [])

    def test_cancel_storage_error_skips_promotion(self):
        self._wire([SQLAlchemyError("boom")])

        with self.assertRaises(StorageError):
            self.logic.cancel(MEMBER, 3, RID)

        self.assertEqual(self.promoted_sessions, [])

    def test_cancel_storage_error_on_replay_skips_promotion(self):
        self._wire([_duplicate_key_error(), SQLAlchemyError("boom")])

        with self.assertRaises(StorageError):
            self.logic.cancel(MEMBER, 3, RID)

        self.assertEqual(self.promoted_sessions, [])

    def test_cancel_runs_real_promotion_after_commit_and_log(self):
        booking, _, waitlist = self._wire([_session_view(3)], waitlist=_FakeWaitlistService())
        self._wire_repos()
        self._trace(booking, "cancel", "cancel")
        self.logic._try_promote_after_cancel = (
            ReservationLogic._try_promote_after_cancel.__get__(self.logic)
        )

        result = self.logic.cancel(MEMBER, 3, RID)

        self.assertEqual(result.id, 3)
        # 取消事务提交并记日志之后，才开递补的只读定位事务；没有候选就不再开写事务。
        self.assertEqual(self.events, [
            "session open", "transaction begin", "cancel",
            "transaction commit", "session close", "log",
            *LOCATED,
        ])
        self.assertEqual(waitlist.calls, [("list_waiting_for_session", SESSION_ID)])
        # 递补成功不记操作日志，取消本身的日志只有一条。
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.failures, [])

    def test_try_promote_swallows_every_error_and_logs_failure(self):
        boom = RuntimeError("boom")
        with patch.object(self.logic, "_promote_session", side_effect=boom):
            ReservationLogic._try_promote_after_cancel(self.logic, SESSION_ID)

        self.assertEqual(self.failures, [(Operation.WAITLIST_SYSTEM_PROMOTE.value, boom)])
        self.assertEqual(self.logged, [])


# ===== 递补与关闭共用装配 =====


class _WaitlistWriteTestBase(ReservationLogicTestBase):
    """候补递补与关闭用例共用的装配：仓储替身、记入事件序列的服务替身、走动的时钟。"""

    def setUp(self):
        super().setUp()
        self._wire_repos()
        self.clock = _TickingClock(NOW)
        item = patch.object(reservation_logic_module, "datetime", self.clock)
        item.start()
        self.addCleanup(item.stop)

    def _arm(self, *booking_outcomes, locking=(), waitlist=None, notifications=None):
        """装上服务替身，并把递补与关闭的关键调用记入事件序列。"""
        waitlist = waitlist if waitlist is not None else _FakeWaitlistService(locking=locking)
        self.booking, _, self.waitlist = self._wire(
            list(booking_outcomes), waitlist=waitlist, notifications=notifications,
        )
        self.notifications = self.logic._notification_service
        self._trace(self.booking, "reserve_for_waitlist", "reserve")
        self._trace(self.waitlist, "lock_waitlist_entry", lambda *args: f"waitlist lock {args[1]}")
        self._trace(self.waitlist, "promote_waitlist", lambda *args: f"promote {args[1]}")
        self._trace(self.waitlist, "close_waitlist", lambda *args: f"close {args[1]}")
        self._trace(
            self.notifications, "create_waitlist_notification",
            lambda *args: f"notify {args[3]}",
        )

    def _record_closes(self):
        """把关闭单条与关闭课次候补换成记录调用参数的替身。"""
        self.closed_entries = []
        self.closed_sessions = []
        self.logic._close_one = self.closed_entries.append
        self.logic._close_session_waitlists = self.closed_sessions.append


# ===== 递补编排 =====


class PromoteSessionTest(_WaitlistWriteTestBase):
    def _listing(self, *heads):
        return _FakeWaitlistService(listing=[heads])

    def test_empty_queue_returns_false_without_write_transaction(self):
        waitlist = self._listing()
        self._arm(waitlist=waitlist)

        result = self.logic._promote_session(SESSION_ID)

        self.assertIs(result, False)
        # 只有只读定位事务：没有加锁、没有预约、没有候补写入。
        self.assertEqual(waitlist.calls, [("list_waiting_for_session", SESSION_ID)])
        self.assertEqual(self.booking.calls, [])
        self.assertEqual(self.events, LOCATED)

    def test_missing_session_at_locating_closes_waitlists(self):
        self._arm(waitlist=self._listing(_waitlist_entry(21)))
        self._wire_repos(session=_FakeLockRepo(get_outcomes=[None]))
        self._record_closes()

        result = self.logic._promote_session(SESSION_ID)

        self.assertIs(result, False)
        self.assertEqual(self.closed_sessions, [SESSION_ID])
        self.assertEqual(self.closed_entries, [])

    def test_cancelled_session_at_locating_closes_waitlists(self):
        self._arm(waitlist=self._listing(_waitlist_entry(21)))
        cancelled = SimpleNamespace(starts_at=SESSION_START, status="cancelled")
        self._wire_repos(session=_FakeLockRepo(get_outcomes=[cancelled]))
        self._record_closes()

        result = self.logic._promote_session(SESSION_ID)

        self.assertIs(result, False)
        self.assertEqual(self.closed_sessions, [SESSION_ID])
        self.assertEqual(self.closed_entries, [])

    def test_started_session_at_locating_closes_waitlists(self):
        self._arm(waitlist=self._listing(_waitlist_entry(21)))
        self._record_closes()
        clock = _TickingClock(SESSION_START - timedelta(seconds=1))

        with patch.object(reservation_logic_module, "datetime", clock):
            result = self.logic._promote_session(SESSION_ID)

        self.assertIs(result, False)
        self.assertEqual(self.closed_sessions, [SESSION_ID])
        self.assertEqual(self.closed_entries, [])

    def test_no_vacancy_returns_false_without_closing(self):
        waitlist = self._listing(_waitlist_entry(21))
        self._arm(CapacityExceeded("该课次已满"), waitlist=waitlist)
        self._record_closes()

        result = self.logic._promote_session(SESSION_ID)

        self.assertIs(result, False)
        self.assertEqual(self.closed_entries, [])
        self.assertEqual(self.closed_sessions, [])
        # 容量复核在写入之前：没有锁候补记录，写事务回滚。
        self.assertEqual([call[0] for call in waitlist.calls], ["list_waiting_for_session"])
        self.assertIs(self.transactions[-1].exited_with, _NoVacancy)

    def test_session_not_bookable_under_lock_closes_session_waitlists(self):
        waitlist = self._listing(_waitlist_entry(21))
        self._arm(_session_view(9), waitlist=waitlist)
        # 定位时课次仍可预约，写事务锁读发现已经取消。
        self._wire_repos(session=_FakeLockRepo(
            default=SimpleNamespace(starts_at=SESSION_START, status="cancelled"),
            get_outcomes=[_scheduled_session()],
        ))
        self._record_closes()

        result = self.logic._promote_session(SESSION_ID)

        self.assertIs(result, False)
        self.assertEqual(self.closed_sessions, [SESSION_ID])
        self.assertEqual(self.closed_entries, [])
        self.assertEqual(self.booking.calls, [])

    def test_ineligible_head_is_closed_before_trying_the_next(self):
        heads = (
            _waitlist_entry(21, member_id=2, package_id=26),
            _waitlist_entry(22, member_id=3, package_id=36),
        )
        waitlist = self._listing(*heads)
        self._arm(LessonPackageNotEligible("课包已作废"), _session_view(9), waitlist=waitlist)
        self._record_closes()

        result = self.logic._promote_session(SESSION_ID)

        self.assertIs(result, True)
        self.assertEqual([entry.id for entry in self.closed_entries], [21])
        self.assertEqual(self.closed_sessions, [])
        # 第二位候补按自己的会员与课包创建预约。
        self.assertEqual(
            self.booking.calls[-1][1],
            BookingInput(member_id=3, session_id=SESSION_ID, lesson_package_id=36),
        )
        self.assertEqual([call[:2] for call in waitlist.calls[1:]], [
            ("lock_waitlist_entry", 22), ("promote_waitlist", 22),
        ])

    def test_all_heads_ineligible_returns_false(self):
        waitlist = self._listing(_waitlist_entry(21), _waitlist_entry(22))
        self._arm(ScheduleConflict("该会员在该时段已有其他预约"), waitlist=waitlist)
        self._record_closes()

        result = self.logic._promote_session(SESSION_ID)

        self.assertIs(result, False)
        self.assertEqual([entry.id for entry in self.closed_entries], [21, 22])
        self.assertEqual(self.closed_sessions, [])

    def test_first_promotion_stops_the_loop(self):
        waitlist = self._listing(_waitlist_entry(21), _waitlist_entry(22))
        self._arm(_session_view(9), waitlist=waitlist)
        self._record_closes()

        result = self.logic._promote_session(SESSION_ID)

        self.assertIs(result, True)
        self.assertEqual([call[:2] for call in waitlist.calls], [
            ("list_waiting_for_session", SESSION_ID),
            ("lock_waitlist_entry", 21), ("promote_waitlist", 21),
        ])
        self.assertEqual(self.closed_entries, [])

    def test_unclassified_error_propagates_without_closing(self):
        waitlist = self._listing(_waitlist_entry(21))
        self._arm(PermissionDenied("无权"), waitlist=waitlist)
        self._record_closes()

        with self.assertRaises(PermissionDenied):
            self.logic._promote_session(SESSION_ID)

        self.assertEqual(self.closed_entries, [])
        self.assertEqual(self.closed_sessions, [])

    def test_ineligible_head_is_closed_in_own_transaction_then_next_promoted(self):
        heads = (
            _waitlist_entry(21, member_id=2, package_id=26),
            _waitlist_entry(22, member_id=3, package_id=36),
        )
        waitlist = self._listing(*heads)
        self._arm(LessonPackageNotEligible("课包已作废"), _session_view(9), waitlist=waitlist)

        result = self.logic._promote_session(SESSION_ID)

        self.assertIs(result, True)
        self.assertEqual(self.events, [
            # 只读定位。
            *LOCATED,
            # 第一位：预约服务判定课包不适用，事务回滚。
            "session open", "transaction begin",
            "member lock 2", "session lock 5", "package lock 26",
            "reserve", "transaction rollback", "session close",
            # 关闭第一位：会员、课次、候补记录。
            "session open", "transaction begin",
            "member lock 2", "session lock 5", "waitlist lock 21",
            "close 21", "notify waitlist_closed",
            "transaction commit", "session close",
            # 第二位：递补成功。
            "session open", "transaction begin",
            "member lock 3", "session lock 5", "package lock 36",
            "reserve", "waitlist lock 22", "promote 22", "notify waitlist_promoted",
            "transaction commit", "session close",
        ])
        # 关闭与递补各用自己事务里生成的时刻；定位已经取过一次时刻。
        self.assertEqual(
            [call for call in waitlist.calls if call[0] != "list_waiting_for_session"],
            [
                ("lock_waitlist_entry", 21),
                ("close_waitlist", 21, FIRST_TICK + timedelta(seconds=2)),
                ("lock_waitlist_entry", 22),
                ("promote_waitlist", 22, 9, FIRST_TICK + timedelta(seconds=3)),
            ],
        )
        self.assertEqual(self.notifications.calls, [
            (2, SESSION_ID, "waitlist_closed", FIRST_TICK + timedelta(seconds=2)),
            (3, SESSION_ID, "waitlist_promoted", FIRST_TICK + timedelta(seconds=3)),
        ])


# ===== 单个候补的递补事务 =====


class PromoteOneTest(_WaitlistWriteTestBase):
    def setUp(self):
        super().setUp()
        self.head = _waitlist_entry(21, member_id=2, package_id=26)

    def test_locks_in_global_order_and_shares_one_now(self):
        self._arm(_session_view(9))

        self.logic._promote_one(self.head)

        self.assertEqual(self.events, [
            "session open", "transaction begin",
            "member lock 2", "session lock 5", "package lock 26",
            "reserve", "waitlist lock 21", "promote 21", "notify waitlist_promoted",
            "transaction commit", "session close",
        ])
        data = BookingInput(member_id=2, session_id=SESSION_ID, lesson_package_id=26)
        self.assertEqual(self.booking.calls, [("reserve_for_waitlist", data, FIRST_TICK)])
        self.assertEqual(self.waitlist.calls, [
            ("lock_waitlist_entry", 21), ("promote_waitlist", 21, 9, FIRST_TICK),
        ])
        self.assertEqual(self.notifications.calls, [
            (2, SESSION_ID, "waitlist_promoted", FIRST_TICK),
        ])

    def test_capacity_exceeded_means_no_vacancy(self):
        self._arm(CapacityExceeded("该课次已满"))

        with self.assertRaises(_NoVacancy) as ctx:
            self.logic._promote_one(self.head)

        self.assertIsInstance(ctx.exception.__cause__, CapacityExceeded)
        # 没有锁候补记录、没有通知，写事务回滚。
        self.assertEqual(self.waitlist.calls, [])
        self.assertEqual(self.notifications.calls, [])
        self.assertIs(self.transactions[0].exited_with, _NoVacancy)

    def test_booking_business_errors_mean_head_ineligible(self):
        errors = (
            NotFoundError("私教课包不存在"),
            InvalidState("会员已归档，不能创建预约"),
            LessonPackageNotEligible("课包已作废"),
            InsufficientLessonCredits("私教课包可用课节不足"),
            ConflictError("该会员在该课次已有预约记录"),
            ScheduleConflict("该会员在该时段已有其他预约"),
        )
        for error in errors:
            with self.subTest(error=type(error).__name__):
                self._arm(error)

                with self.assertRaises(_HeadIneligible) as ctx:
                    self.logic._promote_one(self.head)

                self.assertIs(ctx.exception.__cause__, error)
                self.assertEqual(self.waitlist.calls, [])
                self.assertEqual(self.notifications.calls, [])
                self.assertIs(self.transactions[-1].exited_with, _HeadIneligible)

    def test_entry_no_longer_waiting_means_head_ineligible(self):
        self._arm(_session_view(9), locking=[_waitlist_entry(21, status="promoted")])

        with self.assertRaises(_HeadIneligible):
            self.logic._promote_one(self.head)

        # 预约已经创建，但事务回滚：没有转正，也没有通知。
        self.assertEqual(self.waitlist.calls, [("lock_waitlist_entry", 21)])
        self.assertEqual(self.notifications.calls, [])
        self.assertIs(self.transactions[0].exited_with, _HeadIneligible)

    def test_missing_package_means_head_ineligible(self):
        self._arm(_session_view(9))
        self._wire_repos(packages=_FakeLockRepo(outcomes=[None]))

        with self.assertRaises(_HeadIneligible):
            self.logic._promote_one(self.head)

        self.assertEqual(self.booking.calls, [])

    def test_missing_member_propagates_not_found(self):
        self._arm(_session_view(9))
        self._wire_repos(member=_FakeLockRepo(outcomes=[None]))

        with self.assertRaises(NotFoundError) as ctx:
            self.logic._promote_one(self.head)

        self.assertEqual(str(ctx.exception), "会员档案不存在")
        self.assertEqual(self.booking.calls, [])

    def test_missing_session_propagates_not_found(self):
        self._arm(_session_view(9))
        self._wire_repos(session=_FakeLockRepo(outcomes=[None]))

        with self.assertRaises(NotFoundError) as ctx:
            self.logic._promote_one(self.head)

        self.assertEqual(str(ctx.exception), "课次不存在")
        self.assertEqual(self.booking.calls, [])

    def test_cancelled_session_under_lock_means_not_bookable(self):
        self._arm(_session_view(9))
        cancelled = SimpleNamespace(starts_at=SESSION_START, status="cancelled")
        self._wire_repos(session=_FakeLockRepo(default=cancelled))

        with self.assertRaises(_SessionNotBookable):
            self.logic._promote_one(self.head)

        self.assertEqual(self.booking.calls, [])

    def test_started_session_under_lock_means_not_bookable(self):
        self._arm(_session_view(9))
        clock = _TickingClock(SESSION_START - timedelta(seconds=1))

        with patch.object(reservation_logic_module, "datetime", clock):
            with self.assertRaises(_SessionNotBookable):
                self.logic._promote_one(self.head)

        self.assertEqual(self.booking.calls, [])

    def test_unclassified_errors_propagate_unchanged(self):
        errors = (
            StorageError("存储失败"), PermissionDenied("无权"), InvalidInputError("候补资料格式不合法"),
        )
        for error in errors:
            with self.subTest(error=type(error).__name__):
                self._arm(error)

                with self.assertRaises(type(error)) as ctx:
                    self.logic._promote_one(self.head)

                self.assertIs(ctx.exception, error)

    def test_storage_failure_in_reserve_maps_to_promote_failed(self):
        self._arm(SQLAlchemyError("boom"))

        with self.assertRaises(StorageError) as ctx:
            self.logic._promote_one(self.head)

        self.assertEqual(str(ctx.exception), "候补递补失败")
        self.assertIsInstance(ctx.exception.__cause__, SQLAlchemyError)


# ===== 系统写入的事务助手 =====


class SystemWriteTest(_WaitlistWriteTestBase):
    def test_commits_before_returning(self):
        self.logic._run_system_write(_scripted(self.events, None), failure_message="候补递补失败")

        self.assertEqual(self.events, [
            "session open", "transaction begin", "write", "transaction commit", "session close",
        ])
        self.assertEqual([tx.request_id for tx in self.transactions], [None])

    def test_deadlock_retried_once_in_new_transaction(self):
        self.logic._run_system_write(
            _scripted(self.events, _deadlock_error(), None), failure_message="候补递补失败",
        )

        self.assertEqual(self.events, [
            "session open", "transaction begin", "write", "transaction rollback", "session close",
            "session open", "transaction begin", "write", "transaction commit", "session close",
        ])

    def test_second_deadlock_maps_to_storage(self):
        with self.assertRaises(StorageError) as ctx:
            self.logic._run_system_write(
                _scripted(self.events, _deadlock_error()), failure_message="关闭候补失败",
            )

        self.assertEqual(str(ctx.exception), "关闭候补失败")
        self.assertIsInstance(ctx.exception.__cause__, OperationalError)
        self.assertEqual(len(self.transactions), 2)

    def test_other_database_errors_map_to_storage_without_retry(self):
        errors = (
            # 系统入口没有请求编号：唯一约束冲突也按存储失败处理，不回放。
            _duplicate_key_error(),
            _foreign_key_error(),
            OperationalError("UPDATE waitlist_entries ...", {}, RuntimeError(2013, "连接中断")),
            SQLAlchemyError("boom"),
        )
        for error in errors:
            with self.subTest(error=type(error).__name__):
                self.events.clear()

                with self.assertRaises(StorageError) as ctx:
                    self.logic._run_system_write(
                        _scripted(self.events, error), failure_message="关闭课次候补失败",
                    )

                self.assertEqual(str(ctx.exception), "关闭课次候补失败")
                self.assertIs(ctx.exception.__cause__, error)
                self.assertEqual(self.events, [
                    "session open", "transaction begin", "write",
                    "transaction rollback", "session close",
                ])

    def test_business_errors_and_outcome_signals_pass_through(self):
        signals = (
            _NoVacancy(), _SessionNotBookable(), _HeadIneligible(), NotFoundError("课次不存在"),
        )
        for signal in signals:
            with self.subTest(signal=type(signal).__name__):
                before = len(self.transactions)

                with self.assertRaises(type(signal)) as ctx:
                    self.logic._run_system_write(
                        _scripted(self.events, signal), failure_message="候补递补失败",
                    )

                self.assertIs(ctx.exception, signal)
                self.assertEqual(len(self.transactions), before + 1)

    def test_commit_unknown_is_not_retried(self):
        # 提交结果未知的事务不能换一个事务重跑：原样上抛，只开一个事务。
        self._fail_commit = True
        self._fail_commit_unkeyed = True

        with self.assertRaises(OutcomeUnknownError):
            self.logic._run_system_write(
                _scripted(self.events, None), failure_message="候补递补失败",
            )

        self.assertEqual(len(self.transactions), 1)


# ===== 关闭单个候补 =====


class CloseOneTest(_WaitlistWriteTestBase):
    def setUp(self):
        super().setUp()
        self.head = _waitlist_entry(21, member_id=2)

    def test_locks_member_session_entry_then_closes_and_notifies_with_one_now(self):
        self._arm()

        self.logic._close_one(self.head)

        self.assertEqual(self.events, [
            "session open", "transaction begin",
            "member lock 2", "session lock 5", "waitlist lock 21",
            "close 21", "notify waitlist_closed",
            "transaction commit", "session close",
        ])
        self.assertEqual(self.waitlist.calls, [
            ("lock_waitlist_entry", 21), ("close_waitlist", 21, FIRST_TICK),
        ])
        self.assertEqual(self.notifications.calls, [(2, SESSION_ID, "waitlist_closed", FIRST_TICK)])

    def test_entry_not_waiting_writes_nothing(self):
        self._arm(locking=[_waitlist_entry(21, status="promoted")])

        self.logic._close_one(self.head)

        self.assertEqual(self.waitlist.calls, [("lock_waitlist_entry", 21)])
        self.assertEqual(self.notifications.calls, [])
        # 没有写入就不取当前时刻；事务照常提交并关闭会话。
        self.assertEqual(self.clock.now_value, NOW)
        self.assertEqual(self.events[-2:], ["transaction commit", "session close"])

    def test_missing_member_propagates_not_found(self):
        self._arm()
        self._wire_repos(member=_FakeLockRepo(outcomes=[None]))

        with self.assertRaises(NotFoundError) as ctx:
            self.logic._close_one(self.head)

        self.assertEqual(str(ctx.exception), "会员档案不存在")
        self.assertEqual(self.waitlist.calls, [])

    def test_missing_session_propagates_not_found(self):
        self._arm()
        self._wire_repos(session=_FakeLockRepo(outcomes=[None]))

        with self.assertRaises(NotFoundError) as ctx:
            self.logic._close_one(self.head)

        self.assertEqual(str(ctx.exception), "课次不存在")
        self.assertEqual(self.waitlist.calls, [])

    def test_notification_storage_error_maps_to_close_failed(self):
        self._arm(notifications=_FakeNotificationService(outcomes=[SQLAlchemyError("boom")]))

        with self.assertRaises(StorageError) as ctx:
            self.logic._close_one(self.head)

        self.assertEqual(str(ctx.exception), "关闭候补失败")


# ===== 关闭课次候补 =====


class CloseSessionWaitlistsTest(_WaitlistWriteTestBase):
    def test_locks_all_candidate_members_before_session_then_entries_by_id(self):
        entries = (
            _waitlist_entry(23, member_id=3), _waitlist_entry(21, member_id=1),
            _waitlist_entry(22, member_id=2),
        )
        self._arm(waitlist=_FakeWaitlistService(listing=[entries]))

        self.logic._close_session_waitlists(SESSION_ID)

        self.assertEqual(self.events, [
            # 只读快照。
            "session open", "transaction begin", "transaction commit", "session close",
            # 会员按编号升序且全部排在课次之前；候补记录按编号升序。
            "session open", "transaction begin",
            "member lock 1", "member lock 2", "member lock 3", "session lock 5",
            "waitlist lock 21", "waitlist lock 22", "waitlist lock 23",
            "close 21", "close 22", "close 23",
            "notify waitlist_closed", "notify waitlist_closed", "notify waitlist_closed",
            "transaction commit", "session close",
        ])
        self.assertEqual([call for call in self.waitlist.calls if call[0] == "close_waitlist"], [
            ("close_waitlist", 21, FIRST_TICK), ("close_waitlist", 22, FIRST_TICK),
            ("close_waitlist", 23, FIRST_TICK),
        ])
        self.assertEqual(self.notifications.calls, [
            (1, SESSION_ID, "waitlist_closed", FIRST_TICK),
            (2, SESSION_ID, "waitlist_closed", FIRST_TICK),
            (3, SESSION_ID, "waitlist_closed", FIRST_TICK),
        ])
        # 只读快照一次；写事务里取得课次锁之后重取一次。
        self.assertEqual(
            [call[0] for call in self.waitlist.calls],
            ["list_waiting_for_session"] * 2 + ["lock_waitlist_entry"] * 3 + ["close_waitlist"] * 3,
        )

    def test_empty_snapshot_returns_without_write_transaction(self):
        self._arm(waitlist=_FakeWaitlistService(listing=[()]))

        self.logic._close_session_waitlists(SESSION_ID)

        self.assertEqual(self.events, [
            "session open", "transaction begin", "transaction commit", "session close",
        ])
        self.assertEqual(self.notifications.calls, [])

    def test_entries_no_longer_waiting_are_skipped_without_notification(self):
        entries = (_waitlist_entry(21, member_id=1), _waitlist_entry(22, member_id=2))
        self._arm(waitlist=_FakeWaitlistService(
            listing=[entries],
            locking=[_waitlist_entry(21), _waitlist_entry(22, status="cancelled")],
        ))

        self.logic._close_session_waitlists(SESSION_ID)

        self.assertEqual([call for call in self.waitlist.calls if call[0] == "close_waitlist"], [
            ("close_waitlist", 21, FIRST_TICK),
        ])
        self.assertEqual(self.notifications.calls, [(1, SESSION_ID, "waitlist_closed", FIRST_TICK)])

    def test_candidate_change_reopens_then_succeeds(self):
        # 只读快照只看到一位；等锁期间另一位入队，写事务重取后发现不一致，回滚重开。
        before = (_waitlist_entry(21, member_id=1),)
        after = (before[0], _waitlist_entry(22, member_id=2))
        waitlist = _FakeWaitlistService(listing=[before, after])
        self._arm(waitlist=waitlist)

        self.logic._close_session_waitlists(SESSION_ID)

        # 快照读两次、写事务两次；第一次写事务在重取时才发现变化，没有任何写入。
        self.assertEqual(len(self.opened), 4)
        self.assertEqual(
            [tx.exited_with for tx in self.transactions], [None, _CandidatesChanged, None, None],
        )
        self.assertEqual(
            [call[0] for call in waitlist.calls],
            ["list_waiting_for_session"] * 4 + ["lock_waitlist_entry"] * 2 + ["close_waitlist"] * 2,
        )
        self.assertEqual(len(self.notifications.calls), 2)

    def test_candidates_keep_changing_maps_to_conflict(self):
        first = (_waitlist_entry(21),)
        second = (_waitlist_entry(21), _waitlist_entry(22, member_id=2))
        waitlist = _FakeWaitlistService(listing=[first, second] * 4)
        self._arm(waitlist=waitlist)

        with self.assertRaises(ConflictError) as ctx:
            self.logic._close_session_waitlists(SESSION_ID)

        self.assertEqual(str(ctx.exception), "课次的候补持续变化，请稍后重试")
        # 最初一次加三次重开：快照读与写事务各四次，全部没有写入。
        self.assertEqual(len(self.opened), 8)
        self.assertEqual([call[0] for call in waitlist.calls], ["list_waiting_for_session"] * 8)
        self.assertEqual(self.notifications.calls, [])

    def test_missing_candidate_member_propagates_not_found(self):
        self._arm(waitlist=_FakeWaitlistService(listing=[(_waitlist_entry(21),)]))
        self._wire_repos(member=_FakeLockRepo(outcomes=[None]))

        with self.assertRaises(NotFoundError) as ctx:
            self.logic._close_session_waitlists(SESSION_ID)

        self.assertEqual(str(ctx.exception), "课次的候补会员不存在")
        self.assertEqual(self.notifications.calls, [])

    def test_missing_session_propagates_not_found(self):
        self._arm(waitlist=_FakeWaitlistService(listing=[(_waitlist_entry(21),)]))
        self._wire_repos(session=_FakeLockRepo(outcomes=[None]))

        with self.assertRaises(NotFoundError) as ctx:
            self.logic._close_session_waitlists(SESSION_ID)

        self.assertEqual(str(ctx.exception), "课次不存在")
        self.assertEqual(self.notifications.calls, [])

    def test_notification_storage_error_maps_to_close_session_failed(self):
        notifications = _FakeNotificationService(outcomes=[SQLAlchemyError("boom")])
        self._arm(
            waitlist=_FakeWaitlistService(listing=[(_waitlist_entry(21),)]),
            notifications=notifications,
        )

        with self.assertRaises(StorageError) as ctx:
            self.logic._close_session_waitlists(SESSION_ID)

        self.assertEqual(str(ctx.exception), "关闭课次候补失败")


# ===== 候补核对任务 =====


class ReconcileWaitlistsTest(ReservationLogicTestBase):
    def _record_promotions(self, failures=()):
        """把逐课次递补换成记录调用的替身；failures 里的课次抛错。"""
        self.promoted = []

        def promote(session_id):
            self.promoted.append(session_id)
            if session_id in failures:
                raise RuntimeError("boom")
            return False

        self.logic._promote_session = promote

    def test_empty_candidates_return_without_logging(self):
        waitlist = _FakeWaitlistService(reconciliation=[()])
        self._wire(waitlist=waitlist)

        self.assertIsNone(self.logic.reconcile_waitlists())

        self.assertEqual(waitlist.calls, [("list_reconciliation_session_ids", NOW)])
        self.assertEqual(self.logged, [])
        self.assertEqual(self.failures, [])
        self.assertEqual(self.events, [
            "session open", "transaction begin", "transaction commit", "session close",
        ])

    def test_failed_session_is_logged_and_the_rest_continue(self):
        self._wire(waitlist=_FakeWaitlistService(reconciliation=[(SESSION_ID, 6, 7)]))
        self._record_promotions(failures={SESSION_ID})

        self.logic.reconcile_waitlists()

        self.assertEqual(self.promoted, [SESSION_ID, 6, 7])
        self.assertEqual(
            [operation for operation, _ in self.failures], [Operation.WAITLIST_RECONCILE.value],
        )
        self.assertIsInstance(self.failures[0][1], RuntimeError)
        self.assertEqual(self.logged, [])

    def test_locating_read_error_maps_to_reconcile_failed(self):
        self._wire(waitlist=_FakeWaitlistService(reconciliation=[SQLAlchemyError("boom")]))

        with self.assertRaises(StorageError) as ctx:
            self.logic.reconcile_waitlists()

        self.assertEqual(str(ctx.exception), "核对候补失败")
        self.assertIsInstance(ctx.exception.__cause__, SQLAlchemyError)
        self.assertEqual(self.failures, [])

    def test_session_cap_limits_one_round_to_the_first_candidates(self):
        self._wire(waitlist=_FakeWaitlistService(reconciliation=[(SESSION_ID, 6, 7)]))
        self._record_promotions()

        with patch.object(reservation_logic_module, "RECONCILE_MAX_SESSIONS", 2):
            self.logic.reconcile_waitlists()

        self.assertEqual(self.promoted, [SESSION_ID, 6])
        self.assertEqual(self.failures, [])

    def test_time_budget_exhausted_processes_nothing(self):
        self._wire(waitlist=_FakeWaitlistService(reconciliation=[(SESSION_ID, 6, 7)]))
        self._record_promotions()

        with patch.object(reservation_logic_module, "RECONCILE_TIME_BUDGET_SECONDS", 0):
            self.logic.reconcile_waitlists()

        self.assertEqual(self.promoted, [])
        self.assertEqual(self.failures, [])

    def test_round_limits_default_to_five_seconds_and_hundred_sessions(self):
        self.assertEqual(RECONCILE_MAX_SESSIONS, 100)
        self.assertEqual(RECONCILE_TIME_BUDGET_SECONDS, 5.0)

    def test_leftover_waitlist_of_cancelled_session_is_closed(self):
        waitlist = _FakeWaitlistService(
            reconciliation=[(SESSION_ID,)], listing=[(_waitlist_entry(21),)],
        )
        self._wire(waitlist=waitlist)
        cancelled = SimpleNamespace(starts_at=SESSION_START, status="cancelled")
        self._wire_repos(session=_FakeLockRepo(get_outcomes=[cancelled]))

        self.logic.reconcile_waitlists()

        # 定位发现课次不再可预约：关闭它的候补并写关闭通知，不记失败日志。
        # 候补读取共三次：递补定位、关闭前的只读快照、写事务里加锁之后的重取。
        self.assertEqual([call[:2] for call in waitlist.calls], [
            ("list_reconciliation_session_ids", NOW),
            ("list_waiting_for_session", SESSION_ID),
            ("list_waiting_for_session", SESSION_ID),
            ("list_waiting_for_session", SESSION_ID),
            ("lock_waitlist_entry", 21), ("close_waitlist", 21),
        ])
        self.assertEqual(self.logic._notification_service.calls, [
            (1, SESSION_ID, "waitlist_closed", NOW),
        ])
        self.assertEqual(self.failures, [])
        self.assertEqual(self.logged, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
