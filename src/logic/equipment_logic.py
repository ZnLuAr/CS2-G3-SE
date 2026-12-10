"""器械用例入口，管理会话和事务。

Logic 负责创建与关闭 Session、决定事务边界，并在提交成功后写操作日志。
权限、校验与业务规则在 EquipmentService 内复核；本层不直接操作 SQL。
器械域只有报修带请求编号（合同 12.7.1 的 report_fault），其余写操作按状态与
冲突合同保证幂等。报修对 MySQL 死锁错误（1213）用新会话重试一次：报修在取得
器械行锁后还要在 operation_records 的唯一索引间隙上做锁定读复核，未完成维修
检查的锁定读在未命中时于 maintenance_records 留间隙锁，不同器械的并发报修可能
互相等待成环；其余写路径锁序固定为器械行在前、维修记录在后且不插入维修记录，
无法形成等待环。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

from src.db.connection import transaction
from src.db.support import is_duplicate_key
from src.errors import ConflictError, OutcomeUnknownError, StorageError
from src.logging import Operation, Outcome, log_event
from src.logging.events import log_success, report_log_failure
from src.services.member_service import normalize_request_id

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from src.models.contracts import (
        Actor,
        EquipmentInput,
        EquipmentQuery,
        EquipmentUpdateInput,
        EquipmentView,
        MaintenanceView,
        Page,
        PageRequest,
    )
    from src.services.equipment_service import EquipmentService


class EquipmentLogic:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        equipment_service: EquipmentService,
    ) -> None:
        self._session_factory = session_factory
        self._equipment_service = equipment_service

    def create_equipment(self, actor: Actor, data: EquipmentInput) -> EquipmentView:
        """提交器械建档；重复资产编号转冲突，其余数据库错误转存储失败。

        服务在提交前就返回含主键的器械详情；提交结果未知时把该编号附到
        OutcomeUnknownError 供核实，ConflictError 与 StorageError 在事务
        回滚后直接向调用方传播。
        """
        result = None
        try:
            with self._session_factory() as session, transaction(session):
                result = self._equipment_service.create_equipment(session, actor, data)
        except IntegrityError as exc:
            # 同编号建档撞 asset_code 的唯一索引；没有按请求核实通道，不重试，让调用方改编号重提。
            if is_duplicate_key(exc):
                raise ConflictError("资产编号已存在") from exc
            raise StorageError("保存器械失败") from exc
        except OutcomeUnknownError as exc:
            if result is not None:
                exc.record_id = result.id
            raise
        except SQLAlchemyError as exc:
            raise StorageError("保存器械失败") from exc
        log_success(
            Operation.EQUIPMENT_CREATE.value, actor_id=actor.account_id, result_id=result.id,
        )
        return result

    def get_equipment(self, actor: Actor, equipment_id: int) -> EquipmentView:
        """读取器械详情；只读，使用短事务。查询入口不记成功日志。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._equipment_service.get_equipment(session, actor, equipment_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询器械失败") from exc

    def list_equipment(self, actor: Actor, query: EquipmentQuery) -> Page[EquipmentView]:
        """在同一事务快照内读取器械总数与当前页。查询入口不记成功日志。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._equipment_service.list_equipment(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询器械列表失败") from exc

    def update_equipment(
        self, actor: Actor, equipment_id: int, data: EquipmentUpdateInput,
    ) -> EquipmentView:
        """修改器械资料；提交未知时附上器械编号供核实。"""
        result = None
        try:
            with self._session_factory() as session:
                with transaction(session, record_id=equipment_id):
                    result = self._equipment_service.update_equipment(
                        session, actor, equipment_id, data,
                    )
        except SQLAlchemyError as exc:
            raise StorageError("保存器械资料失败") from exc
        log_success(
            Operation.EQUIPMENT_UPDATE.value, actor_id=actor.account_id, result_id=result.id,
        )
        return result

    def report_fault(self, actor: Actor, equipment_id: int, description: str, request_id: str) -> MaintenanceView:
        """提交一次器械报修；并发同编号时回放已提交的胜者结果（合同 12.7.3）。

        请求编号的格式校验在开启会话前完成（合同 4.2）。同一 request_id 的两个
        事务都查不到旧记录时，operation_records 的唯一约束是最终防线：后到者写
        操作记录时抛 IntegrityError（MySQL 1062），本次事务连同维修记录与器械
        状态一起回滚，由本入口换一个新事务重试一次回放胜者结果；操作者或内容
        摘要不一致则抛 ConflictError，仍冲突抛 StorageError。
        """
        canonical_request_id = normalize_request_id(request_id)
        try:
            return self._report_fault_once(actor, equipment_id, description, canonical_request_id)
        except IntegrityError:
            try:
                return self._report_fault_once(actor, equipment_id, description, canonical_request_id)
            except IntegrityError as exc:
                raise StorageError("同一请求编号并发提交，请按原编号核实结果") from exc

    def _report_fault_once(self, actor: Actor, equipment_id: int, description: str, request_id: str) -> MaintenanceView:
        """在一个新事务里尝试器械报修；提交未知时附上请求编号供按编号核实。

        1213 死锁：报修取得器械行锁后还要在 operation_records 的唯一索引间隙上
        做锁定读复核，加上未完成维修检查的锁定读在 maintenance_records 留间隙
        锁，不同器械的并发报修可能互等成环，被 MySQL 以 1213 回滚其一。死锁
        事务已被数据库回滚，在原请求编号上重试一次（不换编号才能命中幂等
        记录），重试重走全部校验与复核。1213 的 OperationalError 必须在
        SQLAlchemyError 之前单独拦截：它是后者的子类，先落宽分支会被直接转成
        StorageError。
        """
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session:
                    try:
                        with transaction(session, request_id=request_id):
                            result = self._equipment_service.report_fault(
                                session, actor, equipment_id, description, request_id)
                    except OutcomeUnknownError as exc:
                        if result is not None:
                            exc.record_id = result.id
                        raise
            except IntegrityError as exc:
                # 同一 request_id 的唯一约束冲突交给 report_fault 换新事务回放；
                # 其他完整性错误和其他数据库错误一样转成 StorageError。
                if is_duplicate_key(exc):
                    raise
                raise StorageError("登记报修失败") from exc
            except OperationalError as exc:
                if not (retry_deadlock and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("登记报修失败") from exc
                retry_deadlock = False
            except SQLAlchemyError as exc:
                raise StorageError("登记报修失败") from exc
            else:
                break
        _log_request_operation(Operation.EQUIPMENT_REPORT_FAULT, actor, result.id, request_id)
        return result

    def get_fault_report_by_request(self, actor: Actor, request_id: str) -> MaintenanceView:
        """按请求编号核实报修结果；只读，使用短事务。请求编号在开启会话前校验格式。"""
        canonical_request_id = normalize_request_id(request_id)
        try:
            with self._session_factory() as session, transaction(session):
                return self._equipment_service.get_fault_report_by_request(
                    session, actor, canonical_request_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询报修结果失败") from exc

    def finish_maintenance(self, actor: Actor, maintenance_id: int) -> MaintenanceView:
        """完成维修；提交未知时附上维修记录编号供核实。"""
        result = None
        try:
            with self._session_factory() as session:
                with transaction(session, record_id=maintenance_id):
                    result = self._equipment_service.finish_maintenance(session, actor, maintenance_id)
        except SQLAlchemyError as exc:
            raise StorageError("完成维修失败") from exc
        log_success(
            Operation.EQUIPMENT_FINISH_MAINTENANCE.value,
            actor_id=actor.account_id, result_id=result.id,
        )
        return result

    def retire_equipment(self, actor: Actor, equipment_id: int) -> EquipmentView:
        """报废器械；提交未知时附上器械编号供核实。"""
        result = None
        try:
            with self._session_factory() as session:
                with transaction(session, record_id=equipment_id):
                    result = self._equipment_service.retire_equipment(session, actor, equipment_id)
        except SQLAlchemyError as exc:
            raise StorageError("报废器械失败") from exc
        log_success(
            Operation.EQUIPMENT_RETIRE.value, actor_id=actor.account_id, result_id=result.id,
        )
        return result

    def list_maintenance(
        self, actor: Actor, equipment_id: int, paging: PageRequest,
    ) -> Page[MaintenanceView]:
        """在同一事务快照内读取维修历史总数与当前页。查询入口不记成功日志。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._equipment_service.list_maintenance(session, actor, equipment_id, paging)
        except SQLAlchemyError as exc:
            raise StorageError("查询维修历史失败") from exc


def _log_request_operation(
    operation: Operation, actor: Actor, result_id: int, request_id: str | None = None,
) -> None:
    """提交成功后写操作日志，器械报修带上请求编号供按编号核实。

    日志失败不回滚已提交的业务（合同 11.1）：log_event 运行期失败自行向标准
    错误输出固定提示；这里只兜住其余异常并走同一提示，不向上传播。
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
