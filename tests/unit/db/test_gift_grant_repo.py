"""赠送记录仓储单元测试：快照展开、排序与赠卡聚合装载。"""

from __future__ import annotations

import pathlib
import sys
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal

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

from src.db.gift_grant_repo import GiftGrantRepository  # noqa: E402
from src.errors import StorageError  # noqa: E402
from src.models.contracts import (  # noqa: E402
    GiftRuleSnapshot,
    RewardGymCardProductSnapshot,
)
from src.models.gift_grant import GiftGrant, GiftGrantAggregate  # noqa: E402

NOW = datetime(2026, 12, 8, 3, 0, 0, tzinfo=timezone.utc)
NAIVE = datetime(2026, 12, 8, 3, 0, 0)
FROM_DATE = date(2026, 12, 8)
UNTIL_DATE = date(2027, 1, 7)

RULE = GiftRuleSnapshot(
    gift_rule_id=2, reward_gym_card_product_id=8, version=1,
    activation_policy="append",
)
REWARD = RewardGymCardProductSnapshot(product_name="赠卡", valid_days=30)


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


def _grant_row(**overrides):
    values = {
        "id": 300, "trigger_sale_item_id": 501, "trigger_product_id": 4,
        "gift_rule_id": 2, "member_id": 10, "reward_gym_card_product_id": 8,
        "gift_rule_version": 1, "activation_policy": "append",
        "reward_product_name": "赠卡", "reward_valid_days": 30,
        "sequence": 1, "granted_at": NAIVE, "created_at": NAIVE,
    }
    values.update(overrides)
    return values


def _card_aggregate_row(**overrides):
    values = {
        "id": 101, "member_id": 10, "product_id": 8, "kind": "duration",
        "purchase_sale_item_id": None, "gift_grant_id": 300, "name": "赠卡",
        "status": "active", "created_at": NAIVE, "updated_at": NAIVE,
        "d_gym_card_id": 101, "valid_days": 30, "start_policy": "append",
        "valid_from": FROM_DATE, "valid_until": UNTIL_DATE,
        "v_gym_card_id": None, "total_entries": None, "remaining_entries": None,
        "purchase_sale_order_id": None,
        "trigger_sale_item_id": 501, "gift_rule_id": 2, "trigger_sale_order_id": 900,
    }
    values.update(overrides)
    return values


class CreateTest(unittest.TestCase):
    def test_create_expands_snapshots_and_reads_back(self):
        session = _FakeSession([
            _Result(lastrowid=300), _Result(rows=[_grant_row()]),
        ])
        grant = GiftGrantRepository(session).create(
            trigger_sale_item_id=501, member_id=10, trigger_product_id=4,
            gift_rule_snapshot=RULE, reward_product_snapshot=REWARD,
            sequence=1, granted_at=NOW,
        )

        self.assertIsInstance(grant, GiftGrant)
        self.assertEqual(grant.id, 300)
        insert_sql, params = session.calls[0]
        self.assertIn("INSERT INTO gift_grants", insert_sql)
        # 快照逐列展开成独立参数，不写奖励卡编号（卡行以 gift_grant_id 回指）。
        self.assertNotIn("reward_gym_card_id", insert_sql)
        self.assertEqual(params["trigger_sale_item_id"], 501)
        self.assertEqual(params["member_id"], 10)
        self.assertEqual(params["trigger_product_id"], 4)
        self.assertEqual(params["gift_rule_id"], RULE.gift_rule_id)
        self.assertEqual(params["reward_gym_card_product_id"], 8)
        self.assertEqual(params["gift_rule_version"], RULE.version)
        self.assertEqual(params["activation_policy"], "append")
        self.assertEqual(params["reward_product_name"], "赠卡")
        self.assertEqual(params["reward_valid_days"], 30)
        self.assertEqual(params["sequence"], 1)
        # granted_at 写入前换算为 UTC 去时区。
        self.assertEqual(params["granted_at"], datetime(2026, 12, 8, 3, 0, 0))
        # 读出的时刻补回 UTC 时区。
        self.assertIsNotNone(grant.granted_at.tzinfo)
        self.assertIsNotNone(grant.created_at.tzinfo)

    def test_create_raises_storage_error_without_lastrowid(self):
        session = _FakeSession([_Result(lastrowid=None)])

        with self.assertRaises(StorageError):
            GiftGrantRepository(session).create(
                trigger_sale_item_id=501, member_id=10, trigger_product_id=4,
                gift_rule_snapshot=RULE, reward_product_snapshot=REWARD,
                sequence=1, granted_at=NOW,
            )


class ListForSaleItemTest(unittest.TestCase):
    def test_orders_by_sequence_then_id(self):
        session = _FakeSession([
            _Result(rows=[_grant_row(), _grant_row(id=301, sequence=2)]),
        ])
        grants = GiftGrantRepository(session).list_for_sale_item(501)

        self.assertEqual([grant.id for grant in grants], [300, 301])
        sql, params = session.calls[0]
        self.assertIn("FROM gift_grants", sql)
        self.assertIn("WHERE trigger_sale_item_id = :sale_item_id", sql)
        self.assertIn("ORDER BY sequence, id", sql)
        self.assertEqual(params, {"sale_item_id": 501})


class GetWithCardTest(unittest.TestCase):
    def test_returns_aggregate_with_card(self):
        session = _FakeSession([
            _Result(rows=[_grant_row()]),
            _Result(rows=[_card_aggregate_row()]),
        ])
        aggregate = GiftGrantRepository(session).get_with_card(300)

        self.assertIsInstance(aggregate, GiftGrantAggregate)
        self.assertEqual(aggregate.grant.id, 300)
        self.assertEqual(aggregate.gym_card.card.gift_grant_id, 300)
        card_sql, card_params = session.calls[1]
        self.assertIn("FROM gym_cards gc", card_sql)
        self.assertIn("WHERE gc.gift_grant_id = :grant_id", card_sql)
        self.assertEqual(card_params, {"grant_id": 300})

    def test_missing_grant_returns_none(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(GiftGrantRepository(session).get_with_card(300))

    def test_missing_card_raises_storage_error(self):
        session = _FakeSession([_Result(rows=[_grant_row()]), _Result()])

        with self.assertRaises(StorageError):
            GiftGrantRepository(session).get_with_card(300)


class RepoContractTest(unittest.TestCase):
    def test_repo_never_commits(self):
        """仓储对全部公开方法都只调用会话的 execute，不提交、不回滚。"""
        repo = GiftGrantRepository(_GuardSession([
            _Result(lastrowid=300), _Result(rows=[_grant_row()]),
            _Result(rows=[_grant_row()]), _Result(rows=[_card_aggregate_row()]),
            _Result(),
        ]))
        calls = (
            lambda: repo.create(
                trigger_sale_item_id=501, member_id=10, trigger_product_id=4,
                gift_rule_snapshot=RULE, reward_product_snapshot=REWARD,
                sequence=1, granted_at=NOW,
            ),
            lambda: repo.list_for_sale_item(501),
            lambda: repo.get_with_card(300),
        )
        for call in calls:
            try:
                call()
            except Exception:
                pass

        self.assertEqual(repo._session.extra_calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
