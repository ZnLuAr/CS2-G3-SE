"""权益用例入口及会话、事务生命周期。

Logic 负责创建与关闭 Session、决定事务边界，并在作废事务提交成功后记操作日志；
查询入口只读不记日志。权限与业务规则在权益查询服务内校验，本层不直接操作 SQL。
作废按主键更新已存在的行，提交结果未知时异常带上记录编号供核实（合同 12.7.4）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import SQLAlchemyError

from src.db.connection import transaction
from src.errors import StorageError
from src.logging.events import Operation, log_success

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from datetime import date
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
        """按编号查询健身房卡详情；只读，使用短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._entitlement_query_service.get_gym_card(session, actor, gym_card_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询健身房卡失败") from exc

    def list_gym_cards(self, actor: Actor, query: GymCardQuery) -> Page[GymCardView]:
        """按条件分页查询健身房卡；只读，使用短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._entitlement_query_service.list_gym_cards(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询健身房卡列表失败") from exc

    def get_lesson_package(self, actor: Actor, lesson_package_id: int) -> LessonPackageView:
        """按编号查询私教课包详情；只读，使用短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._entitlement_query_service.get_lesson_package(session, actor, lesson_package_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询课包失败") from exc

    def list_lesson_packages(self, actor: Actor, query: LessonPackageQuery) -> Page[LessonPackageView]:
        """按条件分页查询私教课包；只读，使用短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._entitlement_query_service.list_lesson_packages(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询课包列表失败") from exc

    def get_gym_membership(self, actor: Actor, member_id: int, business_date: date | None = None) -> GymMembershipView:
        """查询会员在给定业务日期的入场资格；只读，使用短事务。

        业务日期为空时由服务按门店时区取当天。
        """
        try:
            with self._session_factory() as session, transaction(session):
                return self._entitlement_query_service.get_gym_membership(
                    session, actor, member_id, business_date,
                )
        except SQLAlchemyError as exc:
            raise StorageError("查询会员资格失败") from exc

    def void_gym_card(self, actor: Actor, gym_card_id: int) -> GymCardView:
        """管理员作废健身房卡。单事务提交，失败转 StorageError；
        提交成功后记 gym_card.void；提交结果未知时带上卡编号供核实。
        """
        result = None
        try:
            with self._session_factory() as session, transaction(session, record_id=gym_card_id):
                result = self._entitlement_query_service.void_gym_card(session, actor, gym_card_id)
        except SQLAlchemyError as exc:
            raise StorageError("作废健身房卡失败") from exc
        log_success(Operation.GYM_CARD_VOID.value, actor_id=actor.account_id, result_id=result.id)
        return result

    def void_lesson_package(self, actor: Actor, lesson_package_id: int) -> LessonPackageView:
        """管理员作废私教课包。单事务提交，失败转 StorageError；
        提交成功后记 lesson_package.void；提交结果未知时带上课包编号供核实。
        """
        result = None
        try:
            with self._session_factory() as session, transaction(session, record_id=lesson_package_id):
                result = self._entitlement_query_service.void_lesson_package(session, actor, lesson_package_id)
        except SQLAlchemyError as exc:
            raise StorageError("作废课包失败") from exc
        log_success(Operation.LESSON_PACKAGE_VOID.value, actor_id=actor.account_id, result_id=result.id)
        return result
