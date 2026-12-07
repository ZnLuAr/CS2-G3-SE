"""课程模板路由：列表、创建、归档恢复、编辑与详情。

每条路由只把 HTTP 请求转成 `CourseLogic` 的入参并转换返回类型；角色权限、输入校验和事务由 Service 与 Logic 完成。
课程标签的路由在 course_tags.py，与本文件共用 /api/courses 前缀，路径不重叠。
"""

from fastapi import APIRouter, Depends, Query

from src.logic import LogicBundle
from src.models.contracts import Actor, CourseInput, NamedQuery, PageRequest
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    CourseActiveRequest,
    CourseInputRequest,
    CoursePageResponse,
    CourseResponse,
)

router = APIRouter(prefix="/api/courses", tags=["courses"])


@router.get("", response_model=CoursePageResponse)
def list_courses(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    keyword: str = Query(""),
    is_active: bool | None = Query(None, alias="isActive"),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CoursePageResponse:
    """列表：四个角色都可查询；非管理员只得到启用的模板，由 Service 判定。"""
    query = NamedQuery(keyword=keyword, is_active=is_active, paging=PageRequest(page=page, page_size=page_size))
    return CourseResponse.from_page(logic.courses.list_courses(actor, query))


@router.post("", response_model=CourseResponse)
def create_course(
    payload: CourseInputRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseResponse:
    """创建：仅管理员；名称与说明原样交给 Service 去空白并校验。"""
    data = CourseInput(
        name=payload.name,
        description=payload.description,
        kind=payload.kind,
        duration_minutes=payload.duration_minutes,
    )
    return CourseResponse.from_view(logic.courses.create_course(actor, data))


@router.post("/{course_id}/active", response_model=CourseResponse)
def set_course_active(
    course_id: BusinessId,
    payload: CourseActiveRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseResponse:
    """归档与恢复：仅管理员；目标状态与当前状态相同时 Service 返回当前模板，不写数据。"""
    view = logic.courses.set_course_active(actor, int(course_id), payload.is_active)
    return CourseResponse.from_view(view)


@router.put("/{course_id}", response_model=CourseResponse)
def update_course(
    course_id: BusinessId,
    payload: CourseInputRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseResponse:
    """编辑：仅管理员；完整提交名称、说明、类型与默认时长，归档的模板也能编辑。"""
    data = CourseInput(
        name=payload.name,
        description=payload.description,
        kind=payload.kind,
        duration_minutes=payload.duration_minutes,
    )
    return CourseResponse.from_view(logic.courses.update_course(actor, int(course_id), data))


@router.get("/{course_id}", response_model=CourseResponse)
def get_course(
    course_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> CourseResponse:
    """详情：四个角色都可查询；非管理员查归档的模板与查不存在的编号同样返回 404。"""
    return CourseResponse.from_view(logic.courses.get_course(actor, int(course_id)))
