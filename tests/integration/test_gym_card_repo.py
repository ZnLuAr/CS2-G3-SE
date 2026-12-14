"""健身房卡仓储合同：在 MySQL 上验证 SQL、约束、锁定读与并发。

预置数据用直接 SQL 插入构造销售链路（购买来源外键需要订单与销售项目行）；
赠卡场景另插赠卡规则、课包销售项目与赠送记录。预约相关场景本分支上
还没有写入口，本文件不依赖预约数据。
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier
import time

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from src.db.gym_card_repo import GymCardRepository
from src.errors import GymCardNotEligible
from src.models.contracts import (
    GiftedDurationGymCardCreate,
    GiftedGymCardOriginView,
    GymCardQuery,
    PageRequest,
    PurchasedDurationGymCardCreate,
    PurchasedGymCardOriginView,
    PurchasedVisitGymCardCreate,
)

# 会员 10 的购买链路：订单号 900~908 各对应一个销售项目（同订单同类型唯一），
# 项目号末位与产品对应：7=期限卡年卡、8=期限卡季卡（30 天 append）、9=次卡。
ORDERS = (
    (900, 10, "1999.00"), (901, 10, "2999.00"), (902, 10, "500.00"),
    (903, 10, "1999.00"), (904, 10, "2999.00"), (905, 10, "500.00"),
    (906, 10, "500.00"), (907, 10, "1999.00"), (908, 10, "2999.00"),
    (920, 11, "1999.00"),
)
ITEMS = (
    (500, 900, 10, "Year card", "1999.00", 7),
    (501, 901, 10, "Season card", "2999.00", 8),
    (502, 902, 10, "Entry card", "500.00", 9),
    (503, 903, 10, "Year card", "1999.00", 7),
    (504, 904, 10, "Season card", "2999.00", 8),
    (505, 905, 10, "Entry card", "500.00", 9),
    (506, 906, 10, "Entry card", "500.00", 9),
    (507, 907, 10, "Year card", "1999.00", 7),
    (508, 908, 10, "Season card", "2999.00", 8),
    (509, 920, 11, "Year card", "1999.00", 7),
)


def _seed_cards(engine):
    """会员、账户、卡产品与购买来源链路的公共种子。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id, username, password_hash, role) VALUES "
            "(1, 'repo6r_admin', 'unused', 'admin')"
        ))
        connection.execute(text(
            "INSERT INTO members (id, name, phone, status) VALUES "
            "(10, 'Repo Alice', '13800000001', 'active'), (11, 'Repo Bob', NULL, 'active')"
        ))
        connection.execute(text(
            "INSERT INTO gym_card_products (id, kind, name, price) VALUES "
            "(7, 'duration', 'Year card', 1999.00), "
            "(8, 'duration', 'Season card', 2999.00), "
            "(9, 'visit', 'Entry card', 500.00)"
        ))
        connection.execute(text(
            "INSERT INTO duration_gym_card_products (product_id, kind, valid_days, start_policy) "
            "VALUES (7, 'duration', 365, 'immediate'), (8, 'duration', 30, 'append')"
        ))
        connection.execute(text(
            "INSERT INTO visit_gym_card_products (product_id, kind, total_entries) "
            "VALUES (9, 'visit', 10)"
        ))
        for order_id, member_id, amount in ORDERS:
            connection.execute(text(
                "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
                "VALUES (:order_id, :member_id, 'gym_card', :amount, '2026-01-01 09:00:00', 1)"
            ), {"order_id": order_id, "member_id": member_id, "amount": amount})
        for item_id, order_id, member_id, product_name, price, product_id in ITEMS:
            connection.execute(text(
                "INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, "
                "quantity, unit_price, line_amount) "
                "VALUES (:item_id, :order_id, :member_id, 'gym_card', :product_name, 1, "
                ":price, :price)"
            ), {"item_id": item_id, "order_id": order_id, "member_id": member_id,
                "product_name": product_name, "price": price})
            connection.execute(text(
                "INSERT INTO gym_card_sale_items (sale_item_id, member_id, kind, gym_card_product_id) "
                "VALUES (:item_id, :member_id, 'gym_card', :product_id)"
            ), {"item_id": item_id, "member_id": member_id, "product_id": product_id})


