"""消课记录数据访问。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, bindparam, column, select, table, text

from src.db.support import from_db_utc, to_db_utc
from src.models.contracts import ConsumptionView

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


_CONSUMPTIONS = table(
    "consumption_records", column("id"), column("booking_id"), column("lesson_package_id"),
    column("lessons_used"), column("completed_at", DateTime), column("operator_id"),
)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class ConsumptionRepository:
    """消课记录数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def get_by_booking(self, booking_id: int) -> ConsumptionView | None:
        """预约已加锁后，以锁定当前读读取已有消课结果，供重复请求复用。

        返回：ConsumptionView | None。"""
        row = self._session.execute(
            select(_CONSUMPTIONS).where(_CONSUMPTIONS.c.booking_id == booking_id).with_for_update(),
        ).mappings().first()
        if row is None:
            return None
        return ConsumptionView(
            id=int(row["id"]), booking_id=int(row["booking_id"]),
            lesson_package_id=int(row["lesson_package_id"]), lessons_used=int(row["lessons_used"]),
            completed_at=from_db_utc(row["completed_at"]), operator_id=int(row["operator_id"]),
        )

    def create(
        self,
        *,
        booking_id: int,
        lesson_package_id: int,
        lessons_used: int,
        completed_at: datetime,
        operator_id: int,
    ) -> ConsumptionView:
        """保存唯一消课记录，与扣减私教节数共用事务。

        completed_at 是服务在锁内生成的结算时刻，按 UTC 写入。
        预约编号的唯一约束冲突不在仓储处理，原样抛出交由 Logic 回滚后核实原记录。
        返回：ConsumptionView。"""
        result = self._session.execute(
            text("""
                INSERT INTO consumption_records (
                    booking_id, lesson_package_id, lessons_used, completed_at, operator_id
                ) VALUES (
                    :booking_id, :lesson_package_id, :lessons_used, :completed_at, :operator_id
                )
            """).bindparams(bindparam("completed_at", type_=DateTime())),
            {
                "booking_id": booking_id, "lesson_package_id": lesson_package_id,
                "lessons_used": lessons_used, "completed_at": to_db_utc(completed_at),
                "operator_id": operator_id,
            },
        )
        return ConsumptionView(
            id=int(result.lastrowid), booking_id=booking_id, lesson_package_id=lesson_package_id,
            lessons_used=lessons_used, completed_at=_utc(completed_at), operator_id=operator_id,
        )
