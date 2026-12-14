"""到课路由：学员名单查询与签到、到场更正、消课、缺席四个写操作。

按合同 17.4 的到课路由族，把 HTTP 请求映射为 `AttendanceLogic` 与
`ReservationLogic.list_bookings`；权限与数据范围（会员只操作本人预约、教练只
操作本课预约）由 Service 判定，路由不另加角色判断。到课操作没有请求编号，
提交结果未知时按预约编号（稳定键）核实，见合同 17.5。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.logic import LogicBundle
from src.models.contracts import Actor, BookingQuery, PageRequest
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    AttendanceCorrectRequest,
    BookingPageResponse,
    BookingResponse,
    BusinessId,
    ConsumptionResponse,
)

router = APIRouter(prefix="/api", tags=["attendance"])


@router.get("/sessions/{session_id}/bookings", response_model=BookingPageResponse)
def list_session_bookings(
    session_id: BusinessId,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> BookingPageResponse:
    """课次学员名单：输入课次编号，返回该课次的预约分页（含全部状态）。

    允许角色：member、coach、receptionist、admin（数据范围在 Service 判定：
    会员只得到本人预约，教练只得到本人课次的预约，前台与管理员得到全部）。
    名单页按课次维度展示全部状态的预约，因此不声明状态或会员筛选参数。
    """
    query = BookingQuery(
        session_id=int(session_id),
        paging=PageRequest(page=page, page_size=page_size),
    )
    return BookingResponse.from_page(logic.reservations.list_bookings(actor, query))


@router.post("/bookings/{booking_id}/check-in", response_model=BookingResponse)
def check_in(
    booking_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> BookingResponse:
    """签到：输入预约编号，返回签到后的预约视图（status 为 checked_in）。

    允许角色：member（仅本人预约）、coach（仅本课预约）、receptionist、admin。
    普通签到仅在开课后、下课前办理；课后补签用到场更正路由。
    """
    return BookingResponse.from_view(logic.attendance.check_in(actor, int(booking_id)))


@router.post("/bookings/{booking_id}/attendance", response_model=BookingResponse)
def correct_attendance(
    booking_id: BusinessId,
    payload: AttendanceCorrectRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> BookingResponse:
    """到场更正：输入预约编号与目标到场状态，返回更正后的预约视图。

    允许角色：coach（本课）、admin。present=true 表示到场（课后补签同此路由），
    present=false 表示清空签到回到已预约。
    """
    return BookingResponse.from_view(
        logic.attendance.correct_attendance(actor, int(booking_id), payload.present)
    )


@router.post("/bookings/{booking_id}/complete", response_model=ConsumptionResponse)
def complete(
    booking_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> ConsumptionResponse:
    """消课：输入预约编号，从课包扣除 1 节并返回消课记录。

    允许角色：coach（本课）、admin。只有已签到的预约可以消课，课次结束后办理；
    已完成的预约返回原消课记录，不再次扣减。
    """
    return ConsumptionResponse.from_view(logic.attendance.complete(actor, int(booking_id)))


@router.post("/bookings/{booking_id}/no-show", response_model=BookingResponse)
def mark_no_show(
    booking_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> BookingResponse:
    """缺席登记：输入预约编号，释放课包占用并返回登记后的预约视图。

    允许角色：coach（本课）、admin。已签到的预约不能标记缺席，需先更正到场。
    """
    return BookingResponse.from_view(logic.attendance.mark_no_show(actor, int(booking_id)))
