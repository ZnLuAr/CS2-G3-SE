"""健身房卡产品仓储单元测试：SQL 形状、参数、批量读取与时间时区。"""

from __future__ import annotations

import sys
import types
import unittest
from datetime import datetime
from decimal import Decimal


import pathlib
import sys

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

from src.db.gym_card_product_repo import GymCardProductRepository  # noqa: E402
from src.errors import StorageError  # noqa: E402
from src.models.contracts import (  # noqa: E402
    DurationGymCardProductTerms,
    NamedQuery,
    PageRequest,
    VisitGymCardProductTerms,
)

NAIVE = datetime(2026, 11, 30, 3, 0, 0)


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


def _product_row(**overrides):
    values = {
        "id": 7,
        "kind": "duration",
        "name": "年卡",
        "price": Decimal("1999.00"),
        "is_sale_enabled": 1,
        "created_at": NAIVE,
        "updated_at": NAIVE,
    }
    values.update(overrides)
    return values


def _duration_row(**overrides):
    values = {
        "product_id": 7,
        "kind": "duration",
        "valid_days": 365,
        "start_policy": "immediate",
        "is_gift_enabled": 1,
    }
    values.update(overrides)
    return values


def _visit_row(**overrides):
    values = {"product_id": 7, "kind": "visit", "total_entries": 10}
    values.update(overrides)
    return values


class _FakeSession:
    def __init__(self, responses=None):
        self.calls: list[tuple[str, dict | None]] = []
        self.responses = list(responses or [])

    def execute(self, statement, params=None):
        self.calls.append((_statement_text(statement), params))
        return self.responses.pop(0) if self.responses else _Result()


def _statement_text(statement) -> str:
    """取字面 SQL：真实 TextClause 用 .text，替身用 .sql，其余退回 str()。

    真实 SQLAlchemy 的 str(TextClause) 会编译语句，expanding 参数被替换成
    __[POSTCOMPILE_ids]，因此断言不能依赖 str()。
    """
    for attribute in ("text", "sql"):
        value = getattr(statement, attribute, None)
        if isinstance(value, str):
            return value
    return str(statement)


def _duration_terms(**overrides):
    values = dict(
        kind="duration", name="年卡", price=Decimal("1999.00"), valid_days=365, start_policy="immediate"
    )
    values.update(overrides)
    return DurationGymCardProductTerms(**values)


def _visit_terms(**overrides):
    values = dict(kind="visit", name="十次卡", price=Decimal("500.00"), total_entries=10)
    values.update(overrides)
    return VisitGymCardProductTerms(**values)


class CreateTest(unittest.TestCase):
    def test_create_duration_writes_root_then_child(self):
        session = _FakeSession(
            [_Result(lastrowid=7), _Result(), _Result(rows=[_duration_row()])]
        )
        product = GymCardProductRepository(session).create_duration(_duration_terms())

        self.assertEqual(product.product_id, 7)
        self.assertEqual(product.valid_days, 365)
        root_sql, root_params = session.calls[0]
        self.assertIn("INSERT INTO gym_card_products", root_sql)
        self.assertEqual(root_params["kind"], "duration")
        self.assertEqual(root_params["price"], Decimal("1999.00"))
        child_sql, child_params = session.calls[1]
        self.assertIn("INSERT INTO duration_gym_card_products", child_sql)
        self.assertEqual(child_params["valid_days"], 365)
        self.assertEqual(child_params["start_policy"], "immediate")
        self.assertIn("SELECT", session.calls[2][0])

    def test_create_visit_writes_child_entries(self):
        session = _FakeSession(
            [_Result(lastrowid=9), _Result(), _Result(rows=[_visit_row(product_id=9)])]
        )
        product = GymCardProductRepository(session).create_visit(_visit_terms())

        self.assertEqual(product.total_entries, 10)
        self.assertIn("INSERT INTO visit_gym_card_products", session.calls[1][0])
        self.assertEqual(session.calls[1][1]["total_entries"], 10)


