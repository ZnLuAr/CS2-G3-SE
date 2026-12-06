"""CARD-01/05/06/07 与 PKG-01/02/03/07：在 MySQL 结构上验证两个产品仓储。

直接驱动 GymCardProductRepository / LessonPackageProductRepository：
真实库上核对 DECIMAL 精度、TINYINT 归一、UTC 时间列、根子表同事务回滚、
LIKE 关键词字面量、过滤与 COUNT 同条件、稳定分页和行锁阻塞。
权限、条款校验与事务边界由单元用例覆盖，本文件不做重复断言。
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timezone
from decimal import Decimal

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from src.db.connection import transaction
from src.db.gym_card_product_repo import GymCardProductRepository
from src.db.lesson_package_product_repo import LessonPackageProductRepository
from src.errors import StorageError
from src.models.contracts import (
    DurationGymCardProductTerms,
    LessonPackageProductTerms,
    NamedQuery,
    PageRequest,
    VisitGymCardProductTerms,
)


def _duration_terms(**overrides):
    values = dict(
        kind="duration", name="年卡", price=Decimal("1999.55"),
        valid_days=365, start_policy="immediate",
    )
    values.update(overrides)
    return DurationGymCardProductTerms(**values)


def _visit_terms(**overrides):
    values = dict(
        kind="visit", name="十次卡", price=Decimal("888.88"), total_entries=10
    )
    values.update(overrides)
    return VisitGymCardProductTerms(**values)


def _package_terms(**overrides):
    values = dict(
        name="私教 20 节", price=Decimal("4000.00"),
        lesson_credits=20, valid_days=180,
    )
    values.update(overrides)
    return LessonPackageProductTerms(**values)


def _create_all(engine):
    """各建一张期限卡、次卡与课包产品，返回 (期限卡编号, 次卡编号, 课包编号)。"""
    with Session(engine) as session, transaction(session):
        repo = GymCardProductRepository(session)
        duration = repo.create_duration(_duration_terms())
        visit = repo.create_visit(_visit_terms())
        package = LessonPackageProductRepository(session).create(_package_terms())
        return duration.product_id, visit.product_id, package.id


def test_create_roundtrips_decimal_boolean_utc_and_same_transaction(initialized_mysql_database):
    engine = initialized_mysql_database
    duration_id, visit_id, package_id = _create_all(engine)

    with Session(engine) as session, transaction(session):
        repo = GymCardProductRepository(session)
        duration = repo.get_duration(duration_id)
        visit = repo.get_visit(visit_id)
        duration_root = repo.get(duration_id)
        visit_root = repo.get(visit_id)
        package = LessonPackageProductRepository(session).get(package_id)

    # 子表条款字段；is_gift_enabled 是 TINYINT(1)，仓储读出后归一为 bool。
    assert duration.product_id == duration_id
    assert duration.valid_days == 365
    assert duration.start_policy == "immediate"
    assert duration.is_gift_enabled is True
    assert visit.product_id == visit_id
    assert visit.total_entries == 10

    # DECIMAL 精度：价格原样带回（价格在根表与课包表上）。
    assert duration_root.price == Decimal("1999.55")
    assert visit_root.price == Decimal("888.88")
    assert package.price == Decimal("4000.00")
    assert duration_root.is_sale_enabled is True
    assert package.is_sale_enabled is True

    # 时间列是 DATETIME(6)，仓储按 UTC 补回时区。
    for value in (duration_root, visit_root, package):
        assert value.created_at.tzinfo == timezone.utc
        assert value.updated_at.tzinfo == timezone.utc

    # get() 在真实库上组装根记录并通过子表完整性校验（含另一张子表的反向检查）。
    with Session(engine) as session:
        root = GymCardProductRepository(session).get(duration_id)
    assert root is not None and root.kind == "duration"
    assert root.is_sale_enabled is True

    # 库内原始值：根表与子表在同一事务写入，价格与布尔列按设计存储。
    with engine.connect() as connection:
        root_row = connection.execute(text(
            "SELECT kind, name, price, is_sale_enabled FROM gym_card_products WHERE id = :id"
        ), {"id": duration_id}).mappings().one()
        child_row = connection.execute(text(
            "SELECT product_id, kind, valid_days FROM duration_gym_card_products WHERE product_id = :id"
        ), {"id": duration_id}).mappings().one()
    assert root_row["kind"] == "duration"
    assert root_row["price"] == Decimal("1999.55")
    assert root_row["is_sale_enabled"] == 1
    assert child_row["kind"] == "duration" and child_row["valid_days"] == 365


def test_broken_child_write_rolls_back_root_together(initialized_mysql_database):
    """子表写入失败（valid_days=0 违反 CHECK）时，同事务的根表写入一起回滚。"""
    engine = initialized_mysql_database

    # MySQL 3819（CHECK 违反）的 SQLSTATE 不属于 23 类，PyMySQL 驱动下
    # SQLAlchemy 包装成 OperationalError 而非 IntegrityError；两者都是
    # SQLAlchemyError 子类，服务层同样转 StorageError。
    with pytest.raises((IntegrityError, OperationalError)):
        with Session(engine) as session, transaction(session):
            GymCardProductRepository(session).create_duration(
                _duration_terms(name="Broken", valid_days=0)
            )

    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM gym_card_products")) == 0
        assert connection.scalar(text("SELECT COUNT(*) FROM duration_gym_card_products")) == 0


def test_list_keyword_is_literal_filters_and_pages_stably(initialized_mysql_database):
    engine = initialized_mysql_database
    # 名称首字母互不相同，排序在 ASCII 与 utf8mb4_ai_ci 下一致，便于断言跨页顺序。
    names = {
        "A Alpha card": _duration_terms,
        "B Beta 50%_\\": _duration_terms,
        "C Beta 50xy": _visit_terms,
        "D Gamma pack": _visit_terms,
    }
    with Session(engine) as session, transaction(session):
        repo = GymCardProductRepository(session)
        created = {}
        for name, factory in names.items():
            terms = factory(name=name)
            product = (
                repo.create_duration(terms)
                if terms.kind == "duration"
                else repo.create_visit(terms)
            )
            created[name] = product.product_id

    def list_ids(**query):
        with Session(engine) as session:
            rows, total = GymCardProductRepository(session).list(
                NamedQuery(paging=PageRequest(page_size=100), **query)
            )
            return [row.id for row in rows], total

    expected_order = [
        created[name]
        for name in ("A Alpha card", "B Beta 50%_\\", "C Beta 50xy", "D Gamma pack")
    ]

    # 无条件总数与分页口径一致；跨页排序 name ASC, id ASC；越界页返回空页但总数不变。
    assert list_ids() == (expected_order, 4)
    with Session(engine) as session:
        page_repo = GymCardProductRepository(session)
        first = page_repo.list(NamedQuery(paging=PageRequest(page=1, page_size=2)))
        second = page_repo.list(NamedQuery(paging=PageRequest(page=2, page_size=2)))
        third = page_repo.list(NamedQuery(paging=PageRequest(page=3, page_size=2)))
    assert [row.id for row in first[0]] == expected_order[:2] and first[1] == 4
    assert [row.id for row in second[0]] == expected_order[2:] and second[1] == 4
    assert third[0] == [] and third[1] == 4

    # 关键词按字面量匹配：% _ \ 不作通配符。
    assert list_ids(keyword="50%_\\") == ([created["B Beta 50%_\\"]], 1)
    # 漏转义时 "50%" 作为模式会命中 C Beta 50xy；字面量匹配只命中 B。
    assert list_ids(keyword="50%") == ([created["B Beta 50%_\\"]], 1)
    # B 的名称里 "50" 后面是 "%"，不含字面量 "50_"；漏转义时 "50_" 作为
    # 模式（"50" 加任意一个字符）会同时命中 B（"50%"）与 C（"50x"）。
    assert list_ids(keyword="50_") == ([], 0)
    assert list_ids(keyword="50xy") == ([created["C Beta 50xy"]], 1)
    assert list_ids(keyword="\\") == ([created["B Beta 50%_\\"]], 1)
    assert list_ids(keyword="Beta") == (
        [created["B Beta 50%_\\"], created["C Beta 50xy"]], 2,
    )

    # COUNT 与分页使用同一组过滤条件：与真实库同 WHERE 的手工 COUNT 对照。
    with engine.connect() as connection:
        manual = connection.scalar(text(
            "SELECT COUNT(*) FROM gym_card_products "
            "WHERE name LIKE :keyword ESCAPE '\\\\'"
        ), {"keyword": "%50\\%\\_%"})
    assert manual == 1

    # 停售 B 后 is_active 过滤生效，页内记录与总数同条件。
    with Session(engine) as session, transaction(session):
        GymCardProductRepository(session).set_sale_enabled(created["B Beta 50%_\\"], False)
    assert list_ids(is_active=True) == (
        [created["A Alpha card"], created["C Beta 50xy"], created["D Gamma pack"]], 3,
    )
    assert list_ids(keyword="Beta", is_active=True) == ([created["C Beta 50xy"]], 1)


def test_lesson_package_list_keyword_and_filter(initialized_mysql_database):
    engine = initialized_mysql_database
    with Session(engine) as session, transaction(session):
        repo = LessonPackageProductRepository(session)
        plain = repo.create(_package_terms(name="A 私教 20 节"))
        wild = repo.create(_package_terms(name="B 私教 50%_\\"))
        no_expiry = repo.create(_package_terms(name="C 私教 50xy", valid_days=None))

    with Session(engine) as session:
        repo = LessonPackageProductRepository(session)
        # 关键词字面量匹配，漏转义时 "50%" 会命中 C。
        rows, total = repo.list(NamedQuery(keyword="50%_\\", paging=PageRequest(page_size=100)))
        assert [row.id for row in rows] == [wild.id] and total == 1
        rows, total = repo.list(NamedQuery(keyword="50%", paging=PageRequest(page_size=100)))
        assert [row.id for row in rows] == [wild.id] and total == 1

        # valid_days=None 原样带回。
        loaded = repo.get(no_expiry.id)
        assert loaded is not None and loaded.valid_days is None

    # 停售 B 后 is_active 过滤与总数同条件。
    with Session(engine) as session, transaction(session):
        LessonPackageProductRepository(session).set_sale_enabled(wild.id, False)
    with Session(engine) as session:
        rows, total = LessonPackageProductRepository(session).list(
            NamedQuery(is_active=True, paging=PageRequest(page_size=100))
        )
    assert [row.id for row in rows] == [plain.id, no_expiry.id] and total == 2


LOCK_READS = {
    "root": lambda session, product_id: GymCardProductRepository(session).lock(product_id),
    "duration": lambda session, product_id: GymCardProductRepository(session).lock_duration(product_id),
    "visit": lambda session, product_id: GymCardProductRepository(session).lock_visit(product_id),
    "package": lambda session, product_id: LessonPackageProductRepository(session).lock(product_id),
}


def _blocked_lock_case(engine, first_name, second_name, product_id):
    """A 连接持有锁定读时，B 连接对同一编号的锁定读阻塞到 A 提交才继续。"""
    release = threading.Event()
    first_locked = threading.Event()
    second_issued = threading.Event()
    second_ident: dict[str, int] = {}

    def capture(conn, cursor, statement, parameters, context, executemany):
        if threading.get_ident() == second_ident.get("id") and "FOR UPDATE" in " ".join(statement.split()).upper():
            second_issued.set()

    def run_first():
        with Session(engine) as session, transaction(session):
            locked = LOCK_READS[first_name](session, product_id)
            assert locked is not None
            first_locked.set()
            assert release.wait(timeout=30)

    def run_second():
        second_ident["id"] = threading.get_ident()
        with Session(engine) as session, transaction(session):
            return LOCK_READS[second_name](session, product_id)

    event.listen(engine, "before_cursor_execute", capture)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first_future = pool.submit(run_first)
            assert first_locked.wait(timeout=30), "第一连接未能持有行锁"
            second_future = pool.submit(run_second)
            assert second_issued.wait(timeout=30), "第二连接未发出锁定读"
            # 第一连接仍持锁：第二连接的锁定读必须停在等待行锁上。
            deadline = time.monotonic() + 1.0
            while time.monotonic() < deadline and not second_future.done():
                time.sleep(0.05)
            assert not second_future.done(), "第二连接的锁定读没有等待第一连接提交"
            release.set()
            first_future.result(timeout=30)
            locked = second_future.result(timeout=30)
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    return locked


@pytest.mark.parametrize("first,second,kind", [
    ("root", "root", "duration"),
    ("duration", "duration", "duration"),
    ("visit", "visit", "visit"),
    ("package", "package", "package"),
])
def test_lock_blocks_second_connection_until_first_commits(
    initialized_mysql_database, first, second, kind,
):
    engine = initialized_mysql_database
    with Session(engine) as session, transaction(session):
        if kind == "package":
            product = LessonPackageProductRepository(session).create(_package_terms())
            product_id = product.id
        elif kind == "visit":
            product_id = GymCardProductRepository(session).create_visit(_visit_terms()).product_id
        else:
            product_id = GymCardProductRepository(session).create_duration(_duration_terms()).product_id

    locked = _blocked_lock_case(engine, first, second, product_id)

    assert locked is not None
    locked_id = locked.product_id if hasattr(locked, "product_id") else locked.id
    assert locked_id == product_id


def test_get_raises_storage_error_when_child_missing_on_real_db(initialized_mysql_database):
    """直接删除子表行后，get 在真实库上把缺失的匹配子表报告为持久化完整性错误。"""
    engine = initialized_mysql_database
    duration_id, _, _ = _create_all(engine)

    # 子表外键指向根表，删除子表行不会被外键阻止；正常路径不会走到这一步。
    with engine.begin() as connection:
        connection.execute(
            text("DELETE FROM duration_gym_card_products WHERE product_id = :id"),
            {"id": duration_id},
        )

    with Session(engine) as session, transaction(session):
        with pytest.raises(StorageError):
            GymCardProductRepository(session).get(duration_id)
