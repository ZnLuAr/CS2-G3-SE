"""健身房卡仓储单元测试：SQL 形状、参数、装配映射与会话使用约束。"""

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
from src.errors import GymCardNotEligible, StorageError  # noqa: E402
from src.models.contracts import (  # noqa: E402
    GiftedDurationGymCardCreate,
    GiftedGymCardOriginView,
    GymCardQuery,
    PageRequest,
    PurchasedDurationGymCardCreate,
    PurchasedGymCardOriginView,
    PurchasedVisitGymCardCreate,
)
from src.models.gym_card import DurationGymCard, GymCardAggregate, VisitGymCard  # noqa: E402

NAIVE = datetime(2026, 11, 30, 3, 0, 0)
FROM_DATE = date(2026, 1, 1)
UNTIL_DATE = date(2027, 1, 1)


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


def _root_row(**overrides):
    values = {
        "id": 100, "member_id": 10, "product_id": 7, "kind": "duration",
        "purchase_sale_item_id": 500, "gift_grant_id": None, "name": "年卡",
        "status": "active", "created_at": NAIVE, "updated_at": NAIVE,
    }
    values.update(overrides)
    return values


def _aggregate_row(**overrides):
    values = {
        **_root_row(),
        "d_gym_card_id": 100, "valid_days": 365, "start_policy": "immediate",
        "valid_from": FROM_DATE, "valid_until": UNTIL_DATE,
        "v_gym_card_id": None, "total_entries": None, "remaining_entries": None,
        "purchase_sale_order_id": 900,
        "trigger_sale_item_id": None, "gift_rule_id": None, "trigger_sale_order_id": None,
    }
    values.update(overrides)
    return values


def _gift_aggregate_row(**overrides):
    values = _aggregate_row(
        purchase_sale_item_id=None, gift_grant_id=300, purchase_sale_order_id=None,
        trigger_sale_item_id=501, gift_rule_id=2, trigger_sale_order_id=901,
    )
    values.update(overrides)
    return values


def _visit_aggregate_row(**overrides):
    values = _aggregate_row(
        kind="visit", purchase_sale_item_id=502,
        d_gym_card_id=None, valid_days=None, start_policy=None,
        valid_from=None, valid_until=None,
        v_gym_card_id=100, total_entries=10, remaining_entries=9,
    )
    values.update(overrides)
    return values


def _duration_child_row(**overrides):
    """lock_duration / lock_member 返回的子表行形状。"""
    values = {
        "gym_card_id": 100, "member_id": 10, "kind": "duration",
        "valid_days": 365, "start_policy": "immediate",
        "valid_from": FROM_DATE, "valid_until": UNTIL_DATE,
    }
    values.update(overrides)
    return values


def _visit_child_row(**overrides):
    """lock_visit 返回的子表行形状。"""
    values = {
        "gym_card_id": 100, "member_id": 10, "kind": "visit",
        "total_entries": 10, "remaining_entries": 9,
    }
    values.update(overrides)
    return values


def _duration_create(**overrides):
    values = dict(
        member_id=10, product_id=7, purchase_sale_item_id=500, name="年卡",
        valid_days=365, start_policy="immediate",
        valid_from=FROM_DATE, valid_until=UNTIL_DATE, status="active",
    )
    values.update(overrides)
    return PurchasedDurationGymCardCreate(**values)


def _visit_create(**overrides):
    values = dict(
        member_id=10, product_id=9, purchase_sale_item_id=502, name="十次卡",
        total_entries=10, remaining_entries=10, status="active",
    )
    values.update(overrides)
    return PurchasedVisitGymCardCreate(**values)


def _gift_create(**overrides):
    values = dict(
        member_id=10, product_id=8, gift_grant_id=300, name="赠卡",
        valid_days=30, start_policy="append",
        valid_from=FROM_DATE, valid_until=date(2026, 1, 31), status="active",
    )
    values.update(overrides)
    return GiftedDurationGymCardCreate(**values)


class ConstructorTest(unittest.TestCase):
    def test_init_keeps_session(self):
        session = _FakeSession()
        repo = GymCardRepository(session)

        self.assertIs(repo._session, session)
        self.assertEqual(session.calls, [])


