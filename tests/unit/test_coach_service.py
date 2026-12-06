"""CoachService 单元测试：校验、权限、可见范围、锁内修改与启停检查。

仓储与身份校验用替身对象替换；真实 SQL 与约束由 MySQL 集成用例验证。
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import src.services.coach_service as coach_service_module
from src.errors import (
    AuthenticationError, InvalidInputError, InvalidState, NotFoundError, PermissionDenied,
)
from src.models.contracts import Actor, CoachInput, CoachView, NamedQuery, Page, PageRequest
from src.models.course import Coach
from src.services.coach_service import CoachService

NOW = datetime(2026, 12, 1, 3, 0, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 12, 2, 3, 0, 0, tzinfo=timezone.utc)

ADMIN = Actor(account_id=1, role="admin", member_id=None, coach_id=None)
MEMBER = Actor(account_id=2, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=20)
RECEPTIONIST = Actor(account_id=4, role="receptionist", member_id=None, coach_id=None)


def _view(coach_id=1, name="张教练", phone=None, is_active=True):
    return CoachView(
        id=coach_id, name=name, phone=phone, is_active=is_active,
        created_at=NOW, updated_at=LATER,
    )


def _coach(coach_id=1, is_active=True):
    return Coach(
        id=coach_id, name="张教练", phone=None, is_active=is_active,
        created_at=NOW, updated_at=LATER,
    )


class _FakeAuth:
    def __init__(self, *, error=None):
        self.calls = 0
        self._error = error

    def verify_actor(self, session, actor):
        self.calls += 1
        if self._error is not None:
            raise self._error
        return actor


class _FakeCoachRepo:
    instances: list["_FakeCoachRepo"] = []
    rows: dict[int, Coach] = {}
    next_id = 1
    calls: list[str] = []
    list_result = Page(items=[], total=0, page=1, page_size=20)
    get_result: CoachView | None = None
    lock_result: Coach | None = None
    has_scheduled = False

    def __init__(self, session):
        self._session = session
        self.inputs: list = []
        _FakeCoachRepo.instances.append(self)

    def create(self, data):
        self.inputs.append(("create", data))
        type(self).calls.append("create")
        view = _view(coach_id=type(self).next_id, name=data.name, phone=data.phone)
        type(self).next_id += 1
        return view

    def get(self, coach_id):
        type(self).calls.append("get")
        return type(self).get_result

    def list(self, query):
        type(self).calls.append("list")
        type(self).last_query = query
        return type(self).list_result

    def lock(self, coach_id):
        type(self).calls.append("lock")
        return type(self).lock_result

    def update(self, coach_id, data):
        self.inputs.append(("update", coach_id, data))
        type(self).calls.append("update")
        return _view(coach_id=coach_id, name=data.name, phone=data.phone)

    def set_active(self, coach_id, active):
        self.inputs.append(("set_active", coach_id, active))
        type(self).calls.append("set_active")
        return _view(coach_id=coach_id, is_active=active)


class _FakeSessionRepo:
    def __init__(self, session):
        self._session = session

    def has_scheduled_for_coach(self, coach_id):
        return _FakeCoachRepo.has_scheduled


class CoachServiceTest(unittest.TestCase):
    def setUp(self):
        _FakeCoachRepo.instances = []
        _FakeCoachRepo.rows = {}
        _FakeCoachRepo.calls = []
        _FakeCoachRepo.next_id = 1
        _FakeCoachRepo.list_result = Page(items=[], total=0, page=1, page_size=20)
        _FakeCoachRepo.get_result = None
        _FakeCoachRepo.lock_result = None
        _FakeCoachRepo.has_scheduled = False
        self.auth = _FakeAuth()
        patcher_repo = patch.object(coach_service_module, "CoachRepository", _FakeCoachRepo)
        patcher_session = patch.object(coach_service_module, "SessionRepository", _FakeSessionRepo)
        patcher_repo.start()
        patcher_session.start()
        self.addCleanup(patcher_repo.stop)
        self.addCleanup(patcher_session.stop)
        self.service = CoachService(self.auth)  # type: ignore[arg-type]

    def test_create_coach_validates_name_and_phone(self):
        cases = [
            (CoachInput(name="   ", phone=None), "教练姓名须为 1 至 100 字"),
            (CoachInput(name="课" * 101, phone=None), "教练姓名须为 1 至 100 字"),
            (CoachInput(name=123, phone=None), "教练姓名须为 1 至 100 字"),
            (CoachInput(name="张教练", phone="1" * 33), "教练电话须为空或 1 至 32 字"),
            (CoachInput(name="张教练", phone=123), "教练电话须为空或 1 至 32 字"),
            ("不是 CoachInput", "教练资料格式不正确"),
        ]
        for data, message in cases:
            with self.subTest(data=data):
                with self.assertRaises(InvalidInputError) as ctx:
                    self.service.create_coach(Mock(), ADMIN, data)
                self.assertEqual(str(ctx.exception), message)
        # 非法输入不触达仓储。
        self.assertEqual(_FakeCoachRepo.calls, [])

    def test_create_coach_normalizes_and_creates(self):
        view = self.service.create_coach(Mock(), ADMIN, CoachInput(name="  张教练  ", phone=" 13800 "))
        self.assertEqual(view.name, "张教练")
        self.assertEqual(view.phone, "13800")
        created = _FakeCoachRepo.instances[0].inputs[0]
        self.assertEqual(created[0], "create")
        self.assertEqual(created[1].name, "张教练")
        self.assertEqual(created[1].phone, "13800")

    def test_blank_phone_becomes_none(self):
        self.service.create_coach(Mock(), ADMIN, CoachInput(name="张教练", phone="   "))
        data = _FakeCoachRepo.instances[0].inputs[0][1]
        self.assertIsNone(data.phone)

    def test_role_checks_reject_non_admin_writes(self):
        for actor in (MEMBER, COACH, RECEPTIONIST):
            with self.subTest(role=actor.role):
                with self.assertRaises(PermissionDenied):
                    self.service.create_coach(Mock(), actor, CoachInput(name="张教练", phone=None))
                with self.assertRaises(PermissionDenied):
                    self.service.update_coach(Mock(), actor, 1, CoachInput(name="张教练", phone=None))
                with self.assertRaises(PermissionDenied):
                    self.service.set_coach_active(Mock(), actor, 1, False)
        self.assertEqual(_FakeCoachRepo.calls, [])

    def test_disabled_account_cannot_operate(self):
        auth = _FakeAuth(error=AuthenticationError("当前登录身份已失效"))
        service = CoachService(auth)  # type: ignore[arg-type]
        with self.assertRaises(AuthenticationError):
            service.create_coach(Mock(), ADMIN, CoachInput(name="张教练", phone=None))
        self.assertEqual(_FakeCoachRepo.calls, [])
        self.assertEqual(auth.calls, 1)

    def test_list_coaches_non_admin_forced_active(self):
        for actor in (MEMBER, COACH, RECEPTIONIST):
            with self.subTest(role=actor.role):
                self.service.list_coaches(
                    Mock(), actor, NamedQuery(keyword="张", is_active=None, paging=PageRequest())
                )
                self.assertTrue(_FakeCoachRepo.last_query.is_active)

    def test_list_coaches_non_admin_query_rewritten_to_active(self):
        self.service.list_coaches(Mock(), MEMBER, NamedQuery(keyword=" 张 ", is_active=False))
        scoped = _FakeCoachRepo.last_query
        self.assertEqual(scoped.keyword, "张")
        self.assertTrue(scoped.is_active)
        self.assertEqual(scoped.paging.page, 1)

    def test_list_coaches_admin_keeps_filter(self):
        self.service.list_coaches(Mock(), ADMIN, NamedQuery(is_active=False))
        self.assertFalse(_FakeCoachRepo.last_query.is_active)

    def test_list_coaches_validates_query(self):
        cases = [
            NamedQuery(paging=PageRequest(page=0)),
            NamedQuery(paging=PageRequest(page_size=101)),
            NamedQuery(paging=None),
            NamedQuery(keyword=123),
            NamedQuery(keyword="课" * 101),
            NamedQuery(is_active="yes"),
            "不是 NamedQuery",
        ]
        for query in cases:
            with self.subTest(query=query):
                with self.assertRaises(InvalidInputError):
                    self.service.list_coaches(Mock(), ADMIN, query)
        self.assertEqual(_FakeCoachRepo.calls, [])

    def test_get_coach_missing_raises_not_found(self):
        _FakeCoachRepo.get_result = None
        with self.assertRaises(NotFoundError):
            self.service.get_coach(Mock(), ADMIN, 999)

    def test_get_coach_non_admin_inactive_not_found(self):
        _FakeCoachRepo.get_result = _view(is_active=False)
        with self.assertRaises(NotFoundError):
            self.service.get_coach(Mock(), MEMBER, 1)
        # 管理员可见停用教练。
        view = self.service.get_coach(Mock(), ADMIN, 1)
        self.assertFalse(view.is_active)

    def test_get_coach_validates_id(self):
        for bad_id in (0, -1, True, 1.5, "1"):
            with self.subTest(coach_id=bad_id):
                with self.assertRaises(InvalidInputError):
                    self.service.get_coach(Mock(), ADMIN, bad_id)
        self.assertEqual(_FakeCoachRepo.calls, [])

    def test_update_coach_valid_input_updates_via_lock(self):
        _FakeCoachRepo.lock_result = _coach()
        view = self.service.update_coach(Mock(), ADMIN, 1, CoachInput(name="李教练", phone="13999"))
        self.assertEqual(view.name, "李教练")
        self.assertEqual(_FakeCoachRepo.calls, ["lock", "update"])

    def test_update_coach_invalid_input_keeps_original(self):
        _FakeCoachRepo.lock_result = _coach()
        with self.assertRaises(InvalidInputError):
            self.service.update_coach(Mock(), ADMIN, 1, CoachInput(name="   ", phone=None))
        self.assertEqual(_FakeCoachRepo.calls, [])

    def test_update_coach_missing_raises_not_found(self):
        _FakeCoachRepo.lock_result = None
        with self.assertRaises(NotFoundError):
            self.service.update_coach(Mock(), ADMIN, 999, CoachInput(name="李教练", phone=None))

    def test_update_coach_validates_id(self):
        with self.assertRaises(InvalidInputError):
            self.service.update_coach(Mock(), ADMIN, 0, CoachInput(name="李教练", phone=None))
        self.assertEqual(_FakeCoachRepo.calls, [])

    def test_set_coach_active_rejected_when_scheduled_sessions(self):
        _FakeCoachRepo.lock_result = _coach(is_active=True)
        _FakeCoachRepo.has_scheduled = True
        with self.assertRaises(InvalidState) as ctx:
            self.service.set_coach_active(Mock(), ADMIN, 1, False)
        self.assertEqual(str(ctx.exception), "该教练仍有未结束课次，不能停用")
        self.assertEqual(_FakeCoachRepo.calls, ["lock"])

    def test_set_coach_active_deactivates_without_sessions(self):
        _FakeCoachRepo.lock_result = _coach(is_active=True)
        view = self.service.set_coach_active(Mock(), ADMIN, 1, False)
        self.assertFalse(view.is_active)
        self.assertEqual(_FakeCoachRepo.calls, ["lock", "set_active"])

    def test_set_coach_active_activate_skips_check(self):
        _FakeCoachRepo.lock_result = _coach(is_active=False)
        _FakeCoachRepo.has_scheduled = True
        view = self.service.set_coach_active(Mock(), ADMIN, 1, True)
        self.assertTrue(view.is_active)
        self.assertEqual(_FakeCoachRepo.calls, ["lock", "set_active"])

    def test_set_coach_active_idempotent_same_state_returns_locked_row(self):
        # 同状态分支以锁定行构造 View：一致性读沿用事务先前快照可能返回旧状态，
        # 替身故意让 get() 与锁定行不同，断言返回的是锁定行的状态。
        _FakeCoachRepo.lock_result = Coach(
            id=1, name="锁定行教练", phone="13800", is_active=True,
            created_at=NOW, updated_at=LATER,
        )
        _FakeCoachRepo.has_scheduled = True
        _FakeCoachRepo.get_result = _view(name="旧快照教练", is_active=False)
        view = self.service.set_coach_active(Mock(), ADMIN, 1, True)
        self.assertEqual(view.name, "锁定行教练")
        self.assertEqual(view.phone, "13800")
        self.assertTrue(view.is_active)
        # 重复目标状态不写数据、不检查课次，也不再回读。
        self.assertEqual(_FakeCoachRepo.calls, ["lock"])

    def test_set_coach_active_missing_raises_not_found(self):
        _FakeCoachRepo.lock_result = None
        with self.assertRaises(NotFoundError):
            self.service.set_coach_active(Mock(), ADMIN, 999, False)
        self.assertEqual(_FakeCoachRepo.calls, ["lock"])

    def test_set_coach_active_validates_arguments(self):
        with self.assertRaises(InvalidInputError):
            self.service.set_coach_active(Mock(), ADMIN, 0, False)
        with self.assertRaises(InvalidInputError):
            self.service.set_coach_active(Mock(), ADMIN, 1, "no")
        # 编号与状态校验都在锁定前完成，非法参数不触达仓储。
        self.assertEqual(_FakeCoachRepo.calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
