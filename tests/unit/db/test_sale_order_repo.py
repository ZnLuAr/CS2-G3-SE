"""销售订单仓储单元测试：SQL 形状、参数、聚合装载与会话使用约束。"""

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

from src.db.sale_order_repo import SaleOrderRepository  # noqa: E402
from src.errors import StorageError  # noqa: E402
from src.models.contracts import DateWindow, PageRequest, PaymentView, SaleOrderQuery  # noqa: E402
from src.models.gift_grant import GiftGrant  # noqa: E402
from src.models.lesson_package import LessonPackage  # noqa: E402
from src.models.sale_item import SaleItem  # noqa: E402
from src.models.sale_order import SaleOrder, SaleOrderAggregate  # noqa: E402

NOW = datetime(2026, 12, 8, 3, 0, 0, tzinfo=timezone.utc)
NAIVE = datetime(2026, 12, 8, 3, 0, 0)
FROM_DATE = date(2026, 12, 8)
UNTIL_DATE = date(2027, 1, 7)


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

    def close(self):
        pass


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


def _order_row(**overrides):
    values = {
        "id": 900, "member_id": 10, "kind": "gym_card", "total_amount": Decimal("1999.00"),
        "sold_at": NAIVE, "operator_id": 7, "created_at": NAIVE,
    }
    values.update(overrides)
    return values


def _item_row(**overrides):
    values = {
        "id": 500, "sale_order_id": 900, "member_id": 10, "kind": "gym_card",
        "product_name": "年卡", "quantity": 1,
        "unit_price": Decimal("1999.00"), "line_amount": Decimal("1999.00"),
    }
    values.update(overrides)
    return values


def _payment_row(**overrides):
    values = {
        "id": 600, "sale_order_id": 900, "member_id": 10, "member_name": "张三",
        "amount": Decimal("1999.00"), "method": "cash", "paid_at": NAIVE,
        "operator_id": 7, "operator_username": "front_desk",
        "operator_member_name": None, "operator_coach_name": None,
    }
    values.update(overrides)
    return values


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
        "id": 100, "member_id": 10, "product_id": 7, "kind": "duration",
        "purchase_sale_item_id": 500, "gift_grant_id": None, "name": "年卡",
        "status": "active", "created_at": NAIVE, "updated_at": NAIVE,
        "d_gym_card_id": 100, "valid_days": 365, "start_policy": "immediate",
        "valid_from": FROM_DATE, "valid_until": UNTIL_DATE,
        "v_gym_card_id": None, "total_entries": None, "remaining_entries": None,
        "purchase_sale_order_id": 900,
        "trigger_sale_item_id": None, "gift_rule_id": None, "trigger_sale_order_id": None,
    }
    values.update(overrides)
    return values


def _package_row(**overrides):
    values = {
        "id": 700, "member_id": 10, "product_id": 4, "purchase_sale_item_id": 501,
        "name": "私教课包", "total_lessons": 10, "remaining_lessons": 10,
        "reserved_lessons": 0, "available_lessons": 10,
        "valid_from": FROM_DATE, "valid_until": None, "status": "active",
        "created_at": NAIVE, "updated_at": NAIVE,
    }
    values.update(overrides)
    return values


class ConstructorTest(unittest.TestCase):
    def test_init_keeps_session(self):
        session = _FakeSession()
        repo = SaleOrderRepository(session)

        self.assertIs(repo._session, session)
        self.assertEqual(session.calls, [])


