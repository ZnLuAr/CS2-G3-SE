"""私教课包产品服务单元测试：权限、校验、视图组装与查询范围。"""

from __future__ import annotations

import sys
import types
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch


def _install_sqlalchemy_stub() -> None:
    """真实包存在时用真包；否则注入通用替身（导入链会牵出其他仓储）。"""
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

    class _StubModule(types.ModuleType):
        def __getattr__(self, item):
            if item.startswith("__") and item.endswith("__"):
                raise AttributeError(item)
            child = _StubModule(f"{self.__name__}.{item}")
            setattr(self, item, child)
            return child

        def __call__(self, *args, **kwargs):
            return self

    root = _StubModule("sqlalchemy")
    root.__dsh_stub__ = True
    root.__path__ = []
    sys.modules["sqlalchemy"] = root

    exc_module = _StubModule("sqlalchemy.exc")

    class SQLAlchemyError(Exception):
        pass

    class IntegrityError(SQLAlchemyError):
        pass

    class OperationalError(SQLAlchemyError):
        pass

    class ProgrammingError(SQLAlchemyError):
        pass

    exc_module.SQLAlchemyError = SQLAlchemyError
    exc_module.IntegrityError = IntegrityError
    exc_module.OperationalError = OperationalError
    exc_module.ProgrammingError = ProgrammingError
    sys.modules["sqlalchemy.exc"] = exc_module
    root.exc = exc_module

    for sub in ("orm", "engine", "dialects", "dialects.mysql", "pool", "types", "sql"):
        module = _StubModule(f"sqlalchemy.{sub}")
        module.__path__ = []
        sys.modules[f"sqlalchemy.{sub}"] = module
        parent_name, _, leaf = f"sqlalchemy.{sub}".rpartition(".")
        parent = sys.modules.get(parent_name)
        if parent is not None:
            setattr(parent, leaf, module)


_install_sqlalchemy_stub()

import src.services.lesson_package_product_service as service_module  # noqa: E402
from src.errors import InvalidInputError, NotFoundError, PermissionDenied  # noqa: E402
from src.models.contracts import (  # noqa: E402
    Actor,
    LessonPackageProductTerms,
    LessonPackageProductView,
    NamedQuery,
    PageRequest,
)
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

    def test_rejects_bad_name(self):
        for bad in ("", "   ", "x" * 101, 123):
            with self.subTest(name=bad), self.assertRaises(InvalidInputError):
                self.service.create_lesson_package_product(None, _actor(), _terms(name=bad))

    def test_rejects_bad_price(self):
        for bad in (Decimal("0.00"), Decimal("100000000.00"), Decimal("1.001"), 4000):
            with self.subTest(price=bad), self.assertRaises(InvalidInputError):
                self.service.create_lesson_package_product(None, _actor(), _terms(price=bad))

    def test_rejects_bad_lesson_credits(self):
        for bad in (0, -1, "20", True):
            with self.subTest(credits=bad), self.assertRaises(InvalidInputError):
                self.service.create_lesson_package_product(
                    None, _actor(), _terms(lesson_credits=bad)
                )

    def test_rejects_bad_valid_days(self):
        for bad in (0, -1, "180", True):
            with self.subTest(valid_days=bad), self.assertRaises(InvalidInputError):
                self.service.create_lesson_package_product(
                    None, _actor(), _terms(valid_days=bad)
                )

    def test_rejects_unknown_terms_type(self):
        with self.assertRaises(InvalidInputError):
            self.service.create_lesson_package_product(None, _actor(), object())


class UpdateTest(ServiceTestBase):
    def test_updates_terms(self):
        view = self.service.update_lesson_package_product(
            None, _actor(), 7, _terms(name="私教 30 节", lesson_credits=30)
        )

        self.assertEqual(view.terms.name, "私教 30 节")
        self.assertEqual(view.terms.lesson_credits, 30)
        self.assertEqual(self.repo.calls, ["update_terms"])

    def test_rejects_missing_product(self):
        self.repo.product = None
        with self.assertRaises(NotFoundError):
            self.service.update_lesson_package_product(None, _actor(), 7, _terms())

    def test_rejects_invalid_product_id(self):
        for bad in (0, -1, "7", True):
            with self.subTest(product_id=bad), self.assertRaises(InvalidInputError):
                self.service.update_lesson_package_product(None, _actor(), bad, _terms())

    def test_rejects_non_admin(self):
        with self.assertRaises(PermissionDenied):
            self.service.update_lesson_package_product(
                None, _actor("receptionist"), 7, _terms()
            )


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

    def test_missing_raises_not_found(self):
        self.repo.product = None
        with self.assertRaises(NotFoundError):
            self.service.get_lesson_package_product(None, _actor(), 7)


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

    def test_rejects_invalid_paging(self):
        for paging in (
            PageRequest(page=0),
            PageRequest(page=1, page_size=0),
            PageRequest(page=1, page_size=101),
        ):
            with self.subTest(paging=paging), self.assertRaises(InvalidInputError):
                self.service.list_lesson_package_products(None, _actor(), NamedQuery(paging=paging))

    def test_rejects_overlong_keyword(self):
        with self.assertRaises(InvalidInputError):
            self.service.list_lesson_package_products(
                None, _actor(), NamedQuery(keyword="x" * 101)
            )

    def test_rejects_member_and_coach(self):
        for role in ("member", "coach"):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                self.service.list_lesson_package_products(None, _actor(role), NamedQuery())


class ToggleTest(ServiceTestBase):
    def test_toggle_sale_enabled(self):
        view = self.service.set_lesson_package_product_sale_enabled(None, _actor(), 7, False)
        self.assertFalse(view.is_sale_enabled)
        self.assertEqual(self.repo.calls, ["set_sale_enabled"])

    def test_requires_bool(self):
        for bad in (0, 1, "true", None):
            with self.subTest(value=bad), self.assertRaises(InvalidInputError):
                self.service.set_lesson_package_product_sale_enabled(None, _actor(), 7, bad)

    def test_missing_raises_not_found(self):
        self.repo.product = None
        with self.assertRaises(NotFoundError):
            self.service.set_lesson_package_product_sale_enabled(None, _actor(), 7, False)

    def test_requires_admin(self):
        with self.assertRaises(PermissionDenied):
            self.service.set_lesson_package_product_sale_enabled(
                None, _actor("receptionist"), 7, True
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
