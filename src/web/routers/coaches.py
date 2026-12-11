"""教练档案路由：列表、建档、停用恢复、编辑与详情。

每条路由只把 HTTP 请求转成 `CourseLogic` 的入参并转换返回类型；角色权限、输入校验和事务由 Service 与 Logic 完成。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.logic import LogicBundle
from src.models.contracts import Actor, CoachInput, NamedQuery, PageRequest
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    CoachActiveRequest,
    CoachCreateRequest,
    CoachInputRequest,
    CoachPageResponse,
    CoachResponse,
)

router = APIRouter(prefix="/api/coaches", tags=["coaches"])


@router.get("", response_model=CoachPageResponse)
def list_coaches(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    keyword: str = Query(""),
    is_active: bool | None = Query(None, alias="isActive"),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CoachPageResponse:
    """列表：四个角色都可查询；非管理员只得到启用的教练，由 Service 判定。"""
    query = NamedQuery(keyword=keyword, is_active=is_active, paging=PageRequest(page=page, page_size=page_size))
    return CoachResponse.from_page(logic.courses.list_coaches(actor, query))


@router.post("", response_model=CoachResponse)
def create_coach(
    payload: CoachCreateRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CoachResponse:
    """建档：仅管理员，由 Service 判定；请求编号原样交给 Logic，姓名与电话由 Service 去空白并校验。"""
    data = CoachInput(name=payload.name, phone=payload.phone)
    return CoachResponse.from_view(logic.courses.create_coach(actor, data, payload.request_id))


@router.post("/{coach_id}/active", response_model=CoachResponse)
def set_coach_active(
    coach_id: BusinessId,
    payload: CoachActiveRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CoachResponse:
    """停用与恢复：仅管理员，由 Service 判定；目标状态与当前状态相同时 Service 返回当前档案。"""
    view = logic.courses.set_coach_active(actor, int(coach_id), payload.is_active)
    return CoachResponse.from_view(view)


@router.put("/{coach_id}", response_model=CoachResponse)
def update_coach(
    coach_id: BusinessId,
    payload: CoachInputRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CoachResponse:
    """编辑：仅管理员，由 Service 判定；完整提交姓名与电话。"""
    data = CoachInput(name=payload.name, phone=payload.phone)
    return CoachResponse.from_view(logic.courses.update_coach(actor, int(coach_id), data))


@router.get("/by-request/{request_id}", response_model=CoachResponse)
def get_coach_by_request(
    request_id: str,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CoachResponse:
    """建档结果未知后按请求编号核实；查不到由 Logic 抛 NotFoundError 得到 404。声明在 /{coach_id} 之前，避免请求编号被当作教练编号捕获。"""
    return CoachResponse.from_view(logic.courses.get_coach_by_request(actor, request_id))


@router.get("/{coach_id}", response_model=CoachResponse)
def get_coach(
    coach_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CoachResponse:
    """详情：四个角色都可查询；非管理员查停用的教练与查不存在的编号同样返回 404。"""
    return CoachResponse.from_view(logic.courses.get_coach(actor, int(coach_id)))