class CreateTest(unittest.TestCase):
    def test_create_purchased_duration_writes_root_then_child(self):
        session = _FakeSession([
            _Result(lastrowid=100), _Result(), _Result(rows=[_aggregate_row()]),
        ])
        aggregate = GymCardRepository(session).create_purchased_duration(
            _duration_create()
        )

        self.assertIsInstance(aggregate, GymCardAggregate)
        # 两条 INSERT 先根后子（子表复合外键指向根表）；kind 与 NULL 来源列是字面量。
        root_sql, root_params = session.calls[0]
        self.assertIn("INSERT INTO gym_cards", root_sql)
        self.assertIn("'duration'", root_sql)
        self.assertIn("NULL", root_sql)
        self.assertEqual(root_params["member_id"], 10)
        self.assertEqual(root_params["purchase_sale_item_id"], 500)
        self.assertEqual(root_params["status"], "active")
        child_sql, child_params = session.calls[1]
        self.assertIn("INSERT INTO duration_gym_cards", child_sql)
        self.assertEqual(child_params["gym_card_id"], 100)
        self.assertEqual(child_params["valid_days"], 365)
        self.assertEqual(child_params["start_policy"], "immediate")
        # 第三条调用是 get 的来源 JOIN 回读。
        self.assertIn("LEFT JOIN sale_items", session.calls[2][0])

    def test_create_purchased_visit_writes_child_entries(self):
        session = _FakeSession([
            _Result(lastrowid=101), _Result(), _Result(rows=[_visit_aggregate_row(id=101)]),
        ])
        aggregate = GymCardRepository(session).create_purchased_visit(_visit_create())

        self.assertIsInstance(aggregate, GymCardAggregate)
        root_sql, root_params = session.calls[0]
        self.assertIn("'visit'", root_sql)
        self.assertIn("NULL", root_sql)
        self.assertEqual(root_params["purchase_sale_item_id"], 502)
        child_sql, child_params = session.calls[1]
        self.assertIn("INSERT INTO visit_gym_cards", child_sql)
        self.assertEqual(child_params["gym_card_id"], 101)
        self.assertEqual(child_params["total_entries"], 10)
        self.assertEqual(child_params["remaining_entries"], 10)

    def test_create_gifted_duration_sets_gift_origin(self):
        session = _FakeSession([
            _Result(lastrowid=102), _Result(),
            _Result(rows=[_gift_aggregate_row(id=102)]),
        ])
        aggregate = GymCardRepository(session).create_gifted_duration(_gift_create())

        self.assertIsInstance(aggregate, GymCardAggregate)
        root_sql, root_params = session.calls[0]
        self.assertIn("'duration'", root_sql)
        self.assertIn("NULL", root_sql)
        # 赠送列作为参数写入，购买列写死 NULL 字面量。
        self.assertEqual(root_params["gift_grant_id"], 300)
        self.assertNotIn("purchase_sale_item_id", (root_params or {}))

    def test_reads_back_aggregate_after_create(self):
        session = _FakeSession([
            _Result(lastrowid=100), _Result(), _Result(rows=[_aggregate_row()]),
        ])
        aggregate = GymCardRepository(session).create_purchased_duration(
            _duration_create()
        )

        # 回读走 get 的同一条 JOIN，带完整来源。
        read_sql = session.calls[2][0]
        self.assertIn("LEFT JOIN gift_grants", read_sql)
        self.assertIn("LEFT JOIN sale_items", read_sql)
        self.assertEqual(
            aggregate.origin,
            PurchasedGymCardOriginView(sale_order_id=900, sale_item_id=500),
        )


