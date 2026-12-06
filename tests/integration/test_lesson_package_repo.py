"""私教课包仓储合同：在 MySQL 上验证 SQL、约束、生成列与并发预约。

预置数据用直接 SQL 插入构造课包销售链路（购买来源外键需要订单与销售项目行）。
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from src.db.lesson_package_repo import LessonPackageRepository
from src.models.contracts import LessonPackageCreate, LessonPackageQuery, PageRequest

# 销售项目 600~603 各对应一个订单（603 订单号 903 起）。
ITEMS = (600, 601, 602, 603)


def _seed_packages(engine):
    """账户、会员、课包产品与课包购买链路的公共种子。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id, username, password_hash, role) VALUES "
            "(1, 'repo6r_admin', 'unused', 'admin')"
        ))
        connection.execute(text(
            "INSERT INTO members (id, name, phone, status) VALUES "
            "(10, 'Repo Alice', '13800000001', 'active')"
        ))
        connection.execute(text(
            "INSERT INTO lesson_package_products (id, name, price, lesson_credits, valid_days) "
            "VALUES (3, 'PT pack', 3000.00, 10, 180)"
        ))
        for item_id in ITEMS:
            connection.execute(text(
                "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
                "VALUES (:order_id, 10, 'lesson_package', 3000.00, '2026-01-01 09:00:00', 1)"
            ), {"order_id": item_id + 300})
            connection.execute(text(
                "INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, "
                "quantity, unit_price, line_amount) "
                "VALUES (:item_id, :order_id, 10, 'lesson_package', 'PT pack', 1, 3000.00, 3000.00)"
            ), {"item_id": item_id, "order_id": item_id + 300})
            connection.execute(text(
                "INSERT INTO lesson_package_sale_items (sale_item_id, member_id, kind, "
                "lesson_package_product_id) VALUES (:item_id, 10, 'lesson_package', 3)"
            ), {"item_id": item_id})


def _pack_data(**overrides):
    values = dict(
        member_id=10, product_id=3, purchase_sale_item_id=600, name="PT pack",
        total_lessons=10, remaining_lessons=10, reserved_lessons=0,
        valid_from=date(2026, 1, 1), valid_until=date(2026, 6, 30), status="active",
    )
    values.update(overrides)
    return LessonPackageCreate(**values)


def _create(engine, data):
    """在独立事务里创建课包，返回存储值（供用例预置数据）。"""
    with Session(engine) as session, session.begin():
        return LessonPackageRepository(session).create(data)


def _list(engine, query):
    with Session(engine) as session:
        return LessonPackageRepository(session).list(query)


def test_create_writes_snapshot_columns(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed_packages(engine)

    package = _create(engine, _pack_data())

    assert package.id > 0
    assert package.available_lessons == 10
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT member_id, product_id, purchase_sale_item_id, name, total_lessons, "
            "remaining_lessons, reserved_lessons, available_lessons, valid_from, valid_until, "
            "status FROM lesson_packages WHERE id = :id"
        ), {"id": package.id}).mappings().first()
    assert row["purchase_sale_item_id"] == 600
    assert row["total_lessons"] == 10
    assert row["remaining_lessons"] == 10
    assert row["reserved_lessons"] == 0
    # 生成列按余额算出，与写入值一致。
    assert row["available_lessons"] == 10
    assert row["valid_from"] == date(2026, 1, 1)
    assert row["valid_until"] == date(2026, 6, 30)
    assert row["status"] == "active"


def test_create_rejects_reversed_dates(initialized_mysql_database):
    """ck_lesson_packages_dates：失效日必须晚于生效日。"""
    engine = initialized_mysql_database
    _seed_packages(engine)

    with pytest.raises((IntegrityError, OperationalError)):
        with Session(engine) as session, session.begin():
            LessonPackageRepository(session).create(
                _pack_data(valid_from=date(2026, 6, 30), valid_until=date(2026, 1, 1)))


def test_create_rejects_balance_violation(initialized_mysql_database):
    """ck_lesson_packages_balances：剩余课节不得超过总课节。"""
    engine = initialized_mysql_database
    _seed_packages(engine)

    with pytest.raises((IntegrityError, OperationalError)):
        with Session(engine) as session, session.begin():
            LessonPackageRepository(session).create(
                _pack_data(remaining_lessons=20))


def test_create_rejects_duplicate_purchase_origin(initialized_mysql_database):
    """uq_lesson_packages_purchase_sale_item：同一销售项目只开一个课包。"""
    engine = initialized_mysql_database
    _seed_packages(engine)

    _create(engine, _pack_data())
    with pytest.raises(IntegrityError):
        with Session(engine) as session, session.begin():
            LessonPackageRepository(session).create(_pack_data())