class UpdateTest(unittest.TestCase):
    def test_update_duration_touches_root_and_child(self):
        session = _FakeSession(
            [
                _Result(),
                _Result(),
                _Result(rows=[_duration_row(valid_days=400)]),
            ]
        )
        updated = GymCardProductRepository(session).update_duration_terms(
            7, _duration_terms(name="年卡 2027", valid_days=400)
        )

        self.assertEqual(updated.valid_days, 400)
        self.assertIn("UPDATE gym_card_products SET name", session.calls[0][0])
        self.assertEqual(session.calls[0][1]["name"], "年卡 2027")
        self.assertIn("UPDATE duration_gym_card_products", session.calls[1][0])
        # 写后回读用锁定当前读：写入的值与现值相同时，普通读会回到事务早先的快照。
        self.assertIn("FROM duration_gym_card_products", session.calls[2][0])
        self.assertIn("FOR UPDATE", session.calls[2][0])

    def test_update_visit_reads_back_with_lock(self):
        session = _FakeSession(
            [_Result(), _Result(), _Result(rows=[_visit_row(total_entries=20)])]
        )
        updated = GymCardProductRepository(session).update_visit_terms(7, _visit_terms(total_entries=20))

        self.assertEqual(updated.total_entries, 20)
        self.assertIn("UPDATE visit_gym_card_products", session.calls[1][0])
        self.assertIn("FOR UPDATE", session.calls[2][0])

    def test_set_sale_enabled_updates_and_reads_back(self):
        session = _FakeSession(
            [_Result(), _Result(rows=[_product_row(is_sale_enabled=0)]), _Result(rows=[_duration_row()])]
        )
        updated = GymCardProductRepository(session).set_sale_enabled(7, False)

        self.assertFalse(updated.is_sale_enabled)
        sql, params = session.calls[0]
        self.assertIn("UPDATE gym_card_products SET is_sale_enabled", sql)
        self.assertEqual(params, {"product_id": 7, "enabled": False})
        self.assertIn("FROM gym_card_products", session.calls[1][0])
        self.assertIn("FOR UPDATE", session.calls[1][0])

    def test_set_duration_gift_enabled_reads_back_with_lock(self):
        session = _FakeSession([_Result(), _Result(rows=[_duration_row(is_gift_enabled=0)])])
        updated = GymCardProductRepository(session).set_duration_gift_enabled(7, False)

        self.assertIs(updated.is_gift_enabled, False)
        self.assertEqual(session.calls[0][1], {"product_id": 7, "enabled": False})
        self.assertIn("FOR UPDATE", session.calls[1][0])


