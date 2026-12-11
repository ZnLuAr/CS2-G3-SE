"""SalesLogic 单元测试：事务边界、并发重试、提交未知、错误映射与提交后日志。

会话工厂、事务上下文和日志函数都用替身，不连接数据库；
真实回滚与并发由 MySQL 集成用例验证。
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

import src.logic.sales_logic as sales_logic_module
from src.errors import OutcomeUnknownError, StorageError
from src.errors.business import InvalidInputError, PermissionDenied
from src.logging import Operation, Outcome
from src.models.contracts import (
    Actor,
    GymCardSaleInput,
    GymCardSaleResultView,
    LessonPackageSaleInput,
    LessonPackageSaleResultView,
    PaymentView,
    SaleOrderView,
    SaleItemView,
)
from src.logic.sales_logic import SalesLogic

REQUEST_ID = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"
NOW = datetime(2026, 12, 8, 3, 0, 0, tzinfo=timezone.utc)
# 大写、无短横线、非 UUID、空串、非字符串：格式校验在开启会话前拒绝（合同 4.2）。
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


def _gym_card_view(order_id=900):
    return GymCardSaleResultView(
        order=SaleOrderView(
            id=order_id, member_id=7, kind="gym_card",
            total_amount=Decimal("1999.00"), sold_at=NOW, operator_id=10,
        ),
        item=SaleItemView(
            id=500, sale_order_id=order_id, kind="gym_card", product_id=1,
            product_name="年卡", quantity=1,
            unit_price=Decimal("1999.00"), line_amount=Decimal("1999.00"),
        ),
        payment=PaymentView(
            id=600, sale_order_id=order_id, member_id=7, member_name="张三",
            amount=Decimal("1999.00"), method="cash", paid_at=NOW, operator_id=10,
            operator_name="前台一号",
        ),
        card=None,
    )


def _lesson_package_view(order_id=901):
    return LessonPackageSaleResultView(
        order=SaleOrderView(
            id=order_id, member_id=7, kind="lesson_package",
            total_amount=Decimal("3000.00"), sold_at=NOW, operator_id=10,
        ),
        item=SaleItemView(
            id=501, sale_order_id=order_id, kind="lesson_package", product_id=4,
            product_name="私教课包", quantity=1,
            unit_price=Decimal("3000.00"), line_amount=Decimal("3000.00"),
        ),
        payment=PaymentView(
            id=601, sale_order_id=order_id, member_id=7, member_name="张三",
            amount=Decimal("3000.00"), method="card", paid_at=NOW, operator_id=10,
            operator_name="前台一号",
        ),
        package=None, gift_grants=(), gifted_cards=(),
    )


def _duplicate_key_error():
    """构造带 MySQL 1062 错误码的 IntegrityError 替身。"""
    exc = IntegrityError("stmt", {}, Exception(1062, "Duplicate entry"))
    return exc


def _deadlock_error(code=1213):
    """构造带指定 MySQL 错误码的 OperationalError 替身（1213 死锁、1205 锁等待超时）。"""
    messages = {1213: "Deadlock found when trying to get lock", 1205: "Lock wait timeout exceeded"}
    return OperationalError("stmt", {}, Exception(code, messages.get(code, "error")))


def _wrapped_db_error(code=1213):
    """构造仓储层包装后的存储错误：StorageError 的原因链上是 OperationalError。

    仓储把 SQLAlchemyError 包成 StorageError("…") from exc，这里照
    PaymentRepository.create 的写法给出收款失败的说明。
    """
    exc = StorageError("保存收款记录失败")
    exc.__cause__ = _deadlock_error(code)
    return exc


class _FakeSession:
    def __init__(self):
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.closed = True
        return False


class _FakeTransaction:
    def __init__(self, session, *, request_id=None, record_id=None, fail_commit=False,
                 commit_error=None):
        self._session = session
        self.request_id = request_id
        self.record_id = record_id
        self._fail_commit = fail_commit
        self._commit_error = commit_error
        self.entered = False
        self.exited_with = None

    def __enter__(self):
        self.entered = True
        return self._session

    def __exit__(self, exc_type, exc, tb):
        self.exited_with = exc_type
        if exc_type is None and self._fail_commit:
            # 与事务上下文一致：提交异常挂在原因链上，对外只抛提交结果未知。
            raise OutcomeUnknownError(
                "事务提交结果未知", request_id=self.request_id, record_id=self.record_id
            ) from self._commit_error
        return False


class _FakeService:
    """服务替身：按预设的返回序列或异常序列响应；记录每次调用与会话。"""

    def __init__(self, *, results=None, errors=None):
        self._results = list(results or [])
        self._errors = list(errors or [])
        self.calls = []
        self.sessions = []

    def sell_gym_card(self, session, actor, data, request_id):
        return self._handle(("sell_gym_card", request_id), session)

    def sell_lesson_package(self, session, actor, data, request_id):
        return self._handle(("sell_lesson_package", request_id), session)

    def get_sale_order(self, session, actor, sale_order_id):
        return self._handle(("get_sale_order", sale_order_id), session)

    def list_sale_orders(self, session, actor, query):
        return self._handle(("list_sale_orders", query), session)

    def get_gym_card_sale_by_request(self, session, actor, request_id):
        return self._handle(("get_gym_card_sale_by_request", request_id), session)

    def get_lesson_package_sale_by_request(self, session, actor, request_id):
        return self._handle(("get_lesson_package_sale_by_request", request_id), session)

    def _handle(self, call, session):
        self.calls.append(call)
        self.sessions.append(session)
        if self._errors:
            error = self._errors.pop(0)
            raise error
        return self._results.pop(0)


class SalesLogicTestBase(unittest.TestCase):
    def setUp(self):
        self.session = _FakeSession()
        self.opened: list[_FakeSession] = []
        self.transactions: list[_FakeTransaction] = []
        self.logged: list[dict] = []
        self.log_event_error: Exception | None = None
        self._fail_commit = False
        self._commit_error: Exception | None = None

        def transaction_factory(session, *, request_id=None, record_id=None):
            tx = _FakeTransaction(
                session, request_id=request_id, record_id=record_id,
                fail_commit=self._fail_commit, commit_error=self._commit_error,
            )
            self.transactions.append(tx)
            return tx

        def log_event(*args, **kwargs):
            self.logged.append({"args": args, "kwargs": kwargs})
            if self.log_event_error is not None:
                raise self.log_event_error

        self._patches = [
            patch.object(sales_logic_module, "transaction", transaction_factory),
            patch.object(sales_logic_module, "log_event", log_event),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def _logic(self, service):
        def session_factory():
            session = _FakeSession()
            self.opened.append(session)
            return session

        return SalesLogic(session_factory, service)


class SellGymCardLogicTest(SalesLogicTestBase):
    def test_commits_in_one_transaction_and_logs_after_success(self):
        view = _gym_card_view()
        service = _FakeService(results=[view])
        result = self._logic(service).sell_gym_card(
            _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
            REQUEST_ID,
        )

        self.assertIs(result, view)
        self.assertEqual(len(self.transactions), 1)
        self.assertTrue(self.transactions[0].entered)
        # 规范化后的请求编号同时传给事务（提交未知时核实）和服务（幂等键）。
        self.assertEqual(self.transactions[0].request_id, REQUEST_ID)
        self.assertEqual(service.calls[0][1], REQUEST_ID)
        kwargs = self.logged[0]["kwargs"]
        self.assertEqual(kwargs["operation"], Operation.PRODUCT_SELL.value)
        self.assertEqual(kwargs["outcome"], Outcome.SUCCESS.value)
        self.assertEqual(kwargs["actor_id"], 10)
        self.assertEqual(kwargs["request_id"], REQUEST_ID)
        self.assertEqual(kwargs["result_id"], 900)

    def test_rejects_malformed_request_id_before_opening_session(self):
        """合同 4.2：request_id 的格式校验在进入事务前完成，非法编号不开会话。"""
        service = _FakeService(results=[_gym_card_view()])
        for bad in MALFORMED_REQUEST_IDS:
            with self.subTest(request_id=bad), self.assertRaises(InvalidInputError):
                self._logic(service).sell_gym_card(
                    _actor(),
                    GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
                    bad,
                )

        self.assertEqual(self.opened, [])
        self.assertEqual(self.transactions, [])
        self.assertEqual(service.calls, [])
        self.assertEqual(self.logged, [])

    def test_duplicate_key_retries_in_new_session(self):
        """合同 12.7.3：1062 冲突换新事务重试一次，第二次经预查或锁定复核回放。"""
        view = _gym_card_view()
        service = _FakeService(results=[view], errors=[_duplicate_key_error()])
        result = self._logic(service).sell_gym_card(
            _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
            REQUEST_ID,
        )

        self.assertIs(result, view)
        # 两次调用在两个不同会话（事务）里进行。
        self.assertEqual(len(service.calls), 2)
        self.assertIsNot(service.sessions[0], service.sessions[1])
        self.assertEqual(len(self.opened), 2)
        self.assertEqual(self.logged[0]["kwargs"]["result_id"], 900)

    def test_second_duplicate_key_becomes_storage_error(self):
        service = _FakeService(errors=[_duplicate_key_error(), _duplicate_key_error()])
        with self.assertRaises(StorageError):
            self._logic(service).sell_gym_card(
                _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
                REQUEST_ID,
            )
        self.assertEqual(self.logged, [])

    def test_other_integrity_error_becomes_storage_error(self):
        other = IntegrityError("stmt", {}, Exception(1452, "Foreign key fails"))
        service = _FakeService(errors=[other])
        with self.assertRaises(StorageError):
            self._logic(service).sell_gym_card(
                _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
                REQUEST_ID,
            )
        self.assertEqual(len(service.calls), 1)
        self.assertEqual(self.logged, [])

    def test_sqlalchemy_error_maps_to_storage_error(self):
        service = _FakeService(errors=[SQLAlchemyError("boom")])
        with self.assertRaises(StorageError):
            self._logic(service).sell_gym_card(
                _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
                REQUEST_ID,
            )
        self.assertEqual(self.logged, [])

    def test_business_error_propagates_without_logging(self):
        service = _FakeService(errors=[PermissionDenied("当前角色无权办理销售")])
        with self.assertRaises(PermissionDenied):
            self._logic(service).sell_gym_card(
                _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
                REQUEST_ID,
            )
        self.assertEqual(self.logged, [])

    def test_outcome_unknown_carries_request_and_record_id(self):
        self._fail_commit = True
        service = _FakeService(results=[_gym_card_view(order_id=900)])
        with self.assertRaises(OutcomeUnknownError) as ctx:
            self._logic(service).sell_gym_card(
                _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
                REQUEST_ID,
            )

        # 合同 12.7.4：提交未知时带请求编号与订单编号，不记成功日志。
        self.assertEqual(ctx.exception.request_id, REQUEST_ID)
        self.assertEqual(ctx.exception.record_id, 900)
        self.assertEqual(self.logged, [])

    def test_no_success_log_when_log_event_fails(self):
        self.log_event_error = RuntimeError("disk full")
        with patch.object(sales_logic_module, "report_log_failure") as report:
            result = self._logic(_FakeService(results=[_gym_card_view()])).sell_gym_card(
                _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
                REQUEST_ID,
            )

        # 合同 11.1：日志失败不回滚已提交的业务，业务结果照常返回。
        self.assertEqual(result.order.id, 900)
        self.assertEqual(report.call_count, 1)

    def test_deadlock_retries_once_in_new_session_and_succeeds(self):
        """1213 死锁事务已被数据库整体回滚，用同一编号的新事务重试一次。"""
        view = _gym_card_view()
        service = _FakeService(results=[view], errors=[_deadlock_error()])
        result = self._logic(service).sell_gym_card(
            _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
            REQUEST_ID,
        )

        self.assertIs(result, view)
        self.assertEqual(len(service.calls), 2)
        self.assertIsNot(service.sessions[0], service.sessions[1])
        self.assertEqual(len(self.opened), 2)
        # 重试成功后只记一条成功日志，请求编号不变。
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.logged[0]["kwargs"]["request_id"], REQUEST_ID)
        self.assertEqual(self.logged[0]["kwargs"]["result_id"], 900)

    def test_second_deadlock_becomes_storage_error(self):
        service = _FakeService(errors=[_deadlock_error(), _deadlock_error()])
        with self.assertRaises(StorageError) as ctx:
            self._logic(service).sell_gym_card(
                _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
                REQUEST_ID,
            )
        self.assertEqual(ctx.exception.message, "保存销售订单失败")
        self.assertEqual(len(service.calls), 2)
        self.assertEqual(self.logged, [])

    def test_lock_wait_timeout_does_not_retry(self):
        """非 1213 的 OperationalError（1205 锁等待超时）不重试，直接转存储错误。"""
        service = _FakeService(errors=[_deadlock_error(code=1205)])
        with self.assertRaises(StorageError):
            self._logic(service).sell_gym_card(
                _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
                REQUEST_ID,
            )
        self.assertEqual(len(service.calls), 1)
        self.assertEqual(self.logged, [])

    def test_wrapped_deadlock_retries_once_in_new_session_and_succeeds(self):
        """仓储包成 StorageError 的 1213 沿原因链识别，同样换新会话重试一次。"""
        view = _gym_card_view()
        service = _FakeService(results=[view], errors=[_wrapped_db_error()])
        result = self._logic(service).sell_gym_card(
            _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
            REQUEST_ID,
        )

        self.assertIs(result, view)
        self.assertEqual(len(service.calls), 2)
        self.assertIsNot(service.sessions[0], service.sessions[1])
        self.assertEqual(len(self.opened), 2)
        # 重试沿用同一请求编号；成功后只记一条成功日志。
        self.assertEqual(
            [call[1] for call in service.calls], [REQUEST_ID, REQUEST_ID],
        )
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.logged[0]["kwargs"]["result_id"], 900)

    def test_second_wrapped_deadlock_raises_storage_error_as_is(self):
        """包装后的 1213 连续两次只重试一次，第二次原样抛出仓储给的存储错误。"""
        service = _FakeService(errors=[_wrapped_db_error(), _wrapped_db_error()])
        with self.assertRaises(StorageError) as ctx:
            self._logic(service).sell_gym_card(
                _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
                REQUEST_ID,
            )

        self.assertEqual(ctx.exception.message, "保存收款记录失败")
        self.assertEqual(len(service.calls), 2)
        self.assertEqual(self.logged, [])

    def test_wrapped_lock_wait_timeout_does_not_retry(self):
        """包装后的 1205 不是死锁：不重试，仓储给的存储错误原样抛出。"""
        service = _FakeService(errors=[_wrapped_db_error(code=1205)])
        with self.assertRaises(StorageError) as ctx:
            self._logic(service).sell_gym_card(
                _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
                REQUEST_ID,
            )

        self.assertEqual(ctx.exception.message, "保存收款记录失败")
        self.assertEqual(len(service.calls), 1)
        self.assertEqual(len(self.opened), 1)
        self.assertEqual(self.logged, [])

    def test_outcome_unknown_with_deadlock_cause_is_not_retried(self):
        """提交结果未知即使原因链上是 1213 也不重试：提交可能已经成功。"""
        self._fail_commit = True
        self._commit_error = _deadlock_error()
        service = _FakeService(results=[_gym_card_view(order_id=900)])
        with self.assertRaises(OutcomeUnknownError) as ctx:
            self._logic(service).sell_gym_card(
                _actor(), GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
                REQUEST_ID,
            )

        # 订单编号照常附在错误上供核实；会话工厂只调用一次，没有开新事务重试。
        self.assertEqual(ctx.exception.record_id, 900)
        self.assertEqual(ctx.exception.request_id, REQUEST_ID)
        self.assertEqual(len(self.opened), 1)
        self.assertEqual(len(service.calls), 1)
        self.assertEqual(self.logged, [])


class SellLessonPackageLogicTest(SalesLogicTestBase):
    def test_commits_in_one_transaction_and_logs_after_success(self):
        view = _lesson_package_view()
        service = _FakeService(results=[view])
        result = self._logic(service).sell_lesson_package(
            _actor(),
            LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
            REQUEST_ID,
        )

        self.assertIs(result, view)
        self.assertEqual(len(self.transactions), 1)
        kwargs = self.logged[0]["kwargs"]
        self.assertEqual(kwargs["operation"], Operation.PRODUCT_SELL.value)
        self.assertEqual(kwargs["request_id"], REQUEST_ID)
        self.assertEqual(kwargs["result_id"], 901)

    def test_duplicate_key_retries_in_new_session(self):
        view = _lesson_package_view()
        service = _FakeService(results=[view], errors=[_duplicate_key_error()])
        result = self._logic(service).sell_lesson_package(
            _actor(),
            LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
            REQUEST_ID,
        )

        self.assertIs(result, view)
        self.assertEqual(len(service.calls), 2)
        self.assertIsNot(service.sessions[0], service.sessions[1])

    def test_sqlalchemy_error_maps_to_storage_error(self):
        service = _FakeService(errors=[SQLAlchemyError("boom")])
        with self.assertRaises(StorageError):
            self._logic(service).sell_lesson_package(
                _actor(),
                LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
                REQUEST_ID,
            )
        self.assertEqual(self.logged, [])

    def test_outcome_unknown_carries_request_and_record_id(self):
        self._fail_commit = True
        service = _FakeService(results=[_lesson_package_view(order_id=901)])
        with self.assertRaises(OutcomeUnknownError) as ctx:
            self._logic(service).sell_lesson_package(
                _actor(),
                LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
                REQUEST_ID,
            )

        self.assertEqual(ctx.exception.request_id, REQUEST_ID)
        self.assertEqual(ctx.exception.record_id, 901)

    def test_deadlock_retries_once_in_new_session_and_succeeds(self):
        view = _lesson_package_view()
        service = _FakeService(results=[view], errors=[_deadlock_error()])
        result = self._logic(service).sell_lesson_package(
            _actor(),
            LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
            REQUEST_ID,
        )

        self.assertIs(result, view)
        self.assertEqual(len(service.calls), 2)
        self.assertIsNot(service.sessions[0], service.sessions[1])
        self.assertEqual(len(self.opened), 2)
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.logged[0]["kwargs"]["result_id"], 901)

    def test_second_deadlock_becomes_storage_error(self):
        service = _FakeService(errors=[_deadlock_error(), _deadlock_error()])
        with self.assertRaises(StorageError) as ctx:
            self._logic(service).sell_lesson_package(
                _actor(),
                LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
                REQUEST_ID,
            )
        self.assertEqual(ctx.exception.message, "保存销售订单失败")
        self.assertEqual(len(service.calls), 2)
        self.assertEqual(self.logged, [])

    def test_lock_wait_timeout_does_not_retry(self):
        service = _FakeService(errors=[_deadlock_error(code=1205)])
        with self.assertRaises(StorageError):
            self._logic(service).sell_lesson_package(
                _actor(),
                LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
                REQUEST_ID,
            )
        self.assertEqual(len(service.calls), 1)
        self.assertEqual(self.logged, [])

    def test_wrapped_deadlock_retries_once_in_new_session_and_succeeds(self):
        """仓储包成 StorageError 的 1213 沿原因链识别，同样换新会话重试一次。"""
        view = _lesson_package_view()
        service = _FakeService(results=[view], errors=[_wrapped_db_error()])
        result = self._logic(service).sell_lesson_package(
            _actor(),
            LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
            REQUEST_ID,
        )

        self.assertIs(result, view)
        self.assertEqual(len(service.calls), 2)
        self.assertIsNot(service.sessions[0], service.sessions[1])
        self.assertEqual(len(self.opened), 2)
        # 重试沿用同一请求编号；成功后只记一条成功日志。
        self.assertEqual(
            [call[1] for call in service.calls], [REQUEST_ID, REQUEST_ID],
        )
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.logged[0]["kwargs"]["result_id"], 901)

    def test_second_wrapped_deadlock_raises_storage_error_as_is(self):
        """包装后的 1213 连续两次只重试一次，第二次原样抛出仓储给的存储错误。"""
        service = _FakeService(errors=[_wrapped_db_error(), _wrapped_db_error()])
        with self.assertRaises(StorageError) as ctx:
            self._logic(service).sell_lesson_package(
                _actor(),
                LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
                REQUEST_ID,
            )

        self.assertEqual(ctx.exception.message, "保存收款记录失败")
        self.assertEqual(len(service.calls), 2)
        self.assertEqual(self.logged, [])

    def test_wrapped_lock_wait_timeout_does_not_retry(self):
        """包装后的 1205 不是死锁：不重试，仓储给的存储错误原样抛出。"""
        service = _FakeService(errors=[_wrapped_db_error(code=1205)])
        with self.assertRaises(StorageError) as ctx:
            self._logic(service).sell_lesson_package(
                _actor(),
                LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
                REQUEST_ID,
            )

        self.assertEqual(ctx.exception.message, "保存收款记录失败")
        self.assertEqual(len(service.calls), 1)
        self.assertEqual(len(self.opened), 1)
        self.assertEqual(self.logged, [])

    def test_outcome_unknown_with_deadlock_cause_is_not_retried(self):
        """提交结果未知即使原因链上是 1213 也不重试：提交可能已经成功。"""
        self._fail_commit = True
        self._commit_error = _deadlock_error()
        service = _FakeService(results=[_lesson_package_view(order_id=901)])
        with self.assertRaises(OutcomeUnknownError) as ctx:
            self._logic(service).sell_lesson_package(
                _actor(),
                LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
                REQUEST_ID,
            )

        # 订单编号照常附在错误上供核实；会话工厂只调用一次，没有开新事务重试。
        self.assertEqual(ctx.exception.record_id, 901)
        self.assertEqual(ctx.exception.request_id, REQUEST_ID)
        self.assertEqual(len(self.opened), 1)
        self.assertEqual(len(service.calls), 1)
        self.assertEqual(self.logged, [])


class ReadPathLogicTest(SalesLogicTestBase):
    def test_get_sale_order_uses_short_transaction(self):
        view = _gym_card_view()
        service = _FakeService(results=[view])
        result = self._logic(service).get_sale_order(_actor(), 900)

        self.assertIs(result, view)
        self.assertEqual(len(self.transactions), 1)
        self.assertTrue(self.opened[-1].closed)

    def test_list_sale_orders_uses_short_transaction(self):
        service = _FakeService(results=[_gym_card_view()])
        self._logic(service).list_sale_orders(_actor(), None)
        self.assertEqual(len(self.transactions), 1)

    def test_get_sale_order_maps_database_error(self):
        with self.assertRaises(StorageError):
            self._logic(_FakeService(errors=[SQLAlchemyError("boom")])).get_sale_order(_actor(), 900)

    def test_list_sale_orders_maps_database_error(self):
        with self.assertRaises(StorageError):
            self._logic(_FakeService(errors=[SQLAlchemyError("boom")])).list_sale_orders(_actor(), None)

    def test_query_entry_maps_sqlalchemy_error(self):
        """核实入口的数据库错误按核实语义映射，业务异常原样穿出。"""
        with self.assertRaises(StorageError):
            self._logic(_FakeService(errors=[SQLAlchemyError("boom")])).get_gym_card_sale_by_request(
                _actor(), REQUEST_ID,
            )
        with self.assertRaises(StorageError):
            self._logic(_FakeService(errors=[SQLAlchemyError("boom")])).get_lesson_package_sale_by_request(
                _actor(), REQUEST_ID,
            )

    def test_verify_entries_normalize_request_id_before_session(self):
        service = _FakeService(results=[_gym_card_view(), _lesson_package_view()])
        self._logic(service).get_gym_card_sale_by_request(_actor(), REQUEST_ID)
        self._logic(service).get_lesson_package_sale_by_request(_actor(), REQUEST_ID)
        self.assertEqual(service.calls[0][1], REQUEST_ID)
        self.assertEqual(service.calls[1][1], REQUEST_ID)

        for bad in MALFORMED_REQUEST_IDS:
            with self.subTest(request_id=bad), self.assertRaises(InvalidInputError):
                self._logic(service).get_gym_card_sale_by_request(_actor(), bad)
        self.assertEqual(len(self.transactions), 2)

    def test_read_entries_do_not_log_success(self):
        service = _FakeService(results=[_gym_card_view()])
        self._logic(service).get_sale_order(_actor(), 900)
        self.assertEqual(self.logged, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
