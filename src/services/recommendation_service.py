"""课程标签维护与课程推荐领域服务。"""

from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy.exc import SQLAlchemyError

from src.db.recommendation_repo import RecommendationRepository
from src.errors import InvalidInputError, NotFoundError, PermissionDenied, ResourceError, StorageError
from src.logging import Operation, Outcome, log_event
from src.logging.events import report_log_failure
from src.models.contracts import (
    CourseTagInput, CourseTagRemovalView, Page, PageRequest, RecommendationQuery, RecommendedCourseView,
)
from src.models.recommendation import RecommendationSignal, RecommendationSource
from src.services.recommendation_snapshot import SNAPSHOT_MAX_AGE, RecommendationSnapshotStore

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from src.models.contracts import Actor, CourseTagView, SessionView
    from src.services.auth_service import AuthService

# 与 course_tags 表的 ck_course_tags_format 一致：小写 ASCII 标识符，首字符为字母。
_TAG_PATTERN = re.compile(r"[a-z][a-z0-9_-]{0,31}")
# 每个会员在一个课程模板上的信号只计一次：已完成 1.0，已签到未完成 0.5；其他状态不产生信号。
_SIGNAL_WEIGHTS: dict[str, float] = {"completed": 1.0, "checked_in": 0.5}
# 每门推荐课程最多附带的可约课次数。
UPCOMING_SESSIONS = 3
# 理由里写出具体课程或人数所需的最小样本数；不足时只给不含数字的通用说明。
MIN_SHARED_MEMBERS = 3
QUERY_OPERATION = Operation.RECOMMENDATION_QUERY.value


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

        as_of 须带时区，按 UTC 比较；仓储返回 as_of 之前的预约状态元组，
        本方法按状态换成行为权重（completed 为 1.0，checked_in 为 0.5，其余不产生信号），
        同一会员在同一课程上只保留最高权重。
        返回不可变 RecommendationSource；as_of 非法抛 InvalidInputError，SQL 失败抛 StorageError。
        计算与发布由 RecommendationLogic 在读取会话关闭后执行。
        """
        if not isinstance(as_of, datetime) or as_of.tzinfo is None or as_of.utcoffset() is None:
            raise InvalidInputError("快照时刻必须带时区")
        as_of = as_of.astimezone(timezone.utc)
        repo = RecommendationRepository(session)
        try:
            courses = repo.list_courses()
            behaviors = repo.list_behaviors(as_of)
            tags = repo.list_tags()
        except SQLAlchemyError as exc:
            raise StorageError("读取推荐快照输入失败") from exc
        weights: dict[tuple[int, int], float] = {}
        for member_id, course_id, status in behaviors:
            weight = _SIGNAL_WEIGHTS.get(status, 0.0)
            if weight > weights.get((member_id, course_id), 0.0):
                weights[(member_id, course_id)] = weight
        signals = tuple(
            RecommendationSignal(member_id=member_id, course_id=course_id, weight=weight)
            for (member_id, course_id), weight in sorted(weights.items())
        )
        return RecommendationSource(as_of=as_of, courses=courses, signals=signals, tags=tags)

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
        """会员查本人、前台和管理员查指定会员，top_n 取 1～20，返回推荐 Page。

        query.member_id 须为正整数，top_n 须为 1～20 的整数，否则抛 InvalidInputError。
        教练抛 PermissionDenied；会员查询他人或前台、管理员指定的会员不存在抛 NotFoundError。
        排序使用进程内快照：候选为启用课程，排除快照历史和数据库中已预约、已候补或已完成的课程，
        再按请求时刻的课次余量只保留有可约课次的课程；每项最多附 3 个按 (starts_at, id) 升序的可约课次。
        结果按 (score DESC, course_id ASC) 排序取前 top_n 项，page=1、page_size=top_n，
        total 为可推荐课程总数。快照不可用时返回空 Page 并记录系统错误；快照过期时申请刷新并继续使用。
        SQL 失败抛 StorageError。不写数据。
        """
        if not isinstance(query, RecommendationQuery):
            raise InvalidInputError("推荐查询格式不正确")
        _positive_id(query.member_id, "会员编号")
        if type(query.top_n) is not int or not 1 <= query.top_n <= 20:
            raise InvalidInputError("推荐数量必须是 1～20 的整数")
        actor = self._auth_service.verify_actor(session, actor)
        if actor.role == "coach":
            raise PermissionDenied("教练不能查询课程推荐")
        repo = RecommendationRepository(session)
        if actor.role == "member":
            if actor.member_id != query.member_id:
                raise NotFoundError("会员不存在或不可见")
        elif not repo.member_exists(query.member_id):
            raise NotFoundError("会员不存在或不可见")
        snapshot = self._snapshots.current()
        if snapshot is None:
            _log_system_error(actor.account_id, ResourceError("推荐快照不可用"))
            return Page(items=[], total=0, page=1, page_size=query.top_n)
        as_of = datetime.now(timezone.utc)
        if snapshot.generated_at + SNAPSHOT_MAX_AGE <= as_of:
            self._snapshots.request_refresh()
        try:
            courses = repo.list_courses()
            excluded = set(repo.list_excluded_course_ids(query.member_id))
            sessions = repo.list_upcoming_sessions(as_of, limit=UPCOMING_SESSIONS)
        except SQLAlchemyError as exc:
            raise StorageError("读取课程推荐数据失败") from exc
        return _rank(snapshot, courses, excluded, sessions, query.member_id, query.top_n)


def _log_system_error(actor_id: int, error: Exception) -> None:
    """记录快照不可用的系统错误，只含操作名、账号编号和异常；日志故障不改变业务结果。"""
    try:
        log_event(
            logging.ERROR, operation=QUERY_OPERATION, outcome=Outcome.FAILED.value,
            actor_id=actor_id, error=error,
        )
    except Exception as exc:
        report_log_failure(QUERY_OPERATION, exc)


def _popular_reason(count: int) -> str:
    if count >= MIN_SHARED_MEMBERS:
        return f"{count} 位会员已完成的热门课程"
    return "暂无足够偏好信号，按热门程度推荐"


def _cooccurrence_reason(snapshot, names, history, course_id) -> str:
    """取共同会员最多的历史课程生成理由；样本不足时只给通用偏好说明。"""
    def shared_with(history_id):
        return snapshot.cooccurrence.get(history_id, {}).get(course_id, 0)

    best = max(
        (history_id for history_id, _ in history),
        key=lambda history_id: (shared_with(history_id), -history_id),
    )
    if shared_with(best) >= MIN_SHARED_MEMBERS:
        return f"常上《{names[best]}》的会员也约了《{names[course_id]}》"
    return "与您上过的课程相似"


def _tag_reason(snapshot, profile, course_id) -> str:
    matched = sorted(
        (tag for tag in snapshot.course_tags.get(course_id, ()) if profile[tag] > 0),
        key=lambda tag: (-profile[tag], tag),
    )
    return f"与您上过的课程标签相近（{'、'.join(matched[:3])}）"


def _tier(scores: dict[int, float], base: float, span: float, reason) -> list[tuple[float, str, int]]:
    """把一层候选的信号计数换算成 base + span × 计数 / 层内最大值，并附上理由。"""
    top = max(scores.values(), default=0)
    return [
        (base + span * count / top, reason(course_id), course_id)
        for course_id, count in scores.items() if count > 0
    ]


def _rank(snapshot, courses, excluded, sessions, member_id, top_n) -> Page[RecommendedCourseView]:
    """按快照给候选课程打分并生成理由；分数统一归一到 0～1，分层为共现、标签、热门。

    有历史的会员：共现层 0.5 + 0.5 × 共现人数 / 层内最大值，标签层 0.25 + 0.25 × 标签重合 / 层内最大值，
    热门层 0.25 × 已完成人数 / 层内最大值；没有历史的新会员直接按已完成人数 / 最大值排序。
    没有任何信号的候选不进入结果。
    """
    names = {course.id: course.name for course in courses}
    history = snapshot.member_weights.get(member_id, ())
    history_ids = {course_id for course_id, _ in history}
    upcoming: dict[int, list[SessionView]] = {}
    for view in sessions:
        upcoming.setdefault(view.course.id, []).append(view)
    # 上过的课程即使预约已被更正为取消（实时排除集合里没有它），在快照刷新前也不再推荐。
    rest = [
        course.id for course in courses
        if course.is_active and course.id not in history_ids and course.id not in excluded
        and upcoming.get(course.id)
    ]
    scored: list[tuple[float, str, int]] = []
    if history:
        shared = {
            course_id: sum(snapshot.cooccurrence.get(history_id, {}).get(course_id, 0)
                           for history_id, _ in history)
            for course_id in rest
        }
        scored += _tier(shared, 0.5, 0.5, lambda course_id: _cooccurrence_reason(snapshot, names, history, course_id))
        profile: Counter[str] = Counter()
        for history_id, weight in history:
            profile.update({tag: weight for tag in snapshot.course_tags.get(history_id, ())})
        rest = [course_id for course_id in rest if shared[course_id] == 0]
        overlap = {
            course_id: sum(profile[tag] for tag in snapshot.course_tags.get(course_id, ()))
            for course_id in rest
        }
        scored += _tier(overlap, 0.25, 0.25, lambda course_id: _tag_reason(snapshot, profile, course_id))
        rest = [course_id for course_id in rest if overlap[course_id] == 0]
    popularity = {course_id: snapshot.popularity.get(course_id, 0) for course_id in rest}
    scored += _tier(
        popularity, 0.0, 0.25 if history else 1.0, lambda course_id: _popular_reason(popularity[course_id]),
    )
    scored.sort(key=lambda item: (-item[0], item[2]))
    items = [
        RecommendedCourseView(
            course_id=course_id, course_name=names[course_id], score=round(score, 4), reason=reason,
            upcoming_sessions=tuple(upcoming[course_id]),
        )
        for score, reason, course_id in scored[:top_n]
    ]
    return Page(items=items, total=len(scored), page=1, page_size=top_n)
