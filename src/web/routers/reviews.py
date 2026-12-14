"""评价路由：提交评价与按角色范围的列表、详情查询。

按合同 17.4 的 `/reviews` 路由族，把 HTTP 请求映射为 `ReviewLogic` 合同；
允许角色、数据归属与输入校验由 `ReviewService` 判定，路由只做类型转换。
评价不是请求编号操作：提交结果未知时按 503 verify 附带的 `recordId`
调用详情路由核实（见 17.5 的合同细化）。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.logic import LogicBundle
from src.models.contracts import Actor, PageRequest, ReviewInput, ReviewQuery
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import BusinessId, ReviewCreateRequest, ReviewPageResponse, ReviewResponse

router = APIRouter(prefix="/api/reviews", tags=["reviews"])


@router.post("", response_model=ReviewResponse)
def create_review(
    payload: ReviewCreateRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> ReviewResponse:
    """提交评价。允许角色：member（由 `ReviewService` 判定）。

    `comment` 原样透传给 Logic：去首尾空白与长度校验都由 Service 完成，
    路由重复一条略不同的长度规则会形成两套文案。
    """
    view = logic.reviews.create_review(
        actor,
        ReviewInput(booking_id=int(payload.booking_id), rating=payload.rating, comment=payload.comment),
    )
    return ReviewResponse.from_view(view)


@router.get("", response_model=ReviewPageResponse)
def list_reviews(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    member_id: BusinessId | None = Query(None, alias="memberId"),
    coach_id: BusinessId | None = Query(None, alias="coachId"),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> ReviewPageResponse:
    """评价列表，固定按 `created_at` 倒序、编号倒序。允许角色：member、coach、admin（由 `ReviewService` 判定）。

    会员固定查本人、教练固定查本人课次；`memberId`/`coachId` 只能缩小管理员
    的查询范围，越权筛选与本人范围求交集，只能缩小或清空结果，路由不做范围判断。
    """
    result = logic.reviews.list_reviews(
        actor,
        ReviewQuery(
            member_id=None if member_id is None else int(member_id),
            coach_id=None if coach_id is None else int(coach_id),
            paging=PageRequest(page=page, page_size=page_size),
        ),
    )
    return ReviewResponse.from_page(result)


@router.get("/{review_id}", response_model=ReviewResponse)
def get_review(
    review_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> ReviewResponse:
    """评价详情，用于提交结果未知时按 `recordId` 核实。允许角色：member、coach、admin（由 `ReviewService` 判定）。"""
    return ReviewResponse.from_view(logic.reviews.get_review(actor, int(review_id)))
