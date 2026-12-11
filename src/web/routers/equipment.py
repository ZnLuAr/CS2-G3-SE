"""器械与维修路由：列表、建档、详情、修改、报修、按请求编号核实报修结果、维修记录、完成维修与报废。

按合同 17.4 的 `/equipment` 路由族把 HTTP 请求映射为 `EquipmentLogic` 合同；
权限、输入校验和事务由 Service 与 Logic 完成。维修记录列表与完成维修的路径
是合同 17.4 器械行的补充；完成维修先在路由层用维修记录列表预检记录归属。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.errors.business import NotFoundError
from src.logic import LogicBundle
from src.models.contracts import (
    Actor,
    EquipmentInput,
    EquipmentQuery,
    EquipmentStatus,
    EquipmentUpdateInput,
    PageRequest,
)
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    EquipmentCreateRequest,
    EquipmentFaultRequest,
    EquipmentPageResponse,
    EquipmentResponse,
    EquipmentUpdateRequest,
    MaintenancePageResponse,
    MaintenanceResponse,
)

router = APIRouter(prefix="/api/equipment", tags=["equipment"])

# 归属预检每次读取的最大条数，与列表接口的每页条数上限一致。
_PAGE_SIZE = 100


def _record_belongs_to(logic: LogicBundle, actor: Actor, equipment_id: int, maintenance_id: int) -> bool:
    """用维修记录列表确认记录属于这台器械；记录的归属只在写入时确定，之后没有更新或删除路径。"""
    page = 1
    while True:
        result = logic.equipment.list_maintenance(
            actor, equipment_id, PageRequest(page=page, page_size=_PAGE_SIZE),
        )
        if any(item.id == maintenance_id for item in result.items):
            return True
        if page * _PAGE_SIZE >= result.total:
            return False
        page += 1


@router.get("", response_model=EquipmentPageResponse)
def list_equipment(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    keyword: str = Query(""),
    status: EquipmentStatus | None = Query(None),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> EquipmentPageResponse:
    """查询器械列表：所有已登录角色（EquipmentService.list_equipment）。"""
    result = logic.equipment.list_equipment(
        actor,
        EquipmentQuery(
            keyword=keyword,
            status=status,
            paging=PageRequest(page=page, page_size=page_size),
        ),
    )
    return EquipmentResponse.from_page(result)


@router.post("", response_model=EquipmentResponse)
def create_equipment(
    payload: EquipmentCreateRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> EquipmentResponse:
    """录入器械：仅管理员（EquipmentService.create_equipment）。"""
    view = logic.equipment.create_equipment(
        actor,
        EquipmentInput(asset_code=payload.asset_code, name=payload.name, location=payload.location),
    )
    return EquipmentResponse.from_view(view)


@router.get("/{equipment_id}", response_model=EquipmentResponse)
def get_equipment(
    equipment_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> EquipmentResponse:
    """查询器械详情：所有已登录角色（EquipmentService.get_equipment）。"""
    return EquipmentResponse.from_view(logic.equipment.get_equipment(actor, int(equipment_id)))


@router.put("/{equipment_id}", response_model=EquipmentResponse)
def update_equipment(
    equipment_id: BusinessId,
    payload: EquipmentUpdateRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> EquipmentResponse:
    """修改器械资料：仅管理员（EquipmentService.update_equipment）。"""
    view = logic.equipment.update_equipment(
        actor,
        int(equipment_id),
        EquipmentUpdateInput(name=payload.name, location=payload.location),
    )
    return EquipmentResponse.from_view(view)


@router.post("/{equipment_id}/faults", response_model=MaintenanceResponse)
def report_fault(
    equipment_id: BusinessId,
    payload: EquipmentFaultRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MaintenanceResponse:
    """登记器械报修：所有已登录角色（EquipmentService.report_fault）。

    同一请求编号重试时 Logic 回放原维修记录（合同 12.7.1）。
    """
    view = logic.equipment.report_fault(
        actor, int(equipment_id), payload.description, payload.request_id,
    )
    return MaintenanceResponse.from_view(view)


# 路径段数与详情、维修记录列表路由都不同，不会被 /{equipment_id} 一族截获。
@router.get("/faults/by-request/{request_id}", response_model=MaintenanceResponse)
def get_fault_report_by_request(
    request_id: str,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MaintenanceResponse:
    """按请求编号核实报修结果：所有已登录角色，能否查看由服务层判断（EquipmentService.get_fault_report_by_request）。"""
    return MaintenanceResponse.from_view(logic.equipment.get_fault_report_by_request(actor, request_id))


@router.get("/{equipment_id}/maintenance", response_model=MaintenancePageResponse)
def list_maintenance(
    equipment_id: BusinessId,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MaintenancePageResponse:
    """查询器械的维修记录：仅管理员（EquipmentService.list_maintenance）。"""
    result = logic.equipment.list_maintenance(
        actor, int(equipment_id), PageRequest(page=page, page_size=page_size),
    )
    return MaintenanceResponse.from_page(result)


@router.post("/{equipment_id}/maintenance/{maintenance_id}/finish", response_model=MaintenanceResponse)
def finish_maintenance(
    equipment_id: BusinessId,
    maintenance_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MaintenanceResponse:
    """完成维修：仅管理员（EquipmentService.finish_maintenance）。

    路径里的器械编号先经 `_record_belongs_to` 预检：维修记录不属于这台器械
    或不存在时按 404 拒绝，不调用完成动作。
    """
    if not _record_belongs_to(logic, actor, int(equipment_id), int(maintenance_id)):
        raise NotFoundError("维修记录不存在")
    return MaintenanceResponse.from_view(logic.equipment.finish_maintenance(actor, int(maintenance_id)))


@router.post("/{equipment_id}/retire", response_model=EquipmentResponse)
def retire_equipment(
    equipment_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> EquipmentResponse:
    """报废器械：仅管理员（EquipmentService.retire_equipment）。"""
    return EquipmentResponse.from_view(logic.equipment.retire_equipment(actor, int(equipment_id)))
