"""推荐数据读取与课程标签仓储；SQL 使用参数绑定。

存储故障抛 SQLAlchemyError，由服务层映射为 StorageError；唯一键冲突映射为 ConflictError。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Integer, String, column, select, table, text
from sqlalchemy.exc import IntegrityError

from src.db.support import from_db_utc, to_db_utc
from src.errors.business import ConflictError
from src.models.contracts import (
    BookingStatus, CoachView, CourseTagInput, CourseTagView, CourseView, Page, PageRequest, RoomView, SessionView,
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


# 课次余量：状态为已预约或已签到的预约占用名额。
_OCCUPIED = (
    "(SELECT COUNT(*) FROM bookings b WHERE b.session_id = s.id AND b.status IN ('reserved', 'checked_in'))"
)
_SESSION_COLUMNS = (
    "s.id, s.course_id, s.coach_id, s.room_id, s.course_name, s.kind, s.starts_at, s.ends_at, s.capacity, "
    "s.status, s.created_at, s.updated_at, "
    "c.name AS course_title, c.description, c.kind AS course_kind, c.duration_minutes AS course_duration, "
    "c.is_active AS course_active, c.created_at AS course_created, c.updated_at AS course_updated, "
    "co.name AS coach_name, co.phone AS coach_phone, co.is_active AS coach_active, "
    "co.created_at AS coach_created, co.updated_at AS coach_updated, "
    "r.name AS room_name, r.location, r.is_active AS room_active, "
    "r.created_at AS room_created, r.updated_at AS room_updated, "
    f"{_OCCUPIED} AS occupied"
)


def _session_view(row) -> SessionView:
    starts_at = from_db_utc(row["starts_at"])
    ends_at = from_db_utc(row["ends_at"])
    occupied = int(row["occupied"])
    return SessionView(
        id=int(row["id"]),
        course=CourseView(
            id=int(row["course_id"]), name=row["course_title"], description=row["description"],
            kind=row["course_kind"], duration_minutes=int(row["course_duration"]),
            is_active=bool(row["course_active"]), created_at=from_db_utc(row["course_created"]),
            updated_at=from_db_utc(row["course_updated"]),
        ),
        coach=CoachView(
            id=int(row["coach_id"]), name=row["coach_name"], phone=row["coach_phone"],
            is_active=bool(row["coach_active"]), created_at=from_db_utc(row["coach_created"]),
            updated_at=from_db_utc(row["coach_updated"]),
        ),
        room=RoomView(
            id=int(row["room_id"]), name=row["room_name"], location=row["location"],
            is_active=bool(row["room_active"]), created_at=from_db_utc(row["room_created"]),
            updated_at=from_db_utc(row["room_updated"]),
        ),
        course_name=row["course_name"], kind=row["kind"],
        duration_minutes=int((ends_at - starts_at).total_seconds() // 60),
        starts_at=starts_at, ends_at=ends_at, capacity=int(row["capacity"]), occupied_count=occupied,
        available_count=max(0, int(row["capacity"]) - occupied) if row["status"] == "scheduled" else 0,
        status=row["status"], created_at=from_db_utc(row["created_at"]), updated_at=from_db_utc(row["updated_at"]),
    )


class RecommendationRepository:
    """用调用方的 Session 读取推荐输入、实时过滤数据并维护课程标签；参数绑定。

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

    def member_exists(self, member_id: int) -> bool:
        """判断会员档案是否存在，供前台和管理员指定会员查询前核对目标。"""
        return self._session.execute(
            text("SELECT 1 FROM members WHERE id = :member_id"), {"member_id": member_id},
        ).first() is not None

    def lock_course(self, course_id: int) -> CourseView | None:
        """锁定当前读课程模板，供标签维护在写入 course_tags 前串行化同一课程的标签变更。"""
        row = self._session.execute(
            select(_COURSES).where(_COURSES.c.id == course_id).with_for_update(),
        ).mappings().first()
        return None if row is None else _course_view(row)

    def list_courses(self) -> tuple[CourseView, ...]:
        """按 id 升序读取全部课程模板供快照构建，包含已禁用课程，不修改数据。"""
        rows = self._session.execute(select(_COURSES).order_by(_COURSES.c.id)).mappings().all()
        return tuple(_course_view(row) for row in rows)

    def list_behaviors(self, as_of: datetime) -> tuple[tuple[int, int, BookingStatus], ...]:
        """读取 as_of 之前已预约的 (会员编号, 课程编号, 预约状态) 元组；权重与去重由推荐服务处理。

        预约经课次关联到课程模板；取消和缺席的记录一并返回，由服务按状态丢弃。
        """
        rows = self._session.execute(
            text(
                "SELECT b.member_id, s.course_id, b.status FROM bookings b "
                "JOIN course_sessions s ON s.id = b.session_id "
                "WHERE b.booked_at <= :as_of ORDER BY b.member_id, s.course_id, b.id"
            ),
            {"as_of": to_db_utc(as_of)},
        ).all()
        return tuple((int(row[0]), int(row[1]), row[2]) for row in rows)

    def list_tags(self) -> tuple[CourseTagView, ...]:
        """读取构建快照所需的全部标签，按 course_id、tag 升序。"""
        rows = self._session.execute(
            text("SELECT course_id, tag, created_at FROM course_tags ORDER BY course_id, tag")
        ).mappings().all()
        return tuple(_tag_view(row) for row in rows)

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

    def list_excluded_course_ids(self, member_id: int) -> tuple[int, ...]:
        """读取会员当前不应再被推荐的课程编号，按编号升序。

        包括仍有已预约、已签到或已完成预约的课程，以及仍在候补中的课次所属课程；
        已取消、缺席和已结束的候补不计入。不写数据。
        """
        rows = self._session.execute(text(
            "SELECT DISTINCT s.course_id FROM bookings b JOIN course_sessions s ON s.id = b.session_id "
            "WHERE b.member_id = :member_id AND b.status IN ('reserved', 'checked_in', 'completed') "
            "UNION SELECT DISTINCT s.course_id FROM waitlist_entries w "
            "JOIN course_sessions s ON s.id = w.session_id "
            "WHERE w.member_id = :member_id AND w.status = 'waiting' ORDER BY course_id"
        ), {"member_id": member_id}).all()
        return tuple(int(row[0]) for row in rows)

    def list_upcoming_sessions(self, as_of: datetime, *, limit: int) -> tuple[SessionView, ...]:
        """读取 as_of 之后开始、所属课程启用且尚有余量的 scheduled 课次，每门课程最多 limit 个。

        课次按 (starts_at, id) 升序编号，结果按课程、开始时刻、编号升序；available_count 由容量减去占用计算。
        不写数据。
        """
        rows = self._session.execute(text(
            f"SELECT * FROM (SELECT {_SESSION_COLUMNS}, "
            "ROW_NUMBER() OVER (PARTITION BY s.course_id ORDER BY s.starts_at, s.id) AS rank_in_course "
            "FROM course_sessions s JOIN courses c ON c.id = s.course_id "
            "JOIN coaches co ON co.id = s.coach_id JOIN rooms r ON r.id = s.room_id "
            f"WHERE s.status = 'scheduled' AND s.starts_at > :as_of AND c.is_active = TRUE AND {_OCCUPIED} < s.capacity"
            ") AS upcoming WHERE rank_in_course <= :limit ORDER BY upcoming.course_id, upcoming.starts_at, upcoming.id"
        ), {"as_of": to_db_utc(as_of), "limit": limit}).mappings().all()
        return tuple(_session_view(row) for row in rows)
