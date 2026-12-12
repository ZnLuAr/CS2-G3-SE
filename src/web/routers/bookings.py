"""预约路由：创建、列表、详情、取消与按请求编号核实。

按合同 17.4 的 `/bookings` 路由族和 17.5 的核实路由，把 HTTP 请求映射为
`ReservationLogic` 合同；权限、数据范围和业务校验由 Service 与 Logic 完成，
路由只组装输入并转换响应类型。
"""

from __future__ import annotations

from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query

from src.logic import LogicBundle
from src.models.contracts import (
    Actor,
    BookingInput,
    BookingQuery,
    BookingStatus,
    PageRequest,
)
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.routers.sessions import _session_window, get_store_timezone
from src.web.schemas import (
    BookingCancelRequest,
    BookingCreateRequest,
    BookingPageResponse,
    BookingResponse,
    BusinessId,
    CourseSessionDate,
)

router = APIRouter(prefix="/api", tags=["bookings"])


@router.post("/bookings", response_model=BookingResponse)
def create_booking(
    payload: BookingCreateRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> BookingResponse:
    """创建预约或代预约：输入会员、课次与私教课包编号，返回预约视图。

    允许角色：member、receptionist、admin。会员只能为本人预约，教练代会员预约
    与会员为他人预约时 Service 抛 403；会员、课次或课包不存在统一 404；满员、
    撞期、重复预约、课节不足与状态拒绝为 409。响应内嵌课次详情。
    """
    view = logic.reservations.book(
        actor,
        BookingInput(
            member_id=int(payload.member_id),
            session_id=int(payload.session_id),
            lesson_package_id=int(payload.lesson_package_id),
        ),
        payload.request_id,
    )
    return BookingResponse.from_view(view)


@router.get("/bookings", response_model=BookingPageResponse)
def list_bookings(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
    member_id: Annotated[BusinessId | None, Query(alias="memberId")] = None,
    session_id: Annotated[BusinessId | None, Query(alias="sessionId")] = None,
    lesson_package_id: Annotated[BusinessId | None, Query(alias="lessonPackageId")] = None,
    status: Annotated[BookingStatus | None, Query()] = None,
    start: Annotated[CourseSessionDate | None, Query()] = None,
    end: Annotated[CourseSessionDate | None, Query()] = None,
    actor: Actor = Depends(get_current_actor),
    store_timezone: ZoneInfo = Depends(get_store_timezone),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> BookingPageResponse:
    """预约列表：按会员、课次、课包、状态与日期窗口筛选，分页返回。

    允许角色：member、coach、receptionist、admin（数据范围在 Service 判定：
    会员强制限定本人预约，教练强制限定本课预约，前台与管理员不限）。
    `start`、`end` 是门店营业时区的日历日期（YYYY-MM-DD），组成前含后不含的
    窗口；只带一个或次序颠倒按输入不合法处理。
    """
    window = _session_window(start, end, store_timezone)
    query = BookingQuery(
        member_id=None if member_id is None else int(member_id),
        session_id=None if session_id is None else int(session_id),
        lesson_package_id=None if lesson_package_id is None else int(lesson_package_id),
        window=window,
        status=status,
        paging=PageRequest(page=page, page_size=page_size),
    )
    return BookingResponse.from_page(logic.reservations.list_bookings(actor, query))


@router.get("/bookings/by-request/{request_id}", response_model=BookingResponse)
def get_booking_by_request(
    request_id: str,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> BookingResponse:
    """按请求编号核实预约或取消请求的结果，返回当前预约视图。

    允许角色：原操作者本人，或其他身份按预约详情的同一可见范围。路径编号的
    UUID 格式校验在 Logic 开启会话前完成：格式不合法 422，查不到记录 404；
    编号对应其他操作为 409。
    """
    return BookingResponse.from_view(logic.reservations.get_booking_by_request(actor, request_id))


@router.get("/bookings/{booking_id}", response_model=BookingResponse)
def get_booking(
    booking_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> BookingResponse:
    """预约详情：输入预约编号，返回预约视图（内嵌课次详情）。

    允许角色：member、coach、receptionist、admin（会员查他人预约、教练查非本课
    预约与不存在统一 404「预约不存在」）。
    """
    return BookingResponse.from_view(logic.reservations.get_booking(actor, int(booking_id)))


@router.post("/bookings/{booking_id}/cancel", response_model=BookingResponse)
def cancel_booking(
    booking_id: BusinessId,
    payload: BookingCancelRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> BookingResponse:
    """取消预约或代取消：输入预约编号与请求编号，返回取消后的预约视图。

    允许角色：member、receptionist、admin。会员只能取消本人预约，教练调用一律
    404；只有未开始且未签到的预约可以取消，状态拒绝为 409。
    """
    view = logic.reservations.cancel(actor, int(booking_id), payload.request_id)
    return BookingResponse.from_view(view)