class CreateTest(unittest.TestCase):
    def test_create_binds_decimal_and_utc_and_reads_back(self):
        session = _FakeSession([
            _Result(lastrowid=900), _Result(rows=[_order_row()]),
        ])
        order = SaleOrderRepository(session).create(
            member_id=10, kind="gym_card", total_amount=Decimal("1999.00"),
            sold_at=NOW, operator_id=7,
        )

        self.assertIsInstance(order, SaleOrder)
        self.assertEqual(order.id, 900)
        insert_sql, params = session.calls[0]
        self.assertIn("INSERT INTO sale_orders", insert_sql)
        self.assertIn("sold_at", insert_sql)
        self.assertEqual(params["member_id"], 10)
        self.assertEqual(params["kind"], "gym_card")
        self.assertEqual(params["total_amount"], Decimal("1999.00"))
        # sold_at 写入前换算为 UTC 去时区。
        self.assertEqual(params["sold_at"], datetime(2026, 12, 8, 3, 0, 0))
        self.assertEqual(params["operator_id"], 7)
        self.assertIn("WHERE id = :order_id", session.calls[1][0])
        # 读出的时刻补回 UTC 时区。
        self.assertIsNotNone(order.sold_at.tzinfo)
        self.assertEqual(order.total_amount, Decimal("1999.00"))
        self.assertIsNotNone(order.created_at.tzinfo)

    def test_create_raises_storage_error_without_lastrowid(self):
        session = _FakeSession([_Result(lastrowid=None)])

        with self.assertRaises(StorageError):
            SaleOrderRepository(session).create(
                member_id=10, kind="gym_card", total_amount=Decimal("1.00"),
                sold_at=NOW, operator_id=7,
            )


