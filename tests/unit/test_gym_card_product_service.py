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
from src.errors import (  # noqa: E402
    InvalidInputError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
    StorageError,
)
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
from src.models.lesson_package_gift_rule import LessonPackageGiftRule  # noqa: E402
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


class _FakeGiftRuleRepo:
    """赠卡规则替身：默认无启用引用，供赠送停用的引用检查使用。"""

    def __init__(self):
        self.rules = []
        self.list_calls = []
        self.locked_for_reward = []
        # 锁定复核的返回值覆盖：None 表示按 rules 计算，空列表模拟引用已消失。
        self.lock_active_override = None

    def list(self, query):
        self.list_calls.append(query)
        reward_id = query.reward_gym_card_product_id
        rows = [
            rule
            for rule in self.rules
            if rule.reward_gym_card_product_id == reward_id
            and (query.is_active is None or rule.is_active == query.is_active)
        ]
        start = (query.paging.page - 1) * query.paging.page_size
        page_rows = rows[start : start + query.paging.page_size]
        return page_rows, len(rows)

    def lock_active_for_reward(self, reward_product_id):
        self.locked_for_reward.append(reward_product_id)
        if self.lock_active_override is not None:
            return self.lock_active_override
        return [
            rule
            for rule in self.rules
            if rule.reward_gym_card_product_id == reward_product_id and rule.is_active
        ]


class _FakeLessonPackageRepo:
    def __init__(self):
        self.locked = []

    def lock(self, product_id):
        self.locked.append(product_id)
        return object()


class ServiceTestBase(unittest.TestCase):
    def setUp(self):
        self.repo = _FakeRepo()
        self.gift_rules = _FakeGiftRuleRepo()
        self.packages = _FakeLessonPackageRepo()
        self.auth = _FakeAuth()
        patcher = patch.object(
            service_module, "GymCardProductRepository", lambda session: self.repo
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(
            service_module, "LessonPackageGiftRuleRepository", lambda session: self.gift_rules
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(
            service_module, "LessonPackageProductRepository", lambda session: self.packages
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
        self.assertSequenceEqual(self.repo.calls, [])

    def test_toggle_requires_admin(self):
        with self.assertRaises(PermissionDenied):
            self.service.set_gym_card_product_gift_enabled(None, _actor("receptionist"), 7, True)
        self.assertSequenceEqual(self.repo.calls, [])


def _rule(**overrides):
    """构造赠卡规则替身行：默认启用、以产品 7 为奖励、触发产品为课包 3。"""
    values = dict(
        id=11,
        trigger_product_id=3,
        reward_gym_card_product_id=7,
        reward_quantity=1,
        activation_policy="immediate",
        version=1,
        is_active=True,
        active_trigger_product_id=3,
        created_at=NOW,
        updated_at=NOW,
    )
    values.update(overrides)
    return LessonPackageGiftRule(**values)


class GiftDisableTest(ServiceTestBase):
    """赠送停用的引用检查：普通查询解析引用，再按锁序复核后放行或拒绝。"""

    def test_disable_blocked_while_referenced(self):
        self.gift_rules.rules = [_rule()]
        with self.assertRaises(InvalidState) as ctx:
            self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)

        self.assertIn("1 条", str(ctx.exception))
        self.assertNotIn("set_duration_gift_enabled", self.repo.calls)

    def test_disable_blocked_reports_actual_count(self):
        self.gift_rules.rules = [_rule(id=11), _rule(id=12)]
        with self.assertRaises(InvalidState) as ctx:
            self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)
        self.assertIn("2 条", str(ctx.exception))

    def test_disable_allowed_when_no_active_references(self):
        self.gift_rules.rules = [_rule(is_active=False)]
        view = self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)

        self.assertFalse(view.is_gift_enabled)
        self.assertEqual(self.repo.calls, ["lock", "set_duration_gift_enabled"])
        self.assertEqual(self.gift_rules.locked_for_reward, [7])

    def test_no_reference_path_checks_locked_references_before_root_lock(self):
        """无引用停用路径：先以锁定读复核引用，再锁根表写入。"""
        self.gift_rules.rules = [_rule(is_active=False)]

        lock_order = []
        original_lock = self.repo.lock
        self.repo.lock = lambda product_id: (
            lock_order.append("lock") or original_lock(product_id)
        )
        original_locked_for_reward = self.gift_rules.lock_active_for_reward

        def record_locked(reward_product_id):
            lock_order.append("lock_active_for_reward")
            return original_locked_for_reward(reward_product_id)

        self.gift_rules.lock_active_for_reward = record_locked

        view = self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)

        self.assertFalse(view.is_gift_enabled)
        self.assertEqual(lock_order, ["lock_active_for_reward", "lock"])
        self.assertIn("set_duration_gift_enabled", self.repo.calls)

    def test_no_reference_path_rejects_when_lock_finds_reference(self):
        """无引用停用路径的锁定复核非空：并发事务刚启用引用规则，拒绝且不写入。"""
        self.gift_rules.rules = []
        # 普通查询（list）返回空，模拟快照无引用；锁定读返回一条，模拟复核时引用已出现。
        self.gift_rules.lock_active_override = [_rule()]
        with self.assertRaises(InvalidState) as ctx:
            self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)

        self.assertIn("1 条", str(ctx.exception))
        self.assertNotIn("set_duration_gift_enabled", self.repo.calls)
        self.assertNotIn("lock", self.repo.calls)

    def test_disable_continues_when_references_vanish_before_lock(self):
        """普通查询发现引用，但锁定复核时引用已被另一事务停用：继续停用。"""
        self.gift_rules.rules = [_rule()]
        self.gift_rules.lock_active_override = []

        view = self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)
        self.assertFalse(view.is_gift_enabled)
        self.assertIn("set_duration_gift_enabled", self.repo.calls)

    def test_disable_idempotent_when_already_disabled_with_references(self):
        """复核发现赠送资格已被另一事务停用：返回当前视图，不再拒绝也不再写入。"""
        self.gift_rules.rules = [_rule()]
        self.repo.child = _duration_child(is_gift_enabled=False)

        view = self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)

        self.assertFalse(view.is_gift_enabled)
        self.assertNotIn("set_duration_gift_enabled", self.repo.calls)

    def test_enable_skips_reference_check(self):
        view = self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, True)

        self.assertTrue(view.is_gift_enabled)
        self.assertEqual(self.gift_rules.list_calls, [])

    def test_locks_in_contract_order_when_referenced(self):
        """有引用时锁序：触发课包产品（主键升序）→ 启用规则锁 → 根记录与子表。"""
        self.gift_rules.rules = [
            _rule(trigger_product_id=5, active_trigger_product_id=5),
            _rule(id=12, trigger_product_id=3, active_trigger_product_id=3),
        ]
        # 复核时引用已被另一事务停用，放行停用；锁调用顺序仍被记录。
        self.gift_rules.lock_active_override = []

        # _FakeRepo.lock / lock_duration 不记入 calls，用本地序列记录加锁顺序。
        lock_order = []
        original_lock = self.repo.lock
        original_lock_duration = self.repo.lock_duration
        self.repo.lock = lambda product_id: (
            lock_order.append("lock") or original_lock(product_id)
        )
        self.repo.lock_duration = lambda product_id: (
            lock_order.append("lock_duration") or original_lock_duration(product_id)
        )

        self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)

        self.assertEqual(self.packages.locked, [3, 5])
        self.assertEqual(self.gift_rules.locked_for_reward, [7])
        self.assertEqual(lock_order, ["lock", "lock_duration"])
        self.assertIn("set_duration_gift_enabled", self.repo.calls)

    def test_reference_query_uses_list_with_reward_filter(self):
        self.gift_rules.rules = [_rule()]
        with self.assertRaises(InvalidState):
            self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)

        self.assertEqual(len(self.gift_rules.list_calls), 1)
        query = self.gift_rules.list_calls[0]
        self.assertEqual(query.reward_gym_card_product_id, 7)
        self.assertTrue(query.is_active)

    def test_disable_reference_pagination_ends_by_cumulative_count(self):
        """引用规则超过单页（101 条）时按累计已读条数结束翻页，停用返回引用拒绝。"""
        self.gift_rules.rules = [
            _rule(id=product_id, trigger_product_id=product_id,
                  active_trigger_product_id=product_id)
            for product_id in range(1001, 1102)
        ]
        original_list = self.gift_rules.list
        list_calls = []

        def list_with_hang_guard(query):
            # 防挂保护：修正前的结束条件对 101 条永不成立，第 4 次调用起直接失败，
            # 让用例失败于这条断言而不是无限翻空页。
            list_calls.append(query)
            if len(list_calls) > 3:
                raise AssertionError("引用规则的翻页没有结束")
            return original_list(query)

        self.gift_rules.list = list_with_hang_guard

        with self.assertRaises(InvalidState) as ctx:
            self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)

        self.assertIn("101 条", str(ctx.exception))
        # 第 1 页读 100 条、第 2 页读 1 条即读完（total 恒为 101）。
        self.assertEqual(len(list_calls), 2)
        self.assertEqual(self.gift_rules.locked_for_reward, [7])


