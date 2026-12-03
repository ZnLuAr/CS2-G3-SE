"""权益查询服务测试：权限范围、条件校验、资格与作废，以及用例层日志。"""

from __future__ import annotations

import pathlib
import sys
import unittest
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from unittest.mock import patch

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

from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from src.errors import InvalidInputError, NotFoundError, PermissionDenied, StorageError  # noqa: E402
from src.logging import Operation  # noqa: E402
from src.models.contracts import (  # noqa: E402
    Actor,
    DurationGymCardView,
    GymCardQuery,
    PageRequest,
    PurchasedGymCardOriginView,
)
from src.models.gym_card import (  # noqa: E402
    DurationGymCard,
    GymCard,
    GymCardAggregate,
    VisitGymCard,
)

import src.logic.entitlement_logic as logic_module  # noqa: E402
import src.services.entitlement_query_service as service_module  # noqa: E402
from src.logic.entitlement_logic import EntitlementLogic  # noqa: E402
from src.services.entitlement_query_service import EntitlementQueryService  # noqa: E402

NAIVE = datetime(2026, 12, 3, 2, 0, 0)
NOW = datetime(2026, 12, 3, 2, 0, 0, tzinfo=timezone.utc)


def _actor(role: str = "admin", member_id: int | None = None) -> Actor:
    return Actor(account_id=9, role=role, member_id=member_id, coach_id=None)


def _card(member_id: int = 7, status: str = "active", kind: str = "duration") -> GymCard:
    return GymCard(
        id=5,
        member_id=member_id,
        product_id=3,
        kind=kind,
        purchase_sale_item_id=11,
        gift_grant_id=None,
        name="月卡",
        status=status,
        created_at=NAIVE,
        updated_at=NAIVE,
    )


def _duration() -> DurationGymCard:
    return DurationGymCard(
        gym_card_id=5,
        member_id=7,
        kind="duration",
        valid_days=30,
        start_policy="immediate",
        valid_from=date(2026, 12, 1),
        valid_until=date(2026, 12, 31),
    )


def _aggregate(status: str = "active", member_id: int = 7) -> GymCardAggregate:
    return GymCardAggregate(card=_card(member_id=member_id, status=status), duration=_duration(), visit=None)


def _origin() -> PurchasedGymCardOriginView:
    return PurchasedGymCardOriginView(sale_order_id=11, sale_item_id=21)


class _FakeAuth:
    def __init__(self, actor: Actor) -> None:
        self.actor = actor

    def verify_actor(self, session, actor):
        return self.actor


class _FakeRepo:
    def __init__(self) -> None:
        self.aggregate = _aggregate()
        self.locked = _card()
        self.queries: list[GymCardQuery] = []
        self.status_calls: list[tuple[int, str]] = []
        self.eligible = (5,)

    def get(self, gym_card_id):
        return self.aggregate

    def lock(self, gym_card_id):
        return self.locked

    def set_status(self, gym_card_id, status):
        self.status_calls.append((gym_card_id, status))
        self.aggregate = _aggregate(status=status)
        self.locked = _card(status=status)
        return self.locked

    def list(self, query):
        self.queries.append(query)
        return [self.aggregate], 1

    def origins(self, ids):
        return {5: _origin()}

    def list_eligible_ids(self, member_id, business_date):
        return self.eligible


class ServiceTestBase(unittest.TestCase):
    def setUp(self):
        self.repo = _FakeRepo()
        with patch.object(service_module, "ZoneInfo", lambda name: timezone.utc):
            self.service = EntitlementQueryService(_FakeAuth(_actor("admin")), timezone_name="Asia/Shanghai")

    def _call(self, method, actor, *args, **kwargs):
        self.service._auth.actor = actor
        with patch.object(service_module, "GymCardRepository", lambda session: self.repo):
            return getattr(self.service, method)(None, actor, *args, **kwargs)


class GetTest(ServiceTestBase):
    def test_admin_gets_duration_view_with_origin(self):
        view = self._call("get_gym_card", _actor(), 5)

        self.assertIsInstance(view, DurationGymCardView)
        self.assertEqual(view.id, 5)
        self.assertEqual(view.origin.sale_order_id, 11)

    def test_member_sees_own_card(self):
        view = self._call("get_gym_card", _actor("member", 7), 5)
        self.assertEqual(view.member_id, 7)

    def test_member_other_card_is_not_found(self):
        with self.assertRaises(NotFoundError):
            self._call("get_gym_card", _actor("member", 8), 5)

    def test_coach_is_denied(self):
        with self.assertRaises(PermissionDenied):
            self._call("get_gym_card", _actor("coach"), 5)

    def test_invalid_id_is_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._call("get_gym_card", _actor(), 0)

    def test_missing_card_is_not_found(self):
        self.repo.aggregate = None
        with self.assertRaises(NotFoundError):
            self._call("get_gym_card", _actor(), 5)


