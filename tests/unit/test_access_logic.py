"""AccessLogic 单元测试：事务边界、并发重试、提交未知、错误映射与提交后日志。

会话工厂、事务上下文和日志函数都用替身，不连接数据库；
真实回滚与并发由 MySQL 集成用例验证。
"""

from __future__ import annotations

import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch

from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

import src.logic.access_logic as access_logic_module
from src.errors import OutcomeUnknownError, StorageError
from src.errors.business import InvalidInputError, PermissionDenied
from src.logging import Operation, Outcome
from src.models.contracts import (
    Actor,
    DurationGymCardEntryAuthorization,
    DurationGymCardEntrySourceInput,
    EntryInput,
    EntryView,
)
from src.logic.access_logic import AccessLogic

REQUEST_ID = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"
NOW = datetime(2026, 12, 8, 3, 0, 0, tzinfo=timezone.utc)
TODAY = date(2026, 12, 8)
# 大写、无短横线、非 UUID、空串、非字符串、None：格式校验在开启会话前拒绝（合同 4.2）。
MALFORMED_REQUEST_IDS = (
    REQUEST_ID.upper(),
    "23b5e8702eab45c8aeb894858b3e8cd3",
    "not-a-uuid",
    "",
    123,
    None,
)


def _actor():
    return Actor(account_id=10, role="receptionist", member_id=None, coach_id=None)


def _entry_view(entry_id=300):
    return EntryView(
        id=entry_id, member_id=7,
        authorization=DurationGymCardEntryAuthorization(
            kind="duration_gym_card", entry_id=entry_id, member_id=7,
            gym_card_id=101, business_date=TODAY, authorized_at=NOW,
        ),
        business_date=TODAY, entered_at=NOW, operator_id=10,
    )


def _register_input():
    return EntryInput(member_id=7, source=DurationGymCardEntrySourceInput(
        kind="duration_gym_card", gym_card_id=101,
    ))


def _duplicate_key_error():
    """构造带 MySQL 1062 错误码的 IntegrityError 替身。"""
    return IntegrityError("stmt", {}, Exception(1062, "Duplicate entry"))


def _deadlock_error(code=1213):
    """构造带指定 MySQL 错误码的 OperationalError 替身（1213 死锁、1205 锁等待超时）。"""
    messages = {1213: "Deadlock found when trying to get lock", 1205: "Lock wait timeout exceeded"}
    return OperationalError("stmt", {}, Exception(code, messages.get(code, "error")))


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
    """服务替身：按预设的返回序列或异常序列响应；记录每次调用与会话。"""

    def __init__(self, *, results=None, errors=None):
        self._results = list(results or [])
        self._errors = list(errors or [])
        self.calls = []
        self.sessions = []

    def register_entry(self, session, actor, data, request_id):
        return self._handle(("register_entry", request_id), session)

    def get_today_entry(self, session, actor, member_id):
        return self._handle(("get_today_entry", member_id), session)

    def get_entry_by_request(self, session, actor, request_id):
        return self._handle(("get_entry_by_request", request_id), session)

    def _handle(self, call, session):
        self.calls.append(call)
        self.sessions.append(session)
        if self._errors:
            error = self._errors.pop(0)
            raise error
        return self._results.pop(0)