def _seed_gift(engine):
    """赠卡链路：课包产品、赠卡规则、课包销售项目与赠送记录。

    返回来源信息：赠送记录、赠卡规则、触发订单与触发销售项目的编号。
    """
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO lesson_package_products (id, name, price, lesson_credits, valid_days) "
            "VALUES (3, 'PT pack', 3000.00, 10, 180)"
        ))
        connection.execute(text(
            "INSERT INTO lesson_package_gift_rules "
            "(trigger_product_id, reward_gym_card_product_id, reward_quantity, "
            "activation_policy, version, is_active) "
            "VALUES (3, 8, 1, 'append', 1, TRUE)"
        ))
        rule_id = connection.execute(text(
            "SELECT id FROM lesson_package_gift_rules WHERE trigger_product_id = 3"
        )).scalar_one()
        connection.execute(text(
            "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
            "VALUES (910, 10, 'lesson_package', 3000.00, '2026-01-01 09:00:00', 1)"
        ))
        connection.execute(text(
            "INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, "
            "quantity, unit_price, line_amount) "
            "VALUES (600, 910, 10, 'lesson_package', 'PT pack', 1, 3000.00, 3000.00)"
        ))
        connection.execute(text(
            "INSERT INTO lesson_package_sale_items (sale_item_id, member_id, kind, "
            "lesson_package_product_id) VALUES (600, 10, 'lesson_package', 3)"
        ))
        connection.execute(text(
            "INSERT INTO gift_grants (id, trigger_sale_item_id, trigger_product_id, gift_rule_id, "
            "member_id, reward_gym_card_product_id, gift_rule_version, activation_policy, "
            "reward_product_name, reward_valid_days, sequence, granted_at) "
            "VALUES (300, 600, 3, :rule_id, 10, 8, 1, 'append', 'Season card', 30, 1, "
            "'2026-01-01 09:00:00')"
        ), {"rule_id": rule_id})
    return {"grant_id": 300, "rule_id": rule_id, "trigger_order_id": 910, "trigger_item_id": 600}


def _dur_data(**overrides):
    values = dict(
        member_id=10, product_id=7, purchase_sale_item_id=500, name="Year card",
        valid_days=365, start_policy="immediate",
        valid_from=date(2026, 1, 1), valid_until=date(2027, 1, 1), status="active",
    )
    values.update(overrides)
    return PurchasedDurationGymCardCreate(**values)


def _visit_data(**overrides):
    values = dict(
        member_id=10, product_id=9, purchase_sale_item_id=502, name="Entry card",
        total_entries=5, remaining_entries=5, status="active",
    )
    values.update(overrides)
    return PurchasedVisitGymCardCreate(**values)


def _gift_data(**overrides):
    values = dict(
        member_id=10, product_id=8, gift_grant_id=300, name="Season card",
        valid_days=30, start_policy="append",
        valid_from=date(2026, 2, 1), valid_until=date(2026, 3, 3), status="active",
    )
    values.update(overrides)
    return GiftedDurationGymCardCreate(**values)


def _create(engine, data):
    """在独立事务里创建购买的期限卡，返回聚合（供用例预置数据）。"""
    with Session(engine) as session, session.begin():
        return GymCardRepository(session).create_purchased_duration(data)


def _get(engine, card_id):
    with Session(engine) as session:
        return GymCardRepository(session).get(card_id)


def _list(engine, query):
    with Session(engine) as session:
        return GymCardRepository(session).list(query)


def _eligible(engine, business_date):
    with Session(engine) as session:
        return GymCardRepository(session).list_eligible_ids(10, business_date)


