"""账号管理路由：列表、创建、详情、停用恢复与档案关联移交。

按合同 17.4 的 `/accounts` 路由族，把 HTTP 请求映射为 `AuthLogic`
合同；仅管理员可用，权限由 Service 校验，路由层不重复角色判断。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.errors.business import InvalidInputError
from src.logic import LogicBundle
from src.models.contracts import (
    AccountInput,
    Actor,
    CoachAccountLinkInput,
    MemberAccountLinkInput,
    NamedQuery,
    PageRequest,
    Role,
)
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    AccountActiveRequest,
    AccountCreateRequest,
    AccountLinkRequest,
    AccountPageResponse,
    AccountResponse,
    BusinessId,
)

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


@router.get("", response_model=AccountPageResponse)
def list_accounts(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    keyword: str = Query(""),
    is_active: bool | None = Query(None, alias="isActive"),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> AccountPageResponse:
    """查询账号列表；仅管理员（Service 校验）。"""
    result = logic.auth.list_accounts(
        actor,
        NamedQuery(
            keyword=keyword,
            is_active=is_active,
            paging=PageRequest(page=page, page_size=page_size),
        ),
    )
    return AccountResponse.from_page(result)


@router.post("", response_model=AccountResponse)
def create_account(
    payload: AccountCreateRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> AccountResponse:
    """创建账号；仅管理员（Service 校验）。"""
    view = logic.auth.create_account(
        actor,
        AccountInput(
            username=payload.username,
            password=payload.password.get_secret_value(),
            role=payload.role,
        ),
    )
    return AccountResponse.from_view(view)


@router.post("/{account_id}/active", response_model=AccountResponse)
def set_account_active(
    account_id: BusinessId,
    payload: AccountActiveRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> AccountResponse:
    """停用或恢复账号；仅管理员（Service 校验）。"""
    view = logic.auth.set_account_active(actor, int(account_id), payload.is_active)
    return AccountResponse.from_view(view)


@router.post("/{account_id}/profile-link", response_model=AccountResponse)
def link_account_profile(
    account_id: BusinessId,
    payload: AccountLinkRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> AccountResponse:
    """首次关联档案；仅管理员（Service 校验）。"""
    if (payload.member_id is None) == (payload.coach_id is None):
        raise InvalidInputError("memberId 与 coachId 必须恰好提供一个")
    if payload.member_id is not None:
        view = logic.auth.link_member(
            actor,
            MemberAccountLinkInput(account_id=int(account_id), member_id=int(payload.member_id)),
        )
    else:
        view = logic.auth.link_coach(
            actor,
            CoachAccountLinkInput(account_id=int(account_id), coach_id=int(payload.coach_id)),
        )
    return AccountResponse.from_view(view)


@router.put("/{account_id}/profile-link", response_model=AccountResponse)
def relink_account_profile(
    account_id: BusinessId,
    payload: AccountLinkRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> AccountResponse:
    """移交档案关联；仅管理员（Service 校验）。"""
    if (payload.member_id is None) == (payload.coach_id is None):
        raise InvalidInputError("memberId 与 coachId 必须恰好提供一个")
    if payload.member_id is not None:
        view = logic.auth.relink_member(actor, int(account_id), int(payload.member_id))
    else:
        view = logic.auth.relink_coach(actor, int(account_id), int(payload.coach_id))
    return AccountResponse.from_view(view)


@router.get("/{account_id}", response_model=AccountResponse)
def get_account(
    account_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> AccountResponse:
    """查询账号详情；仅管理员（Service 校验）。"""
    return AccountResponse.from_view(logic.auth.get_account(actor, int(account_id)))
