"""器械和体测统计的纯计算测试。"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from src.errors import InvalidInputError
from src.models.contracts import EquipmentView, MaintenanceView, MeasurementView
from src.services.statistics_service import summarize_equipment, summarize_measurements
from examples.statistics_demo import format_measurement_statistics

NOW = datetime(2026, 11, 1, 8, tzinfo=timezone.utc)


def equipment(
    equipment_id: int,
    *,
    location: str = "有氧区",
    status: str = "available",
) -> EquipmentView:
    return EquipmentView(
        id=equipment_id, asset_code=f"EQ-{equipment_id:03d}", name="器械",
        location=location, status=status, created_at=NOW, updated_at=NOW,
    )


def maintenance(
    maintenance_id: int,
    equipment_id: int,
    *,
    resolved: bool = False,
) -> MaintenanceView:
    return MaintenanceView(
        id=maintenance_id, equipment_id=equipment_id, description="故障",
        reported_at=NOW, resolved_at=NOW + timedelta(hours=1) if resolved else None,
        operator_id=101, resolved_by=102 if resolved else None,
    )


def measurement(
    measurement_id: int,
    *,
    member_id: int = 7,
    day: int = 1,
    height: str = "175.00",
    weight: str = "80.00",
    body_fat: str | None = "24.00",
) -> MeasurementView:
    measured_at = datetime(2026, 11, day, 8, tzinfo=timezone.utc)
    return MeasurementView(
        id=measurement_id, member_id=member_id, coach_id=20,
        measured_at=measured_at, created_at=measured_at + timedelta(hours=1),
        height_cm=Decimal(height), weight_kg=Decimal(weight),
        body_fat_pct=None if body_fat is None else Decimal(body_fat),
    )


def test_equipment_statistics_counts_status_locations_and_repairs():
    stats = summarize_equipment(
        [
            equipment(1),
            equipment(2, location="力量区", status="maintenance"),
            equipment(3),
            equipment(4, status="retired"),
        ],
        [maintenance(11, 1, resolved=True), maintenance(12, 2)],
    )

    assert (stats.total_count, stats.available_count, stats.maintenance_count, stats.retired_count) == (4, 2, 1, 1)
    assert stats.available_rate_pct == Decimal("50.00")
    assert stats.maintenance_rate_pct == Decimal("25.00")
    assert stats.retired_rate_pct == Decimal("25.00")
    assert (stats.maintenance_record_count, stats.open_maintenance_count, stats.resolved_maintenance_count) == (2, 1, 1)
    assert stats.maintenance_resolution_rate_pct == Decimal("50.00")
    assert [(item.location, item.total_count, item.available_count) for item in stats.by_location] == [
        ("力量区", 1, 0),
        ("有氧区", 3, 2),
    ]


def test_empty_equipment_uses_zero_counts_and_undefined_rates():
    stats = summarize_equipment([])

    assert stats.total_count == 0
    assert stats.available_rate_pct is None
    assert stats.retired_rate_pct is None
    assert stats.maintenance_resolution_rate_pct is None
    assert stats.by_location == ()


def test_equipment_statistics_rejects_duplicate_and_orphan_records():
    with pytest.raises(InvalidInputError, match="重复"):
        summarize_equipment([equipment(1), equipment(1)])
    with pytest.raises(InvalidInputError, match="范围外"):
        summarize_equipment([equipment(1)], [maintenance(11, 2)])


def test_equipment_statistics_rejects_invalid_status_and_incomplete_repair():
    with pytest.raises(InvalidInputError, match="状态"):
        summarize_equipment([equipment(1, status="broken")])
    incomplete = replace(maintenance(11, 1), resolved_at=NOW)
    with pytest.raises(InvalidInputError, match="同时存在或同时为空"):
        summarize_equipment([equipment(1)], [incomplete])


def test_equipment_statistics_rejects_duplicate_maintenance_ids():
    with pytest.raises(InvalidInputError, match="重复的维修编号"):
        summarize_equipment([equipment(1)], [maintenance(11, 1), maintenance(11, 1)])


def test_equipment_statistics_rounds_non_divisible_percentage():
    stats = summarize_equipment([
        equipment(1, status="retired"),
        equipment(2, status="retired"),
        equipment(3),
    ])

    assert stats.retired_rate_pct == Decimal("66.67")


def test_measurement_statistics_uses_chronological_first_and_last():
    stats = summarize_measurements([
        measurement(33, day=29, weight="75.00", body_fat=None),
        measurement(31, day=1, weight="80.00", body_fat="24.00"),
        measurement(32, day=15, weight="76.50", body_fat="21.50"),
    ])

    assert (stats.record_count, stats.member_count, stats.body_fat_record_count) == (3, 1, 2)
    member = stats.members[0]
    assert member.first_measured_at.day == 1
    assert member.last_measured_at.day == 29
    assert member.height_delta_cm == Decimal("0.00")
    assert member.weight_delta_kg == Decimal("-5.00")
    assert member.body_fat_delta_pct is None


def test_measurement_statistics_calculates_body_fat_delta():
    stats = summarize_measurements([
        measurement(31, day=1, body_fat="24.00"),
        measurement(32, day=2, body_fat="18.00"),
    ])

    assert stats.members[0].body_fat_delta_pct == Decimal("-6.00")


def test_measurement_statistics_separates_members_and_single_records():
    stats = summarize_measurements([
        measurement(31, day=1),
        measurement(32, day=2, body_fat=None),
        measurement(41, member_id=8, day=3),
    ])

    assert [item.member_id for item in stats.members] == [7, 8]
    member7, member8 = stats.members
    assert member7.record_count == 2
    assert member7.body_fat_delta_pct is None
    assert member8.record_count == 1
    assert member8.weight_delta_kg is None


def test_empty_and_duplicate_measurements():
    empty = summarize_measurements([])
    assert empty.record_count == 0
    assert empty.members == ()
    with pytest.raises(InvalidInputError, match="重复"):
        summarize_measurements([measurement(31), measurement(31)])


def test_measurement_statistics_requires_timezone():
    row = replace(measurement(31), measured_at=datetime(2026, 11, 1, 8))
    with pytest.raises(InvalidInputError, match="时区"):
        summarize_measurements([row])


def test_measurement_report_uses_store_timezone():
    stats = summarize_measurements([
        measurement(31, day=1),
        replace(measurement(32, day=1), measured_at=datetime(2026, 11, 1, 20, tzinfo=timezone.utc)),
    ])

    output = format_measurement_statistics(stats, timezone_name="Asia/Shanghai")

    assert "末测 2026-11-02 04:00" in output


def test_equipment_statistics_zero_part_yields_zero_rate():
    stats = summarize_equipment([
        equipment(1, status="maintenance"),
        equipment(2, status="retired"),
        equipment(3, status="retired"),
    ])

    assert stats.available_count == 0
    assert stats.available_rate_pct == Decimal("0.00")
    assert stats.retired_rate_pct == Decimal("66.67")


def test_equipment_without_maintenance_records_has_undefined_resolution_rate():
    stats = summarize_equipment([equipment(1), equipment(2)])

    assert stats.maintenance_record_count == 0
    assert stats.open_maintenance_count == 0
    assert stats.maintenance_resolution_rate_pct is None


def test_equipment_status_percentages_round_independently():
    stats = summarize_equipment([
        equipment(1),
        equipment(2, status="maintenance"),
        equipment(3, status="retired"),
    ])

    assert stats.available_rate_pct == Decimal("33.33")
    assert stats.maintenance_rate_pct == Decimal("33.33")
    assert stats.retired_rate_pct == Decimal("33.33")
    assert (
        stats.available_rate_pct + stats.maintenance_rate_pct + stats.retired_rate_pct
        == Decimal("99.99")
    )


def test_measurement_statistics_breaks_time_ties_by_record_id():
    stats = summarize_measurements([
        measurement(32, day=15, weight="76.00"),
        measurement(31, day=15, weight="80.00"),
    ])

    assert stats.members[0].weight_delta_kg == Decimal("-4.00")


def test_statistics_reject_non_view_records():
    with pytest.raises(InvalidInputError, match="器械统计只接受"):
        summarize_equipment([object()])
    with pytest.raises(InvalidInputError, match="维修统计只接受"):
        summarize_equipment([equipment(1)], [object()])
    with pytest.raises(InvalidInputError, match="体测统计只接受"):
        summarize_measurements([object()])


def test_statistics_accept_generator_inputs():
    equipment_stats = summarize_equipment(
        (equipment(number) for number in (1, 2, 3)),
        (maintenance(11, 1, resolved=True) for _ in (None,)),
    )
    assert equipment_stats.total_count == 3
    assert equipment_stats.resolved_maintenance_count == 1
    assert equipment_stats.maintenance_resolution_rate_pct == Decimal("100.00")

    measurement_stats = summarize_measurements(
        row for row in (
            measurement(31, day=1, weight="80.00"),
            measurement(32, day=2, weight="76.00"),
        )
    )
    assert measurement_stats.record_count == 2
    assert measurement_stats.members[0].weight_delta_kg == Decimal("-4.00")
