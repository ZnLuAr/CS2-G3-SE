"""销售办理与订单查询路由：售卡、售课包、按请求编号核实与订单查询。

按合同 17.4 的 `/sales` 与 `/sale-orders` 路由族和 17.5 的核实路由，把 HTTP
请求映射为 `SalesLogic` 合同；权限与业务规则在 Service 判定，路由不另加
角色判断。请求编号的格式校验在 Logic 开启会话前完成：格式不合法返回 422
（不带 `fields`），格式合法但查不到结果才是 404。
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query

from src.errors.business import InvalidInputError
from src.logic import LogicBundle
from src.models.contracts import (
    Actor,
    DateWindow,
    GymCardSaleInput,
    LessonPackageSaleInput,
    PageRequest,
    SaleKind,
    SaleOrderQuery,
)
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.routers.sessions import get_store_timezone
from src.web.schemas import (
    BusinessId,
    CourseSessionDate,
    GymCardSaleRequest,
    GymCardSaleResultResponse,
    LessonPackageSaleRequest,
    LessonPackageSaleResultResponse,
    SaleOrderDetailResponse,
    SaleOrderPageResponse,
    SaleOrderResponse,
)

router = APIRouter(prefix="/api", tags=["sales"])


def _sale_order_window(start: date | None, end: date | None, zone: ZoneInfo) -> DateWindow | None:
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


@router.post("/sales/gym-cards", response_model=GymCardSaleResultResponse)
def sell_gym_card(
    payload: GymCardSaleRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GymCardSaleResultResponse:
    """办理售卡（期限卡或次卡），返回订单、项目、付款与所办的卡。

    允许角色：receptionist、admin。请求体里的 `requestId` 是幂等键，HTTP 层
    只要求非空字符串，标准小写 UUID 的格式校验由 Logic 在开启会话前完成，
    不合法返回 422（不带 `fields`）。
    """
    view = logic.sales.sell_gym_card(
        actor,
        GymCardSaleInput(
            member_id=int(payload.member_id),
            gym_card_product_id=int(payload.gym_card_product_id),
            method=payload.method,
        ),
        payload.request_id,
    )
    return GymCardSaleResultResponse.from_view(view)


@router.post("/sales/lesson-packages", response_model=LessonPackageSaleResultResponse)
def sell_lesson_package(
    payload: LessonPackageSaleRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> LessonPackageSaleResultResponse:
    """办理售课包，按启用的赠卡规则同事务发赠卡，返回结果与赠送记录。

    允许角色与 `requestId` 口径同售卡：receptionist、admin；格式校验在
    Logic 开启会话前完成。
    """
    view = logic.sales.sell_lesson_package(
        actor,
        LessonPackageSaleInput(
            member_id=int(payload.member_id),
            lesson_package_product_id=int(payload.lesson_package_product_id),
            method=payload.method,
        ),
        payload.request_id,
    )
    return LessonPackageSaleResultResponse.from_view(view)


@router.get("/sales/gym-cards/by-request/{request_id}", response_model=GymCardSaleResultResponse)
def get_gym_card_sale_by_request(
    request_id: str,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GymCardSaleResultResponse:
    """按请求编号核实售卡结果。

    允许角色：receptionist、admin；只对创建该请求的操作者可见，别人的编号
    与没有这个编号一样按查无结果处理（404）。编号格式不合法返回 422（不带
    `fields`，校验在 Logic 开启查询会话之前），格式合法但查不到才是 404。
    """
    return GymCardSaleResultResponse.from_view(
        logic.sales.get_gym_card_sale_by_request(actor, request_id),
    )


@router.get("/sales/lesson-packages/by-request/{request_id}", response_model=LessonPackageSaleResultResponse)
def get_lesson_package_sale_by_request(
    request_id: str,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> LessonPackageSaleResultResponse:
    """按请求编号核实售课包结果。

    允许角色与可见性同售卡核实：receptionist、admin，只对创建该请求的操作者
    可见；编号格式不合法返回 422（不带 `fields`），查不到才是 404。
    """
    return LessonPackageSaleResultResponse.from_view(
        logic.sales.get_lesson_package_sale_by_request(actor, request_id),
    )


@router.get("/sale-orders", response_model=SaleOrderPageResponse)
def list_sale_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    member_id: Annotated[BusinessId | None, Query(alias="memberId")] = None,
    kind: SaleKind | None = Query(None),
    operator_id: Annotated[BusinessId | None, Query(alias="operatorId")] = None,
    start: CourseSessionDate | None = Query(None),
    end: CourseSessionDate | None = Query(None),
    actor: Actor = Depends(get_current_actor),
    store_timezone: ZoneInfo = Depends(get_store_timezone),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> SaleOrderPageResponse:
    """销售订单列表：按会员、种类、操作者与日期窗口分页查询。

    允许角色：receptionist、admin、member（会员不传 `memberId` 时按本人查询，
    显式查询他人编号与订单不存在统一返回 404，无会员档案的账号 403）。
    `start`、`end` 是门店营业时区的日历日期（YYYY-MM-DD），组成前含后不含
    的窗口；排序固定为售出时间倒序，不开放参数。
    """
    window = _sale_order_window(start, end, store_timezone)
    query = SaleOrderQuery(
        member_id=None if member_id is None else int(member_id),
        kind=kind,
        operator_id=None if operator_id is None else int(operator_id),
        window=window,
        paging=PageRequest(page=page, page_size=page_size),
    )
    return SaleOrderResponse.from_page(logic.sales.list_sale_orders(actor, query))


@router.get("/sale-orders/{sale_order_id}", response_model=SaleOrderDetailResponse)
def get_sale_order(
    sale_order_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> SaleOrderDetailResponse:
    """销售订单详情：订单、销售项目、付款、产生的卡、课包与赠送记录。

    允许角色：receptionist、admin、member（会员查他人订单与订单不存在统一
    返回 404「订单不存在」）。
    """
    return SaleOrderDetailResponse.from_view(
        logic.sales.get_sale_order(actor, int(sale_order_id)),
    )
