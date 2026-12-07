"""销售用例入口及会话、事务生命周期。

Logic 负责创建与关闭 Session、决定事务边界，并在提交成功后写操作日志。
权限与业务规则在 SalesService 内校验；本层不直接操作 SQL。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from src.db.connection import transaction
from src.db.support import is_duplicate_key
from src.errors import OutcomeUnknownError, StorageError
from src.logging import Operation, Outcome, log_event
from src.logging.events import report_log_failure
from src.services.sales_service import normalize_request_id

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from src.models.contracts import (
        Actor,
        GymCardSaleInput,
        GymCardSaleResultView,
        LessonPackageSaleInput,
        LessonPackageSaleResultView,
        Page,
        SaleOrderDetailView,
        SaleOrderQuery,
        SaleOrderView,
    )
    from src.services.sales_service import SalesService


class SalesLogic:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        sales_service: SalesService,
    ) -> None:
        self._session_factory = session_factory
        self._sales_service = sales_service

    def sell_gym_card(
        self, actor: Actor, data: GymCardSaleInput, request_id: str,
    ) -> GymCardSaleResultView:
        """提交一次售卡；并发同编号时回放已提交的胜者结果（合同 12.7.3）。

        请求编号的格式校验在开启会话前完成（合同 4.2）。同一 `request_id`
        的两个事务都查不到旧记录时，`operation_records` 的唯一约束是最终防线：
        后到者写操作记录时抛 `IntegrityError`（MySQL 1062），本次事务连同已写
        的销售行一起回滚。此时换一个新事务重试一次——新事务能读到胜者记录，
        服务据此回放结果；若操作者或内容摘要不一致则抛 `ConflictError`。
        其他完整性错误不重试，和其他数据库错误一样转成 `StorageError`。
        """
        canonical_request_id = normalize_request_id(request_id)
        try:
            result = self._sell_gym_card_once(actor, data, canonical_request_id)
        except IntegrityError as exc:
            # 同一 request_id 的唯一约束冲突交给新事务回放；其他完整性错误
            # 和其他数据库错误一样转成 StorageError。
            if not is_duplicate_key(exc):
                raise StorageError("保存销售订单失败") from exc
            try:
                result = self._sell_gym_card_once(actor, data, canonical_request_id)
            except IntegrityError as retry_exc:
                raise StorageError("同一请求编号并发提交，请按原编号核实结果") from retry_exc
        except SQLAlchemyError as exc:
            raise StorageError("保存销售订单失败") from exc
        _log_sale(Operation.PRODUCT_SELL, actor, canonical_request_id, result.order.id)
        return result

    def _sell_gym_card_once(
        self, actor: Actor, data: GymCardSaleInput, request_id: str,
    ) -> GymCardSaleResultView:
        """在一个新事务里尝试售卡；提交未知时附上订单编号供核实（合同 12.7.4）。"""
        result = None
        try:
            with self._session_factory() as session:
                try:
                    with transaction(session, request_id=request_id):
                        result = self._sales_service.sell_gym_card(
                            session, actor, data, request_id,
                        )
                except OutcomeUnknownError as exc:
                    # commit 阶段异常时服务调用已完成，把订单编号挂进错误供核实。
                    if result is not None:
                        exc.record_id = result.order.id
                    raise
        except IntegrityError as exc:
            if is_duplicate_key(exc):
                raise
            raise StorageError("保存销售订单失败") from exc
        except SQLAlchemyError as exc:
            raise StorageError("保存销售订单失败") from exc
        return result

    def sell_lesson_package(
        self, actor: Actor, data: LessonPackageSaleInput, request_id: str,
    ) -> LessonPackageSaleResultView:
        """提交一次售课包；幂等口径与售卡相同（合同 12.7.3）。"""
        canonical_request_id = normalize_request_id(request_id)
        try:
            result = self._sell_lesson_package_once(actor, data, canonical_request_id)
        except IntegrityError as exc:
            if not is_duplicate_key(exc):
                raise StorageError("保存销售订单失败") from exc
            try:
                result = self._sell_lesson_package_once(actor, data, canonical_request_id)
            except IntegrityError as retry_exc:
                raise StorageError("同一请求编号并发提交，请按原编号核实结果") from retry_exc
        except SQLAlchemyError as exc:
            raise StorageError("保存销售订单失败") from exc
        _log_sale(Operation.PRODUCT_SELL, actor, canonical_request_id, result.order.id)
        return result

    def _sell_lesson_package_once(
        self, actor: Actor, data: LessonPackageSaleInput, request_id: str,
    ) -> LessonPackageSaleResultView:
        """在一个新事务里尝试售课包；提交未知时附上订单编号供核实（合同 12.7.4）。"""
        result = None
        try:
            with self._session_factory() as session:
                try:
                    with transaction(session, request_id=request_id):
                        result = self._sales_service.sell_lesson_package(
                            session, actor, data, request_id,
                        )
                except OutcomeUnknownError as exc:
                    if result is not None:
                        exc.record_id = result.order.id
                    raise
        except IntegrityError as exc:
            if is_duplicate_key(exc):
                raise
            raise StorageError("保存销售订单失败") from exc
        except SQLAlchemyError as exc:
            raise StorageError("保存销售订单失败") from exc
        return result

    def get_sale_order(self, actor: Actor, sale_order_id: int) -> SaleOrderDetailView:
        """读取销售订单详情；只读，使用短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._sales_service.get_sale_order(session, actor, sale_order_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询销售订单失败") from exc

    def list_sale_orders(self, actor: Actor, query: SaleOrderQuery) -> Page[SaleOrderView]:
        """分页查询销售订单；只读，使用短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._sales_service.list_sale_orders(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询销售订单失败") from exc

    def get_gym_card_sale_by_request(
        self, actor: Actor, request_id: str,
    ) -> GymCardSaleResultView:
        """按请求编号核实售卡结果；只读，使用短事务。编号在开启会话前校验格式。"""
        canonical_request_id = normalize_request_id(request_id)
        try:
            with self._session_factory() as session, transaction(session):
                return self._sales_service.get_gym_card_sale_by_request(
                    session, actor, canonical_request_id,
                )
        except SQLAlchemyError as exc:
            raise StorageError("核实销售结果失败") from exc

    def get_lesson_package_sale_by_request(
        self, actor: Actor, request_id: str,
    ) -> LessonPackageSaleResultView:
        """按请求编号核实售课包结果；只读，使用短事务。编号在开启会话前校验格式。"""
        canonical_request_id = normalize_request_id(request_id)
        try:
            with self._session_factory() as session, transaction(session):
                return self._sales_service.get_lesson_package_sale_by_request(
                    session, actor, canonical_request_id,
                )
        except SQLAlchemyError as exc:
            raise StorageError("核实销售结果失败") from exc


def _log_sale(
    operation: Operation, actor: Actor, request_id: str, result_id: int,
) -> None:
    """提交成功后写操作日志，带上请求编号供按编号核实。

    合同 11.1：日志失败不回滚已提交的业务。log_event 运行期失败会自行向
    标准错误输出固定提示；这里只兜住占位期抛出的异常并走同一提示。
    """
    try:
        log_event(
            logging.INFO,
            operation=operation.value,
            outcome=Outcome.SUCCESS.value,
            actor_id=actor.account_id,
            request_id=request_id,
            result_id=result_id,
        )
    except Exception as exc:
        report_log_failure(operation.value, exc)
