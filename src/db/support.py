"""数据库层的共用辅助：UTC 时间与带时区时间之间的转换，以及 MySQL 错误码判断。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.exc import IntegrityError


def from_db_utc(value: datetime | str) -> datetime:
    """把数据库返回的 UTC 时刻转换为带时区的 datetime。"""
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def to_db_utc(value: datetime) -> datetime:
    """把带时区的时刻转换为 UTC DATETIME 列的值。"""
    if value.utcoffset() is None:
        raise ValueError("写入数据库的时刻必须带时区")
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def is_duplicate_key(exc: IntegrityError) -> bool:
    """判断完整性错误是否为 MySQL 1062（唯一键重复）。

    用例层据此决定是否换新事务重试：同一请求编号并发建档（合同 12.7.3）和同一预约并发消课
    只对这类冲突重试，其他完整性错误和其他数据库错误一样转成 StorageError。
    仓储层据此区分唯一键冲突与其他完整性错误：课程标签和评价的插入只把 1062 转成 ConflictError，
    其他完整性错误原样抛出。
    """
    args = getattr(exc.orig, "args", ())
    return bool(args) and args[0] == 1062
