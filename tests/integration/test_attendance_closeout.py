"""ATT-02/03：在 MySQL v4 结构验证消课与缺席处理的持久化、锁顺序、并发、回滚与权限。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timezone
import re
from threading import Barrier

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from src.config import LogConfig
from src.db.booking_repo import BookingRepository
from src.db.lesson_package_repo import LessonPackageRepository
from src.errors import AuthenticationError, InvalidState, NotFoundError, PermissionDenied, StorageError
from src.logic.attendance_logic import AttendanceLogic
from src.models.contracts import Actor, ConsumptionView
from src.services.attendance_service import AttendanceService
from src.services.auth_service import AuthService


MEMBER = Actor(account_id=1, role="member", member_id=10, coach_id=None)
OTHER_MEMBER = Actor(account_id=2, role="member", member_id=11, coach_id=None)
DESK = Actor(account_id=3, role="receptionist", member_id=None, coach_id=None)
COACH = Actor(account_id=4, role="coach", member_id=None, coach_id=20)
OTHER_COACH = Actor(account_id=5, role="coach", member_id=None, coach_id=21)
ADMIN = Actor(account_id=6, role="admin", member_id=None, coach_id=None)
SETTLEMENT_TABLES = ("members", "course_sessions", "lesson_packages", "bookings", "consumption_records")


@pytest.fixture
def logic(initialized_mysql_database):
    """造数：会员 10 的课包 1 占用 3 节（预约 40、42 已签到，41 待签到），会员 11 的课包 2 对应教练 21 的预约 43。

    课次时间相对数据库当前时间生成，保证都已下课；会员 10 另有一张剩 7 次的入场次卡和一条预约 40 的入场记录。"""
    engine = initialized_mysql_database
    statements = [
        """INSERT INTO accounts (id, username, password_hash, role) VALUES
           (1, 'att_member1', 'unused', 'member'), (2, 'att_member2', 'unused', 'member'),
           (3, 'att_desk', 'unused', 'receptionist'),
           (4, 'att_coach1', 'unused', 'coach'), (5, 'att_coach2', 'unused', 'coach'),
           (6, 'att_admin', 'unused', 'admin')""",
        "INSERT INTO members (id, name) VALUES (10, 'Member 1'), (11, 'Member 2')",
        "INSERT INTO coaches (id, name) VALUES (20, 'Coach 1'), (21, 'Coach 2')",
        "INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by) "
        "VALUES (1, 10, NOW(6), 6), (2, 11, NOW(6), 6)",
        "INSERT INTO coach_account_links (account_id, coach_id, linked_at, linked_by) "
        "VALUES (4, 20, NOW(6), 6), (5, 21, NOW(6), 6)",
        "INSERT INTO courses (id, name, duration_minutes) VALUES (1, 'Private session', 60)",
        "INSERT INTO rooms (id, name) VALUES (1, 'Attendance room')",
        """INSERT INTO course_sessions
           (id, course_id, coach_id, room_id, course_name, kind, starts_at, ends_at, capacity, status)
           VALUES
           (30, 1, 20, 1, 'Private session', 'private',
            DATE_SUB(NOW(6), INTERVAL 26 HOUR), DATE_SUB(NOW(6), INTERVAL 25 HOUR), 1, 'scheduled'),
           (31, 1, 21, 1, 'Private session', 'private',
            DATE_SUB(NOW(6), INTERVAL 24 HOUR), DATE_SUB(NOW(6), INTERVAL 23 HOUR), 1, 'scheduled'),
           (32, 1, 20, 1, 'Private session', 'private',
            DATE_SUB(NOW(6), INTERVAL 22 HOUR), DATE_SUB(NOW(6), INTERVAL 21 HOUR), 1, 'scheduled'),
           (33, 1, 20, 1, 'Private session', 'private',
            DATE_SUB(NOW(6), INTERVAL 20 HOUR), DATE_SUB(NOW(6), INTERVAL 19 HOUR), 1, 'scheduled')""",
        "INSERT INTO lesson_package_products (id, name, price, lesson_credits) VALUES (1, 'Lessons', 100.00, 10)",
        "INSERT INTO gym_card_products (id, kind, name, price) VALUES (1, 'visit', 'Visits', 50.00)",
        "INSERT INTO visit_gym_card_products (product_id, kind, total_entries) VALUES (1, 'visit', 10)",
        """INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) VALUES
           (1, 10, 'lesson_package', 100.00, DATE_SUB(NOW(6), INTERVAL 3 DAY), 6),
           (2, 10, 'gym_card', 50.00, DATE_SUB(NOW(6), INTERVAL 3 DAY), 6),
           (3, 11, 'lesson_package', 100.00, DATE_SUB(NOW(6), INTERVAL 3 DAY), 6)""",
        """INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, quantity, unit_price, line_amount)
           VALUES (1, 1, 10, 'lesson_package', 'Lessons', 1, 100.00, 100.00),
                  (2, 2, 10, 'gym_card', 'Visits', 1, 50.00, 50.00),
                  (3, 3, 11, 'lesson_package', 'Lessons', 1, 100.00, 100.00)""",
        "INSERT INTO lesson_package_sale_items (sale_item_id, member_id, lesson_package_product_id) "
        "VALUES (1, 10, 1), (3, 11, 1)",
        "INSERT INTO gym_card_sale_items (sale_item_id, member_id, gym_card_product_id) VALUES (2, 10, 1)",
        """INSERT INTO lesson_packages
           (id, member_id, product_id, purchase_sale_item_id, name, total_lessons,
            remaining_lessons, reserved_lessons, valid_from)
           VALUES (1, 10, 1, 1, 'Lessons', 10, 6, 3, DATE_SUB(CURDATE(), INTERVAL 10 DAY)),
                  (2, 11, 1, 3, 'Lessons', 10, 5, 1, DATE_SUB(CURDATE(), INTERVAL 10 DAY))""",
        """INSERT INTO gym_cards (id, member_id, product_id, kind, purchase_sale_item_id, name)
           VALUES (1, 10, 1, 'visit', 2, 'Visits')""",
        "INSERT INTO visit_gym_cards (gym_card_id, member_id, kind, total_entries, remaining_entries) "
        "VALUES (1, 10, 'visit', 10, 7)",
        """INSERT INTO bookings
           (id, member_id, session_id, lesson_package_id, status, booked_at, checked_in_at, closed_at)
           VALUES (40, 10, 30, 1, 'checked_in', DATE_SUB(NOW(6), INTERVAL 3 DAY),
                   DATE_SUB(NOW(6), INTERVAL 26 HOUR), NULL),
                  (41, 10, 32, 1, 'reserved', DATE_SUB(NOW(6), INTERVAL 3 DAY), NULL, NULL),
                  (42, 10, 33, 1, 'checked_in', DATE_SUB(NOW(6), INTERVAL 3 DAY),
                   DATE_SUB(NOW(6), INTERVAL 20 HOUR), NULL),
                  (43, 11, 31, 2, 'reserved', DATE_SUB(NOW(6), INTERVAL 3 DAY), NULL, NULL)""",
        """INSERT INTO gym_entries
           (member_id, source_kind, visit_gym_card_id, booking_id, business_date, entered_at, operator_id)
           VALUES (10, 'booking', NULL, 40, DATE_SUB(CURDATE(), INTERVAL 2 DAY),
                   DATE_SUB(NOW(6), INTERVAL 26 HOUR), 4)""",
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
    return AttendanceLogic(
        sessionmaker(bind=engine, expire_on_commit=False), AttendanceService(AuthService(log_config=LogConfig())),
    )


def _state(engine, booking_id):
    """返回预约行、课包余额和消课记录数。"""
    with engine.connect() as connection:
        booking = connection.execute(text(
            "SELECT status, checked_in_at, closed_at FROM bookings WHERE id = :id"
        ), {"id": booking_id}).one()
        package = connection.execute(text(
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages "
            "WHERE id = (SELECT lesson_package_id FROM bookings WHERE id = :id)"
        ), {"id": booking_id}).one()
        consumptions = connection.execute(text(
            "SELECT booking_id, lesson_package_id, lessons_used, operator_id FROM consumption_records"
        )).all()
        return booking, package, consumptions


def _gym_state(engine):
    with engine.connect() as connection:
        return (
            connection.execute(text("SELECT id, status FROM gym_cards")).all(),
            connection.execute(text("SELECT gym_card_id, remaining_entries FROM visit_gym_cards")).all(),
            connection.execute(text(
                "SELECT booking_id, member_id, source_kind, business_date FROM gym_entries"
            )).all(),
        )


def _capture_locks(engine, locked):
    def capture(connection, cursor, statement, parameters, context, executemany):
        if "FOR UPDATE" in statement:
            match = re.search(r"FROM (members|course_sessions|lesson_packages|bookings|consumption_records)\b", statement)
            if match:
                locked.append(match.group(1))

    event.listen(engine, "before_cursor_execute", capture)
    return lambda: event.remove(engine, "before_cursor_execute", capture)


def _first_lock_order(locked):
    """返回各表第一次加锁的先后顺序。

    结算在锁定预约后回读课包时，会对本事务已持有的 lesson_packages 锁再发一次 FOR UPDATE；同一事务重复取已持有的锁
    不等待，也不改变锁顺序。因此锁顺序按各表首次出现的位置判断，而不是比对完整的语句序列。"""
    order = []
    for table in locked:
        if table not in order:
            order.append(table)
    return order


def test_complete_persists_consumption_and_locks_in_contract_order(initialized_mysql_database, logic):
    engine = initialized_mysql_database
    gym_before = _gym_state(engine)
    locked = []
    stop = _capture_locks(engine, locked)
    try:
        consumption = logic.complete(COACH, 40)
        first_pass = list(locked)
        repeated = logic.complete(ADMIN, 40)
    finally:
        stop()
    assert isinstance(consumption, ConsumptionView)
    assert (consumption.booking_id, consumption.lesson_package_id, consumption.lessons_used) == (40, 1, 1)
    assert consumption.operator_id == COACH.account_id
    assert consumption.completed_at.tzinfo is timezone.utc
    assert repeated == consumption
    assert _first_lock_order(first_pass) == ["members", "course_sessions", "lesson_packages", "bookings"]
    # 条件更新后的课包回读是锁定读：对已持有的课包锁再发一次 FOR UPDATE，出现在预约锁之后。
    assert first_pass[-1] == "lesson_packages"
    # 重复消课在锁定预约后，再以锁定读取得原消课记录；不回读课包。
    assert locked[len(first_pass):] == ["members", "course_sessions", "lesson_packages", "bookings", "consumption_records"]
    booking, package, consumptions = _state(engine, 40)
    assert (booking.status, booking.closed_at) == ("completed", consumption.completed_at.replace(tzinfo=None))
    assert booking.checked_in_at is not None
    assert tuple(package) == (5, 2)
    assert [tuple(row) for row in consumptions] == [(40, 1, 1, COACH.account_id)]
    assert _gym_state(engine) == gym_before


def test_no_show_releases_reservation_only(initialized_mysql_database, logic):
    engine = initialized_mysql_database
    gym_before = _gym_state(engine)
    locked = []
    stop = _capture_locks(engine, locked)
    try:
        view = logic.mark_no_show(COACH, 41)
        first_pass = list(locked)
        repeated = logic.mark_no_show(ADMIN, 41)
    finally:
        stop()
    assert (view.id, view.status, view.checked_in_at) == (41, "no_show", None)
    assert repeated == view
    assert _first_lock_order(first_pass) == ["members", "course_sessions", "lesson_packages", "bookings"]
    # 条件更新后的课包回读是锁定读，出现在预约锁之后；重复处理不回读课包。
    assert first_pass[-1] == "lesson_packages"
    assert locked[len(first_pass):] == ["members", "course_sessions", "lesson_packages", "bookings"]
    booking, package, consumptions = _state(engine, 41)
    assert (booking.status, booking.checked_in_at) == ("no_show", None)
    assert booking.closed_at == view.closed_at.replace(tzinfo=None)
    assert tuple(package) == (6, 2)
    assert consumptions == []
    assert _gym_state(engine) == gym_before


def _run_together(calls):
    start = Barrier(len(calls))

    def run(call):
        start.wait(timeout=10)
        return call()

    with ThreadPoolExecutor(max_workers=len(calls)) as workers:
        return [future.result(timeout=30) for future in [workers.submit(run, call) for call in calls]]


def test_concurrent_duplicate_complete_consumes_once(initialized_mysql_database, logic):
    engine = initialized_mysql_database
    first, second = _run_together([lambda: logic.complete(COACH, 40), lambda: logic.complete(ADMIN, 40)])
    assert first == second
    assert isinstance(first, ConsumptionView) and first.operator_id in {COACH.account_id, ADMIN.account_id}
    booking, package, consumptions = _state(engine, 40)
    assert (booking.status, tuple(package), len(consumptions)) == ("completed", (5, 2), 1)


def test_concurrent_no_show_releases_once(initialized_mysql_database, logic):
    engine = initialized_mysql_database
    first, second = _run_together([lambda: logic.mark_no_show(COACH, 41), lambda: logic.mark_no_show(ADMIN, 41)])
    assert first.status == second.status == "no_show"
    assert first == second
    booking, package, consumptions = _state(engine, 41)
    assert (booking.status, tuple(package), consumptions) == ("no_show", (6, 2), [])


def test_concurrent_completes_of_two_bookings_keep_both_deductions(initialized_mysql_database, logic):
    engine = initialized_mysql_database
    first, second = _run_together([lambda: logic.complete(COACH, 40), lambda: logic.complete(ADMIN, 42)])
    assert {first.booking_id, second.booking_id} == {40, 42}
    booking, package, consumptions = _state(engine, 40)
    assert tuple(package) == (4, 1)
    assert sorted(row[0] for row in consumptions) == [40, 42]
    assert _state(engine, 42)[0].status == "completed"


def test_settlement_ignores_package_expiry_and_status(initialized_mysql_database, logic):
    engine = initialized_mysql_database
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE lesson_packages SET valid_until = DATE_SUB(CURDATE(), INTERVAL 1 DAY), status = 'void' WHERE id = 1"
        ))
    assert logic.complete(COACH, 40).lesson_package_id == 1
    assert logic.mark_no_show(COACH, 41).status == "no_show"
    assert tuple(_state(engine, 41)[1]) == (5, 1)


@pytest.mark.parametrize("operation, booking_id, status", [
    ("complete", 40, "checked_in"), ("mark_no_show", 41, "reserved"),
])
def test_write_failure_rolls_back_settlement(initialized_mysql_database, logic, monkeypatch, operation, booking_id, status):
    engine = initialized_mysql_database
    original = BookingRepository.set_state

    def fail_after_update(self, *args, **kwargs):
        original(self, *args, **kwargs)
        raise OperationalError(None, None, RuntimeError("driver details"))

    monkeypatch.setattr(BookingRepository, "set_state", fail_after_update)
    with pytest.raises(StorageError) as error:
        getattr(logic, operation)(COACH, booking_id)
    assert "driver details" not in str(error.value)
    booking, package, consumptions = _state(engine, booking_id)
    assert (booking.status, booking.closed_at, tuple(package)) == (status, None, (6, 3))
    assert consumptions == []


def test_stray_consumption_row_is_reported_without_deducting(initialized_mysql_database, logic):
    """预约仍为已签到却已有消课记录：唯一约束 1062 回滚后换事务核实，仍无法取得原结果时抛 StorageError。"""
    engine = initialized_mysql_database
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO consumption_records (booking_id, lesson_package_id, lessons_used, completed_at, operator_id) "
            "VALUES (40, 1, 1, NOW(6), 6)"
        ))
    with pytest.raises(StorageError, match="并发消课"):
        logic.complete(COACH, 40)
    booking, package, consumptions = _state(engine, 40)
    assert (booking.status, tuple(package)) == ("checked_in", (6, 3))
    assert [tuple(row) for row in consumptions] == [(40, 1, 1, 6)]


def test_settlement_scope(initialized_mysql_database, logic):
    engine = initialized_mysql_database
    for actor in (MEMBER, OTHER_MEMBER, DESK):
        with pytest.raises(PermissionDenied):
            logic.complete(actor, 40)
        with pytest.raises(PermissionDenied):
            logic.mark_no_show(actor, 41)
    # 非本课教练看不到别人课次上的预约。
    with pytest.raises(NotFoundError, match="^预约不存在$"):
        logic.complete(OTHER_COACH, 40)
    with pytest.raises(NotFoundError, match="^预约不存在$"):
        logic.mark_no_show(OTHER_COACH, 41)
    with pytest.raises(NotFoundError, match="^预约不存在$"):
        logic.mark_no_show(COACH, 43)
    with pytest.raises(NotFoundError, match="^预约不存在$"):
        logic.complete(OTHER_COACH, 999)
    assert _state(engine, 40)[0].status == "checked_in"
    assert _state(engine, 41)[0].status == "reserved"
    assert _state(engine, 43)[0].status == "reserved"
    # 本课教练可以处理自己课次上的预约，管理员不受范围限制。
    assert logic.mark_no_show(OTHER_COACH, 43).status == "no_show"
    assert logic.complete(ADMIN, 40).booking_id == 40


def test_settled_bookings_reject_correction_and_check_in(initialized_mysql_database, logic):
    logic.complete(COACH, 40)
    logic.mark_no_show(COACH, 41)
    for present in (True, False):
        with pytest.raises(InvalidState):
            logic.correct_attendance(ADMIN, 40, present)
    with pytest.raises(InvalidState):
        logic.check_in(MEMBER, 40)
    with pytest.raises(InvalidState):
        logic.mark_no_show(ADMIN, 40)
    with pytest.raises(InvalidState):
        logic.correct_attendance(ADMIN, 41, True)
    with pytest.raises(InvalidState):
        logic.check_in(MEMBER, 41)
    with pytest.raises(InvalidState):
        logic.complete(ADMIN, 41)


def test_deactivated_account_blocks_settlement(initialized_mysql_database, logic):
    engine = initialized_mysql_database
    with engine.begin() as connection:
        connection.execute(text("UPDATE accounts SET is_active = 0 WHERE id = :id"), {"id": COACH.account_id})
    for call in (lambda: logic.complete(COACH, 40), lambda: logic.mark_no_show(COACH, 41)):
        with pytest.raises(AuthenticationError, match="当前登录身份已失效"):
            call()
    assert _state(engine, 40)[0].status == "checked_in"
    assert _state(engine, 41)[0].status == "reserved"


def test_package_locking_read_blocks_until_transaction_ends(initialized_mysql_database, logic):
    engine = initialized_mysql_database
    with Session(engine) as first, Session(engine) as second:
        second.execute(text("SET SESSION innodb_lock_wait_timeout = 1"))
        package = LessonPackageRepository(first).lock(1)
        assert (package.id, package.member_id) == (1, 10)
        with pytest.raises(OperationalError) as error:
            LessonPackageRepository(second).lock(1)
        assert error.value.orig.args[0] == 1205
        second.rollback()
        first.rollback()
        assert LessonPackageRepository(second).lock(1).id == 1


def test_package_repository_balance_methods_update_conditionally(initialized_mysql_database, logic):
    """12.5.8 的三个方法：锁定读返回整行；扣减与释放带条件，条件不满足时不改动任何行，并返回最新已提交的值。

    本事务先做普通读取建立 REPEATABLE READ 快照，再由另一事务改掉占用并提交；条件更新未命中时回读必须是锁定读，
    普通读取会沿用快照返回旧值。"""
    engine = initialized_mysql_database
    with Session(engine) as session, Session(engine) as other:
        repository = LessonPackageRepository(session)
        # 服务用普通读取定位课包编号；这里同样先普通读取，快照里课包占用为 3。
        assert session.execute(text("SELECT reserved_lessons FROM lesson_packages WHERE id = 1")).scalar() == 3
        other.execute(text("UPDATE lesson_packages SET reserved_lessons = 0 WHERE id = 1"))
        other.commit()

        assert repository.lock(999) is None
        locked = repository.lock(1)
        assert (locked.remaining_lessons, locked.reserved_lessons) == (6, 0)
        # 条件不满足：不改动任何行，返回的是最新已提交值 0，而不是快照里的 3。
        unchanged = repository.release_one(1)
        assert (unchanged.remaining_lessons, unchanged.reserved_lessons) == (6, 0)

        session.execute(text("UPDATE lesson_packages SET reserved_lessons = 1 WHERE id = 1"))
        consumed = repository.consume_reserved_one(1)
        assert (consumed.remaining_lessons, consumed.reserved_lessons) == (5, 0)
        session.execute(text("UPDATE lesson_packages SET remaining_lessons = 0 WHERE id = 1"))
        unchanged = repository.consume_reserved_one(1)
        assert (unchanged.remaining_lessons, unchanged.reserved_lessons) == (0, 0)

        session.rollback()
    with engine.connect() as connection:
        remaining, reserved = connection.execute(text(
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 1"
        )).one()
    # 另一事务的提交保留，本事务的改动全部回滚。
    assert (remaining, reserved) == (6, 0)
