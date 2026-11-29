"""课程推荐单元测试共用的时间替身与数据库时刻换算。"""

from __future__ import annotations

from datetime import datetime, timezone


def stored(value: datetime) -> datetime:
    """把带时区时刻换成数据库保存的 naive UTC 值。"""
    return value.astimezone(timezone.utc).replace(tzinfo=None)


class _ClockMeta(type):
    def __instancecheck__(cls, value):
        return isinstance(value, datetime)


def clock_at(monkeypatch, target: str, moment: datetime) -> None:
    """把 target 指向的模块属性 datetime 换成固定时钟：带时区调用 now() 返回 moment。

    被替换模块里的 isinstance(x, datetime) 对真实 datetime 仍然成立，便于验证固定时刻下的期限判断。
    """
    class Clock(datetime, metaclass=_ClockMeta):
        @classmethod
        def now(cls, tz=None):
            return moment if tz is not None else stored(moment)

    monkeypatch.setattr(target, Clock)
