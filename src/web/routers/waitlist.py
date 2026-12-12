"""候补路由：加入、按请求编号核实、列表、详情、退出与课次候补人数。

按合同 17.4 的 `/waitlist` 路由族和 17.5 的核实路由，把 HTTP 请求映射为
`ReservationLogic` 的候补合同；权限、数据范围和业务校验由 Service 与
Logic 完成，路由只组装输入并转换响应类型。课次候补人数汇总的路径在
`/sessions` 前缀下，作为候补域的读路由归本文件（先例是名单路由放
签到路由文件），`sessions.py` 不改。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.logic import LogicBundle
from src.models.contracts import (
    Actor,
    PageRequest,
    WaitlistInput,
    WaitlistQuery,
    WaitlistStatus,
)
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    WaitlistJoinRequest,
    WaitlistLeaveRequest,
    WaitlistPageResponse,
    WaitlistResponse,
    WaitlistSummaryResponse,
)

router = APIRouter(prefix="/api", tags=["waitlist"])


@router.post("/waitlist", response_model=WaitlistResponse)
def join_waitlist(
    payload: WaitlistJoinRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> WaitlistResponse:
    """加入候补或代候补：输入会员、课次与私教课包编号，返回候补视图。

    允许角色：member（仅本人）、receptionist、admin。教练代会员加入与
    会员为他人加入时 Service 抛 403；会员、课次或课包不存在统一 404；
    已有预约或候补、编号被占用、课节不足与状态拒绝为 409。
    """
    view = logic.reservations.join_waitlist(
        actor,
        WaitlistInput(
            member_id=int(payload.member_id),
            session_id=int(payload.session_id),
            lesson_package_id=int(payload.lesson_package_id),
        ),
        payload.request_id,
    )
    return WaitlistResponse.from_view(view)


@router.get("/waitlist", response_model=WaitlistPageResponse)
def list_waitlist(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
    member_id: Annotated[BusinessId | None, Query(alias="memberId")] = None,
    session_id: Annotated[BusinessId | None, Query(alias="sessionId")] = None,
    status: WaitlistStatus | None = Query(None),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> WaitlistPageResponse:
    """候补列表：按会员、课次与状态筛选，分页返回，队首在第一行。

    允许角色：member（强制限定本人记录）、receptionist、admin；教练调用
    一律 403（教练的人数查询走候补人数汇总路由）。会员用他人编号筛选
    不报错，只得到本人记录中的空结果（数据范围在 Service 判定）。
    """
    query = WaitlistQuery(
        member_id=None if member_id is None else int(member_id),
        session_id=None if session_id is None else int(session_id),
        status=status,
        paging=PageRequest(page=page, page_size=page_size),
    )
    return WaitlistResponse.from_page(logic.reservations.list_waitlist(actor, query))


@router.get("/waitlist/by-request/{request_id}", response_model=WaitlistResponse)
def get_waitlist_by_request(
    request_id: str,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> WaitlistResponse:
    """按请求编号核实加入候补的结果，返回当前候补视图。

    允许角色：原操作者（member 本人、receptionist、admin），非原操作者
    按 404 处理。仅接受加入候补类操作记录；路径编号的 UUID 格式校验在
    Logic 开启会话前完成：格式不合法 422，查不到记录 404，编号对应其他
    操作 409。
    """
    return WaitlistResponse.from_view(logic.reservations.get_waitlist_by_request(actor, request_id))


@router.get("/waitlist/{waitlist_id}", response_model=WaitlistResponse)
def get_waitlist(
    waitlist_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> WaitlistResponse:
    """候补详情：输入候补编号，返回候补视图。

    允许角色：member（本人）、receptionist、admin；教练与越权详情统一
    404「候补记录不存在」。
    """
    return WaitlistResponse.from_view(logic.reservations.get_waitlist(actor, int(waitlist_id)))


@router.post("/waitlist/{waitlist_id}/leave", response_model=WaitlistResponse)
def leave_waitlist(
    waitlist_id: BusinessId,
    payload: WaitlistLeaveRequest | None = None,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> WaitlistResponse:
    """退出候补或代退出：输入候补编号，不带请求体，返回退出后的视图。

    允许角色：member（本人）、receptionist、admin；教练与越权统一 404。
    退出候补没有请求编号，也不写操作记录：`waiting` 退出成功，`cancelled`
    与 `closed` 幂等返回当前视图，`promoted` 为 409。结果未知时由前端按
    候补编号重读详情核实。
    """
    return WaitlistResponse.from_view(logic.reservations.leave_waitlist(actor, int(waitlist_id)))


@router.get("/sessions/{session_id}/waitlist-summary", response_model=WaitlistSummaryResponse)
def get_waitlist_summary(
    session_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> WaitlistSummaryResponse:
    """课次候补人数汇总：输入课次编号，返回等待人数，不含队列明细。

    允许角色：本课教练、receptionist、admin；会员与越权课次统一 404
    「课次不存在」，不泄露课次是否存在。
    """
    return WaitlistSummaryResponse.from_view(logic.reservations.get_waitlist_summary(actor, int(session_id)))
