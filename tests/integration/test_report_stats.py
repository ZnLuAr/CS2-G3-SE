"""REPORT-02、REPORT-03、REPORT-04、REPORT-05：真实 MySQL 上的会员权益、课次与教练统计及 CSV 导出。

卡、课包、课次和预约用 SQL 直接预置，外键、非空列和 CHECK 约束要求的上游行都按真实表结构
补齐；这里验证的是报表读取这些行时的聚合结果：分类互斥与会员去重、到课率、筛选与稳定分页、
按主键游标的批量导出，以及导出数值与统计一致。
"""

from __future__ import annotations

import csv
import io
from dataclasses import fields
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.config import LogConfig
from src.db.report_repo import ReportRepository
from src.errors import PermissionDenied
from src.logic.report_logic import ReportLogic
from src.models.contracts import Actor, DateWindow, MembershipStats, PageRequest, SessionQuery
from src.services.auth_service import AuthService
from src.services.report_service import ReportService
from tests.support.clock import utc_clock_at


# 窗口的起点与课次 1、2 的开始时刻相同，终点与课次 3 的开始时刻相同。
START = datetime(2026, 10, 20, 10, tzinfo=timezone.utc)
WINDOW = DateWindow(start=START, end=START + timedelta(days=1))
# 服务的统计时刻和业务日期取当前时间；固定的历史值只直接交给仓储，用来覆盖日期边界。
TODAY = date(2026, 10, 21)
AS_OF = datetime(2026, 10, 21, 12, tzinfo=timezone.utc)
DENIED = "当前角色无权查询此报表"
ADMIN = Actor(account_id=1, role="admin", member_id=None, coach_id=None)
RECEPTIONIST = Actor(account_id=2, role="receptionist", member_id=None, coach_id=None)
SESSION_HEADER = [
    "session_id", "starts_at", "reserved_count", "checked_in_count",
    "completed_count", "no_show_count", "cancelled_count", "attendance_rate",
]
COACH_HEADER = ["coach_id", "coach_name", "completed_sessions", "attended_members"]
# 课次：编号 → (教练, 场地, 状态)。
SESSIONS = {
    1: (1, 1, "completed"), 2: (2, 2, "scheduled"), 3: (2, 1, "completed"),
    4: (2, 1, "completed"), 5: (2, 1, "scheduled"), 6: (1, 1, "completed"),
}
# 课次起止时刻：按 UTC 写进不带时区的 DATETIME 列。课次 1、2 从窗口起点开始，课次 3 从窗口
# 终点开始，课次 6 在窗口开始之前；窗口内只有课次 1、2、4，起点计入、终点不计入。
SESSION_TIMES = {
    1: (datetime(2026, 10, 20, 10, 0), datetime(2026, 10, 20, 11, 0)),
    2: (datetime(2026, 10, 20, 10, 0), datetime(2026, 10, 20, 11, 0)),
    3: (datetime(2026, 10, 21, 10, 0), datetime(2026, 10, 21, 11, 0)),
    4: (datetime(2026, 10, 20, 13, 0), datetime(2026, 10, 20, 14, 0)),
    5: (datetime(2026, 10, 22, 0, 0), datetime(2026, 10, 22, 1, 0)),
    6: (datetime(2026, 10, 19, 10, 0), datetime(2026, 10, 19, 11, 0)),
}
# 预约：(预约, 会员, 课次, 状态)。每名会员一个课包，课包编号与会员编号相同。
BOOKINGS = (
    (1, 1, 1, "completed"), (2, 2, 1, "completed"), (3, 3, 1, "no_show"),
    (4, 4, 1, "cancelled"), (5, 1, 2, "checked_in"), (6, 2, 2, "completed"),
    (7, 3, 2, "reserved"), (8, 1, 3, "completed"), (9, 1, 5, "completed"),
)


