"""NOTIFY-01/02/03/04：在 MySQL 结构验证通知范围、已读幂等、业务事务回滚与会员行锁串行化。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from src.config import LogConfig
from src.db.connection import transaction
from src.db.member_repo import MemberRepository
from src.errors import AuthenticationError, ConflictError, NotFoundError, PermissionDenied, StorageError
from src.logic.notification_logic import NotificationLogic
from src.models.contracts import Actor, NotificationQuery, PageRequest
from src.services.auth_service import AuthService
from src.services.notification_service import NotificationService


MEMBER = Actor(account_id=2, role="member", member_id=10, coach_id=None)
OTHER_MEMBER = Actor(account_id=5, role="member", member_id=11, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=20)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
# 跳过身份复核的替身：用于单独观察服务自身的会员行锁。
STUB_AUTH = SimpleNamespace(verify_actor=lambda session, actor: actor)
# 门店时区：候补通知正文的开始时刻按它展示。
ZONE = "Asia/Shanghai"
CLOSE_SESSION = text("UPDATE course_sessions SET status = 'cancelled' WHERE id = 30")


def stored(value):
    """把带时区的时刻转成 MySQL DATETIME 列使用的无时区 UTC 值。"""
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _seed(engine):
    """写入两个会员、一个教练、三类员工账号和明天的私教课次；返回种子时刻（UTC，带时区）。"""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    params = {
        "now": stored(now), "start": stored(now + timedelta(days=1)),
        "end": stored(now + timedelta(days=1, hours=1)),
    }
    statements = [
        "INSERT INTO accounts (id,username,password_hash,role) VALUES "
        "(1,'notify_reception','test-unused','receptionist'),(2,'notify_member','test-unused','member'),"
        "(3,'notify_coach','test-unused','coach'),(4,'notify_admin','test-unused','admin'),"
        "(5,'notify_other','test-unused','member')",
        "INSERT INTO members (id,name) VALUES (10,'Notify member'),(11,'Other member')",
        "INSERT INTO coaches (id,name) VALUES (20,'Notify coach')",
        "INSERT INTO member_account_links (account_id,member_id,linked_at,linked_by) VALUES (2,10,:now,1),(5,11,:now,1)",
        "INSERT INTO coach_account_links (account_id,coach_id,linked_at,linked_by) VALUES (3,20,:now,1)",
        "INSERT INTO courses (id,name,duration_minutes) VALUES (1,'Private session',60)",
        "INSERT INTO rooms (id,name) VALUES (1,'Test room')",
        "INSERT INTO course_sessions (id,course_id,coach_id,room_id,course_name,kind,starts_at,ends_at,capacity) "
        "VALUES (30,1,20,1,'Private session','private',:start,:end,1)",
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement), params)
    return now


def _service(auth=None):
    return NotificationService(
        AuthService(log_config=LogConfig()) if auth is None else auth, timezone_name=ZONE,
    )


def _logic(engine, auth=None):
    return NotificationLogic(lambda: Session(engine), _service(auth))


def _create(engine, member_id, kind, created_at):
    """在已提交的事务内生成一条通知。"""
    with Session(engine) as session, transaction(session):
        return _service().create_waitlist_notification(session, member_id, 30, kind, created_at)


def _rows(engine, member_id):
    """用独立连接读取库内通知行，按编号升序。"""
    with engine.connect() as connection:
        return connection.execute(text(
            "SELECT id, session_id, kind, title, body, created_at, read_at FROM notifications "
            "WHERE member_id = :member_id ORDER BY id"
        ), {"member_id": member_id}).mappings().all()


def _session_status(engine):
    with engine.connect() as connection:
        return connection.execute(text("SELECT status FROM course_sessions WHERE id = 30")).scalar_one()


def _mysql_code(exc):
    """沿异常链找出 MySQL 锁等待超时等错误码；找不到返回 None。"""
    while exc is not None:
        if isinstance(exc, OperationalError):
            return exc.orig.args[0]
        exc = exc.__cause__
    return None


def _impatient(engine):
    """返回 1 秒锁等待超时的会话工厂，模拟等不到锁就放弃的并发事务。"""
    def factory():
        session = Session(engine)
        session.execute(text("SET SESSION innodb_lock_wait_timeout=1"))
        return session
    return factory


def test_list_is_scoped_to_member_and_unread_total_matches_rows(initialized_mysql_database):
    engine = initialized_mysql_database
    now = _seed(engine)
    # 创建时刻取过去的不同秒数：排序确定，并且早于之后写入的已读时刻（CHECK read_at >= created_at）。
    base = now - timedelta(seconds=10)
    service = _service()
    with Session(engine) as session, transaction(session):
        oldest = service.create_waitlist_notification(session, 10, 30, "waitlist_promoted", base)
        middle = service.create_waitlist_notification(session, 10, 30, "waitlist_closed", base + timedelta(seconds=1))
        newest = service.create_waitlist_notification(session, 10, 30, "waitlist_promoted", base + timedelta(seconds=2))
        foreign = service.create_waitlist_notification(session, 11, 30, "waitlist_closed", base + timedelta(seconds=3))
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE notifications SET read_at = :read_at WHERE id = :id"),
            {"read_at": stored(base + timedelta(seconds=5)), "id": newest.id},
        )
    logic = _logic(engine)

    assert oldest.session_id == 30 and oldest.read_at is None and oldest.created_at == base
    assert oldest.title == "候补递补成功：Private session"
    local_start = (now + timedelta(days=1)).astimezone(ZoneInfo(ZONE))
    assert oldest.body == (
        f"您候补的课次「Private session」（课次编号 30，开始时刻 "
        f"{local_start:%Y-%m-%d %H:%M}）已递补成功，系统已为您创建正式预约。"
    )
    assert middle.title == "候补已关闭：Private session"

    page = logic.list_notifications(MEMBER, NotificationQuery())
    assert (page.total, page.page, page.page_size) == (3, 1, 20)
    assert [item.id for item in page.items] == [newest.id, middle.id, oldest.id]
    assert [item.read_at for item in page.items] == [base + timedelta(seconds=5), None, None]
    unread = logic.list_notifications(MEMBER, NotificationQuery(unread_only=True))
    assert (unread.total, [item.id for item in unread.items]) == (2, [middle.id, oldest.id])
    second = logic.list_notifications(MEMBER, NotificationQuery(paging=PageRequest(page=2, page_size=2)))
    assert (second.total, second.page, [item.id for item in second.items]) == (3, 2, [oldest.id])
    other = logic.list_notifications(OTHER_MEMBER, NotificationQuery(unread_only=True))
    assert (other.total, [item.id for item in other.items]) == (1, [foreign.id])


def test_staff_cannot_read_or_mark_notifications(initialized_mysql_database):
    engine = initialized_mysql_database
    now = _seed(engine)
    created = _create(engine, 10, "waitlist_promoted", now)
    logic = _logic(engine)

    for actor in (COACH, ADMIN, RECEPTIONIST):
        with pytest.raises(PermissionDenied):
            logic.list_notifications(actor, NotificationQuery())
        with pytest.raises(PermissionDenied):
            logic.mark_read(actor, created.id)
        with pytest.raises(PermissionDenied):
            logic.mark_all_read(actor)

    assert [row["read_at"] for row in _rows(engine, 10)] == [None]


def test_forged_or_disabled_identity_is_rejected_before_touching_notifications(initialized_mysql_database):
    engine = initialized_mysql_database
    now = _seed(engine)
    _create(engine, 10, "waitlist_promoted", now)
    logic = _logic(engine)
    forged = [
        Actor(account_id=2, role="member", member_id=11, coach_id=None),
        Actor(account_id=1, role="admin", member_id=None, coach_id=None),
    ]

    for actor in forged:
        with pytest.raises(AuthenticationError):
            logic.list_notifications(actor, NotificationQuery())
        with pytest.raises(AuthenticationError):
            logic.mark_all_read(actor)

    with engine.begin() as connection:
        connection.execute(text("UPDATE accounts SET is_active = FALSE WHERE id = 2"))
    with pytest.raises(AuthenticationError, match="当前登录身份已失效"):
        logic.list_notifications(MEMBER, NotificationQuery())
    with pytest.raises(AuthenticationError, match="当前登录身份已失效"):
        logic.mark_read(MEMBER, 1)
    with pytest.raises(AuthenticationError, match="当前登录身份已失效"):
        logic.mark_all_read(MEMBER)
    assert [row["read_at"] for row in _rows(engine, 10)] == [None]


def test_mark_read_is_idempotent_and_never_crosses_member_scope(initialized_mysql_database, monkeypatch):
    engine = initialized_mysql_database
    now = _seed(engine)
    created = now - timedelta(seconds=10)
    own = _create(engine, 10, "waitlist_promoted", created)
    foreign = _create(engine, 11, "waitlist_closed", created)
    logic = _logic(engine)
    # 用真实 Session 走完 Logic → Service → Repo，收集用例层发出的成功日志，
    # 核对仓储写入时的 session.info 标记能跨提交保留、提交后被用例层读取并清除。
    logged = Mock()
    monkeypatch.setattr("src.logic.notification_logic.log_event", logged)

    first = logic.mark_read(MEMBER, own.id)
    assert first.created_at == created and first.read_at >= first.created_at
    stored = _rows(engine, 10)[0]["read_at"]
    assert stored == first.read_at.replace(tzinfo=None)

    assert logic.mark_read(MEMBER, own.id) == first
    assert logged.call_args.kwargs == {"operation": "notification.read", "outcome": "success", "actor_id": 2, "result_id": own.id}
    assert logged.call_count == 1
    assert _rows(engine, 10)[0]["read_at"] == stored
    with pytest.raises(NotFoundError):
        logic.mark_read(MEMBER, foreign.id)
    with pytest.raises(NotFoundError):
        logic.mark_read(MEMBER, 9999)
    with pytest.raises(NotFoundError):
        logic.mark_read(OTHER_MEMBER, own.id)
    assert logged.call_count == 1
    assert _rows(engine, 11)[0]["read_at"] is None
    assert _rows(engine, 10)[0]["read_at"] == stored
    assert logic.list_notifications(MEMBER, NotificationQuery(unread_only=True)).total == 0
    assert logic.list_notifications(OTHER_MEMBER, NotificationQuery(unread_only=True)).total == 1


def test_mark_all_read_updates_only_own_unread_rows_with_one_time(initialized_mysql_database):
    engine = initialized_mysql_database
    now = _seed(engine)
    base = now - timedelta(seconds=10)
    first = _create(engine, 10, "waitlist_promoted", base)
    second = _create(engine, 10, "waitlist_closed", base + timedelta(seconds=1))
    already = _create(engine, 10, "waitlist_promoted", base + timedelta(seconds=2))
    _create(engine, 11, "waitlist_closed", base + timedelta(seconds=3))
    sentinel = stored(base + timedelta(seconds=5))
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE notifications SET read_at = :read_at WHERE id = :id"), {"read_at": sentinel, "id": already.id},
        )
    logic = _logic(engine)

    result = logic.mark_all_read(MEMBER)

    assert (result.member_id, result.updated_count) == (10, 2)
    written = result.read_at.replace(tzinfo=None)
    expected = {first.id: written, second.id: written, already.id: sentinel}
    assert {row["id"]: row["read_at"] for row in _rows(engine, 10)} == expected
    assert [row["read_at"] for row in _rows(engine, 11)] == [None]
    assert logic.mark_all_read(MEMBER).updated_count == 0
    assert {row["id"]: row["read_at"] for row in _rows(engine, 10)} == expected
    assert logic.mark_all_read(OTHER_MEMBER).updated_count == 1
    assert logic.list_notifications(OTHER_MEMBER, NotificationQuery(unread_only=True)).total == 0


def test_read_time_never_precedes_created_at_on_clock_skew(initialized_mysql_database):
    """写入方机器时钟超前时通知的创建时刻可能晚于读取方的当前时刻；已读时刻改取创建时刻，CHECK 约束不拒绝。"""
    engine = initialized_mysql_database
    now = _seed(engine)
    ahead = now + timedelta(hours=1)
    future = _create(engine, 10, "waitlist_promoted", ahead)
    normal = _create(engine, 10, "waitlist_closed", now - timedelta(seconds=10))
    future_other = _create(engine, 11, "waitlist_closed", ahead)
    logic = _logic(engine)

    assert logic.mark_read(MEMBER, future.id).read_at == ahead

    result = logic.mark_all_read(MEMBER)
    assert (result.updated_count, now <= result.read_at <= ahead) == (1, True)
    assert {row["id"]: row["read_at"] for row in _rows(engine, 10)} == {
        future.id: stored(ahead), normal.id: result.read_at.replace(tzinfo=None),
    }
    assert logic.mark_read(OTHER_MEMBER, future_other.id).read_at == ahead
    assert logic.list_notifications(OTHER_MEMBER, NotificationQuery(unread_only=True)).total == 0


def test_waitlist_notification_commits_or_rolls_back_with_the_business_write(initialized_mysql_database):
    engine = initialized_mysql_database
    now = _seed(engine)
    service = _service()

    with Session(engine) as session:
        with pytest.raises(ConflictError):
            with transaction(session):
                session.execute(CLOSE_SESSION)
                service.create_waitlist_notification(session, 10, 30, "waitlist_closed", now)
                raise ConflictError("模拟候补关闭之后的业务校验失败")
    assert _session_status(engine) == "scheduled" and _rows(engine, 10) == []

    with Session(engine) as session, transaction(session):
        session.execute(CLOSE_SESSION)
        view = service.create_waitlist_notification(session, 10, 30, "waitlist_closed", now)
        assert _rows(engine, 10) == [] and _session_status(engine) == "scheduled"
    assert _session_status(engine) == "cancelled"
    rows = _rows(engine, 10)
    assert len(rows) == 1
    assert (rows[0]["id"], rows[0]["session_id"], rows[0]["kind"]) == (view.id, 30, "waitlist_closed")
    assert (rows[0]["title"], rows[0]["body"]) == ("候补已关闭：Private session", view.body)
    assert (rows[0]["created_at"], rows[0]["read_at"]) == (stored(now), None)


def test_long_course_name_is_cut_to_column_width(initialized_mysql_database):
    engine = initialized_mysql_database
    now = _seed(engine)
    with engine.begin() as connection:
        connection.execute(text("UPDATE course_sessions SET course_name = :name WHERE id = 30"), {"name": "课" * 100})
    service = _service()
    with Session(engine) as session, transaction(session):
        promoted = service.create_waitlist_notification(session, 10, 30, "waitlist_promoted", now)
        closed = service.create_waitlist_notification(session, 10, 30, "waitlist_closed", now)

    assert len(promoted.title) == 100 and len(closed.title) == 100
    assert len(promoted.body) < 500 and len(closed.body) < 500
    with engine.connect() as connection:
        lengths = connection.execute(text(
            "SELECT CHAR_LENGTH(title), CHAR_LENGTH(body) FROM notifications ORDER BY id"
        )).all()
    assert lengths == [(100, len(promoted.body)), (100, len(closed.body))]


@pytest.mark.parametrize("real_auth", [True, False], ids=["verified_actor", "explicit_member_lock"])
def test_mark_all_read_waits_for_the_member_lock(initialized_mysql_database, real_auth):
    engine = initialized_mysql_database
    now = _seed(engine)
    base = now - timedelta(seconds=10)
    for offset in range(3):
        _create(engine, 10, "waitlist_promoted", base + timedelta(seconds=offset))
    service = _service() if real_auth else _service(STUB_AUTH)

    with Session(engine) as holder:
        with transaction(holder):
            # 另一个事务（例如修改档案）持有会员行锁尚未提交。
            assert MemberRepository(holder).lock(10).id == 10
            with pytest.raises(StorageError) as caught:
                NotificationLogic(_impatient(engine), service).mark_all_read(MEMBER)
        assert _mysql_code(caught.value) == 1205
        assert [row["read_at"] for row in _rows(engine, 10)] == [None] * 3

    logic = _logic(engine, STUB_AUTH if not real_auth else None)
    assert logic.mark_all_read(MEMBER).updated_count == 3
    assert logic.mark_all_read(MEMBER).updated_count == 0
    assert logic.list_notifications(MEMBER, NotificationQuery(unread_only=True)).total == 0


def test_mark_read_and_mark_all_read_serialize_on_the_member_lock(initialized_mysql_database):
    engine = initialized_mysql_database
    now = _seed(engine)
    base = now - timedelta(seconds=10)
    ids = [_create(engine, 10, "waitlist_promoted", base + timedelta(seconds=offset)).id for offset in range(3)]
    service = _service(STUB_AUTH)

    with Session(engine) as first:
        with transaction(first):
            # 事务 A 先标记一条已读但尚未提交，会员行锁随之持有。
            first_view = service.mark_read(first, MEMBER, ids[0])
            # 事务 B 的全部已读被会员锁挡住，超时后没有写入任何行。
            with pytest.raises(StorageError) as caught:
                NotificationLogic(_impatient(engine), service).mark_all_read(MEMBER)
            assert _mysql_code(caught.value) == 1205
        assert [row["read_at"] is None for row in _rows(engine, 10)] == [False, True, True]

    logic = _logic(engine, STUB_AUTH)
    result = logic.mark_all_read(MEMBER)
    assert result.updated_count == 2 and result.read_at >= first_view.read_at
    rows = _rows(engine, 10)
    assert rows[0]["read_at"] == first_view.read_at.replace(tzinfo=None)
    assert {rows[1]["read_at"], rows[2]["read_at"]} == {result.read_at.replace(tzinfo=None)}
    assert logic.mark_all_read(MEMBER).updated_count == 0
    assert logic.mark_read(MEMBER, ids[0]).read_at == first_view.read_at
    assert logic.list_notifications(MEMBER, NotificationQuery(unread_only=True)).total == 0


def test_database_constraints_guard_notification_rows(initialized_mysql_database):
    engine = initialized_mysql_database
    now = _seed(engine)
    view = _create(engine, 10, "waitlist_promoted", now)

    with pytest.raises(SQLAlchemyError) as caught:
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE notifications SET read_at = :read_at WHERE id = :id"),
                {"read_at": stored(now - timedelta(seconds=1)), "id": view.id},
            )
    assert caught.value.orig.args[0] == 3819
    assert _rows(engine, 10)[0]["read_at"] is None

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM course_sessions WHERE id = 30"))
    rows = _rows(engine, 10)
    assert len(rows) == 1 and (rows[0]["id"], rows[0]["session_id"]) == (view.id, None)
