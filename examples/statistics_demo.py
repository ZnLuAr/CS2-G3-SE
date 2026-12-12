"""器械与体测统计的可运行示例。

运行前提：在包含本文件的仓库根目录执行。
运行命令：python -B -X utf8 -m examples.statistics_demo
示例使用固定演示数据，不连接 MySQL，也不读取真实会员资料。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from src.models.contracts import EquipmentView, MaintenanceView, MeasurementView
from src.models.statistics import EquipmentStatistics, MeasurementStatistics
from src.services.statistics_service import summarize_equipment, summarize_measurements


@dataclass(frozen=True)
class DemoRecords:
    """一次演示需要的器械、维修和体测记录。"""

    equipment: tuple[EquipmentView, ...]
    maintenance: tuple[MaintenanceView, ...]
    measurements: tuple[MeasurementView, ...]


def _time(day: int, hour: int = 9) -> datetime:
    """生成演示用的 UTC 时刻。"""
    return datetime(2026, 11, day, hour, tzinfo=timezone.utc)


def build_demo_records() -> DemoRecords:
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
    return DemoRecords(
        equipment=equipment, maintenance=maintenance, measurements=measurements,
    )


def _percent(value: Decimal | None) -> str:
    """把可选百分比转成便于阅读的文字。"""
    return "暂无" if value is None else f"{value:.2f}%"


def _text(value: str) -> str:
    """使终端控制字符可见，避免数据改变报告版式。"""
    return "".join(character if character.isprintable() else repr(character)[1:-1] for character in value)


def format_equipment_statistics(stats: EquipmentStatistics) -> str:
    """把器械统计结果转换成中文多行文本。"""
    lines = [
        "器械统计",
        f"器械总数：{stats.total_count}",
        f"可用：{stats.available_count}（{_percent(stats.available_rate_pct)}）",
        f"维修中：{stats.maintenance_count}（{_percent(stats.maintenance_rate_pct)}）",
        f"已报废：{stats.retired_count}（{_percent(stats.retired_rate_pct)}）",
        f"维修记录：{stats.maintenance_record_count}；未完成：{stats.open_maintenance_count}；"
        f"已完成：{stats.resolved_maintenance_count}；解决率："
        f"{_percent(stats.maintenance_resolution_rate_pct)}",
        "按位置：",
    ]
    lines.extend(
        f"- {_text(item.location)}：共 {item.total_count}，可用 {item.available_count}，"
        f"维修中 {item.maintenance_count}，报废 {item.retired_count}"
        for item in stats.by_location
    )
    return "\n".join(lines)


def format_measurement_statistics(
    stats: MeasurementStatistics,
    *,
    timezone_name: str,
) -> str:
    """把体测统计结果转换成中文多行文本，时间按门店时区显示。"""
    zone = ZoneInfo(timezone_name)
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
        height = "暂无" if item.height_delta_cm is None else f"{item.height_delta_cm:+.2f} cm"
        weight = "暂无" if item.weight_delta_kg is None else f"{item.weight_delta_kg:+.2f} kg"
        fat = "暂无" if item.body_fat_delta_pct is None else f"{item.body_fat_delta_pct:+.2f} 个百分点"
        lines.append(
            f"- 会员 {item.member_id}：{item.record_count} 条，"
            f"首测 {first}，末测 {last}，"
            f"身高变化 {height}，体重变化 {weight}，体脂变化 {fat}"
        )
    return "\n".join(lines)


def main() -> int:
    """计算并打印演示统计，返回 0 表示完成。"""
    records = build_demo_records()
    equipment_stats = summarize_equipment(records.equipment, records.maintenance)
    measurement_stats = summarize_measurements(records.measurements)
    print(format_equipment_statistics(equipment_stats))
    print()
    print(format_measurement_statistics(measurement_stats, timezone_name="Asia/Shanghai"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
