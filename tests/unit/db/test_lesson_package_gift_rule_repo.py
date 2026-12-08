"""赠卡规则仓储单元测试：SQL 形状、参数、回读与时间时区。

本机未安装 sqlalchemy 时注入带标记的替身；断言取字面 SQL（statement.text / .sql），
不依赖 str(TextClause)——真实包下 str() 会编译语句。
"""

from __future__ import annotations

import pathlib
import sys
import unittest
from datetime import datetime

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

from src.db.lesson_package_gift_rule_repo import (  # noqa: E402
    LessonPackageGiftRuleRepository,
)
from src.errors import StorageError  # noqa: E402
from src.models.contracts import (  # noqa: E402
    LessonPackageGiftRuleInput,
    LessonPackageGiftRuleQuery,
    PageRequest,
)

NAIVE = datetime(2026, 12, 1, 4, 0, 0)


def _statement_text(statement) -> str:
    """取字面 SQL：真实 TextClause 用 .text，替身用 .sql，其余退回 str()。"""
    for attribute in ("text", "sql"):
        value = getattr(statement, attribute, None)
        if isinstance(value, str):
            return value
    return str(statement)


class _Result:
    def __init__(self, rows=None, scalar=None, lastrowid=None) -> None:
        self._rows = rows or []
        self._scalar = scalar
        self.lastrowid = lastrowid

    def mappings(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)

    def scalar_one(self):
        return self._scalar


def _row(**overrides):
    values = {
        "id": 7,
        "trigger_product_id": 3,
        "reward_gym_card_product_id": 5,
        "reward_quantity": 1,
        "activation_policy": "immediate",
        "version": 1,
        "is_active": 1,
        "active_trigger_product_id": 3,
        "created_at": NAIVE,
        "updated_at": NAIVE,
    }
    values.update(overrides)
    return values


class _FakeSession:
    def __init__(self, responses=None):
        self.calls: list[tuple[str, dict | None]] = []
        self.responses = list(responses or [])

    def execute(self, statement, params=None):
        self.calls.append((_statement_text(statement), params))
        return self.responses.pop(0) if self.responses else _Result()


def _input(**overrides):
    values = dict(
        trigger_product_id=3,
        reward_gym_card_product_id=5,
        reward_quantity=1,
        activation_policy="immediate",
    )
    values.update(overrides)
    return LessonPackageGiftRuleInput(**values)


def _query(**overrides):
    values = dict(
        trigger_product_id=None,
        reward_gym_card_product_id=None,
        is_active=None,
        paging=PageRequest(page=1, page_size=20),
    )
    values.update(overrides)
    return LessonPackageGiftRuleQuery(**values)


class GetTest(unittest.TestCase):
    def test_get_returns_none_when_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(LessonPackageGiftRuleRepository(session).get(7))

    def test_get_attaches_utc_and_normalizes_bool(self):
        session = _FakeSession([_Result(rows=[_row(is_active=1)])])
        rule = LessonPackageGiftRuleRepository(session).get(7)

        self.assertIsNotNone(rule.created_at.tzinfo)
        self.assertEqual(rule.created_at.utcoffset().total_seconds(), 0)
        self.assertIs(rule.is_active, True)
        self.assertEqual(rule.active_trigger_product_id, 3)

    def test_get_keeps_generated_column_none(self):
        session = _FakeSession([_Result(rows=[_row(is_active=0, active_trigger_product_id=None)])])
        rule = LessonPackageGiftRuleRepository(session).get(7)
        self.assertIsNone(rule.active_trigger_product_id)


class LockTest(unittest.TestCase):
    def test_lock_uses_for_update(self):
        session = _FakeSession([_Result(rows=[_row()])])
        LessonPackageGiftRuleRepository(session).lock(7)
        self.assertIn("FOR UPDATE", session.calls[0][0])


class ListTest(unittest.TestCase):
    def test_list_builds_filter_paging_and_sort(self):
        session = _FakeSession([_Result(scalar=3), _Result(rows=[_row()])])
        rows, total = LessonPackageGiftRuleRepository(session).list(
            LessonPackageGiftRuleQuery(
                trigger_product_id=3,
                reward_gym_card_product_id=5,
                is_active=True,
                paging=PageRequest(page=2, page_size=10),
            )
        )

        self.assertEqual(total, 3)
        self.assertEqual(len(rows), 1)
        count_sql, count_params = session.calls[0]
        self.assertIn("SELECT COUNT(*) FROM lesson_package_gift_rules", count_sql)
        self.assertIn("trigger_product_id = :trigger_product_id", count_sql)
        self.assertIn("reward_gym_card_product_id = :reward_gym_card_product_id", count_sql)
        self.assertIn("is_active = :is_active", count_sql)
        self.assertIn(" WHERE ", count_sql)
        page_sql, page_params = session.calls[1]
        self.assertIn(" WHERE ", page_sql)
        self.assertIn("ORDER BY trigger_product_id ASC, version DESC, id DESC", page_sql)
        self.assertIn("LIMIT :limit OFFSET :offset", page_sql)
        self.assertEqual(page_params["limit"], 10)
        self.assertEqual(page_params["offset"], 10)
        self.assertEqual(page_params["trigger_product_id"], 3)
        self.assertEqual(page_params["reward_gym_card_product_id"], 5)
        self.assertIs(page_params["is_active"], True)

    def test_list_without_filters_has_no_where(self):
        session = _FakeSession([_Result(scalar=0), _Result(rows=[])])
        LessonPackageGiftRuleRepository(session).list(LessonPackageGiftRuleQuery())
        self.assertNotIn("WHERE", session.calls[0][0])

    def test_list_empty_returns_empty_and_zero(self):
        session = _FakeSession([_Result(scalar=0), _Result(rows=[])])
        rows, total = LessonPackageGiftRuleRepository(session).list(
            LessonPackageGiftRuleQuery()
        )
        self.assertEqual((rows, total), ([], 0))


