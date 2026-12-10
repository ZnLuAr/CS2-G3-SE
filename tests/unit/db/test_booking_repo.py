"""预约仓储单元测试：按课包查开放预约的 SQL 形状、参数与会话使用约束；列表过滤与分页、写入回读与锁定读的 SQL 文本。

`has_open_for_package` 是字面 SQL 语句，断言依赖字面 SQL（与销售项目
仓储测试同一替身写法）；SQL 与数据库行为的一致性由 MySQL 集成用例兜底。
行为用内存 SQLite 验证；FOR UPDATE 的锁定读在 SQLite 上不可执行，
用替身会话记录语句检查 SQL 文本与参数，真实锁行为由 MySQL 集成用例覆盖。
"""

from __future__ import annotations

import pathlib
import sys
import unittest

for _parent in pathlib.Path(__file__).resolve().parents:
    _support = _parent / "tests" / "support"
    if _support.is_dir():
        if str(_support) not in sys.path:
            sys.path.insert(0, str(_support))
        break
else:  # pragma: no cover
    raise RuntimeError("找不到 tests/support")

from sqlalchemy_stub import install_sqlalchemy_stub  # noqa: E402

install_sqlalchemy_stub()

from src.db.booking_repo import BookingRepository  # noqa: E402

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from src.models.contracts import BookingInput, BookingQuery, DateWindow, PageRequest
from src.db.support import to_db_utc

class _Result:
    def __init__(self, rows=None) -> None:
        self._rows = rows or []

    def mappings(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)


class _FakeSession:
    def __init__(self, responses=None):
        self.calls: list[tuple[str, dict | None]] = []
        self.responses = list(responses or [])

    def execute(self, statement, params=None):
        self.calls.append((_statement_text(statement), params))
        return self.responses.pop(0) if self.responses else _Result()


class _GuardSession(_FakeSession):
    """execute 之外的会话方法调用都记录下来，供仓储契约检查使用。"""

    def __init__(self, responses=None):
        super().__init__(responses)
        self.extra_calls: list[str] = []

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        self.extra_calls.append(name)

        def _not_allowed(*args, **kwargs):
            raise AssertionError(f"仓储不应调用会话的 {name}")

        return _not_allowed


def _statement_text(statement) -> str:
    """取字面 SQL：真实 TextClause 用 .text，替身用 .sql，其余退回 str()。"""
    for attribute in ("text", "sql"):
        value = getattr(statement, attribute, None)
        if isinstance(value, str):
            return value
    return str(statement)

START = datetime(2026, 11, 8, 8, tzinfo=timezone.utc)
BOOKED_AT = datetime(2026, 11, 7, 8, tzinfo=timezone.utc)


