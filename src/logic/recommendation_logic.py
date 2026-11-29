"""标签与推荐用例入口、会话与事务生命周期，以及推荐快照刷新系统入口。"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import SQLAlchemyError

from src.db.connection import transaction
from src.errors import StorageError
from src.logging import Operation, Outcome, log_event
from src.logging.events import report_log_failure
from src.services.recommendation_snapshot import (
    SNAPSHOT_MAX_AGE, RecommendationSnapshotStore, build_recommendation_snapshot,
)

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
    from src.models.recommendation import RecommendationSource
    from src.services.recommendation_service import RecommendationService

TAG_ADD_OPERATION = Operation.COURSE_TAG_ADD.value
TAG_REMOVE_OPERATION = Operation.COURSE_TAG_REMOVE.value
REFRESH_OPERATION = Operation.RECOMMENDATION_REFRESH.value


def _log_success(operation: str, *, actor_id: int, result_id: int | None) -> None:
    """记录已提交操作的成功日志；日志故障只输出固定提示，不改变业务结果。"""
    try:
        log_event(
            logging.INFO, operation=operation, outcome=Outcome.SUCCESS.value,
            actor_id=actor_id, result_id=result_id,
        )
    except Exception as exc:
        report_log_failure(operation, exc)


def _log_failure(operation: str, error: Exception) -> None:
    """记录系统入口的失败日志，只含操作名和异常类型；日志故障不改变业务结果。"""
    try:
        log_event(logging.ERROR, operation=operation, outcome=Outcome.FAILED.value, error=error)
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
        """用短事务读取推荐：身份复核、快照读取与实时过滤都在服务内完成，退出时释放会话。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._recommendation_service.recommend_courses(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询课程推荐失败") from exc

    def refresh_snapshot(self) -> None:
        """系统入口：消费刷新请求或检查10分钟期限，再读取独立一致性快照。

        关闭读取 Session 后纯计算并一次替换共享快照；失败保留旧快照、再次申请刷新，
        记录脱敏日志并传播 StorageError/ResourceError。用户请求只读完整快照。
        没有刷新请求且快照未满 10 分钟时直接返回，不访问数据库。
        """
        requested = self._snapshots.take_refresh_request()
        current = self._snapshots.current()
        as_of = datetime.now(timezone.utc)
        if not requested and current is not None and current.generated_at + SNAPSHOT_MAX_AGE > as_of:
            return
        try:
            snapshot = build_recommendation_snapshot(self._read_source(as_of))
        except Exception as exc:
            self._snapshots.request_refresh()
            _log_failure(REFRESH_OPERATION, exc)
            raise
        self._snapshots.replace(snapshot)

    def _read_source(self, as_of: datetime) -> RecommendationSource:
        """用独立短事务读取快照输入，退出事务和会话后再交给纯计算。"""
        with self._session_factory() as session, transaction(session):
            try:
                return self._recommendation_service.load_snapshot_source(session, as_of)
            except SQLAlchemyError as exc:
                raise StorageError("读取推荐快照输入失败") from exc
