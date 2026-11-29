"""课程标签仓储；SQL 使用参数绑定。

存储故障抛 SQLAlchemyError，由服务层映射为 StorageError；唯一键冲突映射为 ConflictError。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Integer, String, column, select, table, text
from sqlalchemy.exc import IntegrityError

from src.db.support import from_db_utc
from src.errors.business import ConflictError
from src.models.contracts import (
    BookingStatus, CourseTagInput, CourseTagView, CourseView, Page, PageRequest,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

_COURSES = table(
    "courses", column("id", Integer), column("name", String), column("description", String),
    column("kind", String), column("duration_minutes", Integer), column("is_active", Boolean),
    column("created_at", DateTime), column("updated_at", DateTime),
)


def _course_view(row) -> CourseView:
    return CourseView(
        id=int(row["id"]), name=row["name"], description=row["description"], kind=row["kind"],
        duration_minutes=int(row["duration_minutes"]), is_active=bool(row["is_active"]),
        created_at=from_db_utc(row["created_at"]), updated_at=from_db_utc(row["updated_at"]),
    )


def _tag_view(row) -> CourseTagView:
    return CourseTagView(
        course_id=int(row["course_id"]), tag=row["tag"], created_at=from_db_utc(row["created_at"]),
    )


class RecommendationRepository:
    """用调用方的 Session 维护课程标签；参数绑定。

    存储故障抛 SQLAlchemyError，由服务层映射为 StorageError；add_tag 的唯一键冲突抛 ConflictError。
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_course(self, course_id: int) -> CourseView | None:
        """按编号读取课程模板；不存在返回 None，由服务转成 NotFoundError。"""
        row = self._session.execute(
            select(_COURSES).where(_COURSES.c.id == course_id),
        ).mappings().first()
        return None if row is None else _course_view(row)

    def lock_course(self, course_id: int) -> CourseView | None:
        """锁定当前读课程模板，供标签维护在写入 course_tags 前串行化同一课程的标签变更。"""
        row = self._session.execute(
            select(_COURSES).where(_COURSES.c.id == course_id).with_for_update(),
        ).mappings().first()
        return None if row is None else _course_view(row)

    def list_courses(self) -> tuple[CourseView, ...]:
        """按id读取课程模板供快照构建，不修改数据。"""
        raise NotImplementedError

    def list_behaviors(self, as_of: datetime) -> tuple[tuple[int, int, BookingStatus], ...]:
        """读取会员id、课程id、预约状态元组；权重与去重由推荐服务处理。"""
        raise NotImplementedError

    def list_tags(self) -> tuple[CourseTagView, ...]:
        """读取构建快照所需全部标签，按course_id/tag排序。"""
        raise NotImplementedError

    def list_course_tags(self, course_id: int, paging: PageRequest) -> Page[CourseTagView]:
        """按tag升序分页读取指定课程标签，空结果为空Page。"""
        total = self._session.execute(
            text("SELECT COUNT(*) FROM course_tags WHERE course_id = :course_id"),
            {"course_id": course_id},
        ).scalar_one()
        rows = self._session.execute(
            text(
                "SELECT course_id, tag, created_at FROM course_tags WHERE course_id = :course_id "
                "ORDER BY tag ASC LIMIT :limit OFFSET :offset"
            ),
            {
                "course_id": course_id, "limit": paging.page_size,
                "offset": (paging.page - 1) * paging.page_size,
            },
        ).mappings().all()
        return Page(
            items=[_tag_view(row) for row in rows], total=int(total),
            page=paging.page, page_size=paging.page_size,
        )

    def add_tag(self, data: CourseTagInput) -> CourseTagView:
        """保存已校验标签，重复抛ConflictError；调用方提交。

        created_at 由仓储按 UTC 生成后显式写入，返回的 View 与库内行一致，不再回读。
        """
        created_at = datetime.now(timezone.utc).replace(tzinfo=None)
        try:
            self._session.execute(
                text("INSERT INTO course_tags (course_id, tag, created_at) VALUES (:course_id, :tag, :created_at)"),
                {"course_id": data.course_id, "tag": data.tag, "created_at": created_at},
            )
        except IntegrityError as exc:
            # 主键由数据库生成，唯一键冲突只可能来自 (course_id, tag)；其他完整性错误原样交给用例层。
            if exc.orig.args and exc.orig.args[0] == 1062:
                raise ConflictError("该课程已存在相同标签") from exc
            raise
        return CourseTagView(
            course_id=data.course_id, tag=data.tag, created_at=created_at.replace(tzinfo=timezone.utc),
        )

    def remove_tag(self, course_id: int, tag: str) -> bool:
        """删除目标标签并返回是否实际删除，由服务转换为RemovalView。"""
        result = self._session.execute(
            text("DELETE FROM course_tags WHERE course_id = :course_id AND tag = :tag"),
            {"course_id": course_id, "tag": tag},
        )
        return result.rowcount > 0
