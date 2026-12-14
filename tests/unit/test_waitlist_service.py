"""候补服务的单元测试：入队、退出、查询范围、系统转正与关闭、加锁次序。

行为用内存 SQLite 跑真实服务：表结构、FOR UPDATE 剥离监听器、种子辅助与固定
时钟沿用 test_booking_service.py 的夹具，候补服务的时钟换成同一个固定时钟，
真实锁行为由 MySQL 集成用例覆盖。加锁次序另用记录调用的仓储替身断言。
"""

from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.db.operation_repo import OperationRepository
from src.db.waitlist_repo import WaitlistRepository
from src.errors import (
    ConflictError,
    InsufficientLessonCredits,
    InvalidInputError,
    InvalidState,
    LessonPackageNotEligible,
    NotFoundError,
    PermissionDenied,
    ScheduleConflict,
    SessionNotFull,
    StorageError,
)
from src.models.contracts import PageRequest, WaitlistInput, WaitlistQuery, WaitlistView
from src.services import waitlist_service as waitlist_service_module
from src.services.waitlist_service import _waitlist_payload_hash
from tests.unit.test_booking_service import (
    ADMIN,
    COACH1,
    COACH2,
    DESK,
    MEMBER,
    MEMBER2,
    NO_PROFILE,
    NOW,
    RID,
    _add_booking,
    _add_operation,
    _add_package,
    _booking_payload_hash,
    _count,
    _insert,
    _row,
    booking_env,
)

# 课次 1 的开始时刻（UTC）；NOW 是它开始前一天的固定时钟。
SESSION_START = datetime(2026, 11, 8, 8, tzinfo=timezone.utc)
LEFT_AT = datetime(2026, 11, 6, 9, tzinfo=timezone.utc)

# 管理员给账号 11 更换关联档案后的身份：账号不变、仍是原操作者，关联的会员档案换成了 2。
MEMBER_RELINKED = replace(MEMBER, member_id=2)


@pytest.fixture
def waitlist_env(booking_env, monkeypatch):
    """在预约夹具上把候补服务的时钟换成同一个固定时钟，用例可拨动 now_value。"""
    monkeypatch.setattr(waitlist_service_module, "datetime", booking_env.clock)
    return booking_env


def _join_data(member_id=1, session_id=1, lesson_package_id=16) -> WaitlistInput:
    return WaitlistInput(
        member_id=member_id, session_id=session_id, lesson_package_id=lesson_package_id,
    )


def _waitlist_hash(member_id=1, session_id=1, package_id=16) -> str:
    return _waitlist_payload_hash(
        {"member_id": member_id, "session_id": session_id, "lesson_package_id": package_id},
    )


def _view(
    entry_id=1, member_id=1, session_id=1, package_id=16, status="waiting",
    booking_id=None, joined_at=NOW, closed_at=None, queue_position=None,
) -> WaitlistView:
    return WaitlistView(
        id=entry_id, member_id=member_id, session_id=session_id, lesson_package_id=package_id,
        status=status, booking_id=booking_id, joined_at=joined_at, closed_at=closed_at,
        queue_position=queue_position,
    )


def _fill_session(env):
    """课次 1（容量 1）被会员 2 的预约占满：候补只为满员课次存在。"""
    _add_package(env, 17, member_id=2, reserved=1)
    _add_booking(env, 1, member_id=2, session_id=1, package_id=17)


def _ensure_package(env, package_id, *, member_id):
    """候补行引用的课包尚无对应行时补一行，课包归属写候补的会员。"""
    with Session(env.engine) as session:
        found = session.execute(
            text("SELECT 1 FROM lesson_packages WHERE id = :package_id"), {"package_id": package_id},
        ).first()
    if found is None:
        _add_package(env, package_id, member_id=member_id)


def _add_entry(
    env, entry_id, member_id=1, session_id=1, package_id=16, status="waiting",
    booking_id=None, joined_at="2026-11-06 08:00:00", closed_at=None, with_package=True,
):
    """直接写入一行候补记录。

    默认同时补上它引用的课包行：退出入口会按候补行锁定课包，缺行按「课包
    不存在」拒绝，只有验证这条拒绝的用例传 with_package=False。
    """
    if with_package:
        _ensure_package(env, package_id, member_id=member_id)
    _insert(
        env,
        "INSERT INTO waitlist_entries (id, member_id, session_id, lesson_package_id, status,"
        " booking_id, joined_at, closed_at) VALUES (:id, :m, :s, :p, :st, :b, :j, :c)",
        id=entry_id, m=member_id, s=session_id, p=package_id, st=status,
        b=booking_id, j=joined_at, c=closed_at,
    )


def _stored_entry(env, entry_id) -> WaitlistView | None:
    """新会话回读候补行，核对本事务之外看到的最终状态。"""
    with Session(env.engine) as session:
        return WaitlistRepository(session).get(entry_id)


def _install_fake_repos(monkeypatch, results):
    """把候补服务模块里的仓储类换成记录调用的替身，返回记录到的调用列表。

    results 形如 {"MemberRepository": {"lock": member}}：键是仓储类名，值是
    「方法名 → 返回值」。替身构造时接收会话；方法被调用时把「类名.方法名」
    追加到调用列表并返回给定值，不执行 SQL。
    """
    calls: list[str] = []
    for class_name, methods in results.items():

        def __init__(self, session):
            self.session = session

        namespace = {"__init__": __init__}
        for method_name, result in methods.items():

            def method(self, *args, _entry=f"{class_name}.{method_name}", _result=result, **kwargs):
                calls.append(_entry)
                return _result

            namespace[method_name] = method
        monkeypatch.setattr(
            waitlist_service_module, class_name, type(class_name, (), namespace),
        )
    return calls