class AggregateTest(unittest.TestCase):
    def test_get_assembles_duration_aggregate(self):
        session = _FakeSession([_Result(rows=[_aggregate_row()])])
        aggregate = GymCardRepository(session).get(100)

        self.assertIsInstance(aggregate.card, object)
        self.assertEqual(aggregate.card.id, 100)
        self.assertIsNone(aggregate.visit)
        self.assertEqual(aggregate.duration, DurationGymCard(
            gym_card_id=100, member_id=10, kind="duration", valid_days=365,
            start_policy="immediate", valid_from=FROM_DATE, valid_until=UNTIL_DATE,
        ))
        self.assertEqual(
            aggregate.origin,
            PurchasedGymCardOriginView(sale_order_id=900, sale_item_id=500),
        )
        # 时间列补回 UTC 时区。
        self.assertIsNotNone(aggregate.card.created_at.tzinfo)
        self.assertEqual(aggregate.card.created_at.tzinfo.utcoffset(None).total_seconds(), 0)

    def test_get_assembles_gift_origin(self):
        session = _FakeSession([_Result(rows=[_gift_aggregate_row()])])
        aggregate = GymCardRepository(session).get(100)

        self.assertEqual(aggregate.origin, GiftedGymCardOriginView(
            gift_grant_id=300, trigger_sale_order_id=901,
            trigger_sale_item_id=501, gift_rule_id=2,
        ))

    def test_get_assembles_visit_aggregate(self):
        session = _FakeSession([_Result(rows=[_visit_aggregate_row()])])
        aggregate = GymCardRepository(session).get(100)

        self.assertIsNone(aggregate.duration)
        self.assertEqual(aggregate.visit, VisitGymCard(
            gym_card_id=100, member_id=10, kind="visit",
            total_entries=10, remaining_entries=9,
        ))
        self.assertEqual(
            aggregate.origin,
            PurchasedGymCardOriginView(sale_order_id=900, sale_item_id=502),
        )

    def test_get_returns_none_when_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(GymCardRepository(session).get(100))

    def test_get_raises_storage_error_when_child_missing(self):
        """根行存在但 kind 对应子表缺失，视为持久化完整性错误。"""
        session = _FakeSession([_Result(rows=[_aggregate_row(d_gym_card_id=None)])])

        with self.assertRaises(StorageError):
            GymCardRepository(session).get(100)

    def test_get_raises_storage_error_when_origin_missing(self):
        """购买来源列未配对、赠送来源列缺失，分别抛对应的 StorageError。"""
        session = _FakeSession([_Result(rows=[_aggregate_row(purchase_sale_order_id=None)])])
        with self.assertRaises(StorageError):
            GymCardRepository(session).get(100)

        session = _FakeSession([_Result(rows=[_gift_aggregate_row(gift_rule_id=None)])])
        with self.assertRaises(StorageError):
            GymCardRepository(session).get(100)


