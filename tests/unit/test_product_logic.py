"""ProductLogic 单元测试：事务边界、提交成功后的操作日志与错误映射。

会话工厂、事务上下文和日志函数都用替身，不连接数据库；
真实回滚与并发由 MySQL 集成用例验证。
"""

from __future__ import annotations

import logging
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy.exc import SQLAlchemyError

import src.logic.product_logic as product_logic_module
import src.logging.events as logging_events
from src.errors import OutcomeUnknownError, StorageError
from src.errors.business import InvalidInputError
from src.logging import Operation, Outcome
from src.models.contracts import (
    Actor,
    DurationGymCardProductTerms,
    DurationGymCardProductView,
    GiftRuleRevisionInput,
    LessonPackageGiftRuleInput,
    LessonPackageGiftRuleQuery,
    LessonPackageGiftRuleView,
    LessonPackageProductTerms,
    LessonPackageProductView,
    NamedQuery,
    Page,
    PageRequest,
    VisitGymCardProductTerms,
    VisitGymCardProductView,
)
from src.logic.product_logic import ProductLogic

NOW = datetime(2026, 12, 1, 4, 0, 0, tzinfo=timezone.utc)


def _actor():
    return Actor(account_id=10, role="admin", member_id=None, coach_id=None)


def _duration_view(product_id=7):
    return DurationGymCardProductView(
        kind="duration",
        id=product_id,
        terms=DurationGymCardProductTerms(
            kind="duration", name="年卡", price=Decimal("1999.00"),
            valid_days=365, start_policy="immediate",
        ),
        is_sale_enabled=True,
        is_gift_enabled=True,
        created_at=NOW,
        updated_at=NOW,
    )


def _visit_view(product_id=8):
    return VisitGymCardProductView(
        kind="visit",
        id=product_id,
        terms=VisitGymCardProductTerms(
            kind="visit", name="十次卡", price=Decimal("500.00"), total_entries=10
        ),
        is_sale_enabled=True,
        created_at=NOW,
        updated_at=NOW,
    )


def _package_view(product_id=9):
    return LessonPackageProductView(
        id=product_id,
        terms=LessonPackageProductTerms(
            name="私教 20 节", price=Decimal("4000.00"), lesson_credits=20, valid_days=180
        ),
        is_sale_enabled=True,
        created_at=NOW,
        updated_at=NOW,
    )


def _duration_terms():
    return DurationGymCardProductTerms(
        kind="duration", name="年卡", price=Decimal("1999.00"),
        valid_days=365, start_policy="immediate",
    )


def _visit_terms():
    return VisitGymCardProductTerms(
        kind="visit", name="十次卡", price=Decimal("500.00"), total_entries=10
    )


def _package_terms():
    return LessonPackageProductTerms(
        name="私教 20 节", price=Decimal("4000.00"), lesson_credits=20, valid_days=180
    )


def _gift_rule_view(rule_id=11):
    return LessonPackageGiftRuleView(
        id=rule_id,
        trigger_product_id=9,
        reward_gym_card_product_id=7,
        reward_quantity=1,
        activation_policy="immediate",
        version=1,
        is_active=True,
        created_at=NOW,
        updated_at=NOW,
    )


def _gift_rule_input():
    return LessonPackageGiftRuleInput(
        trigger_product_id=9,
        reward_gym_card_product_id=7,
        reward_quantity=1,
        activation_policy="immediate",
    )


def _gift_rule_revision_input():
    return GiftRuleRevisionInput(
        reward_gym_card_product_id=7,
        reward_quantity=2,
        activation_policy="immediate",
    )


class _FakeSession:
    def __init__(self):
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.closed = True
        return False


