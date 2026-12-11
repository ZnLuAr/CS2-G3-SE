"""通知路由：本人通知分页、单条标记已读与全部标记已读。

按合同 17.4 的 `/notifications` 路由族，把 HTTP 请求映射为 `NotificationLogic`
合同；仅会员可用——路由层不另设角色判断，由 `NotificationService` 复核身份并
在非会员或会员账号无关联档案时抛 `PermissionDenied`。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.logic import LogicBundle
from src.models.contracts import Actor, NotificationQuery, PageRequest
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    NotificationPageResponse,
    NotificationReadResultResponse,
    NotificationResponse,
)

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.post("/read-all", response_model=NotificationReadResultResponse)
def mark_all_notifications_read(
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> NotificationReadResultResponse:
    """把本人的全部未读通知标记为已读；允许角色：member（Service 判定）。"""
    return NotificationReadResultResponse.from_view(logic.notifications.mark_all_read(actor))


@router.get("", response_model=NotificationPageResponse)
def list_notifications(
    unread_only: bool = Query(False, alias="unreadOnly"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> NotificationPageResponse:
    """分页读取本人的通知，`unreadOnly=true` 时只返回未读；允许角色：member（Service 判定）。"""
    result = logic.notifications.list_notifications(
        actor,
        NotificationQuery(
            unread_only=unread_only,
            paging=PageRequest(page=page, page_size=page_size),
        ),
    )
    return NotificationResponse.from_page(result)


@router.post("/{notification_id}/read", response_model=NotificationResponse)
def mark_notification_read(
    notification_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> NotificationResponse:
    """把本人的一条通知标记为已读；重复标记返回当前结果；允许角色：member（Service 判定）。"""
    view = logic.notifications.mark_read(actor, int(notification_id))
    return NotificationResponse.from_view(view)
