"""课程推荐路由：按合同 17.4 的推荐查询，把 HTTP 请求映射为 `RecommendationLogic`。

权限与数据范围（会员查本人、前台与管理员指定会员、教练拒绝）由
`RecommendationService` 判定；路由只校验查询参数的形状。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.logic import LogicBundle
from src.models.contracts import Actor, RecommendationQuery
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import BusinessId, RecommendedCoursePageResponse, RecommendedCourseResponse

router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])


@router.get("", response_model=RecommendedCoursePageResponse)
def list_recommendations(
    # 必填编号用 Annotated 形式声明：FastAPI 0.150 对不带 Optional 的
    # `BusinessId = Query(...)` 旧式写法不应用约束校验，Annotated 形式才产生 422。
    member_id: Annotated[BusinessId, Query(..., alias="memberId")],
    top_n: int = Query(3, alias="topN", ge=1, le=20),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> RecommendedCoursePageResponse:
    """推荐查询：允许角色 member、receptionist、admin；教练由 Service 拒绝。

    推荐没有分页参数：`topN` 是领域语义（取前 N 条），返回的 `Page` 恒为
    `page=1`、`pageSize=topN`（合同 17.4 推荐段）。
    """
    page = logic.recommendations.recommend_courses(
        actor, RecommendationQuery(member_id=int(member_id), top_n=top_n),
    )
    return RecommendedCourseResponse.from_page(page)
