"""权益路由：健身卡与课包的列表、详情、作废。

按合同 17.4 的 `/gym-cards` 与 `/lesson-packages` 路由族，把 HTTP 请求映射为
`EntitlementLogic` 合同；权限、输入校验和事务由 Service 与 Logic 完成。
允许角色写进各路由 docstring，判定在 Service。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.logic import LogicBundle
from src.models.contracts import (
    Actor,
    EntitlementOriginKind,
    GymCardKind,
    GymCardQuery,
    GymCardStatus,
    LessonPackageQuery,
    LessonPackageStatus,
    PageRequest,
)
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    CourseSessionDate,
    GymCardPageResponse,
    EntitlementGymCardResponse,
    LessonPackagePageResponse,
    EntitlementLessonPackageResponse,
    gym_card_from_view,
)

gym_cards_router = APIRouter(prefix="/api/gym-cards", tags=["gym-cards"])
lesson_packages_router = APIRouter(prefix="/api/lesson-packages", tags=["lesson-packages"])

@gym_cards_router.get("", response_model=GymCardPageResponse)
def list_gym_cards(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
    member_id: Annotated[BusinessId | None, Query(alias="memberId")] = None,
    kind: Annotated[GymCardKind | None, Query()] = None,
    status: Annotated[GymCardStatus | None, Query()] = None,
    origin_kind: Annotated[EntitlementOriginKind | None, Query(alias="originKind")] = None,
    valid_on: Annotated[CourseSessionDate | None, Query(alias="validOn")] = None,
    expires_before: Annotated[CourseSessionDate | None, Query(alias="expiresBefore")] = None,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GymCardPageResponse:
    """健身卡列表：按会员、种类、状态、来源与日期条件分页查询。

    允许角色：member（`memberId` 条件被 Service 收敛到本人）、receptionist、admin
    （教练 403；数据范围在 Service 判定）。
    """
    result = logic.entitlements.list_gym_cards(
        actor,
        GymCardQuery(
            member_id=None if member_id is None else int(member_id),
            kind=kind,
            status=status,
            origin_kind=origin_kind,
            valid_on=valid_on,
            expires_before=expires_before,
            paging=PageRequest(page=page, page_size=page_size),
        ),
    )
    return GymCardPageResponse.from_page(result)

@gym_cards_router.get("/{gym_card_id}", response_model=EntitlementGymCardResponse)
def get_gym_card(
    gym_card_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> EntitlementGymCardResponse:
    """健身卡详情：期限卡显示有效期窗口，次卡显示剩余入场次数与来源。

    允许角色：member（仅本人卡）、receptionist、admin；403：当前角色无权
    查看（含教练）；404：卡不存在或会员查他人的卡（Service 判定，不泄露存在性）。
    """

    return gym_card_from_view(logic.entitlements.get_gym_card(actor, int(gym_card_id)))

@gym_cards_router.post("/{gym_card_id}/void", response_model=EntitlementGymCardResponse)
def void_gym_card(
    gym_card_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> EntitlementGymCardResponse:
    """作废健身卡：无请求体；自然幂等（重复作废返回当前结果），历史记录保留。

    允许角色：admin；403：当前角色无权作废；404：卡不存在。提交结果未知
    时按路径里的卡编号重读详情比对 `status` 核实。
    """

    return gym_card_from_view(logic.entitlements.void_gym_card(actor, int(gym_card_id)))

@lesson_packages_router.get("", response_model=LessonPackagePageResponse)
def list_lesson_packages(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
    member_id: Annotated[BusinessId | None, Query(alias="memberId")] = None,
    status: Annotated[LessonPackageStatus | None, Query()] = None,
    valid_on: Annotated[CourseSessionDate | None, Query(alias="validOn")] = None,
    expires_before: Annotated[CourseSessionDate | None, Query(alias="expiresBefore")] = None,
    available_lessons_at_most: Annotated[int | None, Query(alias="availableLessonsAtMost", ge=0)] = None,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> LessonPackagePageResponse:
    """课包列表：按会员、状态、日期与可用课节上限分页查询。

    允许角色：member（`memberId` 条件被 Service 收敛到本人）、receptionist、admin
    （教练 403：当前角色无权查看；数据范围在 Service 判定）。
    """
    result = logic.entitlements.list_lesson_packages(
        actor,
        LessonPackageQuery(
            member_id=None if member_id is None else int(member_id),
            status=status,
            valid_on=valid_on,
            expires_before=expires_before,
            available_lessons_at_most=available_lessons_at_most,
            paging=PageRequest(page=page, page_size=page_size),
        ),
    )
    return EntitlementLessonPackageResponse.from_page(result)

@lesson_packages_router.get("/{lesson_package_id}", response_model=EntitlementLessonPackageResponse)
def get_lesson_package(
    lesson_package_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> EntitlementLessonPackageResponse:
    """课包详情：总课节、剩余与占用（可用课节由服务端算好输出）和有效期。

    允许角色：member（仅本人课包）、receptionist、admin；403：当前角色无权
    查看（含教练）；404：课包不存在或会员查他人的课包（Service 判定，不泄露存在性）。
    """
    return EntitlementLessonPackageResponse.from_view(
        logic.entitlements.get_lesson_package(actor, int(lesson_package_id))
    )

@lesson_packages_router.post("/{lesson_package_id}/void", response_model=EntitlementLessonPackageResponse)
def void_lesson_package(
    lesson_package_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> EntitlementLessonPackageResponse:
    """作废课包：无请求体；自然幂等（重复作废返回当前结果）。

    允许角色：admin；403：当前角色无权作废；404：课包不存在。课包尚有预约
    占用的课节或存在未结束的预约时，Service 抛 409 并附拒绝原因；提交结果
    未知时按路径里的课包编号重读详情比对 `status` 核实。
    """
    return EntitlementLessonPackageResponse.from_view(
        logic.entitlements.void_lesson_package(actor, int(lesson_package_id))
    )
