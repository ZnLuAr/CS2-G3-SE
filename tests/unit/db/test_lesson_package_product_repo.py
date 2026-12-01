"""私教课包产品仓储单元测试：SQL 形状、参数、回读与时间时区。

本机未安装 sqlalchemy 时注入带标记的替身；断言取字面 SQL（statement.text / .sql），
不依赖 str(TextClause)——真实包下 str() 会编译语句。
"""

from __future__ import annotations

import sys
import types
import unittest
from datetime import datetime
from decimal import Decimal


class _Text:
    def __init__(self, sql: str) -> None:
        self.sql = sql

    def bindparams(self, *args, **kwargs):
        return self

    def __str__(self) -> str:
        return self.sql


def _install_sqlalchemy_stub() -> None:
    existing = sys.modules.get("sqlalchemy")
    if existing is not None and not getattr(existing, "__dsh_stub__", False):
        return
    if existing is None:
        try:
            import sqlalchemy as existing  # noqa: F401

            return
        except ModuleNotFoundError:
            existing = None
        if existing is not None:
            return
    if existing is None:
        existing = types.ModuleType("sqlalchemy")
        existing.__dsh_stub__ = True
        existing.__path__ = []
        sys.modules["sqlalchemy"] = existing
    existing.text = lambda sql: _Text(sql)
    for name in ("Numeric", "DateTime", "bindparam"):
        if not hasattr(existing, name):
            setattr(existing, name, lambda *args, **kwargs: None)
    if not hasattr(existing, "exc"):
        exc = types.ModuleType("sqlalchemy.exc")

        class SQLAlchemyError(Exception):
            pass

        class IntegrityError(SQLAlchemyError):
            pass

        exc.SQLAlchemyError = SQLAlchemyError
        exc.IntegrityError = IntegrityError
        sys.modules["sqlalchemy.exc"] = exc
        existing.exc = exc


_install_sqlalchemy_stub()

from src.db.lesson_package_product_repo import (  # noqa: E402
    LessonPackageProductRepository,
)
from src.errors import StorageError  # noqa: E402
from src.models.contracts import (  # noqa: E402
    LessonPackageProductTerms,
    NamedQuery,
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
        "name": "私教 20 节",
        "price": Decimal("4000.00"),
        "lesson_credits": 20,
        "valid_days": 180,
        "is_sale_enabled": 1,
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


def _terms(**overrides):
    values = dict(
        name="私教 20 节",
        price=Decimal("4000.00"),
        lesson_credits=20,
        valid_days=180,
    )
    values.update(overrides)
    return LessonPackageProductTerms(**values)


class CreateTest(unittest.TestCase):
    def test_inserts_all_columns_then_reads_back(self):
        session = _FakeSession([_Result(lastrowid=7), _Result(rows=[_row()])])
        product = LessonPackageProductRepository(session).create(_terms())

        self.assertEqual(product.id, 7)
        self.assertEqual(product.lesson_credits, 20)
        sql, params = session.calls[0]
        self.assertIn("INSERT INTO lesson_package_products", sql)
        self.assertEqual(params["name"], "私教 20 节")
        self.assertEqual(params["price"], Decimal("4000.00"))
        self.assertEqual(params["lesson_credits"], 20)
        self.assertEqual(params["valid_days"], 180)
        self.assertIn("SELECT", session.calls[1][0])

    def test_raises_storage_error_without_row_id(self):
        session = _FakeSession([_Result(lastrowid=None)])
        with self.assertRaises(StorageError):
            LessonPackageProductRepository(session).create(_terms())


class ReadTest(unittest.TestCase):
    def test_get_returns_none_when_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(LessonPackageProductRepository(session).get(7))

    def test_get_attaches_utc(self):
        session = _FakeSession([_Result(rows=[_row()])])
        product = LessonPackageProductRepository(session).get(7)

        self.assertIsNotNone(product.created_at.tzinfo)
        self.assertEqual(product.created_at.utcoffset().total_seconds(), 0)

    def test_lock_uses_for_update(self):
        session = _FakeSession([_Result(rows=[_row()])])
        LessonPackageProductRepository(session).lock(7)
        self.assertIn("FOR UPDATE", session.calls[0][0])


class UpdateTest(unittest.TestCase):
    def test_update_terms_writes_four_fields(self):
        session = _FakeSession(
            [_Result(), _Result(rows=[_row(name="私教 30 节", lesson_credits=30, valid_days=None)])]
        )
        product = LessonPackageProductRepository(session).update_terms(
            7, _terms(name="私教 30 节", lesson_credits=30, valid_days=None)
        )

        self.assertEqual(product.lesson_credits, 30)
        self.assertIsNone(product.valid_days)
        sql, params = session.calls[0]
        self.assertIn("UPDATE lesson_package_products SET name", sql)
        self.assertIn("lesson_credits", sql)
        self.assertIsNone(params["valid_days"])

    def test_update_terms_raises_when_row_missing(self):
        session = _FakeSession([_Result(), _Result()])
        with self.assertRaises(StorageError):
            LessonPackageProductRepository(session).update_terms(7, _terms())

    def test_set_sale_enabled_updates_and_reads_back(self):
        session = _FakeSession([_Result(), _Result(rows=[_row(is_sale_enabled=0)])])
        product = LessonPackageProductRepository(session).set_sale_enabled(7, False)

        self.assertFalse(product.is_sale_enabled)
        sql, params = session.calls[0]
        self.assertIn("SET is_sale_enabled = :enabled", sql)
        self.assertEqual(params, {"product_id": 7, "enabled": False})


class ListTest(unittest.TestCase):
    def test_list_builds_filter_paging_and_sort(self):
        session = _FakeSession([_Result(scalar=3), _Result(rows=[_row()])])
        rows, total = LessonPackageProductRepository(session).list(
            NamedQuery(keyword="50%_", paging=PageRequest(page=2, page_size=10))
        )

        self.assertEqual(total, 3)
        self.assertEqual(len(rows), 1)
        count_sql, count_params = session.calls[0]
        self.assertIn("SELECT COUNT(*) FROM lesson_package_products", count_sql)
        self.assertIn(r"LIKE :keyword ESCAPE '\\'", count_sql)
        self.assertEqual(count_params["keyword"], "%50\\%\\_%")
        page_sql, page_params = session.calls[1]
        self.assertIn("ORDER BY name ASC, id ASC", page_sql)
        self.assertIn("LIMIT :limit OFFSET :offset", page_sql)
        self.assertEqual(page_params["limit"], 10)
        self.assertEqual(page_params["offset"], 10)

    def test_list_filters_sale_enabled(self):
        session = _FakeSession([_Result(scalar=0), _Result(rows=[])])
        LessonPackageProductRepository(session).list(NamedQuery(is_active=True))

        self.assertIn("is_sale_enabled = :is_sale_enabled", session.calls[0][0])
        self.assertIs(session.calls[0][1]["is_sale_enabled"], True)

    def test_list_without_filters_has_no_where(self):
        session = _FakeSession([_Result(scalar=0), _Result(rows=[])])
        LessonPackageProductRepository(session).list(NamedQuery())
        self.assertNotIn("WHERE", session.calls[0][0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
