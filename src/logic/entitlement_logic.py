"""权益用例入口：查询只读打开会话，作废在事务内提交并记审计日志。"""

from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import SQLAlchemyError

from src.db.connection import transaction
from src.errors import StorageError
from src.logging import Operation, Outcome, log_event
from src.logging.events import report_log_failure

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from src.models.contracts import (
        Actor,
        GymCardQuery,
        GymCardView,
        GymMembershipView,
        LessonPackageQuery,
        LessonPackageView,
        Page,
    )
    from src.services.entitlement_query_service import EntitlementQueryService


class EntitlementLogic:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        entitlement_query_service: EntitlementQueryService,
    ) -> None:
        self._session_factory = session_factory
        self._entitlement_query_service = entitlement_query_service

    def get_gym_card(self, actor: Actor, gym_card_id: int) -> GymCardView:
        """查询单张健身房卡；只读会话，不改数据。"""
        try:
            with self._session_factory() as session:
                return self._entitlement_query_service.get_gym_card(
                    session, actor, gym_card_id
                )
        except SQLAlchemyError as exc:
            raise StorageError("查询健身房卡失败") from exc

    def list_gym_cards(self, actor: Actor, query: GymCardQuery) -> Page[GymCardView]:
        """按筛选条件分页查询健身房卡；只读会话。"""
        try:
            with self._session_factory() as session:
                return self._entitlement_query_service.list_gym_cards(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询健身房卡列表失败") from exc

    def get_gym_membership(self, actor: Actor, member_id: int, business_date: date | None = None) -> GymMembershipView:
        """查询会员资格；日期为空时由服务取门店当天。"""
        try:
            with self._session_factory() as session:
                return self._entitlement_query_service.get_gym_membership(
                    session, actor, member_id, business_date
                )
        except SQLAlchemyError as exc:
            raise StorageError("查询会员资格失败") from exc

    def void_gym_card(self, actor: Actor, gym_card_id: int) -> GymCardView:
        """作废健身房卡；事务内锁卡写入，提交后记 audit 日志。"""
        result = None
        try:
            with self._session_factory() as session:
                with transaction(session, record_id=gym_card_id):
                    result = self._entitlement_query_service.void_gym_card(
                        session, actor, gym_card_id
                    )
        except SQLAlchemyError as exc:
            raise StorageError("作废健身房卡失败") from exc
        _log_operation(Operation.GYM_CARD_VOID, actor, result.id)
        return result

    def get_lesson_package(self, actor: Actor, lesson_package_id: int) -> LessonPackageView:
        raise NotImplementedError

    def list_lesson_packages(self, actor: Actor, query: LessonPackageQuery) -> Page[LessonPackageView]:
        raise NotImplementedError



    def void_lesson_package(self, actor: Actor, lesson_package_id: int) -> LessonPackageView:
        raise NotImplementedError


def _log_operation(operation: Operation, actor: Actor, result_id: int) -> None:
    """提交成功后写操作日志；日志失败不退化作废，输出固定提示。"""
    try:
        log_event(
            logging.INFO,
            operation=operation.value,
            outcome=Outcome.SUCCESS.value,
            actor_id=actor.account_id,
            result_id=result_id,
        )
    except Exception as exc:  # noqa: BLE001 - 日志失败不能影响已提交的业务
        report_log_failure(exc)
