"""体测路由：录入、历史、对比与详情。

按合同 17.4 的 `/measurements` 路由族，把 HTTP 请求映射为
`MeasurementLogic` 合同；权限、数据归属和业务校验由 Service 完成。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.errors.business import InvalidInputError
from src.logic import LogicBundle
from src.models.contracts import Actor, MeasurementInput, MeasurementQuery, PageRequest
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    MeasurementComparisonResponse,
    MeasurementPageResponse,
    MeasurementRecordRequest,
    MeasurementResponse,
)

router = APIRouter(prefix="/api/measurements", tags=["measurements"])


@router.post("", response_model=MeasurementResponse)
def record_measurement(
    payload: MeasurementRecordRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MeasurementResponse:
    """录入一条体测记录。允许角色：coach（无预约授权或非教练由 Service 抛 403）。"""
    if payload.measured_at.tzinfo is None:
        raise InvalidInputError("时刻必须包含时区信息")
    view = logic.measurements.record(
        actor,
        MeasurementInput(
            member_id=int(payload.member_id),
            measured_at=payload.measured_at,
            height_cm=Decimal(payload.height_cm),
            weight_kg=Decimal(payload.weight_kg),
            body_fat_pct=None if payload.body_fat_pct is None else Decimal(payload.body_fat_pct),
        ),
    )
    return MeasurementResponse.from_view(view)


@router.get("", response_model=MeasurementPageResponse)
def list_measurements(
    member_id: Annotated[BusinessId, Query(alias="memberId")],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MeasurementPageResponse:
    """查询某会员的体测历史。允许角色：member（本人）、coach（授权范围内）。"""
    result = logic.measurements.list_measurements(
        actor,
        MeasurementQuery(
            member_id=int(member_id),
            window=None,
            paging=PageRequest(page=page, page_size=page_size),
        ),
    )
    return MeasurementResponse.from_page(result)


@router.get("/compare", response_model=MeasurementComparisonResponse)
def compare_measurements(
    before_id: Annotated[BusinessId, Query(alias="beforeId")],
    after_id: Annotated[BusinessId, Query(alias="afterId")],
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MeasurementComparisonResponse:
    """对比同会员的两条体测记录。允许角色：member、coach。"""
    return MeasurementComparisonResponse.from_comparison(
        logic.measurements.compare(actor, int(before_id), int(after_id))
    )


@router.get("/{measurement_id}", response_model=MeasurementResponse)
def get_measurement(
    measurement_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> MeasurementResponse:
    """查询单条体测记录详情。允许角色：member（本人）、coach（可见范围内）。"""
    return MeasurementResponse.from_view(logic.measurements.get_measurement(actor, int(measurement_id)))
