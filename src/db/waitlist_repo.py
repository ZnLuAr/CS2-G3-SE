"""候补仓储合同；状态规则由服务校验，当前实现候选读取的两个只读方法。"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import text

from src.db.support import from_db_utc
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
    """把候补行组装为 WaitlistView；时刻字段换算回带时区 UTC。"""
    closed_at = row["closed_at"]
    return WaitlistView(
        id=row["id"], member_id=row["member_id"], session_id=row["session_id"],
        lesson_package_id=row["lesson_package_id"], status=row["status"],
        booking_id=row["booking_id"], joined_at=from_db_utc(row["joined_at"]),
        closed_at=None if closed_at is None else from_db_utc(closed_at),
        queue_position=row["queue_position"],
    )


class WaitlistRepository:
    """使用调用方Session，失败抛StorageError；候补锁位于预约锁之后。"""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, waitlist_id: int) -> WaitlistView | None:
        """读取详情并计算waiting位置；未找到返回None。"""
        raise NotImplementedError

    def list(
        self, query: WaitlistQuery, *, scope_member_id: int | None,
    ) -> Page[WaitlistView]:
        """按明确的本人或员工范围分页，total和内容使用同一快照。"""
        raise NotImplementedError

    def get_summary(self, session_id: int) -> WaitlistSummaryView:
        """只返回课次编号与waiting人数，由服务验证本课教练权限。"""
        raise NotImplementedError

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
        """按固定时刻定位有空位或已开课且仍有waiting的课次，按id升序。"""
        raise NotImplementedError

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
        """按全局锁序锁定当前候补，未找到返回None。"""
        raise NotImplementedError

    def create(self, data: WaitlistInput, joined_at: datetime) -> WaitlistView:
        """写入waiting记录，返回含位置的View；互斥与满员已由服务检查。"""
        raise NotImplementedError

    def set_state(
        self, waitlist_id: int, *, status: WaitlistStatus,
        booking_id: int | None, closed_at: datetime,
    ) -> WaitlistView:
        """持候补锁后写终态、关联预约和结束时间；状态规则由服务校验。"""
        raise NotImplementedError