class _FakeTransaction:
    def __init__(self, session, events, *, record_id=None, fail_commit=False):
        self._session = session
        self._events = events
        self.record_id = record_id
        self._fail_commit = fail_commit
        self.entered = False
        self.exited_with = None

    def __enter__(self):
        self.entered = True
        return self._session

    def __exit__(self, exc_type, exc, tb):
        self.exited_with = exc_type
        # 与日志写入共用同一事件序列：干净退出记 commit，异常路径（回滚）不记，
        # 供断言成功日志晚于事务提交。
        if exc_type is None and self._fail_commit:
            # 与真实事务一致：提交结果未知时带上用例层传入的记录编号。
            raise OutcomeUnknownError("事务提交结果未知", record_id=self.record_id)
        if exc_type is None:
            self._events.append("commit")
        return False


class _FakeService:
    """服务替身：记录每次调用；预设错误时抛出，否则返回预设结果。"""

    def __init__(self, *, result=None, error=None):
        self._result = result
        self._error = error
        self.calls = []

    def _handle(self, call):
        self.calls.append(call)
        if self._error is not None:
            raise self._error
        return self._result

    def _page(self):
        return Page(items=[], total=0, page=1, page_size=10)


class _FakeCardService(_FakeService):
    def create_gym_card_product(self, session, actor, terms):
        return self._handle(("create_gym_card_product", terms))

    def update_gym_card_product(self, session, actor, product_id, terms):
        return self._handle(("update_gym_card_product", product_id, terms))

    def get_gym_card_product(self, session, actor, product_id):
        return self._handle(("get_gym_card_product", product_id))

    def list_gym_card_products(self, session, actor, query):
        self.calls.append(("list_gym_card_products", query))
        if self._error is not None:
            raise self._error
        return self._page()

    def set_gym_card_product_sale_enabled(self, session, actor, product_id, enabled):
        return self._handle(("set_gym_card_product_sale_enabled", product_id, enabled))

    def set_gym_card_product_gift_enabled(self, session, actor, product_id, enabled):
        return self._handle(("set_gym_card_product_gift_enabled", product_id, enabled))


class _FakePackageService(_FakeService):
    def create_lesson_package_product(self, session, actor, terms):
        return self._handle(("create_lesson_package_product", terms))

    def update_lesson_package_product(self, session, actor, product_id, terms):
        return self._handle(("update_lesson_package_product", product_id, terms))

    def get_lesson_package_product(self, session, actor, product_id):
        return self._handle(("get_lesson_package_product", product_id))

    def list_lesson_package_products(self, session, actor, query):
        self.calls.append(("list_lesson_package_products", query))
        if self._error is not None:
            raise self._error
        return self._page()

    def set_lesson_package_product_sale_enabled(self, session, actor, product_id, enabled):
        return self._handle(("set_lesson_package_product_sale_enabled", product_id, enabled))

    def get_gift_rule(self, session, actor, rule_id):
        return self._handle(("get_gift_rule", rule_id))

    def list_gift_rules(self, session, actor, query):
        self.calls.append(("list_gift_rules", query))
        if self._error is not None:
            raise self._error
        return self._page()

    def create_gift_rule(self, session, actor, data):
        return self._handle(("create_gift_rule", data))

    def replace_gift_rule(self, session, actor, rule_id, data):
        return self._handle(("replace_gift_rule", rule_id, data))

    def set_gift_rule_active(self, session, actor, rule_id, active):
        return self._handle(("set_gift_rule_active", rule_id, active))


