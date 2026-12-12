"""报表与导出路由：四张报表查询与五类 CSV 下载（合同 17.4，仅管理员）。

按合同 17.4 的 `/reports` 与 `/export` 路由族，把 HTTP 请求映射为
`ReportLogic` 合同；管理员门槛、业务校验和 CSV 编码由 Service 与 Logic 完成。
日期窗口在 HTTP 层收 `YYYY-MM-DD`，由路由按门店时区换算成
门店时区当天零点的半开区间 `[start 00:00, end 00:00)`。
"""

from __future__ import annotations

import re
from datetime import date, datetime, time
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from src.errors.business import InvalidInputError, InvalidState
from src.logic import LogicBundle
from src.models.contracts import (
    Actor, CsvExport, DateWindow, PageRequest, PaymentMethod, PaymentQuery,
    SessionQuery, SessionStatus,
)
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    CoachStatsPageResponse,
    CoachStatsResponse,
    MembershipStatsResponse,
    ReportDate,
    RevenueResponse,
    SessionStatsResponse,
    SessionStatsPageResponse,
)

router = APIRouter(prefix="/api", tags=["reports"])

_SAFE_FILENAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.csv")


def get_store_timezone(request: Request) -> ZoneInfo:
    """取应用装配给的门店时区：日期窗口的换算入口与 CLI 的 ReportHandler 同一分工。"""
    runtime = getattr(request.app.state, "application", None)
    if runtime is None:
        raise InvalidState("应用尚未启动")
    return ZoneInfo(runtime.settings.timezone_name)


def _window(start: date, end: date, zone: ZoneInfo) -> DateWindow:
    """把页面选的含首尾日期区间换算成门店时区当天零点的半开区间。"""
    if start >= end:
        raise InvalidInputError("开始日期必须早于结束日期")
    return DateWindow(
        start=datetime.combine(start, time.min, tzinfo=zone),
        end=datetime.combine(end, time.min, tzinfo=zone),
    )


def _optional_window(
    start: date | None, end: date | None, zone: ZoneInfo,
) -> DateWindow | None:
    """可选窗口：两个日期必须同时提供，成对时换算成半开区间。"""
    if start is None and end is None:
        return None
    if start is None or end is None:
        raise InvalidInputError("开始日期与结束日期必须同时提供")
    return _window(start, end, zone)


def _csv_response(export: CsvExport) -> Response:
    """CSV 下载响应：文件名过白名单，不安全时回落，保证响应头不含引号、分号或换行。"""
    filename = export.filename if _SAFE_FILENAME.fullmatch(export.filename) else "export.csv"
    return Response(
        content=export.content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/reports/revenue", response_model=RevenueResponse)
def revenue_report(
    start: ReportDate,
    end: ReportDate,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
    zone: ZoneInfo = Depends(get_store_timezone),
) -> RevenueResponse:
    """实收汇总（仅管理员）：按日期窗口统计实收总额与销售类别。"""
    window = _window(start, end, zone)
    view = logic.reports.revenue(actor, window)
    return RevenueResponse.from_view(view)


@router.get("/reports/entitlements", response_model=MembershipStatsResponse)
def entitlements_report(
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MembershipStatsResponse:
    """会员与权益统计（仅管理员）：当前时点的会员档案与权益快照。"""
    return MembershipStatsResponse.from_view(logic.reports.membership_stats(actor))


@router.get("/reports/sessions", response_model=SessionStatsPageResponse)
def sessions_report(
    kind: Literal["private"] | None = Query(None),
    coach_id: BusinessId | None = Query(None, alias="coachId"),
    room_id: BusinessId | None = Query(None, alias="roomId"),
    start: ReportDate | None = Query(None),
    end: ReportDate | None = Query(None),
    status: SessionStatus | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
    zone: ZoneInfo = Depends(get_store_timezone),
) -> SessionStatsPageResponse:
    """预约与到课统计（仅管理员）：按课次分页统计预约、签到与消课。"""
    query = SessionQuery(
        kind=kind,
        coach_id=None if coach_id is None else int(coach_id),
        room_id=None if room_id is None else int(room_id),
        window=_optional_window(start, end, zone),
        status=status,
        paging=PageRequest(page=page, page_size=page_size),
    )
    return SessionStatsResponse.from_page(logic.reports.session_stats(actor, query))


@router.get("/reports/coaches", response_model=CoachStatsPageResponse)
def coaches_report(
    start: ReportDate,
    end: ReportDate,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
    zone: ZoneInfo = Depends(get_store_timezone),
) -> CoachStatsPageResponse:
    """教练授课统计（仅管理员）：按教练分页统计完成课次与到课人次。"""
    return CoachStatsResponse.from_page(logic.reports.coach_stats(
        actor, _window(start, end, zone), PageRequest(page=page, page_size=page_size),
    ))


@router.get("/export/payments")
def export_payments(
    start: ReportDate | None = Query(None),
    end: ReportDate | None = Query(None),
    member_id: BusinessId | None = Query(None, alias="memberId"),
    method: PaymentMethod | None = Query(None),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
    zone: ZoneInfo = Depends(get_store_timezone),
) -> Response:
    """导出收款明细 CSV（仅管理员）：筛选条件同收款列表，不带分页。"""
    query = PaymentQuery(
        window=_optional_window(start, end, zone),
        member_id=None if member_id is None else int(member_id),
        method=method,
    )
    return _csv_response(logic.reports.export_payments(actor, query))


@router.get("/export/revenue")
def export_revenue(
    start: ReportDate,
    end: ReportDate,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
    zone: ZoneInfo = Depends(get_store_timezone),
) -> Response:
    """导出实收汇总 CSV（仅管理员）：只含有数据的销售类别行。"""
    return _csv_response(logic.reports.export_revenue(actor, _window(start, end, zone)))


@router.get("/export/memberships")
def export_memberships(
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> Response:
    """导出会员与权益统计 CSV（仅管理员）：统计字段与页面口径一致。"""
    return _csv_response(logic.reports.export_memberships(actor))


@router.get("/export/sessions")
def export_sessions(
    kind: Literal["private"] | None = Query(None),
    coach_id: BusinessId | None = Query(None, alias="coachId"),
    room_id: BusinessId | None = Query(None, alias="roomId"),
    start: ReportDate | None = Query(None),
    end: ReportDate | None = Query(None),
    status: SessionStatus | None = Query(None),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
    zone: ZoneInfo = Depends(get_store_timezone),
) -> Response:
    """导出课次统计 CSV（仅管理员）：筛选条件同报表页，导出全部符合条件的行为。"""
    query = SessionQuery(
        kind=kind,
        coach_id=None if coach_id is None else int(coach_id),
        room_id=None if room_id is None else int(room_id),
        window=_optional_window(start, end, zone),
        status=status,
    )
    return _csv_response(logic.reports.export_sessions(actor, query))


@router.get("/export/coaches")
def export_coaches(
    start: ReportDate,
    end: ReportDate,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
    zone: ZoneInfo = Depends(get_store_timezone),
) -> Response:
    """导出教练统计 CSV（仅管理员）：窗口与教练报表一致。"""
    return _csv_response(logic.reports.export_coaches(actor, _window(start, end, zone)))
