"""CARD-01/05/06/07 与 PKG-01/02/03/07：在 MySQL 结构上验证两个产品仓储。

直接驱动 GymCardProductRepository / LessonPackageProductRepository：
真实库上核对 DECIMAL 精度、TINYINT 归一、UTC 时间列、根子表同事务回滚、
LIKE 关键词字面量、过滤与 COUNT 同条件、稳定分页、行锁阻塞，以及
REPEATABLE READ 下事务快照固定之后，写后回读与锁定路径的子表校验读当前值。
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


def _stale_snapshot_case(engine, product_id, plain_read, flip, write_and_read):
    """事务快照固定在另一连接提交之前时，本事务写入后的回读应读到当前值。

    plain_read / write_and_read 都返回布尔值，表示 flip 所做的变更是否可见；
    调用方保证 flip 之前该值为 False。步骤不依赖时序：
    1. 连接 A 做一次普通读，REPEATABLE READ 的快照固定在这里（变更尚不可见）；
    2. 连接 B 提交变更；
    3. A 写入与现值相同的值：行不被本事务改写，普通读会回到步骤 1 的快照，
       回读必须用锁定当前读才能带回 B 提交的值。
    """
    with Session(engine) as stale, transaction(stale):
        assert plain_read(stale, product_id) is False

        with Session(engine) as other, transaction(other):
            flip(other, product_id)

        assert write_and_read(stale, product_id) is True


STALE_READBACKS = {
    "card_sale": (
        lambda session, product_id: GymCardProductRepository(session).get(product_id).is_sale_enabled is False,
        lambda session, product_id: GymCardProductRepository(session).set_sale_enabled(product_id, False),
        lambda session, product_id: GymCardProductRepository(session).set_sale_enabled(product_id, False).is_sale_enabled is False,
    ),
    "card_gift": (
        lambda session, product_id: GymCardProductRepository(session).get_duration(product_id).is_gift_enabled is False,
        lambda session, product_id: GymCardProductRepository(session).set_duration_gift_enabled(product_id, False),
        lambda session, product_id: GymCardProductRepository(session).set_duration_gift_enabled(product_id, False).is_gift_enabled is False,
    ),
    "card_terms": (
        lambda session, product_id: GymCardProductRepository(session).get_duration(product_id).valid_days == 400,
        lambda session, product_id: GymCardProductRepository(session).update_duration_terms(
            product_id, _duration_terms(valid_days=400)
        ),
        lambda session, product_id: GymCardProductRepository(session).update_duration_terms(
            product_id, _duration_terms(valid_days=400)
        ).valid_days == 400,
    ),
    "package_sale": (
        lambda session, product_id: LessonPackageProductRepository(session).get(product_id).is_sale_enabled is False,
        lambda session, product_id: LessonPackageProductRepository(session).set_sale_enabled(product_id, False),
        lambda session, product_id: LessonPackageProductRepository(session).set_sale_enabled(product_id, False).is_sale_enabled is False,
    ),
    "package_terms": (
        lambda session, product_id: LessonPackageProductRepository(session).get(product_id).lesson_credits == 30,
        lambda session, product_id: LessonPackageProductRepository(session).update_terms(
            product_id, _package_terms(lesson_credits=30)
        ),
        lambda session, product_id: LessonPackageProductRepository(session).update_terms(
            product_id, _package_terms(lesson_credits=30)
        ).lesson_credits == 30,
    ),
}


@pytest.mark.parametrize("case", sorted(STALE_READBACKS))
def test_write_readback_reads_current_value_when_snapshot_is_stale(
    initialized_mysql_database, case,
):
    """写后回读用锁定当前读：写入的值与现值相同时行不被本事务改写，普通读会回到旧快照。"""
    engine = initialized_mysql_database
    duration_id, _, package_id = _create_all(engine)
    product_id = package_id if case.startswith("package") else duration_id
    plain_read, flip, write_and_read = STALE_READBACKS[case]

    _stale_snapshot_case(engine, product_id, plain_read, flip, write_and_read)


@pytest.mark.parametrize("kind", ["duration", "visit"])
def test_lock_reads_child_created_after_snapshot(initialized_mysql_database, kind):
    """lock 对匹配子表的校验用当前读：产品在快照固定之后才提交，不能误报条款缺失。"""
    engine = initialized_mysql_database
    duration_id, _, _ = _create_all(engine)

    with Session(engine) as stale, transaction(stale):
        # 快照固定在新产品创建之前。
        assert GymCardProductRepository(stale).get(duration_id) is not None

        with Session(engine) as other, transaction(other):
            created = (
                GymCardProductRepository(other).create_duration(_duration_terms(name="Late card"))
                if kind == "duration"
                else GymCardProductRepository(other).create_visit(_visit_terms(name="Late card"))
            )

        # 根记录是锁定读到的最新行；子表若仍从快照读，会把刚提交的行判成缺失。
        locked = GymCardProductRepository(stale).lock(created.product_id)

        assert locked is not None and locked.kind == kind