def test_create_purchased_duration_writes_root_and_child_atomically(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed_cards(engine)

    aggregate = _create(engine, _dur_data())

    assert aggregate.card.kind == "duration"
    assert aggregate.card.status == "active"
    assert aggregate.duration.valid_days == 365
    assert aggregate.origin == PurchasedGymCardOriginView(sale_order_id=900, sale_item_id=500)
    with engine.connect() as connection:
        root = connection.execute(text(
            "SELECT member_id, product_id, kind, purchase_sale_item_id, gift_grant_id, "
            "name, status FROM gym_cards WHERE id = :id"
        ), {"id": aggregate.card.id}).mappings().first()
        child = connection.execute(text(
            "SELECT valid_days, start_policy, valid_from, valid_until FROM duration_gym_cards "
            "WHERE gym_card_id = :id"
        ), {"id": aggregate.card.id}).mappings().first()
    assert root["purchase_sale_item_id"] == 500
    assert root["gift_grant_id"] is None
    assert child["valid_days"] == 365
    assert child["valid_from"] == date(2026, 1, 1)
    assert child["valid_until"] == date(2027, 1, 1)

    # 回滚：子表被天数一致性检查拒绝后整笔回滚，根表行也不存在。
    # 仓储 API 不表达非法日期组合，这里直接用同构参数构造（说明见用例文档字符串职责）。
    bad = _dur_data(purchase_sale_item_id=501, product_id=8, name="Season card",
                    valid_days=30, start_policy="append",
                    valid_from=date(2026, 1, 1), valid_until=date(2026, 6, 1))
    with pytest.raises((IntegrityError, OperationalError)):
        with Session(engine) as session, session.begin():
            GymCardRepository(session).create_purchased_duration(bad)
    with engine.connect() as connection:
        remaining = connection.execute(text(
            "SELECT COUNT(*) FROM gym_cards WHERE member_id = 10"
        )).scalar_one()
    assert remaining == 1


def test_create_duration_rejects_date_span_mismatch(initialized_mysql_database):
    """ck_duration_card_dates：失效日与生效日之差必须等于 valid_days。"""
    engine = initialized_mysql_database
    _seed_cards(engine)

    bad = _dur_data(purchase_sale_item_id=501, product_id=8, name="Season card",
                    valid_days=30, start_policy="append",
                    valid_from=date(2026, 1, 1), valid_until=date(2026, 6, 1))
    with pytest.raises((IntegrityError, OperationalError)):
        with Session(engine) as session, session.begin():
            GymCardRepository(session).create_purchased_duration(bad)


def test_create_rejects_visit_with_gift_origin(initialized_mysql_database):
    """ck_gym_cards_visit_purchase_only：次卡只能购买来源（仓储 API 不表达该组合，直接 SQL 构造）。"""
    engine = initialized_mysql_database
    _seed_cards(engine)
    _seed_gift(engine)

    with pytest.raises((IntegrityError, OperationalError)):
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO gym_cards (member_id, product_id, kind, purchase_sale_item_id, "
                "gift_grant_id, name, status) "
                "VALUES (10, 9, 'visit', NULL, 300, 'Bad visit', 'active')"
            ))


def test_purchase_origin_unique_rejects_second_card(initialized_mysql_database):
    """uq_gym_cards_purchase_sale_item：同一销售项目只发一张卡，唯一键冲突原样传播。"""
    engine = initialized_mysql_database
    _seed_cards(engine)

    _create(engine, _dur_data())
    with pytest.raises(IntegrityError):
        with Session(engine) as session, session.begin():
            GymCardRepository(session).create_purchased_duration(_dur_data())


