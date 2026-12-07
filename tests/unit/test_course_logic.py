"""CourseLogic 单元测试：事务边界、提交未知、1213 重试、错误映射与提交后日志。

会话工厂、事务上下文、服务与日志函数都用替身，不连接数据库；
真实回滚与并发由 MySQL 集成用例验证。
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from sqlalchemy.exc import OperationalError, SQLAlchemyError

import src.logic.course_logic as course_logic_module
from src.errors import OutcomeUnknownError, StorageError
from src.logging import Operation
from src.models.contracts import (
    Actor, CoachInput, CoachView, CourseInput, CourseView, NamedQuery, Page, PageRequest,
    RoomInput, RoomView, SessionQuery, SessionView,
)
from src.logic.course_logic import CourseLogic

NOW = datetime(2026, 12, 1, 3, 0, 0, tzinfo=timezone.utc)

ADMIN = Actor(account_id=1, role="admin", member_id=None, coach_id=None)

COACH_DATA = CoachInput(name="张教练", phone=None)
COURSE_DATA = CourseInput(name="私教体验课", description=None, kind="private", duration_minutes=60)
ROOM_DATA = RoomInput(name="一号房", location=None)


def _coach_view(coach_id=7):
    return CoachView(id=coach_id, name="张教练", phone=None, is_active=True,
                     created_at=NOW, updated_at=NOW)


def _course_view(course_id=7):
    return CourseView(id=course_id, name="私教体验课", description=None, kind="private",
                      duration_minutes=60, is_active=True, created_at=NOW, updated_at=NOW)


def _room_view(room_id=7):
    return RoomView(id=room_id, name="一号房", location=None, is_active=True,
                    created_at=NOW, updated_at=NOW)


def _page():
    return Page(items=[_coach_view()], total=1, page=1, page_size=20)


class _Deadlock(Exception):
    """伪装的 DBAPI 异常：带 1213 参数，模仿驱动层的死锁错误。"""


def _deadlock_error():
    return OperationalError("UPDATE coaches SET ...", {}, _Deadlock(1213, "Deadlock found"))


class _FakeSession:
    def __init__(self):
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.closed = True
        return False


class _FakeTransaction:
    def __init__(self, session, *, request_id=None, record_id=None, fail_commit=False):
        self._session = session
        self.request_id = request_id
        self.record_id = record_id
        self._fail_commit = fail_commit
        self.entered = False
        self.exited_with = None

    def __enter__(self):
        self.entered = True
        return self._session

    def __exit__(self, exc_type, exc, tb):
        self.exited_with = exc_type
        if exc_type is None and self._fail_commit:
            raise OutcomeUnknownError(
                "事务提交结果未知", request_id=self.request_id, record_id=self.record_id
            )
        return False


class _FakeService:
    """服务替身：记录每次调用；按预设脚本返回结果或抛出异常。

    outcomes 是异常或结果的队列，按调用次序逐个消费；耗尽后重复最后一项。
    """

    def __init__(self, outcomes):
        self._outcomes = list(outcomes)
        self.calls: list[tuple] = []

    def _handle(self, call):
        self.calls.append(call)
        outcome = self._outcomes.pop(0) if len(self._outcomes) > 1 else self._outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def create_coach(self, session, actor, data):
        return self._handle(("create_coach", data))

    def update_coach(self, session, actor, coach_id, data):
        return self._handle(("update_coach", coach_id, data))

    def get_coach(self, session, actor, coach_id):
        return self._handle(("get_coach", coach_id))

    def list_coaches(self, session, actor, query):
        return self._handle(("list_coaches", query))

    def set_coach_active(self, session, actor, coach_id, is_active):
        return self._handle(("set_coach_active", coach_id, is_active))

    def create_course(self, session, actor, data):
        return self._handle(("create_course", data))

    def update_course(self, session, actor, course_id, data):
        return self._handle(("update_course", course_id, data))

    def get_course(self, session, actor, course_id):
        return self._handle(("get_course", course_id))

    def list_courses(self, session, actor, query):
        return self._handle(("list_courses", query))

    def set_course_active(self, session, actor, course_id, is_active):
        return self._handle(("set_course_active", course_id, is_active))

    def get_session(self, session, actor, session_id):
        return self._handle(("get_session", session_id))

    def list_sessions(self, session, actor, query):
        return self._handle(("list_sessions", query))

    def create_room(self, session, actor, data):
        return self._handle(("create_room", data))

    def update_room(self, session, actor, room_id, data):
        return self._handle(("update_room", room_id, data))

    def get_room(self, session, actor, room_id):
        return self._handle(("get_room", room_id))

    def list_rooms(self, session, actor, query):
        return self._handle(("list_rooms", query))

    def set_room_active(self, session, actor, room_id, is_active):
        return self._handle(("set_room_active", room_id, is_active))


class CourseLogicTestBase(unittest.TestCase):
    def setUp(self):
        self.opened: list[_FakeSession] = []
        self.transactions: list[_FakeTransaction] = []
        self.logged: list[dict] = []
        self._fail_commit = False

        def transaction_factory(session, *, request_id=None, record_id=None):
            tx = _FakeTransaction(
                session, request_id=request_id, record_id=record_id, fail_commit=self._fail_commit
            )
            self.transactions.append(tx)
            return tx

        def session_factory():
            session = _FakeSession()
            self.opened.append(session)
            return session

        def log_success(operation, *, actor_id=None, result_id=None):
            self.logged.append({"operation": operation, "actor_id": actor_id, "result_id": result_id})

        self._patches = [
            patch.object(course_logic_module, "transaction", transaction_factory),
            patch.object(course_logic_module, "log_success", log_success),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)
        self.logic = CourseLogic(session_factory, None, None, None)  # type: ignore[arg-type]

    def _logic(self, outcomes):
        return self.logic, _FakeService(outcomes)

    def _wire(self, service, attr):
        """把替身服务接到对应字段上（构造器三个服务参数分属三个模块）。"""
        setattr(self.logic, attr, service)


class WriteEntryTest(CourseLogicTestBase):
    def test_write_entry_uses_transaction_and_logs_success(self):
        service = _FakeService([_coach_view()])
        self._wire(service, "_coach_service")

        result = self.logic.create_coach(ADMIN, COACH_DATA)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.transactions), 1)
        self.assertTrue(self.transactions[0].entered)
        self.assertEqual(self.transactions[0].exited_with, None)
        # 本单元写操作不带 request_id（操作记录表只覆盖九个幂等操作名）。
        self.assertIsNone(self.transactions[0].request_id)
        self.assertTrue(self.opened[0].closed)
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.logged[0]["operation"], Operation.COACH_CREATE.value)
        self.assertEqual(self.logged[0]["actor_id"], 1)
        self.assertEqual(self.logged[0]["result_id"], 7)

    def test_activate_logs_by_direction(self):
        service = _FakeService([_coach_view()])
        self._wire(service, "_coach_service")
        self.logic.set_coach_active(ADMIN, 7, True)
        self.assertEqual(self.logged[0]["operation"], Operation.COACH_ACTIVATE.value)

        service = _FakeService([_coach_view()])
        self._wire(service, "_coach_service")
        self.logged.clear()
        self.logic.set_coach_active(ADMIN, 7, False)
        self.assertEqual(self.logged[0]["operation"], Operation.COACH_DEACTIVATE.value)

    def test_template_and_room_writes_log_own_operation(self):
        cases = [
            ("_course_service", lambda: self.logic.create_course(ADMIN, COURSE_DATA),
             Operation.COURSE_CREATE.value),
            ("_course_service", lambda: self.logic.update_course(ADMIN, 7, COURSE_DATA),
             Operation.COURSE_UPDATE.value),
            ("_room_service", lambda: self.logic.create_room(ADMIN, ROOM_DATA),
             Operation.ROOM_CREATE.value),
            ("_room_service", lambda: self.logic.update_room(ADMIN, 7, ROOM_DATA),
             Operation.ROOM_UPDATE.value),
        ]
        for attr, call, operation in cases:
            with self.subTest(operation=operation):
                service = _FakeService([_coach_view()])
                self._wire(service, attr)
                self.logged.clear()
                call()
                self.assertEqual(self.logged[0]["operation"], operation)

    def test_business_error_propagates_without_logging(self):
        service = _FakeService([StorageError("教练资料格式不正确")])
        self._wire(service, "_coach_service")

        with self.assertRaises(StorageError):
            self.logic.update_coach(ADMIN, 7, COACH_DATA)

        self.assertEqual(self.transactions[0].exited_with, StorageError)
        self.assertTrue(self.opened[0].closed)
        self.assertEqual(self.logged, [])

    def test_storage_error_wraps_sqlalchemy_error(self):
        service = _FakeService([SQLAlchemyError("boom")])
        self._wire(service, "_coach_service")

        with self.assertRaises(StorageError) as ctx:
            self.logic.create_coach(ADMIN, COACH_DATA)
        self.assertIsInstance(ctx.exception.__cause__, SQLAlchemyError)

        service = _FakeService([SQLAlchemyError("boom")])
        self._wire(service, "_room_service")
        with self.assertRaises(StorageError):
            self.logic.list_rooms(ADMIN, NamedQuery(paging=PageRequest()))
        self.assertTrue(self.opened[-1].closed)
        self.assertEqual(self.logged, [])

    def test_deadlock_1213_retries_once_then_succeeds(self):
        service = _FakeService([_deadlock_error(), _coach_view()])
        self._wire(service, "_coach_service")

        result = self.logic.create_coach(ADMIN, COACH_DATA)

        self.assertEqual(result.id, 7)
        self.assertEqual(len(self.transactions), 2)
        self.assertEqual(len(self.opened), 2)
        self.assertTrue(all(s.closed for s in self.opened))
        self.assertEqual(len(self.logged), 1)
        self.assertEqual(self.logged[0]["operation"], Operation.COACH_CREATE.value)

    def test_deadlock_twice_raises_storage_error(self):
        """重试机会只有一次：第二次死锁不再重试，按存储失败处理。"""
        service = _FakeService([_deadlock_error(), _deadlock_error()])
        self._wire(service, "_room_service")

        with self.assertRaises(StorageError) as ctx:
            self.logic.create_room(ADMIN, ROOM_DATA)
        self.assertIsInstance(ctx.exception.__cause__, OperationalError)
        self.assertEqual(len(self.transactions), 2)
        self.assertEqual(self.logged, [])

    def test_non_deadlock_operational_error_raises_immediately(self):
        """非 1213 的驱动错误（orig.args[0] 不是 1213）不重试。"""
        service = _FakeService([OperationalError("SELECT 1", {}, _Deadlock(1214, "other"))])
        self._wire(service, "_coach_service")

        with self.assertRaises(StorageError):
            self.logic.get_coach(ADMIN, 7)
        self.assertEqual(len(self.transactions), 1)

    def test_commit_unknown_raises_outcome_unknown_with_record_id(self):
        self._fail_commit = True
        service = _FakeService([_coach_view()])
        self._wire(service, "_coach_service")

        with self.assertRaises(OutcomeUnknownError) as ctx:
            self.logic.update_coach(ADMIN, 7, COACH_DATA)

        self.assertIsNone(ctx.exception.request_id)
        self.assertEqual(ctx.exception.record_id, 7)
        self.assertTrue(self.opened[0].closed)
        self.assertEqual(self.logged, [])


class RecordIdTest(CourseLogicTestBase):
    def test_set_active_passes_record_id_to_transaction(self):
        service = _FakeService([_coach_view(), _course_view(), _room_view()])
        self._wire(service, "_coach_service")
        self.logic.set_coach_active(ADMIN, 7, False)
        self.assertEqual(self.transactions[0].record_id, 7)

        service = _FakeService([_coach_view()])
        self._wire(service, "_course_service")
        self.logic.set_course_active(ADMIN, 8, False)
        self.assertEqual(self.transactions[1].record_id, 8)

        service = _FakeService([_coach_view()])
        self._wire(service, "_room_service")
        self.logic.set_room_active(ADMIN, 9, False)
        self.assertEqual(self.transactions[2].record_id, 9)

    def test_update_passes_record_id_to_transaction(self):
        service = _FakeService([_coach_view(), _course_view(), _room_view()])
        self._wire(service, "_coach_service")
        self.logic.update_coach(ADMIN, 7, COACH_DATA)
        self.assertEqual(self.transactions[0].record_id, 7)

        service = _FakeService([_coach_view()])
        self._wire(service, "_course_service")
        self.logic.update_course(ADMIN, 8, COURSE_DATA)
        self.assertEqual(self.transactions[1].record_id, 8)

        service = _FakeService([_coach_view()])
        self._wire(service, "_room_service")
        self.logic.update_room(ADMIN, 9, ROOM_DATA)
        self.assertEqual(self.transactions[2].record_id, 9)

    def test_create_has_no_record_id(self):
        service = _FakeService([_coach_view()])
        self._wire(service, "_coach_service")
        self.logic.create_coach(ADMIN, COACH_DATA)
        self.assertIsNone(self.transactions[0].record_id)

    def test_create_commit_unknown_attaches_created_id(self):
        """创建无法预先把编号传入事务；提交结果未知时把服务返回的新编号回填到异常。"""
        cases = [
            ("_coach_service", lambda: self.logic.create_coach(ADMIN, COACH_DATA), _coach_view(7)),
            ("_course_service", lambda: self.logic.create_course(ADMIN, COURSE_DATA), _course_view(8)),
            ("_room_service", lambda: self.logic.create_room(ADMIN, ROOM_DATA), _room_view(9)),
        ]
        for attr, call, view in cases:
            with self.subTest(record_id=view.id):
                self._fail_commit = True
                service = _FakeService([view])
                self._wire(service, attr)
                with self.assertRaises(OutcomeUnknownError) as ctx:
                    call()
                self.assertIsNone(ctx.exception.request_id)
                self.assertEqual(ctx.exception.record_id, view.id)
                # 事务本身仍不带编号：编号是在服务返回后才产生的。
                self.assertIsNone(self.transactions[-1].record_id)
                self.assertTrue(self.opened[-1].closed)
                self.assertEqual(self.logged, [])


class ReadEntryTest(CourseLogicTestBase):
    def test_read_entrys_share_one_snapshot(self):
        """只读入口各用一个短事务：详情、列表与课表在同一事务内完成查询与计数。"""
        page = _page()
        service = _FakeService([_coach_view(), page, page])
        self._wire(service, "_coach_service")
        self.logic.get_coach(ADMIN, 7)
        self.logic.list_coaches(ADMIN, NamedQuery(paging=PageRequest()))
        for count in (1, 2):
            self.assertEqual(len(self.transactions[:count]), count)
            self.assertTrue(self.transactions[count - 1].entered)
        self.assertTrue(self.opened[-1].closed)

        service = _FakeService([_page(), _page()])
        self._wire(service, "_course_service")
        self.logic.get_session(ADMIN, 100)
        self.logic.list_sessions(ADMIN, SessionQuery(paging=PageRequest()))
        self.assertEqual(len(self.transactions), 4)
        self.assertEqual(self.logged, [])

    def test_read_entries_map_database_error(self):
        for attr, call in (
            ("_course_service", lambda: self.logic.get_course(ADMIN, 7)),
            ("_course_service", lambda: self.logic.get_session(ADMIN, 100)),
            ("_course_service", lambda: self.logic.list_sessions(ADMIN, SessionQuery(paging=PageRequest()))),
            ("_room_service", lambda: self.logic.get_room(ADMIN, 7)),
        ):
            with self.subTest(entry=call):
                service = _FakeService([SQLAlchemyError("boom")])
                self._wire(service, attr)
                with self.assertRaises(StorageError):
                    call()

    def test_unimplemented_entries_raise_not_implemented(self):
        for call in (
            lambda: self.logic.create_session(ADMIN, None, "rid"),
            lambda: self.logic.get_session_by_request(ADMIN, "rid"),
            lambda: self.logic.complete_session(ADMIN, 1),
        ):
            with self.subTest(entry=call):
                with self.assertRaises(NotImplementedError):
                    call()
        self.assertEqual(self.opened, [])
        self.assertEqual(self.transactions, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
