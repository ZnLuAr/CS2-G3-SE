"""门禁入场用例入口及会话、事务生命周期。

Logic 负责创建与关闭 Session、决定事务边界，并在提交成功后写操作日志。
权限与业务规则在 AccessService 内校验；本层不直接操作 SQL。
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
from src.services.access_service import normalize_request_id

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from src.models.contracts import (
        Actor,
        EntryInput,
        EntryView,
    )
    from src.services.access_service import AccessService


class AccessLogic:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        access_service: AccessService,
    ) -> None:
        self._session_factory = session_factory
        self._access_service = access_service

    def get_today_entry(self, actor: Actor, member_id: int) -> EntryView:
        """查询会员今日入场记录；只读，使用短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._access_service.get_today_entry(session, actor, member_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询入场记录失败") from exc

    def register_entry(self, actor: Actor, data: EntryInput, request_id: str) -> EntryView:
        """提交一次入场登记；并发同编号或同日时回放已提交的胜者结果（合同 12.7.3）。

        请求编号的格式校验在开启会话前完成（合同 4.2）。同一 request_id 的
        两个事务都查不到旧记录时，operation_records 的唯一约束是最终防线：
        后到者写操作记录时抛 IntegrityError（MySQL 1062），本次事务连同已写的
        入场行与扣次一起回滚，换一个新事务重试一次——新事务能读到胜者记录，
        服务据此回放结果；若操作者或内容摘要不一致则抛 ConflictError。同日
        唯一键（uq_entry_member_day）与同预约唯一键（uq_entry_booking）的并发
        冲突同样以 1062 到达，重试后经同日或预查路径读到胜者记录。其他完整性
        错误不重试，和其他数据库错误一样转成 StorageError。
        数据库死锁（1213）由 `_register_once` 在内部用同一编号重试一次，不经
        过本层。
        """
        canonical_request_id = normalize_request_id(request_id)
        try:
            result = self._register_once(actor, data, canonical_request_id)
        except IntegrityError as exc:
            # 同一 request_id、同日或同预约的唯一约束冲突交给新事务回放；
            # 其他完整性错误和其他数据库错误一样转成 StorageError。
            if not is_duplicate_key(exc):
                raise StorageError("登记入场失败") from exc
            try:
                result = self._register_once(actor, data, canonical_request_id)
            except IntegrityError as retry_exc:
                raise StorageError("入场登记并发冲突，请按原请求编号核实结果") from retry_exc
        except SQLAlchemyError as exc:
            raise StorageError("登记入场失败") from exc
        _log_entry(Operation.ENTRY_REGISTER, actor, canonical_request_id, result.id)
        return result

    def _register_once(
        self, actor: Actor, data: EntryInput, request_id: str,
    ) -> EntryView:
        """在一个新事务里尝试登记入场；提交未知时附上入场编号供核实（合同 12.7.4）。

        死锁（MySQL 1213）在原请求编号上用新事务重试一次：锁定复核与
        lock_for_day 在记录不存在时会在唯一索引间隙上留间隙锁，两个并发登记
        事务各自过了锁定复核再插入时互为死锁环，被数据库回滚其一；1213 表示
        本事务已整体回滚，重试不换编号才能命中幂等记录并重走全部校验与锁。
        `OperationalError` 是 `SQLAlchemyError` 的子类，必须先于宽分支单独拦截。
        """
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session:
                    try:
                        with transaction(session, request_id=request_id):
                            result = self._access_service.register_entry(
                                session, actor, data, request_id,
                            )
                    except OutcomeUnknownError as exc:
                        # commit 阶段异常时服务调用已完成，把入场编号挂进错误供核实。
                        if result is not None:
                            exc.record_id = result.id
                        raise
            except IntegrityError as exc:
                if is_duplicate_key(exc):
                    raise
                raise StorageError("登记入场失败") from exc
            except OperationalError as exc:
                if not (retry_deadlock and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("登记入场失败") from exc
                retry_deadlock = False
            except SQLAlchemyError as exc:
                raise StorageError("登记入场失败") from exc
            else:
                break
        return result

    def get_entry_by_request(self, actor: Actor, request_id: str) -> EntryView:
        """按请求编号核实在场结果；只读，使用短事务。编号在开启会话前校验格式。"""
        canonical_request_id = normalize_request_id(request_id)
        try:
            with self._session_factory() as session, transaction(session):
                return self._access_service.get_entry_by_request(
                    session, actor, canonical_request_id,
                )
        except SQLAlchemyError as exc:
            raise StorageError("查询入场记录失败") from exc


def _log_entry(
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
