"""销售项目仓储单元测试：主行与子表两段写入的 SQL 形状、参数与会话使用约束。"""

from __future__ import annotations

import pathlib
import sys
import unittest
from datetime import datetime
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

from src.db.sale_item_repo import SaleItemRepository  # noqa: E402
from src.errors import StorageError  # noqa: E402
from src.models.contracts import (  # noqa: E402
    GymCardSaleItemProductSnapshot,
    LessonPackageSaleItemProductSnapshot,
)
from src.models.sale_item import SaleItem  # noqa: E402

NAIVE = datetime(2026, 12, 8, 3, 0, 0)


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


def _item_row(**overrides):
    values = {
        "id": 500, "sale_order_id": 900, "member_id": 10, "kind": "gym_card",
        "product_name": "年卡", "quantity": 1,
        "unit_price": Decimal("1999.00"), "line_amount": Decimal("1999.00"),
    }
    values.update(overrides)
    return values


class CreateGymCardItemTest(unittest.TestCase):
    def test_writes_main_and_child_and_reads_back(self):
        session = _FakeSession([
            _Result(lastrowid=500), _Result(), _Result(rows=[_item_row()]),
        ])
        item = SaleItemRepository(session).create_gym_card_item(
            sale_order_id=900, member_id=10, product_id=7,
            product_snapshot=GymCardSaleItemProductSnapshot(product_name="年卡"),
            price=Decimal("1999.00"),
        )

        self.assertIsInstance(item, SaleItem)
        self.assertEqual(item.id, 500)
        main_sql, main_params = session.calls[0]
        self.assertIn("INSERT INTO sale_items", main_sql)
        # 种类与数量是字面量，不进参数。
        self.assertIn("'gym_card'", main_sql)
        self.assertIn(", 1,", main_sql)
        self.assertEqual(main_params["sale_order_id"], 900)
        self.assertEqual(main_params["member_id"], 10)
        self.assertEqual(main_params["product_name"], "年卡")
        self.assertEqual(main_params["unit_price"], Decimal("1999.00"))
        self.assertEqual(main_params["line_amount"], Decimal("1999.00"))
        child_sql, child_params = session.calls[1]
        self.assertIn("INSERT INTO gym_card_sale_items", child_sql)
        self.assertNotIn("lesson_package", child_sql)
        self.assertEqual(
            child_params, {"sale_item_id": 500, "member_id": 10,
                           "gym_card_product_id": 7},
        )
        read_sql, read_params = session.calls[2]
        self.assertIn("SELECT id, sale_order_id, member_id, kind", read_sql)
        self.assertIn("FROM sale_items WHERE id = :sale_item_id", read_sql)
        self.assertEqual(read_params, {"sale_item_id": 500})

    def test_raises_storage_error_without_lastrowid_and_skips_child(self):
        session = _FakeSession([_Result(lastrowid=None)])

        with self.assertRaises(StorageError):
            SaleItemRepository(session).create_gym_card_item(
                sale_order_id=900, member_id=10, product_id=7,
                product_snapshot=GymCardSaleItemProductSnapshot(product_name="年卡"),
                price=Decimal("1999.00"),
            )

        # 主行写入失败后不再写子表。
        self.assertEqual(len(session.calls), 1)


class CreateLessonPackageItemTest(unittest.TestCase):
    def test_writes_main_and_child_and_reads_back(self):
        session = _FakeSession([
            _Result(lastrowid=501), _Result(),
            _Result(rows=[_item_row(id=501, kind="lesson_package",
                                    product_name="私教课包",
                                    unit_price=Decimal("3000.00"),
                                    line_amount=Decimal("3000.00"))]),
        ])
        item = SaleItemRepository(session).create_lesson_package_item(
            sale_order_id=900, member_id=10, product_id=4,
            product_snapshot=LessonPackageSaleItemProductSnapshot(product_name="私教课包"),
            price=Decimal("3000.00"),
        )

        self.assertEqual(item.id, 501)
        self.assertEqual(item.kind, "lesson_package")
        main_sql, main_params = session.calls[0]
        self.assertIn("INSERT INTO sale_items", main_sql)
        self.assertIn("'lesson_package'", main_sql)
        self.assertNotIn("'gym_card'", main_sql)
        self.assertEqual(main_params["product_name"], "私教课包")
        child_sql, child_params = session.calls[1]
        self.assertIn("INSERT INTO lesson_package_sale_items", child_sql)
        self.assertIn("lesson_package_product_id", child_sql)
        self.assertNotIn("gym_card_product_id", child_sql)
        self.assertEqual(
            child_params, {"sale_item_id": 501, "member_id": 10,
                           "lesson_package_product_id": 4},
        )


class ListForOrderTest(unittest.TestCase):
    def test_orders_by_id(self):
        session = _FakeSession([
            _Result(rows=[_item_row(), _item_row(id=501, kind="lesson_package")]),
        ])
        items = SaleItemRepository(session).list_for_order(900)

        self.assertEqual([item.id for item in items], [500, 501])
        sql, params = session.calls[0]
        self.assertIn("FROM sale_items", sql)
        self.assertIn("WHERE sale_order_id = :order_id", sql)
        self.assertIn("ORDER BY id", sql)
        self.assertEqual(params, {"order_id": 900})

    def test_empty_order_returns_empty_list(self):
        session = _FakeSession([_Result()])
        self.assertEqual(SaleItemRepository(session).list_for_order(900), [])


class ListByIdsTest(unittest.TestCase):
    def test_expands_ids_and_orders_by_id(self):
        session = _FakeSession([
            _Result(rows=[_item_row(id=499), _item_row(id=501, kind="lesson_package")]),
        ])
        items = SaleItemRepository(session).list_by_ids([501, 499])

        # 返回按 id 升序，与输入顺序无关。
        self.assertEqual([item.id for item in items], [499, 501])
        sql, params = session.calls[0]
        self.assertIn("FROM sale_items si", sql)
        self.assertIn("WHERE si.id IN :sale_item_ids", sql)
        self.assertIn("ORDER BY si.id", sql)
        self.assertEqual(params, {"sale_item_ids": [501, 499]})

    def test_empty_input_skips_query(self):
        session = _FakeSession()
        self.assertEqual(SaleItemRepository(session).list_by_ids([]), [])
        self.assertEqual(session.calls, [])


class RepoContractTest(unittest.TestCase):
    def test_repo_never_commits(self):
        """仓储对全部公开方法都只调用会话的 execute，不提交、不回滚。"""
        repo = SaleItemRepository(_GuardSession([
            _Result(lastrowid=500), _Result(), _Result(rows=[_item_row()]),
            _Result(lastrowid=501), _Result(),
            _Result(rows=[_item_row(id=501, kind="lesson_package")]),
            _Result(),
            _Result(rows=[_item_row(id=499)]),
        ]))
        calls = (
            lambda: repo.create_gym_card_item(
                sale_order_id=900, member_id=10, product_id=7,
                product_snapshot=GymCardSaleItemProductSnapshot(product_name="年卡"),
                price=Decimal("1999.00"),
            ),
            lambda: repo.create_lesson_package_item(
                sale_order_id=900, member_id=10, product_id=4,
                product_snapshot=LessonPackageSaleItemProductSnapshot(product_name="私教课包"),
                price=Decimal("3000.00"),
            ),
            lambda: repo.list_for_order(900),
            lambda: repo.list_by_ids([499]),
        )
        for call in calls:
            try:
                call()
            except Exception:
                pass

        self.assertEqual(repo._session.extra_calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
