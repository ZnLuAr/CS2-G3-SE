"""课程标签维护与课程推荐领域服务。"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import TYPE_CHECKING

from src.db.recommendation_repo import RecommendationRepository
from src.errors import InvalidInputError, NotFoundError, PermissionDenied
from src.models.contracts import CourseTagInput, CourseTagRemovalView, PageRequest
from src.models.recommendation import RecommendationSource
from src.services.recommendation_snapshot import RecommendationSnapshotStore

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.orm import Session
    from src.models.contracts import (
        Actor,
        CourseTagView,
        Page,
        RecommendationQuery,
        RecommendedCourseView,
    )
    from src.services.auth_service import AuthService

# 与 course_tags 表的 ck_course_tags_format 一致：小写 ASCII 标识符，首字符为字母。
_TAG_PATTERN = re.compile(r"[a-z][a-z0-9_-]{0,31}")


def _positive_id(value: int, label: str) -> None:
    if type(value) is not int or not 1 <= value <= 2**63 - 1:
        raise InvalidInputError(f"{label}必须是有效的正整数")


def _tag(value: str) -> str:
    if not isinstance(value, str):
        raise InvalidInputError("标签必须是字符串")
    tag = value.strip()
    if not _TAG_PATTERN.fullmatch(tag):
        raise InvalidInputError("标签须为 1～32 位小写字母、数字、下划线或短横线，并以字母开头")
    return tag


def _check_paging(paging: PageRequest) -> None:
    if not isinstance(paging, PageRequest):
        raise InvalidInputError("分页参数格式不正确")
    if (
        type(paging.page) is not int or not 1 <= paging.page <= 2**63 - 1
        or type(paging.page_size) is not int or not 1 <= paging.page_size <= 100
    ):
        raise InvalidInputError("分页参数必须是正整数，每页条数须在 1 至 100 之间")
    if (paging.page - 1) * paging.page_size > 2**63 - 1:
        raise InvalidInputError("分页位置超出数据库可用范围")


class RecommendationService:
    """标签与推荐领域接口；共用身份服务和进程内快照。

    actor 来自可信登录会话，方法仍须通过 AuthService.verify_actor 复核。
    业务方法共用传入 Session，由调用方 Logic 提交或回滚。
    """

    def __init__(self, auth_service: AuthService, snapshots: RecommendationSnapshotStore) -> None:
        self._auth_service = auth_service
        self._snapshots = snapshots

    def load_snapshot_source(
        self, session: Session, as_of: datetime,
    ) -> RecommendationSource:
        """系统用例在同一 Session/as_of 下读取课程、行为和标签，不写数据。

        返回不可变 RecommendationSource，SQL 失败抛 StorageError；当前仅占位。
        计算与发布由 RecommendationLogic 在读取会话关闭后执行。
        """
        raise NotImplementedError("推荐快照输入读取尚未实现")

    def add_course_tag(
        self, session: Session, actor: Actor, data: CourseTagInput,
    ) -> CourseTagView:
        """管理员为课程模板新增标签。

        course_id 须为正整数；tag 去首尾空白后须匹配 1～32 位小写 ASCII 标识符且以字母开头，
        否则抛 InvalidInputError，不写入记录。非管理员抛 PermissionDenied。
        先以锁定当前读锁住课程模板，课程不存在抛 NotFoundError；再插入 course_tags，
        唯一约束冲突抛 ConflictError，原标签记录保持不变。
        返回：CourseTagView。数据变更由调用方 Logic 在本次事务中提交，提交后申请推荐快照刷新。
        """
        if not isinstance(data, CourseTagInput):
            raise InvalidInputError("课程标签输入格式不正确")
        _positive_id(data.course_id, "课程编号")
        data = replace(data, tag=_tag(data.tag))
        actor = self._auth_service.verify_actor(session, actor)
        if actor.role != "admin":
            raise PermissionDenied("只有管理员可以维护课程标签")
        repo = RecommendationRepository(session)
        if repo.lock_course(data.course_id) is None:
            raise NotFoundError("课程不存在")
        return repo.add_tag(data)

    def remove_course_tag(
        self, session: Session, actor: Actor, course_id: int, tag: str,
    ) -> CourseTagRemovalView:
        """管理员移除课程模板上的指定标签。

        course_id 与 tag 的校验同 add_course_tag；非管理员抛 PermissionDenied。
        先锁定课程模板，课程不存在抛 NotFoundError；标签不存在时返回 removed=False，
        重复删除得到相同结果，不抛异常。
        返回：CourseTagRemovalView。数据变更由调用方 Logic 提交，实际删除后申请推荐快照刷新。
        """
        _positive_id(course_id, "课程编号")
        tag = _tag(tag)
        actor = self._auth_service.verify_actor(session, actor)
        if actor.role != "admin":
            raise PermissionDenied("只有管理员可以维护课程标签")
        repo = RecommendationRepository(session)
        if repo.lock_course(course_id) is None:
            raise NotFoundError("课程不存在")
        return CourseTagRemovalView(course_id=course_id, tag=tag, removed=repo.remove_tag(course_id, tag))

    def list_course_tags(
        self, session: Session, actor: Actor, course_id: int, paging: PageRequest,
    ) -> Page[CourseTagView]:
        """按课程分页读取标签，按 tag 升序稳定排序，总数与当前页使用同一课程范围。

        已复核身份的任意角色均可查询；课程不存在抛 NotFoundError，分页参数非法抛 InvalidInputError。
        返回：Page[CourseTagView]。不写数据。
        """
        _positive_id(course_id, "课程编号")
        _check_paging(paging)
        self._auth_service.verify_actor(session, actor)
        repo = RecommendationRepository(session)
        if repo.get_course(course_id) is None:
            raise NotFoundError("课程不存在")
        return repo.list_course_tags(course_id, paging)

    def recommend_courses(
        self, session: Session, actor: Actor, query: RecommendationQuery,
    ) -> Page[RecommendedCourseView]:
        """会员查本人、前台管理员查目标会员，top_n为1至20，返回推荐Page。

        使用完整只读快照并以当前Session过滤课程与课次；角色拒绝抛PermissionDenied，
        目标不可见抛NotFoundError，快照不可用降级空Page并记录错误。当前仅占位。
        """
        raise NotImplementedError