class GetTest(unittest.TestCase):
    def test_get_returns_order(self):
        session = _FakeSession([_Result(rows=[_order_row()])])
        order = SaleOrderRepository(session).get(900)

        self.assertEqual(order.id, 900)
        self.assertEqual(order.kind, "gym_card")

    def test_get_missing_returns_none(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(SaleOrderRepository(session).get(900))


class GetDetailTest(unittest.TestCase):
    def _detail_session(self, *, grant_rows):
        """构造 get_detail 的完整回读序列：订单、项目、付款、赠送、卡、课包。"""
        return _FakeSession([
            _Result(rows=[_order_row()]),
            _Result(rows=[_item_row(), _item_row(id=501, kind="lesson_package",
                                                 product_name="私教课包")]),
            _Result(rows=[_payment_row()]),
            _Result(rows=grant_rows),
            _Result(rows=[_card_aggregate_row()]),
            _Result(rows=[]),
        ])

    def test_get_detail_assembles_all_children(self):
        session = self._detail_session(grant_rows=[])
        aggregate = SaleOrderRepository(session).get_detail(900)

        self.assertIsInstance(aggregate, SaleOrderAggregate)
        self.assertEqual(aggregate.order.id, 900)
        self.assertEqual([item.id for item in aggregate.items], [500, 501])
        self.assertIsInstance(aggregate.payment, PaymentView)
        self.assertEqual(aggregate.payment.sale_order_id, 900)
        # 无赠送记录时卡查询不带赠送侧分支，只按购买侧装载。
        grants_sql, grants_params = session.calls[3]
        self.assertIn("FROM gift_grants gg", grants_sql)
        self.assertEqual(grants_params["item_ids"], [500, 501])
        cards_sql, _ = session.calls[4]
        self.assertIn("purchase_sale_item_id IN :item_ids", cards_sql)
        self.assertNotIn("gift_grant_id IN :grant_ids", cards_sql)
        self.assertEqual(len(aggregate.gym_cards), 1)
        self.assertEqual(aggregate.gift_grants, ())
        self.assertEqual(aggregate.lesson_packages, ())

    def test_get_detail_loads_grants_packages_and_cards(self):
        session = _FakeSession([
            _Result(rows=[_order_row()]),
            _Result(rows=[_item_row(id=501, sale_order_id=900, kind="lesson_package",
                                    product_name="私教课包")]),
            _Result(rows=[_payment_row()]),
            _Result(rows=[_grant_row()]),
            _Result(rows=[_card_aggregate_row(
                purchase_sale_item_id=None, gift_grant_id=300, purchase_sale_order_id=None,
                trigger_sale_item_id=501, gift_rule_id=2, trigger_sale_order_id=900,
            )]),
            _Result(rows=[_package_row()]),
        ])
        aggregate = SaleOrderRepository(session).get_detail(900)

        self.assertEqual(len(aggregate.gift_grants), 1)
        self.assertIsInstance(aggregate.gift_grants[0], GiftGrant)
        self.assertEqual(aggregate.gift_grants[0].sequence, 1)
        self.assertEqual(len(aggregate.lesson_packages), 1)
        self.assertIsInstance(aggregate.lesson_packages[0], LessonPackage)
        self.assertEqual(aggregate.lesson_packages[0].purchase_sale_item_id, 501)
        grants_sql, grants_params = session.calls[3]
        self.assertIn("FROM gift_grants", grants_sql)
        self.assertIn("IN :item_ids", grants_sql)
        self.assertEqual(grants_params["item_ids"], [501])
        cards_sql, cards_params = session.calls[4]
        self.assertIn("FROM gym_cards gc", cards_sql)
        self.assertIn("OR gc.gift_grant_id IN :grant_ids", cards_sql)
        self.assertEqual(cards_params["grant_ids"], [300])

    def test_get_detail_raises_when_payment_missing(self):
        session = _FakeSession([
            _Result(rows=[_order_row()]),
            _Result(rows=[_item_row()]),
            _Result(rows=[]),
        ])

        with self.assertRaises(StorageError):
            SaleOrderRepository(session).get_detail(900)

    def test_get_detail_returns_none_when_order_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(SaleOrderRepository(session).get_detail(900))


class ListTest(unittest.TestCase):
    def test_list_filters_paging_and_descending_sort(self):
        session = _FakeSession([_Result(scalar=5), _Result(rows=[_order_row()])])
        query = SaleOrderQuery(
            member_id=10, kind="gym_card", operator_id=7,
            window=DateWindow(
                start=datetime(2026, 12, 1, tzinfo=timezone.utc),
                end=datetime(2026, 12, 9, tzinfo=timezone.utc),
            ),
            paging=PageRequest(page=2, page_size=20),
        )
        rows, total = SaleOrderRepository(session).list(query)

        self.assertEqual(total, 5)
        self.assertEqual(len(rows), 1)
        count_sql, count_params = session.calls[0]
        self.assertIn("SELECT COUNT(*) FROM sale_orders", count_sql)
        self.assertIn("member_id = :member_id", count_sql)
        self.assertIn("kind = :kind", count_sql)
        self.assertIn("operator_id = :operator_id", count_sql)
        self.assertIn("sold_at >= :window_start", count_sql)
        self.assertIn("sold_at < :window_end", count_sql)
        self.assertEqual(
            count_params["window_start"], datetime(2026, 12, 1, 0, 0, 0),
        )
        page_sql, page_params = session.calls[1]
        self.assertIn("ORDER BY sold_at DESC, id DESC", page_sql)
        self.assertIn("LIMIT :limit OFFSET :offset", page_sql)
        self.assertEqual(page_params["limit"], 20)
        self.assertEqual(page_params["offset"], 20)

    def test_list_without_filters_and_same_count_where(self):
        """COUNT 与页面查询使用同一 WHERE 片段（合同 12.9.1）。"""
        session = _FakeSession([_Result(scalar=1), _Result(rows=[_order_row()])])
        SaleOrderRepository(session).list(SaleOrderQuery())

        count_sql, _ = session.calls[0]
        page_sql, _ = session.calls[1]
        count_where = count_sql[count_sql.index(" WHERE "):]
        self.assertIn(count_where, page_sql)


class RepoContractTest(unittest.TestCase):
    def test_repo_never_commits(self):
        """仓储对全部公开方法都只调用会话的 execute，不提交、不回滚。"""
        repo = SaleOrderRepository(_GuardSession())
        calls = (
            lambda: repo.create(
                member_id=10, kind="gym_card", total_amount=Decimal("1.00"),
                sold_at=NOW, operator_id=7,
            ),
            lambda: repo.get(900),
            lambda: repo.get_detail(900),
            lambda: repo.list(SaleOrderQuery()),
        )
        for call in calls:
            try:
                call()
            except Exception:
                pass

        self.assertEqual(repo._session.extra_calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