class AccessLogicTestBase(unittest.TestCase):
    def setUp(self):
        self.session = _FakeSession()
        self.opened: list[_FakeSession] = []
        self.transactions: list[_FakeTransaction] = []
        self.logged: list[dict] = []
        self.log_event_error: Exception | None = None
        self._fail_commit = False

        def transaction_factory(session, *, request_id=None, record_id=None):
            tx = _FakeTransaction(
                session, request_id=request_id, record_id=record_id,
                fail_commit=self._fail_commit,
            )
            self.transactions.append(tx)
            return tx

        def log_event(*args, **kwargs):
            self.logged.append({"args": args, "kwargs": kwargs})
            if self.log_event_error is not None:
                raise self.log_event_error

        self._patches = [
            patch.object(access_logic_module, "transaction", transaction_factory),
            patch.object(access_logic_module, "log_event", log_event),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        """每次操作之后，Logic 开过的会话全部经由上下文管理器关闭。"""
        for session in self.opened:
            self.assertTrue(session.closed)
        super().tearDown()

    def _logic(self, service):
        def session_factory():
            session = _FakeSession()
            self.opened.append(session)
            return session

        return AccessLogic(session_factory, service)


class RegisterEntryLogicTest(AccessLogicTestBase):
    def test_commits_in_one_transaction_and_logs_after_success(self):
        view = _entry_view()
        service = _FakeService(results=[view])
        result = self._logic(service).register_entry(_actor(), _register_input(), REQUEST_ID)

        self.assertIs(result, view)
        self.assertEqual(len(self.transactions), 1)
        self.assertTrue(self.transactions[0].entered)
        # 规范化后的请求编号同时传给事务（提交未知时核实）和服务（幂等键）。
        self.assertEqual(self.transactions[0].request_id, REQUEST_ID)
        self.assertEqual(service.calls[0][1], REQUEST_ID)
        kwargs = self.logged[0]["kwargs"]
        self.assertEqual(kwargs["operation"], Operation.ENTRY_REGISTER.value)
        self.assertEqual(kwargs["outcome"], Outcome.SUCCESS.value)
        self.assertEqual(kwargs["actor_id"], 10)
        self.assertEqual(kwargs["request_id"], REQUEST_ID)
        self.assertEqual(kwargs["result_id"], 300)

    def test_rejects_malformed_request_id_before_opening_session(self):
        """合同 4.2：request_id 的格式校验在进入事务前完成，非法编号不开会话。"""
        service = _FakeService(results=[_entry_view()])
        for bad in MALFORMED_REQUEST_IDS:
            with self.subTest(request_id=bad), self.assertRaises(InvalidInputError):
                self._logic(service).register_entry(_actor(), _register_input(), bad)

        self.assertEqual(self.opened, [])
        self.assertEqual(self.transactions, [])
        self.assertEqual(service.calls, [])
        self.assertEqual(self.logged, [])

    def test_duplicate_key_retries_in_new_session(self):
        """合同 12.7.3：1062 冲突换新事务重试一次，第二次经预查或锁定复核回放。"""
        view = _entry_view()
        service = _FakeService(results=[view], errors=[_duplicate_key_error()])
        result = self._logic(service).register_entry(_actor(), _register_input(), REQUEST_ID)

        self.assertIs(result, view)
        # 两次服务调用在两个不同会话（事务）里进行。
        self.assertEqual(len(service.calls), 2)
        self.assertIsNot(service.sessions[0], service.sessions[1])
        self.assertEqual(len(self.opened), 2)
        self.assertEqual(self.logged[0]["kwargs"]["result_id"], 300)

    def test_second_duplicate_key_becomes_storage_error(self):
        service = _FakeService(errors=[_duplicate_key_error(), _duplicate_key_error()])
        with self.assertRaises(StorageError) as ctx:
            self._logic(service).register_entry(_actor(), _register_input(), REQUEST_ID)

        self.assertEqual(ctx.exception.message, "入场登记并发冲突，请按原请求编号核实结果")
        self.assertEqual(self.logged, [])

    def test_other_integrity_error_becomes_storage_error(self):
        other = IntegrityError("stmt", {}, Exception(1452, "Foreign key fails"))
        service = _FakeService(errors=[other])
        with self.assertRaises(StorageError) as ctx:
            self._logic(service).register_entry(_actor(), _register_input(), REQUEST_ID)

        self.assertEqual(ctx.exception.message, "登记入场失败")
        self.assertEqual(len(service.calls), 1)
        self.assertEqual(self.logged, [])

    def test_sqlalchemy_error_maps_to_storage_error(self):
        service = _FakeService(errors=[SQLAlchemyError("boom")])
        with self.assertRaises(StorageError) as ctx:
            self._logic(service).register_entry(_actor(), _register_input(), REQUEST_ID)

        self.assertEqual(ctx.exception.message, "登记入场失败")
        self.assertEqual(self.logged, [])

    def test_business_error_propagates_without_logging(self):
        service = _FakeService(errors=[PermissionDenied("只有前台和管理员可以登记入场")])
        with self.assertRaises(PermissionDenied):
            self._logic(service).register_entry(_actor(), _register_input(), REQUEST_ID)
        self.assertEqual(self.logged, [])

    def test_outcome_unknown_carries_request_and_record_id(self):
        self._fail_commit = True
        service = _FakeService(results=[_entry_view(entry_id=300)])
        with self.assertRaises(OutcomeUnknownError) as ctx:
            self._logic(service).register_entry(_actor(), _register_input(), REQUEST_ID)

        # 合同 12.7.4：提交未知时带请求编号与入场编号，不记成功日志。
        self.assertEqual(ctx.exception.request_id, REQUEST_ID)
        self.assertEqual(ctx.exception.record_id, 300)
        self.assertEqual(self.logged, [])

    def test_no_success_log_when_log_event_fails(self):
        self.log_event_error = RuntimeError("disk full")
        with patch.object(access_logic_module, "report_log_failure") as report:
            result = self._logic(_FakeService(results=[_entry_view()])).register_entry(
                _actor(), _register_input(), REQUEST_ID,
            )

        # 合同 11.1：日志失败不回滚已提交的业务，业务结果照常返回。
        self.assertEqual(result.id, 300)
        self.assertEqual(report.call_count, 1)

    def test_deadlock_retries_once_in_same_request_and_succeeds(self):
        """1213 死锁事务已被数据库整体回滚，用同一编号的新事务重试一次。"""
        view = _entry_view()
        service = _FakeService(results=[view], errors=[_deadlock_error()])
        result = self._logic(service).register_entry(_actor(), _register_input(), REQUEST_ID)

        self.assertIs(result, view)
        # 两次尝试都在 _register_once 内部循环完成：服务层调用 2 次，编号不变。
        self.assertEqual(len(service.calls), 2)
        self.assertEqual(service.calls[0][1], REQUEST_ID)
        self.assertEqual(service.calls[1][1], REQUEST_ID)
        self.assertIsNot(service.sessions[0], service.sessions[1])
        self.assertEqual(len(self.opened), 2)
        # 重试成功后只记一条成功日志，请求编号不变。
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.logged[0]["kwargs"]["request_id"], REQUEST_ID)
        self.assertEqual(self.logged[0]["kwargs"]["result_id"], 300)

    def test_second_deadlock_becomes_storage_error(self):
        service = _FakeService(errors=[_deadlock_error(), _deadlock_error()])
        with self.assertRaises(StorageError) as ctx:
            self._logic(service).register_entry(_actor(), _register_input(), REQUEST_ID)

        self.assertEqual(ctx.exception.message, "登记入场失败")
        self.assertEqual(len(service.calls), 2)
        self.assertEqual(self.logged, [])

    def test_lock_wait_timeout_does_not_retry(self):
        """非 1213 的 OperationalError（1205 锁等待超时）不重试，直接转存储错误。"""
        service = _FakeService(errors=[_deadlock_error(code=1205)])
        with self.assertRaises(StorageError):
            self._logic(service).register_entry(_actor(), _register_input(), REQUEST_ID)
        self.assertEqual(len(service.calls), 1)
        self.assertEqual(self.logged, [])