class ProductLogicTestBase(unittest.TestCase):
    def setUp(self):
        self.session = _FakeSession()
        self.opened: list[_FakeSession] = []
        self.transactions: list[_FakeTransaction] = []
        self.events: list[str] = []
        self.logged: list[dict] = []
        self.log_event_error: Exception | None = None

        def transaction_factory(session, *, request_id=None, record_id=None):
            tx = _FakeTransaction(
                session, self.events, record_id=record_id, fail_commit=self._fail_commit
            )
            self.transactions.append(tx)
            return tx

        def log_event(*args, **kwargs):
            self.logged.append({"args": args, "kwargs": kwargs})
            self.events.append("log")
            if self.log_event_error is not None:
                raise self.log_event_error
            return True

        self._fail_commit = False
        self.report = None
        # 用例层经共享 log_success 记日志：log_event 与 report_log_failure 替身
        # 打在 src.logging.events 上，真实 log_success 的成功与失败路径都被覆盖。
        report_patch = patch.object(logging_events, "report_log_failure")
        self.report = report_patch.start()
        self.addCleanup(report_patch.stop)
        self._patches = [
            patch.object(product_logic_module, "transaction", transaction_factory),
            patch.object(logging_events, "log_event", log_event),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def _logic(self, card_service=None, package_service=None):
        def session_factory():
            self.opened.append(self.session)
            return self.session

        return ProductLogic(
            session_factory,
            card_service or _FakeCardService(),
            package_service or _FakePackageService(),
        )

    def assert_success_log(self, operation, result_id):
        """提交成功后恰有一条 INFO 成功日志，带操作者与结果编号，且晚于事务提交。

        事务替身与日志替身向同一事件序列分别追加 "commit" 与 "log"，
        据此断言日志写在事务提交之后；产品操作没有请求编号：log_event 不带 request_id 字段。
        """
        self.assertEqual(len(self.logged), 1)
        entry = self.logged[0]
        self.assertEqual(entry["args"], (logging.INFO,))
        kwargs = entry["kwargs"]
        self.assertEqual(kwargs["operation"], operation.value)
        self.assertEqual(kwargs["outcome"], Outcome.SUCCESS.value)
        self.assertEqual(kwargs["actor_id"], 10)
        self.assertNotIn("request_id", kwargs)
        self.assertEqual(kwargs["result_id"], result_id)
        self.assertEqual(self.events, ["commit", "log"])


class CardWriteLoggingTest(ProductLogicTestBase):
    def test_create_logs_product_create_after_commit(self):
        result = self._logic(_FakeCardService(result=_duration_view())).create_gym_card_product(
            _actor(), _duration_terms()
        )

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.transactions), 1)
        self.assertTrue(self.transactions[0].entered)
        self.assertIsNone(self.transactions[0].exited_with)
        self.assertTrue(self.session.closed)
        self.assert_success_log(Operation.PRODUCT_CREATE, 7)

    def test_update_logs_product_update_after_commit(self):
        result = self._logic(_FakeCardService(result=_duration_view())).update_gym_card_product(
            _actor(), 7, _duration_terms()
        )

        self.assertEqual(result.id, 7)
        self.assert_success_log(Operation.PRODUCT_UPDATE, 7)
        self.assertEqual(self.transactions[0].exited_with, None)

    def test_set_sale_enabled_logs_both_directions(self):
        for enabled, expected in (
            (True, Operation.PRODUCT_SALE_ACTIVATE),
            (False, Operation.PRODUCT_SALE_DEACTIVATE),
        ):
            with self.subTest(enabled=enabled):
                self.setUp()
                result = self._logic(_FakeCardService(result=_duration_view())).set_gym_card_product_sale_enabled(
                    _actor(), 7, enabled
                )

                self.assertEqual(result.id, 7)
                self.assert_success_log(expected, 7)

    def test_set_gift_enabled_logs_both_directions(self):
        for enabled, expected in (
            (True, Operation.PRODUCT_GIFT_ACTIVATE),
            (False, Operation.PRODUCT_GIFT_DEACTIVATE),
        ):
            with self.subTest(enabled=enabled):
                self.setUp()
                result = self._logic(_FakeCardService(result=_duration_view())).set_gym_card_product_gift_enabled(
                    _actor(), 7, enabled
                )

                self.assertEqual(result.id, 7)
                self.assert_success_log(expected, 7)

    def test_success_log_written_after_transaction_commit(self):
        """成功日志写在事务提交之后：先 commit 后 log（卡产品创建、修改与销售启停）。"""
        self._logic(_FakeCardService(result=_duration_view())).create_gym_card_product(
            _actor(), _duration_terms()
        )
        self.assert_success_log(Operation.PRODUCT_CREATE, 7)

        self.setUp()
        self._logic(_FakeCardService(result=_duration_view())).update_gym_card_product(
            _actor(), 7, _duration_terms()
        )
        self.assert_success_log(Operation.PRODUCT_UPDATE, 7)

        for enabled, expected in (
            (True, Operation.PRODUCT_SALE_ACTIVATE),
            (False, Operation.PRODUCT_SALE_DEACTIVATE),
        ):
            with self.subTest(enabled=enabled):
                self.setUp()
                self._logic(_FakeCardService(result=_duration_view())).set_gym_card_product_sale_enabled(
                    _actor(), 7, enabled
                )
                self.assert_success_log(expected, 7)