class ReadTest(unittest.TestCase):
    def test_get_returns_none_when_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(GymCardProductRepository(session).get(7))

    def test_get_normalizes_boolean_column(self):
        """MySQL 的 BOOLEAN 实际是 TINYINT，仓储读出来要归一成 bool。"""
        session = _FakeSession(
            [_Result(rows=[_product_row(is_sale_enabled=1)]), _Result(rows=[_duration_row()])]
        )
        product = GymCardProductRepository(session).get(7)

        self.assertIs(product.is_sale_enabled, True)

    def test_get_attaches_utc(self):
        session = _FakeSession([_Result(rows=[_product_row()]), _Result(rows=[_duration_row()])])
        product = GymCardProductRepository(session).get(7)

        self.assertEqual(product.created_at.tzinfo.utcoffset(None).total_seconds(), 0)
        self.assertIsNotNone(product.created_at.tzinfo)

    def test_lock_uses_for_update(self):
        session = _FakeSession([_Result(rows=[_product_row()]), _Result(rows=[_duration_row()])])
        GymCardProductRepository(session).lock(7)
        self.assertIn("FOR UPDATE", session.calls[0][0])

    def test_lock_reads_matching_child_with_for_update(self):
        """lock 里对匹配子表的校验用当前读：快照早于该产品创建提交时会误判子表缺失。

        对另一张子表的反向检查保持普通读，不在它的索引范围上加间隙锁。
        """
        for kind, matching_rows in (("duration", _duration_row()), ("visit", _visit_row())):
            with self.subTest(kind=kind):
                session = _FakeSession(
                    [
                        _Result(rows=[_product_row(kind=kind)]),
                        _Result(rows=[matching_rows]),
                        _Result(),
                    ]
                )

                root = GymCardProductRepository(session).lock(7)

                self.assertEqual(root.kind, kind)
                self.assertEqual(len(session.calls), 3)
                self.assertIn("FOR UPDATE", session.calls[1][0])
                self.assertNotIn("FOR UPDATE", session.calls[2][0])

    def test_get_reads_children_without_lock(self):
        """详情与列表路径的 get 只做普通读，不在只读事务里加行锁。"""
        session = _FakeSession([_Result(rows=[_product_row()]), _Result(rows=[_duration_row()]), _Result()])
        GymCardProductRepository(session).get(7)

        self.assertEqual(len(session.calls), 3)
        self.assertTrue(all("FOR UPDATE" not in sql for sql, _ in session.calls))

    def test_lock_raises_storage_error_when_child_missing(self):
        """12.5.4：锁定路径上缺少匹配子表，同样视为持久化完整性错误。"""
        session = _FakeSession([_Result(rows=[_product_row()]), _Result()])

        with self.assertRaises(StorageError):
            GymCardProductRepository(session).lock(7)

        self.assertIn("FOR UPDATE", session.calls[1][0])

    def test_lock_duration_uses_for_update_on_child(self):
        session = _FakeSession([_Result(rows=[_duration_row()])])
        GymCardProductRepository(session).lock_duration(7)
        sql = session.calls[0][0]
        self.assertIn("FROM duration_gym_card_products", sql)
        self.assertIn("FOR UPDATE", sql)

    def test_get_duration_does_not_lock(self):
        session = _FakeSession([_Result(rows=[_duration_row()])])
        GymCardProductRepository(session).get_duration(7)
        self.assertNotIn("FOR UPDATE", session.calls[0][0])

    def test_lock_duration_normalizes_gift_flag(self):
        """期限卡的 is_gift_enabled 同样需要归一为 bool。"""
        session = _FakeSession([_Result(rows=[_duration_row(is_gift_enabled=1)])])
        child = GymCardProductRepository(session).lock_duration(7)

        self.assertIs(child.is_gift_enabled, True)

    def test_bulk_reads_use_single_in_query(self):
        session = _FakeSession(
            [
                _Result(rows=[_duration_row(product_id=7), _duration_row(product_id=8)]),
                _Result(rows=[_visit_row(product_id=9)]),
            ]
        )
        repo = GymCardProductRepository(session)
        durations = repo.durations([7, 8])
        visits = repo.visits([9])

        self.assertEqual(set(durations), {7, 8})
        self.assertEqual(set(visits), {9})
        self.assertIn("IN :ids", session.calls[0][0])
        self.assertEqual(session.calls[0][1]["ids"], [7, 8])

    def test_bulk_reads_skip_empty_input(self):
        session = _FakeSession()
        repo = GymCardProductRepository(session)
        self.assertEqual(repo.durations([]), {})
        self.assertEqual(repo.visits([]), {})
        self.assertEqual(session.calls, [])


    def test_get_raises_storage_error_when_child_missing(self):
        """12.5.4：根记录存在但缺少匹配子表，视为持久化完整性错误。"""
        session = _FakeSession([_Result(rows=[_product_row()]), _Result()])

        with self.assertRaises(StorageError):
            GymCardProductRepository(session).get(7)

        # 完整性检查只发出读取，失败路径上没有写入语句。
        self.assertTrue(
            all("INSERT" not in sql and "UPDATE" not in sql for sql, _ in session.calls)
        )

    def test_get_raises_storage_error_when_both_children_exist(self):
        """12.5.4：相反种类的子表也有行（两个子表并存），视为持久化完整性错误。

        子表外键 (product_id, kind) 让这一状态在正常路径上不可达；替身按假想的
        并存行模拟，覆盖两种根种类分支。
        """
        for kind, matching_rows, opposite_rows in (
            ("duration", _duration_row(), _visit_row()),
            ("visit", _visit_row(), _duration_row()),
        ):
            with self.subTest(kind=kind):
                session = _FakeSession(
                    [
                        _Result(rows=[_product_row(kind=kind)]),
                        _Result(rows=[matching_rows]),
                        _Result(rows=[opposite_rows]),
                    ]
                )

                with self.assertRaises(StorageError):
                    GymCardProductRepository(session).get(7)

                # 先读匹配子表，再按 product_id 反向检查另一张子表。
                self.assertEqual(len(session.calls), 3)
                self.assertIn(
                    "duration_gym_card_products" if kind == "duration" else "visit_gym_card_products",
                    session.calls[1][0],
                )
                self.assertIn(
                    "visit_gym_card_products" if kind == "duration" else "duration_gym_card_products",
                    session.calls[2][0],
                )


class ListTest(unittest.TestCase):
    def test_list_builds_keyword_filter_paging_and_sort(self):
        session = _FakeSession([_Result(scalar=3), _Result(rows=[_product_row()])])
        rows, total = GymCardProductRepository(session).list(
            NamedQuery(keyword="50%_", paging=PageRequest(page=2, page_size=10))
        )

        self.assertEqual(total, 3)
        self.assertEqual(len(rows), 1)
        count_sql, count_params = session.calls[0]
        self.assertIn("SELECT COUNT(*) FROM gym_card_products", count_sql)
        self.assertIn(r"LIKE :keyword ESCAPE '\\'", count_sql)
        self.assertEqual(count_params["keyword"], "%50\\%\\_%")
        page_sql, page_params = session.calls[1]
        self.assertIn("ORDER BY name ASC, id ASC", page_sql)
        self.assertIn("LIMIT :limit OFFSET :offset", page_sql)
        self.assertEqual(page_params["limit"], 10)
        self.assertEqual(page_params["offset"], 10)

    def test_list_filters_by_sale_enabled(self):
        session = _FakeSession([_Result(scalar=0), _Result(rows=[])])
        GymCardProductRepository(session).list(NamedQuery(is_active=True))

        count_sql, params = session.calls[0]
        self.assertIn("is_sale_enabled = :is_sale_enabled", count_sql)
        self.assertIs(params["is_sale_enabled"], True)

    def test_list_without_filters_has_no_where(self):
        session = _FakeSession([_Result(scalar=0), _Result(rows=[])])
        GymCardProductRepository(session).list(NamedQuery())

        self.assertNotIn("WHERE", session.calls[0][0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
