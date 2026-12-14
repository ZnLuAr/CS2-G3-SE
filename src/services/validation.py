"""服务层共用的输入校验：编号与带时区时刻。"""

from __future__ import annotations

from datetime import datetime, timezone

from src.errors import InvalidInputError

# BIGINT 有符号上限；编号与分页位置都按数据库列范围校验。
MAX_ID = 2**63 - 1


def require_positive_id(value: int, label: str = "编号") -> int:
    """校验编号是数据库 BIGINT 范围内的正整数，返回原值。

    输入：待校验的整数和提示里用的字段名；bool 不算整数。
    异常：非法时抛 InvalidInputError，提示为「{label}必须是有效的正整数」。
    """
    if type(value) is not int or not 1 <= value <= MAX_ID:
        raise InvalidInputError(f"{label}必须是有效的正整数")
    return value


def require_timestamp(value: datetime) -> datetime:
    """校验时刻带时区且在数据库可用范围内，返回换算到 UTC 的时刻。

    输入：datetime。
    异常：不带时区抛 InvalidInputError（时刻必须包含时区信息）；
    换算溢出或早于 1000 年抛 InvalidInputError（时刻超出数据库可用范围）。
    """
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise InvalidInputError("时刻必须包含时区信息")
    try:
        utc = value.astimezone(timezone.utc)
    except (OverflowError, ValueError) as exc:
        raise InvalidInputError("时刻超出数据库可用范围") from exc
    if utc.year < 1000:
        raise InvalidInputError("时刻超出数据库可用范围")
    return utc
