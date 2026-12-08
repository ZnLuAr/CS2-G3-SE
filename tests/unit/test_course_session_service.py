"""CourseService 排课与按请求编号核实的单元测试：输入校验、锁内重查、幂等与权限。

仓储与身份校验用替身对象替换；真实 SQL、约束与并发由 MySQL 集成用例验证。
"""

from __future__ import annotations

import hashlib
import json
import unittest
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import src.services.course_service as course_service_module
from src.errors import (
    ConflictError,
    InvalidInputError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
    ScheduleConflict,
    StorageError,
)
from src.models.contracts import (
    Actor,
    CoachView,
    CourseView,
    DateWindow,
    RoomView,
    SessionInput,
    SessionView,
)
from src.models.course import Coach, Course, CourseSession, Room
from src.models.operation import OperationRecord
from src.services.course_service import CourseService

NOW = datetime(2026, 12, 1, 3, 0, 0, tzinfo=timezone.utc)
STARTS = datetime.now(timezone.utc) + timedelta(hours=48)
ENDS = STARTS + timedelta(minutes=60)
RID = str(uuid.uuid4())

ADMIN = Actor(account_id=1, role="admin", member_id=None, coach_id=None)
MEMBER = Actor(account_id=2, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=20)
RECEPTIONIST = Actor(account_id=4, role="receptionist", member_id=None, coach_id=None)


def _input(**overrides) -> SessionInput:
    fields = dict(course_id=1, coach_id=20, room_id=5, starts_at=STARTS, ends_at=ENDS)
    fields.update(overrides)
    return SessionInput(**fields)


def _expected_hash(data: SessionInput) -> str:
    """按合同 12.7.1 的规范载荷复算摘要，用于核对服务生成的 payload_hash。"""
    payload = {
        "course_id": data.course_id,
        "coach_id": data.coach_id,
        "room_id": data.room_id,
        "starts_at": data.starts_at.astimezone(timezone.utc).isoformat(),
        "ends_at": data.ends_at.astimezone(timezone.utc).isoformat(),
    }
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _course(course_id=1, name="私教体验课", duration_minutes=60, is_active=True) -> Course:
    return Course(
        id=course_id, name=name, description=None, kind="private",
        duration_minutes=duration_minutes, is_active=is_active,
        created_at=NOW, updated_at=NOW,
    )


def _coach(coach_id=20, is_active=True) -> Coach:
    return Coach(
        id=coach_id, name="张教练", phone=None, is_active=is_active,
        created_at=NOW, updated_at=NOW,
    )


def _room(room_id=5, is_active=True) -> Room:
    return Room(
        id=room_id, name="一号房", location=None, is_active=is_active,
        created_at=NOW, updated_at=NOW,
    )


def _course_session(**overrides) -> CourseSession:
    """已下课的 scheduled 课次存储行：结束课次用例的默认锁定结果。"""
    now = datetime.now(timezone.utc)
    fields = dict(
        id=100, course_id=1, course_name="私教体验课", kind="private",
        coach_id=20, room_id=5,
        starts_at=now - timedelta(hours=1), ends_at=now - timedelta(minutes=30),
        capacity=1, status="scheduled", created_at=NOW, updated_at=NOW,
    )
    fields.update(overrides)
    return CourseSession(**fields)


def _session_view(session_id=100, status="scheduled", available_count=1,
                  course_name="私教体验课", kind="private",
                  occupied_count=0, updated_at=None) -> SessionView:
    return SessionView(
        id=session_id,
        course=CourseView(id=1, name=course_name, description=None, kind=kind,
                          duration_minutes=60, is_active=True, created_at=NOW, updated_at=NOW),
        coach=CoachView(id=20, name="张教练", phone=None, is_active=True,
                        created_at=NOW, updated_at=NOW),
        room=RoomView(id=5, name="一号房", location=None, is_active=True,
                      created_at=NOW, updated_at=NOW),
        course_name=course_name, kind=kind, duration_minutes=60,
        starts_at=STARTS, ends_at=ENDS, capacity=1, occupied_count=occupied_count,
        available_count=available_count, status=status,
        created_at=NOW, updated_at=updated_at or NOW,
    )