class LockTest(unittest.TestCase):
    def test_lock_uses_for_update_on_root(self):
        session = _FakeSession([_Result(rows=[_root_row()])])
        locked = GymCardRepository(session).lock(100)

        sql = session.calls[0][0]
        self.assertIn("FROM gym_cards WHERE id = :gym_card_id", sql)
        self.assertIn("FOR UPDATE", sql)
        self.assertNotIn("JOIN", sql)
        self.assertEqual(locked.id, 100)

    def test_lock_returns_none_when_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(GymCardRepository(session).lock(100))

    def test_lock_duration_uses_for_update_on_child(self):
        session = _FakeSession([_Result(rows=[_duration_child_row()])])
        locked = GymCardRepository(session).lock_duration(100)

        sql = session.calls[0][0]
        self.assertIn("FROM duration_gym_cards", sql)
        self.assertIn("FOR UPDATE", sql)
        self.assertEqual(locked.valid_until, UNTIL_DATE)

    def test_lock_visit_uses_for_update_on_child(self):
        session = _FakeSession([_Result(rows=[_visit_child_row()])])
        locked = GymCardRepository(session).lock_visit(100)

        sql = session.calls[0][0]
        self.assertIn("FROM visit_gym_cards", sql)
        self.assertIn("FOR UPDATE", sql)
        self.assertEqual(locked.remaining_entries, 9)

    def test_lock_member_duration_cards_filters_active_and_orders_by_id(self):
        second = _duration_child_row(gym_card_id=102, valid_from=date(2027, 1, 1),
                                     valid_until=date(2027, 2, 1))
        session = _FakeSession([
            _Result(rows=[_duration_child_row(gym_card_id=101), second]),
        ])
        cards = GymCardRepository(session).lock_member_duration_cards_affecting_start(10)

        sql = session.calls[0][0]
        self.assertIn("gc.status = 'active'", sql)
        self.assertIn("ORDER BY d.gym_card_id ASC", sql)
        self.assertIn("FOR UPDATE", sql)
        self.assertEqual([card.gym_card_id for card in cards], [101, 102])
        self.assertTrue(all(isinstance(card, DurationGymCard) for card in cards))

    def test_latest_term_end_locked_orders_desc_and_limits_one(self):
        session = _FakeSession([_Result(rows=[{"valid_until": UNTIL_DATE}])])
        latest = GymCardRepository(session).latest_term_end_locked(10)

        sql = session.calls[0][0]
        self.assertIn("ORDER BY d.valid_until DESC", sql)
        self.assertIn("LIMIT 1", sql)
        self.assertIn("FOR UPDATE", sql)
        self.assertEqual(latest, UNTIL_DATE)

    def test_latest_term_end_locked_returns_none_when_no_card(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(GymCardRepository(session).latest_term_end_locked(10))


class DecrementTest(unittest.TestCase):
    def test_decrement_updates_and_returns_row(self):
        session = _FakeSession([
            _Result(rowcount=1), _Result(rows=[_visit_child_row(remaining_entries=9)]),
        ])
        card = GymCardRepository(session).decrement_visit_entry(100)

        update_sql, update_params = session.calls[0]
        self.assertIn("remaining_entries = remaining_entries - 1", update_sql)
        self.assertIn("remaining_entries > 0", update_sql)
        self.assertEqual(update_params, {"gym_card_id": 100})
        # 命中后以锁定当前读回读，返回扣减后的整行。
        self.assertIn("FOR UPDATE", session.calls[1][0])
        self.assertEqual(card.remaining_entries, 9)

    def test_decrement_raises_gym_card_not_eligible_when_missed(self):
        """余额为 0 时条件未命中，按合同映射为 GymCardNotEligible 且消息不含敏感值。"""
        session = _FakeSession([_Result(rowcount=0)])

        with self.assertRaises(GymCardNotEligible) as ctx:
            GymCardRepository(session).decrement_visit_entry(100)

        self.assertEqual(str(ctx.exception), "次卡余额不足")
        self.assertEqual(len(session.calls), 1)

    def test_decrement_raises_storage_error_when_row_missing(self):
        """条件更新命中但回读无行，视为持久化完整性错误。"""
        session = _FakeSession([_Result(rowcount=1), _Result()])

        with self.assertRaises(StorageError):
            GymCardRepository(session).decrement_visit_entry(100)


class ListTest(unittest.TestCase):
    def test_list_builds_filters_paging_and_sort(self):
        session = _FakeSession([_Result(scalar=5), _Result(rows=[_aggregate_row()])])
        rows, total = GymCardRepository(session).list(GymCardQuery(
            member_id=10, kind="duration", status="active", origin_kind="purchase",
            valid_on=date(2026, 6, 1), expires_before=date(2027, 6, 1),
            paging=PageRequest(page=2, page_size=20),
        ))

        self.assertEqual(total, 5)
        self.assertEqual(len(rows), 1)
        count_sql, count_params = session.calls[0]
        self.assertIn("SELECT COUNT(*) FROM gym_cards gc", count_sql)
        self.assertIn("gc.member_id = :member_id", count_sql)
        self.assertIn("gc.kind = :kind", count_sql)
        self.assertIn("gc.status = :status", count_sql)
        self.assertIn("gc.purchase_sale_item_id IS NOT NULL", count_sql)
        self.assertIn(
            "(gc.kind = 'visit' OR (d.valid_from <= :valid_on AND d.valid_until > :valid_on))",
            count_sql,
        )
        self.assertIn("d.valid_until < :expires_before", count_sql)
        self.assertEqual(count_params["valid_on"], date(2026, 6, 1))
        self.assertEqual(count_params["expires_before"], date(2027, 6, 1))
        page_sql, page_params = session.calls[1]
        self.assertIn("LEFT JOIN sale_items", page_sql)
        self.assertIn("ORDER BY gc.id ASC", page_sql)
        self.assertIn("LIMIT :limit OFFSET :offset", page_sql)
        self.assertEqual(page_params["limit"], 20)
        self.assertEqual(page_params["offset"], 20)

    def test_list_origin_gift_filters_on_grant_column(self):
        session = _FakeSession([_Result(scalar=0), _Result(rows=[])])
        GymCardRepository(session).list(GymCardQuery(origin_kind="gift"))

        self.assertIn("gc.gift_grant_id IS NOT NULL", session.calls[0][0])

    def test_list_counts_with_same_filters(self):
        """COUNT 与页面查询使用同一 WHERE 片段（合同 12.9.1）。"""
        session = _FakeSession([_Result(scalar=1), _Result(rows=[_aggregate_row()])])
        GymCardRepository(session).list(GymCardQuery(member_id=10, status="void"))

        count_sql, _ = session.calls[0]
        page_sql, _ = session.calls[1]
        count_where = count_sql[count_sql.index(" WHERE "):]
        self.assertIn(count_where, page_sql)

    def test_list_without_filters_has_no_where(self):
        session = _FakeSession([_Result(scalar=0), _Result(rows=[])])
        rows, total = GymCardRepository(session).list(GymCardQuery())

        self.assertEqual((rows, total), ([], 0))
        self.assertNotIn(" WHERE ", session.calls[0][0])


class EligibleTest(unittest.TestCase):
    def test_list_eligible_ids_unions_duration_and_visit(self):
        session = _FakeSession([_Result(rows=[{"card_id": 100}, {"card_id": 103}])])
        ids = GymCardRepository(session).list_eligible_ids(10, date(2026, 6, 1))

        self.assertEqual(ids, (100, 103))
        self.assertIsInstance(ids, tuple)
        sql = session.calls[0][0]
        self.assertIn("UNION", sql)
        self.assertIn("d.valid_from <= :business_date AND d.valid_until > :business_date", sql)
        self.assertIn("v.remaining_entries > 0", sql)
        self.assertEqual(sql.count("gc.status = 'active'"), 2)
        self.assertIn("ORDER BY card_id", sql)
        self.assertEqual(session.calls[0][1], {"member_id": 10, "business_date": date(2026, 6, 1)})

    def test_list_eligible_ids_returns_empty_tuple(self):
        session = _FakeSession([_Result()])
        self.assertEqual(GymCardRepository(session).list_eligible_ids(10, date(2026, 6, 1)), ())


class SetStatusTest(unittest.TestCase):
    def test_set_status_updates_and_reads_back(self):
        session = _FakeSession([_Result(), _Result(rows=[_root_row(status="void")])])
        updated = GymCardRepository(session).set_status(100, "void")

        update_sql, update_params = session.calls[0]
        self.assertIn("UPDATE gym_cards SET status = :status WHERE id = :gym_card_id", update_sql)
        # 不带当前状态条件：幂等由服务在锁定复核后决定是否调用。
        self.assertEqual(update_params, {"gym_card_id": 100, "status": "void"})
        self.assertIn("FOR UPDATE", session.calls[1][0])
        self.assertEqual(updated.status, "void")

    def test_set_status_raises_storage_error_when_missing(self):
        session = _FakeSession([_Result(), _Result()])

        with self.assertRaises(StorageError):
            GymCardRepository(session).set_status(100, "void")


class RepoContractTest(unittest.TestCase):
    def test_repo_never_commits(self):
        """仓储对全部公开方法都只调用会话的 execute，不提交、不回滚。"""
        repo = GymCardRepository(_GuardSession())
        calls = (
            lambda: repo.create_purchased_duration(_duration_create()),
            lambda: repo.create_purchased_visit(_visit_create()),
            lambda: repo.create_gifted_duration(_gift_create()),
            lambda: repo.get(100),
            lambda: repo.lock(100),
            lambda: repo.lock_duration(100),
            lambda: repo.lock_visit(100),
            lambda: repo.lock_member_duration_cards_affecting_start(10),
            lambda: repo.latest_term_end_locked(10),
            lambda: repo.decrement_visit_entry(100),
            lambda: repo.list(GymCardQuery()),
            lambda: repo.list_eligible_ids(10, date(2026, 6, 1)),
            lambda: repo.set_status(100, "void"),
        )
        for call in calls:
            try:
                call()
            except Exception:
                pass

        self.assertEqual(repo._session.extra_calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