class EntryQueryLogicTest(AccessLogicTestBase):
    def test_get_today_entry_runs_read_only_without_success_log(self):
        view = _entry_view()
        service = _FakeService(results=[view])
        result = self._logic(service).get_today_entry(_actor(), 7)

        self.assertIs(result, view)
        self.assertEqual(len(self.transactions), 1)
        self.assertIsNone(self.transactions[0].request_id)
        self.assertEqual(service.calls, [("get_today_entry", 7)])
        # 查询不记成功日志（合同 11.1）。
        self.assertEqual(self.logged, [])

    def test_get_today_entry_maps_database_errors(self):
        service = _FakeService(errors=[SQLAlchemyError("boom")])
        with self.assertRaises(StorageError) as ctx:
            self._logic(service).get_today_entry(_actor(), 7)

        self.assertEqual(ctx.exception.message, "查询入场记录失败")
        self.assertEqual(self.logged, [])

    def test_get_entry_by_request_normalizes_id_and_runs_read_only(self):
        view = _entry_view()
        service = _FakeService(results=[view])
        result = self._logic(service).get_entry_by_request(_actor(), REQUEST_ID)

        self.assertIs(result, view)
        self.assertEqual(service.calls, [("get_entry_by_request", REQUEST_ID)])
        self.assertIsNone(self.transactions[0].request_id)
        self.assertEqual(self.logged, [])

    def test_get_entry_by_request_rejects_malformed_id_before_session(self):
        service = _FakeService(results=[_entry_view()])
        for bad in MALFORMED_REQUEST_IDS:
            with self.subTest(request_id=bad), self.assertRaises(InvalidInputError):
                self._logic(service).get_entry_by_request(_actor(), bad)

        self.assertEqual(self.opened, [])
        self.assertEqual(service.calls, [])
        self.assertEqual(self.logged, [])

    def test_get_entry_by_request_maps_database_errors(self):
        service = _FakeService(errors=[SQLAlchemyError("boom")])
        with self.assertRaises(StorageError) as ctx:
            self._logic(service).get_entry_by_request(_actor(), REQUEST_ID)

        self.assertEqual(ctx.exception.message, "查询入场记录失败")
        self.assertEqual(self.logged, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