class LockVersionsTest(unittest.TestCase):
    def test_locks_all_versions_id_asc_for_update(self):
        rows = [_row(id=7), _row(id=9, version=2)]
        session = _FakeSession([_Result(rows=rows)])
        rules = LessonPackageGiftRuleRepository(session).lock_versions_for_trigger(3)

        self.assertEqual([rule.id for rule in rules], [7, 9])
        sql, params = session.calls[0]
        self.assertIn("WHERE trigger_product_id = :trigger_product_id", sql)
        self.assertIn("ORDER BY id ASC", sql)
        self.assertIn("FOR UPDATE", sql)
        self.assertEqual(params, {"trigger_product_id": 3})

    def test_returns_empty_list_when_missing(self):
        session = _FakeSession([_Result(rows=[])])
        self.assertEqual(
            LessonPackageGiftRuleRepository(session).lock_versions_for_trigger(3),
            [],
        )


class LockActiveTest(unittest.TestCase):
    def test_lock_active_for_trigger_uses_generated_column(self):
        session = _FakeSession([_Result(rows=[_row()])])
        rule = LessonPackageGiftRuleRepository(session).lock_active_for_trigger(3)

        self.assertEqual(rule.id, 7)
        sql, params = session.calls[0]
        self.assertIn("active_trigger_product_id = :trigger_product_id", sql)
        self.assertIn("FOR UPDATE", sql)
        self.assertEqual(params, {"trigger_product_id": 3})

    def test_lock_active_for_trigger_returns_none_when_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(LessonPackageGiftRuleRepository(session).lock_active_for_trigger(3))

    def test_lock_active_for_reward_filters_active(self):
        session = _FakeSession([_Result(rows=[_row()])])
        rules = LessonPackageGiftRuleRepository(session).lock_active_for_reward(5)

        self.assertEqual(len(rules), 1)
        sql, params = session.calls[0]
        self.assertIn("reward_gym_card_product_id = :reward_gym_card_product_id", sql)
        self.assertIn("is_active = TRUE", sql)
        self.assertIn("ORDER BY id ASC", sql)
        self.assertIn("FOR UPDATE", sql)
        self.assertEqual(params, {"reward_gym_card_product_id": 5})


class CreateVersionTest(unittest.TestCase):
    def test_inserts_columns_then_reads_back(self):
        session = _FakeSession([_Result(lastrowid=7), _Result(rows=[_row()])])
        rule = LessonPackageGiftRuleRepository(session).create_version(
            LessonPackageGiftRuleInput(
                trigger_product_id=3,
                reward_gym_card_product_id=5,
                reward_quantity=1,
                activation_policy="immediate",
            ),
            version=1,
            is_active=True,
        )

        self.assertEqual(rule.id, 7)
        self.assertTrue(rule.is_active)
        sql, params = session.calls[0]
        self.assertIn("INSERT INTO lesson_package_gift_rules", sql)
        self.assertNotIn("active_trigger_product_id", sql)
        self.assertNotIn("created_at", sql)
        self.assertNotIn("updated_at", sql)
        self.assertEqual(params["trigger_product_id"], 3)
        self.assertEqual(params["reward_gym_card_product_id"], 5)
        self.assertEqual(params["reward_quantity"], 1)
        self.assertEqual(params["activation_policy"], "immediate")
        self.assertEqual(params["version"], 1)
        self.assertIs(params["is_active"], True)
        self.assertIn("SELECT", session.calls[1][0])

    def test_raises_storage_error_without_row_id(self):
        session = _FakeSession([_Result(lastrowid=None)])
        with self.assertRaises(StorageError):
            LessonPackageGiftRuleRepository(session).create_version(
                LessonPackageGiftRuleInput(
                    trigger_product_id=3,
                    reward_gym_card_product_id=5,
                    reward_quantity=1,
                    activation_policy="immediate",
                ),
                version=1,
                is_active=True,
            )


class SetActiveTest(unittest.TestCase):
    def test_updates_single_column_and_reads_back_with_lock(self):
        session = _FakeSession([_Result(), _Result(rows=[_row(is_active=0)])])
        rule = LessonPackageGiftRuleRepository(session).set_active(7, False)

        self.assertFalse(rule.is_active)
        sql, params = session.calls[0]
        self.assertIn("SET is_active = :active", sql)
        self.assertEqual(params, {"rule_id": 7, "active": False})
        # 回读用主键锁定读：同值 UPDATE 后普通一致性读会带回事务快照里的旧状态。
        readback_sql = session.calls[1][0]
        self.assertIn("SELECT", readback_sql)
        self.assertIn("WHERE id = :rule_id", readback_sql)
        self.assertIn("FOR UPDATE", readback_sql)

    def test_raises_when_row_missing(self):
        session = _FakeSession([_Result(), _Result()])
        with self.assertRaises(StorageError):
            LessonPackageGiftRuleRepository(session).set_active(7, False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
