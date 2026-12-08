"""课次路由：课表列表、课次详情、指定教练的课表，以及排课创建、按请求编号核实、取消与结束。

按合同 17.4 与 17.5 的 `/sessions` 路由族，把 HTTP 请求映射为 `CourseLogic`
与 `ReservationLogic` 的用例；权限与数据范围（会员只看未开始的已排课课次、
教练只看本人课次、取消与结束的角色门槛）由 Service 判定，路由不另加角色判断。
"""

from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request

from src.errors.business import InvalidInputError, InvalidState
from src.logic import LogicBundle
from src.models.contracts import (
    Actor,
    CourseKind,
    DateWindow,
    PageRequest,
    SessionInput,
    SessionQuery,
    SessionStatus,
)
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    CourseSessionDate,
    CourseSessionPageResponse,
    CourseSessionResponse,
    SessionCancelRequest,
    SessionCreateRequest,
)

router = APIRouter(prefix="/api", tags=["course-sessions"])


def get_store_timezone(request: Request) -> ZoneInfo:
    """门店营业时区；日期窗口按它换成当天零点。应用未启动时与 get_logic_bundle 一样报 InvalidState。"""
    runtime = getattr(request.app.state, "application", None)
    if runtime is None:
        raise InvalidState("应用尚未启动")
    return ZoneInfo(runtime.settings.timezone_name)


def _session_window(start: date | None, end: date | None, zone: ZoneInfo) -> DateWindow | None:
    """两个日期都带时组成前含后不含的窗口；只带一个或次序颠倒按输入不合法处理。"""
    if start is None and end is None:
        return None
    if start is None or end is None:
        raise InvalidInputError("开始日期与结束日期必须同时提供")
    if start >= end:
        raise InvalidInputError("开始日期必须早于结束日期")
    return DateWindow(
        start=datetime.combine(start, time.min, tzinfo=zone),
        end=datetime.combine(end, time.min, tzinfo=zone),
    )


@router.get("/sessions", response_model=CourseSessionPageResponse)
def list_sessions(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    kind: CourseKind | None = Query(None),
    coach_id: BusinessId | None = Query(None, alias="coachId"),
    room_id: BusinessId | None = Query(None, alias="roomId"),
    start: CourseSessionDate | None = Query(None),
    end: CourseSessionDate | None = Query(None),
    status: SessionStatus | None = Query(None),
    actor: Actor = Depends(get_current_actor),
    store_timezone: ZoneInfo = Depends(get_store_timezone),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseSessionPageResponse:
    """课表列表：按日期窗口、教练、场地、类型、状态与分页条件查询课次。

    允许角色：member、coach、receptionist、admin（数据范围在 Service 判定：
    会员只得到尚未开始的 scheduled 课次，教练传入的教练编号被本人编号覆盖）。
    `start`、`end` 是门店营业时区的日历日期（YYYY-MM-DD），组成前含后不含的窗口。
    """
    window = _session_window(start, end, store_timezone)
    query = SessionQuery(
        kind=kind,
        coach_id=None if coach_id is None else int(coach_id),
        room_id=None if room_id is None else int(room_id),
        window=window,
        status=status,
        paging=PageRequest(page=page, page_size=page_size),
    )
    return CourseSessionResponse.from_page(logic.courses.list_sessions(actor, query))


@router.get("/sessions/by-request/{request_id}", response_model=CourseSessionResponse)
def get_session_by_request(
    request_id: str,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseSessionResponse:
    """按请求编号核实课次结果：输入请求编号，返回该编号提交的课次视图。

    允许角色：原操作者本人或 admin，由 Service 判定。接受创建与取消两类操作
    记录；路径编号是普通字符串，原样交给 Logic，编号格式在查询前校验：
    格式不合法按 422 处理，格式合法但查不到按 404 处理。
    """
    return CourseSessionResponse.from_view(logic.courses.get_session_by_request(actor, request_id))


@router.get("/sessions/{session_id}", response_model=CourseSessionResponse)
def get_session(
    session_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseSessionResponse:
    """课次详情：输入课次编号，返回课次视图（内嵌课程、教练与场地，不带联系方式）。

    允许角色：member、coach、receptionist、admin（会员查已开课或非已排课的课次、
    教练查别人的课次时，Service 统一抛 404「课次不存在」）。
    """
    return CourseSessionResponse.from_view(logic.courses.get_session(actor, int(session_id)))


@router.get("/coaches/{coach_id}/sessions", response_model=CourseSessionPageResponse)
def list_coach_sessions(
    coach_id: BusinessId,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    kind: CourseKind | None = Query(None),
    room_id: BusinessId | None = Query(None, alias="roomId"),
    start: CourseSessionDate | None = Query(None),
    end: CourseSessionDate | None = Query(None),
    status: SessionStatus | None = Query(None),
    actor: Actor = Depends(get_current_actor),
    store_timezone: ZoneInfo = Depends(get_store_timezone),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseSessionPageResponse:
    """指定教练的课表：输入路径中的教练编号，查询条件与课表列表相同。

    允许角色：member、coach、receptionist、admin。教练角色调用时，Service 把
    教练编号覆盖为本人编号并以它为强制范围；路由原样传入路径编号与操作者。
    """
    window = _session_window(start, end, store_timezone)
    query = SessionQuery(
        kind=kind,
        coach_id=int(coach_id),
        room_id=None if room_id is None else int(room_id),
        window=window,
        status=status,
        paging=PageRequest(page=page, page_size=page_size),
    )
    return CourseSessionResponse.from_page(logic.courses.list_sessions(actor, query))


@router.post("/sessions", response_model=CourseSessionResponse)
def create_session(
    payload: SessionCreateRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseSessionResponse:
    """创建课次：选择课程模板、教练、场地与起止时间，提交一次排课。

    允许角色：admin（非管理员由 Service 抛角色拒绝）。请求编号格式在 Logic
    进入事务前校验，模板类型、时长一致、撞期、停用状态与开课边界等业务规则
    由 Service 校验，路由不做二次判断。
    """
    view = logic.courses.create_session(
        actor,
        SessionInput(
            course_id=int(payload.course_id),
            coach_id=int(payload.coach_id),
            room_id=int(payload.room_id),
            starts_at=payload.starts_at,
            ends_at=payload.ends_at,
        ),
        payload.request_id,
    )
    return CourseSessionResponse.from_view(view)


@router.post("/sessions/{session_id}/cancel", response_model=CourseSessionResponse)
def cancel_session(
    session_id: BusinessId,
    payload: SessionCancelRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseSessionResponse:
    """取消课次：取消编排（释放预约占用、关闭候补）与课次状态变更在同一事务完成。

    允许角色：admin（只有管理员可以取消课次，由 Service 判定）。取消在
    `ReservationLogic` 里编排，路由原样转发课次编号与请求编号。
    """
    return CourseSessionResponse.from_view(
        logic.reservations.cancel_session(actor, int(session_id), payload.request_id)
    )


@router.post("/sessions/{session_id}/complete", response_model=CourseSessionResponse)
def complete_session(
    session_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseSessionResponse:
    """结束课次：不带请求编号，重复调用返回当前课次状态（自然幂等）。

    允许角色：本课教练或 admin，其他角色与不存在的课次统一按 404 处理，
    由 Service 判定。提交结果未知时按课次编号核实。
    """
    return CourseSessionResponse.from_view(logic.courses.complete_session(actor, int(session_id)))
