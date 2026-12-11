"""EntitlementLogic 单元测试：事务边界、提交未知、错误映射与提交后日志。

会话工厂、事务上下文和日志函数都用替身，不连接数据库；
真实回滚与并发由 MySQL 集成用例验证。
"""

from __future__ import annotations

import unittest
from datetime import date
from unittest.mock import patch

from sqlalchemy.exc import SQLAlchemyError

import src.logic.entitlement_logic as entitlement_logic_module
from src.errors import OutcomeUnknownError, StorageError
from src.errors.business import InvalidInputError
from src.logging.events import Operation
from src.logic.entitlement_logic import EntitlementLogic
from src.models.contracts import Actor, GymCardQuery, LessonPackageQuery, Page

TODAY = date(2026, 12, 8)


class _View:
    """带编号的结果替身：Logic 在提交成功后取 result.id 记日志。"""

    def __init__(self, result_id):
        self.id = result_id


def _actor(role="admin", member_id=None):
    return Actor(account_id=10, role=role, member_id=member_id, coach_id=None)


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
    """服务替身：记录每次调用；预设错误时抛出，否则返回预设视图或分页结果。"""

    def __init__(self, *, result=None, error=None):
        self._result = result
        self._error = error
        self.calls = []

    def _handle(self, call):
        self.calls.append(call)
        if self._error is not None:
            raise self._error
        return self._result

    def get_gym_card(self, session, actor, gym_card_id):
        return self._handle(("get_gym_card", session, actor, gym_card_id))

    def list_gym_cards(self, session, actor, query):
        return self._handle(("list_gym_cards", session, actor, query))

    def get_lesson_package(self, session, actor, lesson_package_id):
        return self._handle(("get_lesson_package", session, actor, lesson_package_id))

    def list_lesson_packages(self, session, actor, query):
        return self._handle(("list_lesson_packages", session, actor, query))

    def get_gym_membership(self, session, actor, member_id, business_date):
        return self._handle(
            ("get_gym_membership", session, actor, member_id, business_date),
        )

    def void_gym_card(self, session, actor, gym_card_id):
        return self._handle(("void_gym_card", session, actor, gym_card_id))

    def void_lesson_package(self, session, actor, lesson_package_id):
        return self._handle(
            ("void_lesson_package", session, actor, lesson_package_id),
        )


