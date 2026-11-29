"""ATT-02、ATT-03：消课与缺席处理的服务规则、持久化、事务与用例层日志。"""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import sessionmaker

from src.db.attendance_repo import ConsumptionRepository
from src.db.booking_repo import BookingRepository
from src.db.course_repo import SessionRepository
from src.db.lesson_package_repo import LessonPackageRepository
from src.db.member_repo import MemberRepository
from src.errors import InvalidInputError, InvalidState, NotFoundError, PermissionDenied, StorageError
from src.logic import attendance_logic
from src.logic.attendance_logic import AttendanceLogic
from src.models.contracts import Actor, ConsumptionView
from src.services import attendance_service
from src.services.attendance_service import AttendanceService
from src.ui.cli.app import invoke_action
from src.ui.cli.handlers.attendance import AttendanceHandler
from src.ui.cli.menus import attendance_menu


START = datetime(2026, 11, 8, 8, tzinfo=timezone.utc)
END = START + timedelta(hours=1)
START2 = START + timedelta(hours=2)
END2 = START2 + timedelta(hours=1)
MEMBER = Actor(account_id=1, role="member", member_id=1, coach_id=None)
COACH = Actor(account_id=2, role="coach", member_id=None, coach_id=1)
DESK = Actor(account_id=3, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
OTHER_COACH = Actor(account_id=5, role="coach", member_id=None, coach_id=2)


@pytest.fixture
def attendance(monkeypatch):
    """内存数据库中：会员 1 持有课包 1（剩 4 节、占用 2 节），预约 1、2 分别属于教练 1、2 的已结束课次。"""
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.connection.driver_connection.executescript("""
            CREATE TABLE members (
                id INTEGER PRIMARY KEY, name TEXT, phone TEXT, status TEXT,
                archived_at TEXT, created_at TEXT DEFAULT '2026-11-01', updated_at TEXT DEFAULT '2026-11-01'
            );
            CREATE TABLE courses (
                id INTEGER PRIMARY KEY, name TEXT, description TEXT, kind TEXT, duration_minutes INTEGER,
                is_active BOOLEAN, created_at TEXT DEFAULT '2026-11-01', updated_at TEXT DEFAULT '2026-11-01'
            );
            CREATE TABLE coaches (
                id INTEGER PRIMARY KEY, name TEXT, phone TEXT, is_active BOOLEAN,
                created_at TEXT DEFAULT '2026-11-01', updated_at TEXT DEFAULT '2026-11-01'
            );
            CREATE TABLE rooms (
                id INTEGER PRIMARY KEY, name TEXT, location TEXT, is_active BOOLEAN,
                created_at TEXT DEFAULT '2026-11-01', updated_at TEXT DEFAULT '2026-11-01'
            );
            CREATE TABLE course_sessions (
                id INTEGER PRIMARY KEY, course_id INTEGER, coach_id INTEGER, room_id INTEGER, course_name TEXT,
                kind TEXT, starts_at TEXT, ends_at TEXT, capacity INTEGER, status TEXT,
                created_at TEXT DEFAULT '2026-11-01', updated_at TEXT DEFAULT '2026-11-01'
            );
            CREATE TABLE lesson_packages (
                id INTEGER PRIMARY KEY, member_id INTEGER, product_id INTEGER, purchase_sale_item_id INTEGER,
                name TEXT, total_lessons INTEGER, remaining_lessons INTEGER, reserved_lessons INTEGER,
                available_lessons INTEGER, valid_from TEXT, valid_until TEXT, status TEXT,
                created_at TEXT DEFAULT '2026-11-01 00:00:00', updated_at TEXT DEFAULT '2026-11-01 00:00:00'
            );
            CREATE TABLE bookings (
                id INTEGER PRIMARY KEY, member_id INTEGER, session_id INTEGER, lesson_package_id INTEGER,
                status TEXT, booked_at TEXT, checked_in_at TEXT, closed_at TEXT,
                created_at TEXT DEFAULT '2026-11-01', updated_at TEXT DEFAULT '2026-11-01'
            );
            CREATE TABLE consumption_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT, booking_id INTEGER, lesson_package_id INTEGER,
                lessons_used INTEGER, completed_at TEXT, operator_id INTEGER
            );
            CREATE TABLE gym_cards (id INTEGER PRIMARY KEY, member_id INTEGER, kind TEXT, status TEXT);
            CREATE TABLE visit_gym_cards (gym_card_id INTEGER, member_id INTEGER, total_entries INTEGER, remaining_entries INTEGER);
            CREATE TABLE duration_gym_cards (gym_card_id INTEGER, member_id INTEGER, valid_from TEXT, valid_until TEXT);
            CREATE TABLE gym_entries (id INTEGER PRIMARY KEY, booking_id INTEGER, member_id INTEGER);
            INSERT INTO members (id, name, status) VALUES (1, '合成会员', 'active'), (2, '另一会员', 'active');
            INSERT INTO courses (id, name, kind, duration_minutes, is_active) VALUES (1, '私教', 'private', 60, 1);
            INSERT INTO coaches (id, name, is_active) VALUES (1, '合成教练', 1), (2, '另一教练', 1);
            INSERT INTO rooms (id, name, is_active) VALUES (1, '训练室', 1);
            INSERT INTO course_sessions (id, course_id, coach_id, room_id, course_name, kind,
                                         starts_at, ends_at, capacity, status)
                VALUES (1, 1, 1, 1, '私教', 'private', '2026-11-08 08:00:00', '2026-11-08 09:00:00', 1, 'scheduled'),
                       (2, 1, 2, 1, '私教', 'private', '2026-11-08 10:00:00', '2026-11-08 11:00:00', 1, 'scheduled');
            INSERT INTO lesson_packages (id, member_id, product_id, purchase_sale_item_id, name, total_lessons,
                                         remaining_lessons, reserved_lessons, available_lessons, valid_from, valid_until, status)
                VALUES (1, 1, 1, 1, '合成课包', 10, 4, 2, 2, '2026-11-01', NULL, 'active');
            INSERT INTO bookings (id, member_id, session_id, lesson_package_id, status, booked_at)
                VALUES (1, 1, 1, 1, 'reserved', '2026-11-07 08:00:00'),
                       (2, 1, 2, 1, 'reserved', '2026-11-07 08:00:00');
            INSERT INTO gym_cards VALUES (1, 1, 'visit', 'active'), (2, 1, 'duration', 'active');
            INSERT INTO visit_gym_cards VALUES (1, 1, 10, 7);
            INSERT INTO duration_gym_cards VALUES (2, 1, '2026-11-01', '2026-12-01');
            INSERT INTO gym_entries VALUES (1, 1, 1);
        """)
    sessions = sessionmaker(engine)
    auth = Mock()
    auth.verify_actor.side_effect = lambda session, actor: actor
    clock = Mock()
    clock.now.return_value = START
    monkeypatch.setattr(attendance_service, "datetime", clock)
    try:
        yield AttendanceLogic(sessions, AttendanceService(auth)), sessions, clock.now
    finally:
        engine.dispose()


def _balances(sessions, package_id=1):
    with sessions() as session:
        return session.execute(
            text("SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = :id"),
            {"id": package_id},
        ).one()


def _consumptions(sessions):
    with sessions() as session:
        return session.execute(text(
            "SELECT booking_id, lesson_package_id, lessons_used, completed_at, operator_id "
            "FROM consumption_records ORDER BY id"
        )).all()


def _gym_state(sessions):
    with sessions() as session:
        return (
            session.execute(text("SELECT * FROM gym_cards ORDER BY id")).all(),
            session.execute(text("SELECT * FROM visit_gym_cards")).all(),
            session.execute(text("SELECT * FROM duration_gym_cards")).all(),
            session.execute(text("SELECT * FROM gym_entries ORDER BY id")).all(),
        )


def _checked_in(attendance, booking_id=1, actor=MEMBER):
    logic, _, now = attendance
    now.return_value = START if booking_id == 1 else START2
    logic.check_in(actor, booking_id)
    now.return_value = END if booking_id == 1 else END2


def test_complete_deducts_one_lesson_and_records_consumption(attendance):
    logic, sessions, _ = attendance
    gym_before = _gym_state(sessions)
    _checked_in(attendance)
    consumption = logic.complete(COACH, 1)
    assert consumption == ConsumptionView(
        id=1, booking_id=1, lesson_package_id=1, lessons_used=1, completed_at=END, operator_id=2,
    )
    booking = BookingRepository(sessions()).get(1)
    assert (booking.status, booking.checked_in_at, booking.closed_at) == ("completed", START, END)
    assert _balances(sessions) == (3, 1)
    assert _consumptions(sessions) == [(1, 1, 1, "2026-11-08 09:00:00.000000", 2)]
    assert ConsumptionRepository(sessions()).get_by_booking(1) == consumption
    assert _gym_state(sessions) == gym_before
    # 消课后的预约不再占用名额。
    assert (booking.session.occupied_count, booking.session.available_count) == (0, 1)


def test_complete_requires_checked_in_booking_and_ended_session(attendance):
    logic, sessions, now = attendance
    now.return_value = END
    with pytest.raises(InvalidState, match="已签到"):
        logic.complete(COACH, 1)
    _checked_in(attendance)
    now.return_value = END - timedelta(microseconds=1)
    with pytest.raises(InvalidState, match="尚未结束"):
        logic.complete(COACH, 1)
    assert BookingRepository(sessions()).get(1).status == "checked_in"
    assert (_balances(sessions), _consumptions(sessions)) == ((4, 2), [])


def test_repeat_complete_returns_original_record_without_deducting_again(attendance):
    logic, sessions, _ = attendance
    _checked_in(attendance)
    first = logic.complete(COACH, 1)
    later = logic.complete(ADMIN, 1)
    assert later == first
    assert (later.operator_id, later.completed_at) == (COACH.account_id, END)
    assert (_balances(sessions), _consumptions(sessions)) == ((3, 1), [(1, 1, 1, "2026-11-08 09:00:00.000000", 2)])


@pytest.mark.parametrize("column, value", [("valid_until", "2026-11-08"), ("status", "void")])
def test_complete_settles_booking_even_when_package_expired_or_void(attendance, column, value):
    logic, sessions, _ = attendance
    _checked_in(attendance)
    with sessions.begin() as session:
        session.execute(text(f"UPDATE lesson_packages SET {column} = :value WHERE id = 1"), {"value": value})
    assert logic.complete(COACH, 1).lesson_package_id == 1
    assert (_balances(sessions), len(_consumptions(sessions))) == ((3, 1), 1)


@pytest.mark.parametrize("update", ["reserved_lessons = 0", "remaining_lessons = 0", "member_id = 2"])
def test_complete_rejects_package_inconsistent_with_booking(attendance, update):
    logic, sessions, _ = attendance
    _checked_in(attendance)
    with sessions.begin() as session:
        session.execute(text(f"UPDATE lesson_packages SET {update} WHERE id = 1"))
    with pytest.raises(InvalidState, match="课包"):
        logic.complete(COACH, 1)
    assert BookingRepository(sessions()).get(1).status == "checked_in"
    assert _consumptions(sessions) == []


@pytest.mark.parametrize("method", ["consume_reserved_one", "release_one"])
def test_settlement_rejects_package_left_unchanged_by_conditional_update(attendance, monkeypatch, method):
    """课包仓储的条件更新未命中时返回原值，服务对照锁定时的余额识别后抛 InvalidState，且不写任何记录。"""
    logic, sessions, now = attendance
    operation = "complete" if method == "consume_reserved_one" else "mark_no_show"
    if operation == "complete":
        _checked_in(attendance)
    else:
        now.return_value = END
    monkeypatch.setattr(
        LessonPackageRepository, method, lambda self, lesson_package_id: self._current(lesson_package_id),
    )
    recorder = Mock(return_value=True)
    monkeypatch.setattr(attendance_logic, "log_event", recorder)
    with pytest.raises(InvalidState, match="课包余额或占用"):
        getattr(logic, operation)(COACH, 1)
    expected = "checked_in" if operation == "complete" else "reserved"
    assert BookingRepository(sessions()).get(1).status == expected
    assert (_balances(sessions), _consumptions(sessions)) == ((4, 2), [])
    recorder.assert_not_called()


@pytest.mark.parametrize("operation", ["complete", "mark_no_show"])
def test_settlement_rejects_booking_whose_package_is_missing(attendance, operation):
    """课包锁定读返回 None 时，服务在检查预约状态前就抛 InvalidState。"""
    logic, sessions, now = attendance
    if operation == "complete":
        _checked_in(attendance)
    else:
        now.return_value = END
    expected = "checked_in" if operation == "complete" else "reserved"
    with sessions.begin() as session:
        session.execute(text("DELETE FROM lesson_packages WHERE id = 1"))
    with pytest.raises(InvalidState, match="课包不存在"):
        getattr(logic, operation)(COACH, 1)
    assert BookingRepository(sessions()).get(1).status == expected
    assert _consumptions(sessions) == []


@pytest.mark.parametrize("operation", ["complete", "mark_no_show"])
def test_settlement_generates_now_after_all_locking_reads(attendance, monkeypatch, operation):
    """守卫合同 13.4.4、13.4.5：结算时刻在会员、课次、课包、预约四把锁都取得之后才生成。"""
    logic, sessions, now = attendance
    if operation == "complete":
        _checked_in(attendance)
    else:
        now.return_value = END
    events = []

    def record(name, method):
        def wrapper(self, *args, **kwargs):
            events.append(name)
            return method(self, *args, **kwargs)
        return wrapper

    for repository, name in (
        (MemberRepository, "members"), (SessionRepository, "course_sessions"),
        (LessonPackageRepository, "lesson_packages"), (BookingRepository, "bookings"),
    ):
        monkeypatch.setattr(repository, "lock", record(name, repository.lock))

    def current_time(*args):
        events.append("now")
        return END

    now.side_effect = current_time
    getattr(logic, operation)(COACH, 1)
    assert events == ["members", "course_sessions", "lesson_packages", "bookings", "now"]
    assert _balances(sessions) == ((3, 1) if operation == "complete" else (4, 1))


def test_no_show_releases_reservation_only(attendance):
    logic, sessions, now = attendance
    now.return_value = END
    gym_before = _gym_state(sessions)
    view = logic.mark_no_show(ADMIN, 1)
    assert (view.id, view.status, view.checked_in_at, view.closed_at) == (1, "no_show", None, END)
    assert _balances(sessions) == (4, 1)
    assert _consumptions(sessions) == []
    assert (view.session.occupied_count, view.session.available_count) == (0, 1)
    assert _gym_state(sessions) == gym_before


def test_no_show_requires_reserved_booking_and_ended_session(attendance):
    logic, sessions, now = attendance
    now.return_value = END - timedelta(microseconds=1)
    with pytest.raises(InvalidState, match="尚未结束"):
        logic.mark_no_show(COACH, 1)
    _checked_in(attendance)
    with pytest.raises(InvalidState, match="已签到"):
        logic.mark_no_show(COACH, 1)
    assert BookingRepository(sessions()).get(1).status == "checked_in"
    assert _balances(sessions) == (4, 2)


def test_repeat_no_show_returns_current_view_without_releasing_again(attendance):
    logic, sessions, now = attendance
    now.return_value = END
    first = logic.mark_no_show(COACH, 1)
    assert logic.mark_no_show(ADMIN, 1) == first
    assert _balances(sessions) == (4, 1)


def test_repeat_no_show_reports_zero_seats_once_session_is_closed(attendance):
    """课次关闭后重试缺席处理仍返回当前预约，余量口径与 SessionRepository.get 一致：非 scheduled 课次为 0。"""
    logic, sessions, now = attendance
    now.return_value = END
    first = logic.mark_no_show(COACH, 1)
    assert (first.session.status, first.session.available_count) == ("scheduled", 1)
    with sessions.begin() as session:
        session.execute(text("UPDATE course_sessions SET status = 'completed' WHERE id = 1"))
    repeated = logic.mark_no_show(ADMIN, 1)
    assert repeated.status == "no_show"
    assert (repeated.session.status, repeated.session.occupied_count, repeated.session.available_count) == (
        "completed", 0, 0,
    )
    assert SessionRepository(sessions()).get(1).available_count == 0
    assert _balances(sessions) == (4, 1)


def test_settlement_scope_and_invalid_inputs(attendance):
    logic, _, now = attendance
    now.return_value = END2
    for actor in (MEMBER, DESK):
        with pytest.raises(PermissionDenied):
            logic.complete(actor, 1)
        with pytest.raises(PermissionDenied):
            logic.mark_no_show(actor, 1)
    for booking_id in (1, 999):
        with pytest.raises(NotFoundError, match="^预约不存在$"):
            logic.complete(OTHER_COACH, booking_id)
        with pytest.raises(NotFoundError, match="^预约不存在$"):
            logic.mark_no_show(OTHER_COACH, booking_id)
    for booking_id in (True, 0, "1"):
        with pytest.raises(InvalidInputError):
            logic.complete(COACH, booking_id)
        with pytest.raises(InvalidInputError):
            logic.mark_no_show(COACH, booking_id)
    # 预约 2 属于另一教练的课次：本课教练可以处理，原教练看不到。
    with pytest.raises(NotFoundError):
        logic.complete(COACH, 2)
    assert logic.mark_no_show(OTHER_COACH, 2).status == "no_show"


def test_settled_bookings_reject_correction_and_check_in(attendance):
    logic, _, now = attendance
    _checked_in(attendance)
    logic.complete(COACH, 1)
    now.return_value = END + timedelta(hours=1)
    for present in (True, False):
        with pytest.raises(InvalidState):
            logic.correct_attendance(ADMIN, 1, present)
    with pytest.raises(InvalidState):
        logic.check_in(MEMBER, 1)
    with pytest.raises(InvalidState):
        logic.mark_no_show(ADMIN, 1)
    now.return_value = END2
    logic.mark_no_show(OTHER_COACH, 2)
    now.return_value = END2 + timedelta(hours=1)
    with pytest.raises(InvalidState):
        logic.correct_attendance(ADMIN, 2, True)
    with pytest.raises(InvalidState):
        logic.check_in(MEMBER, 2)
    with pytest.raises(InvalidState):
        logic.complete(OTHER_COACH, 2)
    # 消课释放 1 节占用、缺席再释放 1 节，课包剩 3 节且无占用。
    assert _balances(attendance[1]) == (3, 0)


@pytest.mark.parametrize("operation", ["complete", "mark_no_show"])
def test_write_failure_rolls_back_settlement(attendance, monkeypatch, capsys, operation):
    logic, sessions, _ = attendance
    if operation == "complete":
        _checked_in(attendance)
    else:
        attendance[2].return_value = END
    original = BookingRepository.set_state

    def fail_after_update(self, *args, **kwargs):
        original(self, *args, **kwargs)
        raise OperationalError(None, None, RuntimeError("test failure"))

    monkeypatch.setattr(BookingRepository, "set_state", fail_after_update)
    recorder = Mock(return_value=True)
    monkeypatch.setattr(attendance_logic, "log_event", recorder)
    with pytest.raises(StorageError):
        getattr(logic, operation)(COACH, 1)
    expected = "checked_in" if operation == "complete" else "reserved"
    assert BookingRepository(sessions()).get(1).status == expected
    assert (_balances(sessions), _consumptions(sessions)) == ((4, 2), [])
    recorder.assert_not_called()
    assert capsys.readouterr().err == ""


def test_settlement_logs_success_once_per_actual_change(attendance, monkeypatch):
    logic, _, now = attendance
    recorder = Mock(return_value=True)
    monkeypatch.setattr(attendance_logic, "log_event", recorder)
    _checked_in(attendance)
    consumption = logic.complete(COACH, 1)
    logic.complete(ADMIN, 1)
    recorder.assert_called_once()
    event = recorder.call_args.kwargs
    assert (recorder.call_args.args[0], event["operation"], event["outcome"]) == (20, "attendance.complete", "success")
    assert (event["actor_id"], event["result_id"]) == (COACH.account_id, consumption.id)
    now.return_value = END2
    assert logic.mark_no_show(OTHER_COACH, 2).id == 2
    logic.mark_no_show(OTHER_COACH, 2)
    assert recorder.call_count == 2
    event = recorder.call_args.kwargs
    assert (event["operation"], event["actor_id"], event["result_id"]) == ("attendance.noshow", 5, 2)


@pytest.mark.parametrize("failure", ["returns_false", "raises"])
def test_settlement_survives_log_failure(attendance, monkeypatch, capsys, failure):
    logic, sessions, now = attendance
    now.return_value = END
    monkeypatch.setattr(attendance_logic, "log_event", Mock(
        return_value=False if failure == "returns_false" else True,
        side_effect=None if failure == "returns_false" else RuntimeError("boom"),
    ))
    view = logic.mark_no_show(COACH, 1)
    assert view.status == "no_show"
    assert BookingRepository(sessions()).get(1).status == "no_show"
    expected = "" if failure == "returns_false" else "操作日志记录失败（attendance.noshow，RuntimeError）\n"
    assert capsys.readouterr().err == expected


def _duplicate_key_error():
    return IntegrityError("INSERT INTO consumption_records", {}, Exception(1062, "Duplicate entry"))


def test_duplicate_key_conflict_rolls_back_and_verifies_in_new_transaction(attendance, monkeypatch):
    logic, sessions, _ = attendance
    _checked_in(attendance)
    original = ConsumptionRepository.create
    attempts = []

    def conflict_once(self, **kwargs):
        attempts.append(kwargs)
        if len(attempts) == 1:
            raise _duplicate_key_error()
        return original(self, **kwargs)

    monkeypatch.setattr(ConsumptionRepository, "create", conflict_once)
    recorder = Mock(return_value=True)
    monkeypatch.setattr(attendance_logic, "log_event", recorder)
    consumption = logic.complete(COACH, 1)
    assert len(attempts) == 2
    assert (_balances(sessions), _consumptions(sessions)) == ((3, 1), [(1, 1, 1, "2026-11-08 09:00:00.000000", 2)])
    assert ConsumptionRepository(sessions()).get_by_booking(1) == consumption
    recorder.assert_called_once()


def test_duplicate_key_conflict_twice_is_storage_error(attendance, monkeypatch):
    logic, sessions, _ = attendance
    _checked_in(attendance)
    def always_conflict(**kwargs):
        raise _duplicate_key_error()

    create = Mock(side_effect=always_conflict)
    monkeypatch.setattr(ConsumptionRepository, "create", create)
    with pytest.raises(StorageError, match="并发消课"):
        logic.complete(COACH, 1)
    assert create.call_count == 2
    assert (_balances(sessions), _consumptions(sessions)) == ((4, 2), [])
    assert BookingRepository(sessions()).get(1).status == "checked_in"


def test_other_integrity_error_is_storage_error_without_retry(attendance, monkeypatch):
    logic, sessions, _ = attendance
    _checked_in(attendance)
    create = Mock(side_effect=IntegrityError("INSERT", {}, Exception(3819, "Check constraint violated")))
    monkeypatch.setattr(ConsumptionRepository, "create", create)
    with pytest.raises(StorageError, match="保存消课失败"):
        logic.complete(COACH, 1)
    assert create.call_count == 1
    assert (_balances(sessions), _consumptions(sessions)) == ((4, 2), [])


def test_cli_settlement_uses_real_logic_and_displays_results(attendance, monkeypatch, capsys):
    logic, sessions, now = attendance
    handler = AttendanceHandler(logic, lambda: ADMIN, timezone_name="Asia/Shanghai")
    _checked_in(attendance)
    items = {item.key: item for item in attendance_menu(handler)}
    monkeypatch.setattr("builtins.input", Mock(side_effect=["1", "y"]))
    assert invoke_action(items["3"].action, operation=items["3"].operation).action == "continue"
    output = capsys.readouterr().out
    assert "扣除节数：1" in output and "私教课包编号：1" in output
    assert "结算时刻：2026-11-08 17:00:00 +0800" in output
    now.return_value = END2
    monkeypatch.setattr("builtins.input", Mock(side_effect=["2", "y"]))
    assert invoke_action(items["4"].action, operation=items["4"].operation).action == "continue"
    output = capsys.readouterr().out
    assert "状态：缺席" in output and "结算时刻：2026-11-08 19:00:00 +0800" in output
    with sessions() as session:
        assert [row[0] for row in session.execute(text("SELECT status FROM bookings ORDER BY id"))] == [
            "completed", "no_show",
        ]
    # 预约 1 消课、预约 2 缺席后，课包的 2 节占用全部释放。
    assert _balances(sessions) == (3, 0)
