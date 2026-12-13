"""REPORT-01：经销售流程产生付款后，在 MySQL 上汇总实收并验证窗口前含后不含。"""

from datetime import timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from src.config import LogConfig
from src.logic.report_logic import ReportLogic
from src.logic.sales_logic import SalesLogic
from src.models.contracts import (
    Actor,
    DateWindow,
    GymCardSaleInput,
    LessonPackageSaleInput,
)
from src.services.auth_service import AuthService
from src.services.report_service import ReportService
from src.services.sales_service import SalesService


FRONT = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=2, role="admin", member_id=None, coach_id=None)
CARD_REQUEST_ID = "8d21e0ab-45b4-4f6a-9f11-c1f16a0f9b02"
PACKAGE_REQUEST_ID = "b19d7c4e-82a6-41bd-a3ec-6d5f0c7ae134"
ZONE = "Asia/Shanghai"
CARD_PRICE = Decimal("1999.00")
PACKAGE_PRICE = Decimal("3000.00")


def _seed(engine):
    """前台与管理员账号、一个会员、一张期限卡产品和一个课包产品。

    不预置赠卡规则，销售结果里没有赠卡；每笔销售产生一行订单和一行付款。各列对照
    sql/001_initial_schema.sql。
    """
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id, username, password_hash, role) VALUES "
            "(1, 's2r_front', 'unused', 'receptionist'), "
            "(2, 's2r_admin', 'unused', 'admin')"
        ))
        connection.execute(text(
            "INSERT INTO members (id, name, phone, status) VALUES "
            "(7, 'Revenue member', NULL, 'active')"
        ))
        connection.execute(text(
            "INSERT INTO gym_card_products (id, kind, name, price) VALUES "
            "(1, 'duration', 'Year card', 1999.00)"
        ))
        connection.execute(text(
            "INSERT INTO duration_gym_card_products (product_id, kind, valid_days, start_policy) "
            "VALUES (1, 'duration', 365, 'immediate')"
        ))
        connection.execute(text(
            "INSERT INTO lesson_package_products (id, name, price, lesson_credits, valid_days) "
            "VALUES (4, 'PT pack', 3000.00, 10, 180)"
        ))


def _sell_both(engine):
    """经 SalesLogic 各做一笔售卡与售课包，返回两次销售的结果视图。"""
    logic = SalesLogic(
        lambda: Session(engine),
        SalesService(AuthService(log_config=LogConfig()), timezone_name=ZONE),
    )
    card = logic.sell_gym_card(
        FRONT, GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"),
        CARD_REQUEST_ID,
    )
    package = logic.sell_lesson_package(
        FRONT, LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
        PACKAGE_REQUEST_ID,
    )
    return card, package


def _revenue_logic(engine) -> ReportLogic:
    return ReportLogic(
        lambda: Session(engine),
        ReportService(AuthService(log_config=LogConfig()), timezone_name=ZONE),
    )


def test_sales_payments_roll_up_in_revenue(initialized_mysql_database):
    """两笔销售的付款在实收汇总里按种类计数并合计金额。"""
    engine = initialized_mysql_database
    _seed(engine)
    card, package = _sell_both(engine)

    assert card.order.kind == "gym_card" and card.payment.amount == CARD_PRICE
    assert package.order.kind == "lesson_package" and package.payment.amount == PACKAGE_PRICE

    # 付款时刻由销售事务生成；窗口从较早那笔的付款时刻起算，两笔都在窗口内。
    earliest = min(card.payment.paid_at, package.payment.paid_at)
    summary = _revenue_logic(engine).revenue(
        ADMIN, DateWindow(start=earliest, end=earliest + timedelta(days=1)),
    )
    assert summary.total_payment_count == 2
    assert summary.total_amount == CARD_PRICE + PACKAGE_PRICE
    assert [(item.sale_kind, item.payment_count, item.total_amount) for item in summary.breakdowns] == [
        ("gym_card", 1, CARD_PRICE), ("lesson_package", 1, PACKAGE_PRICE),
    ]
    # 每笔销售恰好一行订单和一行付款，汇总数的是付款而不是订单。补一行没有付款的订单后，
    # 订单数变成 3、付款数仍是 2，窗口内的汇总与补入之前相同。
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO sale_orders (member_id, kind, total_amount, sold_at, operator_id) "
            "VALUES (7, 'gym_card', 500.00, :sold_at, 2)"
        ), {"sold_at": (earliest + timedelta(hours=1)).replace(tzinfo=None)})
    assert _revenue_logic(engine).revenue(
        ADMIN, DateWindow(start=earliest, end=earliest + timedelta(days=1)),
    ) == summary
    with engine.connect() as connection:
        orders, payments = connection.execute(text(
            "SELECT (SELECT COUNT(*) FROM sale_orders), (SELECT COUNT(*) FROM payments)"
        )).one()
    assert orders == 3 and payments == 2


def test_revenue_window_includes_start_and_excludes_end(initialized_mysql_database):
    """窗口终点等于最早付款时刻时不计入，起点等于最早付款时刻时计入。"""
    engine = initialized_mysql_database
    _seed(engine)
    card, package = _sell_both(engine)
    earliest = min(card.payment.paid_at, package.payment.paid_at)
    # 窗口端点取自销售结果里的付款时刻；它等于库中最早的付款时刻，下面的边界才是精确相等。
    with engine.connect() as connection:
        stored = connection.execute(text("SELECT MIN(paid_at) FROM payments")).scalar_one()
    assert stored == earliest.replace(tzinfo=None)
    logic = _revenue_logic(engine)

    ending_at_earliest = logic.revenue(
        ADMIN, DateWindow(start=earliest - timedelta(seconds=1), end=earliest),
    )
    # 两笔付款都不早于窗口终点，终点那一刻不计入，汇总返回固定的零值分类。
    assert ending_at_earliest.total_payment_count == 0
    assert ending_at_earliest.total_amount == Decimal("0.00")
    assert [(item.sale_kind, item.payment_count, item.total_amount) for item in ending_at_earliest.breakdowns] == [
        ("gym_card", 0, Decimal("0.00")), ("lesson_package", 0, Decimal("0.00")),
    ]

    starting_at_earliest = logic.revenue(
        ADMIN, DateWindow(start=earliest, end=earliest + timedelta(days=1)),
    )
    # 至少一笔付款恰好等于窗口起点且仍被计入，两笔销售都在窗口内。
    assert starting_at_earliest.total_payment_count == 2