@pytest.fixture
def booking_db():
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
            CREATE TABLE bookings (
                id INTEGER PRIMARY KEY, member_id INTEGER, session_id INTEGER, lesson_package_id INTEGER,
                status TEXT, booked_at TEXT, checked_in_at TEXT, closed_at TEXT,
                created_at TEXT DEFAULT '2026-11-01', updated_at TEXT DEFAULT '2026-11-01'
            );
            INSERT INTO members (id, name, status) VALUES (1, '合成会员', 'active'), (2, '另一会员', 'active');
            INSERT INTO courses (id, name, kind, duration_minutes, is_active) VALUES (1, '私教', 'private', 60, 1);
            INSERT INTO coaches (id, name, is_active) VALUES (1, '合成教练', 1), (2, '另一教练', 1);
            INSERT INTO rooms (id, name, is_active) VALUES (1, '训练室', 1);
            INSERT INTO course_sessions (id, course_id, coach_id, room_id, course_name, kind,
                                         starts_at, ends_at, capacity, status)
                VALUES (1, 1, 1, 1, '私教', 'private', '2026-11-08 08:00:00', '2026-11-08 09:00:00', 1, 'scheduled'),
                       (2, 1, 1, 1, '私教', 'private', '2026-11-09 08:00:00', '2026-11-09 09:00:00', 1, 'scheduled');
            INSERT INTO bookings (id, member_id, session_id, lesson_package_id, status, booked_at)
                VALUES (1, 1, 1, 10, 'reserved', '2026-11-07 08:00:00'),
                       (2, 2, 1, 20, 'checked_in', '2026-11-07 08:30:00'),
                       (3, 1, 2, 10, 'cancelled', '2026-11-07 09:00:00');
        """)
    with Session(engine) as session:
        yield session
    engine.dispose()


class _FakeResult:
    def __init__(self, row=None, scalar=None) -> None:
        self._row = row
        self._scalar = scalar

    def mappings(self):
        return self

    def first(self):
        return self._row

    def scalar(self):
        return self._scalar


class _RowSession:
    """记录语句与参数，按语句形状返回预设结果。"""

    def __init__(self, row=None, scalar=None) -> None:
        self._row = row
        self._scalar = scalar
        self.calls: list[tuple[str, dict | None]] = []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append((sql, params))
        if "COUNT(*)" in sql:
            return _FakeResult(scalar=self._scalar)
        return _FakeResult(row=self._row)


def _booking_row(**overrides):
    values = {
        "id": 1, "member_id": 1, "session_id": 1, "lesson_package_id": 10,
        "status": "reserved", "booked_at": BOOKED_AT.replace(tzinfo=None),
        "checked_in_at": None, "closed_at": None,
        "created_at": datetime(2026, 11, 7), "updated_at": datetime(2026, 11, 7),
    }
    values.update(overrides)
    return values


class TestListQuery:
    def test_filters_scopes_order_and_total_use_same_conditions(self, booking_db):
        repo = BookingRepository(booking_db)
        page = repo.list(
            BookingQuery(member_id=1, paging=PageRequest(page=1, page_size=10)),
            scope_member_id=None, scope_coach_id=None,
        )
        # cancelled 同样计入会员历史；排序 starts_at DESC, id DESC。
        assert [item.id for item in page.items] == [3, 1]
        assert page.total == 2

        scoped = repo.list(
            BookingQuery(paging=PageRequest(page=1, page_size=10)),
            scope_member_id=2, scope_coach_id=None,
        )
        assert [item.id for item in scoped.items] == [2]
        assert scoped.total == 1

        coach_scoped = repo.list(
            BookingQuery(paging=PageRequest(page=1, page_size=10)),
            scope_member_id=None, scope_coach_id=2,
        )
        assert coach_scoped.items == []
        assert coach_scoped.total == 0

    def test_session_filter_status_and_paging_window(self, booking_db):
        repo = BookingRepository(booking_db)
        page = repo.list(
            BookingQuery(session_id=1, status="checked_in",
                         window=DateWindow(start=START, end=START + timedelta(days=1)),
                         paging=PageRequest(page=1, page_size=10)),
            scope_member_id=None, scope_coach_id=None,
        )
        assert [item.id for item in page.items] == [2]
        assert page.total == 1

        paged = repo.list(
            BookingQuery(paging=PageRequest(page=2, page_size=1)),
            scope_member_id=None, scope_coach_id=None,
        )
        assert paged.total == 3
        assert (paged.page, paged.page_size) == (2, 1)
        assert [item.id for item in paged.items] == [2]  # 全部按 starts_at DESC, id DESC

    def test_empty_result_returns_empty_page(self, booking_db):
        repo = BookingRepository(booking_db)
        page = repo.list(
            BookingQuery(member_id=99, paging=PageRequest()),
            scope_member_id=None, scope_coach_id=None,
        )
        assert page.items == []
        assert page.total == 0

    def test_view_assembles_session_and_member_name(self, booking_db):
        repo = BookingRepository(booking_db)
        page = repo.list(
            BookingQuery(member_id=1, paging=PageRequest(page=1, page_size=10)),
            scope_member_id=None, scope_coach_id=None,
        )
        view = page.items[1]
        assert view.member_name == "合成会员"
        assert view.session.id == 1
        assert view.booked_at == BOOKED_AT

    def test_dangling_session_booking_is_filtered_by_inner_join(self, booking_db):
        # 页行 SQL 用 INNER JOIN 关联课次；悬挂预约不进结果（数据完整性由外键保证，
        # 组装防御抛 StorageError 的分支只在读写窗口内的损坏行上可达）。
        booking_db.execute(text(
            "INSERT INTO bookings (id, member_id, session_id, lesson_package_id, status, booked_at) "
            "VALUES (9, 1, 99, 10, 'reserved', '2026-11-07 08:00:00')"
        ))
        repo = BookingRepository(booking_db)
        page = repo.list(
            BookingQuery(member_id=1, paging=PageRequest(page=1, page_size=10)),
            scope_member_id=None, scope_coach_id=None,
        )
        assert [item.id for item in page.items] == [3, 1]
        assert page.total == 2


class TestOpenCandidates:
    def test_list_open_for_session_filters_and_orders(self, booking_db):
        booking_db.execute(text(
            "INSERT INTO bookings (id, member_id, session_id, lesson_package_id, status, booked_at) "
            "VALUES (4, 2, 1, 15, 'reserved', '2026-11-07 09:00:00')"
        ))
        bookings = BookingRepository(booking_db).list_open_for_session(1)
        # 只含 reserved/checked_in；按 member_id, lesson_package_id, id 升序。
        assert [item.id for item in bookings] == [1, 4, 2]
        assert all(item.status in ("reserved", "checked_in") for item in bookings)
        assert bookings[0].booked_at == BOOKED_AT

    def test_create_inserts_reserved_row_and_back_reads_view(self, booking_db):
        repo = BookingRepository(booking_db)
        view = repo.create(
            BookingInput(member_id=2, session_id=2, lesson_package_id=20), booked_at=BOOKED_AT,
        )
        assert view.id == 4
        assert (view.status, view.member_name) == ("reserved", "另一会员")
        assert view.booked_at == BOOKED_AT
        row = booking_db.execute(text(
            "SELECT member_id, session_id, lesson_package_id, status, booked_at "
            "FROM bookings WHERE id = 4"
        )).one()
        # SQLite 裸查返回字符串；UTC 换算由 to_db_utc 保证。
        assert row == (2, 2, 20, "reserved", "2026-11-07 08:00:00")


class TestLockReadSql:
    def test_find_for_member_session_locks_and_maps_row(self):
        session = _RowSession(row=_booking_row())
        booking = BookingRepository(session).find_for_member_session(1, 1)
        sql, params = session.calls[0]
        assert "FROM bookings" in sql and "FOR UPDATE" in sql
        assert params == {"member_id": 1, "session_id": 1}
        assert (booking.member_id, booking.session_id, booking.lesson_package_id) == (1, 1, 10)
        assert booking.booked_at == BOOKED_AT

    def test_find_for_member_session_returns_none_when_missing(self):
        assert BookingRepository(_RowSession(row=None)).find_for_member_session(1, 1) is None

    def test_has_open_for_member_uses_locking_read(self):
        session = _RowSession(row=(1,))
        assert BookingRepository(session).has_open_for_member(1) is True
        sql, params = session.calls[0]
        assert "FOR UPDATE" in sql and params == {"member_id": 1}
        assert BookingRepository(_RowSession(row=None)).has_open_for_member(1) is False

    def test_has_open_for_session_uses_locking_read(self):
        session = _RowSession(row=(1,))
        assert BookingRepository(session).has_open_for_session(5) is True
        sql, params = session.calls[0]
        assert "FOR UPDATE" in sql and params == {"session_id": 5}

    def test_count_occupied_locks_and_defaults_to_zero(self):
        session = _RowSession(scalar=3)
        assert BookingRepository(session).count_occupied(5) == 3
        sql, params = session.calls[0]
        assert "COUNT(*)" in sql and "FOR UPDATE" in sql and params == {"session_id": 5}
        assert BookingRepository(_RowSession(scalar=None)).count_occupied(5) == 0

    def test_has_member_conflict_locks_half_open_window(self):
        window = DateWindow(start=START, end=START + timedelta(hours=1))
        session = _RowSession(row=(1,))
        assert BookingRepository(session).has_member_conflict(1, window) is True
        sql, params = session.calls[0]
        assert "FOR UPDATE" in sql
        # 半开区间：相邻窗口（ends_at == window_start）不满足重叠条件。
        assert "s.starts_at < :window_end" in sql and "s.ends_at > :window_start" in sql
        assert params["member_id"] == 1
        assert params["window_start"] == to_db_utc(window.start)
        assert params["window_end"] == to_db_utc(window.end)
        assert BookingRepository(_RowSession(row=None)).has_member_conflict(1, window) is False

    def test_has_open_for_package_locks_by_member_and_package(self):
        session = _RowSession(row=(1,))
        assert BookingRepository(session).has_open_for_package(10, 1) is True
        sql, params = session.calls[0]
        assert "FOR UPDATE" in sql
        assert params == {"member_id": 1, "lesson_package_id": 10}

class HasOpenForPackageTest(unittest.TestCase):
    def test_returns_true_when_open_booking_exists(self):
        session = _FakeSession([_Result(rows=[(1,)])])
        self.assertTrue(BookingRepository(session).has_open_for_package(50, 10))

    def test_returns_false_without_open_booking(self):
        session = _FakeSession([_Result()])
        self.assertFalse(BookingRepository(session).has_open_for_package(50, 10))

    def test_uses_locking_current_read(self):
        """会员与课包一起进条件以缩小扫描范围，并用 FOR UPDATE 锁定当前读。"""
        session = _FakeSession([_Result()])
        BookingRepository(session).has_open_for_package(50, 10)

        sql, params = session.calls[0]
        self.assertIn("FROM bookings", sql)
        self.assertIn(
            "WHERE member_id = :member_id "
            "AND lesson_package_id = :lesson_package_id",
            sql,
        )
        self.assertIn("status IN ('reserved', 'checked_in')", sql)
        self.assertIn("LIMIT 1 FOR UPDATE", sql)
        self.assertEqual(params, {"member_id": 10, "lesson_package_id": 50})


class RepoContractTest(unittest.TestCase):
    def test_repo_never_commits(self):
        """仓储对公开方法只调用会话的 execute，不提交、不回滚。"""
        repo = BookingRepository(_GuardSession([_Result(rows=[(1,)])]))

        try:
            repo.has_open_for_package(50, 10)
        except Exception:
            pass

        self.assertEqual(repo._session.extra_calls, [])

if __name__ == "__main__":
    unittest.main(verbosity=2)
