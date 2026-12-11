"""健身房入场数据访问；参数绑定、行锁与持久化。

仓储只使用调用方传入的会话：不提交、不回滚、不输出提示、不把数据库异常翻译成业务异常。
SQL 失败原样传播，由用例层映射 StorageError；未命中查询返回 None，由服务层转换异常。
数据库以无时区 DATETIME(6) 存 UTC：读取时刻经 from_db_utc 补回 UTC 时区，写入时刻经 to_db_utc 转为无时区 UTC。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import text

from src.db.support import from_db_utc, to_db_utc
from src.errors.business import InvalidInputError
from src.errors.storage import StorageError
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

_ENTRY_COLUMNS = (
    "id, member_id, source_kind, duration_gym_card_id, visit_gym_card_id, "
    "booking_id, business_date, entered_at, operator_id"
)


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

        普通一致性读，命中 uq_entry_member_day (member_id, business_date) 唯一索引，
        至多返回一行；未命中返回 None。
        返回：GymEntry | None。
        """
        row = self._session.execute(
            text(
                f"SELECT {_ENTRY_COLUMNS} FROM gym_entries "
                "WHERE member_id = :member_id AND business_date = :business_date"
            ),
            {"member_id": member_id, "business_date": business_date},
        ).mappings().first()
        return None if row is None else _entry_from_row(row)

    def lock_for_day(
        self, member_id: int, business_date: date
    ) -> GymEntry | None:
        """锁定会员在指定日期的入场记录；用于服务事务。

        锁定当前读（FOR UPDATE）：当日记录已存在时锁定该行；不存在时在唯一索引
        uq_entry_member_day 上留间隙锁，并发同日插入由此转为 1062 或死锁 1213。
        等锁期间并发事务提交的当日入场行不在事务先前的一致性读快照里，
        只有锁定读能看到。
        返回：GymEntry | None。
        """
        row = self._session.execute(
            text(
                f"SELECT {_ENTRY_COLUMNS} FROM gym_entries "
                "WHERE member_id = :member_id AND business_date = :business_date\n    FOR UPDATE"
            ),
            {"member_id": member_id, "business_date": business_date},
        ).mappings().first()
        return None if row is None else _entry_from_row(row)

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

        与 source_kind 匹配的恰一个来源编号非空、其余为空，先经
        _require_single_source 防御校验，数据库的三路 XOR 约束兜底。
        唯一键冲突（uq_entry_member_day、uq_entry_booking、uq_entry_owner，
        MySQL 1062）原样传播，由用例层按幂等回放处理。entered_at 经 to_db_utc
        转为无时区 UTC；插入后按自增主键回读整行。
        返回：GymEntry。
        """
        _require_single_source(
            source_kind, duration_gym_card_id, visit_gym_card_id, booking_id,
        )
        result = self._session.execute(
            text(
                "INSERT INTO gym_entries "
                "(member_id, source_kind, duration_gym_card_id, visit_gym_card_id, "
                "booking_id, business_date, entered_at, operator_id) "
                "VALUES (:member_id, :source_kind, :duration_gym_card_id, :visit_gym_card_id, "
                ":booking_id, :business_date, :entered_at, :operator_id)"
            ),
            {
                "member_id": member_id,
                "source_kind": source_kind,
                "duration_gym_card_id": duration_gym_card_id,
                "visit_gym_card_id": visit_gym_card_id,
                "booking_id": booking_id,
                "business_date": business_date,
                "entered_at": to_db_utc(entered_at),
                "operator_id": operator_id,
            },
        )
        created = self.get(result.lastrowid)
        if created is None:  # pragma: no cover - 同一事务内按主键回读必然命中
            raise StorageError("无法读取已写入的入场记录")
        return created

    def get(self, entry_id: int) -> GymEntry | None:
        """查询入场记录详情；未找到返回 None，由服务转成异常。

        单条主键一致性读。用于取得业务行锁之前的预查回放：请求记录可见时，
        其指向的入场行与请求记录在同一提交里落库，快照内必然可见。
        返回：GymEntry | None。
        """
        row = self._session.execute(
            text(f"SELECT {_ENTRY_COLUMNS} FROM gym_entries WHERE id = :entry_id"),
            {"entry_id": entry_id},
        ).mappings().first()
        return None if row is None else _entry_from_row(row)

    def lock(self, entry_id: int) -> GymEntry | None:
        """按主键锁定并读取入场记录；用于取得业务行锁之后的复核与视图组装。

        锁定当前读（FOR UPDATE）：锁定复核命中已提交的同请求记录时，其指向的
        入场行可能在等锁期间才提交，不在事务先前的一致性读快照里，只有锁定读
        能取到；回放原结果与拼装返回视图都用这份行数据。
        返回：GymEntry | None。
        """
        row = self._session.execute(
            text(
                f"SELECT {_ENTRY_COLUMNS} FROM gym_entries WHERE id = :entry_id\n    FOR UPDATE"
            ),
            {"entry_id": entry_id},
        ).mappings().first()
        return None if row is None else _entry_from_row(row)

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


def _require_single_source(
    source_kind: EntrySourceKind,
    duration_gym_card_id: int | None,
    visit_gym_card_id: int | None,
    booking_id: int | None,
) -> None:
    """防御校验：与 source_kind 匹配的恰一个来源编号非空，其余两个为空。

    数据库端由 ck_gym_entries_source_kind 与三路 XOR 约束兜底；这里提前失败，
    避免依赖不同 MySQL 版本对约束错误的归类。
    """
    source_ids = {
        "duration_gym_card": duration_gym_card_id,
        "visit_gym_card": visit_gym_card_id,
        "booking": booking_id,
    }
    non_empty = sum(value is not None for value in source_ids.values())
    if source_kind not in source_ids or non_empty != 1 or source_ids[source_kind] is None:
        raise InvalidInputError("入场来源与来源类型不匹配")


def _entry_from_row(row) -> GymEntry:
    """把 gym_entries 行转换为 GymEntry；entered_at 换算回带时区 UTC。"""
    values = dict(row)
    values["entered_at"] = from_db_utc(values["entered_at"])
    return GymEntry(**values)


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
