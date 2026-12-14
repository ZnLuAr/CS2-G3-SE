"""WaitlistRepository 各方法的单元测试：读路径排序、队列位置、锁定读文本与写入行为。

行为用内存 SQLite 验证；FOR UPDATE 用替身会话检查 SQL 文本与参数，
真实锁行为由 MySQL 集成用例覆盖。
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from src.db.support import from_db_utc
from src.db.waitlist_repo import WaitlistRepository
from src.errors import StorageError
from src.models.contracts import (
    PageRequest, WaitlistInput, WaitlistQuery, WaitlistSummaryView,
)

JOINED = datetime(2026, 11, 7, 8, tzinfo=timezone.utc)


def _bind_dates(engine):
    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def bind(connection, cursor, statement, parameters, context, executemany):
        """显式绑定日期，避免依赖 Python 3.12 起弃用的 SQLite 默认适配器。"""
        def adapt(value):
            if isinstance(value, datetime):
                return value.isoformat(sep=" ")
            return value

        if executemany:
            parameters = [tuple(adapt(value) for value in row) for row in parameters]
        else:
            parameters = tuple(adapt(value) for value in parameters)
        return statement, parameters

    return engine


@pytest.fixture
def waitlist_db():
    engine = _bind_dates(create_engine("sqlite://"))
    with engine.begin() as connection:
        connection.connection.driver_connection.executescript("""
            CREATE TABLE waitlist_entries (
                id INTEGER PRIMARY KEY, member_id INTEGER, session_id INTEGER,
                lesson_package_id INTEGER, status TEXT, booking_id INTEGER,
                joined_at TEXT, closed_at TEXT
            );
            INSERT INTO waitlist_entries (id, member_id, session_id, lesson_package_id,
                                          status, booking_id, joined_at, closed_at)
                VALUES (1, 1, 5, 10, 'waiting', NULL, '2026-11-07 08:00:00', NULL),
                       (2, 2, 5, 20, 'waiting', NULL, '2026-11-07 08:00:00', NULL),
                       (3, 3, 5, 30, 'waiting', NULL, '2026-11-07 07:00:00', NULL),
                       (4, 4, 5, 40, 'cancelled', NULL, '2026-11-07 06:00:00', '2026-11-07 07:00:00'),
                       (5, 5, 6, 50, 'waiting', NULL, '2026-11-07 09:00:00', NULL);
        """)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def reconcile_db():
    """课次候选测试库：四门课各带一条 waiting，bookings 覆盖占用与不计占用的状态。"""
    engine = _bind_dates(create_engine("sqlite://"))
    with engine.begin() as connection:
        connection.connection.driver_connection.executescript("""
            CREATE TABLE course_sessions (
                id INTEGER PRIMARY KEY, status TEXT, starts_at TEXT, capacity INTEGER
            );
            CREATE TABLE bookings (
                id INTEGER PRIMARY KEY, session_id INTEGER, status TEXT
            );
            CREATE TABLE waitlist_entries (
                id INTEGER PRIMARY KEY, member_id INTEGER, session_id INTEGER,
                lesson_package_id INTEGER, status TEXT, booking_id INTEGER,
                joined_at TEXT, closed_at TEXT
            );
            INSERT INTO course_sessions (id, status, starts_at, capacity) VALUES
                (10, 'scheduled', '2026-11-07 12:00:00', 2),
                (11, 'scheduled', '2026-11-07 12:00:00', 1),
                (12, 'cancelled', '2026-11-07 12:00:00', 2),
                (13, 'scheduled', '2026-11-07 08:00:00', 2);
            INSERT INTO bookings (id, session_id, status) VALUES
                (1, 10, 'reserved'),
                (2, 10, 'cancelled'),
                (3, 11, 'checked_in');
            INSERT INTO waitlist_entries (id, member_id, session_id, lesson_package_id,
                                          status, booking_id, joined_at, closed_at)
                VALUES (1, 1, 10, 10, 'waiting', NULL, '2026-11-07 07:00:00', NULL),
                       (2, 2, 11, 20, 'waiting', NULL, '2026-11-07 07:00:00', NULL),
                       (3, 3, 12, 30, 'waiting', NULL, '2026-11-07 07:00:00', NULL),
                       (4, 4, 13, 40, 'waiting', NULL, '2026-11-07 07:00:00', NULL);
        """)
    with Session(engine) as session:
        yield session
    engine.dispose()


class _FakeResult:
    def __init__(self, row=None) -> None:
        self._row = row

    def mappings(self):
        return self

    def first(self):
        return self._row


class _FakeSession:
    def __init__(self, row=None) -> None:
        self._row = row
        self.calls: list[tuple[str, dict | None]] = []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append((sql, params))
        return _FakeResult(row=self._row)


def _waiting_row(**overrides):
    values = {
        "id": 1, "member_id": 1, "session_id": 5, "lesson_package_id": 10,
        "status": "waiting", "booking_id": None,
        "joined_at": JOINED.replace(tzinfo=None), "closed_at": None, "queue_position": 2,
    }
    values.update(overrides)
    return values


class TestGet:
    def test_returns_waiting_view_with_position(self, waitlist_db):
        view = WaitlistRepository(waitlist_db).get(1)
        assert (view.id, view.member_id, view.session_id, view.status) == (1, 1, 5, "waiting")
        assert view.queue_position == 2
        assert view.joined_at == JOINED
        assert view.closed_at is None

    def test_non_waiting_position_is_none(self, waitlist_db):
        view = WaitlistRepository(waitlist_db).get(4)
        assert view.status == "cancelled"
        assert view.queue_position is None
        assert view.closed_at == datetime(2026, 11, 7, 7, tzinfo=timezone.utc)

    def test_missing_returns_none(self, waitlist_db):
        assert WaitlistRepository(waitlist_db).get(99) is None


class TestList:
    def test_filters_by_session_and_status_with_total(self, waitlist_db):
        query = WaitlistQuery(session_id=5, status="waiting",
                              paging=PageRequest(page=1, page_size=2))
        page = WaitlistRepository(waitlist_db).list(query, scope_member_id=None)
        assert page.total == 3
        assert [item.id for item in page.items] == [3, 1]
        assert (page.page, page.page_size) == (1, 2)

    def test_scope_member_id_limits_rows(self, waitlist_db):
        page = WaitlistRepository(waitlist_db).list(
            WaitlistQuery(session_id=5), scope_member_id=2,
        )
        assert page.total == 1
        assert [item.id for item in page.items] == [2]

    def test_orders_all_rows_stable(self, waitlist_db):
        page = WaitlistRepository(waitlist_db).list(WaitlistQuery(), scope_member_id=None)
        assert page.total == 5
        assert [item.id for item in page.items] == [4, 3, 1, 2, 5]


class TestGetSummary:
    def test_counts_waiting_only(self, waitlist_db):
        assert WaitlistRepository(waitlist_db).get_summary(5) == (
            WaitlistSummaryView(session_id=5, waiting_count=3)
        )
        assert WaitlistRepository(waitlist_db).get_summary(99).waiting_count == 0


class TestCreate:
    def test_inserts_waiting_and_reads_back_with_position(self, waitlist_db):
        data = WaitlistInput(member_id=9, session_id=5, lesson_package_id=90)
        view = WaitlistRepository(waitlist_db).create(
            data, joined_at=datetime(2026, 11, 7, 10, tzinfo=timezone.utc),
        )
        assert view.id == 6
        assert (view.member_id, view.session_id, view.status) == (9, 5, "waiting")
        assert view.booking_id is None
        assert view.joined_at == datetime(2026, 11, 7, 10, tzinfo=timezone.utc)
        # 同课次已有三个 waiting，新行排在其后，队列位置从 1 起算。
        assert view.queue_position == 4


class TestSetState:
    def test_writes_promoted_state_and_clears_position(self, waitlist_db):
        closed = datetime(2026, 11, 7, 9, tzinfo=timezone.utc)
        view = WaitlistRepository(waitlist_db).set_state(
            1, status="promoted", booking_id=77, closed_at=closed,
        )
        assert (view.status, view.booking_id) == ("promoted", 77)
        assert view.closed_at == closed
        assert view.queue_position is None

    def test_missing_row_raises_storage_error(self, waitlist_db):
        with pytest.raises(StorageError):
            WaitlistRepository(waitlist_db).set_state(
                99, status="closed", booking_id=None,
                closed_at=datetime(2026, 11, 7, 9, tzinfo=timezone.utc),
            )


class TestReconciliationSessionIds:
    def test_selects_promotable_and_closable_sessions_in_id_order(self, reconcile_db):
        ids = WaitlistRepository(reconcile_db).list_reconciliation_session_ids(
            datetime(2026, 11, 7, 8, tzinfo=timezone.utc),
        )
        # 10 有空位未开课做递补；12 已取消、13 已到开课时间做关闭；
        # 11 满员、无候补的课次不在结果里；cancelled 预约不计占用。
        assert ids == (10, 12, 13)


class TestListWaitingForSession:
    def test_orders_by_joined_at_then_id_and_counts_position(self, waitlist_db):
        candidates = WaitlistRepository(waitlist_db).list_waiting_for_session(5)
        # cancelled 不在内；同 joined_at 时按 id 升序；queue_position 从 1 开始。
        assert [item.id for item in candidates] == [3, 1, 2]
        assert [item.queue_position for item in candidates] == [1, 2, 3]
        assert candidates[0].joined_at == datetime(2026, 11, 7, 7, tzinfo=timezone.utc)

    def test_excludes_other_sessions_and_terminal_states(self, waitlist_db):
        assert [item.id for item in WaitlistRepository(waitlist_db).list_waiting_for_session(6)] == [5]
        assert WaitlistRepository(waitlist_db).list_waiting_for_session(99) == ()


class TestFindWaitingForMemberSession:
    def test_locking_read_maps_view_with_position(self):
        session = _FakeSession(row=_waiting_row())
        view = WaitlistRepository(session).find_waiting_for_member_session(1, 5)
        sql, params = session.calls[0]
        assert "FOR UPDATE" in sql
        assert "(w2.joined_at, w2.id) < (w.joined_at, w.id)" in sql
        assert params == {"member_id": 1, "session_id": 5}
        assert (view.member_id, view.session_id, view.status) == (1, 5, "waiting")
        assert view.queue_position == 2
        assert view.joined_at == JOINED
        assert view.closed_at is None

    def test_returns_none_when_missing(self):
        assert WaitlistRepository(_FakeSession(row=None)).find_waiting_for_member_session(1, 5) is None


class TestLock:
    def test_locking_read_text_and_params(self):
        session = _FakeSession(row=_waiting_row())
        view = WaitlistRepository(session).lock(1)
        sql, params = session.calls[0]
        assert "FOR UPDATE" in sql
        assert "WHERE w.id = :waitlist_id" in sql
        assert params == {"waitlist_id": 1}
        assert (view.id, view.status, view.queue_position) == (1, "waiting", 2)

    def test_missing_returns_none(self):
        assert WaitlistRepository(_FakeSession(row=None)).lock(1) is None


class TestHasClosedForMemberSession:
    def test_locking_read_detects_closed_history(self):
        session = _FakeSession(row=(1,))
        assert WaitlistRepository(session).has_closed_for_member_session(1, 5) is True
        sql, params = session.calls[0]
        assert "LIMIT 1 FOR UPDATE" in sql
        assert params == {"member_id": 1, "session_id": 5}

    def test_returns_false_when_no_closed_row(self):
        assert WaitlistRepository(_FakeSession(row=None)).has_closed_for_member_session(1, 5) is False


def test_from_db_utc_helper_keeps_utc():
    assert from_db_utc("2026-11-07 08:00:00") == JOINED
