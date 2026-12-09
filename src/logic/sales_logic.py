"""销售用例入口及会话、事务生命周期。

Logic 负责创建与关闭 Session、决定事务边界，并在提交成功后写操作日志。
权限与业务规则在 SalesService 内校验；本层不直接操作 SQL。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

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
        数据库死锁（1213）由 `_sell_gym_card_once` 在内部用同一编号重试一次，
        不经过本层；仓储包成 `StorageError` 的 1213 沿异常原因链识别，同样
        在那里重试。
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
        """在一个新事务里尝试售卡；提交未知时附上订单编号供核实（合同 12.7.4）。

        死锁（MySQL 1213）在原请求编号上用新事务重试一次：锁定复核
        （SELECT … FOR UPDATE）在请求记录不存在时会在 `operation_records`
        的唯一索引间隙上留间隙锁，两个并发销售事务各自插入操作记录时互为
        死锁环，被数据库回滚其一；1213 表示本事务已整体回滚，重试不换编号
        才能命中幂等记录并重走全部校验与锁。`OperationalError` 是
        `SQLAlchemyError` 的子类，必须先于宽分支单独拦截；仓储包成
        `StorageError` 的死锁沿异常原因链识别。
        """
        result = None
        retry_deadlock = True
        while True:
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
            except (OperationalError, StorageError) as exc:
                if isinstance(exc, OutcomeUnknownError):
                    # 提交结果未知不能重试：提交可能已经成功。
                    raise
                if not (retry_deadlock and _is_deadlock(exc)):
                    if isinstance(exc, OperationalError):
                        raise StorageError("保存销售订单失败") from exc
                    # 仓储给的说明原样带出。
                    raise
                retry_deadlock = False
            except SQLAlchemyError as exc:
                raise StorageError("保存销售订单失败") from exc
            else:
                break
        return result

    def sell_lesson_package(
        self, actor: Actor, data: LessonPackageSaleInput, request_id: str,
    ) -> LessonPackageSaleResultView:
        """提交一次售课包；幂等口径与售卡相同（合同 12.7.3）。

        数据库死锁（1213）由 `_sell_lesson_package_once` 在内部用同一编号
        重试一次，不经过本层；仓储包成 `StorageError` 的 1213 沿异常原因链
        识别，同样在那里重试。
        """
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
        """在一个新事务里尝试售课包；提交未知时附上订单编号供核实（合同 12.7.4）。

        死锁（MySQL 1213）在原请求编号上用新事务重试一次，理由与售卡相同：
        锁定复核留下的间隙锁与并发事务的操作记录插入互成死锁环，1213 表示
        本事务已被数据库整体回滚。`OperationalError` 是 `SQLAlchemyError`
        的子类，必须先于宽分支单独拦截；仓储包成 `StorageError` 的死锁沿
        异常原因链识别。
        """
        result = None
        retry_deadlock = True
        while True:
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
            except (OperationalError, StorageError) as exc:
                if isinstance(exc, OutcomeUnknownError):
                    # 提交结果未知不能重试：提交可能已经成功。
                    raise
                if not (retry_deadlock and _is_deadlock(exc)):
                    if isinstance(exc, OperationalError):
                        raise StorageError("保存销售订单失败") from exc
                    # 仓储给的说明原样带出。
                    raise
                retry_deadlock = False
            except SQLAlchemyError as exc:
                raise StorageError("保存销售订单失败") from exc
            else:
                break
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


def _is_deadlock(exc: BaseException) -> bool:
    """判断异常是否为 MySQL 1213 死锁：沿异常原因链找 OperationalError。

    仓储层把数据库异常包成 StorageError(...) from exc，原始的
    OperationalError 在原因链上；异常自己就是 OperationalError 时链长为 1。
    原因链上出现环时，走到已经看过的异常就停止。
    """
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, OperationalError):
            args = getattr(current.orig, "args", ())
            if args and args[0] == 1213:
                return True
        current = current.__cause__
    return False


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