class PackageWriteLoggingTest(ProductLogicTestBase):
    def test_create_logs_product_create_after_commit(self):
        result = self._logic(package_service=_FakePackageService(result=_package_view())).create_lesson_package_product(
            _actor(), _package_terms()
        )

        self.assertEqual(result.id, 9)
        self.assertEqual(len(self.transactions), 1)
        self.assert_success_log(Operation.PRODUCT_CREATE, 9)

    def test_update_logs_product_update_after_commit(self):
        result = self._logic(package_service=_FakePackageService(result=_package_view())).update_lesson_package_product(
            _actor(), 9, _package_terms()
        )

        self.assertEqual(result.id, 9)
        self.assert_success_log(Operation.PRODUCT_UPDATE, 9)

    def test_set_sale_enabled_logs_both_directions(self):
        for enabled, expected in (
            (True, Operation.PRODUCT_SALE_ACTIVATE),
            (False, Operation.PRODUCT_SALE_DEACTIVATE),
        ):
            with self.subTest(enabled=enabled):
                self.setUp()
                result = self._logic(
                    package_service=_FakePackageService(result=_package_view())
                ).set_lesson_package_product_sale_enabled(_actor(), 9, enabled)

                self.assertEqual(result.id, 9)
                self.assert_success_log(expected, 9)


class GiftRuleWriteLoggingTest(ProductLogicTestBase):
    """赠卡规则三个写入口（创建、替换、启停）提交成功后记日志，日志晚于事务提交。"""

    def test_create_logs_gift_rule_create_after_commit(self):
        result = self._logic(package_service=_FakePackageService(result=_gift_rule_view())).create_gift_rule(
            _actor(), _gift_rule_input()
        )

        self.assertEqual(result.id, 11)
        self.assertEqual(len(self.transactions), 1)
        self.assertTrue(self.transactions[0].entered)
        self.assertIsNone(self.transactions[0].exited_with)
        self.assertTrue(self.session.closed)
        self.assert_success_log(Operation.GIFT_RULE_CREATE, 11)

    def test_replace_logs_gift_rule_replace_after_commit(self):
        result = self._logic(package_service=_FakePackageService(result=_gift_rule_view())).replace_gift_rule(
            _actor(), 11, _gift_rule_revision_input()
        )

        self.assertEqual(result.id, 11)
        self.assert_success_log(Operation.GIFT_RULE_REPLACE, 11)
        self.assertIsNone(self.transactions[0].exited_with)

    def test_set_active_logs_both_directions(self):
        for active, expected in (
            (True, Operation.GIFT_RULE_ACTIVATE),
            (False, Operation.GIFT_RULE_DEACTIVATE),
        ):
            with self.subTest(active=active):
                self.setUp()
                result = self._logic(
                    package_service=_FakePackageService(result=_gift_rule_view())
                ).set_gift_rule_active(_actor(), 11, active)

                self.assertEqual(result.id, 11)
                self.assert_success_log(expected, 11)


