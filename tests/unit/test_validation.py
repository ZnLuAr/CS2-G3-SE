"""服务层共用输入校验（src/services/validation.py）：编号与带时区时刻的边界与提示文字。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from src.errors import InvalidInputError
from src.services.validation import MAX_ID, require_positive_id, require_timestamp


@pytest.mark.parametrize("value", [1, 7, MAX_ID])
def test_positive_id_returns_the_value(value):
    assert require_positive_id(value, "会员编号") is value


@pytest.mark.parametrize("value", [0, -1, MAX_ID + 1, True, False, 1.0, "1", None])
def test_positive_id_rejects_anything_but_an_in_range_int(value):
    with pytest.raises(InvalidInputError, match="^会员编号必须是有效的正整数$"):
        require_positive_id(value, "会员编号")


def test_positive_id_names_the_default_label():
    with pytest.raises(InvalidInputError, match="^编号必须是有效的正整数$"):
        require_positive_id(0)


def test_timestamp_converts_to_utc():
    value = datetime(2026, 11, 30, 8, 0, tzinfo=timezone(timedelta(hours=8)))

    assert require_timestamp(value) == datetime(2026, 11, 30, 0, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("value", [
    datetime(2026, 11, 30, 8, 0),
    "2026-11-30T08:00:00+08:00",
    None,
])
def test_timestamp_requires_a_timezone_aware_datetime(value):
    with pytest.raises(InvalidInputError, match="^时刻必须包含时区信息$"):
        require_timestamp(value)


@pytest.mark.parametrize("value", [
    datetime(999, 12, 31, 23, 59, 59, tzinfo=timezone.utc),
    datetime(1000, 1, 1, tzinfo=timezone(timedelta(hours=8))),
    datetime(1, 1, 1, tzinfo=timezone(timedelta(hours=8))),
    datetime(9999, 12, 31, 23, 59, 59, tzinfo=timezone(timedelta(hours=-8))),
])
def test_timestamp_rejects_time_outside_database_range(value):
    """换算到 UTC 后早于 1000 年或超出 datetime 上限的时刻都写不进 DATETIME 列。"""
    with pytest.raises(InvalidInputError, match="^时刻超出数据库可用范围$"):
        require_timestamp(value)
