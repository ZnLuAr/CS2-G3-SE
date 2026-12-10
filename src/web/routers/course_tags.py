"""课程标签路由：某课程模板的标签列表、添加与移除。

按合同 17.4 的 `/courses/{course_id}/tags` 路由族，把 HTTP 请求映射为
`RecommendationLogic` 合同；权限、输入校验和事务由 Service 与 Logic 完成。
课程模板本身的列表、创建、详情、编辑路由尚未接入；接入时放在单独的路由文件里，与本文件共用 `/api/courses` 前缀。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.logic import LogicBundle
from src.models.contracts import Actor, CourseTagInput, PageRequest
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    CourseTagAddRequest,
    CourseTagPageResponse,
    CourseTagRemovalResponse,
    CourseTagRemoveRequest,
    CourseTagResponse,
)

router = APIRouter(prefix="/api/courses", tags=["course-tags"])


@router.get("/{course_id}/tags", response_model=CourseTagPageResponse)
def list_course_tags(
    course_id: BusinessId,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseTagPageResponse:
    result = logic.recommendations.list_course_tags(
        actor, int(course_id), PageRequest(page=page, page_size=page_size),
    )
    return CourseTagResponse.from_page(result)


@router.post("/{course_id}/tags", response_model=CourseTagResponse)
def add_course_tag(
    course_id: BusinessId,
    payload: CourseTagAddRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseTagResponse:
    view = logic.recommendations.add_course_tag(
        actor, CourseTagInput(course_id=int(course_id), tag=payload.tag),
    )
    return CourseTagResponse.from_view(view)


@router.post("/{course_id}/tags/remove", response_model=CourseTagRemovalResponse)
def remove_course_tag(
    course_id: BusinessId,
    payload: CourseTagRemoveRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseTagRemovalResponse:
    view = logic.recommendations.remove_course_tag(actor, int(course_id), payload.tag)
    return CourseTagRemovalResponse.from_view(view)