def _seed_accounts(engine):
    """预置管理员与前台账号：统计和导出只允许管理员，前台账号用来验证拒绝路径。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id, username, password_hash, role) VALUES "
            "(1, 'stats_admin', 'test-unused', 'admin'), (2, 'stats_front', 'test-unused', 'receptionist')"
        ))


def _sold(connection, number, member_id, kind, product_id, name, price):
    """写入一条购买来源：订单、订单项目和卡或课包的销售项目，三行共用编号 number。

    gym_cards.purchase_sale_item_id 与 lesson_packages.purchase_sale_item_id 各有唯一约束，
    并且外键到销售项目，所以每张卡、每个课包都要有自己的一条购买来源。
    """
    origin = {"id": number, "member_id": member_id, "product_id": product_id}
    order = {"id": number, "member_id": member_id, "kind": kind, "price": price}
    connection.execute(text(
        "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
        "VALUES (:id, :member_id, :kind, :price, '2026-10-01 09:00:00', 1)"
    ), order)
    connection.execute(text(
        "INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, quantity, "
        "unit_price, line_amount) VALUES (:id, :id, :member_id, :kind, :name, 1, :price, :price)"
    ), {**order, "name": name})
    if kind == "gym_card":
        connection.execute(text(
            "INSERT INTO gym_card_sale_items (sale_item_id, member_id, kind, gym_card_product_id) "
            "VALUES (:id, :member_id, 'gym_card', :product_id)"
        ), origin)
    else:
        connection.execute(text(
            "INSERT INTO lesson_package_sale_items (sale_item_id, member_id, kind, "
            "lesson_package_product_id) VALUES (:id, :member_id, 'lesson_package', :product_id)"
        ), origin)


def _seed_sessions(engine):
    """预置三名教练、两个场地、四名各带课包的会员、六个课次和九条预约。

    预约的时间列按 bookings 表 CHECK 的状态组合填写：已签到和已完成的预约有签到时刻，
    开放预约和已签到以外的预约有结束时刻。
    私教课次容量固定为 1，这里仍在课次 1 上放了四名会员的预约、课次 2 上放了三名会员的预约：
    到课率要出现 0 和 1 以外的值，已取消和开放预约又要留在分子分母之外，都需要一个课次上
    有多条预约。订单的操作员是 _seed_accounts 预置的账号 1，要先调用它。
    """
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO coaches (id, name) VALUES (1, 'First'), (2, 'Second'), (3, 'Empty')"
        ))
        connection.execute(text(
            "INSERT INTO members (id, name) VALUES (1, 'Learner One'), (2, 'Learner Two'), "
            "(3, 'Learner Three'), (4, 'Learner Four')"
        ))
        connection.execute(text(
            "INSERT INTO courses (id, name, duration_minutes) VALUES (1, 'Private session', 60)"
        ))
        connection.execute(text(
            "INSERT INTO rooms (id, name) VALUES (1, 'Studio one'), (2, 'Studio two')"
        ))
        connection.execute(text(
            "INSERT INTO lesson_package_products (id, name, price, lesson_credits) "
            "VALUES (1, 'Ten lessons', 999.00, 10)"
        ))
        for member_id in (1, 2, 3, 4):
            _sold(connection, member_id, member_id, "lesson_package", 1, "Ten lessons", Decimal("999.00"))
            connection.execute(text(
                "INSERT INTO lesson_packages (id, member_id, product_id, purchase_sale_item_id, name, "
                "total_lessons, remaining_lessons, reserved_lessons, valid_from) "
                "VALUES (:id, :id, 1, :id, 'Ten lessons', 10, 8, 2, '2026-10-01')"
            ), {"id": member_id})
        for session_id, (coach_id, room_id, status) in SESSIONS.items():
            starts_at, ends_at = SESSION_TIMES[session_id]
            connection.execute(text(
                "INSERT INTO course_sessions (id, course_id, coach_id, room_id, course_name, kind, "
                "starts_at, ends_at, capacity, status) VALUES "
                "(:id, 1, :coach_id, :room_id, 'Private session', 'private', :starts_at, :ends_at, 1, :status)"
            ), {
                "id": session_id, "coach_id": coach_id, "room_id": room_id, "status": status,
                "starts_at": starts_at, "ends_at": ends_at,
            })
        for booking_id, member_id, session_id, status in BOOKINGS:
            starts_at, ends_at = SESSION_TIMES[session_id]
            connection.execute(text(
                "INSERT INTO bookings (id, member_id, session_id, lesson_package_id, status, "
                "booked_at, checked_in_at, closed_at) VALUES "
                "(:id, :member_id, :session_id, :member_id, :status, :booked_at, :checked_in_at, :closed_at)"
            ), {
                "id": booking_id, "member_id": member_id, "session_id": session_id, "status": status,
                "booked_at": starts_at - timedelta(days=1),
                "checked_in_at": starts_at if status in ("checked_in", "completed") else None,
                "closed_at": None if status in ("reserved", "checked_in") else ends_at,
            })


def _seed_entitlements(engine, business_date):
    """按业务日期预置三名会员、八张卡和八个课包，报表的每种类别都有数据。

    其中五类各放两个：可用次卡、作废卡、生效课包、未生效课包和已过期课包，用来验证同类多条
    的计数。期限卡和课包的日期都相对 business_date 偏移：此前生效、次日截止的算有效或生效，次日
    生效的算未生效，当天截止的算过期。期限卡的有效天数是 21 天，次卡的总次数和课包的总课节
    都是 10，与各自的产品一致。订单的操作员是 _seed_accounts 预置的账号 1，要先调用它。
    """
    days = 21
    opening = business_date - timedelta(days=20)
    closing = business_date - timedelta(days=days)
    next_day = business_date + timedelta(days=1)
    later = next_day + timedelta(days=days)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO members (id, name, status, archived_at) VALUES "
            "(1, 'Member One', 'active', NULL), (2, 'Member Two', 'active', NULL), "
            "(3, 'Member Three', 'archived', '2026-10-01 00:00:00')"
        ))
        connection.execute(text(
            "INSERT INTO gym_card_products (id, kind, name, price) VALUES "
            "(1, 'duration', 'Three-week card', 299.00), (2, 'visit', 'Ten entries', 199.00)"
        ))
        connection.execute(text(
            "INSERT INTO duration_gym_card_products (product_id, kind, valid_days, start_policy) "
            "VALUES (1, 'duration', 21, 'immediate')"
        ))
        connection.execute(text(
            "INSERT INTO visit_gym_card_products (product_id, kind, total_entries) "
            "VALUES (2, 'visit', 10)"
        ))
        connection.execute(text(
            "INSERT INTO lesson_package_products (id, name, price, lesson_credits) "
            "VALUES (1, 'Ten lessons', 999.00, 10)"
        ))
        # 期限卡：(卡, 会员, 状态, 生效日, 截止日)。
        for card_id, member_id, status, valid_from, valid_until in (
            (1, 1, "active", opening, next_day),        # 有效期内
            (2, 1, "active", next_day, later),          # 次日才生效
            (3, 2, "active", closing, business_date),   # 当天截止，已过期
            (4, 2, "void", next_day, later),            # 作废，不归未生效
        ):
            _sold(connection, 100 + card_id, member_id, "gym_card", 1, "Three-week card", Decimal("299.00"))
            connection.execute(text(
                "INSERT INTO gym_cards (id, member_id, product_id, kind, purchase_sale_item_id, "
                "name, status) VALUES (:card_id, :member_id, 1, 'duration', :item_id, "
                "'Three-week card', :status)"
            ), {"card_id": card_id, "member_id": member_id, "item_id": 100 + card_id, "status": status})
            connection.execute(text(
                "INSERT INTO duration_gym_cards (gym_card_id, member_id, kind, valid_days, "
                "start_policy, valid_from, valid_until) VALUES "
                "(:card_id, :member_id, 'duration', :days, 'immediate', :valid_from, :valid_until)"
            ), {
                "card_id": card_id, "member_id": member_id, "days": days,
                "valid_from": valid_from.isoformat(), "valid_until": valid_until.isoformat(),
            })
        # 次卡：(卡, 会员, 状态, 剩余次数)。
        for card_id, member_id, status, remaining_entries in (
            (5, 1, "active", 3),    # 可用
            (6, 2, "active", 0),    # 已用完
            (7, 2, "void", 8),      # 作废，余额不计
            (8, 3, "active", 2),    # 归档会员名下的可用卡
        ):
            _sold(connection, 100 + card_id, member_id, "gym_card", 2, "Ten entries", Decimal("199.00"))
            connection.execute(text(
                "INSERT INTO gym_cards (id, member_id, product_id, kind, purchase_sale_item_id, "
                "name, status) VALUES (:card_id, :member_id, 2, 'visit', :item_id, 'Ten entries', :status)"
            ), {"card_id": card_id, "member_id": member_id, "item_id": 100 + card_id, "status": status})
            connection.execute(text(
                "INSERT INTO visit_gym_cards (gym_card_id, member_id, kind, total_entries, "
                "remaining_entries) VALUES (:card_id, :member_id, 'visit', 10, :remaining_entries)"
            ), {"card_id": card_id, "member_id": member_id, "remaining_entries": remaining_entries})
        # 课包：(课包, 会员, 状态, 生效日, 截止日, 剩余课节, 已预约课节)。
        for package_id, member_id, status, valid_from, valid_until, remaining, reserved in (
            (1, 1, "active", opening, None, 5, 2),            # 生效中
            (2, 2, "active", next_day, None, 0, 0),           # 次日才生效
            (3, 1, "active", opening, business_date, 0, 0),   # 当天截止，已过期
            (4, 2, "void", next_day, None, 7, 2),             # 作废，不归未生效
            (5, 3, "active", opening, None, 0, 0),            # 已用完
            (6, 1, "active", opening, None, 4, 4),            # 剩余课节全部被预约占用
            (7, 2, "active", next_day, None, 10, 1),          # 次日才生效
            (8, 3, "active", opening, business_date, 6, 1),   # 当天截止，已过期
        ):
            _sold(connection, 200 + package_id, member_id, "lesson_package", 1, "Ten lessons", Decimal("999.00"))
            connection.execute(text(
                "INSERT INTO lesson_packages (id, member_id, product_id, purchase_sale_item_id, name, "
                "total_lessons, remaining_lessons, reserved_lessons, valid_from, valid_until, status) "
                "VALUES (:package_id, :member_id, 1, :item_id, 'Ten lessons', 10, :remaining, "
                ":reserved, :valid_from, :valid_until, :status)"
            ), {
                "package_id": package_id, "member_id": member_id, "item_id": 200 + package_id,
                "remaining": remaining, "reserved": reserved, "valid_from": valid_from.isoformat(),
                "valid_until": None if valid_until is None else valid_until.isoformat(),
                "status": status,
            })


def _logic(engine):
    return ReportLogic(
        lambda: Session(engine),
        ReportService(AuthService(log_config=LogConfig()), timezone_name="Asia/Shanghai"),
    )


def _csv(export):
    """返回导出内容的表头和按表头取值的数据行。"""
    reader = csv.DictReader(io.StringIO(export.content.decode("utf-8-sig")))
    return reader.fieldnames, list(reader)


def test_empty_database_returns_zero_stats_and_header_only_exports(initialized_mysql_database):
    """没有业务数据时三个统计返回零值，三个导出只有表头、行数为 0。"""
    engine = initialized_mysql_database
    _seed_accounts(engine)
    logic = _logic(engine)

    stats = logic.membership_stats(ADMIN)
    assert all(getattr(stats, field.name) == 0 for field in fields(stats)
               if field.name not in {"as_of", "business_date"})
    sessions = logic.session_stats(ADMIN, SessionQuery())
    assert (sessions.total, sessions.items) == (0, [])
    coaches = logic.coach_stats(ADMIN, WINDOW, PageRequest())
    assert (coaches.total, coaches.items) == (0, [])
    for export, header in (
        (logic.export_memberships(ADMIN), [field.name for field in fields(MembershipStats)]),
        (logic.export_sessions(ADMIN, SessionQuery()), SESSION_HEADER),
        (logic.export_coaches(ADMIN, WINDOW), COACH_HEADER),
    ):
        assert export.content.startswith(b"\xef\xbb\xbf")
        assert export.row_count == 0
        assert _csv(export) == (header, [])


def test_membership_stats_classifies_exclusively_and_deduplicates_members(initialized_mysql_database):
    """每张卡、每个课包只进入一类，有卡会员按会员去重，课包先按状态和日期分类再看余额。"""
    engine = initialized_mysql_database
    _seed_accounts(engine)
    _seed_entitlements(engine, TODAY)
    with Session(engine) as session:
        stats = ReportRepository(session).membership_stats(AS_OF, business_date=TODAY)

    assert (stats.as_of, stats.business_date) == (AS_OF, TODAY)
    assert (stats.active_member_profiles, stats.archived_member_profiles) == (2, 1)
    assert (stats.valid_duration_gym_card_count, stats.future_duration_gym_cards,
            stats.expired_duration_gym_cards) == (1, 1, 1)
    assert (stats.usable_visit_gym_card_count, stats.exhausted_visit_gym_cards,
            stats.void_gym_cards, stats.remaining_visit_entries) == (2, 1, 2, 5)
    # 会员 1 有有效期限卡和可用次卡，只算一次；会员 2 只有已过期、已用完和已作废的卡，不算；
    # 归档会员 3 名下有可用次卡，也计入。
    assert stats.members_with_gym_access == 2
    assert (stats.active_lesson_package_count, stats.future_lesson_packages,
            stats.expired_lesson_packages, stats.void_lesson_packages,
            stats.exhausted_lesson_packages) == (2, 2, 2, 1, 1)
    assert (stats.remaining_lessons, stats.reserved_lessons, stats.available_lessons) == (25, 8, 3)


def test_export_memberships_matches_membership_stats(initialized_mysql_database, monkeypatch):
    """权益导出一行，表头与 MembershipStats 的字段一致，各数值等于同一业务日期下的统计。"""
    engine = initialized_mysql_database
    _seed_accounts(engine)
    # 统计与导出的统计时刻和业务日期由服务按门店时区取当前时间。把服务的时钟固定在 AS_OF
    # （上海时间 20:00），业务日期就是 TODAY，数据可以直接按 TODAY 预置，结果不随运行时刻变化。
    monkeypatch.setattr("src.services.report_service.datetime", utc_clock_at(AS_OF))
    _seed_entitlements(engine, TODAY)
    logic = _logic(engine)

    stats = logic.membership_stats(ADMIN)
    exported = logic.export_memberships(ADMIN)
    assert exported.content.startswith(b"\xef\xbb\xbf")
    header, rows = _csv(exported)
    assert header == [field.name for field in fields(MembershipStats)]
    assert (exported.row_count, len(rows)) == (1, 1)
    assert (stats.as_of, stats.business_date) == (AS_OF, TODAY)
    assert rows[0]["business_date"] == TODAY.isoformat()
    # 前两列是统计时刻和业务日期，已经单独断言；其余数值列逐个与统计比较。
    counts = header[2:]
    assert [int(rows[0][name]) for name in counts] == [getattr(stats, name) for name in counts]
    assert (int(rows[0]["valid_duration_gym_card_count"]), int(rows[0]["members_with_gym_access"]),
            int(rows[0]["available_lessons"])) == (1, 2, 3)
    with pytest.raises(PermissionDenied, match=DENIED):
        logic.membership_stats(RECEPTIONIST)
    with pytest.raises(PermissionDenied, match=DENIED):
        logic.export_memberships(RECEPTIONIST)


def test_session_stats_counts_statuses_and_pages_in_stable_order(initialized_mysql_database):
    """课次统计按预约当前状态计数；分页总数与数据同范围，同一时刻按编号降序。

    到课率只在课次已结束、没有开放预约或已签到的预约、分母大于 0 时计算。服务的统计时刻取
    当前时间，这里直接给仓储一个固定的统计时刻，才能验证课次结束前后到课率的变化。
    """
    engine = initialized_mysql_database
    _seed_accounts(engine)
    _seed_sessions(engine)
    with Session(engine) as session:
        repository = ReportRepository(session)
        first = repository.session_stats(
            SessionQuery(window=WINDOW, paging=PageRequest(page_size=2)), as_of=AS_OF,
        )
        second = repository.session_stats(
            SessionQuery(window=WINDOW, paging=PageRequest(page=2, page_size=2)), as_of=AS_OF,
        )

    assert (first.total, second.total) == (3, 3)
    assert [row.session_id for row in first.items] == [4, 2]
    # 课次 4 没有预约，分母为 0；课次 2 还有已签到和开放预约，没有结算。
    assert [(row.completed_count, row.no_show_count, row.attendance_rate) for row in first.items] == [
        (0, 0, None), (1, 0, None),
    ]
    row = second.items[0]
    assert row.session_id == 1
    assert (row.completed_count, row.no_show_count, row.cancelled_count) == (2, 1, 1)
    assert row.attendance_rate == Decimal(2) / Decimal(3)
    assert row.starts_at == datetime(2026, 10, 20, 10, tzinfo=timezone.utc)


@pytest.mark.parametrize("query, expected", [
    (SessionQuery(coach_id=2), [5, 3, 4, 2]),
    (SessionQuery(room_id=2), [2]),
    (SessionQuery(status="completed", window=WINDOW), [4, 1]),
    (SessionQuery(kind="private", coach_id=2, room_id=1, status="completed", window=WINDOW), [4]),
])
def test_session_stats_filters_scope_count_and_data_together(initialized_mysql_database, query, expected):
    """类型、教练、场地、状态和开始时刻窗口同时作用于总数和当前页。

    课次表的 CHECK 约束把类型固定为私教课，带不带类型筛选结果相同；类型条件只在替身会话的
    单元测试里验证，这里验证它与其他条件可以同时生效。
    """
    engine = initialized_mysql_database
    _seed_accounts(engine)
    _seed_sessions(engine)
    with Session(engine) as session:
        page = ReportRepository(session).session_stats(query, as_of=AS_OF)

    assert page.total == len(expected)
    assert [row.session_id for row in page.items] == expected


def test_session_stats_batch_ignores_ui_page_and_keeps_snapshot_time(initialized_mysql_database):
    """导出用的批量读取按主键游标升序取数、不看界面页码；到课率按传入的同一个统计时刻判断。"""
    engine = initialized_mysql_database
    _seed_accounts(engine)
    _seed_sessions(engine)
    query = SessionQuery(window=WINDOW, paging=PageRequest(page=100, page_size=1))
    ended_at = datetime(2026, 10, 20, 11, tzinfo=timezone.utc)
    with Session(engine) as session:
        repository = ReportRepository(session)
        first = repository.session_stats_batch(query, as_of=AS_OF, limit=2)
        rest = repository.session_stats_batch(query, as_of=AS_OF, after_id=2)
        upcoming = repository.session_stats_batch(SessionQuery(), as_of=AS_OF, after_id=4)
        at_end = repository.session_stats_batch(query, as_of=ended_at, limit=1)
        before_end = repository.session_stats_batch(
            query, as_of=ended_at - timedelta(microseconds=1), limit=1,
        )

    assert [row.session_id for row in first] == [1, 2]
    assert [row.session_id for row in rest] == [4]
    # 课次 5 在统计时刻 AS_OF 还没结束，即使已有预约也不计算到课率。
    assert (upcoming[0].session_id, upcoming[0].attendance_rate) == (5, None)
    assert at_end[0].attendance_rate == Decimal(2) / Decimal(3)
    assert before_end[0].attendance_rate is None


def test_export_sessions_covers_filtered_rows_ignoring_ui_page(initialized_mysql_database, monkeypatch):
    """课次导出按主键游标分批读完筛选范围内的全部课次，各行数值与同一筛选的列表统计一致。"""
    engine = initialized_mysql_database
    _seed_accounts(engine)
    _seed_sessions(engine)
    monkeypatch.setattr("src.services.report_service._BATCH_SIZE", 1)
    logic = _logic(engine)
    # 界面停在第 99 页、每页 1 条；导出不看页码。
    query = SessionQuery(window=WINDOW, status="completed", paging=PageRequest(page=99, page_size=1))

    exported = logic.export_sessions(ADMIN, query)
    assert exported.content.startswith(b"\xef\xbb\xbf")
    assert exported.row_count == 2
    header, rows = _csv(exported)
    assert header == SESSION_HEADER
    assert [int(row["session_id"]) for row in rows] == [1, 4]
    assert [row["starts_at"] for row in rows] == [
        "2026-10-20T10:00:00+00:00", "2026-10-20T13:00:00+00:00",
    ]
    assert (Decimal(rows[0]["attendance_rate"]), rows[1]["attendance_rate"]) == (
        Decimal(2) / Decimal(3), "",
    )
    listed = {
        item.session_id: item for item in logic.session_stats(
            ADMIN, SessionQuery(window=WINDOW, status="completed"),
        ).items
    }
    assert sorted(listed) == [1, 4]
    for row in rows:
        item = listed[int(row["session_id"])]
        assert [int(row[name]) for name in (
            "reserved_count", "checked_in_count", "completed_count", "no_show_count", "cancelled_count",
        )] == [
            item.reserved_count, item.checked_in_count, item.completed_count,
            item.no_show_count, item.cancelled_count,
        ]
    with pytest.raises(PermissionDenied, match=DENIED):
        logic.session_stats(RECEPTIONIST, query)
    with pytest.raises(PermissionDenied, match=DENIED):
        logic.export_sessions(RECEPTIONIST, query)


def test_coach_stats_counts_completed_sessions_and_completed_bookings(initialized_mysql_database):
    """教练统计只计窗口内已完成的课次和这些课次上已完成的预约，零业绩教练也在分页里。"""
    engine = initialized_mysql_database
    _seed_accounts(engine)
    _seed_sessions(engine)
    logic = _logic(engine)

    first = logic.coach_stats(ADMIN, WINDOW, PageRequest(page_size=2))
    second = logic.coach_stats(ADMIN, WINDOW, PageRequest(page=2, page_size=2))
    assert (first.total, second.total) == (3, 3)
    assert [
        (row.coach_id, row.coach_name, row.completed_sessions, row.attended_members)
        for row in first.items
    ] == [(1, "First", 1, 2), (2, "Second", 1, 0)]
    # 教练 2 只有课次 4 是窗口内的已完成课次：课次 2 的状态还是 `scheduled`，课次 3、5 不在窗口内；
    # 教练 3 没有课次。
    assert [
        (row.coach_id, row.coach_name, row.completed_sessions, row.attended_members)
        for row in second.items
    ] == [(3, "Empty", 0, 0)]
    with Session(engine) as session:
        batch = ReportRepository(session).coach_stats_batch
        assert [row.coach_id for row in batch(WINDOW, after_id=1, limit=1)] == [2]
        assert [row.coach_id for row in batch(WINDOW, after_id=2)] == [3]
    with pytest.raises(PermissionDenied, match=DENIED):
        logic.coach_stats(RECEPTIONIST, WINDOW, PageRequest())


def test_export_coaches_matches_coach_stats(initialized_mysql_database, monkeypatch):
    """教练导出按主键游标分批读完包括零业绩教练在内的全部教练，四列与分页统计相同。"""
    engine = initialized_mysql_database
    _seed_accounts(engine)
    _seed_sessions(engine)
    monkeypatch.setattr("src.services.report_service._BATCH_SIZE", 1)
    logic = _logic(engine)

    exported = logic.export_coaches(ADMIN, WINDOW)
    assert exported.content.startswith(b"\xef\xbb\xbf")
    assert exported.row_count == 3
    header, rows = _csv(exported)
    assert header == COACH_HEADER
    listed = logic.coach_stats(ADMIN, WINDOW, PageRequest(page_size=10))
    assert listed.total == 3
    assert [(int(row["coach_id"]), row["coach_name"], int(row["completed_sessions"]),
             int(row["attended_members"])) for row in rows] == [
        (item.coach_id, item.coach_name, item.completed_sessions, item.attended_members)
        for item in listed.items
    ] == [(1, "First", 1, 2), (2, "Second", 1, 0), (3, "Empty", 0, 0)]
    with pytest.raises(PermissionDenied, match=DENIED):
        logic.export_coaches(RECEPTIONIST, WINDOW)
