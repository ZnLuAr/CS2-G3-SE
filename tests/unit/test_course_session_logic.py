"""CourseLogic 排课与按请求编号核实的单元测试：事务边界、1062 回放、1213 重试与提交后日志。

会话工厂、事务上下文、服务与日志函数都用替身，不连接数据库；
真实回滚与并发由 MySQL 集成用例验证。
"""

from __future__ import annotations

import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

import src.logic.course_logic as course_logic_module
from src.errors import (
    InvalidInputError,
    InvalidState,
    OutcomeUnknownError,
    ScheduleConflict,
    StorageError,
)
from src.logging import Operation
from src.models.contracts import (
    Actor,
    CoachView,
    CourseView,
    RoomView,
    SessionInput,
    SessionView,
)
from src.logic.course_logic import CourseLogic

NOW = datetime(2026, 12, 1, 3, 0, 0, tzinfo=timezone.utc)
STARTS = datetime.now(timezone.utc) + timedelta(hours=48)
ENDS = STARTS + timedelta(minutes=60)
RID = str(uuid.uuid4())

ADMIN = Actor(account_id=1, role="admin", member_id=None, coach_id=None)

SESSION_DATA = SessionInput(course_id=1, coach_id=20, room_id=5, starts_at=STARTS, ends_at=ENDS)


def _session_view(session_id=7) -> SessionView:
    return SessionView(
        id=session_id,
        course=CourseView(id=1, name="私教体验课", description=None, kind="private",
                          duration_minutes=60, is_active=True, created_at=NOW, updated_at=NOW),
        coach=CoachView(id=20, name="张教练", phone=None, is_active=True,
                        created_at=NOW, updated_at=NOW),
        room=RoomView(id=5, name="一号房", location=None, is_active=True,
                      created_at=NOW, updated_at=NOW),
        course_name="私教体验课", kind="private", duration_minutes=60,
        starts_at=STARTS, ends_at=ENDS, capacity=1, occupied_count=0,
        available_count=1, status="scheduled", created_at=NOW, updated_at=NOW,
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
    return OperationalError("UPDATE course_sessions SET ...", {}, _Deadlock(1213, "Deadlock found"))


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


class _FakeService:
    """服务替身：记录每次调用；按预设脚本返回结果或抛出异常。

    outcomes 是异常或结果的队列，按调用次序逐个消费；耗尽后重复最后一项。
    """

    def __init__(self, outcomes):
        self._outcomes = list(outcomes)
        self.calls: list[tuple] = []

    def _handle(self, call):
        self.calls.append(call)
        outcome = self._outcomes.pop(0) if len(self._outcomes) > 1 else self._outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def create_session(self, session, actor, data, request_id):
        return self._handle(("create_session", data, request_id))

    def get_session(self, session, actor, session_id):
        return self._handle(("get_session", session_id))

    def get_session_by_request(self, session, actor, request_id):
        return self._handle(("get_session_by_request", request_id))

    def complete_session(self, session, actor, session_id):
        return self._handle(("complete_session", session_id))


class CourseSessionLogicTestBase(unittest.TestCase):
    def setUp(self):
        self.opened: list[_FakeSession] = []
        self.transactions: list[_FakeTransaction] = []
        self.logged: list[dict] = []       # log_event 收到的字段
        self.reported: list[tuple] = []    # report_log_failure 收到的参数
        self._fail_commit = False

        def transaction_factory(session, *, request_id=None, record_id=None):
            tx = _FakeTransaction(
                session, request_id=request_id, record_id=record_id, fail_commit=self._fail_commit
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

        def log_success(operation, *, actor_id=None, result_id=None):
            self.logged.append({
                "operation": operation, "outcome": "success",
                "actor_id": actor_id, "result_id": result_id,
            })

        for patch_target, replacement in (
            ("transaction", transaction_factory),
            ("log_event", log_event),
            ("report_log_failure", report_log_failure),
            ("log_success", log_success),
        ):
            item = patch.object(course_logic_module, patch_target, replacement)
            item.start()
            self.addCleanup(item.stop)
        self.logic = CourseLogic(session_factory, None, None, None)  # type: ignore[arg-type]

    def _wire(self, outcomes) -> _FakeService:
        service = _FakeService(outcomes)
        self.logic._course_service = service
        return service


class CreateSessionEntryTest(CourseSessionLogicTestBase):
    def test_create_session_rejects_malformed_request_id_before_opening_session(self):
        for bad in ("not-a-uuid", RID.upper(), ""):
            with self.subTest(request_id=bad):
                with self.assertRaises(InvalidInputError):
                    self.logic.create_session(ADMIN, SESSION_DATA, bad)
        self.assertEqual(self.opened, [])
        self.assertEqual(self.transactions, [])

    def test_create_session_commits_and_logs_with_request_id(self):
        service = self._wire([_session_view()])

        result = self.logic.create_session(ADMIN, SESSION_DATA, RID)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.transactions), 1)
        self.assertEqual(self.transactions[0].request_id, RID)
        self.assertTrue(self.transactions[0].entered)
        self.assertIsNone(self.transactions[0].exited_with)
        self.assertTrue(self.opened[0].closed)
        # 服务收到的是规范化后的请求编号。
        self.assertEqual(service.calls[0][2], RID)
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.logged[0]["operation"], Operation.SESSION_CREATE.value)
        self.assertEqual(self.logged[0]["outcome"], "success")
        self.assertEqual(self.logged[0]["actor_id"], 1)
        self.assertEqual(self.logged[0]["request_id"], RID)
        self.assertEqual(self.logged[0]["result_id"], 7)

    def test_business_error_propagates_without_logging(self):
        self._wire([ScheduleConflict("教练或场地在该时段已有课次")])

        with self.assertRaises(ScheduleConflict):
            self.logic.create_session(ADMIN, SESSION_DATA, RID)

        self.assertEqual(self.transactions[0].exited_with, ScheduleConflict)
        self.assertTrue(self.opened[0].closed)
        self.assertEqual(self.logged, [])


