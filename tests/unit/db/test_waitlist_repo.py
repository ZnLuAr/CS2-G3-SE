"""WaitlistRepository 两个只读候选方法的单元测试：排序、队列位置与锁定读文本。

行为用内存 SQLite 验证；find_waiting_for_member_session 的 FOR UPDATE
用替身会话检查 SQL 文本与参数，真实锁行为由 MySQL 集成用例覆盖。
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from src.db.support import from_db_utc
from src.db.waitlist_repo import WaitlistRepository

JOINED = datetime(2026, 11, 7, 8, tzinfo=timezone.utc)


@pytest.fixture
def waitlist_db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def bind_dates(connection, cursor, statement, parameters, context, executemany):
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
