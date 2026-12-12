"""器械和体测统计的固定输出类型。

这些对象由已经取得权限的数据计算而来，不包含数据库连接，也不包含体测明细以外的个人信息。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True, kw_only=True)
class EquipmentLocationStatistics:
    """一个存放位置内的器械状态数量。"""

    location: str
    total_count: int
    available_count: int
    maintenance_count: int
    retired_count: int


@dataclass(frozen=True, kw_only=True)
class EquipmentStatistics:
    """器械状态和维修记录的汇总结果。

    百分比字段在分母为零时为 None。例如还没有维修记录时，维修解决率为 None，而不是 0%。
    三个状态百分比各自独立舍入，合计可能不等于 100，例如三台器械各占一种状态时合计为 99.99。
    """

    total_count: int
    available_count: int
    maintenance_count: int
    retired_count: int
    available_rate_pct: Decimal | None
    maintenance_rate_pct: Decimal | None
    retired_rate_pct: Decimal | None
    maintenance_record_count: int
    open_maintenance_count: int
    resolved_maintenance_count: int
    maintenance_resolution_rate_pct: Decimal | None
    by_location: tuple[EquipmentLocationStatistics, ...]


@dataclass(frozen=True, kw_only=True)
class MemberMeasurementStatistics:
    """一个会员在统计范围内的体测变化。

    变化值使用按测量时刻和记录编号排序后的首条与末条记录计算。只有一条记录时，
    三项变化均为 None；体脂率在首末任一条为空时也为 None。
    """

    member_id: int
    record_count: int
    body_fat_record_count: int
    first_measured_at: datetime
    last_measured_at: datetime
    height_delta_cm: Decimal | None
    weight_delta_kg: Decimal | None
    body_fat_delta_pct: Decimal | None


@dataclass(frozen=True, kw_only=True)
class MeasurementStatistics:
    """一组已获授权的体测记录按会员汇总后的结果。"""

    record_count: int
    member_count: int
    body_fat_record_count: int
    members: tuple[MemberMeasurementStatistics, ...]
