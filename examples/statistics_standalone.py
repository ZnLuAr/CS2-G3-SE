"""器械与体测统计单文件演示。

这个文件不依赖项目中的 src 目录，只需要 Python 3.10 以上。
运行命令：
    python -B -X utf8 examples/statistics_standalone.py
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal


EquipmentStatus = Literal["available", "maintenance", "retired"]


@dataclass(frozen=True, kw_only=True)
class EquipmentView:
    """器械的只读展示数据。"""

    id: int
    asset_code: str
    name: str
    location: str
    status: EquipmentStatus
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, kw_only=True)
class MaintenanceView:
    """维修记录的只读展示数据。"""

    id: int
    equipment_id: int
    description: str
    reported_at: datetime
    resolved_at: datetime | None
    operator_id: int
    resolved_by: int | None


@dataclass(frozen=True, kw_only=True)
class MeasurementView:
    """一条体测记录的只读展示数据。"""

    id: int
    member_id: int
    coach_id: int
    measured_at: datetime
    created_at: datetime
    height_cm: Decimal
    weight_kg: Decimal
    body_fat_pct: Decimal | None


@dataclass(frozen=True, kw_only=True)
class EquipmentLocationStatistics:
    """一个位置内的器械状态数量。"""

    location: str
    total_count: int
    available_count: int
    maintenance_count: int
    retired_count: int


@dataclass(frozen=True, kw_only=True)
class EquipmentStatistics:
    """器械状态与维修统计结果。"""

    total_count: int
    available_count: int
    maintenance_count: int
    retired_count: int
    available_rate_pct: Decimal | None
    maintenance_rate_pct: Decimal | None
    maintenance_record_count: int
    open_maintenance_count: int
    resolved_maintenance_count: int
    maintenance_resolution_rate_pct: Decimal | None
    by_location: tuple[EquipmentLocationStatistics, ...]


@dataclass(frozen=True, kw_only=True)
class MemberMeasurementStatistics:
    """一位会员的首末次体测变化。"""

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
    """体测记录的会员汇总结果。"""

    record_count: int
    member_count: int
    body_fat_record_count: int
    members: tuple[MemberMeasurementStatistics, ...]


class StatisticsInputError(ValueError):
    """统计输入不符合约定。"""


_VALID_EQUIPMENT_STATUSES = frozenset({"available", "maintenance", "retired"})
_PERCENT = Decimal("100")
_TWO_PLACES = Decimal("0.01")


def _rate(part: int, total: int) -> Decimal | None:
    """返回百分比，分母为零时返回 None。"""
    if total == 0:
        return None
    return (Decimal(part) * _PERCENT / Decimal(total)).quantize(
        _TWO_PLACES, rounding=ROUND_HALF_UP,
    )


def summarize_equipment(
    equipment: Iterable[EquipmentView],
    maintenance: Iterable[MaintenanceView] = (),
) -> EquipmentStatistics:
    """汇总器械状态、位置和维修情况。"""
    equipment_rows: list[EquipmentView] = []
    equipment_ids: set[int] = set()
    for record in equipment:
        if not isinstance(record, EquipmentView):
            raise StatisticsInputError("器械统计只接受 EquipmentView 记录")
        if record.id in equipment_ids:
            raise StatisticsInputError("器械统计不能包含重复的器械编号")
        if record.status not in _VALID_EQUIPMENT_STATUSES:
            raise StatisticsInputError("器械状态不在允许范围内")
        equipment_ids.add(record.id)
        equipment_rows.append(record)

    maintenance_rows: list[MaintenanceView] = []
    maintenance_ids: set[int] = set()
    for record in maintenance:
        if not isinstance(record, MaintenanceView):
            raise StatisticsInputError("维修统计只接受 MaintenanceView 记录")
        if record.id in maintenance_ids:
            raise StatisticsInputError("器械统计不能包含重复的维修编号")
        if record.equipment_id not in equipment_ids:
            raise StatisticsInputError("维修记录指向了统计范围外的器械")
        if (record.resolved_at is None) != (record.resolved_by is None):
            raise StatisticsInputError("维修完成时刻和完成人必须同时存在或同时为空")
        maintenance_ids.add(record.id)
        maintenance_rows.append(record)

    status_counts = {"available": 0, "maintenance": 0, "retired": 0}
    location_counts: dict[str, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "available": 0, "maintenance": 0, "retired": 0},
    )
    for record in sorted(equipment_rows, key=lambda item: item.id):
        status_counts[record.status] += 1
        location = location_counts[record.location]
        location["total"] += 1
        location[record.status] += 1

    resolved = sum(record.resolved_at is not None for record in maintenance_rows)
    total = len(equipment_rows)
    by_location = tuple(
        EquipmentLocationStatistics(
            location=location,
            total_count=counts["total"],
            available_count=counts["available"],
            maintenance_count=counts["maintenance"],
            retired_count=counts["retired"],
        )
        for location, counts in sorted(location_counts.items())
    )
    return EquipmentStatistics(
        total_count=total,
        available_count=status_counts["available"],
        maintenance_count=status_counts["maintenance"],
        retired_count=status_counts["retired"],
        available_rate_pct=_rate(status_counts["available"], total),
        maintenance_rate_pct=_rate(status_counts["maintenance"], total),
        maintenance_record_count=len(maintenance_rows),
        open_maintenance_count=len(maintenance_rows) - resolved,
        resolved_maintenance_count=resolved,
        maintenance_resolution_rate_pct=_rate(resolved, len(maintenance_rows)),
        by_location=by_location,
    )


def summarize_measurements(
    measurements: Iterable[MeasurementView],
) -> MeasurementStatistics:
    """按会员汇总记录数、体脂记录数和首末次变化。"""
    rows_by_member: dict[int, list[MeasurementView]] = defaultdict(list)
    seen_ids: set[int] = set()
    for record in measurements:
        if not isinstance(record, MeasurementView):
            raise StatisticsInputError("体测统计只接受 MeasurementView 记录")
        if record.id in seen_ids:
            raise StatisticsInputError("体测统计不能包含重复的体测编号")
        if record.measured_at.tzinfo is None or record.measured_at.utcoffset() is None:
            raise StatisticsInputError("体测统计的测量时刻必须包含时区")
        seen_ids.add(record.id)
        rows_by_member[record.member_id].append(record)

    members: list[MemberMeasurementStatistics] = []
    for member_id, rows in sorted(rows_by_member.items()):
        rows.sort(key=lambda item: (item.measured_at, item.id))
        first, last = rows[0], rows[-1]
        has_multiple = len(rows) >= 2
        body_fat_pair = (
            has_multiple
            and first.body_fat_pct is not None
            and last.body_fat_pct is not None
        )
        members.append(MemberMeasurementStatistics(
            member_id=member_id,
            record_count=len(rows),
            body_fat_record_count=sum(row.body_fat_pct is not None for row in rows),
            first_measured_at=first.measured_at,
            last_measured_at=last.measured_at,
            height_delta_cm=last.height_cm - first.height_cm if has_multiple else None,
            weight_delta_kg=last.weight_kg - first.weight_kg if has_multiple else None,
            body_fat_delta_pct=(
                last.body_fat_pct - first.body_fat_pct if body_fat_pair else None
            ),
        ))

    return MeasurementStatistics(
        record_count=len(seen_ids),
        member_count=len(rows_by_member),
        body_fat_record_count=sum(
            member.body_fat_record_count for member in members
        ),
        members=tuple(members),
    )


def _time(day: int, hour: int = 9) -> datetime:
    """生成演示使用的 UTC 时刻。"""
    return datetime(2026, 11, day, hour, tzinfo=timezone.utc)


def build_demo_records() -> tuple[
    tuple[EquipmentView, ...],
    tuple[MaintenanceView, ...],
    tuple[MeasurementView, ...],
]:
    """准备覆盖三种器械状态和多次体测变化的演示数据。"""
    equipment = (
        EquipmentView(
            id=1, asset_code="EQ-001", name="跑步机", location="有氧区",
            status="available", created_at=_time(1), updated_at=_time(1),
        ),
        EquipmentView(
            id=2, asset_code="EQ-002", name="深蹲架", location="力量区",
            status="maintenance", created_at=_time(1), updated_at=_time(8),
        ),
        EquipmentView(
            id=3, asset_code="EQ-003", name="划船机", location="有氧区",
            status="available", created_at=_time(1), updated_at=_time(1),
        ),
        EquipmentView(
            id=4, asset_code="EQ-004", name="旧动感单车", location="有氧区",
            status="retired", created_at=_time(1), updated_at=_time(10),
        ),
    )
    maintenance = (
        MaintenanceView(
            id=11, equipment_id=1, description="皮带松动", reported_at=_time(2),
            resolved_at=_time(3), operator_id=101, resolved_by=102,
        ),
        MaintenanceView(
            id=12, equipment_id=2, description="横杆固定处异响", reported_at=_time(8),
            resolved_at=None, operator_id=103, resolved_by=None,
        ),
    )
    measurements = (
        MeasurementView(
            id=31, member_id=7, coach_id=20, measured_at=_time(1),
            created_at=_time(1, 10), height_cm=Decimal("175.00"),
            weight_kg=Decimal("80.00"), body_fat_pct=Decimal("24.00"),
        ),
        MeasurementView(
            id=32, member_id=7, coach_id=20, measured_at=_time(15),
            created_at=_time(15, 10), height_cm=Decimal("175.00"),
            weight_kg=Decimal("76.50"), body_fat_pct=Decimal("21.50"),
        ),
        MeasurementView(
            id=33, member_id=7, coach_id=20, measured_at=_time(29),
            created_at=_time(29, 10), height_cm=Decimal("175.00"),
            weight_kg=Decimal("75.00"), body_fat_pct=None,
        ),
        MeasurementView(
            id=34, member_id=8, coach_id=21, measured_at=_time(20),
            created_at=_time(20, 10), height_cm=Decimal("163.00"),
            weight_kg=Decimal("55.00"), body_fat_pct=Decimal("23.00"),
        ),
    )
    return equipment, maintenance, measurements


def _percent(value: Decimal | None) -> str:
    """把可选百分比转换成展示文字。"""
    return "暂无" if value is None else f"{value:.2f}%"


def _text(value: str) -> str:
    """使终端控制字符可见。"""
    return "".join(
        character if character.isprintable() else repr(character)[1:-1]
        for character in value
    )


def format_equipment_statistics(stats: EquipmentStatistics) -> str:
    """生成器械统计报告。"""
    lines = [
        "器械统计",
        f"器械总数：{stats.total_count}",
        f"可用：{stats.available_count}（{_percent(stats.available_rate_pct)}）",
        f"维修中：{stats.maintenance_count}（{_percent(stats.maintenance_rate_pct)}）",
        f"已报废：{stats.retired_count}",
        f"维修记录：{stats.maintenance_record_count}；"
        f"未完成：{stats.open_maintenance_count}；"
        f"已完成：{stats.resolved_maintenance_count}；"
        f"解决率：{_percent(stats.maintenance_resolution_rate_pct)}",
        "按位置：",
    ]
    lines.extend(
        f"- {_text(item.location)}：共 {item.total_count}，"
        f"可用 {item.available_count}，维修中 {item.maintenance_count}，"
        f"报废 {item.retired_count}"
        for item in stats.by_location
    )
    return "\n".join(lines)


def format_measurement_statistics(
    stats: MeasurementStatistics,
) -> str:
    """生成体测统计报告，时间按中国标准时间 UTC+8 展示。"""
    zone = timezone(timedelta(hours=8))
    lines = [
        "体测统计",
        f"体测记录：{stats.record_count}",
        f"会员数量：{stats.member_count}",
        f"包含体脂率的记录：{stats.body_fat_record_count}",
        "按会员汇总：",
    ]
    for item in stats.members:
        first = item.first_measured_at.astimezone(zone).strftime("%Y-%m-%d %H:%M")
        last = item.last_measured_at.astimezone(zone).strftime("%Y-%m-%d %H:%M")
        height = (
            "暂无" if item.height_delta_cm is None
            else f"{item.height_delta_cm:+.2f} cm"
        )
        weight = (
            "暂无" if item.weight_delta_kg is None
            else f"{item.weight_delta_kg:+.2f} kg"
        )
        fat = (
            "暂无" if item.body_fat_delta_pct is None
            else f"{item.body_fat_delta_pct:+.2f} 个百分点"
        )
        lines.append(
            f"- 会员 {item.member_id}：{item.record_count} 条，"
            f"首测 {first}，末测 {last}，"
            f"身高变化 {height}，体重变化 {weight}，体脂变化 {fat}"
        )
    return "\n".join(lines)


def main() -> int:
    """运行固定数据演示。"""
    equipment, maintenance, measurements = build_demo_records()
    equipment_stats = summarize_equipment(equipment, maintenance)
    measurement_stats = summarize_measurements(measurements)
    print(format_equipment_statistics(equipment_stats))
    print()
    print(format_measurement_statistics(measurement_stats))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
