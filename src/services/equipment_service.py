"""器械输入校验、身份复核、状态机与锁定顺序。

事务由调用方用例管理：服务只使用传入会话完成读取、锁定与写入，不提交、不回滚。
锁定顺序固定为器械行在前、维修记录在后（合同 14.2 与 backend.md 实现状态段）；
器械与维修记录不按操作者归属过滤，权限只按角色区分。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from src.db.equipment_repo import EquipmentRepository, MaintenanceRepository
from src.errors import ConflictError, InvalidInputError, InvalidState, NotFoundError, PermissionDenied
from src.models.contracts import (
    Actor,
    EquipmentInput,
    EquipmentQuery,
    EquipmentStatus,
    EquipmentUpdateInput,
    EquipmentView,
    MaintenanceView,
    Page,
    PageRequest,
)
from src.services.auth_service import AuthService
from src.services.validation import MAX_ID, require_positive_id

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


# 器械状态的合法取值，与 equipment 表的 CHECK 约束一致。
_EQUIPMENT_STATUSES = {"available", "maintenance", "retired"}
# 查询关键词的自卫上限，按合同 12.8.1 名称字段的口径设置。
_MAX_KEYWORD_LENGTH = 100


def _require_text(value: object, label: str, limit: int) -> str:
    """校验文本字段去首尾空白后为 1 至 limit 字，返回去空白后的值。

    空白串视为必填为空，与超长同样抛 InvalidInputError。
    """
    if not isinstance(value, str):
        raise InvalidInputError(f"{label}必须是文本")
    text = value.strip()
    if not 1 <= len(text) <= limit:
        raise InvalidInputError(f"{label}必须是 1 至 {limit} 字的文本")
    return text


def _validate_paging(paging: PageRequest) -> None:
    """校验分页参数在数据库范围内；与评价列表的口径一致。"""
    if (
        type(paging.page) is not int or not 1 <= paging.page <= MAX_ID
        or type(paging.page_size) is not int or not 1 <= paging.page_size <= 100
        or (paging.page - 1) * paging.page_size > MAX_ID
    ):
        raise InvalidInputError("页码须为有效正整数，每页条数须为 1 至 100")


def _require_admin(actor: Actor, message: str) -> None:
    """要求复核后的身份是管理员，否则拒绝。"""
    if actor.role != "admin":
        raise PermissionDenied(message)


class EquipmentService:
    """器械服务：台账维护、查询、报修、完成维修与报废。

    actor 来自可信登录会话，每个入口先经 AuthService.verify_actor 复核身份；
    权限矩阵按合同 14.2：创建、修改、完成维修、报废和查看维修明细仅管理员，
    所有已登录角色可查询器械并提交报修。
    """

    def __init__(self, auth: AuthService) -> None:
        """接收共用身份校验服务。"""
        self._auth = auth

    def create_equipment(self, session: Session, actor: Actor, data: EquipmentInput) -> EquipmentView:
        """创建器械台账，状态由表默认置为 available。

        权限：仅管理员。asset_code 去空白后 1～50 字且区分大小写（由列排序规则保证），
        name 与 location 去空白后各 1～100 字。
        返回：EquipmentView。数据变更：一条 equipment 行，由调用方 Logic 提交或回滚。
        异常：PermissionDenied、InvalidInputError；同编号并发建档的唯一约束冲突
        由 Logic 映射 ConflictError（服务不预查重，不锁既有行）。
        """
        actor = self._auth.verify_actor(session, actor)
        _require_admin(actor, "仅管理员可以录入器械")
        if not isinstance(data, EquipmentInput):
            raise InvalidInputError("器械输入格式不正确")
        asset_code = _require_text(data.asset_code, "资产编号", 50)
        name = _require_text(data.name, "名称", 100)
        location = _require_text(data.location, "位置", 100)
        return EquipmentRepository(session).create(
            EquipmentInput(asset_code=asset_code, name=name, location=location),
        )

    def update_equipment(
        self, session: Session,
        actor: Actor,
        equipment_id: int,
        data: EquipmentUpdateInput,
    ) -> EquipmentView:
        """修改器械资料；三种状态都允许，不触碰资产编号、状态与维修历史。

        权限：仅管理员。name 与 location 去空白后各 1～100 字，属完整提交。
        返回：EquipmentView。数据变更：equipment 的 name、location 与 updated_at。
        异常：PermissionDenied、InvalidInputError、NotFoundError（目标不存在）。
        不加行锁：UPDATE 只写资料两列，与状态写入并发时各写各的列，无可破坏的不变量。
        """
        actor = self._auth.verify_actor(session, actor)
        _require_admin(actor, "仅管理员可以修改器械资料")
        require_positive_id(equipment_id, "器械编号")
        if not isinstance(data, EquipmentUpdateInput):
            raise InvalidInputError("器械资料输入格式不正确")
        name = _require_text(data.name, "名称", 100)
        location = _require_text(data.location, "位置", 100)
        repository = EquipmentRepository(session)
        if repository.get(equipment_id) is None:
            raise NotFoundError("器械不存在")
        return repository.update(
            equipment_id, EquipmentUpdateInput(name=name, location=location),
        )

    def get_equipment(self, session: Session, actor: Actor, equipment_id: int) -> EquipmentView:
        """查询器械详情；所有已登录角色可查看，以便提交报修。

        返回：EquipmentView。不修改业务数据。
        异常：InvalidInputError（编号非法）、NotFoundError（器械不存在）。
        """
        actor = self._auth.verify_actor(session, actor)
        require_positive_id(equipment_id, "器械编号")
        view = EquipmentRepository(session).get(equipment_id)
        if view is None:
            raise NotFoundError("器械不存在")
        return view

    def list_equipment(self, session: Session, actor: Actor, query: EquipmentQuery) -> Page[EquipmentView]:
        """分页查询器械；所有已登录角色可查询，空结果返回空 Page。

        keyword 去空白后匹配资产编号、名称或位置，自卫上限 100 字；
        status 只接受 available、maintenance、retired 或不筛选。
        返回：Page[EquipmentView]。不修改业务数据。
        异常：InvalidInputError（查询类型、关键词、状态或分页非法）。
        """
        actor = self._auth.verify_actor(session, actor)
        if not isinstance(query, EquipmentQuery) or not isinstance(query.paging, PageRequest):
            raise InvalidInputError("器械查询格式不正确")
        keyword = query.keyword
        if not isinstance(keyword, str):
            raise InvalidInputError("查询关键词必须是文本")
        keyword = keyword.strip()
        if len(keyword) > _MAX_KEYWORD_LENGTH:
            raise InvalidInputError("查询关键词最多 100 字")
        status = query.status
        # 先判类型再判取值：列表等不可哈希值直接参与集合成员判断会抛 TypeError。
        # 先判类型再判取值：列表等不可哈希值直接参与集合成员判断会抛 TypeError。
        if status is not None and (not isinstance(status, str) or status not in _EQUIPMENT_STATUSES):
            raise InvalidInputError("状态筛选只接受 available、maintenance 或 retired")
        _validate_paging(query.paging)
        return EquipmentRepository(session).list(
            EquipmentQuery(keyword=keyword, status=status, paging=query.paging),
        )

    def report_fault(self, session: Session, actor: Actor, equipment_id: int, description: str) -> MaintenanceView:
        """登记器械报修；维修记录与器械状态在同一事务内同时保存。

        权限：所有已登录角色。锁序：先锁器械行（FOR UPDATE 当前读），锁内复核
        已报废拒绝、存在未完成维修抛冲突、状态不允许抛无效状态；全部锁取得后
        生成一次当前时刻，再写维修记录并把状态改为 maintenance。
        返回：MaintenanceView（resolved_at 与 resolved_by 为 NULL）。
        数据变更：一条 maintenance_records 行 + equipment.status。
        异常：InvalidInputError、NotFoundError、InvalidState、ConflictError。
        并发语义：第二个并发报修在器械行锁上排队，取得锁后以当前读看到
        maintenance 状态或未完成维修，在执行任何写入之前抛 ConflictError。
        """
        actor = self._auth.verify_actor(session, actor)
        require_positive_id(equipment_id, "器械编号")
        description = _require_text(description, "故障描述", 1000)
        repository = EquipmentRepository(session)
        equipment = repository.lock(equipment_id)
        if equipment is None:
            raise NotFoundError("器械不存在")
        if equipment.status == "retired":
            raise InvalidState("已报废的器械不能报修")
        maintenance = MaintenanceRepository(session)
        if maintenance.has_open(equipment_id):
            raise ConflictError("这件器械已有未完成的维修，不能重复报修")
        if equipment.status != "available":
            raise InvalidState("器械当前状态不允许报修")
        # 全部业务锁取得并复核后才生成当前时刻，此后不再取时间。
        now = datetime.now(timezone.utc)
        created = maintenance.create(
            equipment_id=equipment_id, description=description,
            reported_at=now, operator_id=actor.account_id,
        )
        repository.set_status(equipment_id, "maintenance")
        return created

    def finish_maintenance(self, session: Session, actor: Actor, maintenance_id: int) -> MaintenanceView:
        """完成维修并恢复器械状态；完成字段与状态在同一事务内同时保存。

        权限：仅管理员。步骤：普通读解析器械编号，按器械、维修记录顺序锁定，
        锁内复核——器械已报废抛 InvalidState（报废优先于一切），记录已完成则
        幂等返回当前 View 不重复写入（正常重复完成时器械已回到 available，
        状态一致性检查只能放在幂等之后），器械状态与未完成记录不一致抛
        InvalidState；全部锁取得后生成一次当前时刻，成对写入 resolved_at 与
        resolved_by 并把状态改回 available。
        返回：MaintenanceView。数据变更：maintenance_records 的 resolved_at、
        resolved_by 与 equipment.status。
        异常：PermissionDenied、InvalidInputError、NotFoundError、InvalidState。
        """
        actor = self._auth.verify_actor(session, actor)
        _require_admin(actor, "仅管理员可以完成维修")
        require_positive_id(maintenance_id, "维修记录编号")
        maintenance = MaintenanceRepository(session)
        located = maintenance.get(maintenance_id)
        if located is None:
            raise NotFoundError("维修记录不存在")
        equipment_id = located.equipment_id
        equipment = EquipmentRepository(session).lock(equipment_id)
        if equipment is None:
            raise NotFoundError("器械不存在")
        locked = maintenance.lock(maintenance_id)
        if locked is None:
            raise NotFoundError("维修记录不存在")
        if equipment.status == "retired":
            raise InvalidState("器械已报废，不能完成维修")
        if locked.resolved_at is not None:
            # 重复完成不重复写入：返回锁定的当前记录，调用方从解决时刻看出已完成。
            return locked
        if equipment.status != "maintenance":
            raise InvalidState("器械状态与维修记录不一致，无法完成维修")
        # 器械行与维修行都已锁定，生成一次当前时刻；表 CHECK 兜底时钟回拨。
        now = datetime.now(timezone.utc)
        finished = maintenance.finish(
            maintenance_id, resolved_at=now, resolved_by=actor.account_id,
        )
        EquipmentRepository(session).set_status(equipment_id, "available")
        return finished

    def list_maintenance(
        self, session: Session,
        actor: Actor,
        equipment_id: int,
        paging: PageRequest,
    ) -> Page[MaintenanceView]:
        """分页查询器械的维修历史；仅管理员可查看含操作人的明细。

        不按器械状态过滤：报废器械的历史仍可查；对不存在的器械按不存在处理。
        返回：Page[MaintenanceView]。不修改业务数据。
        异常：PermissionDenied、InvalidInputError（编号或分页非法）、NotFoundError。
        """
        actor = self._auth.verify_actor(session, actor)
        _require_admin(actor, "仅管理员可以查看维修明细")
        require_positive_id(equipment_id, "器械编号")
        if not isinstance(paging, PageRequest):
            raise InvalidInputError("器械查询格式不正确")
        _validate_paging(paging)
        if EquipmentRepository(session).get(equipment_id) is None:
            raise NotFoundError("器械不存在")
        return MaintenanceRepository(session).list(equipment_id, paging)

    def retire_equipment(self, session: Session, actor: Actor, equipment_id: int) -> EquipmentView:
        """报废器械；retired 是终态，维修历史原样保留。

        权限：仅管理员。锁序：锁器械行，锁内复核已报废拒绝、存在未完成维修
        要求先完成维修，再把状态永久改为 retired。
        返回：EquipmentView。数据变更：equipment.status 与 updated_at。
        异常：PermissionDenied、InvalidInputError、NotFoundError、InvalidState。
        """
        actor = self._auth.verify_actor(session, actor)
        _require_admin(actor, "仅管理员可以报废器械")
        require_positive_id(equipment_id, "器械编号")
        repository = EquipmentRepository(session)
        equipment = repository.lock(equipment_id)
        if equipment is None:
            raise NotFoundError("器械不存在")
        if equipment.status == "retired":
            raise InvalidState("器械已报废")
        if MaintenanceRepository(session).has_open(equipment_id):
            raise InvalidState("器械有未完成的维修，先完成维修再报废")
        return repository.set_status(equipment_id, "retired")
