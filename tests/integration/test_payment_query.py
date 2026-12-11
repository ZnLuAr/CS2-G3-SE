"""PAY-01/PAY-02：真实 MySQL 的收款查询筛选、稳定排序与视图姓名。

账号与档案的关联行用 SQL 直接插入：账号服务不给员工账号建关联，
这里测的是读取路径的显示规则，而不是关联的建立流程。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.config import LogConfig
from src.db.connection import transaction
from src.db.payment_repo import PaymentRepository
from src.errors import InvalidInputError, NotFoundError, PermissionDenied
from src.logic.report_logic import ReportLogic
from src.logic.sales_logic import SalesLogic
from src.models.contracts import Actor, DateWindow, PageRequest, PaymentQuery
from src.services.auth_service import AuthService
from src.services.report_service import ReportService
from src.services.sales_service import SalesService


START = datetime(2026, 10, 20, tzinfo=timezone.utc)
WINDOW = DateWindow(start=START, end=START + timedelta(days=1))
ADMIN = Actor(account_id=1, role="admin", member_id=None, coach_id=None)
FRONT = Actor(account_id=2, role="receptionist", member_id=None, coach_id=None)
MEMBER = Actor(account_id=3, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=4, role="coach", member_id=None, coach_id=13)


def _seed(engine):
    """查询所需的账号、会员、教练与关联行；各列对照 sql/001_initial_schema.sql。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id, username, password_hash, role) VALUES "
            "(1, 'query_admin', 'test-unused', 'admin'), "
            "(2, 'query_front', 'test-unused', 'receptionist'), "
            "(3, 'query_member', 'test-unused', 'member'), "
            "(4, 'query_coach', 'test-unused', 'coach'), "
            "(5, 'front_coach_link', 'test-unused', 'receptionist'), "
            "(6, 'front_member_link', 'test-unused', 'receptionist')"
        ))
        connection.execute(text(
            "INSERT INTO members (id, name) VALUES "
            "(10, 'Query member'), (12, 'Linked profile')"
        ))
        connection.execute(text(
            "INSERT INTO coaches (id, name) VALUES (11, 'Linked coach'), (13, 'Query coach')"
        ))
        connection.execute(text(
            "INSERT INTO member_account_links "
            "(account_id, member_id, linked_at, linked_by) VALUES "
            "(3, 10, '2026-01-01 00:00:00', 1), (6, 12, '2026-01-01 00:00:00', 1)"
        ))
        connection.execute(text(
            "INSERT INTO coach_account_links "
            "(account_id, coach_id, linked_at, linked_by) VALUES "
            "(4, 13, '2026-01-01 00:00:00', 1), (5, 11, '2026-01-01 00:00:00', 1)"
        ))


def _order(session, order_id, *, operator_id=2, amount=Decimal("100.10")):
    session.execute(text(
        "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
        "VALUES (:id, 10, 'gym_card', :amount, :at, :operator_id)"
    ), {"id": order_id, "amount": amount,
        "at": START.astimezone(timezone.utc).replace(tzinfo=None), "operator_id": operator_id})


def _paid(session, order_id, *, operator_id=2, amount=Decimal("100.10"),
          at=START, method="cash"):
    _order(session, order_id, operator_id=operator_id, amount=amount)
    return PaymentRepository(session).create(
        order_id, 10, amount, method, at, operator_id, member_name="Query member",
    )


def _logic(engine):
    return ReportLogic(
        lambda: Session(engine),
        ReportService(AuthService(log_config=LogConfig()), timezone_name="Asia/Shanghai"),
    )


def test_list_filters_pagination_and_stable_ordering(initialized_mysql_database):
    """列表保留时间、会员与方式筛选，分页总数一致，同一时刻按编号降序。"""
    engine = initialized_mysql_database
    _seed(engine)
    with Session(engine) as session, transaction(session):
        first = _paid(session, 1, at=START)
        second = _paid(session, 2, at=START)  # 与上一笔同一时刻，编号更大应排在前
        third = _paid(session, 3, at=START + timedelta(hours=1), method="card")
        outside = _paid(session, 4, at=WINDOW.end)
    logic = _logic(engine)

    everything = logic.list_payments(ADMIN, PaymentQuery(paging=PageRequest(page_size=10)))
    assert everything.total == 4
    assert [item.id for item in everything.items] == [
        outside.id, third.id, second.id, first.id,
    ]
    windowed = logic.list_payments(ADMIN, PaymentQuery(window=WINDOW))
    assert windowed.total == 3
    assert [item.id for item in windowed.items] == [third.id, second.id, first.id]
    by_member = logic.list_payments(ADMIN, PaymentQuery(window=WINDOW, member_id=10))
    assert by_member.total == 3
    by_method = logic.list_payments(ADMIN, PaymentQuery(window=WINDOW, method="card"))
    assert (by_method.total, [item.id for item in by_method.items]) == (1, [third.id])
    empty = logic.list_payments(ADMIN, PaymentQuery(window=WINDOW, member_id=999))
    assert (empty.total, empty.items) == (0, [])
    page_one = logic.list_payments(ADMIN, PaymentQuery(
        window=WINDOW, paging=PageRequest(page=1, page_size=1),
    ))
    page_two = logic.list_payments(ADMIN, PaymentQuery(
        window=WINDOW, paging=PageRequest(page=2, page_size=1),
    ))
    assert [item.id for item in page_one.items] == [third.id]
    assert [item.id for item in page_two.items] == [second.id]
    assert (page_one.total, page_two.total) == (3, 3)