def test_get_assembles_aggregate_and_left_closed_right_open_dates(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed_cards(engine)
    gift = _seed_gift(engine)

    aggregate = _create(engine, _dur_data())
    loaded = _get(engine, aggregate.card.id)

    # 日期按原样往返（DATE 直传），失效日是排他日期；时间列补回 UTC 时区。
    assert loaded == aggregate
    assert loaded.duration.valid_from == date(2026, 1, 1)
    assert loaded.duration.valid_until == date(2027, 1, 1)
    assert loaded.origin == PurchasedGymCardOriginView(sale_order_id=900, sale_item_id=500)
    assert loaded.card.created_at.tzinfo is not None

    with Session(engine) as session, session.begin():
        gifted = GymCardRepository(session).create_gifted_duration(_gift_data())
    loaded_gift = _get(engine, gifted.card.id)
    assert loaded_gift.origin == GiftedGymCardOriginView(
        gift_grant_id=gift["grant_id"],
        trigger_sale_order_id=gift["trigger_order_id"],
        trigger_sale_item_id=gift["trigger_item_id"],
        gift_rule_id=gift["rule_id"],
    )


def test_lock_serializes_root_row(initialized_mysql_database):
    """第一个事务锁定根行后，第二个事务的锁定读等到前者提交才返回。"""
    engine = initialized_mysql_database
    _seed_cards(engine)
    card = _create(engine, _dur_data())

    session_a = Session(engine)
    trans_a = session_a.begin()
    locked_a = GymCardRepository(session_a).lock(card.card.id)
    assert locked_a.status == "active"

    def lock_in_other_session():
        with Session(engine) as session_b, session_b.begin():
            return GymCardRepository(session_b).lock(card.card.id).status

    try:
        with ThreadPoolExecutor(max_workers=1) as workers:
            future = workers.submit(lock_in_other_session)
            time.sleep(0.5)  # 给对方进入锁等待的机会；正确性不依赖这个等待时长。
            GymCardRepository(session_a).set_status(card.card.id, "void")
            trans_a.commit()
            status_b = future.result(timeout=60)
    finally:
        if trans_a.is_active:
            trans_a.rollback()
        session_a.close()

    # 对方读到的是提交后的最新状态：锁定读串行在 A 提交之后。
    assert status_b == "void"


def test_lock_member_duration_cards_blocks_concurrent_append(initialized_mysql_database):
    """并发接续：两个事务锁定同一会员的期限卡集后计算接续日期，结果互不重叠。"""
    engine = initialized_mysql_database
    _seed_cards(engine)
    _create(engine, _dur_data(purchase_sale_item_id=501, product_id=8, name="Season card",
                              valid_days=30, start_policy="append",
                              valid_from=date(2026, 1, 1), valid_until=date(2026, 1, 31)))

    start = Barrier(2)

    def append(sale_item_id, product_id):
        with Session(engine) as session, session.begin():
            repo = GymCardRepository(session)
            start.wait(timeout=10)
            cards = repo.lock_member_duration_cards_affecting_start(10)
            next_start = max(card.valid_until for card in cards)
            data = _dur_data(purchase_sale_item_id=sale_item_id, product_id=product_id,
                             name="Season card", valid_days=30, start_policy="append",
                             valid_from=next_start,
                             valid_until=next_start + timedelta(days=30))
            aggregate = repo.create_purchased_duration(data)
            return aggregate.duration

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(append, 503, 7)
        second = workers.submit(append, 504, 8)
        results = [first.result(timeout=60), second.result(timeout=60)]

    # 先提交者的失效日是后提交者的起始日：接续日期不重叠。
    starts = sorted(item.valid_from for item in results)
    untils = sorted(item.valid_until for item in results)
    assert untils[0] == starts[1]
    with engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT d.valid_from, d.valid_until FROM duration_gym_cards d "
            "JOIN gym_cards gc ON gc.id = d.gym_card_id AND gc.member_id = d.member_id "
            "WHERE d.member_id = 10 AND gc.status = 'active' ORDER BY d.valid_from"
        )).mappings().all()
    assert len(rows) == 3
    assert all(prev["valid_until"] <= nxt["valid_from"]
               for prev, nxt in zip(rows, rows[1:]))


def test_latest_term_end_locked_returns_max_and_ignores_void(initialized_mysql_database):
    """最大失效日取未作废期限卡（含尚未生效的）；作废卡不计入。"""
    engine = initialized_mysql_database
    _seed_cards(engine)
    _create(engine, _dur_data(purchase_sale_item_id=501, product_id=8,
                              name="Season card", valid_days=30,
                              start_policy="append",
                              valid_from=date(2026, 1, 1),
                              valid_until=date(2026, 1, 31)))
    future = _create(engine, _dur_data(purchase_sale_item_id=504, product_id=8,
                                       name="Season card", valid_days=183,
                                       start_policy="append",
                                       valid_from=date(2026, 7, 1),
                                       valid_until=date(2026, 12, 31)))
    voided = _create(engine, _dur_data(purchase_sale_item_id=508, product_id=8,
                                       name="Season card", valid_days=273,
                                       start_policy="append",
                                       valid_from=date(2026, 6, 1),
                                       valid_until=date(2027, 3, 1)))
    with Session(engine) as session, session.begin():
        GymCardRepository(session).set_status(voided.card.id, "void")

    with Session(engine) as session:
        latest = GymCardRepository(session).latest_term_end_locked(10)
    assert latest == date(2026, 12, 31)  # 作废的 2027-03-01 忽略，未生效的计入

    with Session(engine) as session, session.begin():
        GymCardRepository(session).set_status(future.card.id, "void")
    with Session(engine) as session:
        assert GymCardRepository(session).latest_term_end_locked(10) == date(2026, 1, 31)