class CreateSessionConflictTest(CourseSessionLogicTestBase):
    def test_duplicate_key_replays_in_second_transaction(self):
        """后到者撞 uq_operation_request：本事务回滚，换新事务在同一编号上回放。"""
        service = self._wire([_duplicate_key_error(), _session_view()])

        result = self.logic.create_session(ADMIN, SESSION_DATA, RID)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.opened), 2)
        self.assertEqual(len(self.transactions), 2)
        for tx in self.transactions:
            self.assertEqual(tx.request_id, RID)
        self.assertEqual([call[0] for call in service.calls], ["create_session", "create_session"])
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.logged[0]["result_id"], 7)

    def test_duplicate_key_replay_conflicts_again_maps_to_storage(self):
        service = self._wire([_duplicate_key_error(), _duplicate_key_error()])

        with self.assertRaises(StorageError) as ctx:
            self.logic.create_session(ADMIN, SESSION_DATA, RID)
        self.assertEqual(str(ctx.exception), "同一请求编号并发提交，请按原编号核实结果")
        self.assertIsInstance(ctx.exception.__cause__, IntegrityError)
        self.assertEqual(len(self.transactions), 2)
        self.assertEqual(self.logged, [])

    def test_other_integrity_error_maps_to_storage(self):
        """非 1062 的完整性错误不重试，直接转 StorageError。"""
        self._wire([_foreign_key_error()])

        with self.assertRaises(StorageError) as ctx:
            self.logic.create_session(ADMIN, SESSION_DATA, RID)
        self.assertEqual(str(ctx.exception), "排课失败")
        self.assertIsInstance(ctx.exception.__cause__, IntegrityError)
        self.assertEqual(len(self.opened), 1)
        self.assertEqual(self.logged, [])


class CreateSessionDatabaseErrorTest(CourseSessionLogicTestBase):
    def test_deadlock_retries_once_on_same_request_id(self):
        """1213 重试在原请求编号上重走全部校验与锁，不换编号才能命中幂等记录。"""
        service = self._wire([_deadlock_error(), _session_view()])

        result = self.logic.create_session(ADMIN, SESSION_DATA, RID)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.transactions), 2)
        self.assertEqual(self.transactions[0].request_id, RID)
        self.assertEqual(self.transactions[1].request_id, RID)
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(service.calls[0][1], SESSION_DATA)
        self.assertEqual(service.calls[1][1], SESSION_DATA)

    def test_second_deadlock_maps_to_storage(self):
        self._wire([_deadlock_error(), _deadlock_error()])

        with self.assertRaises(StorageError) as ctx:
            self.logic.create_session(ADMIN, SESSION_DATA, RID)
        self.assertEqual(str(ctx.exception), "排课失败")
        self.assertIsInstance(ctx.exception.__cause__, OperationalError)
        # 只重试一次：两次死锁后不再有第三个事务。
        self.assertEqual(len(self.transactions), 2)
        self.assertEqual(self.logged, [])

    def test_sqlalchemy_error_maps_to_storage(self):
        self._wire([SQLAlchemyError("boom")])

        with self.assertRaises(StorageError) as ctx:
            self.logic.create_session(ADMIN, SESSION_DATA, RID)
        self.assertEqual(str(ctx.exception), "排课失败")
        self.assertIsInstance(ctx.exception.__cause__, SQLAlchemyError)
        self.assertEqual(self.logged, [])

    def test_commit_unknown_propagates_with_request_and_result_ids(self):
        self._wire([_session_view()])
        self._fail_commit = True

        with self.assertRaises(OutcomeUnknownError) as ctx:
            self.logic.create_session(ADMIN, SESSION_DATA, RID)

        self.assertEqual(ctx.exception.request_id, RID)
        self.assertEqual(ctx.exception.record_id, 7)
        self.assertEqual(len(self.transactions), 1)
        self.assertEqual(self.logged, [])

    def test_log_failure_keeps_committed_result(self):
        """日志失败不回滚已提交的业务（合同 11.1）：结果照常返回，失败交给固定提示。"""
        self._wire([_session_view()])

        def failing_log_event(level, **fields):
            raise RuntimeError("log sink down")

        with patch.object(course_logic_module, "log_event", failing_log_event):
            result = self.logic.create_session(ADMIN, SESSION_DATA, RID)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.reported), 1)
        self.assertEqual(self.reported[0][0], Operation.SESSION_CREATE.value)
        self.assertIsInstance(self.reported[0][1], RuntimeError)


