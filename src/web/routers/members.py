"""会员档案路由：列表、建档、详情、编辑与按请求编号核实。

按合同 17.4 的 `/members` 路由族和 17.5 的核实路由，把 HTTP 请求映射为
`MemberLogic` 合同；权限、输入校验和事务由 Service 与 Logic 完成。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.logic import LogicBundle
from src.models.contracts import Actor, MemberInput, MemberQuery, MemberStatus, PageRequest
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    MemberCreateRequest,
    MemberPageResponse,
    MemberResponse,
    MemberStatusRequest,
    MemberUpdateRequest,
)

router = APIRouter(prefix="/api/members", tags=["members"])


@router.get("", response_model=MemberPageResponse)
def list_members(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    member_id: BusinessId | None = Query(None, alias="memberId"),
    keyword: str = Query(""),
    status: MemberStatus | None = Query(None),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MemberPageResponse:
    result = logic.members.list_members(
        actor,
        MemberQuery(
            member_id=None if member_id is None else int(member_id),
            keyword=keyword,
            status=status,
            paging=PageRequest(page=page, page_size=page_size),
        ),
    )
    return MemberResponse.from_page(result)


@router.post("", response_model=MemberResponse)
def create_member(
    payload: MemberCreateRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MemberResponse:
    view = logic.members.create_member(
        actor, MemberInput(name=payload.name, phone=payload.phone), payload.request_id,
    )
    return MemberResponse.from_view(view)


@router.get("/by-request/{request_id}", response_model=MemberResponse)
def get_member_by_request(
    request_id: str,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MemberResponse:
    return MemberResponse.from_view(logic.members.get_member_by_request(actor, request_id))


@router.get("/{member_id}", response_model=MemberResponse)
def get_member(
    member_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MemberResponse:
    return MemberResponse.from_view(logic.members.get_member(actor, int(member_id)))


@router.put("/{member_id}", response_model=MemberResponse)
def update_member(
    member_id: BusinessId,
    payload: MemberUpdateRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MemberResponse:
    view = logic.members.update_member(
        actor, int(member_id), MemberInput(name=payload.name, phone=payload.phone),
    )
    return MemberResponse.from_view(view)


@router.post("/{member_id}/status", response_model=MemberResponse)
def set_member_status(
    member_id: BusinessId,
    payload: MemberStatusRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MemberResponse:
    """归档或恢复会员；仅管理员（Service 校验）。"""
    return MemberResponse.from_view(logic.members.set_member_status(actor, int(member_id), payload.status))
