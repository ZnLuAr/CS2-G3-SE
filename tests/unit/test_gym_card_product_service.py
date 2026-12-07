"""健身房卡产品服务单元测试：权限、校验、视图组装与查询范围。

本机未安装 sqlalchemy 时注入带标记的替身（服务层不直接使用，仅为导入链所需）。
"""

from __future__ import annotations

import sys
import types
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch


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

import src.services.gym_card_product_service as service_module  # noqa: E402
from src.errors import InvalidInputError, NotFoundError, PermissionDenied, StorageError  # noqa: E402
from src.models.contracts import (  # noqa: E402
    Actor,
    DurationGymCardProductTerms,
    DurationGymCardProductView,
    NamedQuery,
    PageRequest,
    VisitGymCardProductTerms,
    VisitGymCardProductView,
)
from src.models.gym_card_product import (  # noqa: E402
    DurationGymCardProduct,
    GymCardProduct,
    VisitGymCardProduct,
)
from src.services.gym_card_product_service import GymCardProductService  # noqa: E402

NOW = datetime(2026, 11, 30, 3, 0, 0, tzinfo=timezone.utc)


def _actor(role="admin", account_id=10):
    if role == "member":
        return Actor(account_id=account_id, role="member", member_id=1, coach_id=None)
    if role == "coach":
        return Actor(account_id=account_id, role="coach", member_id=None, coach_id=1)
    return Actor(account_id=account_id, role=role, member_id=None, coach_id=None)


class _FakeAuth:
    def __init__(self, actor=None):
        self._actor = actor
        self.calls = 0

    def verify_actor(self, session, actor):
        self.calls += 1
        return self._actor or actor


def _duration_terms(**overrides):
    values = dict(
        kind="duration",
        name="年卡",
        price=Decimal("1999.00"),
        valid_days=365,
        start_policy="immediate",
    )
    values.update(overrides)
    return DurationGymCardProductTerms(**values)


def _visit_terms(**overrides):
    values = dict(kind="visit", name="十次卡", price=Decimal("500.00"), total_entries=10)
    values.update(overrides)
    return VisitGymCardProductTerms(**values)


def _root(**overrides):
    values = dict(
        id=7,
        kind="duration",
        name="年卡",
        price=Decimal("1999.00"),
        is_sale_enabled=True,
        created_at=NOW,
        updated_at=NOW,
    )
    values.update(overrides)
    return GymCardProduct(**values)


def _duration_child(**overrides):
    values = dict(
        product_id=7, kind="duration", valid_days=365, start_policy="immediate", is_gift_enabled=True
    )
    values.update(overrides)
    return DurationGymCardProduct(**values)


def _visit_child(**overrides):
    values = dict(product_id=7, kind="visit", total_entries=10)
    values.update(overrides)
    return VisitGymCardProduct(**values)


class _FakeRepo:
    def __init__(self):
        self.root = _root()
        self.child = _duration_child()
        self.rows = []
        self.total = 0
        self.list_query = None
        self.calls = []
        # 列表用例的多行子表：按产品编号存放期限卡与次卡条款。
        self.duration_terms = {}
        self.visit_terms = {}

    # 写入
    def create_duration(self, terms):
        self.calls.append("create_duration")
        self.root = _root(name=terms.name, price=terms.price)
        self.child = _duration_child(valid_days=terms.valid_days, start_policy=terms.start_policy)
        return self.child

    def create_visit(self, terms):
        self.calls.append("create_visit")
        self.root = _root(kind="visit", name=terms.name, price=terms.price)
        self.child = _visit_child(total_entries=terms.total_entries)
        return self.child

    def update_duration_terms(self, product_id, terms):
        self.calls.append("update_duration_terms")
        self.root = _root(id=product_id, name=terms.name, price=terms.price)
        self.child = _duration_child(product_id=product_id, valid_days=terms.valid_days)
        return self.child

    def update_visit_terms(self, product_id, terms):
        self.calls.append("update_visit_terms")
        self.root = _root(id=product_id, kind="visit", name=terms.name, price=terms.price)
        self.child = _visit_child(product_id=product_id, total_entries=terms.total_entries)
        return self.child

    def set_sale_enabled(self, product_id, enabled):
        self.calls.append("set_sale_enabled")
        self.root = _root(id=product_id, kind=self.root.kind, is_sale_enabled=enabled)
        return self.root

    def set_duration_gift_enabled(self, product_id, enabled):
        self.calls.append("set_duration_gift_enabled")
        self.child = _duration_child(product_id=product_id, is_gift_enabled=enabled)
        return self.child

    # 读取
    def get(self, product_id):
        return self.root

    def lock(self, product_id):
        self.calls.append("lock")
        return self.root

    def get_duration(self, product_id):
        return self.child if self.root.kind == "duration" else None

    def get_visit(self, product_id):
        return self.child if self.root.kind == "visit" else None

    def lock_duration(self, product_id):
        self.calls.append("lock_duration")
        return self.get_duration(product_id)

    def lock_visit(self, product_id):
        self.calls.append("lock_visit")
        return self.get_visit(product_id)

    def durations(self, product_ids):
        out = dict(self.duration_terms)
        if self.root is not None and self.root.kind == "duration" and self.root.id in product_ids:
            out[self.root.id] = self.child
        return out

    def visits(self, product_ids):
        out = dict(self.visit_terms)
        if self.root is not None and self.root.kind == "visit" and self.root.id in product_ids:
            out[self.root.id] = self.child
        return out

    def list(self, query):
        self.list_query = query
        return self.rows, self.total