class ReadPathTest(ProductLogicTestBase):
    """详情与列表只读入口不记日志，与会员用例层一致。"""

    def test_reads_do_not_log(self):
        query = NamedQuery(paging=PageRequest())
        logic = self._logic(
            _FakeCardService(result=_duration_view()),
            _FakePackageService(result=_package_view()),
        )

        self.assertEqual(logic.get_gym_card_product(_actor(), 7).id, 7)
        self.assertEqual(logic.list_gym_card_products(_actor(), query).page, 1)
        self.assertEqual(logic.get_lesson_package_product(_actor(), 9).id, 9)
        self.assertEqual(logic.list_lesson_package_products(_actor(), query).page, 1)

        self.assertEqual(self.logged, [])

    def test_gift_rule_reads_do_not_log(self):
        logic = self._logic(package_service=_FakePackageService(result=_gift_rule_view()))

        self.assertEqual(logic.get_gift_rule(_actor(), 11).id, 11)
        self.assertEqual(logic.list_gift_rules(_actor(), LessonPackageGiftRuleQuery()).page, 1)

        self.assertEqual(self.logged, [])


class ErrorPathTest(ProductLogicTestBase):
    def test_business_error_propagates_without_logging(self):
        service = _FakeCardService(error=InvalidInputError("产品价格格式不合法"))
        with self.assertRaises(InvalidInputError):
            self._logic(service).create_gym_card_product(_actor(), _duration_terms())

        self.assertEqual(self.transactions[0].exited_with, InvalidInputError)
        self.assertTrue(self.session.closed)
        self.assertEqual(self.logged, [])
        # 异常路径按回滚处理，事件序列不记 commit，也不记任何日志。
        self.assertEqual(self.events, [])

    def test_sqlalchemy_error_maps_to_storage_error_without_logging(self):
        for call, args in (
            ("create_gym_card_product", (_duration_terms(),)),
            ("update_gym_card_product", (7, _duration_terms())),
            ("set_gym_card_product_sale_enabled", (7, True)),
            ("set_gym_card_product_gift_enabled", (7, False)),
        ):
            with self.subTest(entry=call):
                self.setUp()
                service = _FakeCardService(error=SQLAlchemyError("boom"))
                with self.assertRaises(StorageError):
                    getattr(self._logic(service), call)(_actor(), *args)

                self.assertTrue(self.session.closed)
                self.assertEqual(self.logged, [])

    def test_package_sqlalchemy_error_maps_to_storage_error_without_logging(self):
        service = _FakePackageService(error=SQLAlchemyError("boom"))
        with self.assertRaises(StorageError):
            self._logic(package_service=service).set_lesson_package_product_sale_enabled(
                _actor(), 9, False
            )

        self.assertEqual(self.logged, [])


