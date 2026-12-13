"""ATT-02/REVIEW-01：在 MySQL v4 结构验证消课后经权益入口读余额、经评价入口提交与被拒的衔接。"""

from datetime import timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from src.config import LogConfig
from src.errors import InvalidState, NotFoundError, PermissionDenied
from src.logic.attendance_logic import AttendanceLogic
from src.logic.entitlement_logic import EntitlementLogic
from src.logic.review_logic import ReviewLogic
from src.models.contracts import Actor, LessonPackageQuery, PageRequest, ReviewInput
from src.services.attendance_service import AttendanceService
from src.services.auth_service import AuthService
from src.services.entitlement_query_service import EntitlementQueryService
from src.services.review_service import ReviewService


MEMBER10 = Actor(account_id=1, role="member", member_id=10, coach_id=None)
MEMBER11 = Actor(account_id=2, role="member", member_id=11, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=20)
ZONE = "Asia/Shanghai"


@pytest.fixture
def links(initialized_mysql_database):
    """造数：会员 10 的课包 1（剩 5 节、占用 2 节）带着已签到预约 40 与仍为已预约的 41；
    会员 11 的预约 42 由 SQL 预置为已完成。三个课次均已下课，时间相对数据库当前时间生成。"""
    engine = initialized_mysql_database
    statements = [
        """INSERT INTO accounts (id, username, password_hash, role) VALUES
           (1, 'close_member1', 'unused', 'member'), (2, 'close_member2', 'unused', 'member'),
           (3, 'close_coach', 'unused', 'coach'), (4, 'close_admin', 'unused', 'admin')""",
        "INSERT INTO members (id, name) VALUES (10, 'Closeout member 1'), (11, 'Closeout member 2')",
        "INSERT INTO coaches (id, name) VALUES (20, 'Closeout coach')",
        """INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by)
           VALUES (1, 10, NOW(6), 4), (2, 11, NOW(6), 4)""",
        "INSERT INTO coach_account_links (account_id, coach_id, linked_at, linked_by) "
        "VALUES (3, 20, NOW(6), 4)",
        "INSERT INTO courses (id, name, duration_minutes) VALUES (1, 'Private session', 60)",
        "INSERT INTO rooms (id, name) VALUES (1, 'Closeout room')",
        """INSERT INTO course_sessions
           (id, course_id, coach_id, room_id, course_name, kind, starts_at, ends_at, capacity, status)
           VALUES
           (30, 1, 20, 1, 'Private session', 'private',
            DATE_SUB(NOW(6), INTERVAL 26 HOUR), DATE_SUB(NOW(6), INTERVAL 25 HOUR), 1, 'scheduled'),
           (31, 1, 20, 1, 'Private session', 'private',
            DATE_SUB(NOW(6), INTERVAL 24 HOUR), DATE_SUB(NOW(6), INTERVAL 23 HOUR), 1, 'scheduled'),
           (32, 1, 20, 1, 'Private session', 'private',
            DATE_SUB(NOW(6), INTERVAL 22 HOUR), DATE_SUB(NOW(6), INTERVAL 21 HOUR), 1, 'scheduled')""",
        "INSERT INTO lesson_package_products (id, name, price, lesson_credits) "
        "VALUES (1, 'Closeout lessons', 100.00, 10)",
        """INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) VALUES
           (1, 10, 'lesson_package', 100.00, DATE_SUB(NOW(6), INTERVAL 3 DAY), 4),
           (2, 11, 'lesson_package', 100.00, DATE_SUB(NOW(6), INTERVAL 3 DAY), 4)""",
        """INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, quantity, unit_price, line_amount)
           VALUES (1, 1, 10, 'lesson_package', 'Closeout lessons', 1, 100.00, 100.00),
                  (2, 2, 11, 'lesson_package', 'Closeout lessons', 1, 100.00, 100.00)""",
        "INSERT INTO lesson_package_sale_items (sale_item_id, member_id, lesson_package_product_id) "
        "VALUES (1, 10, 1), (2, 11, 1)",
        """INSERT INTO lesson_packages
           (id, member_id, product_id, purchase_sale_item_id, name, total_lessons,
            remaining_lessons, reserved_lessons, valid_from)
           VALUES (1, 10, 1, 1, 'Closeout lessons', 10, 5, 2, DATE_SUB(CURDATE(), INTERVAL 10 DAY)),
                  (2, 11, 1, 2, 'Closeout lessons', 10, 8, 0, DATE_SUB(CURDATE(), INTERVAL 10 DAY))""",
        """INSERT INTO bookings
           (id, member_id, session_id, lesson_package_id, status, booked_at, checked_in_at, closed_at)
           VALUES (40, 10, 30, 1, 'checked_in', DATE_SUB(NOW(6), INTERVAL 3 DAY),
                   DATE_SUB(NOW(6), INTERVAL 26 HOUR), NULL),
                  (41, 10, 31, 1, 'reserved', DATE_SUB(NOW(6), INTERVAL 3 DAY), NULL, NULL),
                  (42, 11, 32, 2, 'completed', DATE_SUB(NOW(6), INTERVAL 3 DAY),
                   DATE_SUB(NOW(6), INTERVAL 22 HOUR), DATE_SUB(NOW(6), INTERVAL 21 HOUR))""",
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    return SimpleNamespace(
        attendance=AttendanceLogic(
            factory, AttendanceService(AuthService(log_config=LogConfig())),
        ),
        entitlement=EntitlementLogic(
            lambda: Session(engine),
            EntitlementQueryService(AuthService(log_config=LogConfig()), timezone_name=ZONE),
        ),
        review=ReviewLogic(factory, ReviewService(AuthService(log_config=LogConfig()))),
    )


def _booking_state(engine, booking_id):
    """返回预约行的状态与结束时刻。"""
    with engine.connect() as connection:
        return connection.execute(text(
            "SELECT status, closed_at FROM bookings WHERE id = :id"
        ), {"id": booking_id}).one()


def test_complete_then_entitlement_reads_deducted_balance(initialized_mysql_database, links):
    engine = initialized_mysql_database
    before = links.entitlement.get_lesson_package(MEMBER10, 1)
    # 两条开放预约各占 1 节：剩 5 节、占用 2 节，可用 3 节。
    assert (before.remaining_lessons, before.reserved_lessons, before.available_lessons) == (5, 2, 3)
    consumption = links.attendance.complete(COACH, 40)
    assert (consumption.booking_id, consumption.lesson_package_id, consumption.lessons_used) == (40, 1, 1)
    assert consumption.completed_at.tzinfo is timezone.utc
    # 消课把剩余与占用各减 1：预约 41 仍占用 1 节，可用课节数不变。
    detail = links.entitlement.get_lesson_package(MEMBER10, 1)
    assert (detail.remaining_lessons, detail.reserved_lessons, detail.available_lessons) == (4, 1, 3)
    page = links.entitlement.list_lesson_packages(MEMBER10, LessonPackageQuery(paging=PageRequest()))
    assert page.total == 1
    assert (page.items[0].id, page.items[0].remaining_lessons, page.items[0].reserved_lessons) == (1, 4, 1)
    status, closed_at = _booking_state(engine, 40)
    assert status == "completed"
    assert closed_at is not None
    with engine.connect() as connection:
        stored = connection.execute(text(
            "SELECT available_lessons FROM lesson_packages WHERE id = 1"
        )).scalar_one()
    assert stored == 3 == detail.available_lessons


def test_complete_then_review_submits_and_reads_back(initialized_mysql_database, links):
    engine = initialized_mysql_database
    links.attendance.complete(COACH, 40)
    view = links.review.create_review(
        MEMBER10, ReviewInput(booking_id=40, rating=5, comment="消课后补交的评价"),
    )
    assert (view.booking_id, view.member_id, view.session_id, view.coach_id) == (40, 10, 30, 20)
    assert (view.rating, view.comment) == (5, "消课后补交的评价")
    assert view.created_at.tzinfo is timezone.utc
    assert links.review.get_review(MEMBER10, view.id) == view
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM reviews")) == 1


def test_review_rejected_while_booking_still_reserved(initialized_mysql_database, links):
    engine = initialized_mysql_database
    with pytest.raises(InvalidState, match="只有已完成的预约可以评价"):
        links.review.create_review(MEMBER10, ReviewInput(booking_id=41, rating=5, comment="尚未消课"))
    assert tuple(_booking_state(engine, 41)) == ("reserved", None)
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM reviews")) == 0


def test_review_rejected_for_other_members_booking(initialized_mysql_database, links):
    engine = initialized_mysql_database
    # 会员只能评价本人预约；他人预约按不可见处理。
    with pytest.raises(NotFoundError, match="预约不存在或不可见"):
        links.review.create_review(MEMBER10, ReviewInput(booking_id=42, rating=5, comment="他人预约"))
    # 非会员角色没有提交评价的权限。
    with pytest.raises(PermissionDenied, match="只有会员可以提交本人课程的评价"):
        links.review.create_review(COACH, ReviewInput(booking_id=40, rating=5, comment="教练代评"))
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM reviews")) == 0