class ListTest(ServiceTestBase):
    def test_member_scope_is_forced_to_own_member(self):
        with patch.object(service_module, "ZoneInfo", lambda name: timezone.utc):
            self.service = EntitlementQueryService(_FakeAuth(_actor("member", 7)), timezone_name="Asia/Shanghai")
        page = self._call("list_gym_cards", _actor("member", 7), GymCardQuery(member_id=8))

        self.assertEqual(self.repo.queries[0].member_id, 7)
        self.assertEqual(page.total, 1)
        self.assertEqual(page.page, 1)
        self.assertEqual(page.items[0].id, 5)

    def test_staff_keeps_requested_member(self):
        self._call("list_gym_cards", _actor(), GymCardQuery(member_id=7))
        self.assertEqual(self.repo.queries[0].member_id, 7)

    def test_invalid_kind_is_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._call("list_gym_cards", _actor(), GymCardQuery(kind="weekly"))

    def test_invalid_paging_is_rejected(self):
        with self.assertRaises(InvalidInputError):
            self._call("list_gym_cards", _actor(), GymCardQuery(paging=PageRequest(page=0)))

    def test_coach_is_denied(self):
        with self.assertRaises(PermissionDenied):
            self._call("list_gym_cards", _actor("coach"), GymCardQuery())


class MembershipTest(ServiceTestBase):
    def test_explicit_date_returns_eligible_ids(self):
        view = self._call("get_gym_membership", _actor(), 7, date(2026, 12, 3))

        self.assertTrue(view.is_member)
        self.assertEqual(view.eligible_card_ids, (5,))
        self.assertEqual(view.business_date, date(2026, 12, 3))

    def test_default_date_uses_store_timezone(self):
        view = self._call("get_gym_membership", _actor(), 7)
        self.assertEqual(view.business_date, datetime.now(timezone.utc).date())

    def test_no_eligible_cards_is_not_member(self):
        self.repo.eligible = ()
        view = self._call("get_gym_membership", _actor(), 7, date(2026, 12, 3))
        self.assertFalse(view.is_member)
        self.assertEqual(view.eligible_card_ids, ())

    def test_member_other_member_is_not_found(self):
        with self.assertRaises(NotFoundError):
            self._call("get_gym_membership", _actor("member", 8), 7, date(2026, 12, 3))


class VoidTest(ServiceTestBase):
    def test_admin_voids_card(self):
        view = self._call("void_gym_card", _actor(), 5)

        self.assertEqual(view.status, "void")
        self.assertEqual(self.repo.status_calls, [(5, "void")])

    def test_already_void_returns_without_write(self):
        self.repo.locked = _card(status="void")
        self.repo.aggregate = _aggregate(status="void")

        view = self._call("void_gym_card", _actor(), 5)

        self.assertEqual(view.status, "void")
        self.assertEqual(self.repo.status_calls, [])

    def test_non_admin_is_denied(self):
        with self.assertRaises(PermissionDenied):
            self._call("void_gym_card", _actor("receptionist"), 5)

    def test_missing_card_is_not_found(self):
        self.repo.locked = None
        with self.assertRaises(NotFoundError):
            self._call("void_gym_card", _actor(), 5)


class _FakeSessionFactory:
    def __enter__(self):
        return object()

    def __exit__(self, *exc_info):
        return False


class _FakeTransaction:
    def __init__(self, session, **kwargs) -> None:
        self.record_id = kwargs.get("record_id")

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class _FakeLogicService:
    def __init__(self, result=None, error=None) -> None:
        self.result = result
        self.error = error
        self.calls: list[str] = []

    def get_gym_card(self, session, actor, gym_card_id):
        self.calls.append("get")
        if self.error is not None:
            raise self.error
        return self.result

    def void_gym_card(self, session, actor, gym_card_id):
        self.calls.append("void")
        if self.error is not None:
            raise self.error
        return self.result


class LogicTest(unittest.TestCase):
    def _logic(self, service) -> EntitlementLogic:
        logic = EntitlementLogic.__new__(EntitlementLogic)
        logic._entitlement_query_service = service
        logic._session_factory = _FakeSessionFactory
        return logic

    def test_get_opens_session(self):
        view = DurationGymCardView(
            kind="duration", id=5, member_id=7, product_id=3, name="月卡",
            valid_days=30, start_policy="immediate", valid_from=date(2026, 12, 1),
            valid_until=date(2026, 12, 31), status="active", origin=_origin(),
            created_at=NOW, updated_at=NOW,
        )
        logic = self._logic(_FakeLogicService(result=view))

        self.assertEqual(logic.get_gym_card(_actor(), 5).id, 5)

    def test_void_logs_gym_card_void(self):
        view = DurationGymCardView(
            kind="duration", id=5, member_id=7, product_id=3, name="月卡",
            valid_days=30, start_policy="immediate", valid_from=date(2026, 12, 1),
            valid_until=date(2026, 12, 31), status="void", origin=_origin(),
            created_at=NOW, updated_at=NOW,
        )
        logic = self._logic(_FakeLogicService(result=view))
        events: list[dict] = []

        with patch.object(logic_module, "transaction", _FakeTransaction), patch.object(
            logic_module, "log_event", lambda *a, **k: events.append(k)
        ):
            logic.void_gym_card(_actor(), 5)

        self.assertEqual(events[-1]["operation"], Operation.GYM_CARD_VOID.value)
        self.assertEqual(events[-1]["result_id"], 5)

    def test_database_error_becomes_storage_error(self):
        logic = self._logic(_FakeLogicService(error=SQLAlchemyError("boom")))
        with self.assertRaises(StorageError):
            logic.get_gym_card(_actor(), 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