class UnknownCommitTest(ProductLogicTestBase):
    """合同 6.2：提交结果未知时异常带记录编号，供界面按编号核实。"""

    def _writes(self):
        """既有产品的五个写入口及其产品编号。"""
        return (
            ("card", "update_gym_card_product", (7, _duration_terms()), 7),
            ("card", "set_gym_card_product_sale_enabled", (7, False), 7),
            ("card", "set_gym_card_product_gift_enabled", (7, False), 7),
            ("package", "update_lesson_package_product", (9, _package_terms()), 9),
            ("package", "set_lesson_package_product_sale_enabled", (9, False), 9),
        )

    def test_existing_product_writes_carry_record_id(self):
        for kind, call, args, product_id in self._writes():
            with self.subTest(entry=call):
                self.setUp()
                self._fail_commit = True
                view = _duration_view() if kind == "card" else _package_view()
                service = _FakeCardService(result=view) if kind == "card" else _FakePackageService(result=view)
                with self.assertRaises(OutcomeUnknownError) as ctx:
                    getattr(self._logic(**{f"{kind}_service": service}), call)(_actor(), *args)

                self.assertEqual(ctx.exception.record_id, product_id)
                self.assertIsNone(ctx.exception.request_id)
                self.assertTrue(self.session.closed)
                self.assertEqual(self.logged, [])
                self.assertEqual(self.events, [])

    def test_creates_carry_new_product_id(self):
        """创建入口的编号在服务返回后才有：提交未知时回填服务返回的新编号。"""
        for kind, call, args, view, product_id in (
            ("card", "create_gym_card_product", (_duration_terms(),), _duration_view(), 7),
            ("package", "create_lesson_package_product", (_package_terms(),), _package_view(), 9),
        ):
            with self.subTest(entry=call):
                self.setUp()
                self._fail_commit = True
                service = _FakeCardService(result=view) if kind == "card" else _FakePackageService(result=view)
                with self.assertRaises(OutcomeUnknownError) as ctx:
                    getattr(self._logic(**{f"{kind}_service": service}), call)(_actor(), *args)

                self.assertEqual(ctx.exception.record_id, product_id)
                self.assertIsNone(ctx.exception.request_id)
                self.assertTrue(self.session.closed)
                self.assertEqual(self.logged, [])
                self.assertEqual(self.events, [])

    def test_gift_rule_writes_carry_record_id(self):
        """赠卡规则三个写入口提交结果未知时带上规则编号供核实：
        启停把目标编号传给事务，创建与替换回填服务返回的新规则编号。"""
        for call, args, view, rule_id, transaction_record_id in (
            ("set_gift_rule_active", (11, False), _gift_rule_view(), 11, 11),
            ("create_gift_rule", (_gift_rule_input(),), _gift_rule_view(rule_id=21), 21, None),
            ("replace_gift_rule", (11, _gift_rule_revision_input()), _gift_rule_view(rule_id=21), 21, None),
        ):
            with self.subTest(entry=call):
                self.setUp()
                self._fail_commit = True
                service = _FakePackageService(result=view)
                with self.assertRaises(OutcomeUnknownError) as ctx:
                    getattr(self._logic(package_service=service), call)(_actor(), *args)

                self.assertEqual(ctx.exception.record_id, rule_id)
                self.assertIsNone(ctx.exception.request_id)
                # 启停入口的目标编号在开事务时已知，直接传给事务；
                # 创建与替换的新编号在服务返回后才知道，只能回填到异常。
                self.assertEqual(self.transactions[0].record_id, transaction_record_id)
                self.assertTrue(self.session.closed)
                self.assertEqual(self.logged, [])
                self.assertEqual(self.events, [])

    def test_reads_do_not_carry_record_id(self):
        """只读入口提交结果未知时没有记录可核实，编号保持为空。"""
        self._fail_commit = True
        with self.assertRaises(OutcomeUnknownError) as ctx:
            self._logic(_FakeCardService(result=_duration_view())).get_gym_card_product(_actor(), 7)

        self.assertIsNone(ctx.exception.record_id)
        self.assertEqual(self.transactions[0].record_id, None)


class LogFailureTest(ProductLogicTestBase):
    def test_write_still_returns_view_when_log_raises(self):
        self.log_event_error = RuntimeError("disk full")
        result = self._logic(_FakeCardService(result=_duration_view())).create_gym_card_product(
            _actor(), _duration_terms()
        )

        # 合同 11.1：日志失败不改变业务结果；异常经 report_log_failure 上报固定提示。
        self.assertEqual(result.id, 7)
        self.report.assert_called_once_with(Operation.PRODUCT_CREATE.value, self.log_event_error)

    def test_toggle_still_returns_view_when_log_raises(self):
        self.log_event_error = RuntimeError("disk full")
        result = self._logic(_FakeCardService(result=_duration_view())).set_gym_card_product_sale_enabled(
            _actor(), 7, False
        )

        self.assertEqual(result.id, 7)
        self.report.assert_called_once_with(Operation.PRODUCT_SALE_DEACTIVATE.value, self.log_event_error)


if __name__ == "__main__":
    unittest.main(verbosity=2)
