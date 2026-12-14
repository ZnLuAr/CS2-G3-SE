"""站内通知的输入采集与结果展示；授权和事务由 Logic 与服务处理。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from src.logic.notification_logic import NotificationLogic
from src.models.contracts import Actor, NotificationQuery, Role
from src.ui.cli import formatters, prompts


class NotificationHandler:
    """采集通知筛选与编号，调用通知用例并展示固定 View。"""

    def __init__(
        self,
        logic: NotificationLogic,
        get_actor: Callable[[], Actor],
        *,
        timezone_name: str,
    ) -> None:
        """接收用例入口、当前身份回调及门店时区。"""
        self._logic = logic
        self._get_actor = get_actor
        self._timezone_name = timezone_name

    @property
    def current_role(self) -> Role:
        """取得菜单展示使用的当前角色，实际权限由服务复核。"""
        return self._get_actor().role

    def list_notifications(self) -> None:
        """按是否只看未读分页浏览本人通知；会员范围由服务按身份确定。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        query = NotificationQuery(unread_only=prompts.prompt_confirm("仅查看未读通知？"))
        browse_pages(
            lambda paging: self._logic.list_notifications(actor, replace(query, paging=paging)),
            lambda page: formatters.format_notifications(page, timezone_name=self._timezone_name),
        )

    def mark_read(self) -> None:
        """按通知编号标记本人一条通知已读；越权和不存在由服务统一处理。"""
        actor = self._get_actor()
        notification_id = prompts.prompt_int("通知编号（q 取消）：", minimum=1)
        view = self._logic.mark_read(actor, notification_id)
        print(formatters.format_notification(view, timezone_name=self._timezone_name))

    def mark_all_read(self) -> None:
        """确认后把本人全部未读通知标记已读；拒绝确认时不调用写用例。"""
        actor = self._get_actor()
        if not prompts.prompt_confirm("确认将全部未读通知标记已读？"):
            return
        result = self._logic.mark_all_read(actor)
        print(formatters.format_notification_read_result(result, timezone_name=self._timezone_name))