def _record(**overrides) -> OperationRecord:
    fields = dict(
        id=1, request_id=RID, actor_id=1, operation="create_session",
        payload_hash=_expected_hash(_input()), result_id=100, created_at=NOW,
    )
    fields.update(overrides)
    return OperationRecord(**fields)


class _FakeAuth:
    def __init__(self):
        self.calls = 0

    def verify_actor(self, session, actor):
        self.calls += 1
        return actor


class _FakeOperationRepo:
    instances: list["_FakeOperationRepo"] = []

    get_result: OperationRecord | None = None
    get_for_update_result: OperationRecord | None = None

    def __init__(self, session):
        self.get_calls: list[str] = []
        self.get_for_update_calls: list[str] = []
        self.created: list[dict] = []
        _FakeOperationRepo.instances.append(self)

    def get_by_request(self, request_id):
        self.get_calls.append(request_id)
        return type(self).get_result

    def get_by_request_for_update(self, request_id):
        self.get_for_update_calls.append(request_id)
        return type(self).get_for_update_result

    def create(self, *, request_id, actor_id, operation, payload_hash, result_id):
        self.created.append(dict(
            request_id=request_id, actor_id=actor_id, operation=operation,
            payload_hash=payload_hash, result_id=result_id,
        ))
        return _record()


class _FakeSessionRepo:
    instances: list["_FakeSessionRepo"] = []

    get_result: SessionView | None = None
    lock_result: CourseSession | None = None
    existing_rows: list[dict] = []  # has_conflict 按真实 SQL 语义评估的既有课次
    set_status_occupied_count = 0  # set_status 回读视图的占用数（模拟快照回读口径）

    def __init__(self, session):
        self.created_with: tuple | None = None
        self.conflict_called_with: tuple | None = None
        self.lock_calls: list[int] = []
        self.status_updates: list[tuple[int, str]] = []
        _FakeSessionRepo.instances.append(self)

    def get(self, session_id):
        return type(self).get_result

    def lock(self, session_id):
        self.lock_calls.append(session_id)
        return type(self).lock_result

    def set_status(self, session_id, status):
        self.status_updates.append((session_id, status))
        # 非 scheduled 不计算余位（get 的既有口径）：结束后可用名额为 0。
        available = 1 if status == "scheduled" else 0
        return _session_view(session_id=session_id, status=status, available_count=available,
                             occupied_count=type(self).set_status_occupied_count)

    def create(self, data, *, course_name, kind):
        self.created_with = (data, course_name, kind)
        return _session_view(session_id=200, course_name=course_name, kind=kind)

    def has_conflict(self, *, coach_id, room_id, window):
        self.conflict_called_with = (coach_id, room_id, window)
        for row in type(self).existing_rows:
            overlaps = (
                row["coach_id"] == coach_id or row["room_id"] == room_id
            ) and row["starts_at"] < window.end and row["ends_at"] > window.start
            if row["status"] != "cancelled" and overlaps:
                return True
        return False


class _FakeCoachRepo:
    instances: list["_FakeCoachRepo"] = []
    lock_result: Coach | None = None

    def __init__(self, session):
        self.lock_calls: list[int] = []
        _FakeCoachRepo.instances.append(self)

    def lock(self, coach_id):
        self.lock_calls.append(coach_id)
        return type(self).lock_result


class _FakeCourseRepo:
    instances: list["_FakeCourseRepo"] = []
    lock_result: Course | None = None

    def __init__(self, session):
        self.lock_calls: list[int] = []
        _FakeCourseRepo.instances.append(self)

    def lock(self, course_id):
        self.lock_calls.append(course_id)
        return type(self).lock_result


