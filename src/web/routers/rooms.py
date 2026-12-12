"""场地档案路由：列表、建档、停用恢复、编辑与详情。

每条路由只把 HTTP 请求转成 `CourseLogic` 的入参并转换返回类型；角色权限、输入校验和事务由 Service 与 Logic 完成。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.logic import LogicBundle
from src.models.contracts import Actor, NamedQuery, PageRequest, RoomInput
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    RoomActiveRequest,
    RoomInputRequest,
    RoomPageResponse,
    RoomResponse,
)

router = APIRouter(prefix="/api/rooms", tags=["rooms"])


@router.get("", response_model=RoomPageResponse)
def list_rooms(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    keyword: str = Query(""),
    is_active: bool | None = Query(None, alias="isActive"),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> RoomPageResponse:
    """列表：四个角色都可查询；非管理员只得到启用的场地，由 Service 判定。"""
    query = NamedQuery(keyword=keyword, is_active=is_active, paging=PageRequest(page=page, page_size=page_size))
    return RoomResponse.from_page(logic.courses.list_rooms(actor, query))


@router.post("", response_model=RoomResponse)
def create_room(
    payload: RoomInputRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> RoomResponse:
    """建档：仅管理员；名称与位置原样交给 Service 去空白并校验。新建的场地是启用状态。"""
    data = RoomInput(name=payload.name, location=payload.location)
    return RoomResponse.from_view(logic.courses.create_room(actor, data))


@router.post("/{room_id}/active", response_model=RoomResponse)
def set_room_active(
    room_id: BusinessId,
    payload: RoomActiveRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> RoomResponse:
    """停用与恢复：仅管理员；目标状态与当前状态相同时 Service 返回当前档案。"""
    view = logic.courses.set_room_active(actor, int(room_id), payload.is_active)
    return RoomResponse.from_view(view)


@router.put("/{room_id}", response_model=RoomResponse)
def update_room(
    room_id: BusinessId,
    payload: RoomInputRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> RoomResponse:
    """编辑：仅管理员；完整提交名称与位置，停用的场地也能改。"""
    data = RoomInput(name=payload.name, location=payload.location)
    return RoomResponse.from_view(logic.courses.update_room(actor, int(room_id), data))


@router.get("/{room_id}", response_model=RoomResponse)
def get_room(
    room_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> RoomResponse:
    """详情：四个角色都可查询；非管理员查停用的场地与查不存在的编号同样返回 404。"""
    return RoomResponse.from_view(logic.courses.get_room(actor, int(room_id)))
