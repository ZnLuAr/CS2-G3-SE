"""私教课包产品服务单元测试：权限、校验、视图组装与查询范围。"""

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

import src.services.lesson_package_product_service as service_module  # noqa: E402
from src.errors import (  # noqa: E402
    ConflictError,
    InvalidInputError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
)
from src.models.contracts import (  # noqa: E402
    Actor,
    GiftRuleRevisionInput,
    LessonPackageGiftRuleInput,
    LessonPackageGiftRuleQuery,
    LessonPackageProductTerms,
    LessonPackageProductView,
    NamedQuery,
    PageRequest,
)
from src.models.gym_card_product import (  # noqa: E402
    DurationGymCardProduct,
    GymCardProduct,
)
from src.models.lesson_package_gift_rule import LessonPackageGiftRule  # noqa: E402
from src.models.lesson_package_product import LessonPackageProduct  # noqa: E402
from src.services.lesson_package_product_service import (  # noqa: E402
    LessonPackageProductService,
)

NOW = datetime(2026, 12, 1, 5, 0, 0, tzinfo=timezone.utc)


def _actor(role="admin", account_id=10):
    if role == "member":
        return Actor(account_id=account_id, role="member", member_id=1, coach_id=None)
    if role == "coach":
        return Actor(account_id=account_id, role="coach", member_id=None, coach_id=1)
    return Actor(account_id=account_id, role=role, member_id=None, coach_id=None)


class _FakeAuth:
    def __init__(self, actor=None):
        self._actor = actor

    def verify_actor(self, session, actor):
        return self._actor or actor


def _terms(**overrides):
    values = dict(
        name="私教 20 节", price=Decimal("4000.00"), lesson_credits=20, valid_days=180
    )
    values.update(overrides)
    return LessonPackageProductTerms(**values)


def _product(**overrides):
    values = dict(
        id=7,
        name="私教 20 节",
        price=Decimal("4000.00"),
        lesson_credits=20,
        valid_days=180,
        is_sale_enabled=True,
        created_at=NOW,
        updated_at=NOW,
    )
    values.update(overrides)
    return LessonPackageProduct(**values)


class _FakeRepo:
    def __init__(self):
        self.product = _product()
        self.rows = []
        self.total = 0
        self.list_query = None
        self.calls = []

    def create(self, terms):
        self.calls.append("create")
        self.product = _product(
            name=terms.name,
            price=terms.price,
            lesson_credits=terms.lesson_credits,
            valid_days=terms.valid_days,
        )
        return self.product

    def get(self, product_id):
        return self.product

    def lock(self, product_id):
        self.calls.append("lock")
        return self.product

    def list(self, query):
        self.list_query = query
        return self.rows, self.total

    def update_terms(self, product_id, terms):
        self.calls.append("update_terms")
        self.product = _product(
            id=product_id,
            name=terms.name,
            price=terms.price,
            lesson_credits=terms.lesson_credits,
            valid_days=terms.valid_days,
        )
        return self.product

    def set_sale_enabled(self, product_id, enabled):
        self.calls.append("set_sale_enabled")
        self.product = _product(id=product_id, is_sale_enabled=enabled)
        return self.product


