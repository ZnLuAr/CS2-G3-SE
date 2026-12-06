"""器械用例入口，管理会话和事务。

Logic 负责创建与关闭 Session、决定事务边界，并在提交成功后写操作日志。
权限、校验与业务规则在 EquipmentService 内复核；本层不直接操作 SQL。
器械域的写操作不带 request_id（operation_records 的 CHECK 只允许既有的 9 个操作名）；
不需要 1213 死锁重试：本域锁序固定为器械行在前、维修记录在后，每次至多一行，
两个事务之间只竞争同一把行锁或锁不相交，无法形成等待环。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from src.db.connection import transaction
from src.db.support import is_duplicate_key
from src.errors import ConflictError, StorageError
from src.logging import Operation
from src.logging.events import log_success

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

        器械建档没有 request_id，提交结果未知时无编号可附：主键在提交时才确定，
        ConflictError 与 StorageError 都在事务回滚后直接向调用方传播。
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

    def report_fault(self, actor: Actor, equipment_id: int, description: str) -> MaintenanceView:
        """登记报修；维修记录主键提交时才确定，提交未知时无编号可附。"""
        result = None
        try:
            with self._session_factory() as session, transaction(session):
                result = self._equipment_service.report_fault(session, actor, equipment_id, description)
        except SQLAlchemyError as exc:
            raise StorageError("登记报修失败") from exc
        log_success(
            Operation.EQUIPMENT_REPORT_FAULT.value, actor_id=actor.account_id, result_id=result.id,
        )
        return result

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
