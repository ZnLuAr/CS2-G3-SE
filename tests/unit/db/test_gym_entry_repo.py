"""健身房入场仓储单元测试：SQL 形状、参数、来源互斥防御校验与会话使用约束。"""

from __future__ import annotations

import pathlib
import sys
import unittest
from datetime import date, datetime, timezone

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

from src.db.gym_entry_repo import GymEntryRepository  # noqa: E402
from src.errors import InvalidInputError  # noqa: E402
from src.models.gym_entry import EntryAggregate, GymEntry  # noqa: E402
from src.models.booking import Booking  # noqa: E402
from src.models.gym_card import DurationGymCard, VisitGymCard  # noqa: E402

NAIVE = datetime(2026, 12, 8, 3, 0, 0)
AWARE = datetime(2026, 12, 8, 3, 0, 0, tzinfo=timezone.utc)
DAY = date(2026, 12, 8)
FROM_DATE = date(2026, 1, 1)
UNTIL_DATE = date(2027, 1, 1)
BOOKED_NAIVE = datetime(2026, 12, 1, 9, 0, 0)


class _Result:
    def __init__(self, rows=None, scalar=None, lastrowid=None, rowcount=0) -> None:
        self._rows = rows or []
        self._scalar = scalar
        self.lastrowid = lastrowid
        self.rowcount = rowcount

    def mappings(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)

    def scalar_one(self):
        return self._scalar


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


def _entry_row(**overrides):
    values = {
        "id": 300, "member_id": 10, "source_kind": "visit_gym_card",
        "duration_gym_card_id": None, "visit_gym_card_id": 100, "booking_id": None,
        "business_date": DAY, "entered_at": NAIVE, "operator_id": 1,
    }
    values.update(overrides)
    return values


def _aggregate_row(**overrides):
    """get_by_booking 返回的关联行形状（三路来源列各留一份，未命中的为 None）。"""
    values = {
        "id": 301, "member_id": 10, "source_kind": "duration_gym_card",
        "duration_gym_card_id": 100, "visit_gym_card_id": None, "booking_id": None,
        "business_date": DAY, "entered_at": NAIVE, "operator_id": 1,
        "duration_member_id": 10, "duration_kind": "duration", "valid_days": 365,
        "start_policy": "immediate", "valid_from": FROM_DATE, "valid_until": UNTIL_DATE,
        "visit_member_id": None, "visit_kind": None, "total_entries": None,
        "remaining_entries": None,
        "booking_member_id": None, "session_id": None, "lesson_package_id": None,
        "booking_status": None, "booked_at": None, "checked_in_at": None,
        "closed_at": None, "booking_created_at": None, "booking_updated_at": None,
    }
    values.update(overrides)
    return values


def _visit_aggregate_row(**overrides):
    values = _aggregate_row(
        source_kind="visit_gym_card", duration_gym_card_id=None, visit_gym_card_id=101,
        duration_member_id=None, duration_kind=None, valid_days=None,
        start_policy=None, valid_from=None, valid_until=None,
        visit_member_id=10, visit_kind="visit", total_entries=10, remaining_entries=9,
    )
    values.update(overrides)
    return values


def _booking_aggregate_row(**overrides):
    values = _aggregate_row(
        source_kind="booking", duration_gym_card_id=None, booking_id=700,
        duration_member_id=None, duration_kind=None, valid_days=None,
        start_policy=None, valid_from=None, valid_until=None,
        booking_member_id=10, session_id=800, lesson_package_id=900,
        booking_status="reserved", booked_at=BOOKED_NAIVE,
        booking_created_at=BOOKED_NAIVE, booking_updated_at=BOOKED_NAIVE,
    )
    values.update(overrides)
    return values


class ConstructorTest(unittest.TestCase):
    def test_init_keeps_session(self):
        session = _FakeSession()
        repo = GymEntryRepository(session)

        self.assertIs(repo._session, session)
        self.assertEqual(session.calls, [])


class DayQueryTest(unittest.TestCase):
    def test_get_for_day_filters_by_member_and_date(self):
        session = _FakeSession([_Result(rows=[_entry_row()])])
        entry = GymEntryRepository(session).get_for_day(10, DAY)

        sql, params = session.calls[0]
        self.assertIn("FROM gym_entries", sql)
        self.assertIn("WHERE member_id = :member_id AND business_date = :business_date", sql)
        self.assertNotIn("FOR UPDATE", sql)
        self.assertEqual(params, {"member_id": 10, "business_date": DAY})
        self.assertIsInstance(entry, GymEntry)
        self.assertEqual(entry.id, 300)
        self.assertEqual(entry.visit_gym_card_id, 100)
        # 入场时刻补回 UTC 时区。
        self.assertIsNotNone(entry.entered_at.tzinfo)
        self.assertEqual(entry.entered_at.tzinfo.utcoffset(None).total_seconds(), 0)

    def test_get_for_day_returns_none_when_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(GymEntryRepository(session).get_for_day(10, DAY))

    def test_lock_for_day_appends_for_update(self):
        session = _FakeSession([_Result(rows=[_entry_row(id=301)])])
        entry = GymEntryRepository(session).lock_for_day(10, DAY)

        sql, params = session.calls[0]
        self.assertIn("WHERE member_id = :member_id AND business_date = :business_date", sql)
        self.assertTrue(sql.strip().endswith("FOR UPDATE"))
        self.assertEqual(params, {"member_id": 10, "business_date": DAY})
        self.assertEqual(entry.id, 301)

    def test_lock_for_day_returns_none_when_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(GymEntryRepository(session).lock_for_day(10, DAY))