class GetSessionByRequestEntryTest(CourseSessionLogicTestBase):
    def test_get_session_by_request_validates_request_id_before_session(self):
        for bad in ("not-a-uuid", ""):
            with self.subTest(request_id=bad):
                with self.assertRaises(InvalidInputError):
                    self.logic.get_session_by_request(ADMIN, bad)
        self.assertEqual(self.opened, [])
        self.assertEqual(self.transactions, [])

    def test_get_session_by_request_uses_short_transaction_without_logging(self):
        service = self._wire([_session_view()])

        result = self.logic.get_session_by_request(ADMIN, RID)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.transactions), 1)
        self.assertIsNone(self.transactions[0].request_id)
        self.assertEqual(service.calls[0][1], RID)
        self.assertTrue(self.opened[0].closed)
        self.assertEqual(self.logged, [])

    def test_get_session_by_request_sqlalchemy_error_maps_to_storage(self):
        self._wire([SQLAlchemyError("boom")])

        with self.assertRaises(StorageError) as ctx:
            self.logic.get_session_by_request(ADMIN, RID)
        self.assertEqual(str(ctx.exception), "查询课次失败")
        self.assertIsInstance(ctx.exception.__cause__, SQLAlchemyError)


class CompleteSessionEntryTest(CourseSessionLogicTestBase):
    def test_complete_session_commits_and_logs_without_request_id(self):
        service = self._wire([_session_view()])

        result = self.logic.complete_session(ADMIN, 100)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.transactions), 1)
        # 结束课次不带请求编号：事务只带 record_id 供提交结果未知时核实。
        self.assertIsNone(self.transactions[0].request_id)
        self.assertEqual(self.transactions[0].record_id, 100)
        self.assertTrue(self.opened[0].closed)
        self.assertEqual(service.calls, [("complete_session", 100)])
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.logged[0]["operation"], Operation.SESSION_COMPLETE.value)
        self.assertEqual(self.logged[0]["actor_id"], 1)
        self.assertEqual(self.logged[0]["result_id"], 7)

    def test_complete_session_deadlock_retries_once(self):
        self._wire([_deadlock_error(), _session_view()])

        result = self.logic.complete_session(ADMIN, 100)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.transactions), 2)
        self.assertEqual(self.transactions[0].record_id, 100)
        self.assertEqual(self.transactions[1].record_id, 100)
        self.assertEqual(len(self.logged), 1)

    def test_complete_session_sqlalchemy_error_maps_to_storage(self):
        self._wire([SQLAlchemyError("boom")])

        with self.assertRaises(StorageError) as ctx:
            self.logic.complete_session(ADMIN, 100)
        self.assertEqual(str(ctx.exception), "结束课次失败")
        self.assertIsInstance(ctx.exception.__cause__, SQLAlchemyError)
        self.assertEqual(self.logged, [])

    def test_complete_session_commit_unknown_propagates_with_record_id(self):
        self._wire([_session_view()])
        self._fail_commit = True

        with self.assertRaises(OutcomeUnknownError) as ctx:
            self.logic.complete_session(ADMIN, 100)

        self.assertIsNone(ctx.exception.request_id)
        self.assertEqual(ctx.exception.record_id, 100)
        self.assertEqual(len(self.transactions), 1)
        self.assertEqual(self.logged, [])

    def test_complete_session_business_error_propagates_without_logging(self):
        self._wire([InvalidState("课次尚未下课，不能结束")])

        with self.assertRaises(InvalidState):
            self.logic.complete_session(ADMIN, 100)

        self.assertEqual(self.transactions[0].exited_with, InvalidState)
        self.assertTrue(self.opened[0].closed)
        self.assertEqual(self.logged, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