class ServiceTestBase(unittest.TestCase):
    def setUp(self):
        self.repo = _FakeRepo()
        self.auth = _FakeAuth()
        patcher = patch.object(
            service_module, "GymCardProductRepository", lambda session: self.repo
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.service = GymCardProductService(self.auth)


class CreateProductTest(ServiceTestBase):
    def test_creates_duration_product_and_returns_view(self):
        view = self.service.create_gym_card_product(None, _actor(), _duration_terms(name="  年卡  "))

        self.assertIsInstance(view, DurationGymCardProductView)
        self.assertEqual(view.terms.name, "年卡")
        self.assertEqual(view.terms.price, Decimal("1999.00"))
        self.assertEqual(view.terms.valid_days, 365)
        self.assertTrue(view.is_sale_enabled)
        self.assertTrue(view.is_gift_enabled)
        self.assertEqual(self.repo.calls, ["create_duration"])

    def test_creates_visit_product(self):
        view = self.service.create_gym_card_product(None, _actor(), _visit_terms())

        self.assertIsInstance(view, VisitGymCardProductView)
        self.assertEqual(view.terms.total_entries, 10)
        self.assertEqual(self.repo.calls, ["create_visit"])

    def test_rejects_non_admin(self):
        for role in ("receptionist", "member", "coach"):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                self.service.create_gym_card_product(None, _actor(role), _duration_terms())
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_blank_and_overlong_name(self):
        for bad in ("", "   ", "x" * 101):
            with self.subTest(name=bad), self.assertRaises(InvalidInputError):
                self.service.create_gym_card_product(None, _actor(), _duration_terms(name=bad))
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_price_out_of_range_or_precision(self):
        for bad in (Decimal("0.00"), Decimal("100000000.00"), Decimal("1.001"), 1999):
            with self.subTest(price=bad), self.assertRaises(InvalidInputError):
                self.service.create_gym_card_product(None, _actor(), _duration_terms(price=bad))
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_non_positive_valid_days(self):
        for bad in (0, -1, "365", True):
            with self.subTest(valid_days=bad), self.assertRaises(InvalidInputError):
                self.service.create_gym_card_product(None, _actor(), _duration_terms(valid_days=bad))
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_unknown_start_policy(self):
        with self.assertRaises(InvalidInputError):
            self.service.create_gym_card_product(None, _actor(), _duration_terms(start_policy="later"))
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_non_positive_total_entries(self):
        with self.assertRaises(InvalidInputError):
            self.service.create_gym_card_product(None, _actor(), _visit_terms(total_entries=0))
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_unknown_terms_type(self):
        with self.assertRaises(InvalidInputError):
            self.service.create_gym_card_product(None, _actor(), object())
        self.assertSequenceEqual(self.repo.calls, [])


class UpdateProductTest(ServiceTestBase):
    def test_updates_duration_terms(self):
        view = self.service.update_gym_card_product(
            None, _actor(), 7, _duration_terms(name="年卡 2027", valid_days=400)
        )

        self.assertEqual(view.terms.name, "年卡 2027")
        self.assertEqual(view.terms.valid_days, 400)
        # 写入在产品锁内完成：先 lock 取锁，写入后的根记录用锁定读回读。
        self.assertEqual(self.repo.calls, ["lock", "update_duration_terms", "lock"])

    def test_updates_visit_terms(self):
        self.repo.root = _root(kind="visit")
        self.repo.child = _visit_child()
        view = self.service.update_gym_card_product(None, _actor(), 7, _visit_terms(total_entries=20))

        self.assertEqual(view.terms.total_entries, 20)
        self.assertEqual(self.repo.calls, ["lock", "update_visit_terms", "lock"])

    def test_rejects_kind_change(self):
        self.repo.root = _root(kind="duration")
        with self.assertRaises(InvalidInputError):
            self.service.update_gym_card_product(None, _actor(), 7, _visit_terms())
        # 锁定已发生但没有任何写入。
        self.assertSequenceEqual(self.repo.calls, ["lock"])

    def test_rejects_missing_product(self):
        self.repo.root = None
        with self.assertRaises(NotFoundError):
            self.service.update_gym_card_product(None, _actor(), 7, _duration_terms())
        self.assertSequenceEqual(self.repo.calls, ["lock"])

    def test_rejects_invalid_product_id(self):
        for bad in (0, -1, "7", True):
            with self.subTest(product_id=bad), self.assertRaises(InvalidInputError):
                self.service.update_gym_card_product(None, _actor(), bad, _duration_terms())
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_non_admin(self):
        with self.assertRaises(PermissionDenied):
            self.service.update_gym_card_product(
                None, _actor("receptionist"), 7, _duration_terms()
            )
        self.assertSequenceEqual(self.repo.calls, [])


class GetProductTest(ServiceTestBase):
    def test_admin_sees_disabled_product(self):
        self.repo.root = _root(is_sale_enabled=False)
        view = self.service.get_gym_card_product(None, _actor(), 7)
        self.assertFalse(view.is_sale_enabled)

    def test_receptionist_cannot_see_disabled_product(self):
        self.repo.root = _root(is_sale_enabled=False)
        with self.assertRaises(NotFoundError):
            self.service.get_gym_card_product(None, _actor("receptionist"), 7)

    def test_rejects_member_and_coach(self):
        for role in ("member", "coach"):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                self.service.get_gym_card_product(None, _actor(role), 7)
        self.assertSequenceEqual(self.repo.calls, [])

    def test_missing_product_raises_not_found(self):
        self.repo.root = None
        with self.assertRaises(NotFoundError):
            self.service.get_gym_card_product(None, _actor(), 7)
        self.assertSequenceEqual(self.repo.calls, [])


class ListProductTest(ServiceTestBase):
    def test_admin_query_is_passed_through(self):
        self.repo.rows = [_root()]
        self.repo.total = 1
        page = self.service.list_gym_card_products(
            None, _actor(), NamedQuery(keyword=" 年 ", is_active=None, paging=PageRequest(page=2, page_size=10))
        )

        self.assertEqual(page.total, 1)
        self.assertEqual(page.page, 2)
        self.assertEqual(page.page_size, 10)
        self.assertEqual(len(page.items), 1)
        self.assertEqual(self.repo.list_query.keyword, "年")
        self.assertIsNone(self.repo.list_query.is_active)

    def test_receptionist_is_forced_to_saleable_only(self):
        self.repo.rows = [_root()]
        self.repo.total = 1
        self.service.list_gym_card_products(
            None, _actor("receptionist"), NamedQuery(is_active=None, paging=PageRequest())
        )
        self.assertTrue(self.repo.list_query.is_active)

    def test_rejects_missing_paging(self):
        """paging 被显式置 None 时应抛 InvalidInputError，而不是 AttributeError。"""
        with self.assertRaises(InvalidInputError):
            self.service.list_gym_card_products(None, _actor(), NamedQuery(paging=None))
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_invalid_paging(self):
        for paging in (PageRequest(page=0), PageRequest(page=1, page_size=0), PageRequest(page=1, page_size=101)):
            with self.subTest(paging=paging), self.assertRaises(InvalidInputError):
                self.service.list_gym_card_products(None, _actor(), NamedQuery(paging=paging))
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_overlong_keyword(self):
        with self.assertRaises(InvalidInputError):
            self.service.list_gym_card_products(
                None, _actor(), NamedQuery(keyword="x" * 101)
            )
        self.assertSequenceEqual(self.repo.calls, [])

    def test_list_mixes_duration_and_visit_products(self):
        """当页两种产品并存时，每行取与自己的 kind 匹配的子表条款。"""
        self.repo.root = None
        self.repo.child = None
        self.repo.rows = [_root(id=7), _root(id=8, kind="visit", name="十次卡", price=Decimal("500.00"))]
        self.repo.total = 2
        self.repo.duration_terms = {7: _duration_child(product_id=7)}
        self.repo.visit_terms = {8: _visit_child(product_id=8, total_entries=20)}

        page = self.service.list_gym_card_products(None, _actor(), NamedQuery(paging=PageRequest()))

        self.assertEqual([type(item) for item in page.items], [DurationGymCardProductView, VisitGymCardProductView])
        self.assertEqual(page.items[0].terms.valid_days, 365)
        self.assertEqual(page.items[1].terms.total_entries, 20)

    def test_list_rejects_product_with_both_term_kinds(self):
        """合同 12.5.4：同一产品两种子表都有行，视为持久化完整性错误。"""
        self.repo.root = None
        self.repo.child = None
        self.repo.rows = [_root(id=7)]
        self.repo.total = 1
        self.repo.duration_terms = {7: _duration_child(product_id=7)}
        self.repo.visit_terms = {7: _visit_child(product_id=7)}

        with self.assertRaises(StorageError) as ctx:
            self.service.list_gym_card_products(None, _actor(), NamedQuery(paging=PageRequest()))

        self.assertIn("同时存在两种条款", str(ctx.exception))

    def test_list_rejects_product_without_terms(self):
        """合同 12.5.4：缺少与 kind 匹配的子表，视为持久化完整性错误。"""
        self.repo.root = None
        self.repo.child = None
        self.repo.rows = [_root(id=7)]
        self.repo.total = 1

        with self.assertRaises(StorageError) as ctx:
            self.service.list_gym_card_products(None, _actor(), NamedQuery(paging=PageRequest()))

        self.assertIn("条款缺失", str(ctx.exception))

    def test_rejects_member_and_coach(self):
        for role in ("member", "coach"):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                self.service.list_gym_card_products(None, _actor(role), NamedQuery())
        self.assertSequenceEqual(self.repo.calls, [])


class ToggleTest(ServiceTestBase):
    def test_toggle_sale_enabled(self):
        view = self.service.set_gym_card_product_sale_enabled(None, _actor(), 7, False)
        self.assertFalse(view.is_sale_enabled)
        self.assertTrue(view.is_gift_enabled)
        # 写入在产品锁内完成：先 lock 取锁；写后的条款用锁定读，带回当前值。
        self.assertEqual(self.repo.calls, ["lock", "set_sale_enabled", "lock_duration"])

    def test_toggle_sale_enabled_on_visit_product_reads_terms_with_lock(self):
        self.repo.root = _root(kind="visit")
        self.repo.child = _visit_child()

        view = self.service.set_gym_card_product_sale_enabled(None, _actor(), 7, True)

        self.assertEqual(view.terms.total_entries, 10)
        self.assertEqual(self.repo.calls, ["lock", "set_sale_enabled", "lock_visit"])

    def test_toggle_sale_enabled_requires_bool(self):
        for bad in (0, 1, "true", None):
            with self.subTest(value=bad), self.assertRaises(InvalidInputError):
                self.service.set_gym_card_product_sale_enabled(None, _actor(), 7, bad)
        self.assertSequenceEqual(self.repo.calls, [])

    def test_toggle_sale_enabled_missing_product(self):
        self.repo.root = None
        with self.assertRaises(NotFoundError):
            self.service.set_gym_card_product_sale_enabled(None, _actor(), 7, False)
        self.assertSequenceEqual(self.repo.calls, ["lock"])

    def test_toggle_sale_enabled_requires_admin(self):
        with self.assertRaises(PermissionDenied):
            self.service.set_gym_card_product_sale_enabled(None, _actor("receptionist"), 7, True)
        self.assertSequenceEqual(self.repo.calls, [])

    def test_toggle_gift_enabled_on_duration(self):
        view = self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)
        self.assertFalse(view.is_gift_enabled)
        self.assertEqual(self.repo.calls, ["lock", "set_duration_gift_enabled"])

    def test_toggle_gift_enabled_rejects_visit_product(self):
        self.repo.root = _root(kind="visit")
        self.repo.child = _visit_child()
        with self.assertRaises(InvalidInputError):
            self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, True)
        self.assertSequenceEqual(self.repo.calls, ["lock"])

    def test_toggle_requires_admin(self):
        with self.assertRaises(PermissionDenied):
            self.service.set_gym_card_product_gift_enabled(None, _actor("receptionist"), 7, True)
        self.assertSequenceEqual(self.repo.calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