# ===== 入队 =====


class TestJoinWaitlist:
    def test_join_queues_member_without_reserving_lessons(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 16)
        with Session(waitlist_env.engine) as session, session.begin():
            view = waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)
        assert view.id is not None
        assert view.status == "waiting"
        assert view.queue_position == 1
        assert (view.booking_id, view.closed_at) == (None, None)
        assert view.joined_at == NOW
        row = _row(
            waitlist_env,
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 16",
        )
        assert (row["remaining_lessons"], row["reserved_lessons"]) == (5, 0)
        record = _row(
            waitlist_env,
            "SELECT request_id, actor_id, operation, payload_hash, result_id"
            " FROM operation_records",
        )
        assert record["request_id"] == RID
        assert record["actor_id"] == 11
        assert record["operation"] == "join_waitlist"
        assert record["payload_hash"] == _waitlist_hash()
        assert record["result_id"] == view.id

    def test_join_receptionist_can_queue_for_member(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 16)
        with Session(waitlist_env.engine) as session, session.begin():
            view = waitlist_env.waitlist.join_waitlist(session, DESK, _join_data(), RID)
        assert view.status == "waiting"
        record = _row(waitlist_env, "SELECT actor_id, operation FROM operation_records")
        assert (record["actor_id"], record["operation"]) == (15, "join_waitlist")

    def test_join_queue_position_follows_waiting_rows_ahead(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 16)
        _insert(
            waitlist_env,
            "INSERT INTO members (id, name, status) VALUES (4, '排在前面的会员', 'active')",
        )
        _add_entry(waitlist_env, 1, member_id=4, package_id=18)
        with Session(waitlist_env.engine) as session, session.begin():
            view = waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)
        assert view.queue_position == 2

    def test_join_rejects_when_session_has_vacancy(self, waitlist_env):
        _add_package(waitlist_env, 16)
        with pytest.raises(SessionNotFull, match="该课次尚有空位"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)
        assert _count(waitlist_env, "waitlist_entries") == 0
        assert _count(waitlist_env, "operation_records") == 0

    def test_session_not_full_is_an_invalid_state(self):
        # 钉住子类关系：现有按 InvalidState 捕获的调用方与 Web 层的 409 映射不用改。
        assert issubclass(SessionNotFull, InvalidState)

    def test_join_rejects_second_waiting_for_member_session(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 16)
        _add_entry(waitlist_env, 1)
        with pytest.raises(ConflictError, match="已有候补记录"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)
        assert _count(waitlist_env, "waitlist_entries") == 1

    def test_join_rejects_member_with_closed_history(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 16)
        _add_entry(waitlist_env, 1, status="closed", closed_at="2026-11-06 09:00:00")
        with pytest.raises(InvalidState, match="已被关闭，不能再次加入"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)
        assert _count(waitlist_env, "waitlist_entries") == 1

    def test_join_after_cancelled_creates_new_entry_behind_queue(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 16)
        _insert(
            waitlist_env,
            "INSERT INTO members (id, name, status) VALUES (4, '排在前面的会员', 'active')",
        )
        _add_entry(waitlist_env, 1, member_id=4, package_id=18)
        _add_entry(
            waitlist_env, 2, status="cancelled",
            joined_at="2026-11-05 08:00:00", closed_at="2026-11-05 09:00:00",
        )
        with Session(waitlist_env.engine) as session, session.begin():
            view = waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)
        # cancelled 记录不拦截入队，也不占队列位置：新记录是新的一行，排在 waiting 之后。
        assert view.id == 3
        assert view.status == "waiting"
        assert view.queue_position == 2
        assert _count(waitlist_env, "waitlist_entries") == 3

    def test_join_rejects_existing_booking_on_session(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 16)
        _add_booking(
            waitlist_env, 2, member_id=1, session_id=1, status="cancelled",
            closed_at="2026-11-06 12:00:00",
        )
        with pytest.raises(ConflictError, match="已有预约记录"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)

    def test_join_rejects_overlapping_booking(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 16)
        # 同一会员在同时段（课次 2）已有预约：与入队课次的时间窗口重叠。
        _add_booking(waitlist_env, 2, member_id=1, session_id=2)
        with pytest.raises(ScheduleConflict, match="已有其他预约"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)

    def test_join_rejects_void_package(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 13, status="void")
        with pytest.raises(LessonPackageNotEligible, match="课包已作废"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(
                    session, MEMBER, _join_data(lesson_package_id=13), RID,
                )

    def test_join_rejects_package_not_valid_on_session_date(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 14, valid_from="2026-11-09")
        with pytest.raises(LessonPackageNotEligible, match="上课日期不适用"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(
                    session, MEMBER, _join_data(lesson_package_id=14), RID,
                )

    def test_join_rejects_insufficient_available_lessons(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 11, remaining=1, reserved=1)
        with pytest.raises(InsufficientLessonCredits, match="可用课节不足"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(
                    session, MEMBER, _join_data(lesson_package_id=11), RID,
                )

    def test_join_rejects_archived_member(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 20, member_id=3)
        with pytest.raises(InvalidState, match="会员已归档，不能加入候补"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(
                    session, DESK, _join_data(member_id=3, lesson_package_id=20), RID,
                )

    def test_join_rejects_non_scheduled_session(self, waitlist_env):
        _add_package(waitlist_env, 16)
        with pytest.raises(InvalidState, match="课次不在可预约状态"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(
                    session, DESK, _join_data(session_id=5), RID,
                )

    def test_join_rejects_after_session_starts(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 16)
        waitlist_env.clock.now_value = SESSION_START
        with pytest.raises(InvalidState, match="已到开课时间，不能加入候补"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)

    def test_join_package_of_other_member_hidden(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 12, member_id=2)
        with pytest.raises(NotFoundError, match="私教课包不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(
                    session, MEMBER, _join_data(lesson_package_id=12), RID,
                )

    @pytest.mark.parametrize(
        "field, message",
        [("member_id", "会员档案不存在"), ("session_id", "课次不存在"),
         ("lesson_package_id", "私教课包不存在")],
    )
    def test_join_missing_resource(self, waitlist_env, field, message):
        data = _join_data(**{field: 99})
        with pytest.raises(NotFoundError, match=message):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, DESK, data, RID)


class TestJoinAuthorization:
    def test_join_rejects_coach_role(self, waitlist_env):
        with pytest.raises(PermissionDenied, match="教练不能代会员加入候补"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, COACH1, _join_data(), RID)

    def test_join_member_cannot_queue_for_other(self, waitlist_env):
        with pytest.raises(PermissionDenied, match="只能为本人加入候补"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(
                    session, MEMBER, _join_data(member_id=2), RID,
                )

    def test_join_member_without_profile_denied(self, waitlist_env):
        with pytest.raises(PermissionDenied, match="只能为本人加入候补"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, NO_PROFILE, _join_data(), RID)

    def test_join_rejects_non_waitlist_input(self, waitlist_env):
        with pytest.raises(InvalidInputError, match="候补资料格式不合法"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, DESK, "not-input", RID)

    @pytest.mark.parametrize("field", ["member_id", "session_id", "lesson_package_id"])
    def test_join_rejects_non_positive_ids(self, waitlist_env, field):
        data = _join_data()
        object.__setattr__(data, field, 0)
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, DESK, data, RID)


class TestJoinReplay:
    def _seed(self, env, *, actor_id=11, payload_hash=None, result_id=1):
        _add_entry(env, 1, status="cancelled", closed_at="2026-11-06 09:00:00")
        _add_operation(
            env, RID, actor_id=actor_id, operation="join_waitlist",
            payload_hash=payload_hash or _waitlist_hash(), result_id=result_id,
        )

    def test_replay_returns_current_view_without_new_rows(self, waitlist_env):
        self._seed(waitlist_env)
        with Session(waitlist_env.engine) as session:
            view = waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)
        assert view.id == 1
        assert view.status == "cancelled"
        assert (_count(waitlist_env, "waitlist_entries"),
                _count(waitlist_env, "operation_records")) == (1, 1)

    def test_replay_rejects_other_actor(self, waitlist_env):
        self._seed(waitlist_env, actor_id=15)
        with pytest.raises(ConflictError, match="该请求编号已用于其他内容"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)
        # 同一编号由原操作者重试时正常回放。
        with Session(waitlist_env.engine) as session:
            view = waitlist_env.waitlist.join_waitlist(session, DESK, _join_data(), RID)
        assert view.id == 1

    def test_replay_rejects_conflicting_payload(self, waitlist_env):
        self._seed(waitlist_env, payload_hash=_waitlist_hash(session_id=2))
        with pytest.raises(ConflictError, match="该请求编号已用于其他内容"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)

    def test_replay_rejects_other_operation(self, waitlist_env):
        _add_operation(
            waitlist_env, RID, actor_id=11, operation="book",
            payload_hash=_waitlist_hash(), result_id=1,
        )
        with pytest.raises(ConflictError, match="该请求编号已用于其他内容"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)

    def test_replay_raises_storage_error_when_entry_missing(self, waitlist_env):
        _add_operation(
            waitlist_env, RID, actor_id=11, operation="join_waitlist",
            payload_hash=_waitlist_hash(), result_id=99,
        )
        with pytest.raises(StorageError, match="原请求的候补记录不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)

    def test_replay_hides_result_from_relinked_owner(self, waitlist_env):
        # 账号被换绑到会员档案 2 后以同一编号重试：操作者、操作名与内容摘要（按换绑后的
        # 档案生成）都对得上，回放读到的候补行却属于原会员档案 1，按详情的可见范围不可见。
        self._seed(waitlist_env, payload_hash=_waitlist_hash(member_id=2))
        with pytest.raises(NotFoundError, match="候补记录不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.join_waitlist(
                    session, MEMBER_RELINKED, _join_data(member_id=2), RID,
                )
        assert (_count(waitlist_env, "waitlist_entries"),
                _count(waitlist_env, "operation_records")) == (1, 1)

    def test_late_recheck_replays_request_committed_while_waiting_for_locks(
        self, waitlist_env, monkeypatch,
    ):
        # 预查未命中、业务锁全部取得后的锁定复核命中：等锁期间并发提交的同编号
        # 请求在这里回放，不写第二行候补与操作记录。
        _fill_session(waitlist_env)
        _add_package(waitlist_env, 16)
        self._seed(waitlist_env)
        monkeypatch.setattr(
            OperationRepository, "get_by_request", lambda self, request_id: None,
        )
        with Session(waitlist_env.engine) as session, session.begin():
            view = waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)
        assert view.id == 1
        assert view.status == "cancelled"
        assert (_count(waitlist_env, "waitlist_entries"),
                _count(waitlist_env, "operation_records")) == (1, 1)


# ===== 退出 =====


class TestLeaveWaitlist:
    def test_leave_cancels_waiting_entry(self, waitlist_env):
        _add_entry(waitlist_env, 1)
        with Session(waitlist_env.engine) as session, session.begin():
            view = waitlist_env.waitlist.leave_waitlist(session, MEMBER, 1)
        assert view.status == "cancelled"
        assert view.closed_at == NOW
        assert (view.booking_id, view.queue_position) == (None, None)
        stored = _stored_entry(waitlist_env, 1)
        assert (stored.status, stored.booking_id, stored.closed_at) == ("cancelled", None, NOW)

    def test_leave_repeated_returns_cancelled_without_rewrite(self, waitlist_env):
        _add_entry(waitlist_env, 1, status="cancelled", closed_at="2026-11-06 09:00:00")
        with Session(waitlist_env.engine) as session, session.begin():
            view = waitlist_env.waitlist.leave_waitlist(session, MEMBER, 1)
        # 重复退出不改状态，也不把 closed_at 改成当前时钟。
        assert (view.status, view.closed_at) == ("cancelled", LEFT_AT)
        assert _stored_entry(waitlist_env, 1).closed_at == LEFT_AT

    def test_leave_closed_entry_returns_without_change(self, waitlist_env):
        _add_entry(waitlist_env, 1, status="closed", closed_at="2026-11-06 09:00:00")
        with Session(waitlist_env.engine) as session, session.begin():
            view = waitlist_env.waitlist.leave_waitlist(session, MEMBER, 1)
        assert (view.status, view.closed_at) == ("closed", LEFT_AT)
        assert _stored_entry(waitlist_env, 1).status == "closed"

    def test_leave_promoted_entry_rejected(self, waitlist_env):
        _add_entry(
            waitlist_env, 1, status="promoted", booking_id=5, closed_at="2026-11-06 09:00:00",
        )
        with pytest.raises(InvalidState, match="候补已转正为正式预约"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.leave_waitlist(session, MEMBER, 1)
        stored = _stored_entry(waitlist_env, 1)
        assert (stored.status, stored.booking_id) == ("promoted", 5)

    def test_leave_receptionist_can_leave_for_member(self, waitlist_env):
        _add_entry(waitlist_env, 1)
        with Session(waitlist_env.engine) as session, session.begin():
            view = waitlist_env.waitlist.leave_waitlist(session, DESK, 1)
        assert view.status == "cancelled"

    def test_leave_other_member_entry_hidden(self, waitlist_env):
        _add_entry(waitlist_env, 1)
        with pytest.raises(NotFoundError, match="候补记录不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.leave_waitlist(session, MEMBER2, 1)
        assert _stored_entry(waitlist_env, 1).status == "waiting"

    def test_leave_coach_role_hidden(self, waitlist_env):
        _add_entry(waitlist_env, 1)
        with pytest.raises(NotFoundError, match="候补记录不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.leave_waitlist(session, COACH1, 1)

    def test_leave_member_without_profile_hidden(self, waitlist_env):
        _add_entry(waitlist_env, 1)
        with pytest.raises(NotFoundError, match="候补记录不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.leave_waitlist(session, NO_PROFILE, 1)

    def test_leave_missing_entry(self, waitlist_env):
        with pytest.raises(NotFoundError, match="候补记录不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.leave_waitlist(session, MEMBER, 99)

    def test_leave_rejects_non_positive_id(self, waitlist_env):
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.leave_waitlist(session, MEMBER, 0)

    def test_leave_missing_session(self, waitlist_env):
        _add_entry(waitlist_env, 1, session_id=99)
        with pytest.raises(NotFoundError, match="课次不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.leave_waitlist(session, MEMBER, 1)

    def test_leave_missing_package_invalid_state(self, waitlist_env):
        _add_entry(waitlist_env, 1, package_id=99, with_package=False)
        with pytest.raises(InvalidState, match="候补关联的课包不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.leave_waitlist(session, MEMBER, 1)

    def test_leave_detects_entry_changed_since_preview(self, waitlist_env, monkeypatch):
        _add_package(waitlist_env, 16)
        _add_entry(waitlist_env, 1)
        original = WaitlistRepository.get

        def drifted_get(self, waitlist_id):
            # 预读与锁定读出的定位键不一致，说明记录在两步之间被外部改动。
            return replace(original(self, waitlist_id), member_id=99)

        monkeypatch.setattr(WaitlistRepository, "get", drifted_get)
        # 员工不受会员范围限制，能走到锁定读这一步；会员会先被可见性检查挡住。
        with pytest.raises(InvalidState, match="候补记录已变化"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.leave_waitlist(session, DESK, 1)
        assert _stored_entry(waitlist_env, 1).status == "waiting"


# ===== 查询 =====


class TestGetWaitlist:
    def test_get_visible_to_owner_and_staff(self, waitlist_env):
        _add_entry(waitlist_env, 1)
        for actor in (MEMBER, DESK, ADMIN):
            with Session(waitlist_env.engine) as session:
                view = waitlist_env.waitlist.get_waitlist(session, actor, 1)
            assert view.id == 1

    def test_get_hides_other_member_and_coach(self, waitlist_env):
        _add_entry(waitlist_env, 1)
        for actor in (MEMBER2, NO_PROFILE, COACH1):
            with pytest.raises(NotFoundError, match="候补记录不存在"):
                with Session(waitlist_env.engine) as session:
                    waitlist_env.waitlist.get_waitlist(session, actor, 1)

    def test_get_missing(self, waitlist_env):
        with pytest.raises(NotFoundError, match="候补记录不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.get_waitlist(session, DESK, 99)

    def test_get_rejects_non_positive_id(self, waitlist_env):
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.get_waitlist(session, DESK, 0)


class TestGetWaitlistByRequest:
    def test_verify_without_record(self, waitlist_env):
        with pytest.raises(NotFoundError, match="没有对应的候补结果"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.get_waitlist_by_request(session, MEMBER, RID)

    def test_verify_rejects_other_operation(self, waitlist_env):
        _add_operation(
            waitlist_env, RID, actor_id=11, operation="book",
            payload_hash=_waitlist_hash(), result_id=1,
        )
        with pytest.raises(ConflictError, match="该请求编号对应其他操作"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.get_waitlist_by_request(session, MEMBER, RID)

    def test_verify_other_actor_with_other_operation_is_not_found(self, waitlist_env):
        # 前台用这个编号做过预约：会员核实候补结果时先判原操作者，得到的结果
        # 与编号不存在相同，不会因为编号属于预约操作而变成冲突提示。
        _add_operation(
            waitlist_env, RID, actor_id=DESK.account_id, operation="book",
            payload_hash=_waitlist_hash(), result_id=1,
        )
        with pytest.raises(NotFoundError, match="没有对应的候补结果"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.get_waitlist_by_request(session, MEMBER, RID)

    def test_verify_returns_current_view_to_original_actor(self, waitlist_env):
        _add_entry(waitlist_env, 1, status="cancelled", closed_at="2026-11-06 09:00:00")
        _add_operation(
            waitlist_env, RID, actor_id=11, operation="join_waitlist",
            payload_hash=_waitlist_hash(), result_id=1,
        )
        with Session(waitlist_env.engine) as session:
            view = waitlist_env.waitlist.get_waitlist_by_request(session, MEMBER, RID)
        assert view.id == 1
        assert view.status == "cancelled"

    def test_verify_hides_result_from_relinked_owner(self, waitlist_env):
        # 账号被管理员换绑到会员档案 2 后仍是原操作者，原候补属于会员档案 1；
        # 按详情的可见范围已不可见，核实结果与编号不存在相同。
        _add_entry(waitlist_env, 1)
        _add_operation(
            waitlist_env, RID, actor_id=11, operation="join_waitlist",
            payload_hash=_waitlist_hash(), result_id=1,
        )
        with pytest.raises(NotFoundError, match="没有对应的候补结果"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.get_waitlist_by_request(session, MEMBER_RELINKED, RID)

    def test_verify_only_original_actor_sees_staff_queued_result(self, waitlist_env):
        # 前台代会员入队：只有原操作者能按编号核实，被代办的会员与另一名员工都查不到。
        _add_entry(waitlist_env, 1)
        _add_operation(
            waitlist_env, RID, actor_id=15, operation="join_waitlist",
            payload_hash=_waitlist_hash(), result_id=1,
        )
        for actor in (MEMBER, ADMIN):
            with pytest.raises(NotFoundError, match="没有对应的候补结果"):
                with Session(waitlist_env.engine) as session:
                    waitlist_env.waitlist.get_waitlist_by_request(session, actor, RID)
        with Session(waitlist_env.engine) as session:
            view = waitlist_env.waitlist.get_waitlist_by_request(session, DESK, RID)
        assert view.id == 1

    def test_verify_raises_storage_error_when_entry_missing(self, waitlist_env):
        _add_operation(
            waitlist_env, RID, actor_id=11, operation="join_waitlist",
            payload_hash=_waitlist_hash(), result_id=99,
        )
        with pytest.raises(StorageError, match="原请求的候补记录不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.get_waitlist_by_request(session, MEMBER, RID)

    def test_verify_rejects_malformed_request_id(self, waitlist_env):
        with pytest.raises(InvalidInputError):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.get_waitlist_by_request(session, MEMBER, "not-a-uuid")


class TestListWaitlist:
    def _seed(self, env):
        # 会员 1 在课次 1 有一条 cancelled 与一条 waiting（课包 16）；会员 2 在课次 1
        # 一条 waiting、在课次 2 一条 waiting（课包 19）。课次 1 的两条 waiting
        # 加入时刻相同，按编号分先后。
        _add_entry(
            env, 1, member_id=1, status="cancelled",
            joined_at="2026-11-05 08:00:00", closed_at="2026-11-05 09:00:00",
        )
        _add_entry(env, 2, member_id=2, session_id=1, package_id=19)
        _add_entry(env, 3, member_id=1, session_id=1)
        _add_entry(env, 4, member_id=2, session_id=2, package_id=19, joined_at="2026-11-06 07:00:00")

    def _list(self, env, actor, query):
        with Session(env.engine) as session:
            return env.waitlist.list_waitlist(session, actor, query)

    def test_list_member_scoped_to_self(self, waitlist_env):
        self._seed(waitlist_env)
        page = self._list(waitlist_env, MEMBER, WaitlistQuery())
        assert page.total == 2
        assert [item.id for item in page.items] == [1, 3]

    def test_list_member_filter_cannot_extend_scope(self, waitlist_env):
        self._seed(waitlist_env)
        page = self._list(waitlist_env, MEMBER, WaitlistQuery(member_id=2))
        assert (page.total, page.items) == (0, [])

    def test_list_staff_sees_all_ordered_by_join_time_then_id(self, waitlist_env):
        self._seed(waitlist_env)
        page = self._list(waitlist_env, DESK, WaitlistQuery())
        assert page.total == 4
        assert [item.id for item in page.items] == [1, 4, 2, 3]

    def test_list_staff_filters_by_member_session_and_status(self, waitlist_env):
        self._seed(waitlist_env)
        waiting = self._list(
            waitlist_env, DESK, WaitlistQuery(session_id=1, status="waiting"),
        )
        assert waiting.total == 2
        assert [item.id for item in waiting.items] == [2, 3]
        of_member = self._list(waitlist_env, ADMIN, WaitlistQuery(member_id=2))
        assert of_member.total == 2
        assert [item.id for item in of_member.items] == [4, 2]

    def test_list_paging_returns_requested_page(self, waitlist_env):
        self._seed(waitlist_env)
        page = self._list(
            waitlist_env, DESK, WaitlistQuery(paging=PageRequest(page=2, page_size=1)),
        )
        assert [item.id for item in page.items] == [4]
        assert (page.page, page.page_size, page.total) == (2, 1, 4)

    def test_list_rejects_coach_role(self, waitlist_env):
        with pytest.raises(PermissionDenied, match="教练请使用候补人数查询"):
            self._list(waitlist_env, COACH1, WaitlistQuery())

    def test_list_rejects_member_without_profile(self, waitlist_env):
        with pytest.raises(PermissionDenied, match="会员账号未关联档案"):
            self._list(waitlist_env, NO_PROFILE, WaitlistQuery())

    def test_list_rejects_non_query_input(self, waitlist_env):
        with pytest.raises(InvalidInputError, match="候补查询条件不合法"):
            self._list(waitlist_env, DESK, "not-query")

    def test_list_rejects_invalid_status(self, waitlist_env):
        with pytest.raises(InvalidInputError, match="候补状态不合法"):
            self._list(waitlist_env, DESK, WaitlistQuery(status="pending"))

    @pytest.mark.parametrize("field", ["member_id", "session_id"])
    def test_list_rejects_non_positive_ids(self, waitlist_env, field):
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            self._list(waitlist_env, DESK, WaitlistQuery(**{field: 0}))

    @pytest.mark.parametrize(
        "paging, message",
        [(PageRequest(page=0), "页码必须是不小于 1 的整数"),
         (PageRequest(page_size=101), "每页条数必须为 1 到 100")],
    )
    def test_list_rejects_invalid_paging(self, waitlist_env, paging, message):
        with pytest.raises(InvalidInputError, match=message):
            self._list(waitlist_env, DESK, WaitlistQuery(paging=paging))


class TestGetWaitlistSummary:
    def _seed(self, env):
        _add_entry(env, 1, member_id=1, session_id=1)
        _add_entry(env, 2, member_id=2, session_id=1, package_id=19)
        _add_entry(
            env, 3, member_id=1, session_id=1, status="cancelled",
            closed_at="2026-11-06 09:00:00",
        )
        _add_entry(env, 4, member_id=2, session_id=2, package_id=19)

    def test_summary_counts_waiting_for_own_coach_and_staff(self, waitlist_env):
        self._seed(waitlist_env)
        for actor in (COACH1, DESK, ADMIN):
            with Session(waitlist_env.engine) as session:
                summary = waitlist_env.waitlist.get_waitlist_summary(session, actor, 1)
            assert (summary.session_id, summary.waiting_count) == (1, 2)

    def test_summary_hides_other_coach_session(self, waitlist_env):
        self._seed(waitlist_env)
        with pytest.raises(NotFoundError, match="课次不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.get_waitlist_summary(session, COACH2, 1)

    def test_summary_member_uses_list_instead(self, waitlist_env):
        self._seed(waitlist_env)
        with pytest.raises(NotFoundError, match="课次不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.get_waitlist_summary(session, MEMBER, 1)

    def test_summary_missing_session(self, waitlist_env):
        with pytest.raises(NotFoundError, match="课次不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.get_waitlist_summary(session, DESK, 99)

    def test_summary_rejects_non_positive_session_id(self, waitlist_env):
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.get_waitlist_summary(session, DESK, 0)


# ===== 系统入口（用例层在持锁后调用，不接收 Actor） =====


class TestPromoteWaitlist:
    def test_promote_links_booking_and_closes_entry(self, waitlist_env):
        _add_entry(waitlist_env, 1)
        with Session(waitlist_env.engine) as session, session.begin():
            view = waitlist_env.waitlist.promote_waitlist(session, 1, booking_id=7, closed_at=NOW)
        assert (view.status, view.booking_id) == ("promoted", 7)
        assert view.closed_at == NOW
        assert view.queue_position is None
        stored = _stored_entry(waitlist_env, 1)
        assert (stored.status, stored.booking_id, stored.closed_at) == ("promoted", 7, NOW)

    def test_promote_rejects_non_waiting_entry(self, waitlist_env):
        _add_entry(waitlist_env, 1, status="cancelled", closed_at="2026-11-06 09:00:00")
        with pytest.raises(ConflictError, match="候补记录不在等待状态，不能递补"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.promote_waitlist(session, 1, booking_id=7, closed_at=NOW)

    def test_promote_missing_entry(self, waitlist_env):
        with pytest.raises(NotFoundError, match="候补记录不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.promote_waitlist(session, 99, booking_id=7, closed_at=NOW)

    @pytest.mark.parametrize("waitlist_id, booking_id", [(0, 7), (1, 0)])
    def test_promote_rejects_non_positive_ids(self, waitlist_env, waitlist_id, booking_id):
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.promote_waitlist(
                    session, waitlist_id, booking_id=booking_id, closed_at=NOW,
                )

    def test_promote_rejects_naive_closed_at(self, waitlist_env):
        with pytest.raises(InvalidInputError, match="时区"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.promote_waitlist(
                    session, 1, booking_id=7, closed_at=datetime(2026, 11, 7, 8),
                )


class TestCloseWaitlist:
    def test_close_marks_entry_closed(self, waitlist_env):
        _add_entry(waitlist_env, 1)
        with Session(waitlist_env.engine) as session, session.begin():
            view = waitlist_env.waitlist.close_waitlist(session, 1, closed_at=NOW)
        assert (view.status, view.booking_id) == ("closed", None)
        assert view.closed_at == NOW
        assert view.queue_position is None
        stored = _stored_entry(waitlist_env, 1)
        assert (stored.status, stored.booking_id, stored.closed_at) == ("closed", None, NOW)

    def test_close_rejects_non_waiting_entry(self, waitlist_env):
        _add_entry(waitlist_env, 1, status="promoted", booking_id=5, closed_at="2026-11-06 09:00:00")
        with pytest.raises(ConflictError, match="候补记录不在等待状态，不能关闭"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.close_waitlist(session, 1, closed_at=NOW)
        assert _stored_entry(waitlist_env, 1).status == "promoted"

    def test_close_missing_entry(self, waitlist_env):
        with pytest.raises(NotFoundError, match="候补记录不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.close_waitlist(session, 99, closed_at=NOW)

    def test_close_rejects_non_positive_id(self, waitlist_env):
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.close_waitlist(session, 0, closed_at=NOW)

    def test_close_rejects_naive_closed_at(self, waitlist_env):
        with pytest.raises(InvalidInputError, match="时区"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.close_waitlist(
                    session, 1, closed_at=datetime(2026, 11, 7, 8),
                )


class TestLockWaitlistEntry:
    def test_lock_returns_current_view(self, waitlist_env):
        _add_entry(waitlist_env, 1)
        with Session(waitlist_env.engine) as session:
            view = waitlist_env.waitlist.lock_waitlist_entry(session, 1)
        assert (view.id, view.status, view.queue_position) == (1, "waiting", 1)

    def test_lock_missing_entry(self, waitlist_env):
        with pytest.raises(NotFoundError, match="候补记录不存在"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.lock_waitlist_entry(session, 99)

    def test_lock_rejects_non_positive_id(self, waitlist_env):
        with pytest.raises(InvalidInputError, match="必须是有效的正整数"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.lock_waitlist_entry(session, 0)


class TestReconciliationSessionIds:
    def test_lists_sessions_with_vacancy_or_past_start(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_entry(waitlist_env, 1, member_id=1, session_id=1)
        _add_entry(waitlist_env, 2, member_id=2, session_id=2, package_id=19)
        _add_entry(waitlist_env, 3, member_id=1, session_id=4)
        with Session(waitlist_env.engine) as session:
            ids = waitlist_env.waitlist.list_reconciliation_session_ids(session, NOW)
        # 课次 2 有空位、课次 4 已到开始时刻，都带着 waiting；满员未开课的课次 1 不在结果里。
        assert ids == (2, 4)

    def test_full_session_becomes_candidate_once_started(self, waitlist_env):
        _fill_session(waitlist_env)
        _add_entry(waitlist_env, 1, member_id=1, session_id=1)
        # 时刻直接传给仓储，不取服务时钟：同一课次到了开始时刻就进入关闭候选。
        with Session(waitlist_env.engine) as session:
            ids = waitlist_env.waitlist.list_reconciliation_session_ids(session, SESSION_START)
        assert ids == (1,)

    def test_no_candidates_returns_empty(self, waitlist_env):
        with Session(waitlist_env.engine) as session:
            assert waitlist_env.waitlist.list_reconciliation_session_ids(session, NOW) == ()

    def test_rejects_naive_as_of(self, waitlist_env):
        with pytest.raises(InvalidInputError, match="时区"):
            with Session(waitlist_env.engine) as session:
                waitlist_env.waitlist.list_reconciliation_session_ids(
                    session, datetime(2026, 11, 7, 8),
                )


# ===== 加锁次序（会员、课次、课包、候补记录） =====


class TestLockOrder:
    def test_join_locks_member_session_package_then_waitlist_rows(self, waitlist_env, monkeypatch):
        member = SimpleNamespace(status="active")
        course_session = SimpleNamespace(
            status="scheduled", starts_at=SESSION_START,
            ends_at=SESSION_START.replace(hour=9), capacity=1,
        )
        package = SimpleNamespace(
            member_id=1, status="active", valid_from=date(2026, 1, 1), valid_until=None,
            remaining_lessons=5, reserved_lessons=0,
        )
        created = _view(7, queue_position=1)
        calls = _install_fake_repos(monkeypatch, {
            "OperationRepository": {
                "get_by_request": None, "get_by_request_for_update": None,
                "create": SimpleNamespace(id=1),
            },
            "MemberRepository": {"lock": member},
            "SessionRepository": {"lock": course_session},
            "LessonPackageRepository": {"lock": package},
            "BookingRepository": {
                "find_for_member_session": None, "count_occupied": 1, "has_member_conflict": False,
            },
            "WaitlistRepository": {
                "find_waiting_for_member_session": None,
                "has_closed_for_member_session": False,
                "create": created,
            },
        })
        with Session(waitlist_env.engine) as session:
            view = waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)
        assert view is created
        # 入队不锁候补行（行尚未写入）：候补记录的锁定读排在预约检查之后，
        # 请求编号的锁定复核排在全部业务判断之后，写入排在最后。
        assert calls == [
            "OperationRepository.get_by_request",
            "MemberRepository.lock",
            "SessionRepository.lock",
            "LessonPackageRepository.lock",
            "BookingRepository.find_for_member_session",
            "BookingRepository.count_occupied",
            "BookingRepository.has_member_conflict",
            "WaitlistRepository.find_waiting_for_member_session",
            "WaitlistRepository.has_closed_for_member_session",
            "OperationRepository.get_by_request_for_update",
            "WaitlistRepository.create",
            "OperationRepository.create",
        ]

    def test_join_replay_returns_before_taking_business_locks(self, waitlist_env, monkeypatch):
        record = SimpleNamespace(
            operation="join_waitlist", actor_id=11, payload_hash=_waitlist_hash(), result_id=1,
        )
        original = _view(1, status="cancelled", closed_at=LEFT_AT)
        calls = _install_fake_repos(monkeypatch, {
            "OperationRepository": {"get_by_request": record},
            "WaitlistRepository": {"get": original},
        })
        with Session(waitlist_env.engine) as session:
            view = waitlist_env.waitlist.join_waitlist(session, MEMBER, _join_data(), RID)
        assert view is original
        assert calls == ["OperationRepository.get_by_request", "WaitlistRepository.get"]

    def test_leave_locks_member_session_package_then_entry(self, waitlist_env, monkeypatch):
        waiting = _view(1, queue_position=1)
        calls = _install_fake_repos(monkeypatch, {
            "MemberRepository": {"lock": SimpleNamespace(status="active")},
            "SessionRepository": {"lock": SimpleNamespace(status="scheduled")},
            "LessonPackageRepository": {"lock": SimpleNamespace(status="active")},
            "WaitlistRepository": {
                "get": waiting, "lock": waiting,
                "set_state": replace(waiting, status="cancelled", closed_at=NOW),
            },
        })
        with Session(waitlist_env.engine) as session:
            view = waitlist_env.waitlist.leave_waitlist(session, MEMBER, 1)
        assert view.status == "cancelled"
        assert calls == [
            "WaitlistRepository.get",
            "MemberRepository.lock",
            "SessionRepository.lock",
            "LessonPackageRepository.lock",
            "WaitlistRepository.lock",
            "WaitlistRepository.set_state",
        ]

    def test_leave_terminal_entry_writes_nothing(self, waitlist_env, monkeypatch):
        closed = _view(1, status="closed", closed_at=LEFT_AT)
        calls = _install_fake_repos(monkeypatch, {
            "MemberRepository": {"lock": SimpleNamespace(status="active")},
            "SessionRepository": {"lock": SimpleNamespace(status="scheduled")},
            "LessonPackageRepository": {"lock": SimpleNamespace(status="active")},
            "WaitlistRepository": {"get": closed, "lock": closed},
        })
        with Session(waitlist_env.engine) as session:
            view = waitlist_env.waitlist.leave_waitlist(session, MEMBER, 1)
        assert view is closed
        assert calls == [
            "WaitlistRepository.get",
            "MemberRepository.lock",
            "SessionRepository.lock",
            "LessonPackageRepository.lock",
            "WaitlistRepository.lock",
        ]


def test_waitlist_payload_hash_matches_contract_canonical_json():
    # 合同 12.7.1：载荷字段顺序为 member_id、session_id、lesson_package_id，不含请求编号；
    # 紧凑分隔符，对 UTF-8 字节取 SHA-256 小写十六进制，与预约请求的摘要同构。
    expected = hashlib.sha256(
        b'{"member_id":1,"session_id":2,"lesson_package_id":3}',
    ).hexdigest()
    assert _waitlist_hash(1, 2, 3) == expected
    assert _waitlist_hash(1, 2, 3) == _booking_payload_hash(
        {"member_id": 1, "session_id": 2, "lesson_package_id": 3},
    )
