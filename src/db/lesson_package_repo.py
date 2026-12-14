"""私教课包数据访问。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, column, func, insert, or_, select, table, update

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

        只写 10 个业务列：available_lessons 是生成列（remaining_lessons - reserved_lessons）、
        created_at/updated_at 由数据库维护，均不写入。名称与课节数是销售事务内锁定的
        产品快照；日期与初始余额由服务按合同传入，仓储不判断。

        返回：LessonPackage（锁定当前读回读）。异常：IntegrityError 原样抛出；
        驱动未返回编号抛 StorageError。
        """
        result = self._session.execute(
            insert(_LESSON_PACKAGES).values(
                member_id=data.member_id,
                product_id=data.product_id,
                purchase_sale_item_id=data.purchase_sale_item_id,
                name=data.name,
                total_lessons=data.total_lessons,
                remaining_lessons=data.remaining_lessons,
                reserved_lessons=data.reserved_lessons,
                valid_from=data.valid_from,
                valid_until=data.valid_until,
                status=data.status,
            )
        )
        package_id = result.lastrowid
        if not package_id:
            raise StorageError("保存私教课包失败")
        return self._current(int(package_id))

    def get(
        self, lesson_package_id: int
    ) -> LessonPackage | None:
        """查询私教课包详情；未找到返回 None，由服务转成异常。

        available_lessons 直接读取生成列。返回：LessonPackage | None。
        """
        row = self._session.execute(
            select(_LESSON_PACKAGES).where(_LESSON_PACKAGES.c.id == lesson_package_id),
        ).mappings().first()
        return None if row is None else _package(row)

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

        valid_on：生效日不晚于该日，且无期限或失效日晚于该日（无期限课包恒命中）；
        expires_before：有期限且失效日严格早于该日（无期限课包不命中）；
        available_lessons_at_most：可用课节（生成列）不超过该值。
        稳定排序 id ASC；总数与分页使用同一组过滤条件（合同 12.9.1）。

        返回：tuple[list[LessonPackage], int]；空结果为 ([], 0)。
        """
        conditions = _package_conditions(query)
        total = self._session.execute(
            select(func.count()).select_from(_LESSON_PACKAGES).where(*conditions)
        ).scalar_one()
        paging = query.paging
        offset = (paging.page - 1) * paging.page_size
        rows = self._session.execute(
            select(_LESSON_PACKAGES)
            .where(*conditions)
            .order_by(_LESSON_PACKAGES.c.id.asc())
            .limit(paging.page_size)
            .offset(offset)
        ).mappings().all()
        return [_package(row) for row in rows], int(total or 0)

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

        不带当前状态条件：重复作废的幂等由服务在锁定复核后决定是否调用本方法。
        状态前置校验（占用非零、存在开放预约时拒绝）在服务层完成，仓储只写状态。

        异常：记录不存在抛 StorageError。返回：LessonPackage（锁定当前读回读）。
        """
        self._session.execute(
            update(_LESSON_PACKAGES)
            .where(_LESSON_PACKAGES.c.id == lesson_package_id)
            .values(status=status)
        )
        return self._current(lesson_package_id)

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


def _package_conditions(query: LessonPackageQuery) -> list:
    """把查询条件转换成 Core 谓词列表，各条件之间按 AND 组合。"""
    conditions = []
    if query.member_id is not None:
        conditions.append(_LESSON_PACKAGES.c.member_id == query.member_id)
    if query.status is not None:
        conditions.append(_LESSON_PACKAGES.c.status == query.status)
    if query.valid_on is not None:
        conditions.append(_LESSON_PACKAGES.c.valid_from <= query.valid_on)
        conditions.append(or_(
            _LESSON_PACKAGES.c.valid_until.is_(None),
            _LESSON_PACKAGES.c.valid_until > query.valid_on,
        ))
    if query.expires_before is not None:
        conditions.append(_LESSON_PACKAGES.c.valid_until.is_not(None))
        conditions.append(_LESSON_PACKAGES.c.valid_until < query.expires_before)
    if query.available_lessons_at_most is not None:
        conditions.append(
            _LESSON_PACKAGES.c.available_lessons <= query.available_lessons_at_most
        )
    return conditions
