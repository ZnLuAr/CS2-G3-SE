"""标签与推荐用例入口、会话与事务生命周期，以及推荐快照刷新系统入口。"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import SQLAlchemyError

from src.db.connection import transaction
from src.errors import StorageError
from src.logging import Outcome, log_event
from src.logging.events import report_log_failure
from src.services.recommendation_snapshot import RecommendationSnapshotStore

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from src.models.contracts import (
        Actor,
        CourseTagInput,
        CourseTagRemovalView,
        CourseTagView,
        Page,
        PageRequest,
        RecommendationQuery,
        RecommendedCourseView,
    )
    from src.services.recommendation_service import RecommendationService

TAG_ADD_OPERATION = "course_tag.add"
TAG_REMOVE_OPERATION = "course_tag.remove"


def _log_success(operation: str, *, actor_id: int, result_id: int | None) -> None:
    """记录已提交操作的成功日志；日志故障只输出固定提示，不改变业务结果。"""
    try:
        log_event(
            logging.INFO, operation=operation, outcome=Outcome.SUCCESS.value,
            actor_id=actor_id, result_id=result_id,
        )
    except Exception as exc:
        report_log_failure(operation, exc)


class RecommendationLogic:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        recommendation_service: RecommendationService,
        snapshots: RecommendationSnapshotStore,
    ) -> None:
        self._session_factory = session_factory
        self._recommendation_service = recommendation_service
        self._snapshots = snapshots

    def add_course_tag(self, actor: Actor, data: CourseTagInput) -> CourseTagView:
        """提交一次标签新增；失败回滚，提交后申请推荐快照刷新。"""
        try:
            with self._session_factory() as session, transaction(session):
                result = self._recommendation_service.add_course_tag(session, actor, data)
        except SQLAlchemyError as exc:
            raise StorageError("保存课程标签失败") from exc
        self._snapshots.request_refresh()
        _log_success(TAG_ADD_OPERATION, actor_id=actor.account_id, result_id=result.course_id)
        return result

    def remove_course_tag(self, actor: Actor, course_id: int, tag: str) -> CourseTagRemovalView:
        """提交一次标签删除；失败回滚，实际删除后申请推荐快照刷新。"""
        try:
            with self._session_factory() as session, transaction(session):
                result = self._recommendation_service.remove_course_tag(session, actor, course_id, tag)
        except SQLAlchemyError as exc:
            raise StorageError("删除课程标签失败") from exc
        if result.removed:
            self._snapshots.request_refresh()
        _log_success(TAG_REMOVE_OPERATION, actor_id=actor.account_id, result_id=course_id)
        return result

    def list_course_tags(self, actor: Actor, course_id: int, paging: PageRequest) -> Page[CourseTagView]:
        """用短事务读取指定课程的标签分页，退出时释放身份锁和会话。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._recommendation_service.list_course_tags(session, actor, course_id, paging)
        except SQLAlchemyError as exc:
            raise StorageError("查询课程标签失败") from exc

    def recommend_courses(self, actor: Actor, query: RecommendationQuery) -> Page[RecommendedCourseView]:
        raise NotImplementedError

    def refresh_snapshot(self) -> None:
        """系统入口：消费刷新请求或检查10分钟期限，再读取独立一致性快照。

        关闭读取 Session 后纯计算并一次替换共享快照；失败保留旧快照、再次申请刷新，
        传播 StorageError/ResourceError。用户请求只读完整快照。当前业务编排仅占位。
        """
        raise NotImplementedError
