"""私教课包数据访问。当前实现签到结算与预约使用的锁定与余额方法，其余方法仅声明签名。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, column, select, table, update

from src.db.support import from_db_utc
from src.errors import StorageError
from src.models.contracts import (
    LessonPackageCreate,
    LessonPackageQuery,
    LessonPackageStatus,
)
from src.models.lesson_package import LessonPackage

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


_LESSON_PACKAGES = table(
    "lesson_packages", column("id"), column("member_id"), column("product_id"),
    column("purchase_sale_item_id"), column("name"), column("total_lessons"),
    column("remaining_lessons"), column("reserved_lessons"), column("available_lessons"),
    column("valid_from", Date), column("valid_until", Date), column("status"),
    column("created_at", DateTime), column("updated_at", DateTime),
)


def _package(row) -> LessonPackage:
    values = dict(row)
    for field in ("created_at", "updated_at"):
        values[field] = from_db_utc(values[field])
    return LessonPackage(**values)


class LessonPackageRepository:
    """私教课包数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def create(self, data: LessonPackageCreate) -> LessonPackage:
        """创建私教课包；不自行提交。

        返回：LessonPackage；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("LessonPackageRepository.create 尚未实现")

    def get(
        self, lesson_package_id: int
    ) -> LessonPackage | None:
        """查询私教课包详情；未找到返回 None，由服务转成异常。

        返回：LessonPackage | None；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("LessonPackageRepository.get 尚未实现")

    def lock(
        self, lesson_package_id: int
    ) -> LessonPackage | None:
        """在当前事务锁定并读取最新课包记录，供服务在结算前复核归属、余额与占用；不提交。

        返回：LessonPackage | None，不存在时为 None，由服务转成异常。"""
        row = self._session.execute(
            select(_LESSON_PACKAGES).where(_LESSON_PACKAGES.c.id == lesson_package_id).with_for_update(),
        ).mappings().first()
        return None if row is None else _package(row)

    def list(
        self, query: LessonPackageQuery
    ) -> tuple[list[LessonPackage], int]:
        """按条件查询并返回课包列表和总数。

        返回：tuple[list[LessonPackage], int]；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("LessonPackageRepository.list 尚未实现")

    def reserve_one(self, lesson_package_id: int) -> LessonPackage:
        """预留一节课；不自行提交。

        条件更新只在占用加一后仍满足 reserved_lessons <= remaining_lessons 时生效
        （等价可用课节至少为 1，表检查 ck_lesson_packages_balances 的边界）。
        条件不满足时不改动任何行，两种情况都返回课包的当前记录，是否真的预留由
        服务对照锁定时的余额复核（合同 12.4.3 并发预约最后一节）。
        与 release_one、consume_reserved_one 同构；状态校验在服务层的锁定复核里。

        异常：记录不存在抛 StorageError。
        """
        self._session.execute(
            update(_LESSON_PACKAGES).where(
                _LESSON_PACKAGES.c.id == lesson_package_id,
                _LESSON_PACKAGES.c.reserved_lessons + 1 <= _LESSON_PACKAGES.c.remaining_lessons,
            ).values(reserved_lessons=_LESSON_PACKAGES.c.reserved_lessons + 1)
        )
        return self._current(lesson_package_id)

    def release_one(self, lesson_package_id: int) -> LessonPackage:
        """释放一节预留课：只在占用至少为 1 时把 reserved_lessons 减 1，不提交。

        条件不满足时不改动任何行；两种情况都返回课包的当前记录，是否真的释放由服务对照锁定时的余额复核。
        异常：记录不存在抛 StorageError。"""
        self._session.execute(
            update(_LESSON_PACKAGES).where(
                _LESSON_PACKAGES.c.id == lesson_package_id,
                _LESSON_PACKAGES.c.reserved_lessons >= 1,
            ).values(reserved_lessons=_LESSON_PACKAGES.c.reserved_lessons - 1)
        )
        return self._current(lesson_package_id)

    def consume_reserved_one(
        self, lesson_package_id: int
    ) -> LessonPackage:
        """消耗一节预留课：只在剩余课节与占用都至少为 1 时把两者各减 1，不提交。

        条件不满足时不改动任何行；两种情况都返回课包的当前记录，是否真的扣减由服务对照锁定时的余额复核。
        异常：记录不存在抛 StorageError。"""
        self._session.execute(
            update(_LESSON_PACKAGES).where(
                _LESSON_PACKAGES.c.id == lesson_package_id,
                _LESSON_PACKAGES.c.remaining_lessons >= 1,
                _LESSON_PACKAGES.c.reserved_lessons >= 1,
            ).values(
                remaining_lessons=_LESSON_PACKAGES.c.remaining_lessons - 1,
                reserved_lessons=_LESSON_PACKAGES.c.reserved_lessons - 1,
            )
        )
        return self._current(lesson_package_id)

    def set_status(
        self,
        lesson_package_id: int,
        status: LessonPackageStatus,
    ) -> LessonPackage:
        """设置课包状态；不自行提交。

        返回：LessonPackage；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("LessonPackageRepository.set_status 尚未实现")

    def _current(self, lesson_package_id: int) -> LessonPackage:
        """以锁定当前读读取课包记录，得到最新已提交值与本事务的修改。

        调用方已经通过 lock 持有该行的锁，再次加锁不等待。不用普通读取：它沿用事务先前一致性读建立的快照，
        条件更新未命中时会返回旧值，服务就无法对照锁定时的余额复核。"""
        row = self._session.execute(
            select(_LESSON_PACKAGES).where(_LESSON_PACKAGES.c.id == lesson_package_id).with_for_update(),
        ).mappings().first()
        if row is None:
            raise StorageError("课包记录不存在")
        return _package(row)