class EntitlementLogicTestBase(unittest.TestCase):
    def setUp(self):
        self.session = _FakeSession()
        self.opened: list[_FakeSession] = []
        self.transactions: list[_FakeTransaction] = []
        self.logged: list[dict] = []
        self._fail_commit = False

        def transaction_factory(session, *, request_id=None, record_id=None):
            tx = _FakeTransaction(
                session, request_id=request_id, record_id=record_id,
                fail_commit=self._fail_commit,
            )
            self.transactions.append(tx)
            return tx

        def log_success(operation, *, actor_id, result_id=None):
            self.logged.append(
                {"operation": operation, "actor_id": actor_id, "result_id": result_id},
            )

        self._patches = [
            patch.object(entitlement_logic_module, "transaction", transaction_factory),
            patch.object(entitlement_logic_module, "log_success", log_success),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def _logic(self, service):
        def session_factory():
            self.opened.append(self.session)
            return self.session

        return EntitlementLogic(session_factory, service)


class EntitlementReadPathTest(EntitlementLogicTestBase):
    """查询入口：短事务、透传参数、数据库错误按入口转换。"""

    def test_get_gym_card_uses_short_transaction(self):
        service = _FakeService(result="card")

        result = self._logic(service).get_gym_card(_actor(), 101)

        self.assertEqual(result, "card")
        # 服务收到的是事务上下文交出的会话与透传参数。
        self.assertIs(service.calls[0][1], self.session)
        self.assertEqual(service.calls[0][3], 101)
        self.assertEqual(len(self.transactions), 1)
        self.assertTrue(self.transactions[0].entered)
        self.assertTrue(self.session.closed)

    def test_list_gym_cards_uses_short_transaction(self):
        page = Page(items=[], total=0, page=1, page_size=20)
        query = GymCardQuery()
        service = _FakeService(result=page)

        result = self._logic(service).list_gym_cards(_actor(), query)

        self.assertEqual(result, page)
        self.assertIs(service.calls[0][3], query)
        self.assertTrue(self.session.closed)

    def test_get_lesson_package_uses_short_transaction(self):
        service = _FakeService(result="package")

        result = self._logic(service).get_lesson_package(_actor(), 700)

        self.assertEqual(result, "package")
        self.assertEqual(len(self.transactions), 1)
        self.assertTrue(self.session.closed)

    def test_list_lesson_packages_uses_short_transaction(self):
        page = Page(items=[], total=0, page=1, page_size=20)
        service = _FakeService(result=page)

        result = self._logic(service).list_lesson_packages(_actor(), LessonPackageQuery())

        self.assertEqual(result, page)
        self.assertTrue(self.session.closed)

    def test_get_gym_membership_passes_business_date_through(self):
        service = _FakeService(result="membership")

        result = self._logic(service).get_gym_membership(_actor(), 7, TODAY)

        self.assertEqual(result, "membership")
        self.assertEqual(service.calls[0][3], 7)
        self.assertEqual(service.calls[0][4], TODAY)

    def test_get_gym_membership_default_business_date_is_none(self):
        service = _FakeService(result="membership")

        self._logic(service).get_gym_membership(_actor(), 7)

        self.assertIsNone(service.calls[0][4])

    def test_database_errors_map_to_storage_error(self):
        cases = (
            ("get_gym_card", (_actor(), 101), "查询健身房卡失败"),
            ("list_gym_cards", (_actor(), GymCardQuery()), "查询健身房卡列表失败"),
            ("get_lesson_package", (_actor(), 700), "查询课包失败"),
            ("list_lesson_packages", (_actor(), LessonPackageQuery()), "查询课包列表失败"),
            ("get_gym_membership", (_actor(), 7), "查询会员资格失败"),
        )
        for method, args, message in cases:
            with (
                self.subTest(method=method),
                self.assertRaises(StorageError) as ctx,
            ):
                getattr(
                    self._logic(_FakeService(error=SQLAlchemyError("boom"))), method,
                )(*args)
            self.assertIn(message, str(ctx.exception))
            self.assertTrue(self.session.closed)


class EntitlementVoidPathTest(EntitlementLogicTestBase):
    """作废入口：单事务提交、record_id 核实、提交成功后记日志。"""

    def test_void_gym_card_commits_with_record_id_and_logs(self):
        service = _FakeService(result=_View(result_id=101))

        result = self._logic(service).void_gym_card(_actor(), 101)

        self.assertEqual(result.id, 101)
        self.assertEqual(len(self.transactions), 1)
        self.assertIsNone(self.transactions[0].request_id)
        self.assertEqual(self.transactions[0].record_id, 101)
        self.assertTrue(self.session.closed)
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.logged[0]["operation"], Operation.GYM_CARD_VOID.value)
        self.assertEqual(self.logged[0]["actor_id"], 10)
        self.assertEqual(self.logged[0]["result_id"], 101)

    def test_void_lesson_package_commits_with_record_id_and_logs(self):
        service = _FakeService(result=_View(result_id=700))

        result = self._logic(service).void_lesson_package(_actor(), 700)

        self.assertEqual(result.id, 700)
        self.assertEqual(self.transactions[0].record_id, 700)
        self.assertEqual(
            self.logged[0]["operation"], Operation.LESSON_PACKAGE_VOID.value,
        )
        self.assertEqual(self.logged[0]["result_id"], 700)

    def test_business_error_propagates_without_logging(self):
        service = _FakeService(error=InvalidInputError("健身房卡编号必须是有效的正整数"))
        with self.assertRaises(InvalidInputError):
            self._logic(service).void_gym_card(_actor(), 0)

        self.assertEqual(self.transactions[0].exited_with, InvalidInputError)
        self.assertEqual(self.logged, [])

    def test_database_error_maps_to_storage_error(self):
        with self.assertRaises(StorageError):
            self._logic(_FakeService(error=SQLAlchemyError("boom"))).void_gym_card(_actor(), 101)
        self.assertTrue(self.session.closed)
        self.assertEqual(self.logged, [])

    def test_commit_unknown_propagates_with_record_id(self):
        """合同 12.7.4：提交未知不被转写，带卡编号供核实，也不记成功日志。"""
        self._fail_commit = True
        with self.assertRaises(OutcomeUnknownError) as ctx:
            self._logic(_FakeService(result="card")).void_gym_card(_actor(), 101)

        self.assertEqual(ctx.exception.record_id, 101)
        self.assertIsNone(ctx.exception.request_id)
        self.assertTrue(self.session.closed)
        self.assertEqual(self.logged, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
