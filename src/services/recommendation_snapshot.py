"""推荐纯计算与跨查询、后台刷新共用的快照存储。"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from threading import Lock
from types import MappingProxyType

from src.errors.business import ResourceError
from src.models.recommendation import RecommendationSnapshot, RecommendationSource

# 快照的正常有效期；超过后推荐查询继续使用旧快照并申请刷新，由刷新入口重建。
SNAPSHOT_MAX_AGE = timedelta(minutes=10)


def build_recommendation_snapshot(
    source: RecommendationSource,
) -> RecommendationSnapshot:
    """从同一读取快照构建共现矩阵、会员画像、热门统计和课程标签；输出内部映射与向量只读。

    member_weights：会员到 (课程编号, 权重) 元组的映射，按课程编号升序。
    cooccurrence：参与矩阵 B[会员, 课程]（有信号为 1）的整数转置乘积 C = BᵀB，
    C[i][j] 是同时上过课程 i、j 的不同会员人数，含对角线。
    popularity：每个课程上权重为 1.0 的会员人数，即已完成预约人数。
    course_tags：课程到按字典序排列的标签元组。
    course_vectors 与 member_vectors 由向量推荐计算，当前为空映射。
    计算在数据库 Session 关闭后执行；输入引用不存在的课程或权重非法时抛 ResourceError。
    """
    course_ids = {course.id for course in source.courses}
    history: dict[int, list[tuple[int, float]]] = {}
    for signal in source.signals:
        if signal.course_id not in course_ids or not 0 < signal.weight <= 1:
            raise ResourceError("推荐快照输入与课程或行为权重不一致")
        history.setdefault(signal.member_id, []).append((signal.course_id, signal.weight))
    member_weights = {member_id: tuple(sorted(items)) for member_id, items in history.items()}

    cooccurrence: dict[int, dict[int, int]] = {}
    popularity: Counter[int] = Counter()
    for items in member_weights.values():
        courses = [course_id for course_id, _ in items]
        for course_id in courses:
            row = cooccurrence.setdefault(course_id, {})
            for other_id in courses:
                row[other_id] = row.get(other_id, 0) + 1
        popularity.update(course_id for course_id, weight in items if weight == 1.0)

    tags: dict[int, list[str]] = {}
    for tag in source.tags:
        if tag.course_id not in course_ids:
            raise ResourceError("推荐快照输入与课程或行为权重不一致")
        tags.setdefault(tag.course_id, []).append(tag.tag)
    return RecommendationSnapshot(
        generated_at=source.as_of,
        course_vectors=MappingProxyType({}),
        member_vectors=MappingProxyType({}),
        member_weights=MappingProxyType(member_weights),
        cooccurrence=MappingProxyType({course_id: MappingProxyType(row) for course_id, row in cooccurrence.items()}),
        popularity=MappingProxyType(dict(popularity)),
        course_tags=MappingProxyType({course_id: tuple(sorted(names)) for course_id, names in tags.items()}),
    )


class RecommendationSnapshotStore:
    """只同步引用与刷新请求；数据库读取和计算在锁外进行。"""

    def __init__(self) -> None:
        self._lock = Lock()
        self._snapshot: RecommendationSnapshot | None = None
        self._refresh_requested = True

    def current(self) -> RecommendationSnapshot | None:
        """返回当前完整快照；首次构建前返回 None，不修改业务数据。"""
        with self._lock:
            return self._snapshot

    def replace(self, snapshot: RecommendationSnapshot) -> None:
        """交换已完整构建的只读快照；保留构建期间到达的刷新请求。"""
        with self._lock:
            self._snapshot = snapshot

    def request_refresh(self) -> None:
        """合并标签变化或过期触发的刷新请求，由下次 Worker 回调接收。"""
        with self._lock:
            self._refresh_requested = True

    def take_refresh_request(self) -> bool:
        """构建前原子读取并清除当前请求；构建失败时 Logic 再次申请。"""
        with self._lock:
            requested = self._refresh_requested
            self._refresh_requested = False
            return requested