class CreateTest(unittest.TestCase):
    def test_create_visit_source_inserts_and_reads_back(self):
        session = _FakeSession([
            _Result(lastrowid=300), _Result(rows=[_entry_row(id=300)]),
        ])
        entry = GymEntryRepository(session).create(
            member_id=10, source_kind="visit_gym_card",
            duration_gym_card_id=None, visit_gym_card_id=100, booking_id=None,
            business_date=DAY, entered_at=AWARE, operator_id=1,
        )

        sql, params = session.calls[0]
        self.assertIn("INSERT INTO gym_entries", sql)
        self.assertIn(
            "(member_id, source_kind, duration_gym_card_id, visit_gym_card_id, "
            "booking_id, business_date, entered_at, operator_id)",
            sql,
        )
        self.assertEqual(params["member_id"], 10)
        self.assertEqual(params["source_kind"], "visit_gym_card")
        self.assertIsNone(params["duration_gym_card_id"])
        self.assertEqual(params["visit_gym_card_id"], 100)
        self.assertIsNone(params["booking_id"])
        # 带时区 UTC 转成无时区 UTC 写入。
        self.assertEqual(params["entered_at"], NAIVE)
        self.assertEqual(params["operator_id"], 1)
        # 第二条调用是按自增主键回读。
        read_sql, read_params = session.calls[1]
        self.assertIn("WHERE id = :entry_id", read_sql)
        self.assertNotIn("FOR UPDATE", read_sql)
        self.assertEqual(read_params, {"entry_id": 300})
        self.assertEqual(entry.id, 300)

    def test_create_duration_source_fills_only_duration_id(self):
        session = _FakeSession([
            _Result(lastrowid=302),
            _Result(rows=[_entry_row(id=302, source_kind="duration_gym_card",
                                    duration_gym_card_id=100, visit_gym_card_id=None)]),
        ])
        entry = GymEntryRepository(session).create(
            member_id=10, source_kind="duration_gym_card",
            duration_gym_card_id=100, visit_gym_card_id=None, booking_id=None,
            business_date=DAY, entered_at=AWARE, operator_id=1,
        )

        params = session.calls[0][1]
        self.assertEqual(params["duration_gym_card_id"], 100)
        self.assertIsNone(params["visit_gym_card_id"])
        self.assertEqual(entry.duration_gym_card_id, 100)

    def test_create_booking_source_fills_only_booking_id(self):
        session = _FakeSession([
            _Result(lastrowid=303),
            _Result(rows=[_entry_row(id=303, source_kind="booking",
                                    visit_gym_card_id=None, booking_id=700)]),
        ])
        entry = GymEntryRepository(session).create(
            member_id=10, source_kind="booking",
            duration_gym_card_id=None, visit_gym_card_id=None, booking_id=700,
            business_date=DAY, entered_at=AWARE, operator_id=1,
        )

        params = session.calls[0][1]
        self.assertEqual(params["booking_id"], 700)
        self.assertIsNone(params["visit_gym_card_id"])

    def test_create_rejects_two_source_ids(self):
        session = _FakeSession()

        with self.assertRaises(InvalidInputError):
            GymEntryRepository(session).create(
                member_id=10, source_kind="visit_gym_card",
                duration_gym_card_id=100, visit_gym_card_id=101, booking_id=None,
                business_date=DAY, entered_at=AWARE, operator_id=1,
            )
        self.assertEqual(session.calls, [])

    def test_create_rejects_missing_source_id(self):
        session = _FakeSession()

        with self.assertRaises(InvalidInputError):
            GymEntryRepository(session).create(
                member_id=10, source_kind="booking",
                duration_gym_card_id=None, visit_gym_card_id=None, booking_id=None,
                business_date=DAY, entered_at=AWARE, operator_id=1,
            )

    def test_create_rejects_source_id_of_another_kind(self):
        """kind 与非空编号不配对同样拒绝；来源编号超出三路枚举也拒绝。"""
        session = _FakeSession()

        with self.assertRaises(InvalidInputError):
            GymEntryRepository(session).create(
                member_id=10, source_kind="duration_gym_card",
                duration_gym_card_id=None, visit_gym_card_id=101, booking_id=None,
                business_date=DAY, entered_at=AWARE, operator_id=1,
            )

        with self.assertRaises(InvalidInputError):
            GymEntryRepository(session).create(
                member_id=10, source_kind="no_such_kind",
                duration_gym_card_id=100, visit_gym_card_id=None, booking_id=None,
                business_date=DAY, entered_at=AWARE, operator_id=1,
            )
        self.assertEqual(session.calls, [])


