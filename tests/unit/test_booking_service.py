"""BookingService、CourseService.cancel_session 与 WaitlistService 只读方法的单元测试。

行为用内存 SQLite 验证：预约资格、余额、撞期、候补互斥、幂等回放与取消边界
（入场占用、开课时刻、状态）；FOR UPDATE 的真实锁行为由 MySQL 集成用例覆盖。
当前时刻通过替换 booking_service.datetime 固定为 NOW，用例可按需拨动。
候补递补的预约入口 reserve_for_waitlist 与普通预约共用锁内判断，不做候补互斥
与请求编号幂等，开课边界取调用方传入的时刻。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from src.db.booking_repo import BookingRepository
from src.db.course_repo import SessionRepository
from src.db.gym_entry_repo import GymEntryRepository
from src.db.lesson_package_repo import LessonPackageRepository
from src.db.member_repo import MemberRepository
from src.db.operation_repo import OperationRepository
from src.errors import (
    CapacityExceeded,
    ConflictError,
    InsufficientLessonCredits,
    InvalidInputError,
    InvalidState,
    LessonPackageNotEligible,
    NotFoundError,
    PermissionDenied,
    ScheduleConflict,
    StorageError,
)
from src.models.contracts import Actor, BookingInput, BookingQuery, DateWindow, PageRequest
from src.services import booking_service as booking_service_module
from src.services.booking_service import BookingService, _booking_payload_hash
from src.services.course_service import CourseService, _cancel_session_payload_hash
from src.services.waitlist_service import WaitlistService

NOW = datetime(2026, 11, 7, 8, tzinfo=timezone.utc)
RID = "9f8b7c6a-5d4e-4f3a-2b1c-0d9e8f7a6b5c"
RID_OTHER = "0a1b2c3d-4e5f-4a6b-8c9d-0e1f2a3b4c5d"

MEMBER = Actor(account_id=11, role="member", member_id=1, coach_id=None)
MEMBER2 = Actor(account_id=12, role="member", member_id=2, coach_id=None)
NO_PROFILE = Actor(account_id=11, role="member", member_id=None, coach_id=None)
# 管理员给账号 11 更换关联档案后的身份：账号不变、仍是原操作者，关联的会员档案换成了 2。
MEMBER_RELINKED = Actor(account_id=11, role="member", member_id=2, coach_id=None)
COACH1 = Actor(account_id=13, role="coach", member_id=None, coach_id=1)
COACH2 = Actor(account_id=14, role="coach", member_id=None, coach_id=2)
DESK = Actor(account_id=15, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=16, role="admin", member_id=None, coach_id=None)

_DDL = """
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
        created_at TEXT DEFAULT '2026-11-01', updated_at TEXT DEFAULT '2026-11-01'
    );
    CREATE TABLE bookings (
        id INTEGER PRIMARY KEY, member_id INTEGER, session_id INTEGER, lesson_package_id INTEGER,
        status TEXT, booked_at TEXT, checked_in_at TEXT, closed_at TEXT,
        created_at TEXT DEFAULT '2026-11-01', updated_at TEXT DEFAULT '2026-11-01'
    );
    CREATE TABLE operation_records (
        id INTEGER PRIMARY KEY, request_id TEXT UNIQUE, actor_id INTEGER, operation TEXT,
        payload_hash TEXT, result_id INTEGER, created_at TEXT DEFAULT '2026-11-01'
    );
    CREATE TABLE duration_gym_cards (
        gym_card_id INTEGER PRIMARY KEY, member_id INTEGER, kind TEXT, valid_days INTEGER,
        start_policy TEXT, valid_from TEXT, valid_until TEXT
    );
    CREATE TABLE visit_gym_cards (
        gym_card_id INTEGER PRIMARY KEY, member_id INTEGER, kind TEXT,
        total_entries INTEGER, remaining_entries INTEGER
    );
    CREATE TABLE gym_entries (
        id INTEGER PRIMARY KEY, member_id INTEGER, source_kind TEXT, duration_gym_card_id INTEGER,
        visit_gym_card_id INTEGER, booking_id INTEGER, business_date TEXT,
        entered_at TEXT, operator_id INTEGER
    );
    CREATE TABLE waitlist_entries (
        id INTEGER PRIMARY KEY, member_id INTEGER, session_id INTEGER,
        lesson_package_id INTEGER, status TEXT, booking_id INTEGER,
        joined_at TEXT, closed_at TEXT
    );
    INSERT INTO members (id, name, status) VALUES
        (1, '合成会员', 'active'), (2, '另一会员', 'active'), (3, '归档会员', 'archived');
    INSERT INTO courses (id, name, kind, duration_minutes, is_active) VALUES (1, '私教', 'private', 60, 1);
    INSERT INTO coaches (id, name, is_active) VALUES (1, '合成教练', 1), (2, '另一教练', 1);
    INSERT INTO rooms (id, name, is_active) VALUES (1, '训练室', 1);
    INSERT INTO course_sessions (id, course_id, coach_id, room_id, course_name, kind,
                                 starts_at, ends_at, capacity, status)
        VALUES (1, 1, 1, 1, '私教', 'private', '2026-11-08 08:00:00', '2026-11-08 09:00:00', 1, 'scheduled'),
               (2, 1, 2, 1, '私教', 'private', '2026-11-08 08:00:00', '2026-11-08 09:00:00', 5, 'scheduled'),
               (3, 1, 1, 1, '私教', 'private', '2026-11-08 09:00:00', '2026-11-08 10:00:00', 5, 'scheduled'),
               (4, 1, 1, 1, '私教', 'private', '2026-11-01 08:00:00', '2026-11-01 09:00:00', 5, 'scheduled'),
               (5, 1, 1, 1, '私教', 'private', '2026-11-08 10:00:00', '2026-11-08 11:00:00', 5, 'completed'),
               (6, 1, 1, 1, '私教', 'private', '2026-11-10 08:00:00', '2026-11-10 09:00:00', 5, 'scheduled');