def test_list_filters_valid_on_available_and_pagination(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed_packages(engine)

    # P1：有期限（至 2026-06-30）、可用 6；P2：无期限、可用 10；
    # P3：作废（至 2026-03-01）、可用 1；P4：有期限（至 2026-02-01）、可用 3。
    _create(engine, _pack_data(purchase_sale_item_id=600, remaining_lessons=8,
                               reserved_lessons=2))
    _create(engine, _pack_data(purchase_sale_item_id=601, valid_until=None))
    p3 = _create(engine, _pack_data(purchase_sale_item_id=602, total_lessons=5,
                                    remaining_lessons=1, valid_until=date(2026, 3, 1)))
    _create(engine, _pack_data(purchase_sale_item_id=603, remaining_lessons=3,
                               valid_until=date(2026, 2, 1)))
    with Session(engine) as session, session.begin():
        LessonPackageRepository(session).set_status(p3.id, "void")

    rows, total = _list(engine, LessonPackageQuery(member_id=10))
    assert [row.id for row in rows] == sorted(row.id for row in rows)
    assert total == 4

    rows, total = _list(engine, LessonPackageQuery(member_id=10, status="active"))
    assert total == 3

    # valid_on：有期限按窗口（左闭右开）、无期限恒命中；P3、P4 的失效日早于该日不命中。
    rows, total = _list(engine, LessonPackageQuery(member_id=10, valid_on=date(2026, 5, 1)))
    assert total == 2  # P1（2026-06-30 未过）与 P2（无期限）

    rows, total = _list(engine, LessonPackageQuery(
        member_id=10, status="active", valid_on=date(2026, 7, 1)))
    assert total == 1  # 只有 P2（无期限）

    # expires_before：无期限不命中；严格早于失效日。
    rows, total = _list(engine, LessonPackageQuery(
        member_id=10, expires_before=date(2026, 6, 1)))
    assert total == 2  # P3（2026-03-01）与 P4（2026-02-01）

    # available_lessons_at_most 用生成列作谓词。
    rows, total = _list(engine, LessonPackageQuery(
        member_id=10, status="active", available_lessons_at_most=3))
    assert total == 1  # 只有 P4（可用 3）

    page_one, total = _list(engine, LessonPackageQuery(
        member_id=10, paging=PageRequest(page=1, page_size=2)))
    page_two, same_total = _list(engine, LessonPackageQuery(
        member_id=10, paging=PageRequest(page=2, page_size=2)))
    assert total == same_total == 4
    assert [row.id for row in page_one + page_two] == sorted(
        row.id for row in page_one + page_two)
    assert len(page_one) == 2 and len(page_two) == 2


def test_reserve_one_concurrent_last_lesson(initialized_mysql_database):
    """并发预约最后一节课（合同 12.4.3）：恰好一个事务改行，另一个不改并读到最新值。"""
    engine = initialized_mysql_database
    _seed_packages(engine)
    package = _create(engine, _pack_data(purchase_sale_item_id=600,
                                         remaining_lessons=1))

    start = Barrier(2)

    def reserve():
        with Session(engine) as session, session.begin():
            repo = LessonPackageRepository(session)
            start.wait(timeout=10)
            before = repo.lock(package.id)
            after = repo.reserve_one(package.id)
            return before.reserved_lessons, after.reserved_lessons

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(reserve)
        second = workers.submit(reserve)
        results = [first.result(timeout=60), second.result(timeout=60)]

    # 先到者从 0 改到 1；后到者锁定时已是 1，条件不满足不改行、返回当前记录。
    assert sorted(results) == [(0, 1), (1, 1)]
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT reserved_lessons, remaining_lessons FROM lesson_packages WHERE id = :id"
        ), {"id": package.id}).mappings().first()
    assert row["reserved_lessons"] == 1
    assert row["remaining_lessons"] == 1


def test_reserve_one_no_row_changed_when_insufficient(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed_packages(engine)
    package = _create(engine, _pack_data(purchase_sale_item_id=600,
                                         remaining_lessons=2, reserved_lessons=2))

    with Session(engine) as session, session.begin():
        repo = LessonPackageRepository(session)
        before = repo.lock(package.id)
        after = repo.reserve_one(package.id)

    assert before.reserved_lessons == 2
    assert after.reserved_lessons == 2  # 条件不满足：不改行、返回当前记录供服务复核
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT reserved_lessons, remaining_lessons FROM lesson_packages WHERE id = :id"
        ), {"id": package.id}).mappings().first()
    assert row["reserved_lessons"] == 2
    assert row["remaining_lessons"] == 2


def test_set_status_updates_and_rereads(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed_packages(engine)
    package = _create(engine, _pack_data())

    with Session(engine) as session, session.begin():
        updated = LessonPackageRepository(session).set_status(package.id, "void")

    assert updated.status == "void"
    with engine.connect() as connection:
        status = connection.execute(text(
            "SELECT status FROM lesson_packages WHERE id = :id"
        ), {"id": package.id}).scalar_one()
    assert status == "void"