def test_views_carry_names_from_links_or_username(initialized_mysql_database):
    """列表与明细都带姓名：无关联取用户名，关联教练取教练姓名，关联档案取档案姓名。"""
    engine = initialized_mysql_database
    _seed(engine)
    with Session(engine) as session, transaction(session):
        by_username = _paid(session, 1, operator_id=2)
        by_coach = _paid(session, 2, operator_id=5)
        by_member = _paid(session, 3, operator_id=6)
    logic = _logic(engine)

    listed = logic.list_payments(ADMIN, PaymentQuery(paging=PageRequest(page_size=10)))
    assert [(item.member_name, item.operator_name) for item in listed.items] == [
        ("Query member", "Linked profile"),
        ("Query member", "Linked coach"),
        ("Query member", "query_front"),
    ]
    for payment, expected in ((by_username, "query_front"), (by_coach, "Linked coach"),
                              (by_member, "Linked profile")):
        detail = logic.get_payment(ADMIN, payment.id)
        assert (detail.member_name, detail.operator_name) == ("Query member", expected)


def test_disabled_account_keeps_display_name(initialized_mysql_database):
    """账号停用只改账号行状态，行仍在，历史收款的显示名称不变。

    读取用管理员身份：停用的是收款操作者的前台账号，它自己已无法通过身份复核。
    """
    engine = initialized_mysql_database
    _seed(engine)
    with Session(engine) as session, transaction(session):
        payment = _paid(session, 1, operator_id=2)
    with engine.begin() as connection:
        connection.execute(text("UPDATE accounts SET is_active = FALSE WHERE id = 2"))
    logic = _logic(engine)
    detail = logic.get_payment(ADMIN, payment.id)
    assert detail.operator_name == "query_front"
    listed = logic.list_payments(ADMIN, PaymentQuery())
    assert listed.items[0].operator_name == "query_front"


def test_detail_permissions_and_missing_ids(initialized_mysql_database):
    """前台与管理员可查明细；会员与教练被拒；编号非法或不存在是项目错误。"""
    engine = initialized_mysql_database
    _seed(engine)
    with Session(engine) as session, transaction(session):
        payment = _paid(session, 1, operator_id=2)
    logic = _logic(engine)

    assert logic.get_payment(FRONT, payment.id).id == payment.id
    assert logic.get_payment(ADMIN, payment.id).id == payment.id
    for actor in (MEMBER, COACH):
        with pytest.raises(PermissionDenied, match="当前角色无权查询此报表"):
            logic.get_payment(actor, payment.id)
    with pytest.raises(NotFoundError, match="收款记录不存在"):
        logic.get_payment(ADMIN, 999)
    with pytest.raises(InvalidInputError):
        logic.get_payment(ADMIN, 0)


def test_get_by_order_and_sale_order_detail_carry_names(initialized_mysql_database):
    """销售详情走的 get_by_order 与订单详情视图里的 payment 同样带姓名。"""
    engine = initialized_mysql_database
    _seed(engine)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO gym_card_products (id, kind, name, price) VALUES "
            "(1, 'duration', 'Year card', 699.00)"
        ))
        connection.execute(text(
            "INSERT INTO duration_gym_card_products "
            "(product_id, kind, valid_days, start_policy) VALUES (1, 'duration', 30, 'immediate')"
        ))
        connection.execute(text(
            "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
            "VALUES (400, 10, 'gym_card', 699.00, '2026-01-01 09:00:00', 2)"
        ))
        connection.execute(text(
            "INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, "
            "quantity, unit_price, line_amount) "
            "VALUES (401, 400, 10, 'gym_card', 'Year card', 1, 699.00, 699.00)"
        ))
        connection.execute(text(
            "INSERT INTO gym_card_sale_items (sale_item_id, member_id, kind, gym_card_product_id) "
            "VALUES (401, 10, 'gym_card', 1)"
        ))
        connection.execute(text(
            "INSERT INTO gym_cards (id, member_id, product_id, kind, purchase_sale_item_id, name) "
            "VALUES (402, 10, 1, 'duration', 401, 'Year card')"
        ))
        connection.execute(text(
            "INSERT INTO duration_gym_cards (gym_card_id, member_id, kind, valid_days, "
            "start_policy, valid_from, valid_until) "
            "VALUES (402, 10, 'duration', 30, 'immediate', '2026-01-01', '2026-01-31')"
        ))
    with Session(engine) as session, transaction(session):
        payment = PaymentRepository(session).create(
            400, 10, Decimal("699.00"), "cash", START, 2, member_name="Query member",
        )
        recorded = PaymentRepository(session).get_by_order(400)
    assert recorded == payment
    assert (recorded.member_name, recorded.operator_name) == ("Query member", "query_front")

    service = SalesService(AuthService(log_config=LogConfig()), timezone_name="Asia/Shanghai")
    sales_logic = SalesLogic(lambda: Session(engine), service)
    detail = sales_logic.get_sale_order(FRONT, 400)
    assert (detail.payment.member_name, detail.payment.operator_name) == (
        "Query member", "query_front",
    )
    assert detail.payment.id == payment.id
