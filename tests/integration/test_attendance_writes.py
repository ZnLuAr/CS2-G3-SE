"""ATT-01/04：在 MySQL v4 结构验证签到与到场更正的写入路径、时间窗口与并发签到只写一次。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timezone
from threading import Barrier

import pytest
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from src.config import LogConfig
from src.db.booking_repo import BookingRepository
from src.errors import InvalidState
from src.logic.attendance_logic import AttendanceLogic
from src.models.contracts import Actor
from src.services.attendance_service import AttendanceService
from src.services.auth_service import AuthService


MEMBER = Actor(account_id=1, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=2, role="coach", member_id=None, coach_id=20)
ADMIN = Actor(account_id=3, role="admin", member_id=None, coach_id=None)


@pytest.fixture
def logic(initialized_mysql_database):
    """造数：会员 10 的课包 1（剩 5 节、占用 4 节）在四个课次上各有一条 reserved 预约。

    课次时间相对数据库当前时间生成：30 与 31 正在上课，32 在两小时后开课，
    33 已下课半小时；预约 40 到 43 分别落在这些课次上。"""
    engine = initialized_mysql_database
    statements = [
        """INSERT INTO accounts (id, username, password_hash, role) VALUES
           (1, 'attw_member1', 'unused', 'member'),
           (2, 'attw_coach1', 'unused', 'coach'),
           (3, 'attw_admin', 'unused', 'admin')""",
        "INSERT INTO members (id, name) VALUES (10, 'Attwrite member')",
        "INSERT INTO coaches (id, name) VALUES (20, 'Attwrite coach')",
        "INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by) "
        "VALUES (1, 10, NOW(6), 3)",
        "INSERT INTO coach_account_links (account_id, coach_id, linked_at, linked_by) "
        "VALUES (2, 20, NOW(6), 3)",
        "INSERT INTO courses (id, name, duration_minutes) VALUES (1, 'Private session', 60)",
        "INSERT INTO rooms (id, name) VALUES (1, 'Attwrite room')",
        """INSERT INTO course_sessions
           (id, course_id, coach_id, room_id, course_name, kind, starts_at, ends_at, capacity, status)
           VALUES
           (30, 1, 20, 1, 'Private session', 'private',
            DATE_SUB(NOW(6), INTERVAL 10 MINUTE), DATE_ADD(NOW(6), INTERVAL 50 MINUTE), 1, 'scheduled'),
           (31, 1, 20, 1, 'Private session', 'private',
            DATE_SUB(NOW(6), INTERVAL 15 MINUTE), DATE_ADD(NOW(6), INTERVAL 45 MINUTE), 1, 'scheduled'),
           (32, 1, 20, 1, 'Private session', 'private',
            DATE_ADD(NOW(6), INTERVAL 2 HOUR), DATE_ADD(NOW(6), INTERVAL 3 HOUR), 1, 'scheduled'),
           (33, 1, 20, 1, 'Private session', 'private',
            DATE_SUB(NOW(6), INTERVAL 90 MINUTE), DATE_SUB(NOW(6), INTERVAL 30 MINUTE), 1, 'scheduled')""",
        "INSERT INTO lesson_package_products (id, name, price, lesson_credits) "
        "VALUES (1, 'Attwrite lessons', 100.00, 10)",
        "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
        "VALUES (1, 10, 'lesson_package', 100.00, DATE_SUB(NOW(6), INTERVAL 3 DAY), 3)",
        "INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, quantity, "
        "unit_price, line_amount) "
        "VALUES (1, 1, 10, 'lesson_package', 'Attwrite lessons', 1, 100.00, 100.00)",
        "INSERT INTO lesson_package_sale_items (sale_item_id, member_id, lesson_package_product_id) "
        "VALUES (1, 10, 1)",
        "INSERT INTO lesson_packages "
        "(id, member_id, product_id, purchase_sale_item_id, name, total_lessons, "
        "remaining_lessons, reserved_lessons, valid_from) "
        "VALUES (1, 10, 1, 1, 'Attwrite lessons', 10, 5, 4, DATE_SUB(CURDATE(), INTERVAL 10 DAY))",
        """INSERT INTO bookings
           (id, member_id, session_id, lesson_package_id, status, booked_at, checked_in_at, closed_at)
           VALUES (40, 10, 30, 1, 'reserved', DATE_SUB(NOW(6), INTERVAL 3 DAY), NULL, NULL),
                  (41, 10, 31, 1, 'reserved', DATE_SUB(NOW(6), INTERVAL 3 DAY), NULL, NULL),
                  (42, 10, 32, 1, 'reserved', DATE_SUB(NOW(6), INTERVAL 3 DAY), NULL, NULL),
                  (43, 10, 33, 1, 'reserved', DATE_SUB(NOW(6), INTERVAL 3 DAY), NULL, NULL)""",
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
    return AttendanceLogic(
        sessionmaker(bind=engine, expire_on_commit=False),
        AttendanceService(AuthService(log_config=LogConfig())),
    )


def _booking_state(engine, booking_id):
    """返回预约行的状态、签到时刻与结束时刻。"""
    with engine.connect() as connection:
        return connection.execute(text(
            "SELECT status, checked_in_at, closed_at FROM bookings WHERE id = :id"
        ), {"id": booking_id}).one()


def _package_state(engine):
    """返回会员 10 的课包余额与占用。"""
    with engine.connect() as connection:
        return connection.execute(text(
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 1"
        )).one()


def _run_together(calls):
    start = Barrier(len(calls))

    def run(call):
        start.wait(timeout=10)
        return call()

    with ThreadPoolExecutor(max_workers=len(calls)) as workers:
        return [future.result(timeout=30) for future in [workers.submit(run, call) for call in calls]]


def test_check_in_persists_status_and_time(initialized_mysql_database, logic):
    engine = initialized_mysql_database
    first = logic.check_in(MEMBER, 40)
    assert first.status == "checked_in"
    assert first.checked_in_at is not None and first.checked_in_at.tzinfo is timezone.utc
    assert first.member_name == "Attwrite member"
    assert (first.session.occupied_count, first.session.available_count) == (1, 0)
    # 重复签到走幂等分支：两次调用之间隔着数据库往返，若覆盖写入，微秒位必然不同。
    repeated = logic.check_in(MEMBER, 40)
    assert repeated == first
    status, checked_in_at, closed_at = _booking_state(engine, 40)
    assert (status, closed_at) == ("checked_in", None)
    assert checked_in_at == first.checked_in_at.replace(tzinfo=None)
    assert tuple(_package_state(engine)) == (5, 4)
    with engine.connect() as connection:
        # 签到只改预约行，不生成门禁或消课记录。
        assert connection.scalar(text("SELECT COUNT(*) FROM gym_entries")) == 0
        assert connection.scalar(text("SELECT COUNT(*) FROM consumption_records")) == 0


def test_check_in_rejects_outside_window_and_keeps_rows(initialized_mysql_database, logic):
    engine = initialized_mysql_database
    # 42 的课次两小时后才开始，43 的课次已下课半小时，两者都在签到窗口外。
    for booking_id in (42, 43):
        with pytest.raises(InvalidState, match="普通签到仅在开课后、下课前办理"):
            logic.check_in(MEMBER, booking_id)
    with pytest.raises(InvalidState, match="开课前不能更正到场状态"):
        logic.correct_attendance(COACH, 42, True)
    for booking_id in (42, 43):
        assert tuple(_booking_state(engine, booking_id)) == ("reserved", None, None)
    assert tuple(_package_state(engine)) == (5, 4)


def test_correction_marks_present_and_absent_after_class(initialized_mysql_database, logic):
    engine = initialized_mysql_database
    added = logic.correct_attendance(COACH, 43, True)
    assert (added.status, added.closed_at) == ("checked_in", None)
    assert added.checked_in_at is not None and added.checked_in_at.tzinfo is timezone.utc
    # 重复更正返回当前预约，不改动已记录的签到时刻。
    assert logic.correct_attendance(ADMIN, 43, True) == added
    removed = logic.correct_attendance(COACH, 43, False)
    assert (removed.status, removed.checked_in_at, removed.closed_at) == ("reserved", None, None)
    assert logic.correct_attendance(ADMIN, 43, False) == removed
    assert tuple(_booking_state(engine, 43)) == ("reserved", None, None)
    # 到场更正保持课包余额不变。
    assert tuple(_package_state(engine)) == (5, 4)


def test_concurrent_check_in_writes_once(initialized_mysql_database, logic, monkeypatch):
    engine = initialized_mysql_database
    writes = []
    original = BookingRepository.set_state

    def counting_set_state(self, booking_id, **kwargs):
        writes.append(booking_id)
        return original(self, booking_id, **kwargs)

    monkeypatch.setattr(BookingRepository, "set_state", counting_set_state)
    # 会员本人与管理员并发签到同一预约；两个账号行不同，不会先在身份锁上排队。
    first, second = _run_together([
        lambda: logic.check_in(MEMBER, 41), lambda: logic.check_in(ADMIN, 41),
    ])
    assert first == second
    assert first.checked_in_at == second.checked_in_at
    assert writes == [41]
    status, checked_in_at, closed_at = _booking_state(engine, 41)
    assert (status, closed_at) == ("checked_in", None)
    assert checked_in_at == first.checked_in_at.replace(tzinfo=None)
    assert tuple(_package_state(engine)) == (5, 4)
