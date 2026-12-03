"""健身房卡权益仓储测试：聚合读取、筛选分页、资格集合、作废与来源。"""

from __future__ import annotations

import pathlib
import sys
import unittest
from datetime import date, datetime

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

from src.db.gym_card_repo import GymCardRepository  # noqa: E402
from src.errors import StorageError  # noqa: E402
from src.models.contracts import GymCardQuery  # noqa: E402

NAIVE = datetime(2026, 12, 3, 2, 0, 0)


def _root(**overrides):
    values = {
        "id": 5,
        "member_id": 7,
        "product_id": 3,
        "kind": "duration",
        "purchase_sale_item_id": 11,
        "gift_grant_id": None,
        "name": "月卡",
        "status": "active",
        "created_at": NAIVE,
        "updated_at": NAIVE,
    }
    values.update(overrides)
    return values


def _duration(**overrides):
    values = {
        "gym_card_id": 5,
        "member_id": 7,
        "kind": "duration",
        "valid_days": 30,
        "start_policy": "immediate",
        "valid_from": date(2026, 12, 1),
        "valid_until": date(2026, 12, 31),
    }
    values.update(overrides)
    return values


def _visit(**overrides):
    values = {
        "gym_card_id": 5,
        "member_id": 7,
        "kind": "visit",
        "total_entries": 10,
        "remaining_entries": 4,
    }
    values.update(overrides)
    return values


class _Result:
    def __init__(self, rows=None, scalar=None, rowcount=1):
        self._rows = rows or []
        self._scalar = scalar
        self.rowcount = rowcount

    def mappings(self):
        return self

    def all(self):
        return list(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None

    def scalar(self):
        return self._scalar


class _FakeSession:
    def __init__(self, responses=None):
        self.calls: list[tuple[str, dict | None]] = []
        self.responses = list(responses or [])

    def execute(self, statement, params=None):
        self.calls.append((str(statement), params))
        return self.responses.pop(0) if self.responses else _Result()


class GetTest(unittest.TestCase):
    def test_returns_root_and_duration_child(self):
        session = _FakeSession([_Result(rows=[_root()]), _Result(rows=[_duration()]), _Result()])
        aggregate = GymCardRepository(session).get(5)

        self.assertIsNotNone(aggregate)
        self.assertEqual(aggregate.card.id, 5)
        self.assertEqual(aggregate.duration.valid_days, 30)
        self.assertIsNone(aggregate.visit)
        self.assertEqual(aggregate.card.created_at.tzinfo.utcoffset(None).total_seconds(), 0)

    def test_missing_child_is_storage_error(self):
        session = _FakeSession([_Result(rows=[_root()]), _Result(), _Result()])
        with self.assertRaises(StorageError):
            GymCardRepository(session).get(5)

    def test_missing_root_returns_none(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(GymCardRepository(session).get(5))


class ListTest(unittest.TestCase):
    def _call(self, query=None, roots=None, durations=None, visits=None, total=1):
        session = _FakeSession(
            [
                _Result(scalar=total),
                _Result(rows=roots or [_root()]),
                _Result(rows=durations if durations is not None else [_duration()]),
                _Result(rows=visits or []),
            ]
        )
        aggregates, count = GymCardRepository(session).list(query or GymCardQuery())
        return session, aggregates, count

    def test_applies_member_status_and_origin_filters(self):
        query = GymCardQuery(member_id=7, status="active", origin_kind="gift")
        session, _, _ = self._call(query)

        count_sql, count_params = session.calls[0]
        self.assertIn("g.member_id = :member_id", count_sql)
        self.assertIn("g.status = :status", count_sql)
        self.assertIn("g.gift_grant_id IS NOT NULL", count_sql)
        self.assertEqual(count_params["member_id"], 7)

    def test_valid_on_and_expires_before_filters(self):
        query = GymCardQuery(
            valid_on=date(2026, 12, 3), expires_before=date(2027, 1, 1)
        )
        session, _, _ = self._call(query)
        sql, params = session.calls[0]

        self.assertIn("d.valid_from <= :valid_on", sql)
        self.assertIn("d.valid_until > :valid_on", sql)
        self.assertIn("v.remaining_entries > 0", sql)
        self.assertIn("d.valid_until <= :expires_before", sql)
        self.assertEqual(params["valid_on"], date(2026, 12, 3))

    def test_paging_uses_limit_and_offset(self):
        from src.models.contracts import PageRequest

        session, _, _ = self._call(GymCardQuery(paging=PageRequest(page=3, page_size=10)))
        _, params = session.calls[1]

        self.assertEqual(params["limit"], 10)
        self.assertEqual(params["offset"], 20)

    def test_batches_child_rows_for_page(self):
        session, aggregates, count = self._call(total=1)
        self.assertEqual(count, 1)
        self.assertEqual(len(aggregates), 1)
        self.assertIn("SELECT", session.calls[2][0])
        self.assertIn("WHERE gym_card_id IN (:id0)", session.calls[2][0])


class EligibleTest(unittest.TestCase):
    def test_returns_ids_in_ascending_order(self):
        session = _FakeSession([_Result(rows=[(5,), (9,)])])
        ids = GymCardRepository(session).list_eligible_ids(7, date(2026, 12, 3))

        self.assertEqual(ids, (5, 9))
        sql, params = session.calls[0]
        self.assertIn("g.status = 'active'", sql)
        self.assertIn("d.valid_from <= :business_date", sql)
        self.assertIn("ORDER BY g.id ASC", sql)
        self.assertEqual(params["business_date"], date(2026, 12, 3))


class StatusTest(unittest.TestCase):
    def test_set_status_writes_and_reads_back(self):
        session = _FakeSession([_Result(), _Result(rows=[_root(status="void")])])
        card = GymCardRepository(session).set_status(5, "void")

        self.assertEqual(card.status, "void")
        sql, params = session.calls[0]
        self.assertIn("UPDATE gym_cards SET status = :status", sql)
        self.assertEqual(params["status"], "void")

    def test_missing_after_update_is_storage_error(self):
        session = _FakeSession([_Result(), _Result()])
        with self.assertRaises(StorageError):
            GymCardRepository(session).set_status(5, "void")


class OriginsTest(unittest.TestCase):
    def test_maps_purchase_and_gift(self):
        rows = [
            {"gym_card_id": 5, "purchase_sale_item_id": 11, "purchase_order_id": 11, "gift_grant_id": None,
             "gift_rule_id": None, "trigger_order_id": None, "trigger_sale_item_id": None},
            {"gym_card_id": 6, "purchase_sale_item_id": None, "purchase_order_id": None, "gift_grant_id": 3,
             "gift_rule_id": 2, "trigger_order_id": 12, "trigger_sale_item_id": 21},
        ]
        session = _FakeSession([_Result(rows=rows)])
        origins = GymCardRepository(session).origins((5, 6))

        self.assertEqual(origins[5].sale_order_id, 11)
        self.assertEqual(origins[6].gift_grant_id, 3)
        self.assertEqual(origins[6].gift_rule_id, 2)
        self.assertEqual(origins[6].trigger_sale_order_id, 12)
        self.assertIn("FROM gym_cards g", session.calls[0][0])

    def test_empty_ids_skips_query(self):
        session = _FakeSession()
        self.assertEqual(GymCardRepository(session).origins(()), {})
        self.assertEqual(session.calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
