"""健身房入场数据访问接口。当前实现按预约的读取与锁定，其余方法仅声明签名。"""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import text

from src.db.support import from_db_utc
from src.models.contracts import EntrySourceKind
from src.models.gym_entry import EntryAggregate, GymEntry

from src.models.booking import Booking
from src.models.gym_card import DurationGymCard, VisitGymCard

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


# 入场记录与三类来源（期限卡、次卡、预约）的关联行一次取出；
# uq_entry_booking 保证同一预约至多一条入场记录，查询至多返回一行。
_BY_BOOKING_SELECT = """
    SELECT e.id, e.member_id, e.source_kind, e.duration_gym_card_id, e.visit_gym_card_id,
           e.booking_id, e.business_date, e.entered_at, e.operator_id,
           d.member_id AS duration_member_id, d.kind AS duration_kind, d.valid_days,
           d.start_policy, d.valid_from, d.valid_until,
           v.member_id AS visit_member_id, v.kind AS visit_kind,
           v.total_entries, v.remaining_entries,
           b.member_id AS booking_member_id, b.session_id, b.lesson_package_id,
           b.status AS booking_status, b.booked_at, b.checked_in_at, b.closed_at,
           b.created_at AS booking_created_at, b.updated_at AS booking_updated_at
    FROM gym_entries e
    LEFT JOIN duration_gym_cards d ON e.duration_gym_card_id = d.gym_card_id
    LEFT JOIN visit_gym_cards v ON e.visit_gym_card_id = v.gym_card_id
    LEFT JOIN bookings b ON e.booking_id = b.id
    WHERE e.booking_id = :booking_id
"""


class GymEntryRepository:
    """健身房入场数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def get_for_day(
        self, member_id: int, business_date: date
    ) -> GymEntry | None:
        """查询会员在指定日期的入场记录。

        返回：GymEntry | None；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("GymEntryRepository.get_for_day 尚未实现")

    def lock_for_day(
        self, member_id: int, business_date: date
    ) -> GymEntry | None:
        """锁定会员在指定日期的入场记录；用于服务事务。

        返回：GymEntry | None；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("GymEntryRepository.lock_for_day 尚未实现")

    def create(
        self,
        member_id: int,
        source_kind: EntrySourceKind,
        duration_gym_card_id: int | None,
        visit_gym_card_id: int | None,
        booking_id: int | None,
        business_date: date,
        entered_at: datetime,
        operator_id: int,
    ) -> GymEntry:
        """创建入场记录；不自行提交。

        返回：GymEntry；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("GymEntryRepository.create 尚未实现")

    def get(self, entry_id: int) -> GymEntry | None:
        """查询入场记录详情；未找到返回 None，由服务转成异常。

        返回：GymEntry | None；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("GymEntryRepository.get 尚未实现")

    def get_by_booking(
        self, booking_id: int
    ) -> EntryAggregate | None:
        """根据预约查询入场记录及关联数据。

        普通一致性读；按 source_kind 组装对应来源数据，其余来源为 None。
        返回：EntryAggregate | None。"""
        row = self._session.execute(text(_BY_BOOKING_SELECT), {"booking_id": booking_id}).mappings().first()
        if row is None:
            return None
        return _aggregate_from_row(row)

    def lock_by_booking(
        self, booking_id: int
    ) -> EntryAggregate | None:
        """根据预约锁定入场记录及关联数据；用于服务事务。

        锁定当前读（FOR UPDATE）：取消预约与登记入场并发时，两路按同一锁序
        锁到入场行后读到的是已提交的最新数据，不沿用事务先前的一致性读快照。
        按 source_kind 组装对应来源数据，其余来源为 None。
        返回：EntryAggregate | None。"""
        row = self._session.execute(
            text(_BY_BOOKING_SELECT + "\n    FOR UPDATE"), {"booking_id": booking_id},
        ).mappings().first()
        if row is None:
            return None
        return _aggregate_from_row(row)


def _aggregate_from_row(row) -> EntryAggregate:
    """把入场记录与来源关联行组装为 EntryAggregate；时刻字段换算回带时区 UTC。"""
    entry = GymEntry(
        id=row["id"], member_id=row["member_id"], source_kind=row["source_kind"],
        duration_gym_card_id=row["duration_gym_card_id"],
        visit_gym_card_id=row["visit_gym_card_id"], booking_id=row["booking_id"],
        business_date=row["business_date"], entered_at=from_db_utc(row["entered_at"]),
        operator_id=row["operator_id"],
    )
    duration = None
    visit = None
    booking = None
    if row["source_kind"] == "duration_gym_card":
        duration = DurationGymCard(
            gym_card_id=row["duration_gym_card_id"], member_id=row["duration_member_id"],
            kind=row["duration_kind"], valid_days=row["valid_days"],
            start_policy=row["start_policy"], valid_from=row["valid_from"],
            valid_until=row["valid_until"],
        )
    elif row["source_kind"] == "visit_gym_card":
        visit = VisitGymCard(
            gym_card_id=row["visit_gym_card_id"], member_id=row["visit_member_id"],
            kind=row["visit_kind"], total_entries=row["total_entries"],
            remaining_entries=row["remaining_entries"],
        )
    elif row["source_kind"] == "booking":
        checked_in_at = row["checked_in_at"]
        closed_at = row["closed_at"]
        booking = Booking(
            id=row["booking_id"], member_id=row["booking_member_id"],
            session_id=row["session_id"], lesson_package_id=row["lesson_package_id"],
            status=row["booking_status"], booked_at=from_db_utc(row["booked_at"]),
            checked_in_at=None if checked_in_at is None else from_db_utc(checked_in_at),
            closed_at=None if closed_at is None else from_db_utc(closed_at),
            created_at=from_db_utc(row["booking_created_at"]),
            updated_at=from_db_utc(row["booking_updated_at"]),
        )
    return EntryAggregate(
        entry=entry, duration_gym_card=duration, visit_gym_card=visit, booking=booking,
    )