class ServiceTestBase(unittest.TestCase):
    def setUp(self):
        self.repo = _FakeRepo()
        patcher = patch.object(
            service_module, "LessonPackageProductRepository", lambda session: self.repo
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.service = LessonPackageProductService(_FakeAuth())


class CreateTest(ServiceTestBase):
    def test_creates_product_and_returns_view(self):
        view = self.service.create_lesson_package_product(
            None, _actor(), _terms(name="  私教 20 节  ")
        )

        self.assertIsInstance(view, LessonPackageProductView)
        self.assertEqual(view.terms.name, "私教 20 节")
        self.assertEqual(view.terms.price, Decimal("4000.00"))
        self.assertEqual(view.terms.lesson_credits, 20)
        self.assertEqual(view.terms.valid_days, 180)
        self.assertTrue(view.is_sale_enabled)
        self.assertEqual(self.repo.calls, ["create"])

    def test_accepts_none_valid_days(self):
        view = self.service.create_lesson_package_product(
            None, _actor(), _terms(valid_days=None)
        )
        self.assertIsNone(view.terms.valid_days)

    def test_rejects_non_admin(self):
        for role in ("receptionist", "member", "coach"):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                self.service.create_lesson_package_product(None, _actor(role), _terms())
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_bad_name(self):
        for bad in ("", "   ", "x" * 101, 123):
            with self.subTest(name=bad), self.assertRaises(InvalidInputError):
                self.service.create_lesson_package_product(None, _actor(), _terms(name=bad))
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_bad_price(self):
        for bad in (Decimal("0.00"), Decimal("100000000.00"), Decimal("1.001"), 4000):
            with self.subTest(price=bad), self.assertRaises(InvalidInputError):
                self.service.create_lesson_package_product(None, _actor(), _terms(price=bad))
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_bad_lesson_credits(self):
        for bad in (0, -1, "20", True):
            with self.subTest(credits=bad), self.assertRaises(InvalidInputError):
                self.service.create_lesson_package_product(
                    None, _actor(), _terms(lesson_credits=bad)
                )
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_bad_valid_days(self):
        for bad in (0, -1, "180", True):
            with self.subTest(valid_days=bad), self.assertRaises(InvalidInputError):
                self.service.create_lesson_package_product(
                    None, _actor(), _terms(valid_days=bad)
                )
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_unknown_terms_type(self):
        with self.assertRaises(InvalidInputError):
            self.service.create_lesson_package_product(None, _actor(), object())
        self.assertSequenceEqual(self.repo.calls, [])


class UpdateTest(ServiceTestBase):
    def test_updates_terms(self):
        view = self.service.update_lesson_package_product(
            None, _actor(), 7, _terms(name="私教 30 节", lesson_credits=30)
        )

        self.assertEqual(view.terms.name, "私教 30 节")
        self.assertEqual(view.terms.lesson_credits, 30)
        # 写入在产品锁内完成：先 lock 再 update。
        self.assertEqual(self.repo.calls, ["lock", "update_terms"])

    def test_rejects_missing_product(self):
        self.repo.product = None
        with self.assertRaises(NotFoundError):
            self.service.update_lesson_package_product(None, _actor(), 7, _terms())
        self.assertSequenceEqual(self.repo.calls, ["lock"])

    def test_rejects_invalid_product_id(self):
        for bad in (0, -1, "7", True):
            with self.subTest(product_id=bad), self.assertRaises(InvalidInputError):
                self.service.update_lesson_package_product(None, _actor(), bad, _terms())
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_non_admin(self):
        with self.assertRaises(PermissionDenied):
            self.service.update_lesson_package_product(
                None, _actor("receptionist"), 7, _terms()
            )
        self.assertSequenceEqual(self.repo.calls, [])


class GetTest(ServiceTestBase):
    def test_admin_sees_disabled(self):
        self.repo.product = _product(is_sale_enabled=False)
        view = self.service.get_lesson_package_product(None, _actor(), 7)
        self.assertFalse(view.is_sale_enabled)

    def test_receptionist_cannot_see_disabled(self):
        self.repo.product = _product(is_sale_enabled=False)
        with self.assertRaises(NotFoundError):
            self.service.get_lesson_package_product(None, _actor("receptionist"), 7)

    def test_rejects_member_and_coach(self):
        for role in ("member", "coach"):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                self.service.get_lesson_package_product(None, _actor(role), 7)
        self.assertSequenceEqual(self.repo.calls, [])

    def test_missing_raises_not_found(self):
        self.repo.product = None
        with self.assertRaises(NotFoundError):
            self.service.get_lesson_package_product(None, _actor(), 7)
        self.assertSequenceEqual(self.repo.calls, [])


class ListTest(ServiceTestBase):
    def test_admin_query_passthrough(self):
        self.repo.rows = [_product()]
        self.repo.total = 1
        page = self.service.list_lesson_package_products(
            None,
            _actor(),
            NamedQuery(keyword=" 私教 ", is_active=None, paging=PageRequest(page=2, page_size=10)),
        )

        self.assertEqual(page.total, 1)
        self.assertEqual(page.page, 2)
        self.assertEqual(page.page_size, 10)
        self.assertEqual(len(page.items), 1)
        self.assertEqual(self.repo.list_query.keyword, "私教")
        self.assertIsNone(self.repo.list_query.is_active)

    def test_receptionist_forced_to_saleable(self):
        self.repo.rows = [_product()]
        self.repo.total = 1
        self.service.list_lesson_package_products(
            None, _actor("receptionist"), NamedQuery()
        )
        self.assertTrue(self.repo.list_query.is_active)

    def test_rejects_missing_paging(self):
        """paging 被显式置 None 时应抛 InvalidInputError，而不是 AttributeError。"""
        with self.assertRaises(InvalidInputError):
            self.service.list_lesson_package_products(None, _actor(), NamedQuery(paging=None))
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_invalid_paging(self):
        for paging in (
            PageRequest(page=0),
            PageRequest(page=1, page_size=0),
            PageRequest(page=1, page_size=101),
        ):
            with self.subTest(paging=paging), self.assertRaises(InvalidInputError):
                self.service.list_lesson_package_products(None, _actor(), NamedQuery(paging=paging))
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_overlong_keyword(self):
        with self.assertRaises(InvalidInputError):
            self.service.list_lesson_package_products(
                None, _actor(), NamedQuery(keyword="x" * 101)
            )
        self.assertSequenceEqual(self.repo.calls, [])

    def test_rejects_member_and_coach(self):
        for role in ("member", "coach"):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                self.service.list_lesson_package_products(None, _actor(role), NamedQuery())
        self.assertSequenceEqual(self.repo.calls, [])


class ToggleTest(ServiceTestBase):
    def test_toggle_sale_enabled(self):
        view = self.service.set_lesson_package_product_sale_enabled(None, _actor(), 7, False)
        self.assertFalse(view.is_sale_enabled)
        # 写入在产品锁内完成：先 lock 再 update。
        self.assertEqual(self.repo.calls, ["lock", "set_sale_enabled"])

    def test_requires_bool(self):
        for bad in (0, 1, "true", None):
            with self.subTest(value=bad), self.assertRaises(InvalidInputError):
                self.service.set_lesson_package_product_sale_enabled(None, _actor(), 7, bad)
        self.assertSequenceEqual(self.repo.calls, [])

    def test_missing_raises_not_found(self):
        self.repo.product = None
        with self.assertRaises(NotFoundError):
            self.service.set_lesson_package_product_sale_enabled(None, _actor(), 7, False)
        self.assertSequenceEqual(self.repo.calls, ["lock"])

    def test_requires_admin(self):
        with self.assertRaises(PermissionDenied):
            self.service.set_lesson_package_product_sale_enabled(
                None, _actor("receptionist"), 7, True
            )
        self.assertSequenceEqual(self.repo.calls, [])


NOW_RULE = datetime(2026, 12, 1, 6, 0, 0, tzinfo=timezone.utc)


def _rule(**overrides):
    values = dict(
        id=11,
        trigger_product_id=3,
        reward_gym_card_product_id=7,
        reward_quantity=1,
        activation_policy="immediate",
        version=1,
        is_active=True,
        active_trigger_product_id=3,
        created_at=NOW_RULE,
        updated_at=NOW_RULE,
    )
    values.update(overrides)
    return LessonPackageGiftRule(**values)


def _rule_input(**overrides):
    values = dict(
        trigger_product_id=3,
        reward_gym_card_product_id=7,
        reward_quantity=1,
        activation_policy="immediate",
    )
    values.update(overrides)
    return LessonPackageGiftRuleInput(**values)


def _revision(**overrides):
    values = dict(
        reward_gym_card_product_id=7,
        reward_quantity=1,
        activation_policy="immediate",
    )
    values.update(overrides)
    return GiftRuleRevisionInput(**values)


def _card_root(**overrides):
    values = dict(
        id=7,
        kind="duration",
        name="年卡",
        price=None,
        is_sale_enabled=True,
        created_at=NOW_RULE,
        updated_at=NOW_RULE,
    )
    values.update(overrides)
    return GymCardProduct(**values)


def _card_child(**overrides):
    values = dict(
        product_id=7,
        kind="duration",
        valid_days=365,
        start_policy="immediate",
        is_gift_enabled=True,
    )
    values.update(overrides)
    return DurationGymCardProduct(**values)


class _FakeGiftRuleRepo:
    """赠卡规则仓储替身：记录方法调用顺序，供锁序与幂等断言。"""

    def __init__(self):
        self.rules = [_rule()]
        self.calls = []
        self.versions_override = None
        self.active_override = None

    def get(self, rule_id):
        self.calls.append(("get", rule_id))
        for rule in self.rules:
            if rule.id == rule_id:
                return rule
        return None

    def lock(self, rule_id):
        self.calls.append(("lock", rule_id))
        return self.get(rule_id)

    def list(self, query):
        self.calls.append(("list", query))
        return self.rules, len(self.rules)

    def lock_versions_for_trigger(self, trigger_product_id):
        self.calls.append(("lock_versions_for_trigger", trigger_product_id))
        if self.versions_override is not None:
            return self.versions_override
        return [rule for rule in self.rules if rule.trigger_product_id == trigger_product_id]

    def lock_active_for_reward(self, reward_product_id):
        self.calls.append(("lock_active_for_reward", reward_product_id))
        return self.active_override or []

    def create_version(self, data, version, is_active):
        self.calls.append(("create_version", data, version, is_active))
        next_id = max((rule.id for rule in self.rules), default=10) + 1
        created = _rule(
            id=next_id,
            trigger_product_id=data.trigger_product_id,
            reward_gym_card_product_id=data.reward_gym_card_product_id,
            reward_quantity=data.reward_quantity,
            activation_policy=data.activation_policy,
            version=version,
            is_active=is_active,
            active_trigger_product_id=data.trigger_product_id if is_active else None,
        )
        self.rules.append(created)
        return created

    def set_active(self, rule_id, active):
        self.calls.append(("set_active", rule_id, active))
        updated = None
        new_rules = []
        for rule in self.rules:
            if rule.id == rule_id:
                updated = _rule(
                    **{
                        **{
                            key: getattr(rule, key)
                            for key in (
                                "id", "trigger_product_id", "reward_gym_card_product_id",
                                "reward_quantity", "activation_policy", "version",
                                "created_at", "updated_at",
                            )
                        },
                        "is_active": active,
                        "active_trigger_product_id": (
                            rule.trigger_product_id if active else None
                        ),
                    }
                )
                new_rules.append(updated)
            else:
                new_rules.append(rule)
        self.rules = new_rules
        return updated


class _FakeCardRepo:
    def __init__(self):
        self.root = _card_root()
        self.child = _card_child()
        self.calls = []

    def get(self, product_id):
        self.calls.append(("get", product_id))
        return self.root

    def lock(self, product_id):
        self.calls.append(("lock", product_id))
        return self.root

    def lock_duration(self, product_id):
        self.calls.append(("lock_duration", product_id))
        return self.child if self.root.kind == "duration" else None


def _call_keys(calls: list) -> list:
    """把共享调用日志压成可比较的键：字符串元素原样，元组元素取方法名与参数。

    create_version 的元素带条款对象，只保留方法名，比较不依赖条款对象的相等性。
    """
    keys = []
    for call in calls:
        if isinstance(call, str):
            keys.append(call)
        elif call[0] == "create_version":
            keys.append((call[0],))
        else:
            keys.append(call[:2])
    return keys


class GiftServiceTestBase(ServiceTestBase):
    """赠卡规则用例基座：在产品替身之上追加赠卡规则与卡产品替身。"""

    def setUp(self):
        super().setUp()
        self.gift_rules = _FakeGiftRuleRepo()
        self.cards = _FakeCardRepo()
        for target, factory in (
            ("LessonPackageGiftRuleRepository", lambda session: self.gift_rules),
            ("GymCardProductRepository", lambda session: self.cards),
        ):
            patcher = patch.object(service_module, target, factory)
            patcher.start()
            self.addCleanup(patcher.stop)


class GiftRuleGetTest(GiftServiceTestBase):
    def test_admin_gets_rule(self):
        view = self.service.get_gift_rule(None, _actor(), 11)

        self.assertEqual(view.id, 11)
        self.assertEqual(view.trigger_product_id, 3)
        self.assertEqual(view.version, 1)
        self.assertTrue(view.is_active)
        self.assertIsNotNone(view.created_at.tzinfo)

    def test_rejects_non_admin(self):
        for role in ("receptionist", "member", "coach"):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                self.service.get_gift_rule(None, _actor(role), 11)

    def test_missing_raises_not_found(self):
        with self.assertRaises(NotFoundError):
            self.service.get_gift_rule(None, _actor(), 999)

    def test_rejects_invalid_rule_id(self):
        for bad in (0, -1, "11", True, None):
            with self.subTest(rule_id=bad), self.assertRaises(InvalidInputError):
                self.service.get_gift_rule(None, _actor(), bad)


class GiftRuleListTest(GiftServiceTestBase):
    def test_admin_query_passthrough(self):
        query = LessonPackageGiftRuleQuery(
            trigger_product_id=3, is_active=True,
            paging=PageRequest(page=2, page_size=10),
        )
        page = self.service.list_gift_rules(None, _actor(), query)

        self.assertEqual(page.total, 1)
        self.assertEqual(page.page, 2)
        self.assertEqual(page.page_size, 10)
        self.assertEqual(len(page.items), 1)
        self.assertEqual(page.items[0].id, 11)
        sent = self.gift_rules.calls[0]
        self.assertEqual(sent[0], "list")
        self.assertEqual(sent[1].paging.page, 2)

    def test_rejects_non_admin(self):
        for role in ("receptionist", "member", "coach"):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                self.service.list_gift_rules(
                    None, _actor(role), LessonPackageGiftRuleQuery()
                )

    def test_rejects_invalid_paging(self):
        for paging in (
            None,
            PageRequest(page=0),
            PageRequest(page=1, page_size=0),
            PageRequest(page=1, page_size=101),
        ):
            with self.subTest(paging=paging), self.assertRaises(InvalidInputError):
                self.service.list_gift_rules(
                    None, _actor(), LessonPackageGiftRuleQuery(paging=paging)
                )

    def test_rejects_bad_filters(self):
        for bad in (0, -1, "3", True):
            with self.subTest(trigger=bad), self.assertRaises(InvalidInputError):
                self.service.list_gift_rules(
                    None, _actor(), LessonPackageGiftRuleQuery(trigger_product_id=bad)
                )
        with self.assertRaises(InvalidInputError):
            self.service.list_gift_rules(
                None, _actor(), LessonPackageGiftRuleQuery(is_active=1)
            )


class CreateGiftRuleTest(GiftServiceTestBase):
    def test_creates_version1_active(self):
        self.gift_rules.rules = []
        view = self.service.create_gift_rule(None, _actor(), _rule_input())

        self.assertEqual(view.version, 1)
        self.assertTrue(view.is_active)
        self.assertEqual(view.trigger_product_id, 3)

    def test_locks_in_contract_order(self):
        self.gift_rules.rules = []
        # 三个替身的 calls 指向同一个日志：元素形状区分来源（产品仓储记字符串，
        # 规则与卡仓储记元组），可以断言跨仓储的完整加锁顺序。
        shared: list = []
        self.repo.calls = self.gift_rules.calls = self.cards.calls = shared
        self.service.create_gift_rule(None, _actor(), _rule_input())

        # 触发产品锁 → 规则版本锁 → 奖励卡根行锁 → 期限卡子表锁 → 写入新版本；
        # create_version 元素带条款对象，只比较方法名。
        self.assertEqual(_call_keys(shared), [
            "lock",
            ("lock_versions_for_trigger", 3),
            ("lock", 7),
            ("lock_duration", 7),
            ("create_version",),
        ])

    def test_rejects_existing_versions(self):
        with self.assertRaises(ConflictError):
            self.service.create_gift_rule(None, _actor(), _rule_input())
        self.assertNotIn("create_version", [call[0] for call in self.gift_rules.calls])

    def test_rejects_missing_trigger(self):
        self.repo.product = None
        with self.assertRaises(NotFoundError):
            self.service.create_gift_rule(None, _actor(), _rule_input())

    def test_rejects_missing_reward(self):
        self.gift_rules.rules = []
        self.cards.root = None
        with self.assertRaises(NotFoundError):
            self.service.create_gift_rule(None, _actor(), _rule_input())

    def test_rejects_reward_not_duration(self):
        self.gift_rules.rules = []
        self.cards.root = _card_root(kind="visit")
        with self.assertRaises(InvalidState):
            self.service.create_gift_rule(None, _actor(), _rule_input())

    def test_rejects_reward_not_gift_enabled(self):
        self.gift_rules.rules = []
        self.cards.child = _card_child(is_gift_enabled=False)
        with self.assertRaises(InvalidState):
            self.service.create_gift_rule(None, _actor(), _rule_input())

    def test_rejects_unsaleable_trigger(self):
        self.gift_rules.rules = []
        self.repo.product = LessonPackageProduct(
            id=3, name="私教 20 节", price=None, lesson_credits=20,
            valid_days=180, is_sale_enabled=False,
            created_at=NOW, updated_at=NOW,
        )
        with self.assertRaises(InvalidState):
            self.service.create_gift_rule(None, _actor(), _rule_input())

    def test_rejects_immediate_quantity_not_one(self):
        with self.assertRaises(InvalidInputError):
            self.service.create_gift_rule(
                None, _actor(), _rule_input(activation_policy="immediate", reward_quantity=2)
            )

    def test_rejects_bad_quantity(self):
        for bad in (0, -1, "1", True, 2**31):
            with self.subTest(quantity=bad), self.assertRaises(InvalidInputError):
                self.service.create_gift_rule(
                    None, _actor(), _rule_input(
                        activation_policy="append", reward_quantity=bad
                    )
                )

    def test_accepts_quantity_at_business_limit(self):
        """append 规则的奖励数量取业务上限 100：创建通过。"""
        self.gift_rules.rules = []
        view = self.service.create_gift_rule(
            None, _actor(), _rule_input(activation_policy="append", reward_quantity=100)
        )

        self.assertEqual(view.reward_quantity, 100)
        self.assertEqual(view.activation_policy, "append")

    def test_rejects_quantity_over_business_limit(self):
        """append 规则的奖励数量超过业务上限（101）：按输入不合法拒绝，不写新版本。"""
        self.gift_rules.rules = []
        with self.assertRaises(InvalidInputError) as ctx:
            self.service.create_gift_rule(
                None, _actor(), _rule_input(activation_policy="append", reward_quantity=101)
            )

        self.assertEqual(ctx.exception.message, "奖励数量必须是 1 到 100 的整数")
        self.assertNotIn("create_version", [call[0] for call in self.gift_rules.calls])

    def test_rejects_bad_policy(self):
        with self.assertRaises(InvalidInputError):
            self.service.create_gift_rule(
                None, _actor(), _rule_input(activation_policy="later")
            )

    def test_rejects_non_admin(self):
        for role in ("receptionist", "member", "coach"):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                self.service.create_gift_rule(None, _actor(role), _rule_input())


class ReplaceGiftRuleTest(GiftServiceTestBase):
    def test_creates_next_version_and_deactivates_original(self):
        self.gift_rules.rules = [
            _rule(version=2, is_active=False, active_trigger_product_id=None)
        ]
        view = self.service.replace_gift_rule(
            None, _actor(), 11, _revision(reward_gym_card_product_id=9)
        )

        self.assertEqual(view.version, 3)
        self.assertFalse(view.is_active)
        ops = [call[0] for call in self.gift_rules.calls]
        self.assertLess(ops.index("set_active"), ops.index("create_version"))
        deactivate = self.gift_rules.calls[ops.index("set_active")]
        create = self.gift_rules.calls[ops.index("create_version")]
        self.assertEqual(deactivate, ("set_active", 11, False))
        self.assertEqual(create[2], 3)

    def test_rejects_replacing_active_rule_when_trigger_unsaleable(self):
        """原版本启用且触发课包停售：替换出启用版本视同启用，任何写入前抛 InvalidState。"""
        self.repo.product = LessonPackageProduct(
            id=3, name="私教 20 节", price=None, lesson_credits=20,
            valid_days=180, is_sale_enabled=False,
            created_at=NOW, updated_at=NOW,
        )
        with self.assertRaises(InvalidState):
            self.service.replace_gift_rule(None, _actor(), 11, _revision())
        ops = [call[0] for call in self.gift_rules.calls]
        self.assertNotIn("set_active", ops)
        self.assertNotIn("create_version", ops)

    def test_replaces_inactive_rule_when_trigger_unsaleable(self):
        """原版本已停用：触发课包停售不拦替换，新版本继承停用状态。"""
        self.gift_rules.rules = [
            _rule(is_active=False, active_trigger_product_id=None)
        ]
        self.repo.product = LessonPackageProduct(
            id=3, name="私教 20 节", price=None, lesson_credits=20,
            valid_days=180, is_sale_enabled=False,
            created_at=NOW, updated_at=NOW,
        )
        view = self.service.replace_gift_rule(None, _actor(), 11, _revision())

        self.assertEqual(view.version, 2)
        self.assertFalse(view.is_active)

    def test_replaces_active_rule_when_trigger_saleable(self):
        """原版本启用且触发课包在售：替换成功，新版本继承启用状态。"""
        view = self.service.replace_gift_rule(None, _actor(), 11, _revision())

        self.assertEqual(view.version, 2)
        self.assertTrue(view.is_active)

    def test_accepts_quantity_at_business_limit(self):
        """append 规则的奖励数量取业务上限 100：替换出新版本。"""
        view = self.service.replace_gift_rule(
            None, _actor(), 11, _revision(activation_policy="append", reward_quantity=100)
        )

        self.assertEqual(view.version, 2)
        self.assertEqual(view.reward_quantity, 100)

    def test_rejects_quantity_over_business_limit(self):
        """append 规则的奖励数量超过业务上限（101）：按输入不合法拒绝，原版本不变。"""
        with self.assertRaises(InvalidInputError) as ctx:
            self.service.replace_gift_rule(
                None, _actor(), 11, _revision(activation_policy="append", reward_quantity=101)
            )

        self.assertEqual(ctx.exception.message, "奖励数量必须是 1 到 100 的整数")
        ops = [call[0] for call in self.gift_rules.calls]
        self.assertNotIn("set_active", ops)
        self.assertNotIn("create_version", ops)

    def test_rejects_when_later_version_exists(self):
        self.gift_rules.rules = [
            _rule(),
            _rule(id=12, version=2, is_active=False, active_trigger_product_id=None),
        ]
        with self.assertRaises(ConflictError):
            self.service.replace_gift_rule(None, _actor(), 11, _revision())
        self.assertNotIn("create_version", [call[0] for call in self.gift_rules.calls])
        self.assertNotIn("set_active", [call[0] for call in self.gift_rules.calls])

    def test_inherits_is_active_from_locked_row(self):
        """快照启用、锁内已停用：新版本继承锁内行的停用状态，不复活被停用的规则。"""
        snapshot = _rule(is_active=True)
        locked = _rule(is_active=False, active_trigger_product_id=None)
        self.gift_rules.rules = [snapshot]
        self.gift_rules.versions_override = [locked]
        view = self.service.replace_gift_rule(None, _actor(), 11, _revision())

        self.assertFalse(view.is_active)
        create = next(call for call in self.gift_rules.calls if call[0] == "create_version")
        self.assertIs(create[3], False)

    def test_missing_rule_raises_not_found(self):
        with self.assertRaises(NotFoundError):
            self.service.replace_gift_rule(None, _actor(), 999, _revision())

    def test_locks_in_contract_order(self):
        # 三个替身的 calls 指向同一个日志：元素形状区分来源（产品仓储记字符串，
        # 规则与卡仓储记元组），可以断言跨仓储的完整加锁顺序。
        shared: list = []
        self.repo.calls = self.gift_rules.calls = self.cards.calls = shared
        self.service.replace_gift_rule(None, _actor(), 11, _revision())

        # 普通读定位触发产品 → 触发产品锁 → 规则版本锁 → 奖励卡根行锁 →
        # 期限卡子表锁 → 停用旧版本 → 写入新版本；create_version 元素带条款
        # 对象，只比较方法名。
        self.assertEqual(_call_keys(shared), [
            ("get", 11),
            "lock",
            ("lock_versions_for_trigger", 3),
            ("lock", 7),
            ("lock_duration", 7),
            ("set_active", 11),
            ("create_version",),
        ])

    def test_rejects_non_admin(self):
        for role in ("receptionist", "member", "coach"):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                self.service.replace_gift_rule(None, _actor(role), 11, _revision())


class SetGiftRuleActiveTest(GiftServiceTestBase):
    def test_activate_checks_and_writes(self):
        self.gift_rules.rules = [_rule(is_active=False, active_trigger_product_id=None)]
        view = self.service.set_gift_rule_active(None, _actor(), 11, True)

        self.assertTrue(view.is_active)
        rule_ops = [call[0] for call in self.gift_rules.calls]
        self.assertIn("lock_versions_for_trigger", rule_ops)
        card_ops = [call[0] for call in self.cards.calls]
        self.assertEqual(card_ops, ["lock", "lock_duration"])
        self.assertIn(("set_active", 11, True), self.gift_rules.calls)

    def test_activate_rejects_other_active_version(self):
        self.gift_rules.rules = [
            _rule(),
            _rule(id=12, version=2, is_active=False, active_trigger_product_id=None),
        ]
        self.gift_rules.versions_override = self.gift_rules.rules
        with self.assertRaises(ConflictError):
            self.service.set_gift_rule_active(None, _actor(), 12, True)

    def test_activate_rejects_ineligible_reward(self):
        self.gift_rules.rules = [_rule(is_active=False, active_trigger_product_id=None)]
        self.cards.child = _card_child(is_gift_enabled=False)
        with self.assertRaises(InvalidState):
            self.service.set_gift_rule_active(None, _actor(), 11, True)

    def test_activate_rejects_unsaleable_trigger(self):
        self.gift_rules.rules = [_rule(is_active=False, active_trigger_product_id=None)]
        self.repo.product = LessonPackageProduct(
            id=3, name="私教 20 节", price=None, lesson_credits=20,
            valid_days=180, is_sale_enabled=False,
            created_at=NOW, updated_at=NOW,
        )
        with self.assertRaises(InvalidState):
            self.service.set_gift_rule_active(None, _actor(), 11, True)

    def test_activate_idempotent_returns_current_view(self):
        """目标已启用：直接返回当前 View，不复查并存与资格，不锁奖励产品。"""
        view = self.service.set_gift_rule_active(None, _actor(), 11, True)

        self.assertTrue(view.is_active)
        rule_ops = [call[0] for call in self.gift_rules.calls]
        self.assertNotIn("set_active", rule_ops)
        self.assertEqual(self.cards.calls, [])

    def test_deactivate_idempotent_returns_current_view(self):
        self.gift_rules.rules = [_rule(is_active=False, active_trigger_product_id=None)]
        view = self.service.set_gift_rule_active(None, _actor(), 11, False)

        self.assertFalse(view.is_active)
        self.assertNotIn("set_active", [call[0] for call in self.gift_rules.calls])
        self.assertEqual(self.cards.calls, [])

    def test_deactivate_writes_when_active(self):
        view = self.service.set_gift_rule_active(None, _actor(), 11, False)

        self.assertFalse(view.is_active)
        self.assertIn(("set_active", 11, False), self.gift_rules.calls)

    def test_deactivate_idempotent_judged_by_locked_row(self):
        """快照启用、锁内已停用：幂等判断以锁定行为准，不重复写入并返回当前视图。"""
        snapshot = _rule(is_active=True)
        locked = _rule(is_active=False, active_trigger_product_id=None)
        self.gift_rules.rules = [snapshot]
        self.gift_rules.versions_override = [locked]
        view = self.service.set_gift_rule_active(None, _actor(), 11, False)

        self.assertFalse(view.is_active)
        self.assertNotIn("set_active", [call[0] for call in self.gift_rules.calls])
        self.assertEqual(self.cards.calls, [])

    def test_deactivate_writes_when_concurrently_activated(self):
        """快照停用、锁内已被并发启用：停用照常写入并返回停用视图。"""
        snapshot = _rule(is_active=False, active_trigger_product_id=None)
        locked = _rule(is_active=True)
        self.gift_rules.rules = [snapshot]
        self.gift_rules.versions_override = [locked]
        view = self.service.set_gift_rule_active(None, _actor(), 11, False)

        self.assertIn(("set_active", 11, False), self.gift_rules.calls)
        self.assertFalse(view.is_active)

    def test_activate_writes_when_concurrently_deactivated(self):
        """快照启用、锁内已被并发停用：启用照常写入并返回启用视图。"""
        snapshot = _rule(is_active=True)
        locked = _rule(is_active=False, active_trigger_product_id=None)
        self.gift_rules.rules = [snapshot]
        self.gift_rules.versions_override = [locked]
        view = self.service.set_gift_rule_active(None, _actor(), 11, True)

        self.assertIn(("set_active", 11, True), self.gift_rules.calls)
        self.assertTrue(view.is_active)

    def test_activate_idempotent_judged_by_locked_row(self):
        """快照停用、锁内已启用：按锁内行视为重复启用，不写入。"""
        snapshot = _rule(is_active=False, active_trigger_product_id=None)
        locked = _rule(is_active=True)
        self.gift_rules.rules = [snapshot]
        self.gift_rules.versions_override = [locked]
        view = self.service.set_gift_rule_active(None, _actor(), 11, True)

        self.assertTrue(view.is_active)
        self.assertNotIn("set_active", [call[0] for call in self.gift_rules.calls])
        self.assertEqual(self.cards.calls, [])

    def test_activate_checks_reward_from_locked_row(self):
        """快照的奖励产品与锁定行不同：启用检查的奖励产品编号取锁定行。"""
        snapshot = _rule(is_active=False, active_trigger_product_id=None, id=13)
        locked = _rule(
            id=13, is_active=False, active_trigger_product_id=None,
            reward_gym_card_product_id=9,
        )
        self.gift_rules.rules = [snapshot]
        self.gift_rules.versions_override = [locked]
        self.service.set_gift_rule_active(None, _actor(), 13, True)

        card_ops = [call[1] for call in self.cards.calls]
        self.assertEqual(card_ops, [9, 9])

    def test_rejects_invalid_rule_id(self):
        for bad in (0, -1, "11", True):
            with self.subTest(rule_id=bad), self.assertRaises(InvalidInputError):
                self.service.set_gift_rule_active(None, _actor(), bad, True)

    def test_rejects_non_bool_active(self):
        for bad in (0, 1, "true", None):
            with self.subTest(active=bad), self.assertRaises(InvalidInputError):
                self.service.set_gift_rule_active(None, _actor(), 11, bad)

    def test_rejects_non_admin(self):
        for role in ("receptionist", "member", "coach"):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                self.service.set_gift_rule_active(None, _actor(role), 11, True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