"""


class _Clock:
    """替换 booking_service.datetime 的固定时钟；now 固定返回 now_value。"""

    def __init__(self, start: datetime) -> None:
        self.now_value = start

    def now(self, tz=None) -> datetime:
        return self.now_value


@pytest.fixture
def booking_env(monkeypatch):
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def bind_dates(connection, cursor, statement, parameters, context, executemany):
        """显式绑定日期并剥离锁定子句，让 text() 内的锁定读能在 SQLite 上执行。

        SQLite 方言不为 Core select 输出 FOR UPDATE（方言声明不支持锁定读），
        但 text() 里的字面 FOR UPDATE 会原样下发而语法报错；这里剥离该子句，
        语句退化为普通读以验证行组装与过滤逻辑，真实锁定行为由 MySQL 集成用例覆盖。
        """
        statement = statement.replace("FOR UPDATE", "")

        def adapt(value):
            if isinstance(value, datetime):
                return value.isoformat(sep=" ")
            return value

        if executemany:
            parameters = [tuple(adapt(value) for value in row) for row in parameters]
        else:
            parameters = tuple(adapt(value) for value in parameters)
        return statement, parameters

    with engine.begin() as connection:
        connection.connection.driver_connection.executescript(_DDL)
    clock = _Clock(NOW)
    monkeypatch.setattr(booking_service_module, "datetime", clock)
    auth = MagicMock()
    auth.verify_actor.side_effect = lambda session, actor: actor
    env = SimpleNamespace(
        engine=engine,
        clock=clock,
        service=BookingService(auth, timezone_name="Asia/Shanghai"),
        course=CourseService(auth),
        waitlist=WaitlistService(auth, timezone_name="Asia/Shanghai"),
    )
    yield env
    engine.dispose()


def _insert(env, sql, **params):
    with Session(env.engine) as session, session.begin():
        session.execute(text(sql), params)


def _count(env, table) -> int:
    with Session(env.engine) as session:
        return session.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()


def _row(env, sql, **params):
    with Session(env.engine) as session:
        return session.execute(text(sql), params).mappings().one()


def _add_booking(
    env, booking_id, member_id=1, session_id=1, package_id=16,
    status="reserved", checked_in_at=None, closed_at=None,
):
    _insert(
        env,
        "INSERT INTO bookings (id, member_id, session_id, lesson_package_id, status,"
        " booked_at, checked_in_at, closed_at)"
        " VALUES (:id, :m, :s, :p, :st, '2026-11-06 09:00:00', :ci, :cl)",
        id=booking_id, m=member_id, s=session_id, p=package_id, st=status,
        ci=checked_in_at, cl=closed_at,
    )


def _add_package(
    env, package_id, member_id=1, remaining=5, reserved=0,
    status="active", valid_from="2026-01-01", valid_until=None,
):
    _insert(
        env,
        "INSERT INTO lesson_packages (id, member_id, product_id, purchase_sale_item_id, name,"
        " total_lessons, remaining_lessons, reserved_lessons, available_lessons,"
        " valid_from, valid_until, status)"
        " VALUES (:id, :m, 1, 1, '合成课包', 10, :r, :rs, :r - :rs, :vf, :vu, :st)",
        id=package_id, m=member_id, r=remaining, rs=reserved, vf=valid_from, vu=valid_until, st=status,
    )


def _add_operation(env, request_id, actor_id=11, operation="book", payload_hash="h", result_id=1):
    _insert(
        env,
        "INSERT INTO operation_records (request_id, actor_id, operation, payload_hash, result_id)"
        " VALUES (:rid, :actor, :op, :ph, :res)",
        rid=request_id, actor=actor_id, op=operation, ph=payload_hash, res=result_id,
    )


def _add_waitlist(env, member_id=1, session_id=1, joined_at="2026-11-06 08:00:00", entry_id=1):
    _insert(
        env,
        "INSERT INTO waitlist_entries (id, member_id, session_id, lesson_package_id, status,"
        " booking_id, joined_at, closed_at)"
        " VALUES (:id, :m, :s, 16, 'waiting', NULL, :j, NULL)",
        id=entry_id, m=member_id, s=session_id, j=joined_at,
    )


def _add_entry_for_booking(env, booking_id):
    _insert(
        env,
        "INSERT INTO gym_entries (id, member_id, source_kind, duration_gym_card_id,"
        " visit_gym_card_id, booking_id, business_date, entered_at, operator_id)"
        " VALUES (1, 1, 'booking', NULL, NULL, :b, '2026-11-08', '2026-11-08 08:10:00', 15)",
        b=booking_id,
    )


def _book_data(member_id=1, session_id=1, package_id=16) -> BookingInput:
    return BookingInput(member_id=member_id, session_id=session_id, lesson_package_id=package_id)


def _book_payload_hash(member_id=1, session_id=1, package_id=16) -> str:
    return _booking_payload_hash(
        {"member_id": member_id, "session_id": session_id, "lesson_package_id": package_id},
    )


# ===== 创建预约 =====


class TestBookAuthorization:
    def test_book_rejects_coach_role(self, booking_env):
        with pytest.raises(PermissionDenied, match="教练不能代会员预约"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, COACH1, _book_data(), RID)
        assert _count(booking_env, "bookings") == 0

    def test_book_member_without_profile_denied(self, booking_env):
        with pytest.raises(PermissionDenied, match="只能为本人预约"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, NO_PROFILE, _book_data(), RID)

    def test_book_member_cannot_book_for_other(self, booking_env):
        with pytest.raises(PermissionDenied, match="只能为本人预约"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, MEMBER, _book_data(member_id=2), RID)

    def test_book_rejects_non_booking_input(self, booking_env):
        with pytest.raises(InvalidInputError, match="预约资料格式不合法"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, "not-input", RID)

    @pytest.mark.parametrize("field", ["member_id", "session_id", "lesson_package_id"])
    def test_book_rejects_non_positive_ids(self, booking_env, field):
        data = _book_data()
        object.__setattr__(data, field, 0)
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, data, RID)


class TestBookReplay:
    def test_book_replays_existing_request_without_new_rows(self, booking_env):
        _add_booking(booking_env, 42, member_id=1, session_id=1, package_id=16)
        _add_operation(
            booking_env, RID, actor_id=15, operation="book",
            payload_hash=_book_payload_hash(), result_id=42,
        )
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.service.book(session, DESK, _book_data(), RID)
        assert view.id == 42
        assert _count(booking_env, "bookings") == 1
        assert _count(booking_env, "operation_records") == 1

    def test_book_replay_rejects_conflicting_payload(self, booking_env):
        _add_operation(
            booking_env, RID, actor_id=15, operation="book",
            payload_hash=_book_payload_hash(session_id=2), result_id=42,
        )
        with pytest.raises(ConflictError, match="该请求编号已用于其他内容"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(), RID)

    def test_book_replay_rejects_other_operation(self, booking_env):
        _add_operation(booking_env, RID, actor_id=15, operation="cancel_booking", result_id=42)
        with pytest.raises(ConflictError, match="该请求编号已用于其他内容"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(), RID)


class TestBookGuards:
    def test_book_missing_member(self, booking_env):
        with pytest.raises(NotFoundError, match="会员档案不存在"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(member_id=99), RID)

    def test_book_missing_session(self, booking_env):
        with pytest.raises(NotFoundError, match="课次不存在"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(session_id=99), RID)

    def test_book_missing_package(self, booking_env):
        with pytest.raises(NotFoundError, match="私教课包不存在"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(package_id=99), RID)

    def test_book_archived_member_denied(self, booking_env):
        _add_package(booking_env, 20, member_id=3)
        with pytest.raises(InvalidState, match="会员已归档"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(member_id=3, package_id=20), RID)

    def test_book_non_scheduled_session_denied(self, booking_env):
        _add_package(booking_env, 16)
        with pytest.raises(InvalidState, match="课次不在可预约状态"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(session_id=5), RID)

    def test_book_package_of_other_member_hidden(self, booking_env):
        _add_package(booking_env, 12, member_id=2)
        with pytest.raises(NotFoundError, match="私教课包不存在"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(package_id=12), RID)

    def test_book_void_package_denied(self, booking_env):
        _add_package(booking_env, 13, status="void")
        with pytest.raises(LessonPackageNotEligible, match="课包已作废"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(package_id=13), RID)

    def test_book_after_session_starts_denied(self, booking_env):
        _add_package(booking_env, 16)
        booking_env.clock.now_value = datetime(2026, 11, 8, 8, 30, tzinfo=timezone.utc)
        with pytest.raises(InvalidState, match="已到开课时间"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(), RID)

    def test_book_package_not_valid_on_session_date(self, booking_env):
        _add_package(booking_env, 14, valid_from="2026-11-09", valid_until=None)
        with pytest.raises(LessonPackageNotEligible, match="上课日期不适用"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(package_id=14), RID)

    def test_book_package_valid_until_is_exclusive(self, booking_env):
        # valid_until 等于课次日期时半开区间不含当天，不能预约。
        _add_package(booking_env, 15, valid_from="2026-01-01", valid_until="2026-11-08")
        with pytest.raises(LessonPackageNotEligible, match="上课日期不适用"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(package_id=15), RID)

    def test_book_future_package_valid_on_later_session(self, booking_env):
        _add_package(booking_env, 14, valid_from="2026-11-09", valid_until=None)
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.service.book(
                session, DESK, _book_data(session_id=6, package_id=14), RID,
            )
        assert view.status == "reserved"
        row = _row(
            booking_env,
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 14",
        )
        assert (row["remaining_lessons"], row["reserved_lessons"]) == (5, 1)


class TestBookConflicts:
    def test_book_duplicate_rejected_for_any_existing_status(self, booking_env):
        _add_package(booking_env, 16)
        _add_booking(booking_env, 1, member_id=1, session_id=1, status="cancelled",
                     closed_at="2026-11-06 12:00:00")
        with pytest.raises(ConflictError, match="已有预约记录"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(), RID)

    def test_book_full_session_denied(self, booking_env):
        _add_package(booking_env, 16)
        _add_booking(booking_env, 1, member_id=2, session_id=1, package_id=16,
                     status="checked_in", checked_in_at="2026-11-08 08:05:00")
        with pytest.raises(CapacityExceeded, match="该课次已满"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(), RID)

    def test_book_overlapping_session_conflicts(self, booking_env):
        _add_package(booking_env, 16)
        # 同一会员在同时段（课次 2）已有预约：撞期扫描锁定的窗口半开比较。
        _add_booking(booking_env, 1, member_id=1, session_id=2)
        with pytest.raises(ScheduleConflict, match="已有其他预约"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(), RID)

    def test_book_adjacent_session_does_not_conflict(self, booking_env):
        _add_package(booking_env, 16)
        # 相邻课次（09:00 开始）与 08:00-09:00 的窗口不重叠，预约成功。
        _add_booking(booking_env, 1, member_id=1, session_id=3)
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.service.book(session, DESK, _book_data(), RID)
        assert view.status == "reserved"

    def test_book_waitlisted_member_rejected(self, booking_env):
        _add_package(booking_env, 16)
        _add_waitlist(booking_env, member_id=1, session_id=1)
        with pytest.raises(ConflictError, match="请先退出候补"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(), RID)

    def test_book_insufficient_available_lessons(self, booking_env):
        _add_package(booking_env, 11, remaining=1, reserved=1)
        with pytest.raises(InsufficientLessonCredits, match="可用课节不足"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(package_id=11), RID)

    def test_book_reserve_one_condition_miss_detected(self, booking_env, monkeypatch):
        _add_package(booking_env, 16)
        # 条件更新未命中时仓储按合同返回课包当前记录；服务对照锁定值发现占用未加一。
        monkeypatch.setattr(
            LessonPackageRepository, "reserve_one",
            lambda self, package_id: LessonPackageRepository._current(self, package_id),
        )
        with pytest.raises(InsufficientLessonCredits, match="可用课节不足"):
            with Session(booking_env.engine) as session, session.begin():
                booking_env.service.book(session, DESK, _book_data(), RID)
        assert _count(booking_env, "bookings") == 0


class TestBookHappyPath:
    def test_book_creates_booking_package_occupancy_and_operation(self, booking_env):
        _add_package(booking_env, 16)
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.service.book(session, DESK, _book_data(), RID)
        assert view.id is not None
        assert view.member_id == 1
        assert view.session.id == 1
        assert view.status == "reserved"
        assert view.booked_at == NOW
        row = _row(
            booking_env,
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 16",
        )
        assert (row["remaining_lessons"], row["reserved_lessons"]) == (5, 1)
        record = _row(
            booking_env,
            "SELECT request_id, actor_id, operation, payload_hash, result_id"
            " FROM operation_records",
        )
        assert record["request_id"] == RID
        assert record["actor_id"] == 15
        assert record["operation"] == "book"
        assert record["payload_hash"] == _book_payload_hash()
        assert record["result_id"] == view.id

    def test_book_failure_leaves_no_rows(self, booking_env):
        _add_package(booking_env, 16)
        _add_booking(booking_env, 1, member_id=2, session_id=1, package_id=16,
                     status="checked_in", checked_in_at="2026-11-08 08:05:00")
        with pytest.raises(CapacityExceeded):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, DESK, _book_data(), RID)
        assert _count(booking_env, "bookings") == 1
        assert _count(booking_env, "operation_records") == 0
        row = _row(
            booking_env,
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 16",
        )
        assert (row["remaining_lessons"], row["reserved_lessons"]) == (5, 0)


# ===== 取消预约 =====


class TestCancelBooking:
    def test_cancel_releases_occupancy_and_closes_booking(self, booking_env):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16)
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.service.cancel(session, MEMBER, 1, RID)
        assert view.id == 1
        assert view.status == "cancelled"
        assert view.closed_at == NOW
        row = _row(
            booking_env,
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 16",
        )
        assert (row["remaining_lessons"], row["reserved_lessons"]) == (5, 0)
        record = _row(booking_env, "SELECT actor_id, operation, result_id FROM operation_records")
        assert record["actor_id"] == 11
        assert record["operation"] == "cancel_booking"
        assert record["result_id"] == 1

    def test_cancel_receptionist_can_act_for_member(self, booking_env):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16)
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.service.cancel(session, DESK, 1, RID)
        assert view.status == "cancelled"

    def test_cancel_replays_existing_request_without_release(self, booking_env):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16,
                     status="cancelled", closed_at="2026-11-06 12:00:00")
        _add_operation(
            booking_env, RID, actor_id=11, operation="cancel_booking",
            payload_hash=_booking_payload_hash({"booking_id": 1}), result_id=1,
        )
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.service.cancel(session, MEMBER, 1, RID)
        assert view.status == "cancelled"
        assert view.closed_at == datetime(2026, 11, 6, 12, tzinfo=timezone.utc)
        row = _row(
            booking_env,
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 16",
        )
        assert (row["remaining_lessons"], row["reserved_lessons"]) == (5, 1)
        assert _count(booking_env, "operation_records") == 1

    def test_cancel_replay_hides_result_from_relinked_owner(self, booking_env):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16,
                     status="cancelled", closed_at="2026-11-06 12:00:00")
        _add_operation(
            booking_env, RID, actor_id=11, operation="cancel_booking",
            payload_hash=_booking_payload_hash({"booking_id": 1}), result_id=1,
        )
        with pytest.raises(NotFoundError, match="预约不存在"):
            with Session(booking_env.engine) as session, session.begin():
                booking_env.service.cancel(session, MEMBER_RELINKED, 1, RID)
        assert _count(booking_env, "operation_records") == 1
        row = _row(
            booking_env,
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 16",
        )
        assert (row["remaining_lessons"], row["reserved_lessons"]) == (5, 1)

    def test_cancel_request_id_used_by_other_content(self, booking_env):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16)
        _add_operation(
            booking_env, RID, actor_id=11, operation="book",
            payload_hash=_book_payload_hash(), result_id=1,
        )
        with pytest.raises(ConflictError, match="该请求编号已用于其他内容"):
            with Session(booking_env.engine) as session:
                booking_env.service.cancel(session, MEMBER, 1, RID)

    def test_cancel_release_one_condition_miss_detected(self, booking_env, monkeypatch):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16)
        # 条件更新未命中时仓储按合同返回课包当前记录；服务对照锁定值发现占用未减一。
        monkeypatch.setattr(
            LessonPackageRepository, "release_one",
            lambda self, package_id: LessonPackageRepository._current(self, package_id),
        )
        with pytest.raises(InvalidState, match="课包余额或占用与预约不一致"):
            with Session(booking_env.engine) as session, session.begin():
                booking_env.service.cancel(session, MEMBER, 1, RID)
        assert _row(booking_env, "SELECT status FROM bookings WHERE id = 1")["status"] == "reserved"
        assert _count(booking_env, "operation_records") == 0

    def test_cancel_after_session_starts_denied(self, booking_env):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16)
        booking_env.clock.now_value = datetime(2026, 11, 8, 9, tzinfo=timezone.utc)
        with pytest.raises(InvalidState, match="已到开课时间"):
            with Session(booking_env.engine) as session:
                booking_env.service.cancel(session, MEMBER, 1, RID)

    def test_cancel_checked_in_booking_denied(self, booking_env):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16,
                     status="checked_in", checked_in_at="2026-11-08 08:05:00")
        with pytest.raises(InvalidState, match="未开始且未签到"):
            with Session(booking_env.engine) as session:
                booking_env.service.cancel(session, MEMBER, 1, RID)

    def test_cancel_booking_used_for_entry_denied(self, booking_env):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16)
        _add_entry_for_booking(booking_env, 1)
        with pytest.raises(InvalidState, match="已用于入场"):
            with Session(booking_env.engine) as session:
                booking_env.service.cancel(session, MEMBER, 1, RID)

    def test_cancel_other_member_booking_hidden(self, booking_env):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=2, session_id=1, package_id=16)
        with pytest.raises(NotFoundError, match="预约不存在"):
            with Session(booking_env.engine) as session:
                booking_env.service.cancel(session, MEMBER, 1, RID)

    def test_cancel_coach_role_always_denied(self, booking_env):
        # 合同 13.3.3 的取消权限只列会员本人、前台与管理员：本课教练同样按越权处理。
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16)
        with pytest.raises(NotFoundError, match="预约不存在"):
            with Session(booking_env.engine) as session:
                booking_env.service.cancel(session, COACH1, 1, RID)

    def test_cancel_missing_booking(self, booking_env):
        with pytest.raises(NotFoundError, match="预约不存在"):
            with Session(booking_env.engine) as session:
                booking_env.service.cancel(session, MEMBER, 99, RID)

    def test_cancel_rejects_non_positive_booking_id(self, booking_env):
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(booking_env.engine) as session:
                booking_env.service.cancel(session, MEMBER, 0, RID)


# ===== 请求编号复核的调用顺序（合同 12.4.2 锁序） =====


def _record_calls(monkeypatch, calls, name, cls, method):
    """把 cls.method 包装成先向 calls 记录 name 再调用原实现的替身。"""
    original = getattr(cls, method)

    def wrapper(self_repo, *args, **kwargs):
        calls.append(name)
        return original(self_repo, *args, **kwargs)

    monkeypatch.setattr(cls, method, wrapper)


def _last_index(calls, name):
    """name 在 calls 中最后一次出现的位置：同一检查将来若被调用多次，
    只有最后一次出现的位置仍受「排在复核之前」约束。"""
    return len(calls) - 1 - calls[::-1].index(name)


class TestRequestRecheckOrder:
    """钉住合同 12.4.2 的锁序：operation_records 的锁定读必须排在全部业务检查
    之后、写入之前，未命中时留下的间隙锁不得挡在并发事务取业务锁之前。"""

    def test_book_recheck_after_all_business_checks_and_before_write(self, booking_env, monkeypatch):
        calls: list[str] = []
        for name, cls, method in (
            ("member_lock", MemberRepository, "lock"),
            ("session_lock", SessionRepository, "lock"),
            ("package_lock", LessonPackageRepository, "lock"),
            ("find_for_member_session", BookingRepository, "find_for_member_session"),
            ("count_occupied", BookingRepository, "count_occupied"),
            ("has_member_conflict", BookingRepository, "has_member_conflict"),
            ("waitlist_check", WaitlistService, "has_waiting_for_member_session"),
            ("reserve_one", LessonPackageRepository, "reserve_one"),
            ("recheck", OperationRepository, "get_by_request_for_update"),
        ):
            _record_calls(monkeypatch, calls, name, cls, method)
        _add_package(booking_env, 16)
        with Session(booking_env.engine) as session, session.begin():
            booking_env.service.book(session, DESK, _book_data(), RID)
        assert calls.count("recheck") == 1
        assert calls.index("recheck") > max(
            _last_index(calls, n) for n in (
                "member_lock", "session_lock", "package_lock",
                "find_for_member_session", "count_occupied", "has_member_conflict", "waitlist_check",
            )
        )
        assert calls.index("reserve_one") > calls.index("recheck")

    def test_cancel_recheck_after_all_business_checks_and_before_write(self, booking_env, monkeypatch):
        calls: list[str] = []
        for name, cls, method in (
            ("member_lock", MemberRepository, "lock"),
            ("session_lock", SessionRepository, "lock"),
            ("package_lock", LessonPackageRepository, "lock"),
            ("booking_lock", BookingRepository, "lock"),
            ("entry_check", GymEntryRepository, "lock_by_booking"),
            ("release_one", LessonPackageRepository, "release_one"),
            ("recheck", OperationRepository, "get_by_request_for_update"),
        ):
            _record_calls(monkeypatch, calls, name, cls, method)
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16)
        with Session(booking_env.engine) as session, session.begin():
            booking_env.service.cancel(session, MEMBER, 1, RID)
        assert calls.count("recheck") == 1
        assert calls.index("recheck") > max(
            _last_index(calls, n) for n in (
                "member_lock", "session_lock", "package_lock", "booking_lock", "entry_check",
            )
        )
        assert calls.index("release_one") > calls.index("recheck")


# ===== 预约详情与核实 =====


class TestGetBooking:
    def test_get_booking_visible_to_owner_current_coach_and_staff(self, booking_env):
        _add_booking(booking_env, 1, member_id=1, session_id=1)
        for actor in (MEMBER, COACH1, DESK, ADMIN):
            with Session(booking_env.engine) as session:
                view = booking_env.service.get_booking(session, actor, 1)
            assert view.id == 1

    def test_get_booking_hides_other_member_and_other_coach(self, booking_env):
        _add_booking(booking_env, 1, member_id=1, session_id=1)
        for actor in (MEMBER2, COACH2):
            with pytest.raises(NotFoundError, match="预约不存在"):
                with Session(booking_env.engine) as session:
                    booking_env.service.get_booking(session, actor, 1)

    def test_get_booking_missing(self, booking_env):
        with pytest.raises(NotFoundError, match="预约不存在"):
            with Session(booking_env.engine) as session:
                booking_env.service.get_booking(session, DESK, 99)

    def test_get_booking_rejects_non_positive_id(self, booking_env):
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(booking_env.engine) as session:
                booking_env.service.get_booking(session, DESK, 0)


class TestGetBookingByRequest:
    def _seed(self, env):
        _add_booking(env, 1, member_id=1, session_id=1)
        _add_operation(
            env, RID, actor_id=11, operation="book",
            payload_hash=_book_payload_hash(), result_id=1,
        )

    def test_verify_without_record(self, booking_env):
        with pytest.raises(NotFoundError, match="没有对应的预约结果"):
            with Session(booking_env.engine) as session:
                booking_env.service.get_booking_by_request(session, MEMBER, RID)

    def test_verify_rejects_other_operation(self, booking_env):
        self._seed(booking_env)
        _add_operation(booking_env, RID_OTHER, actor_id=11, operation="sell", result_id=7)
        with pytest.raises(ConflictError, match="该请求编号对应其他操作"):
            with Session(booking_env.engine) as session:
                booking_env.service.get_booking_by_request(session, MEMBER, RID_OTHER)

    def test_verify_hides_other_operation_from_non_owner(self, booking_env):
        _add_operation(booking_env, RID_OTHER, actor_id=16, operation="sell", result_id=7)
        for actor in (MEMBER, MEMBER2, DESK):
            with pytest.raises(NotFoundError, match="没有对应的预约结果"):
                with Session(booking_env.engine) as session:
                    booking_env.service.get_booking_by_request(session, actor, RID_OTHER)

    def test_verify_returns_current_view_to_owner(self, booking_env):
        self._seed(booking_env)
        with Session(booking_env.engine) as session:
            view = booking_env.service.get_booking_by_request(session, MEMBER, RID)
        assert view.id == 1

    def test_verify_hides_result_from_relinked_owner(self, booking_env):
        # 账号被管理员换绑到别的会员档案后，原操作者也按当前可见范围判断。
        self._seed(booking_env)
        with pytest.raises(NotFoundError, match="没有对应的预约结果"):
            with Session(booking_env.engine) as session:
                booking_env.service.get_booking_by_request(session, MEMBER_RELINKED, RID)

    def test_verify_hides_result_from_out_of_scope_identity(self, booking_env):
        self._seed(booking_env)
        with pytest.raises(NotFoundError, match="没有对应的预约结果"):
            with Session(booking_env.engine) as session:
                booking_env.service.get_booking_by_request(session, MEMBER2, RID)

    def test_verify_admin_can_see_others_result(self, booking_env):
        self._seed(booking_env)
        with Session(booking_env.engine) as session:
            view = booking_env.service.get_booking_by_request(session, ADMIN, RID)
        assert view.id == 1

    def test_verify_rejects_malformed_request_id(self, booking_env):
        with pytest.raises(InvalidInputError):
            with Session(booking_env.engine) as session:
                booking_env.service.get_booking_by_request(session, MEMBER, "not-a-uuid")


# ===== 预约列表 =====


class TestListBookings:
    def _seed(self, env):
        # 课次 3（09:00，教练 1）、课次 2（08:00，教练 2）、课次 5（10:00，已结）。
        _add_booking(env, 1, member_id=1, session_id=3)
        _add_booking(env, 2, member_id=2, session_id=2)
        _add_booking(env, 3, member_id=1, session_id=5, status="completed")

    def test_list_bookings_member_scoped_to_self(self, booking_env):
        self._seed(booking_env)
        with Session(booking_env.engine) as session:
            page = booking_env.service.list_bookings(session, MEMBER, BookingQuery())
        assert page.total == 2
        assert [item.id for item in page.items] == [3, 1]

    def test_list_bookings_member_filter_cannot_extend_scope(self, booking_env):
        self._seed(booking_env)
        with Session(booking_env.engine) as session:
            page = booking_env.service.list_bookings(
                session, MEMBER, BookingQuery(member_id=2),
            )
        assert page.total == 0
        assert page.items == []

    def test_list_bookings_coach_scope_matches_own_sessions(self, booking_env):
        self._seed(booking_env)
        # 课次 5 与课次 3 都是教练 1 的课次；completed 状态同样计入本人名单。
        with Session(booking_env.engine) as session:
            page = booking_env.service.list_bookings(session, COACH1, BookingQuery())
        assert [item.id for item in page.items] == [3, 1]
        with Session(booking_env.engine) as session:
            other = booking_env.service.list_bookings(session, COACH2, BookingQuery())
        assert [item.id for item in other.items] == [2]

    def test_list_bookings_staff_sees_all(self, booking_env):
        self._seed(booking_env)
        with Session(booking_env.engine) as session:
            page = booking_env.service.list_bookings(session, DESK, BookingQuery())
        assert page.total == 3
        assert [item.id for item in page.items] == [3, 1, 2]

    def test_list_bookings_rejects_invalid_paging(self, booking_env):
        with pytest.raises(InvalidInputError, match="每页条数"):
            with Session(booking_env.engine) as session:
                booking_env.service.list_bookings(
                    session, DESK, BookingQuery(paging=PageRequest(page=1, page_size=0)),
                )

    def test_list_bookings_rejects_invalid_status(self, booking_env):
        with pytest.raises(InvalidInputError, match="状态不合法"):
            with Session(booking_env.engine) as session:
                booking_env.service.list_bookings(session, DESK, BookingQuery(status="pending"))

    def test_list_bookings_rejects_inverted_window(self, booking_env):
        with pytest.raises(InvalidInputError, match="查询时间窗口不合法"):
            with Session(booking_env.engine) as session:
                booking_env.service.list_bookings(
                    session, DESK,
                    BookingQuery(window=DateWindow(start=NOW, end=NOW)),
                )

    def test_list_bookings_rejects_naive_window(self, booking_env):
        with pytest.raises(InvalidInputError, match="时区"):
            with Session(booking_env.engine) as session:
                booking_env.service.list_bookings(
                    session, DESK,
                    BookingQuery(window=DateWindow(
                        start=datetime(2026, 11, 7), end=datetime(2026, 11, 8),
                    )),
                )

    @pytest.mark.parametrize("field", ["member_id", "session_id", "lesson_package_id"])
    def test_list_bookings_rejects_non_positive_ids(self, booking_env, field):
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(booking_env.engine) as session:
                booking_env.service.list_bookings(
                    session, DESK, BookingQuery(**{field: 0}),
                )


# ===== 课次取消的预约侧 =====


class TestCancelForSession:
    def test_cancel_for_session_releases_and_closes(self, booking_env):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16)
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.service.cancel_for_session(session, 1, closed_at=NOW)
        assert view.status == "cancelled"
        assert view.closed_at == NOW
        row = _row(
            booking_env,
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 16",
        )
        assert (row["remaining_lessons"], row["reserved_lessons"]) == (5, 0)

    def test_cancel_for_session_returns_cancelled_without_double_release(self, booking_env):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16,
                     status="cancelled", closed_at="2026-11-06 12:00:00")
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.service.cancel_for_session(session, 1, closed_at=NOW)
        assert view.status == "cancelled"
        row = _row(
            booking_env,
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 16",
        )
        assert (row["remaining_lessons"], row["reserved_lessons"]) == (5, 1)

    @pytest.mark.parametrize("status", ["completed", "no_show"])
    def test_cancel_for_session_rejects_final_states(self, booking_env, status):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16, status=status)
        with pytest.raises(InvalidState, match="预约已终结"):
            with Session(booking_env.engine) as session:
                booking_env.service.cancel_for_session(session, 1, closed_at=NOW)

    def test_cancel_for_session_rejects_package_owner_mismatch(self, booking_env):
        _add_package(booking_env, 16, member_id=2, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16)
        with pytest.raises(InvalidState, match="课包余额或占用与预约不一致"):
            with Session(booking_env.engine) as session:
                booking_env.service.cancel_for_session(session, 1, closed_at=NOW)

    def test_cancel_for_session_missing_booking(self, booking_env):
        with pytest.raises(NotFoundError, match="预约不存在"):
            with Session(booking_env.engine) as session:
                booking_env.service.cancel_for_session(session, 99, closed_at=NOW)

    def test_cancel_for_session_rejects_naive_closed_at(self, booking_env):
        with pytest.raises(InvalidInputError, match="时区"):
            with Session(booking_env.engine) as session:
                booking_env.service.cancel_for_session(
                    session, 1, closed_at=datetime(2026, 11, 8, 8),
                )

    def test_cancel_for_session_replays_with_locking_read(self, booking_env, monkeypatch):
        # 幂等分支的回读用锁定当前读：get 替身故意返回过时的 reserved（模拟
        # REPEATABLE READ 旧快照），正确实现必须读到数据库里的 cancelled。
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16,
                     status="cancelled", closed_at="2026-11-06 12:00:00")
        original_get = BookingRepository.get

        def stale_get(self, booking_id):
            view = original_get(self, booking_id)
            return replace(view, status="reserved")

        monkeypatch.setattr(BookingRepository, "get", stale_get)
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.service.cancel_for_session(session, 1, closed_at=NOW)
        assert view.status == "cancelled"
        assert view.closed_at == datetime(2026, 11, 6, 12, tzinfo=timezone.utc)
        row = _row(
            booking_env,
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 16",
        )
        assert (row["remaining_lessons"], row["reserved_lessons"]) == (5, 1)


# ===== 候补递补的预约入口（用例层持锁后调用，不接收 Actor） =====


class TestReserveForWaitlist:
    def test_reserve_creates_booking_and_reserves_lesson(self, booking_env):
        _add_package(booking_env, 16)
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.service.reserve_for_waitlist(session, _book_data(), NOW)
        assert view.status == "reserved"
        assert view.booked_at == NOW
        row = _row(
            booking_env,
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 16",
        )
        assert (row["remaining_lessons"], row["reserved_lessons"]) == (5, 1)
        assert _count(booking_env, "bookings") == 1
        # 请求编号幂等只属于用户发起的预约：递补不写操作记录。
        assert _count(booking_env, "operation_records") == 0

    def test_reserve_skips_waitlist_exclusion_enforced_by_book(self, booking_env):
        # 候补互斥只在用户发起的预约入口检查；递补时会员自己的 waiting 记录
        # 正是这次预约的来源，不能反过来挡住它。
        _add_package(booking_env, 16)
        _add_waitlist(booking_env, member_id=1, session_id=1)
        with pytest.raises(ConflictError, match="请先退出候补"):
            with Session(booking_env.engine) as session:
                booking_env.service.book(session, MEMBER, _book_data(), RID)
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.service.reserve_for_waitlist(session, _book_data(), NOW)
        assert view.status == "reserved"
        assert _count(booking_env, "operation_records") == 0

    def test_reserve_uses_given_instant_for_start_boundary(self, booking_env):
        _add_package(booking_env, 16)
        # 服务时钟停在开课前，开课边界只看调用方传入的统一时刻。
        with pytest.raises(InvalidState, match="已到开课时间，不能预约"):
            with Session(booking_env.engine) as session:
                booking_env.service.reserve_for_waitlist(
                    session, _book_data(), datetime(2026, 11, 8, 8, tzinfo=timezone.utc),
                )
        assert _count(booking_env, "bookings") == 0

    def test_reserve_rejects_full_session(self, booking_env):
        _add_package(booking_env, 16)
        _add_package(booking_env, 17, member_id=2, reserved=1)
        _add_booking(booking_env, 1, member_id=2, session_id=1, package_id=17)
        with pytest.raises(CapacityExceeded, match="该课次已满"):
            with Session(booking_env.engine) as session:
                booking_env.service.reserve_for_waitlist(session, _book_data(), NOW)

    def test_reserve_rejects_existing_booking_on_session(self, booking_env):
        _add_package(booking_env, 16, reserved=1)
        _add_booking(booking_env, 1, member_id=1, session_id=1, package_id=16)
        with pytest.raises(ConflictError, match="已有预约记录"):
            with Session(booking_env.engine) as session:
                booking_env.service.reserve_for_waitlist(session, _book_data(), NOW)

    def test_reserve_rejects_missing_package(self, booking_env):
        with pytest.raises(NotFoundError, match="私教课包不存在"):
            with Session(booking_env.engine) as session:
                booking_env.service.reserve_for_waitlist(session, _book_data(package_id=99), NOW)

    def test_reserve_rejects_missing_member_and_session(self, booking_env):
        _add_package(booking_env, 16)
        for data, message in (
            (_book_data(member_id=99), "会员档案不存在"),
            (_book_data(session_id=99), "课次不存在"),
        ):
            with pytest.raises(NotFoundError, match=message):
                with Session(booking_env.engine) as session:
                    booking_env.service.reserve_for_waitlist(session, data, NOW)

    def test_reserve_rejects_naive_instant(self, booking_env):
        with pytest.raises(InvalidInputError, match="时区"):
            with Session(booking_env.engine) as session:
                booking_env.service.reserve_for_waitlist(session, _book_data(), datetime(2026, 11, 7, 8))

    def test_reserve_rejects_non_booking_input(self, booking_env):
        with pytest.raises(InvalidInputError, match="预约资料格式不合法"):
            with Session(booking_env.engine) as session:
                booking_env.service.reserve_for_waitlist(session, "not-input", NOW)

    @pytest.mark.parametrize("field", ["member_id", "session_id", "lesson_package_id"])
    def test_reserve_rejects_non_positive_ids(self, booking_env, field):
        data = _book_data()
        object.__setattr__(data, field, 0)
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(booking_env.engine) as session:
                booking_env.service.reserve_for_waitlist(session, data, NOW)

    def test_reserve_shares_eligibility_checks_with_book(self, booking_env):
        # 递补与普通预约共用同一组锁内判断：归档会员与作废课包都按预约规则拒绝。
        _add_package(booking_env, 20, member_id=3)
        with pytest.raises(InvalidState, match="会员已归档，不能创建预约"):
            with Session(booking_env.engine) as session:
                booking_env.service.reserve_for_waitlist(
                    session, _book_data(member_id=3, package_id=20), NOW,
                )
        _add_package(booking_env, 13, status="void")
        with pytest.raises(LessonPackageNotEligible, match="课包已作废，不能预约"):
            with Session(booking_env.engine) as session:
                booking_env.service.reserve_for_waitlist(session, _book_data(package_id=13), NOW)


# ===== 课程服务的取消课次 =====


class TestCourseCancelSession:
    def test_cancel_session_writes_cancelled_status_and_operation(self, booking_env):
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.course.cancel_session(session, ADMIN, 1, RID)
        assert view.status == "cancelled"
        record = _row(
            booking_env,
            "SELECT request_id, actor_id, operation, payload_hash, result_id"
            " FROM operation_records",
        )
        assert record["request_id"] == RID
        assert record["actor_id"] == 16
        assert record["operation"] == "cancel_session"
        assert record["payload_hash"] == _cancel_session_payload_hash(1)
        assert record["result_id"] == 1

    def test_cancel_session_rejects_non_admin(self, booking_env):
        with pytest.raises(PermissionDenied, match="只有管理员可以取消课次"):
            with Session(booking_env.engine) as session:
                booking_env.course.cancel_session(session, DESK, 1, RID)

    def test_cancel_session_rejects_completed_session(self, booking_env):
        with pytest.raises(InvalidState, match="课次已完成"):
            with Session(booking_env.engine) as session:
                booking_env.course.cancel_session(session, ADMIN, 5, RID)

    def test_cancel_session_rejects_already_cancelled(self, booking_env):
        with Session(booking_env.engine) as session, session.begin():
            booking_env.course.cancel_session(session, ADMIN, 1, RID)
        with pytest.raises(InvalidState, match="课次已取消"):
            with Session(booking_env.engine) as session:
                booking_env.course.cancel_session(session, ADMIN, 1, RID_OTHER)

    def test_cancel_session_missing(self, booking_env):
        with pytest.raises(NotFoundError, match="课次不存在"):
            with Session(booking_env.engine) as session:
                booking_env.course.cancel_session(session, ADMIN, 99, RID)

    def test_cancel_session_rejects_non_positive_id(self, booking_env):
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(booking_env.engine) as session:
                booking_env.course.cancel_session(session, ADMIN, 0, RID)

    def test_cancel_session_same_request_replays_committed_view(self, booking_env):
        # 空课次的并发同编号取消不走候选漂移重开：胜者提交后，重试事务在课次锁内
        # 以锁定读复核操作记录命中，直接回放当前 View，不再改状态或写第二条记录。
        _add_operation(
            booking_env, RID, actor_id=16, operation="cancel_session",
            payload_hash=_cancel_session_payload_hash(1), result_id=1,
        )
        with Session(booking_env.engine) as session, session.begin():
            view = booking_env.course.cancel_session(session, ADMIN, 1, RID)
        assert view.status == "scheduled"
        assert _row(booking_env, "SELECT COUNT(*) AS n FROM operation_records")["n"] == 1
        assert _row(booking_env, "SELECT status FROM course_sessions WHERE id = 1")["status"] == "scheduled"

    def test_cancel_session_same_request_actor_mismatch_conflicts(self, booking_env):
        _add_operation(
            booking_env, RID, actor_id=11, operation="cancel_session",
            payload_hash=_cancel_session_payload_hash(1), result_id=1,
        )
        with pytest.raises(ConflictError, match="该请求编号已用于其他内容"):
            with Session(booking_env.engine) as session:
                booking_env.course.cancel_session(session, ADMIN, 1, RID)
        # 内容摘要不一致同样按冲突处理：换个课次编号即换摘要。
        with pytest.raises(ConflictError, match="该请求编号已用于其他内容"):
            with Session(booking_env.engine) as session:
                booking_env.course.cancel_session(session, ADMIN, 2, RID)


# ===== 候补服务（本单元只读方法） =====


class TestWaitlistService:
    def test_has_waiting_for_member_session_detects_waiting_row(self, booking_env):
        _add_waitlist(booking_env, member_id=1, session_id=1)
        with Session(booking_env.engine) as session:
            assert booking_env.waitlist.has_waiting_for_member_session(session, 1, 1) is True
            assert booking_env.waitlist.has_waiting_for_member_session(session, 1, 6) is False

    def test_has_waiting_rejects_non_positive_ids(self, booking_env):
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(booking_env.engine) as session:
                booking_env.waitlist.has_waiting_for_member_session(session, 0, 1)

    def test_list_waiting_for_session_orders_by_join_time(self, booking_env):
        _add_waitlist(booking_env, member_id=1, session_id=1,
                      joined_at="2026-11-06 09:00:00", entry_id=1)
        _add_waitlist(booking_env, member_id=2, session_id=1,
                      joined_at="2026-11-06 08:00:00", entry_id=2)
        with Session(booking_env.engine) as session:
            items = booking_env.waitlist.list_waiting_for_session(session, 1)
        assert [item.id for item in items] == [2, 1]
        assert [item.queue_position for item in items] == [1, 2]

    def test_list_waiting_rejects_non_positive_session_id(self, booking_env):
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(booking_env.engine) as session:
                booking_env.waitlist.list_waiting_for_session(session, 0)


# 预约服务在无记录可回放且原记录被删除时抛存储异常；SQLite 上经回放入口
# 不可达（外键防线），此处直接验证 _replay_booking 的防御分支文本。
def test_replay_booking_missing_result_raises_storage(booking_env):
    from src.models.operation import OperationRecord

    service = booking_env.service
    record = OperationRecord(
        id=1, request_id=RID, actor_id=15, operation="book",
        payload_hash=_book_payload_hash(), result_id=99,
        created_at=NOW.replace(tzinfo=None),
    )
    from src.db.booking_repo import BookingRepository

    with Session(booking_env.engine) as session:
        with pytest.raises(StorageError, match="原请求的预约不存在"):
            service._replay_booking(
                record, DESK, _book_payload_hash(),
                BookingRepository(session), operation="book",
            )
