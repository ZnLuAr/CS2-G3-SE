"""RoomService 单元测试：校验、权限、可见范围与启停检查。

仓储与身份校验用替身对象替换；真实 SQL 与约束由 MySQL 集成用例验证。
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import src.services.room_service as room_service_module
from src.errors import AuthenticationError, InvalidInputError, InvalidState, NotFoundError, PermissionDenied
from src.models.contracts import Actor, NamedQuery, Page, PageRequest, RoomInput, RoomView
from src.models.course import Room
from src.services.room_service import RoomService

NOW = datetime(2026, 12, 1, 3, 0, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 12, 2, 3, 0, 0, tzinfo=timezone.utc)

ADMIN = Actor(account_id=1, role="admin", member_id=None, coach_id=None)
MEMBER = Actor(account_id=2, role="member", member_id=10, coach_id=None)


def _view(room_id=1, name="一号房", location=None, is_active=True):
    return RoomView(
        id=room_id, name=name, location=location, is_active=is_active,
        created_at=NOW, updated_at=LATER,
    )


def _room(room_id=1, is_active=True):
    return Room(
        id=room_id, name="一号房", location=None, is_active=is_active,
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


class _FakeRoomRepo:
    instances: list["_FakeRoomRepo"] = []
    calls: list[str] = []
    next_id = 1
    list_result = Page(items=[], total=0, page=1, page_size=20)
    get_result: RoomView | None = None
    lock_result: Room | None = None

    def __init__(self, session):
        self._session = session
        self.inputs: list = []
        _FakeRoomRepo.instances.append(self)

    def create(self, data):
        self.inputs.append(("create", data))
        type(self).calls.append("create")
        view = _view(room_id=type(self).next_id, name=data.name, location=data.location)
        type(self).next_id += 1
        return view

    def get(self, room_id):
        type(self).calls.append("get")
        return type(self).get_result

    def list(self, query):
        type(self).calls.append("list")
        type(self).last_query = query
        return type(self).list_result

    def lock(self, room_id):
        type(self).calls.append("lock")
        return type(self).lock_result

    def update(self, room_id, data):
        self.inputs.append(("update", room_id, data))
        type(self).calls.append("update")
        return _view(room_id=room_id, name=data.name, location=data.location)

    def set_active(self, room_id, active):
        self.inputs.append(("set_active", room_id, active))
        type(self).calls.append("set_active")
        return _view(room_id=room_id, is_active=active)


class _FakeSessionRepo:
    def __init__(self, session):
        self._session = session

    def has_scheduled_for_room(self, room_id):
        return _FakeRoomRepo.has_scheduled


class RoomServiceTest(unittest.TestCase):
    def setUp(self):
        _FakeRoomRepo.instances = []
        _FakeRoomRepo.calls = []
        _FakeRoomRepo.next_id = 1
        _FakeRoomRepo.list_result = Page(items=[], total=0, page=1, page_size=20)
        _FakeRoomRepo.get_result = None
        _FakeRoomRepo.lock_result = None
        _FakeRoomRepo.has_scheduled = False
        self.auth = _FakeAuth()
        patcher_repo = patch.object(room_service_module, "RoomRepository", _FakeRoomRepo)
        patcher_session = patch.object(room_service_module, "SessionRepository", _FakeSessionRepo)
        patcher_repo.start()
        patcher_session.start()
        self.addCleanup(patcher_repo.stop)
        self.addCleanup(patcher_session.stop)
        self.service = RoomService(self.auth)  # type: ignore[arg-type]

    def test_create_room_validates_fields(self):
        cases = [
            (RoomInput(name="   ", location=None), "场地名称须为 1 至 100 字"),
            (RoomInput(name="房" * 101, location=None), "场地名称须为 1 至 100 字"),
            (RoomInput(name="一号房", location="位" * 201), "场地位置须为空或 1 至 200 字"),
            (RoomInput(name="一号房", location=123), "场地位置须为空或 1 至 200 字"),
            ("不是 RoomInput", "场地资料格式不正确"),
        ]
        for data, message in cases:
            with self.subTest(data=data):
                with self.assertRaises(InvalidInputError) as ctx:
                    self.service.create_room(Mock(), ADMIN, data)
                self.assertEqual(str(ctx.exception), message)
        self.assertEqual(_FakeRoomRepo.calls, [])

    def test_create_room_normalizes_and_creates(self):
        view = self.service.create_room(Mock(), ADMIN, RoomInput(name=" 一号房 ", location=" 二楼 "))
        self.assertEqual(view.name, "一号房")
        self.assertEqual(view.location, "二楼")
        data = _FakeRoomRepo.instances[0].inputs[0][1]
        self.assertEqual(data.name, "一号房")
        self.assertEqual(data.location, "二楼")

    def test_blank_location_becomes_none(self):
        self.service.create_room(Mock(), ADMIN, RoomInput(name="一号房", location="  "))
        data = _FakeRoomRepo.instances[0].inputs[0][1]
        self.assertIsNone(data.location)

    def test_role_checks_reject_non_admin_writes(self):
        for actor in (MEMBER, Actor(account_id=3, role="coach", member_id=None, coach_id=2),
                      Actor(account_id=4, role="receptionist", member_id=None, coach_id=None)):
            with self.subTest(role=actor.role):
                with self.assertRaises(PermissionDenied):
                    self.service.create_room(Mock(), actor, RoomInput(name="一号房", location=None))
                with self.assertRaises(PermissionDenied):
                    self.service.update_room(Mock(), actor, 1, RoomInput(name="一号房", location=None))
                with self.assertRaises(PermissionDenied):
                    self.service.set_room_active(Mock(), actor, 1, False)
        self.assertEqual(_FakeRoomRepo.calls, [])

    def test_disabled_account_cannot_operate(self):
        auth = _FakeAuth(error=AuthenticationError("当前登录身份已失效"))
        service = RoomService(auth)  # type: ignore[arg-type]
        with self.assertRaises(AuthenticationError):
            service.create_room(Mock(), ADMIN, RoomInput(name="一号房", location=None))
        self.assertEqual(_FakeRoomRepo.calls, [])
        self.assertEqual(auth.calls, 1)

    def test_list_rooms_non_admin_forced_active(self):
        for actor in (MEMBER, Actor(account_id=3, role="coach", member_id=None, coach_id=2)):
            with self.subTest(role=actor.role):
                self.service.list_rooms(
                    Mock(), actor, NamedQuery(keyword="一号", is_active=None, paging=PageRequest())
                )
                self.assertTrue(_FakeRoomRepo.last_query.is_active)

    def test_list_rooms_admin_keeps_filter(self):
        self.service.list_rooms(Mock(), ADMIN, NamedQuery(is_active=False))
        self.assertFalse(_FakeRoomRepo.last_query.is_active)

    def test_list_rooms_validates_query(self):
        cases = [
            NamedQuery(paging=PageRequest(page=0)),
            NamedQuery(paging=PageRequest(page_size=101)),
            NamedQuery(keyword=123),
            NamedQuery(keyword="房" * 101),
            NamedQuery(is_active="yes"),
            "不是 NamedQuery",
        ]
        for query in cases:
            with self.subTest(query=query):
                with self.assertRaises(InvalidInputError):
                    self.service.list_rooms(Mock(), ADMIN, query)
        self.assertEqual(_FakeRoomRepo.calls, [])

    def test_get_room_returns_view(self):
        _FakeRoomRepo.get_result = _view()
        view = self.service.get_room(Mock(), MEMBER, 1)
        self.assertEqual(view.id, 1)
        self.assertEqual(view.name, "一号房")
        self.assertEqual(view.location, None)
        self.assertTrue(view.is_active)

    def test_get_room_missing_raises_not_found(self):
        _FakeRoomRepo.get_result = None
        with self.assertRaises(NotFoundError):
            self.service.get_room(Mock(), ADMIN, 999)

    def test_get_room_non_admin_inactive_not_found(self):
        _FakeRoomRepo.get_result = _view(is_active=False)
        with self.assertRaises(NotFoundError):
            self.service.get_room(Mock(), MEMBER, 1)
        view = self.service.get_room(Mock(), ADMIN, 1)
        self.assertFalse(view.is_active)

    def test_get_room_validates_id(self):
        for bad_id in (0, -1, True, "1"):
            with self.subTest(room_id=bad_id):
                with self.assertRaises(InvalidInputError):
                    self.service.get_room(Mock(), ADMIN, bad_id)
        self.assertEqual(_FakeRoomRepo.calls, [])

    def test_update_room_valid_input_updates_via_lock(self):
        _FakeRoomRepo.lock_result = _room()
        view = self.service.update_room(Mock(), ADMIN, 1, RoomInput(name="二号房", location="三楼"))
        self.assertEqual(view.name, "二号房")
        self.assertEqual(_FakeRoomRepo.calls, ["lock", "update"])

    def test_update_room_invalid_input_keeps_original(self):
        _FakeRoomRepo.lock_result = _room()
        with self.assertRaises(InvalidInputError):
            self.service.update_room(Mock(), ADMIN, 1, RoomInput(name="   ", location=None))
        self.assertEqual(_FakeRoomRepo.calls, [])

    def test_update_room_missing_raises_not_found(self):
        _FakeRoomRepo.lock_result = None
        with self.assertRaises(NotFoundError):
            self.service.update_room(Mock(), ADMIN, 999, RoomInput(name="二号房", location=None))

    def test_update_room_validates_id(self):
        with self.assertRaises(InvalidInputError):
            self.service.update_room(Mock(), ADMIN, 0, RoomInput(name="二号房", location=None))
        self.assertEqual(_FakeRoomRepo.calls, [])

    def test_set_room_active_rejected_when_scheduled_sessions(self):
        _FakeRoomRepo.lock_result = _room(is_active=True)
        _FakeRoomRepo.has_scheduled = True
        with self.assertRaises(InvalidState) as ctx:
            self.service.set_room_active(Mock(), ADMIN, 1, False)
        self.assertEqual(str(ctx.exception), "该场地仍有未结束课次，不能停用")
        self.assertEqual(_FakeRoomRepo.calls, ["lock"])

    def test_set_room_active_deactivates_without_sessions(self):
        _FakeRoomRepo.lock_result = _room(is_active=True)
        view = self.service.set_room_active(Mock(), ADMIN, 1, False)
        self.assertFalse(view.is_active)
        self.assertEqual(_FakeRoomRepo.calls, ["lock", "set_active"])

    def test_set_room_active_activate_skips_check(self):
        _FakeRoomRepo.lock_result = _room(is_active=False)
        _FakeRoomRepo.has_scheduled = True
        view = self.service.set_room_active(Mock(), ADMIN, 1, True)
        self.assertTrue(view.is_active)
        self.assertEqual(_FakeRoomRepo.calls, ["lock", "set_active"])

    def test_set_room_active_idempotent_same_state_returns_locked_row(self):
        # 同状态分支以锁定行构造 View：一致性读沿用事务先前快照可能返回旧状态，
        # 替身故意让 get() 与锁定行不同，断言返回的是锁定行的状态。
        _FakeRoomRepo.lock_result = Room(
            id=1, name="锁定行场地", location="二楼", is_active=True,
            created_at=NOW, updated_at=LATER,
        )
        _FakeRoomRepo.has_scheduled = True
        _FakeRoomRepo.get_result = _view(name="旧快照场地", is_active=False)
        view = self.service.set_room_active(Mock(), ADMIN, 1, True)
        self.assertEqual(view.name, "锁定行场地")
        self.assertEqual(view.location, "二楼")
        self.assertTrue(view.is_active)
        # 重复目标状态不写数据、不检查课次，也不再回读。
        self.assertEqual(_FakeRoomRepo.calls, ["lock"])

    def test_set_room_active_missing_raises_not_found(self):
        _FakeRoomRepo.lock_result = None
        with self.assertRaises(NotFoundError):
            self.service.set_room_active(Mock(), ADMIN, 999, False)
        self.assertEqual(_FakeRoomRepo.calls, ["lock"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