class GetByIdTest(unittest.TestCase):
    def test_get_reads_by_primary_key(self):
        session = _FakeSession([_Result(rows=[_entry_row()])])
        entry = GymEntryRepository(session).get(300)

        sql, params = session.calls[0]
        self.assertIn("FROM gym_entries WHERE id = :entry_id", sql)
        self.assertNotIn("FOR UPDATE", sql)
        self.assertEqual(params, {"entry_id": 300})
        self.assertEqual(entry.source_kind, "visit_gym_card")

    def test_get_returns_none_when_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(GymEntryRepository(session).get(300))

    def test_lock_reads_by_primary_key_with_for_update(self):
        session = _FakeSession([_Result(rows=[_entry_row(id=304)])])
        entry = GymEntryRepository(session).lock(304)

        sql, params = session.calls[0]
        self.assertIn("FROM gym_entries WHERE id = :entry_id", sql)
        self.assertTrue(sql.strip().endswith("FOR UPDATE"))
        self.assertEqual(params, {"entry_id": 304})
        self.assertEqual(entry.id, 304)

    def test_lock_returns_none_when_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(GymEntryRepository(session).lock(300))


class ByBookingTest(unittest.TestCase):
    def test_get_by_booking_assembles_duration_aggregate(self):
        session = _FakeSession([_Result(rows=[_aggregate_row()])])
        aggregate = GymEntryRepository(session).get_by_booking(700)

        sql, params = session.calls[0]
        self.assertIn("FROM gym_entries e", sql)
        self.assertIn("LEFT JOIN duration_gym_cards d", sql)
        self.assertIn("WHERE e.booking_id = :booking_id", sql)
        self.assertNotIn("FOR UPDATE", sql)
        self.assertEqual(params, {"booking_id": 700})
        self.assertIsInstance(aggregate, EntryAggregate)
        self.assertIsNone(aggregate.visit_gym_card)
        self.assertIsNone(aggregate.booking)
        self.assertEqual(aggregate.duration_gym_card, DurationGymCard(
            gym_card_id=100, member_id=10, kind="duration", valid_days=365,
            start_policy="immediate", valid_from=FROM_DATE, valid_until=UNTIL_DATE,
        ))
        self.assertIsNotNone(aggregate.entry.entered_at.tzinfo)

    def test_get_by_booking_assembles_visit_aggregate(self):
        session = _FakeSession([_Result(rows=[_visit_aggregate_row()])])
        aggregate = GymEntryRepository(session).get_by_booking(700)

        self.assertIsNone(aggregate.duration_gym_card)
        self.assertEqual(aggregate.visit_gym_card, VisitGymCard(
            gym_card_id=101, member_id=10, kind="visit",
            total_entries=10, remaining_entries=9,
        ))

    def test_get_by_booking_assembles_booking_aggregate(self):
        session = _FakeSession([_Result(rows=[_booking_aggregate_row()])])
        aggregate = GymEntryRepository(session).get_by_booking(700)

        self.assertIsNone(aggregate.duration_gym_card)
        self.assertIsNone(aggregate.visit_gym_card)
        self.assertEqual(aggregate.booking, Booking(
            id=700, member_id=10, session_id=800, lesson_package_id=900,
            status="reserved", booked_at=BOOKED_NAIVE.replace(tzinfo=timezone.utc),
            checked_in_at=None, closed_at=None,
            created_at=BOOKED_NAIVE.replace(tzinfo=timezone.utc),
            updated_at=BOOKED_NAIVE.replace(tzinfo=timezone.utc),
        ))

    def test_get_by_booking_returns_none_when_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(GymEntryRepository(session).get_by_booking(700))

    def test_lock_by_booking_appends_for_update(self):
        session = _FakeSession([_Result(rows=[_booking_aggregate_row()])])
        aggregate = GymEntryRepository(session).lock_by_booking(700)

        sql = session.calls[0][0]
        self.assertIn("WHERE e.booking_id = :booking_id", sql)
        self.assertTrue(sql.strip().endswith("FOR UPDATE"))
        self.assertEqual(aggregate.booking.id, 700)

    def test_lock_by_booking_returns_none_when_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(GymEntryRepository(session).lock_by_booking(700))


class RepoContractTest(unittest.TestCase):
    def test_repo_never_commits(self):
        """仓储对全部公开方法都只调用会话的 execute，不提交、不回滚。"""
        repo = GymEntryRepository(_GuardSession())
        calls = (
            lambda: repo.get_for_day(10, DAY),
            lambda: repo.lock_for_day(10, DAY),
            lambda: repo.create(
                member_id=10, source_kind="visit_gym_card",
                duration_gym_card_id=None, visit_gym_card_id=100, booking_id=None,
                business_date=DAY, entered_at=AWARE, operator_id=1,
            ),
            lambda: repo.get(300),
            lambda: repo.lock(300),
            lambda: repo.get_by_booking(700),
            lambda: repo.lock_by_booking(700),
        )
        for call in calls:
            try:
                call()
            except Exception:
                pass

        self.assertEqual(repo._session.extra_calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
