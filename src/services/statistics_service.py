"""器械和体测数据的只读统计。

统计函数只处理调用方已经取得的记录。器械列表可以由 EquipmentService 提供；体测列表必须先由
MeasurementService 按会员或教练的授权范围查询，再把结果传入这里。因此本模块不新增数据库查询，
也不能被用来绕过体测的本人可见或教练预约授权规则。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal, ROUND_HALF_UP

from src.errors import InvalidInputError
from src.models.contracts import EquipmentView, MaintenanceView, MeasurementView
from src.models.statistics import (
    EquipmentLocationStatistics,
    EquipmentStatistics,
    MeasurementStatistics,
    MemberMeasurementStatistics,
)

_VALID_EQUIPMENT_STATUSES = frozenset({"available", "maintenance", "retired"})
_PERCENT = Decimal("100")
_TWO_PLACES = Decimal("0.01")


def _rate(part: int, total: int) -> Decimal | None:
    """返回 part / total 的百分比；分母为零时返回 None。"""
    if total == 0:
        return None
    return (Decimal(part) * _PERCENT / Decimal(total)).quantize(
        _TWO_PLACES, rounding=ROUND_HALF_UP,
    )


def _equipment_records(
    records: Iterable[EquipmentView],
) -> tuple[list[EquipmentView], set[int]]:
    """校验器械记录并返回稳定排序后的列表及其编号集合。"""
    rows: list[EquipmentView] = []
    seen: set[int] = set()
    for record in records:
        if not isinstance(record, EquipmentView):
            raise InvalidInputError("器械统计只接受 EquipmentView 记录")
        if record.id in seen:
            raise InvalidInputError("器械统计不能包含重复的器械编号")
        if record.status not in _VALID_EQUIPMENT_STATUSES:
            raise InvalidInputError("器械状态不在允许范围内")
        seen.add(record.id)
        rows.append(record)
    rows.sort(key=lambda item: item.id)
    return rows, seen


def _maintenance_records(
    records: Iterable[MaintenanceView],
    equipment_ids: set[int],
) -> list[MaintenanceView]:
    """校验维修记录并确认每条记录都指向本次统计中的器械。"""
    rows: list[MaintenanceView] = []
    seen: set[int] = set()
    for record in records:
        if not isinstance(record, MaintenanceView):
            raise InvalidInputError("维修统计只接受 MaintenanceView 记录")
        if record.id in seen:
            raise InvalidInputError("器械统计不能包含重复的维修编号")
        if record.equipment_id not in equipment_ids:
            raise InvalidInputError("维修记录指向了统计范围外的器械")
        if (record.resolved_at is None) != (record.resolved_by is None):
            raise InvalidInputError("维修完成时刻和完成人必须同时存在或同时为空")
        seen.add(record.id)
        rows.append(record)
    rows.sort(key=lambda item: (item.reported_at, item.id))
    return rows


def summarize_equipment(
    equipment: Iterable[EquipmentView],
    maintenance: Iterable[MaintenanceView] = (),
) -> EquipmentStatistics:
    """按状态、位置和维修完成情况汇总已经查询到的器械。

    输入：器械 View 和可选维修 View。维修记录必须属于输入中的器械。
    返回：EquipmentStatistics，包含各状态数量、百分比、维修完成情况和按位置分组。
    异常：记录类型、重复编号、状态或维修完成字段不一致时抛 InvalidInputError。
    """
    equipment_rows, equipment_ids = _equipment_records(equipment)
    maintenance_rows = _maintenance_records(maintenance, equipment_ids)

    status_counts = {"available": 0, "maintenance": 0, "retired": 0}
    location_counts: dict[str, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "available": 0, "maintenance": 0, "retired": 0},
    )
    for record in equipment_rows:
        status_counts[record.status] += 1
        location = location_counts[record.location]
        location["total"] += 1
        location[record.status] += 1

    resolved = sum(record.resolved_at is not None for record in maintenance_rows)
    open_count = len(maintenance_rows) - resolved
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
        retired_rate_pct=_rate(status_counts["retired"], total),
        maintenance_record_count=len(maintenance_rows),
        open_maintenance_count=open_count,
        resolved_maintenance_count=resolved,
        maintenance_resolution_rate_pct=_rate(resolved, len(maintenance_rows)),
        by_location=by_location,
    )


def summarize_measurements(
    measurements: Iterable[MeasurementView],
) -> MeasurementStatistics:
    """按会员汇总已经通过 MeasurementService 权限检查的体测记录。

    输入：同一授权范围、同一查询快照内的体测 View。
    返回：记录数、会员数、体脂记录数，以及每位会员按测量时间排序后的首末变化。
    异常：记录类型不正确或编号重复时抛 InvalidInputError。
    """
    rows_by_member: dict[int, list[MeasurementView]] = defaultdict(list)
    seen_ids: set[int] = set()
    for record in measurements:
        if not isinstance(record, MeasurementView):
            raise InvalidInputError("体测统计只接受 MeasurementView 记录")
        if record.id in seen_ids:
            raise InvalidInputError("体测统计不能包含重复的体测编号")
        if record.measured_at.tzinfo is None or record.measured_at.utcoffset() is None:
            raise InvalidInputError("体测统计的测量时刻必须包含时区")
        seen_ids.add(record.id)
        rows_by_member[record.member_id].append(record)

    members: list[MemberMeasurementStatistics] = []
    for member_id, rows in sorted(rows_by_member.items()):
        rows.sort(key=lambda item: (item.measured_at, item.id))
        first, last = rows[0], rows[-1]
        has_multiple = len(rows) >= 2
        body_fat_pair = has_multiple and first.body_fat_pct is not None and last.body_fat_pct is not None
        members.append(MemberMeasurementStatistics(
            member_id=member_id,
            record_count=len(rows),
            body_fat_record_count=sum(row.body_fat_pct is not None for row in rows),
            first_measured_at=first.measured_at,
            last_measured_at=last.measured_at,
            height_delta_cm=last.height_cm - first.height_cm if has_multiple else None,
            weight_delta_kg=last.weight_kg - first.weight_kg if has_multiple else None,
            body_fat_delta_pct=last.body_fat_pct - first.body_fat_pct if body_fat_pair else None,
        ))

    return MeasurementStatistics(
        record_count=len(seen_ids),
        member_count=len(rows_by_member),
        body_fat_record_count=sum(
            member.body_fat_record_count for member in members
        ),
        members=tuple(members),
    )