def test_decrement_visit_entry_is_atomic_under_concurrency(initialized_mysql_database):
    """并发扣次：剩余次数恰好扣完，多余调用收到资格异常，不超卖。"""
    engine = initialized_mysql_database
    _seed_cards(engine)
    with Session(engine) as session, session.begin():
        card = GymCardRepository(session).create_purchased_visit(
            _visit_data(total_entries=5, remaining_entries=5))
    card_id = card.card.id

    def decrement():
        try:
            with Session(engine) as session, session.begin():
                visit = GymCardRepository(session).decrement_visit_entry(card_id)
                return visit.remaining_entries
        except GymCardNotEligible:
            return None

    with ThreadPoolExecutor(max_workers=8) as workers:
        futures = [workers.submit(decrement) for _ in range(8)]
        results = [future.result(timeout=60) for future in futures]

    succeeded = sorted((value for value in results if value is not None), reverse=True)
    assert succeeded == [4, 3, 2, 1, 0]
    assert len([value for value in results if value is None]) == 3
    with engine.connect() as connection:
        remaining = connection.execute(text(
            "SELECT remaining_entries FROM visit_gym_cards WHERE gym_card_id = :id"
        ), {"id": card_id}).scalar_one()
    assert remaining == 0


def test_decrement_rejects_when_no_remaining(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed_cards(engine)
    with Session(engine) as session, session.begin():
        card = GymCardRepository(session).create_purchased_visit(
            _visit_data(total_entries=5, remaining_entries=0))
    card_id = card.card.id

    with pytest.raises(GymCardNotEligible):
        with Session(engine) as session, session.begin():
            GymCardRepository(session).decrement_visit_entry(card_id)

    with engine.connect() as connection:
        remaining = connection.execute(text(
            "SELECT remaining_entries FROM visit_gym_cards WHERE gym_card_id = :id"
        ), {"id": card_id}).scalar_one()
    assert remaining == 0


def test_list_filters_and_stable_pagination(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed_cards(engine)
    _seed_gift(engine)

    d1 = _create(engine, _dur_data())
    d2 = _create(engine, _dur_data(purchase_sale_item_id=501, product_id=8,
                                   name="Season card", valid_days=30,
                                   start_policy="append",
                                   valid_from=date(2026, 1, 1),
                                   valid_until=date(2026, 1, 31)))
    with Session(engine) as session, session.begin():
        GymCardRepository(session).set_status(d2.card.id, "void")
    with Session(engine) as session, session.begin():
        v1 = GymCardRepository(session).create_purchased_visit(_visit_data())
    with Session(engine) as session, session.begin():
        g1 = GymCardRepository(session).create_gifted_duration(_gift_data())
    _create(engine, _dur_data(member_id=11, purchase_sale_item_id=509))

    rows, total = _list(engine, GymCardQuery(member_id=10))
    assert [row.card.id for row in rows] == [d1.card.id, d2.card.id, v1.card.id, g1.card.id]
    assert total == 4

    rows, total = _list(engine, GymCardQuery(member_id=10, kind="visit"))
    assert [row.card.id for row in rows] == [v1.card.id] and total == 1

    rows, total = _list(engine, GymCardQuery(member_id=10, status="void"))
    assert [row.card.id for row in rows] == [d2.card.id] and total == 1

    rows, total = _list(engine, GymCardQuery(member_id=10, origin_kind="gift"))
    assert total == 1
    assert isinstance(rows[0].origin, GiftedGymCardOriginView)

    rows, total = _list(engine, GymCardQuery(member_id=10, origin_kind="purchase"))
    assert total == 3

    # valid_on：期限卡按左闭右开窗口，次卡无日期照常命中。
    rows, total = _list(engine, GymCardQuery(member_id=10, valid_on=date(2026, 6, 15)))
    assert set(row.card.id for row in rows) == {d1.card.id, v1.card.id} and total == 2
    rows, total = _list(engine, GymCardQuery(member_id=10, valid_on=date(2026, 2, 15)))
    assert set(row.card.id for row in rows) == {d1.card.id, v1.card.id, g1.card.id}
    assert total == 3

    # expires_before：严格小于失效日，次卡不命中。
    rows, total = _list(engine, GymCardQuery(member_id=10, expires_before=date(2026, 6, 1)))
    assert set(row.card.id for row in rows) == {d2.card.id, g1.card.id} and total == 2

    # 分页稳定：id 升序，越界页为空但总数不变。
    page_one, total = _list(engine, GymCardQuery(member_id=10,
                                                 paging=PageRequest(page=1, page_size=2)))
    page_two, same_total = _list(engine, GymCardQuery(member_id=10,
                                                      paging=PageRequest(page=2, page_size=2)))
    assert [row.card.id for row in page_one] == [d1.card.id, d2.card.id]
    assert [row.card.id for row in page_two] == [v1.card.id, g1.card.id]
    assert total == same_total == 4

    rows, total = _list(engine, GymCardQuery(member_id=11))
    assert total == 1


def test_list_eligible_ids_matches_membership_rules(initialized_mysql_database):
    """资格规则：覆盖业务日期的未作废期限卡（首日含、末日不含）或余额大于 0 的次卡。"""
    engine = initialized_mysql_database
    _seed_cards(engine)
    # A：覆盖全部业务日期的未作废期限卡（2026-01-01 ~ 2027-01-01）。
    active = _create(engine, _dur_data())
    # B：2026-01-01 到期的卡（末日排他，不应命中 2026-01-01）。
    _create(engine, _dur_data(purchase_sale_item_id=501, product_id=8, name="Season card",
                              valid_days=365, start_policy="append",
                              valid_from=date(2025, 1, 1), valid_until=date(2026, 1, 1)))
    # D：恰好覆盖 2026-06-01 ~ 2026-06-16 的卡（末日排他）。
    covering = _create(engine, _dur_data(
        purchase_sale_item_id=503, product_id=7, name="Season card",
        valid_days=15, start_policy="append",
        valid_from=date(2026, 6, 1), valid_until=date(2026, 6, 16)))
    # C：尚未生效的卡（2026-07-01 起），任何业务日期都不命中。
    _create(engine, _dur_data(purchase_sale_item_id=507, product_id=7, name="Season card",
                              valid_days=31, start_policy="append",
                              valid_from=date(2026, 7, 1), valid_until=date(2026, 8, 1)))
    # E：覆盖 2026-06-15 但已作废的卡。
    voided = _create(engine, _dur_data(purchase_sale_item_id=504, product_id=8,
                                       name="Season card", valid_days=30,
                                       start_policy="append",
                                       valid_from=date(2026, 6, 1),
                                       valid_until=date(2026, 7, 1)))
    with Session(engine) as session, session.begin():
        GymCardRepository(session).set_status(voided.card.id, "void")
    with Session(engine) as session, session.begin():
        visit_ok = GymCardRepository(session).create_purchased_visit(
            _visit_data(purchase_sale_item_id=505, total_entries=5, remaining_entries=2))
    with Session(engine) as session, session.begin():
        GymCardRepository(session).create_purchased_visit(
            _visit_data(purchase_sale_item_id=506, total_entries=5, remaining_entries=0))

    ids = _eligible(engine, date(2026, 6, 15))
    assert ids == (active.card.id, covering.card.id, visit_ok.card.id)
    assert len(ids) == len(set(ids))

    # 首日含、末日不含：A 在 2026-01-01 命中（首日），B 恰在该日失效（排他不命中）；
    # D 在 2026-06-16 失效（排他不命中）；C 尚未生效；作废卡与余额 0 的次卡不命中。
    assert _eligible(engine, date(2026, 1, 1)) == (active.card.id, visit_ok.card.id)
    assert _eligible(engine, date(2026, 6, 16)) == (active.card.id, visit_ok.card.id)

    # 升序、去重。
    assert list(ids) == sorted(set(ids))


def test_set_status_void_and_idempotent_revoid(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed_cards(engine)
    card = _create(engine, _dur_data(purchase_sale_item_id=501, product_id=8,
                                     name="Season card", valid_days=30,
                                     start_policy="append",
                                     valid_from=date(2026, 1, 1),
                                     valid_until=date(2026, 1, 31)))
    card_id = card.card.id

    with Session(engine) as session, session.begin():
        updated = GymCardRepository(session).set_status(card_id, "void")
    assert updated.status == "void"
    with engine.connect() as connection:
        first = connection.execute(text(
            "SELECT status, updated_at FROM gym_cards WHERE id = :id"
        ), {"id": card_id}).mappings().first()
    assert first["status"] == "void"

    # 同值再写：MySQL 对同值 UPDATE 不刷新 ON UPDATE 时间戳，幂等路径无副作用。
    with Session(engine) as session, session.begin():
        GymCardRepository(session).set_status(card_id, "void")
    with engine.connect() as connection:
        second = connection.execute(text(
            "SELECT status, updated_at FROM gym_cards WHERE id = :id"
        ), {"id": card_id}).mappings().first()
    assert second["updated_at"] == first["updated_at"]