class _FakeRoomRepo:
    instances: list["_FakeRoomRepo"] = []
    lock_result: Room | None = None

    def __init__(self, session):
        self.lock_calls: list[int] = []
        _FakeRoomRepo.instances.append(self)

    def lock(self, room_id):
        self.lock_calls.append(room_id)
        return type(self).lock_result


class _FakeBookingRepo:
    instances: list["_FakeBookingRepo"] = []

    has_open_result = False
    open_count_result = 0

    def __init__(self, session):
        self.checked: list[int] = []
        self.counted: list[int] = []
        _FakeBookingRepo.instances.append(self)

    def has_open_for_session(self, session_id):
        self.checked.append(session_id)
        return type(self).has_open_result

    def count_open_for_session(self, session_id):
        self.counted.append(session_id)
        return type(self).open_count_result


class CreateSessionTestBase(unittest.TestCase):
    def setUp(self):
        _FakeOperationRepo.instances = []
        _FakeOperationRepo.get_result = None
        _FakeOperationRepo.get_for_update_result = None
        _FakeSessionRepo.instances = []
        _FakeSessionRepo.get_result = None
        _FakeSessionRepo.lock_result = None
        _FakeSessionRepo.existing_rows = []
        _FakeSessionRepo.set_status_occupied_count = 0
        _FakeCoachRepo.instances = []
        _FakeCoachRepo.lock_result = _coach()
        _FakeCourseRepo.instances = []
        _FakeCourseRepo.lock_result = _course()
        _FakeRoomRepo.instances = []
        _FakeRoomRepo.lock_result = _room()
        _FakeBookingRepo.instances = []
        _FakeBookingRepo.has_open_result = False
        _FakeBookingRepo.open_count_result = 0
        self.auth = _FakeAuth()
        patches = [
            patch.object(course_service_module, "OperationRepository", _FakeOperationRepo),
            patch.object(course_service_module, "SessionRepository", _FakeSessionRepo),
            patch.object(course_service_module, "CoachRepository", _FakeCoachRepo),
            patch.object(course_service_module, "CourseRepository", _FakeCourseRepo),
            patch.object(course_service_module, "RoomRepository", _FakeRoomRepo),
            patch.object(course_service_module, "BookingRepository", _FakeBookingRepo),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.service = CourseService(self.auth)  # type: ignore[arg-type]

    # 断言便捷方法
    def _no_repo_touched(self):
        self.assertEqual(_FakeOperationRepo.instances, [])
        self.assertEqual(_FakeSessionRepo.instances, [])
        self.assertEqual(_FakeCoachRepo.instances, [])
        self.assertEqual(_FakeCourseRepo.instances, [])
        self.assertEqual(_FakeRoomRepo.instances, [])


class CreateSessionValidationTest(CreateSessionTestBase):
    def test_create_session_rejects_non_admin(self):
        for actor in (MEMBER, COACH, RECEPTIONIST):
            with self.subTest(role=actor.role):
                with self.assertRaises(PermissionDenied):
                    self.service.create_session(Mock(), actor, _input(), RID)
        self._no_repo_touched()

    def test_create_session_rejects_invalid_ids_and_times(self):
        naive = datetime(2026, 12, 20, 10, 0, 0)
        cases = [
            _input(course_id=0),
            _input(course_id=-1),
            _input(course_id=True),
            _input(coach_id=-5),
            _input(room_id=0),
            _input(starts_at=naive),
            _input(ends_at=naive),
            _input(starts_at=ENDS, ends_at=STARTS),
            _input(starts_at=STARTS, ends_at=STARTS),
            "不是 SessionInput",
        ]
        for data in cases:
            with self.subTest(data=data):
                with self.assertRaises(InvalidInputError):
                    self.service.create_session(Mock(), ADMIN, data, RID)
        self._no_repo_touched()

    def test_create_session_rejects_duration_mismatch_by_one_second(self):
        data = _input(ends_at=STARTS + timedelta(minutes=60, seconds=1))
        with self.assertRaises(InvalidInputError):
            self.service.create_session(Mock(), ADMIN, data, RID)
        # 校验在进入锁定读之前完成：未触达任何仓储。
        self._no_repo_touched()

    def test_create_session_rejects_over_150_minutes(self):
        data = _input(ends_at=STARTS + timedelta(minutes=151))
        with self.assertRaises(InvalidInputError) as ctx:
            self.service.create_session(Mock(), ADMIN, data, RID)
        self.assertEqual(str(ctx.exception), "课时时长不能超过 150 分钟")
        self._no_repo_touched()

    def test_create_session_rejects_malformed_request_id(self):
        for bad in ("not-a-uuid", RID.upper(), ""):
            with self.subTest(request_id=bad):
                with self.assertRaises(InvalidInputError):
                    self.service.create_session(Mock(), ADMIN, _input(), bad)
        self._no_repo_touched()

    def test_create_session_allows_overnight_window(self):
        # 不限定营业时段：晚间 22:00–23:00 的窗口照常通过。
        data = _input(
            starts_at=STARTS.replace(hour=14, minute=0),
            ends_at=STARTS.replace(hour=14, minute=0) + timedelta(minutes=60),
        )
        view = self.service.create_session(Mock(), ADMIN, data, RID)
        self.assertEqual(view.id, 200)


class CreateSessionLockTest(CreateSessionTestBase):
    def test_create_session_missing_resource_raises_not_found(self):
        cases = [
            ("课程模板不存在", None, _coach(), _room()),
            ("教练不存在", _course(), None, _room()),
            ("场地不存在", _course(), _coach(), None),
        ]
        for message, course, coach, room in cases:
            with self.subTest(message=message):
                _FakeCourseRepo.lock_result = course
                _FakeCoachRepo.lock_result = coach
                _FakeRoomRepo.lock_result = room
                with self.assertRaises(NotFoundError) as ctx:
                    self.service.create_session(Mock(), ADMIN, _input(), RID)
                self.assertEqual(str(ctx.exception), message)

    def test_create_session_rejects_inactive_coach_room_course(self):
        cases = [
            ("课程模板已停用，不能排课", dict(course=False)),
            ("教练已停用，不能排课", dict(coach=False)),
            ("场地已停用，不能排课", dict(room=False)),
        ]
        for message, setting in cases:
            with self.subTest(target=list(setting)[0]):
                _FakeCourseRepo.lock_result = _course(
                    is_active=setting.get("course", True))
                _FakeCoachRepo.lock_result = _coach(is_active=setting.get("coach", True))
                _FakeRoomRepo.lock_result = _room(is_active=setting.get("room", True))
                with self.assertRaises(InvalidState) as ctx:
                    self.service.create_session(Mock(), ADMIN, _input(), RID)
                self.assertEqual(str(ctx.exception), message)
        # 停用拒绝后无任何写入。
        self.assertEqual(_FakeSessionRepo.instances[0].created_with, None)

    def test_create_session_rejects_start_in_past(self):
        base = datetime.now(timezone.utc)
        data = _input(starts_at=base - timedelta(hours=1), ends_at=base + timedelta(minutes=30))
        with self.assertRaises(InvalidState) as ctx:
            self.service.create_session(Mock(), ADMIN, data, RID)
        self.assertEqual(str(ctx.exception), "开始时刻已到，不能再排该课次")

    def test_create_session_uses_now_after_locks(self):
        """当前时刻在三条业务行锁全部取得之后生成一次（合同 12.4.4 时间基准）。"""
        events: list[str] = []

        class _RecordingDatetime(datetime):
            @classmethod
            def now(cls, tz=None):  # noqa: N802 - 与 datetime.now 同签名
                events.append("now")
                return datetime.now(tz)

        original_course_lock = _FakeCourseRepo.lock
        original_coach_lock = _FakeCoachRepo.lock
        original_room_lock = _FakeRoomRepo.lock

        def course_lock(self_repo, course_id):
            events.append("lock:course")
            return original_course_lock(self_repo, course_id)

        def coach_lock(self_repo, coach_id):
            events.append("lock:coach")
            return original_coach_lock(self_repo, coach_id)

        def room_lock(self_repo, room_id):
            events.append("lock:room")
            return original_room_lock(self_repo, room_id)

        with patch.object(_FakeCourseRepo, "lock", course_lock), \
                patch.object(_FakeCoachRepo, "lock", coach_lock), \
                patch.object(_FakeRoomRepo, "lock", room_lock), \
                patch.object(course_service_module, "datetime", _RecordingDatetime):
            self.service.create_session(Mock(), ADMIN, _input(), RID)

        self.assertEqual(events[:4], ["lock:course", "lock:coach", "lock:room", "now"])
        self.assertEqual(events.count("now"), 1)

    def test_create_session_rereads_duration_under_lock(self):
        """模板被并发修改时以锁内读到的时长为准：时间差不等于锁内时长即拒绝。"""
        _FakeCourseRepo.lock_result = _course(duration_minutes=90)
        with self.assertRaises(InvalidInputError) as ctx:
            self.service.create_session(Mock(), ADMIN, _input(), RID)
        self.assertEqual(str(ctx.exception), "起止时间差必须等于模板时长")
        self.assertEqual(_FakeSessionRepo.instances[0].created_with, None)

    def test_create_session_rejects_coach_overlap(self):
        _FakeSessionRepo.existing_rows = [dict(
            coach_id=20, room_id=99, status="scheduled",
            starts_at=STARTS, ends_at=ENDS,
        )]
        data = _input(room_id=6)  # 同一教练、不同场地：撞的是教练
        with self.assertRaises(ScheduleConflict) as ctx:
            self.service.create_session(Mock(), ADMIN, data, RID)
        self.assertEqual(str(ctx.exception), "教练或场地在该时段已有课次")
        self.assertEqual(_FakeSessionRepo.instances[0].created_with, None)

    def test_create_session_rejects_room_overlap(self):
        _FakeSessionRepo.existing_rows = [dict(
            coach_id=99, room_id=5, status="scheduled",
            starts_at=STARTS, ends_at=ENDS,
        )]
        data = _input(coach_id=21)  # 同一场地、不同教练：撞的是场地
        with self.assertRaises(ScheduleConflict):
            self.service.create_session(Mock(), ADMIN, data, RID)
        self.assertEqual(_FakeSessionRepo.instances[0].created_with, None)

    def test_create_session_allows_adjacent_windows(self):
        """相邻时段可排：既有 10:00–11:00，新窗口 11:00–12:00 不算重叠。"""
        _FakeSessionRepo.existing_rows = [dict(
            coach_id=20, room_id=5, status="scheduled",
            starts_at=STARTS, ends_at=ENDS,
        )]
        data = _input(starts_at=ENDS, ends_at=ENDS + timedelta(minutes=60))
        view = self.service.create_session(Mock(), ADMIN, data, RID)
        self.assertEqual(view.id, 200)
        self.assertIsNotNone(_FakeSessionRepo.instances[0].created_with)


class CreateSessionWriteTest(CreateSessionTestBase):
    def test_create_session_writes_snapshot_and_operation_record(self):
        _FakeCourseRepo.lock_result = _course(name="锁内模板名")
        data = _input()
        view = self.service.create_session(Mock(), ADMIN, data, RID)

        self.assertEqual(view.id, 200)
        created = _FakeSessionRepo.instances[0].created_with
        self.assertIsNotNone(created)
        # 快照取锁内读到的模板值，容量与状态由仓储写死 1 与 scheduled。
        self.assertIs(created[0], data)
        self.assertEqual(created[1], "锁内模板名")
        self.assertEqual(created[2], "private")

        operations = _FakeOperationRepo.instances[0]
        self.assertEqual(len(operations.created), 1)
        row = operations.created[0]
        self.assertEqual(row["request_id"], RID)
        self.assertEqual(row["actor_id"], 1)
        self.assertEqual(row["operation"], "create_session")
        self.assertEqual(row["payload_hash"], _expected_hash(data))
        self.assertEqual(row["result_id"], 200)

    def test_create_session_replay_returns_current_view(self):
        """预查命中同操作者同摘要：返回原课次的当前 View，不再锁资源也不重排。"""
        _FakeOperationRepo.get_result = _record()
        _FakeSessionRepo.get_result = _session_view(status="completed", available_count=0)
        view = self.service.create_session(Mock(), ADMIN, _input(), RID)
        self.assertEqual(view.status, "completed")
        self.assertEqual(view.available_count, 0)
        # 预查命中即回放：不再锁定模板、教练与场地，也不重排课次。
        self.assertEqual(_FakeCourseRepo.instances, [])
        self.assertEqual(_FakeCoachRepo.instances, [])
        self.assertEqual(_FakeRoomRepo.instances, [])
        self.assertEqual(_FakeSessionRepo.instances[0].created_with, None)
        self.assertEqual(_FakeOperationRepo.instances[0].created, [])

    def test_create_session_conflicting_payload_raises_conflict(self):
        cases = [
            _record(payload_hash="0" * 64),          # 摘要不同
            _record(actor_id=999),                    # 操作者不同
            _record(operation="book"),                # 操作名不同
        ]
        for record in cases:
            with self.subTest(operation=record.operation, actor_id=record.actor_id):
                _FakeOperationRepo.get_result = record
                with self.assertRaises(ConflictError) as ctx:
                    self.service.create_session(Mock(), ADMIN, _input(), RID)
                self.assertEqual(
                    str(ctx.exception), "该请求编号已用于其他内容，请使用新的请求编号")

    def test_create_session_locked_reread_hits_late_commit(self):
        """锁定读复核命中（预查未见的并发胜者）：回放结果，不再执行冲突检查。"""
        _FakeOperationRepo.get_result = None
        _FakeOperationRepo.get_for_update_result = _record()
        _FakeSessionRepo.get_result = _session_view()
        view = self.service.create_session(Mock(), ADMIN, _input(), RID)
        self.assertEqual(view.id, 100)
        session_repo = _FakeSessionRepo.instances[0]
        self.assertIsNone(session_repo.conflict_called_with)
        self.assertIsNone(session_repo.created_with)
        self.assertEqual(_FakeOperationRepo.instances[0].created, [])
        self.assertEqual(
            _FakeOperationRepo.instances[0].get_for_update_calls, [RID])


class GetSessionByRequestTest(CreateSessionTestBase):
    OWNER = Actor(account_id=7, role="member", member_id=10, coach_id=None)
    OTHER_ADMIN = Actor(account_id=9, role="admin", member_id=None, coach_id=None)

    def test_get_session_by_request_hides_other_actor_records(self):
        _FakeOperationRepo.get_result = _record(actor_id=7, result_id=100)
        _FakeSessionRepo.get_result = _session_view()
        # 原操作者本人与管理员得到当前 View。
        view = self.service.get_session_by_request(Mock(), self.OWNER, RID)
        self.assertEqual(view.id, 100)
        view = self.service.get_session_by_request(Mock(), self.OTHER_ADMIN, RID)
        self.assertEqual(view.id, 100)
        # 非原操作者的普通角色与不存在统一 NotFoundError，不泄露结果存在性。
        for actor in (MEMBER, COACH, RECEPTIONIST):
            with self.subTest(role=actor.role):
                with self.assertRaises(NotFoundError) as ctx:
                    self.service.get_session_by_request(Mock(), actor, RID)
                self.assertEqual(str(ctx.exception), "该请求编号没有对应的课次结果")

    def test_get_session_by_request_operation_mismatch(self):
        _FakeOperationRepo.get_result = _record(operation="book", result_id=100)
        _FakeSessionRepo.get_result = _session_view()
        with self.assertRaises(ConflictError) as ctx:
            self.service.get_session_by_request(Mock(), ADMIN, RID)
        self.assertEqual(str(ctx.exception), "该请求编号对应其他操作")
        # 取消课次的记录（由取消功能产生）也接受，返回当前 View。
        _FakeOperationRepo.get_result = _record(operation="cancel_session", result_id=100)
        view = self.service.get_session_by_request(Mock(), ADMIN, RID)
        self.assertEqual(view.id, 100)

    def test_get_session_by_request_missing_record(self):
        _FakeOperationRepo.get_result = None
        with self.assertRaises(NotFoundError):
            self.service.get_session_by_request(Mock(), ADMIN, RID)
        # 记录在但课次已被删除：NotFoundError。
        _FakeOperationRepo.get_result = _record()
        _FakeSessionRepo.get_result = None
        with self.assertRaises(NotFoundError) as ctx:
            self.service.get_session_by_request(Mock(), ADMIN, RID)
        self.assertEqual(str(ctx.exception), "原请求的课次不存在")

    def test_get_session_by_request_validates_request_id(self):
        with self.assertRaises(InvalidInputError):
            self.service.get_session_by_request(Mock(), ADMIN, "not-a-uuid")
        self.assertEqual(_FakeOperationRepo.instances, [])


class CompleteSessionTestBase(CreateSessionTestBase):
    OTHER_COACH = Actor(account_id=9, role="coach", member_id=None, coach_id=21)

    def setUp(self):
        super().setUp()
        _FakeSessionRepo.lock_result = _course_session()


class CompleteSessionTest(CompleteSessionTestBase):
    def test_complete_session_requires_coach_or_admin(self):
        """会员、前台与其他课的教练统一 NotFoundError，不泄露课次存在性。"""
        for actor in (MEMBER, RECEPTIONIST, self.OTHER_COACH):
            with self.subTest(role=actor.role):
                with self.assertRaises(NotFoundError) as ctx:
                    self.service.complete_session(Mock(), actor, 100)
                self.assertEqual(str(ctx.exception), "课次不存在")
        # 拒绝后不写状态，也未触达预约检查。
        self.assertEqual(_FakeSessionRepo.instances[0].status_updates, [])
        self.assertEqual(_FakeBookingRepo.instances, [])
        # 本课教练与管理员通过。
        result = self.service.complete_session(Mock(), COACH, 100)
        self.assertEqual(result.status, "completed")
        _FakeSessionRepo.instances = []
        result = self.service.complete_session(Mock(), ADMIN, 100)
        self.assertEqual(result.status, "completed")

    def test_complete_session_missing_session(self):
        _FakeSessionRepo.lock_result = None
        with self.assertRaises(NotFoundError) as ctx:
            self.service.complete_session(Mock(), ADMIN, 100)
        self.assertEqual(str(ctx.exception), "课次不存在")
        self.assertEqual(_FakeBookingRepo.instances, [])

    def test_complete_session_rejects_invalid_session_id(self):
        for bad in (0, -1, True, "1"):
            with self.subTest(session_id=bad):
                with self.assertRaises(InvalidInputError):
                    self.service.complete_session(Mock(), ADMIN, bad)
        self.assertEqual(_FakeSessionRepo.instances, [])

    def test_complete_session_idempotent_returns_current_view(self):
        """重复结束：返回视图的课次自身字段取锁定行与锁定当前读，不沿用 get 的过时快照。"""
        # get 故意返回等锁前的一致性读快照：状态过时、更新时间旧、占用数过时。
        _FakeSessionRepo.lock_result = _course_session(
            status="completed", updated_at=NOW + timedelta(hours=1))
        _FakeSessionRepo.get_result = _session_view(
            status="scheduled", occupied_count=1, updated_at=NOW)
        _FakeBookingRepo.open_count_result = 2
        result = self.service.complete_session(Mock(), ADMIN, 100)
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.updated_at, NOW + timedelta(hours=1))
        # 占用数断言用非零值：若替身与断言都用 0，区分不了「取计数方法的返回值」与「写死常量 0」。
        self.assertEqual(result.occupied_count, 2)
        self.assertEqual(result.available_count, 0)
        self.assertEqual(_FakeSessionRepo.instances[0].status_updates, [])
        self.assertEqual(_FakeBookingRepo.instances[0].counted, [100])
        self.assertEqual(_FakeBookingRepo.instances[0].checked, [])

    def test_complete_session_rejects_cancelled(self):
        _FakeSessionRepo.lock_result = _course_session(status="cancelled")
        with self.assertRaises(InvalidState) as ctx:
            self.service.complete_session(Mock(), ADMIN, 100)
        self.assertEqual(str(ctx.exception), "课次已取消，不能结束")
        self.assertEqual(_FakeSessionRepo.instances[0].status_updates, [])
        self.assertEqual(_FakeBookingRepo.instances, [])

    def test_complete_session_before_end_rejected(self):
        future = datetime.now(timezone.utc) + timedelta(hours=2)
        _FakeSessionRepo.lock_result = _course_session(
            starts_at=future - timedelta(minutes=60), ends_at=future)
        with self.assertRaises(InvalidState) as ctx:
            self.service.complete_session(Mock(), ADMIN, 100)
        self.assertEqual(str(ctx.exception), "课次尚未下课，不能结束")
        self.assertEqual(_FakeSessionRepo.instances[0].status_updates, [])
        self.assertEqual(_FakeBookingRepo.instances, [])

    def test_complete_session_with_open_booking_rejected(self):
        _FakeBookingRepo.has_open_result = True
        with self.assertRaises(InvalidState) as ctx:
            self.service.complete_session(Mock(), ADMIN, 100)
        self.assertEqual(
            str(ctx.exception), "仍有已预约或已签到的学员，结算后才能结束课次")
        self.assertEqual(_FakeSessionRepo.instances[0].status_updates, [])
        self.assertEqual(_FakeBookingRepo.instances[0].checked, [100])

    def test_complete_session_updates_status_only(self):
        """通过全部复核后仅 UPDATE status：占用数取锁内开放预约检查的结论，不沿用快照回读。"""
        _FakeSessionRepo.set_status_occupied_count = 1
        result = self.service.complete_session(Mock(), ADMIN, 100)
        self.assertEqual(result.id, 100)
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.occupied_count, 0)
        self.assertEqual(result.available_count, 0)
        self.assertEqual(_FakeSessionRepo.instances[0].status_updates, [(100, "completed")])
        self.assertEqual(_FakeBookingRepo.instances[0].checked, [100])
        self.assertEqual(_FakeBookingRepo.instances[0].counted, [])  # 不多查计数
        self.assertEqual(_FakeOperationRepo.instances, [])  # 不写操作记录

    def test_complete_session_idempotent_read_missing_maps_to_storage(self):
        _FakeSessionRepo.lock_result = _course_session(status="completed")
        _FakeSessionRepo.get_result = None
        with self.assertRaises(StorageError) as ctx:
            self.service.complete_session(Mock(), ADMIN, 100)
        self.assertEqual(str(ctx.exception), "读取课次失败")

    def test_complete_session_generates_now_after_lock(self):
        """当前时刻在课次行锁取得之后生成一次（合同 13.2.4 时间基准）。"""
        events: list[str] = []

        class _RecordingDatetime(datetime):
            @classmethod
            def now(cls, tz=None):  # noqa: N802 - 与 datetime.now 同签名
                events.append("now")
                return datetime.now(tz)

        original_lock = _FakeSessionRepo.lock

        def lock(self_repo, session_id):
            events.append("lock")
            return original_lock(self_repo, session_id)

        with patch.object(_FakeSessionRepo, "lock", lock), \
                patch.object(course_service_module, "datetime", _RecordingDatetime):
            self.service.complete_session(Mock(), ADMIN, 100)

        self.assertEqual(events, ["lock", "now"])
        self.assertEqual(events.count("now"), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
