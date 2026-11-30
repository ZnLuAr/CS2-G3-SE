"""通知用例入口及会话、事务生命周期。"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import SQLAlchemyError

from src.db.connection import transaction
from src.db.notification_repo import NOTIFICATION_READ_KEY
from src.errors import OutcomeUnknownError, StorageError
from src.logging import Operation, Outcome, log_event
from src.logging.events import report_log_failure

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from src.models.contracts import (
        Actor,
        NotificationQuery,
        NotificationReadResultView,
        NotificationView,
        Page,
    )
    from src.services.notification_service import NotificationService


def _log_success(operation: Operation, *, actor_id: int, result_id: int | None) -> None:
    """记录已提交操作的成功日志；日志故障只输出固定提示，不改变业务结果。"""
    try:
        log_event(
            logging.INFO, operation=operation.value, outcome=Outcome.SUCCESS.value,
            actor_id=actor_id, result_id=result_id,
        )
    except Exception as exc:
        report_log_failure(operation.value, exc)


class NotificationLogic:
    """为每个用例创建独立 Session；身份复核、权限和数据范围由服务完成。"""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        notification_service: NotificationService,
    ) -> None:
        self._session_factory = session_factory
        self._notification_service = notification_service

    def list_notifications(self, actor: Actor, query: NotificationQuery) -> Page[NotificationView]:
        """在同一快照内读取本人通知总数和当前页，退出时释放身份锁和会话。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._notification_service.list_notifications(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询通知失败") from exc

    def mark_read(self, actor: Actor, notification_id: int) -> NotificationView:
        """提交一次已读标记；失败回滚，提交未知时附上通知编号供再次查询核实。

        重复标记返回当前 View，因此核实方式是用同一编号再调用本方法。
        成功日志只在本事务实际写入已读时刻时记录一次，依据是仓储写入时在 session.info 留下的标记。"""
        result = None
        try:
            with self._session_factory() as session:
                try:
                    with transaction(session):
                        result = self._notification_service.mark_read(session, actor, notification_id)
                except OutcomeUnknownError as exc:
                    if result is not None:
                        exc.record_id = result.id
                    raise
                if session.info.pop(NOTIFICATION_READ_KEY, None) and result is not None:
                    _log_success(Operation.NOTIFICATION_READ, actor_id=actor.account_id, result_id=result.id)
        except SQLAlchemyError as exc:
            raise StorageError("标记通知已读失败") from exc
        return result

    def mark_all_read(self, actor: Actor) -> NotificationReadResultView:
        """提交一次全部已读；失败回滚，提交结果未知时由会员重新查询未读数核实。

        实际更新数大于 0 时记录一次成功日志；没有未读通知时不记。"""
        try:
            with self._session_factory() as session, transaction(session):
                result = self._notification_service.mark_all_read(session, actor)
        except SQLAlchemyError as exc:
            raise StorageError("标记全部通知已读失败") from exc
        if result.updated_count > 0:
            _log_success(Operation.NOTIFICATION_READ_ALL, actor_id=actor.account_id, result_id=None)
        return result
