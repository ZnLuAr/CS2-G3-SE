"""器械输入校验、身份复核、状态机与锁定顺序。

事务由调用方用例管理：服务只使用传入会话完成读取、锁定与写入，不提交、不回滚。
锁定顺序固定为器械行在前、维修记录在后（合同 14.2 与 backend.md 实现状态段）；
器械与维修记录不按操作者归属过滤，权限只按角色区分。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from src.db.equipment_repo import EquipmentRepository, MaintenanceRepository
from src.db.operation_repo import OperationRepository
from src.errors import (
    ConflictError,
    InvalidInputError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
    StorageError,
)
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
from src.services.member_service import normalize_request_id
from src.services.validation import MAX_ID, require_positive_id

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.orm import Session

    from src.models.operation import OperationRecord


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


def _payload_hash(equipment_id: int, description: str) -> str:
    """按合同 12.7.1 计算器械报修请求内容摘要。

    规范载荷按合同表内字段顺序写出（report_fault 为 equipment_id, description），
    不含 request_id；使用 separators=(",", ":")、ensure_ascii=False，再对 UTF-8
    字节取 SHA-256 小写十六进制。description 须先经 _require_text 去首尾空白。
    """
    payload = {"equipment_id": equipment_id, "description": description}
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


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

    def report_fault(
        self, session: Session, actor: Actor, equipment_id: int, description: str, request_id: str,
    ) -> MaintenanceView:
        """登记器械报修；带请求编号幂等，维修记录与器械状态在同一事务内同时保存。

        权限：所有已登录角色。步骤：复核身份并校验器械编号、故障描述与请求
        编号后，先以普通读预查操作记录，命中即回放原维修记录的当前视图，不取
        锁、不看器械当前状态；未命中再锁器械行（FOR UPDATE 当前读），取得锁后
        以锁定当前读复核操作记录，命中仍走回放，不按已被并发胜者改变的器械
        状态重新判定；仍未命中才在锁内复核已报废拒绝、存在未完成维修抛冲突、
        状态不允许抛无效状态，全部锁取得后生成一次当前时刻，再写维修记录、
        把状态改为 maintenance 并登记操作记录。
        返回：MaintenanceView（首次报修时 resolved_at 与 resolved_by 为 NULL；
        重试回放返回原记录的当前视图）。
        数据变更：一条 maintenance_records 行、equipment.status 与一条
        operation_records 行。
        异常：InvalidInputError、NotFoundError、InvalidState、ConflictError、
        StorageError（回放时原维修记录缺失）。
        并发语义：同一请求编号的并发提交由 operation_records 的唯一约束拒绝，
        由 Logic 换新事务回放；不同请求编号的并发报修在器械行锁上排队，取得
        锁后以当前读看到 maintenance 状态或未完成维修，在执行任何写入之前抛
        ConflictError。
        """
        current = self._auth.verify_actor(session, actor)
        require_positive_id(equipment_id, "器械编号")
        description = _require_text(description, "故障描述", 1000)
        canonical_request_id = normalize_request_id(request_id)
        payload_hash = _payload_hash(equipment_id, description)

        repository = EquipmentRepository(session)
        maintenance = MaintenanceRepository(session)
        operations = OperationRepository(session)
        # 预查命中时直接回放，不再取任何业务锁，也不看器械当前状态。
        existing = operations.get_by_request(canonical_request_id)
        if existing is not None:
            return self._replay_report(existing, current, payload_hash, maintenance.get)
        equipment = repository.lock(equipment_id)
        if equipment is None:
            raise NotFoundError("器械不存在")
        # 锁定复核放在器械状态检查之前：等锁期间胜者已提交时，同一编号的重试
        # 回放胜者结果或报幂等冲突，不按胜者改变后的状态报业务冲突；回放读
        # 维修记录用锁定当前读，等锁前的事务快照看不到胜者提交的维修行。
        late = operations.get_by_request_for_update(canonical_request_id)
        if late is not None:
            return self._replay_report(late, current, payload_hash, maintenance.lock)
        if equipment.status == "retired":
            raise InvalidState("已报废的器械不能报修")
        if maintenance.has_open(equipment_id):
            raise ConflictError("这件器械已有未完成的维修，不能重复报修")
        if equipment.status != "available":
            raise InvalidState("器械当前状态不允许报修")
        # 全部业务锁取得并复核后才生成当前时刻，此后不再取时间。
        now = datetime.now(timezone.utc)
        created = maintenance.create(
            equipment_id=equipment_id, description=description,
            reported_at=now, operator_id=current.account_id,
        )
        repository.set_status(equipment_id, "maintenance")
        operations.create(
            request_id=canonical_request_id,
            actor_id=current.account_id,
            operation="report_fault",
            payload_hash=payload_hash,
            result_id=created.id,
        )
        return created

    def get_fault_report_by_request(self, session: Session, actor: Actor, request_id: str) -> MaintenanceView:
        """按幂等请求编号查报修结果。不修改数据。

        权限：原操作者本人或管理员；其他角色与没有记录统一抛 NotFoundError，
        不泄露他人请求编号的登记情况。返回当前状态的 View：维修后来被完成或
        器械已报废时如实展示，不重建报修时的历史快照。
        异常：InvalidInputError 编号格式不合法；NotFoundError 没有该编号的结果、
        或结果对当前身份不可见、或原维修记录不存在；ConflictError 该编号对应
        其他操作。
        """
        current = self._auth.verify_actor(session, actor)
        canonical_request_id = normalize_request_id(request_id)

        record = OperationRepository(session).get_by_request(canonical_request_id)
        if record is None:
            raise NotFoundError("该请求编号没有对应的报修结果")
        if record.actor_id != current.account_id and current.role != "admin":
            raise NotFoundError("该请求编号没有对应的报修结果")
        if record.operation != "report_fault":
            raise ConflictError("该请求编号对应其他操作")

        view = MaintenanceRepository(session).get(record.result_id)
        if view is None:
            raise NotFoundError("原请求的维修记录不存在")
        return view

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

    def _replay_report(
        self,
        record: OperationRecord,
        actor: Actor,
        payload_hash: str,
        load: Callable[[int], MaintenanceView | None],
    ) -> MaintenanceView:
        """核对已存在的请求记录并返回原维修记录的当前视图；内容不同时抛冲突。

        操作名、操作者与内容摘要任一不一致说明该编号被其他请求占用，合并抛
        同一句安全文案，不区分具体是哪一项，避免泄露他人请求的登记内容；按
        结果编号读不到维修记录属于存储不一致，抛 StorageError。load 由调用方
        按路径选择：预查命中用普通读，锁定复核命中用锁定当前读。
        """
        if (
            record.actor_id != actor.account_id
            or record.operation != "report_fault"
            or record.payload_hash != payload_hash
        ):
            raise ConflictError("该请求编号已用于其他内容，请使用新的请求编号")

        view = load(record.result_id)
        if view is None:
            raise StorageError("原请求的维修记录不存在，无法重放结果")
        return view