class GiftViewRootRecordTest(ServiceTestBase):
    """赠送启停返回视图的根记录取锁定行：等锁期间提交的改写不回退到锁前快照。

    把替身的普通读 get 换成返回旧快照根记录（可销售），而 repo.root 是锁定行
    （已停售）：返回视图若用快照行组装，is_sale_enabled 会是 True。
    """

    def _prepare_stale_snapshot(self):
        self.repo.get = lambda product_id: _root(is_sale_enabled=True)
        self.repo.root = _root(is_sale_enabled=False)

    def test_enable_view_root_uses_locked_row(self):
        self._prepare_stale_snapshot()

        view = self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, True)

        self.assertIs(view.is_sale_enabled, False)
        self.assertIn("set_duration_gift_enabled", self.repo.calls)

    def test_disable_without_reference_view_root_uses_locked_row(self):
        self.gift_rules.rules = []
        self._prepare_stale_snapshot()

        view = self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)

        self.assertIs(view.is_sale_enabled, False)
        self.assertIn("set_duration_gift_enabled", self.repo.calls)

    def test_disable_when_references_vanish_view_root_uses_locked_row(self):
        self.gift_rules.rules = [_rule()]
        self.gift_rules.lock_active_override = []
        self._prepare_stale_snapshot()

        view = self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)

        self.assertIs(view.is_sale_enabled, False)
        self.assertIn("set_duration_gift_enabled", self.repo.calls)

    def test_idempotent_disable_view_root_uses_locked_row(self):
        self.gift_rules.rules = [_rule()]
        self.repo.child = _duration_child(is_gift_enabled=False)
        self._prepare_stale_snapshot()

        view = self.service.set_gym_card_product_gift_enabled(None, _actor(), 7, False)

        self.assertIs(view.is_sale_enabled, False)
        self.assertNotIn("set_duration_gift_enabled", self.repo.calls)


if __name__ == "__main__":
    unittest.main(verbosity=2)
