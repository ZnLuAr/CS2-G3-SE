"""CourseService 单元测试：模板校验、归档规则与课次查询的角色范围。

仓储与身份校验用替身对象替换；真实 SQL 与约束由 MySQL 集成用例验证。
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import src.services.course_service as course_service_module
from src.errors import AuthenticationError, InvalidInputError, NotFoundError, PermissionDenied
from src.models.contracts import (
    Actor, CoachView, CourseInput, CourseView, DateWindow, NamedQuery, Page, PageRequest,
    RoomView, SessionQuery, SessionView,
)
from src.models.course import Course
from src.services.course_service import CourseService
from tests.support.clock import utc_clock_at

NOW = datetime(2026, 12, 1, 3, 0, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 12, 2, 3, 0, 0, tzinfo=timezone.utc)
FUTURE = datetime(2027, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
# 会员可见性以「课次开始晚于服务当前时刻」判定；固定在 NOW 与 FUTURE 之间，
# 使用例不随真实时间推移失效（FUTURE 始终未开始、NOW 始终已开始）。
FROZEN_NOW = datetime(2026, 12, 15, 0, 0, 0, tzinfo=timezone.utc)

ADMIN = Actor(account_id=1, role="admin", member_id=None, coach_id=None)
MEMBER = Actor(account_id=2, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=20)
RECEPTIONIST = Actor(account_id=4, role="receptionist", member_id=None, coach_id=None)
OTHER_COACH = Actor(account_id=5, role="coach", member_id=None, coach_id=21)


def _course_view(course_id=1, name="私教体验课", is_active=True):
    return CourseView(
        id=course_id, name=name, description=None, kind="private",
        duration_minutes=60, is_active=is_active, created_at=NOW, updated_at=LATER,
    )


def _course(course_id=1, is_active=True):
    return Course(
        id=course_id, name="私教体验课", description=None, kind="private",
        duration_minutes=60, is_active=is_active, created_at=NOW, updated_at=LATER,
    )


def _session_view(session_id=100, coach_id=20, status="scheduled", starts_at=None):
    return SessionView(
        id=session_id, course=_course_view(), coach=CoachView(
            id=coach_id, name="张教练", phone=None, is_active=True,
            created_at=NOW, updated_at=LATER,
        ), room=RoomView(
            id=1, name="一号房", location=None, is_active=True,
            created_at=NOW, updated_at=LATER,
        ), course_name="私教体验课", kind="private", duration_minutes=60,
        starts_at=starts_at or FUTURE, ends_at=FUTURE, capacity=1,
        occupied_count=0, available_count=1, status=status,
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


class _FakeCourseRepo:
    instances: list["_FakeCourseRepo"] = []
    calls: list[str] = []
    next_id = 1
    list_result = Page(items=[], total=0, page=1, page_size=20)
    get_result: CourseView | None = None
    lock_result: Course | None = None

    def __init__(self, session):
        self._session = session
        self.inputs: list = []
        _FakeCourseRepo.instances.append(self)

    def create(self, data):
        self.inputs.append(("create", data))
        type(self).calls.append("create")
        view = _course_view(course_id=type(self).next_id, name=data.name)
        type(self).next_id += 1
        return view

    def get(self, course_id):
        type(self).calls.append("get")
        return type(self).get_result

    def list(self, query):
        type(self).calls.append("list")
        type(self).last_query = query
        return type(self).list_result

    def lock(self, course_id):
        type(self).calls.append("lock")
        return type(self).lock_result

    def update(self, course_id, data):
        self.inputs.append(("update", course_id, data))
        type(self).calls.append("update")
        return _course_view(course_id=course_id, name=data.name)

    def set_active(self, course_id, active):
        self.inputs.append(("set_active", course_id, active))
        type(self).calls.append("set_active")
        return _course_view(course_id=course_id, is_active=active)


class _FakeSessionRepo:
    instances: list["_FakeSessionRepo"] = []
    calls: list[tuple] = []
    list_result = Page(items=[], total=0, page=1, page_size=20)
    get_result: SessionView | None = None

    def __init__(self, session):
        self._session = session
        _FakeSessionRepo.instances.append(self)

    def get(self, session_id):
        type(self).calls.append(("get", session_id))
        return type(self).get_result

    def list(self, query, *, scope_coach_id, bookable_after):
        type(self).calls.append(("list", query, scope_coach_id, bookable_after))
        return type(self).list_result


class CourseServiceTest(unittest.TestCase):
    def setUp(self):
        _FakeCourseRepo.instances = []
        _FakeCourseRepo.calls = []
        _FakeCourseRepo.next_id = 1
        _FakeCourseRepo.list_result = Page(items=[], total=0, page=1, page_size=20)
        _FakeCourseRepo.get_result = None
        _FakeCourseRepo.lock_result = None
        _FakeSessionRepo.instances = []
        _FakeSessionRepo.calls = []
        _FakeSessionRepo.list_result = Page(items=[], total=0, page=1, page_size=20)
        _FakeSessionRepo.get_result = None
        self.auth = _FakeAuth()
        patcher_course = patch.object(course_service_module, "CourseRepository", _FakeCourseRepo)
        patcher_session = patch.object(course_service_module, "SessionRepository", _FakeSessionRepo)
        patcher_course.start()
        patcher_session.start()
        self.addCleanup(patcher_course.stop)
        self.addCleanup(patcher_session.stop)
        self.service = CourseService(self.auth)  # type: ignore[arg-type]

    # ===== 模板：创建与修改校验 =====
    def test_create_course_validates_fields(self):
        cases = [
            (CourseInput(name="   ", description=None, kind="private", duration_minutes=60),
             "课程名称须为 1 至 100 字"),
            (CourseInput(name="课" * 101, description=None, kind="private", duration_minutes=60),
             "课程名称须为 1 至 100 字"),
            (CourseInput(name="体验课", description="说" * 1001, kind="private", duration_minutes=60),
             "课程说明须为空或 1 至 1000 字"),
            (CourseInput(name="体验课", description=123, kind="private", duration_minutes=60),
             "课程说明须为空或 1 至 1000 字"),
            (CourseInput(name="体验课", description=None, kind="group", duration_minutes=60),
             "课程类型当前只支持私教"),
            (CourseInput(name="体验课", description=None, kind="private", duration_minutes=0),
             "默认时长须为 1 至 150 的整数分钟"),
            (CourseInput(name="体验课", description=None, kind="private", duration_minutes=151),
             "默认时长须为 1 至 150 的整数分钟"),
            (CourseInput(name="体验课", description=None, kind="private", duration_minutes=True),
             "默认时长须为 1 至 150 的整数分钟"),
            (CourseInput(name="体验课", description=None, kind="private", duration_minutes=1.5),
             "默认时长须为 1 至 150 的整数分钟"),
            ("不是 CourseInput", "课程模板格式不正确"),
        ]
        for data, message in cases:
            with self.subTest(data=data):
                with self.assertRaises(InvalidInputError) as ctx:
                    self.service.create_course(Mock(), ADMIN, data)
                self.assertEqual(str(ctx.exception), message)
        self.assertEqual(_FakeCourseRepo.calls, [])

    def test_create_course_boundaries_are_accepted(self):
        for duration in (1, 150):
            with self.subTest(duration=duration):
                self.service.create_course(
                    Mock(), ADMIN,
                    CourseInput(name="体验课", description="  ", kind="private", duration_minutes=duration),
                )
                data = _FakeCourseRepo.instances[-1].inputs[0][1]
                self.assertEqual(data.duration_minutes, duration)
                # 说明去空白后为空按 None 处理。
                self.assertIsNone(data.description)

    def test_update_course_validates_fields(self):
        _FakeCourseRepo.lock_result = _course()
        with self.assertRaises(InvalidInputError):
            self.service.update_course(
                Mock(), ADMIN, 1,
                CourseInput(name="体验课", description=None, kind="group", duration_minutes=60),
            )
        self.assertEqual(_FakeCourseRepo.calls, [])

    def test_template_role_checks_reject_non_admin_writes(self):
        data = CourseInput(name="体验课", description=None, kind="private", duration_minutes=60)
        for actor in (MEMBER, COACH, RECEPTIONIST):
            with self.subTest(role=actor.role):
                with self.assertRaises(PermissionDenied):
                    self.service.create_course(Mock(), actor, data)
                with self.assertRaises(PermissionDenied):
                    self.service.update_course(Mock(), actor, 1, data)
                with self.assertRaises(PermissionDenied):
                    self.service.set_course_active(Mock(), actor, 1, False)
        self.assertEqual(_FakeCourseRepo.calls, [])

    def test_update_course_keeps_original_on_invalid_input(self):
        _FakeCourseRepo.lock_result = _course()
        with self.assertRaises(InvalidInputError):
            self.service.update_course(
                Mock(), ADMIN, 1,
                CourseInput(name="   ", description=None, kind="private", duration_minutes=60),
            )
        self.assertEqual(_FakeCourseRepo.calls, [])

    def test_update_course_updates_via_lock(self):
        _FakeCourseRepo.lock_result = _course()
        view = self.service.update_course(
            Mock(), ADMIN, 1,
            CourseInput(name="新课", description=None, kind="private", duration_minutes=90),
        )
        self.assertEqual(view.name, "新课")
        self.assertEqual(_FakeCourseRepo.calls, ["lock", "update"])

    def test_update_course_missing_raises_not_found(self):
        _FakeCourseRepo.lock_result = None
        with self.assertRaises(NotFoundError):
            self.service.update_course(
                Mock(), ADMIN, 999,
                CourseInput(name="新课", description=None, kind="private", duration_minutes=90),
            )

    def test_get_course_missing_raises_not_found(self):
        with self.assertRaises(NotFoundError):
            self.service.get_course(Mock(), ADMIN, 999)

    def test_get_course_non_admin_inactive_not_found(self):
        _FakeCourseRepo.get_result = _course_view(is_active=False)
        with self.assertRaises(NotFoundError):
            self.service.get_course(Mock(), MEMBER, 1)
        view = self.service.get_course(Mock(), ADMIN, 1)
        self.assertFalse(view.is_active)

    def test_list_courses_filters_reach_repository(self):
        _FakeCourseRepo.list_result = Page(items=[_course_view()], total=1, page=1, page_size=20)
        query = NamedQuery(keyword=" 体验 ", is_active=True, paging=PageRequest(page=2, page_size=10))
        page = self.service.list_courses(Mock(), ADMIN, query)
        scoped = _FakeCourseRepo.last_query
        self.assertEqual(scoped.keyword, "体验")
        self.assertTrue(scoped.is_active)
        self.assertEqual(scoped.paging.page, 2)
        self.assertEqual(scoped.paging.page_size, 10)
        self.assertEqual(page.total, 1)

    def test_list_courses_non_admin_forced_active(self):
        for actor in (MEMBER, COACH, RECEPTIONIST):
            with self.subTest(role=actor.role):
                self.service.list_courses(
                    Mock(), actor, NamedQuery(is_active=False, paging=PageRequest())
                )
                self.assertTrue(_FakeCourseRepo.last_query.is_active)

    def test_list_courses_validates_query(self):
        cases = [
            NamedQuery(paging=PageRequest(page=0)),
            NamedQuery(paging=PageRequest(page_size=101)),
            NamedQuery(keyword=123),
            NamedQuery(is_active="yes"),
            "不是 NamedQuery",
        ]
        for query in cases:
            with self.subTest(query=query):
                with self.assertRaises(InvalidInputError):
                    self.service.list_courses(Mock(), ADMIN, query)
        self.assertEqual(_FakeCourseRepo.calls, [])

    # ===== 模板：归档 =====
    def test_set_course_active_no_session_check(self):
        # 归档不做 scheduled 课次检查：已有课次仍可处理和查询。
        _FakeCourseRepo.lock_result = _course(is_active=True)
        view = self.service.set_course_active(Mock(), ADMIN, 1, False)
        self.assertFalse(view.is_active)
        self.assertEqual(_FakeCourseRepo.calls, ["lock", "set_active"])

    def test_set_course_active_idempotent_same_state_returns_locked_row(self):
        # 同状态分支以锁定行构造 View：一致性读沿用事务先前快照可能返回旧状态，
        # 替身故意让 get() 与锁定行不同，断言返回的是锁定行的状态。
        _FakeCourseRepo.lock_result = Course(
            id=1, name="锁定行课", description=None, kind="private", duration_minutes=60,
            is_active=True, created_at=NOW, updated_at=LATER,
        )
        _FakeCourseRepo.get_result = _course_view(name="旧快照课", is_active=False)
        view = self.service.set_course_active(Mock(), ADMIN, 1, True)
        self.assertEqual(view.name, "锁定行课")
        self.assertEqual(view.duration_minutes, 60)
        self.assertTrue(view.is_active)
        # 重复目标状态不写数据，也不再回读。
        self.assertEqual(_FakeCourseRepo.calls, ["lock"])

    def test_set_course_active_missing_raises_not_found(self):
        _FakeCourseRepo.lock_result = None
        with self.assertRaises(NotFoundError):
            self.service.set_course_active(Mock(), ADMIN, 999, False)

    # ===== 课次：详情可见性 =====
    def test_get_session_visibility_by_role(self):
        # 服务时钟固定在 FROZEN_NOW：断言只依赖种子时刻，与运行日期无关。
        with patch.object(course_service_module, "datetime", utc_clock_at(FROZEN_NOW)):
            self._check_session_visibility()

    def _check_session_visibility(self):
        # 会员：未开始 scheduled 可见。
        _FakeSessionRepo.get_result = _session_view(status="scheduled", starts_at=FUTURE)
        view = self.service.get_session(Mock(), MEMBER, 100)
        self.assertEqual(view.id, 100)
        # 会员：已开始或非 scheduled 不可见。
        _FakeSessionRepo.get_result = _session_view(status="completed")
        with self.assertRaises(NotFoundError):
            self.service.get_session(Mock(), MEMBER, 100)
        past = _session_view(status="scheduled", starts_at=NOW)
        _FakeSessionRepo.get_result = past
        with self.assertRaises(NotFoundError):
            self.service.get_session(Mock(), MEMBER, 100)
        # 教练：本人可见，他人不可见。
        _FakeSessionRepo.get_result = _session_view(coach_id=20)
        view = self.service.get_session(Mock(), COACH, 100)
        self.assertEqual(view.coach.id, 20)
        _FakeSessionRepo.get_result = _session_view(coach_id=21)
        with self.assertRaises(NotFoundError):
            self.service.get_session(Mock(), COACH, 100)
        # 前台与管理员：全部可见（含已开始与已完成）。
        _FakeSessionRepo.get_result = past
        view = self.service.get_session(Mock(), RECEPTIONIST, 100)
        self.assertEqual(view.id, 100)
        view = self.service.get_session(Mock(), ADMIN, 100)
        self.assertEqual(view.id, 100)

    def test_get_session_missing_raises_not_found(self):
        _FakeSessionRepo.get_result = None
        with self.assertRaises(NotFoundError):
            self.service.get_session(Mock(), ADMIN, 999)

    def test_get_session_validates_id(self):
        for bad_id in (0, -1, True, "1"):
            with self.subTest(session_id=bad_id):
                with self.assertRaises(InvalidInputError):
                    self.service.get_session(Mock(), ADMIN, bad_id)
        self.assertEqual(_FakeSessionRepo.calls, [])

    # ===== 课次：列表范围 =====
    def test_list_sessions_coach_scope(self):
        page = Page(items=[_session_view()], total=1, page=1, page_size=20)
        _FakeSessionRepo.list_result = page
        # 教练传他人 coach_id：查询条件被覆盖为本人编号，结果恒为本人课表。
        result = self.service.list_sessions(
            Mock(), COACH, SessionQuery(coach_id=21, paging=PageRequest())
        )
        self.assertEqual(result, page)
        _, query, scope_coach_id, bookable_after = _FakeSessionRepo.calls[0]
        self.assertEqual(scope_coach_id, 20)
        self.assertIsNone(bookable_after)
        self.assertEqual(query.coach_id, 20)

    def test_list_sessions_member_gets_bookable_after(self):
        self.service.list_sessions(Mock(), MEMBER, SessionQuery(status="scheduled"))
        _, query, scope_coach_id, bookable_after = _FakeSessionRepo.calls[0]
        self.assertIsNone(scope_coach_id)
        self.assertIsNotNone(bookable_after)
        self.assertLess(bookable_after, datetime.now(timezone.utc))

    def test_list_sessions_staff_see_everything(self):
        for actor in (RECEPTIONIST, ADMIN):
            with self.subTest(role=actor.role):
                self.service.list_sessions(Mock(), actor, SessionQuery())
                _, query, scope_coach_id, bookable_after = _FakeSessionRepo.calls[-1]
                self.assertIsNone(scope_coach_id)
                self.assertIsNone(bookable_after)

    def test_list_sessions_view_has_no_member_data(self):
        _FakeSessionRepo.list_result = Page(items=[_session_view()], total=1, page=1, page_size=20)
        page = self.service.list_sessions(Mock(), ADMIN, SessionQuery())
        self.assertEqual(len(page.items), 1)
        view = page.items[0]
        # SessionView 结构上不含任何会员资料：无 member 字段。
        self.assertFalse(any("member" in field for field in vars(view)))

    def test_list_sessions_validates_query(self):
        cases = [
            SessionQuery(paging=PageRequest(page=0)),
            SessionQuery(paging=PageRequest(page_size=101)),
            SessionQuery(coach_id=0),
            SessionQuery(coach_id=True),
            SessionQuery(room_id=-1),
            SessionQuery(status="done"),
            SessionQuery(kind="group"),
            SessionQuery(window=DateWindow(start=FUTURE, end=FUTURE)),
            SessionQuery(window=DateWindow(
                start=datetime(2026, 1, 2, tzinfo=None), end=datetime(2026, 1, 3, tzinfo=timezone.utc))),
            SessionQuery(window=DateWindow(
                start=datetime(2026, 1, 3, tzinfo=timezone.utc), end=datetime(2026, 1, 2, tzinfo=timezone.utc))),
            "不是 SessionQuery",
        ]
        for query in cases:
            with self.subTest(query=query):
                with self.assertRaises(InvalidInputError):
                    self.service.list_sessions(Mock(), ADMIN, query)
        # 类型筛选的提示只针对类型，不复用状态的消息。
        with self.assertRaisesRegex(InvalidInputError, "类型筛选不合法"):
            self.service.list_sessions(Mock(), ADMIN, SessionQuery(kind="group"))
        with self.assertRaisesRegex(InvalidInputError, "状态筛选不合法"):
            self.service.list_sessions(Mock(), ADMIN, SessionQuery(status="done"))
        self.assertEqual(_FakeSessionRepo.calls, [])

    def test_list_sessions_valid_window_passes_through(self):
        window = DateWindow(
            start=datetime(2026, 12, 1, tzinfo=timezone.utc),
            end=datetime(2026, 12, 2, tzinfo=timezone.utc),
        )
        self.service.list_sessions(
            Mock(), ADMIN, SessionQuery(room_id=1, window=window, status="scheduled")
        )
        _, query, scope_coach_id, bookable_after = _FakeSessionRepo.calls[0]
        self.assertEqual(query.window, window)
        self.assertEqual(query.room_id, 1)
        self.assertEqual(query.status, "scheduled")
        self.assertIsNone(scope_coach_id)
        self.assertIsNone(bookable_after)

    def test_list_sessions_window_compared_as_utc(self):
        """窗口起止按换算后的 UTC 比较：夏令时回拨的重复小时内不按墙上时间误判。"""
        new_york = ZoneInfo("America/New_York")
        # 2026-11-01 01:45 fold=0 → 05:45 UTC，01:15 fold=1 → 06:15 UTC：
        # 墙上时间 start > end，但 UTC 顺序合法，是跨重复半小时的合法窗口。
        fold_start = datetime(2026, 11, 1, 1, 45, tzinfo=new_york, fold=0)
        fold_end = datetime(2026, 11, 1, 1, 15, tzinfo=new_york, fold=1)
        self.service.list_sessions(
            Mock(), ADMIN,
            SessionQuery(window=DateWindow(start=fold_start, end=fold_end), paging=PageRequest()),
        )
        self.assertEqual(len(_FakeSessionRepo.calls), 1)
        # 反向窗口（UTC 颠倒、墙上时间看似合法）仍被拒绝，且不触达仓储。
        with self.assertRaises(InvalidInputError):
            self.service.list_sessions(
                Mock(), ADMIN,
                SessionQuery(window=DateWindow(start=fold_end, end=fold_start), paging=PageRequest()),
            )
        self.assertEqual(len(_FakeSessionRepo.calls), 1)

    def test_disabled_account_cannot_query(self):
        auth = _FakeAuth(error=AuthenticationError("当前登录身份已失效"))
        service = CourseService(auth)  # type: ignore[arg-type]
        with self.assertRaises(AuthenticationError):
            service.get_session(Mock(), ADMIN, 100)
        with self.assertRaises(AuthenticationError):
            service.list_sessions(Mock(), ADMIN, SessionQuery())
        self.assertEqual(_FakeSessionRepo.calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
