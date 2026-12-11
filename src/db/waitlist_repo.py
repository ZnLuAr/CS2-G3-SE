"""候补仓储合同；状态规则由服务校验，SQL 失败原样传播由调用方映射。"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import text

from src.db.support import from_db_utc, to_db_utc
from src.errors import StorageError
from src.models.contracts import (
    Page, WaitlistInput, WaitlistQuery, WaitlistStatus, WaitlistSummaryView, WaitlistView,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


# 队列位置按同课次 waiting 行的 (joined_at, id) 排序从 1 开始计数；
# 行构造器比较由 MySQL 支持，排序键与 ix_waitlist_session_queue 一致。
_WAITLIST_ROW_SELECT = """
    SELECT w.id, w.member_id, w.session_id, w.lesson_package_id, w.status,
           w.booking_id, w.joined_at, w.closed_at,
           (SELECT COUNT(*) FROM waitlist_entries w2
            WHERE w2.session_id = w.session_id AND w2.status = 'waiting'
              AND (w2.joined_at, w2.id) < (w.joined_at, w.id)) + 1 AS queue_position
    FROM waitlist_entries w
"""


def _waitlist_view(row) -> WaitlistView:
    """把候补行组装为 WaitlistView；时刻字段换算回带时区 UTC。

    队列位置只对 waiting 记录有意义，其他状态按合同置 None。
    """
    closed_at = row["closed_at"]
    queue_position = row["queue_position"] if row["status"] == "waiting" else None
    return WaitlistView(
        id=row["id"], member_id=row["member_id"], session_id=row["session_id"],
        lesson_package_id=row["lesson_package_id"], status=row["status"],
        booking_id=row["booking_id"], joined_at=from_db_utc(row["joined_at"]),
        closed_at=None if closed_at is None else from_db_utc(closed_at),
        queue_position=queue_position,
    )


class WaitlistRepository:
    """使用调用方Session，失败抛StorageError；候补锁位于预约锁之后。"""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, waitlist_id: int) -> WaitlistView | None:
        """读取详情并计算waiting位置；未找到返回None。

        普通一致性读，不加锁、不提交；非 waiting 记录的队列位置为 None。
        """
        row = self._session.execute(text(
            _WAITLIST_ROW_SELECT + " WHERE w.id = :waitlist_id"
        ), {"waitlist_id": waitlist_id}).mappings().first()
        if row is None:
            return None
        return _waitlist_view(row)

    def list(
        self, query: WaitlistQuery, *, scope_member_id: int | None,
    ) -> Page[WaitlistView]:
        """按服务明确给出的会员范围分页，total和内容使用同一快照。

        过滤条件与总数同源；按 joined_at、id 升序稳定排序，与队列次序一致，
        列表第一行即队首。scope_member_id 由服务给出（会员强制本人，员工为
        代查对象或 None）。普通一致性读，不加锁、不提交。返回 Page[WaitlistView]。
        """
        filters = """
            WHERE (:member_id IS NULL OR w.member_id = :member_id)
              AND (:session_id IS NULL OR w.session_id = :session_id)
              AND (:status IS NULL OR w.status = :status)
              AND (:scope_member_id IS NULL OR w.member_id = :scope_member_id)
        """
        params = {
            "member_id": query.member_id,
            "session_id": query.session_id,
            "status": query.status,
            "scope_member_id": scope_member_id,
        }
        total = self._session.execute(text(
            "SELECT COUNT(*) FROM waitlist_entries w" + filters
        ), params).scalar() or 0
        rows = self._session.execute(text(
            _WAITLIST_ROW_SELECT + filters +
            " ORDER BY w.joined_at ASC, w.id ASC LIMIT :limit OFFSET :offset"
        ), {**params, "limit": query.paging.page_size,
            "offset": (query.paging.page - 1) * query.paging.page_size}).mappings().all()
        items = [_waitlist_view(row) for row in rows]
        return Page(
            items=items, total=total,
            page=query.paging.page, page_size=query.paging.page_size,
        )

    def get_summary(self, session_id: int) -> WaitlistSummaryView:
        """只返回课次编号与waiting人数，由服务验证本课教练权限。

        普通一致性读，不加锁、不提交；计数走 ix_waitlist_session_queue 前缀。
        """
        count = self._session.execute(text(
            "SELECT COUNT(*) FROM waitlist_entries"
            " WHERE session_id = :session_id AND status = 'waiting'"
        ), {"session_id": session_id}).scalar() or 0
        return WaitlistSummaryView(session_id=session_id, waiting_count=count)

    def find_waiting_for_member_session(
        self, member_id: int, session_id: int,
    ) -> WaitlistView | None:
        """会员/课次/课包/预约锁取得后以锁定当前读检查活动候补。

        以 FOR UPDATE 读取，至少锁定命中的候补行；可重复读下语句扫描到的索引
        记录与两端间隙同样加锁，范围取决于执行计划选用的索引。同一会员同课次
        的 waiting 由业务互斥保证至多一行，多行时取第一行即可，服务只判存在性。
        返回：WaitlistView | None，不提交事务。"""
        row = self._session.execute(text(
            _WAITLIST_ROW_SELECT + """
            WHERE w.member_id = :member_id AND w.session_id = :session_id AND w.status = 'waiting'
            FOR UPDATE
        """
        ), {"member_id": member_id, "session_id": session_id}).mappings().first()
        if row is None:
            return None
        return _waitlist_view(row)

    def list_reconciliation_session_ids(self, as_of: datetime) -> tuple[int, ...]:
        """按固定时刻定位有空位或已开课且仍有waiting的课次，按id升序。

        两类候选用一条 SQL 一次读全：有空位且仍有 waiting 的未开课 scheduled
        课次做递补，已开课或已不在 scheduled 却仍有 waiting 的课次做关闭；
        占用口径与 count_occupied 一致（reserved、checked_in）。as_of 经
        to_db_utc 写入；EXISTS 半连接先用候补索引过滤出有候补的课次。
        普通一致性读，不提交。返回 tuple[int, ...]。
        """
        rows = self._session.execute(text("""
            SELECT s.id
            FROM course_sessions s
            WHERE EXISTS (SELECT 1 FROM waitlist_entries w
                          WHERE w.session_id = s.id AND w.status = 'waiting')
              AND (
                   (s.status = 'scheduled' AND s.starts_at > :as_of
                    AND (SELECT COUNT(*) FROM bookings b
                         WHERE b.session_id = s.id
                           AND b.status IN ('reserved', 'checked_in')) < s.capacity)
                   OR s.status <> 'scheduled' OR s.starts_at <= :as_of
                  )
            ORDER BY s.id ASC
        """), {"as_of": to_db_utc(as_of)}).all()
        return tuple(row[0] for row in rows)

    def list_waiting_for_session(self, session_id: int) -> tuple[WaitlistView, ...]:
        """按joined_at/id顺序返回候选；事务写入前须重新锁定复核。

        普通一致性读，不加锁、不提交；取消课次的候选读取与复核比对使用本方法。
        返回：tuple[WaitlistView, ...]。"""
        rows = self._session.execute(text(
            _WAITLIST_ROW_SELECT + """
            WHERE w.session_id = :session_id AND w.status = 'waiting'
            ORDER BY w.joined_at ASC, w.id ASC
        """
        ), {"session_id": session_id}).mappings().all()
        return tuple(_waitlist_view(row) for row in rows)

    def lock(self, waitlist_id: int) -> WaitlistView | None:
        """按全局锁序锁定当前候补，未找到返回None。

        FOR UPDATE 锁定当前读；调用方已按顺序持有会员、课次、课包（、预约）
        锁，候补记录锁排在预约之后。返回 WaitlistView | None，不提交事务。
        """
        row = self._session.execute(text(
            _WAITLIST_ROW_SELECT + " WHERE w.id = :waitlist_id FOR UPDATE"
        ), {"waitlist_id": waitlist_id}).mappings().first()
        if row is None:
            return None
        return _waitlist_view(row)

    def create(self, data: WaitlistInput, joined_at: datetime) -> WaitlistView:
        """写入waiting记录，返回含位置的View；互斥与满员已由服务检查。

        joined_at 由调用方在全部业务锁取得后生成一次，经 to_db_utc 写入；
        插入后按自增编号回读组装 View（本事务自己的插入对自己可见，队列位置
        子查询计入本行），回读为 None 抛 StorageError。外键与检查约束冲突的
        IntegrityError 原样上抛，由调用方映射。"""
        result = self._session.execute(text("""
            INSERT INTO waitlist_entries (member_id, session_id, lesson_package_id, status, joined_at)
            VALUES (:member_id, :session_id, :lesson_package_id, 'waiting', :joined_at)
        """), {
            "member_id": data.member_id,
            "session_id": data.session_id,
            "lesson_package_id": data.lesson_package_id,
            "joined_at": to_db_utc(joined_at),
        })
        view = self.get(result.lastrowid)
        if view is None:
            raise StorageError("保存候补记录失败")
        return view

    def set_state(
        self, waitlist_id: int, *, status: WaitlistStatus,
        booking_id: int | None, closed_at: datetime,
    ) -> WaitlistView:
        """持候补锁后写终态、关联预约和结束时间；状态规则由服务校验。

        原状态复核在服务层：先 lock 确认 waiting 再调用。promoted 时 booking_id
        与 closed_at 非空，cancelled 与 closed 时 booking_id 为 None，参数组合由
        服务保证满足 ck_waitlist_state。closed_at 经 to_db_utc 写入；更新后回读
        返回 View，回读为 None 抛 StorageError。"""
        self._session.execute(text("""
            UPDATE waitlist_entries
            SET status = :status, booking_id = :booking_id, closed_at = :closed_at
            WHERE id = :waitlist_id
        """), {
            "status": status,
            "booking_id": booking_id,
            "closed_at": to_db_utc(closed_at),
            "waitlist_id": waitlist_id,
        })
        view = self.get(waitlist_id)
        if view is None:
            raise StorageError("候补记录不存在")
        return view

    def has_closed_for_member_session(self, member_id: int, session_id: int) -> bool:
        """锁定当前读检查同会员同课次是否已有closed历史记录。

        入队事务的读取快照建立在身份复核阶段，早于等课次行锁；候补关闭事务
        先取得课次锁再写入 closed，入队事务拿到课次锁时它们已提交，普通读仍
        返回旧快照里的 waiting，检查会漏判，所以这里必须用 FOR UPDATE 的当前
        读。返回固定 bool，不提交事务。"""
        row = self._session.execute(text("""
            SELECT 1 FROM waitlist_entries
            WHERE member_id = :member_id AND session_id = :session_id AND status = 'closed'
            LIMIT 1 FOR UPDATE
        """), {"member_id": member_id, "session_id": session_id}).first()
        return row is not None
