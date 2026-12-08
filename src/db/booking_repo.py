"""预约读取、状态更新及当前授课关系检查。"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import column, func, select, table, text, update

from src.db.course_repo import SessionRepository
from src.db.support import from_db_utc, to_db_utc
from src.errors import StorageError
from src.models.booking import Booking
from src.models.contracts import (
    BookingInput,
    BookingQuery,
    BookingStatus,
    BookingView,
    DateWindow,
    Page,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


_BOOKINGS = table(
    "bookings", column("id"), column("member_id"), column("session_id"),
    column("status"), column("checked_in_at"), column("closed_at"),
)


class BookingRepository:
    """预约数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def get(self, booking_id: int) -> BookingView | None:
        """查询预约详情，未找到时返回 None。"""
        row = self._session.execute(text("""
            SELECT b.*, m.name AS member_name
            FROM bookings b JOIN members m ON m.id = b.member_id
            WHERE b.id = :booking_id
        """), {"booking_id": booking_id}).mappings().first()
        if row is None:
            return None
        session_view = SessionRepository(self._session).get(row["session_id"])
        if session_view is None:
            raise StorageError("预约关联的课次不存在")
        checked_in_at = row["checked_in_at"]
        closed_at = row["closed_at"]
        return BookingView(
            id=row["id"], member_id=row["member_id"], member_name=row["member_name"],
            session=session_view, lesson_package_id=row["lesson_package_id"], status=row["status"],
            booked_at=from_db_utc(row["booked_at"]),
            checked_in_at=None if checked_in_at is None else from_db_utc(checked_in_at),
            closed_at=None if closed_at is None else from_db_utc(closed_at),
        )

    def find_lock_targets(self, booking_id: int) -> tuple[int, int] | None:
        """普通读取得会员和课次编号，用于按顺序取锁。"""
        row = self._session.execute(
            select(_BOOKINGS.c.member_id, _BOOKINGS.c.session_id).where(_BOOKINGS.c.id == booking_id),
        ).first()
        return None if row is None else (row.member_id, row.session_id)

    def list(
        self,
        query: BookingQuery,
        *,
        scope_member_id: int | None,
        scope_coach_id: int | None,
    ) -> Page[BookingView]:
        """按服务明确给出的会员或教练范围分页查询。

        会员调用只传 scope_member_id，教练调用只传 scope_coach_id；
        只有前台或管理员可以同时传 None，两个范围不能同时非空。
        按关联课次 starts_at 降序、预约 id 降序稳定分页。
        返回：Page[BookingView]；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("BookingRepository.list 尚未实现")

    def find_for_member_session(self, member_id: int, session_id: int) -> Booking | None:
        """锁定当前读同会员同课次的预约，包含已取消状态。

        调用方须先锁定会员和课次；不得沿用等锁前的一致性读快照。
        返回：Booking | None；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("BookingRepository.find_for_member_session 尚未实现")

    def has_open_for_member(self, member_id: int) -> bool:
        """检查会员是否仍有 reserved 或 checked_in 预约。

        调用方须先锁定会员，并使用锁定当前读，不能沿用事务先前的一致性读快照。
        返回固定 bool，不提交事务。当前仅占位。"""
        raise NotImplementedError("BookingRepository.has_open_for_member 尚未实现")

    def list_open_for_session(self, session_id: int) -> tuple[Booking, ...]:
        """读取课次的 reserved/checked_in 预约，供取消课次比较候选快照。

        按 member_id、lesson_package_id、id 升序返回，不加锁、不提交。当前仅占位。"""
        raise NotImplementedError("BookingRepository.list_open_for_session 尚未实现")

    def has_open_for_session(self, session_id: int) -> bool:
        """课次已加锁后，以锁定当前读检查 reserved/checked_in 预约。

        不得沿用等待课次锁前建立的一致性读快照；不提交事务。当前仅占位。"""
        raise NotImplementedError("BookingRepository.has_open_for_session 尚未实现")

    def create(self, data: BookingInput, booked_at: datetime) -> BookingView:
        """保存预约，不在此处检查权益或提交事务。

        返回：BookingView；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("BookingRepository.create 尚未实现")

    def set_state(
        self,
        booking_id: int,
        *,
        status: BookingStatus,
        checked_in_at: datetime | None,
        closed_at: datetime | None,
    ) -> BookingView:
        """写入已锁定预约的状态与时刻，返回更新后的预约详情。"""
        self._session.execute(update(_BOOKINGS).where(_BOOKINGS.c.id == booking_id).values(
            status=status,
            checked_in_at=None if checked_in_at is None else to_db_utc(checked_in_at),
            closed_at=None if closed_at is None else to_db_utc(closed_at),
        ))
        result = self.get(booking_id)
        if result is None:
            raise StorageError("预约记录不存在")
        return result

    def count_occupied(self, session_id: int) -> int:
        """锁定当前读取得该课次未取消预约记录并统计数量。

        调用方须先锁定课次；不得沿用事务先前的一致性读快照。
        返回：int；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("BookingRepository.count_occupied 尚未实现")

    def count_open_for_session(self, session_id: int) -> int:
        """课次已加锁后，以锁定读统计 reserved 和 checked_in 的预约数。"""
        statement = select(func.count()).select_from(_BOOKINGS).where(
            _BOOKINGS.c.session_id == session_id,
            _BOOKINGS.c.status.in_(("reserved", "checked_in")),
        ).with_for_update(read=True)
        return self._session.scalar(statement) or 0

    def has_member_conflict(self, member_id: int, window: DateWindow) -> bool:
        """锁定当前读检查会员未取消预约是否与目标时间重叠。

        调用方须先锁定会员；不得沿用事务先前的一致性读快照。
        返回：bool；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("BookingRepository.has_member_conflict 尚未实现")

    def has_current_coaching_booking(
        self, member_id: int, coach_id: int, *, at: datetime,
    ) -> bool:
        """检查体测录入所需的当前授课关系；at 由服务生成。

        调用方已经持有会员行锁；实现须在该事务中锁定匹配预约并重读状态。
        要求预约 reserved/checked_in、课次 scheduled，且 booked_at <= at < ends_at。
        返回固定 bool，不写数据；历史体测查看不用此条件，按架构“体测权限规则”保留截止。
        """
        from datetime import timezone

        from sqlalchemy import DateTime, Integer, String, column, select, table

        bookings = table(
            "bookings", column("id", Integer), column("member_id", Integer),
            column("session_id", Integer), column("status", String),
            column("booked_at", DateTime), column("closed_at", DateTime),
        )
        sessions = table(
            "course_sessions", column("id", Integer), column("coach_id", Integer),
            column("status", String), column("ends_at", DateTime),
        )
        at = at.astimezone(timezone.utc).replace(tzinfo=None)
        statement = (
            select(bookings.c.id)
            .select_from(bookings.join(sessions, sessions.c.id == bookings.c.session_id))
            .where(
                bookings.c.member_id == member_id, sessions.c.coach_id == coach_id,
                bookings.c.status.in_(("reserved", "checked_in")),
                sessions.c.status == "scheduled", bookings.c.booked_at <= at,
                sessions.c.ends_at > at, bookings.c.closed_at.is_(None),
            )
            .order_by(sessions.c.id, bookings.c.id).limit(1).with_for_update()
        )
        return self._session.execute(statement).first() is not None

    def lock(self, booking_id: int) -> Booking | None:
        """锁定并读取最新预约记录，不存在时返回 None。"""
        row = self._session.execute(
            select(text("bookings.*")).select_from(_BOOKINGS)
            .where(_BOOKINGS.c.id == booking_id).with_for_update(),
        ).mappings().first()
        if row is None:
            return None
        values = dict(row)
        for field in ("booked_at", "checked_in_at", "closed_at", "created_at", "updated_at"):
            if values[field] is not None:
                values[field] = from_db_utc(values[field])
        return Booking(**values)

    def has_open_for_package(self, lesson_package_id: int, member_id: int) -> bool:
        """课包已加锁后，以锁定当前读检查该会员在该课包上的 reserved/checked_in 预约。

        member_id 与 lesson_package_id 一起给出以缩小扫描范围：表上没有以这两列开头的索引，实际走外键自动索引（lesson_package_id 前导）还是会员状态索引（member_id 前导）由优化器决定；不命中行时会留下间隙锁，阻塞的至多是同一会员的新预约插入。不得沿用等锁前的一致性读快照。
        返回固定 bool，不提交事务。"""
        row = self._session.execute(text("""
            SELECT 1 FROM bookings
            WHERE member_id = :member_id AND lesson_package_id = :lesson_package_id
              AND status IN ('reserved', 'checked_in')
            LIMIT 1 FOR UPDATE
        """), {"member_id": member_id, "lesson_package_id": lesson_package_id}).first()
        return row is not None
