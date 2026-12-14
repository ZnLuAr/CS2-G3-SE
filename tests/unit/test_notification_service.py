"""通知范围、已读幂等、候补通知生成与锁序；SQLite 验证查询语义，行锁由 MySQL 集成验证。"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, create_engine, select
from sqlalchemy.dialects import mysql
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import TextClause

from src.db.notification_repo import NOTIFICATION_READ_KEY, NotificationRepository
from src.errors import InvalidInputError, NotFoundError, PermissionDenied, StorageError
from src.logic.notification_logic import NotificationLogic
from src.models.contracts import Actor, NotificationQuery, PageRequest
from src.services.notification_service import NotificationService


NOW = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)
STARTS_AT = NOW + timedelta(days=1)
ZONE = "Asia/Shanghai"
# 门店时区下的开始时刻：种子写入的是 UTC，正文按门店时区展示。
LOCAL_STARTS_AT = STARTS_AT.astimezone(ZoneInfo(ZONE))
MEMBER = Actor(account_id=1, role="member", member_id=10, coach_id=None)
OTHER_MEMBER = Actor(account_id=2, role="member", member_id=11, coach_id=None)
LONE_MEMBER = Actor(account_id=6, role="member", member_id=12, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=20)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
RECEPTIONIST = Actor(account_id=5, role="receptionist", member_id=None, coach_id=None)
STAFF = (COACH, ADMIN, RECEPTIONIST)


def stored(value):
    return value.astimezone(timezone.utc).replace(tzinfo=None)


@pytest.fixture
def db():
    metadata = MetaData()
    members = Table("members", metadata,
        Column("id", Integer, primary_key=True), Column("name", String), Column("phone", String),
        Column("status", String), Column("archived_at", DateTime),
        Column("created_at", DateTime), Column("updated_at", DateTime),
    )
    sessions = Table("course_sessions", metadata,
        Column("id", Integer, primary_key=True), Column("course_id", Integer),
        Column("coach_id", Integer), Column("room_id", Integer), Column("course_name", String),
        Column("kind", String), Column("starts_at", DateTime), Column("ends_at", DateTime),
        Column("capacity", Integer), Column("status", String),
        Column("created_at", DateTime), Column("updated_at", DateTime),
    )
    notifications = Table("notifications", metadata,
        Column("id", Integer, primary_key=True), Column("member_id", Integer),
        Column("session_id", Integer), Column("kind", String), Column("title", String),
        Column("body", String), Column("created_at", DateTime), Column("read_at", DateTime),
    )
    engine = create_engine("sqlite://")
    metadata.create_all(engine)
    with Session(engine) as session:
        session.execute(members.insert(), [{
            "id": member_id, "name": "Member", "phone": None, "status": "active", "archived_at": None,
            "created_at": stored(NOW), "updated_at": stored(NOW),
        } for member_id in (10, 11, 12)])
        for session_id, name in ((30, "私教体验"), (31, "课" * 100)):
            session.execute(sessions.insert(), {
                "id": session_id, "course_id": 1, "coach_id": 20, "room_id": 1, "course_name": name,
                "kind": "private", "starts_at": stored(STARTS_AT), "ends_at": stored(STARTS_AT + timedelta(hours=1)),
                "capacity": 1, "status": "scheduled", "created_at": stored(NOW), "updated_at": stored(NOW),
            })
        session.commit()
        yield SimpleNamespace(
            engine=engine, session=session, members=members, sessions=sessions, notifications=notifications,
        )
    engine.dispose()


@pytest.fixture
def service(monkeypatch):
    class ClockMeta(type):
        def __instancecheck__(cls, value):
            return isinstance(value, datetime)

    class Clock(datetime, metaclass=ClockMeta):
        @classmethod
        def now(cls, tz=None):
            return NOW if tz is not None else stored(NOW)

    monkeypatch.setattr("src.services.notification_service.datetime", Clock)
    auth = SimpleNamespace(verify_actor=lambda session, actor: actor)
    return NotificationService(auth, timezone_name=ZONE)


def add(db, *, member_id=10, created_at=NOW, session_id=30, kind="waitlist_promoted", read_at=None):
    view = NotificationRepository(db.session).create(
        member_id, session_id, kind, f"标题 {kind}", "正文", created_at,
    )
    if read_at is not None:
        db.session.execute(
            db.notifications.update().where(db.notifications.c.id == view.id).values(read_at=stored(read_at)),
        )
    return NotificationRepository(db.session).get(view.id, member_id)


def read_at_values(db):
    """返回库内已读时刻（统一为 UTC 带时区），用于核对哪些行被改写。"""
    rows = db.session.execute(select(db.notifications.c.id, db.notifications.c.read_at)).all()
    return {row_id: None if value is None else value.replace(tzinfo=timezone.utc) for row_id, value in rows}


def test_create_waitlist_notification_generates_fixed_text_within_column_limits(db, service):
    promoted = service.create_waitlist_notification(db.session, 10, 30, "waitlist_promoted", NOW)
    closed = service.create_waitlist_notification(
        db.session, 10, 31, "waitlist_closed", NOW.astimezone(timezone(timedelta(hours=8))),
    )
    assert (promoted.member_id, promoted.session_id, promoted.kind, promoted.read_at) == (10, 30, "waitlist_promoted", None)
    assert promoted.created_at == NOW
    assert promoted.title == "候补递补成功：私教体验"
    assert promoted.body == (
        f"您候补的课次「私教体验」（课次编号 30，开始时刻 {LOCAL_STARTS_AT:%Y-%m-%d %H:%M}）已递补成功，系统已为您创建正式预约。"
    )
    assert closed.title == "候补已关闭：" + "课" * 94
    assert closed.body.startswith(
        f"您候补的课次「{'课' * 100}」（课次编号 31，开始时刻 {LOCAL_STARTS_AT:%Y-%m-%d %H:%M}）已关闭候补"
    )
    assert len(closed.title) <= 100 and len(closed.body) <= 500
    row = db.session.execute(select(db.notifications).where(db.notifications.c.id == closed.id)).mappings().one()
    assert row["created_at"] == stored(NOW) and row["read_at"] is None and row["session_id"] == 31
    assert db.session.in_transaction()
    db.session.rollback()
    assert db.session.scalar(select(db.notifications.c.id)) is None


@pytest.mark.parametrize("zone_name, starts_at, expected", [
    # UTC 傍晚在门店时区已是次日。
    ("Asia/Shanghai", datetime(2026, 12, 1, 18, 30, tzinfo=timezone.utc), "2026-12-02 02:30"),
    # UTC 凌晨在门店时区仍是前一天。
    ("America/Los_Angeles", datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc), "2026-11-30 18:00"),
    # 同一门店时区夏冬偏移不同：按 zoneinfo 换算，而不是固定偏移。
    ("Europe/Berlin", datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc), "2026-07-01 14:00"),
    ("Europe/Berlin", datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc), "2026-12-01 13:00"),
])
def test_waitlist_body_renders_start_time_in_store_timezone(db, zone_name, starts_at, expected):
    """正文开始时刻按门店时区展示到分钟、不带 UTC 后缀；跨日期边界与夏令时都按 zoneinfo 换算。"""
    db.session.execute(
        db.sessions.update().where(db.sessions.c.id == 30).values(starts_at=stored(starts_at)),
    )
    db.session.commit()
    service = NotificationService(SimpleNamespace(verify_actor=lambda session, actor: actor), timezone_name=zone_name)
    view = service.create_waitlist_notification(db.session, 10, 30, "waitlist_promoted", NOW)
    assert view.body == (
        f"您候补的课次「私教体验」（课次编号 30，开始时刻 {expected}）已递补成功，系统已为您创建正式预约。"
    )
    assert view.title == "候补递补成功：私教体验" and view.created_at == NOW


def test_invalid_store_timezone_fails_when_service_is_assembled():
    """时区名无效在装配阶段就失败，而不是等到第一条候补通知。"""
    with pytest.raises(ZoneInfoNotFoundError):
        NotificationService(SimpleNamespace(verify_actor=lambda session, actor: actor), timezone_name="Mars/Olympus")


@pytest.mark.parametrize("member_id,session_id,kind,created_at", [
    (0, 30, "waitlist_promoted", NOW), (True, 30, "waitlist_promoted", NOW),
    (10, -1, "waitlist_promoted", NOW), (10, 30, "promoted", NOW), (10, 30, None, NOW),
    (10, 30, b"waitlist_promoted", NOW), (10, 30, "waitlist_promoted", NOW.replace(tzinfo=None)),
    (10, 30, "waitlist_promoted", datetime(999, 12, 31, tzinfo=timezone.utc)),
    (10, 30, "waitlist_promoted", "2026-11-30 08:00"),
])
def test_create_rejects_invalid_input_before_locking_or_inserting(db, service, member_id, session_id, kind, created_at):
    with pytest.raises(InvalidInputError):
        service.create_waitlist_notification(db.session, member_id, session_id, kind, created_at)
    assert db.session.scalar(select(db.notifications.c.id)) is None


@pytest.mark.parametrize("member_id,session_id,message", [
    (99, 30, "会员档案不存在"), (10, 99, "课次不存在"), (99, 99, "会员档案不存在"),
])
def test_create_requires_existing_member_then_session(db, service, member_id, session_id, message):
    with pytest.raises(NotFoundError, match=message):
        service.create_waitlist_notification(db.session, member_id, session_id, "waitlist_promoted", NOW)
    assert db.session.scalar(select(db.notifications.c.id)) is None


def test_list_is_scoped_to_member_with_stable_order_and_shared_total(db, service):
    first = add(db)
    second = add(db)
    latest = add(db, created_at=NOW + timedelta(seconds=1), read_at=NOW + timedelta(minutes=1))
    other = add(db, member_id=11)
    page = service.list_notifications(db.session, MEMBER, NotificationQuery())
    assert (page.total, page.page, page.page_size) == (3, 1, 20)
    assert [item.id for item in page.items] == [latest.id, second.id, first.id]
    assert page.items[0].read_at == NOW + timedelta(minutes=1) and page.items[1].read_at is None
    page = service.list_notifications(db.session, MEMBER, NotificationQuery(unread_only=True))
    assert (page.total, [item.id for item in page.items]) == (2, [second.id, first.id])
    page = service.list_notifications(
        db.session, MEMBER, NotificationQuery(paging=PageRequest(page=2, page_size=2)),
    )
    assert (page.total, [item.id for item in page.items], page.page) == (3, [first.id], 2)
    page = service.list_notifications(db.session, MEMBER, NotificationQuery(paging=PageRequest(page=9, page_size=2)))
    assert (page.total, page.items) == (3, [])
    page = service.list_notifications(db.session, OTHER_MEMBER, NotificationQuery())
    assert (page.total, [item.id for item in page.items]) == (1, [other.id])
    page = service.list_notifications(db.session, LONE_MEMBER, NotificationQuery(paging=PageRequest(page=3, page_size=5)))
    assert (page.items, page.total, page.page, page.page_size) == ([], 0, 3, 5)


@pytest.mark.parametrize("role_actor", STAFF)
def test_non_members_cannot_list_or_mark_notifications(db, service, role_actor):
    own = add(db)
    with pytest.raises(PermissionDenied):
        service.list_notifications(db.session, role_actor, NotificationQuery())
    with pytest.raises(PermissionDenied):
        service.mark_read(db.session, role_actor, own.id)
    with pytest.raises(PermissionDenied):
        service.mark_all_read(db.session, role_actor)
    assert read_at_values(db) == {own.id: None}
    with pytest.raises(PermissionDenied):
        service.list_notifications(
            db.session, Actor(account_id=1, role="member", member_id=None, coach_id=None), NotificationQuery(),
        )


def test_role_check_does_not_rely_on_member_id_being_none(service):
    """员工身份即使带着会员编号也拒绝：角色判断不能被“会员编号为空”替代。"""
    coach_with_member = Actor(account_id=3, role="coach", member_id=10, coach_id=None)
    service._auth = SimpleNamespace(verify_actor=Mock(return_value=coach_with_member))
    session = Mock()
    with pytest.raises(PermissionDenied):
        service.list_notifications(session, MEMBER, NotificationQuery())
    with pytest.raises(PermissionDenied):
        service.mark_read(session, MEMBER, 7)
    with pytest.raises(PermissionDenied):
        service.mark_all_read(session, MEMBER)
    session.execute.assert_not_called()


@pytest.mark.parametrize("query", [
    None, NotificationQuery(unread_only=1), NotificationQuery(unread_only=None), NotificationQuery(paging=None),
    NotificationQuery(paging=PageRequest(page=True)), NotificationQuery(paging=PageRequest(page_size=0)),
    NotificationQuery(paging=PageRequest(page_size=101)), NotificationQuery(paging=PageRequest(page=0)),
    NotificationQuery(paging=PageRequest(page=10**100, page_size=100)),
])
def test_invalid_query_is_rejected_before_database_access(service, query):
    # 生产环境访问数据库的是 verify_actor（账号锁、关联读、会员锁），所以断言它未被调用。
    session = Mock()
    verify = Mock(return_value=MEMBER)
    service._auth = SimpleNamespace(verify_actor=verify)
    with pytest.raises(InvalidInputError):
        service.list_notifications(session, MEMBER, query)
    verify.assert_not_called()
    session.execute.assert_not_called()


def test_mark_read_sets_time_once_and_repeats_identically(db, service):
    own = add(db)
    other = add(db, member_id=11)
    earlier = NOW - timedelta(days=1)
    first = service.mark_read(db.session, MEMBER, own.id)
    assert first.read_at == NOW and first.created_at == NOW
    assert db.session.info.pop(NOTIFICATION_READ_KEY) is True
    assert read_at_values(db) == {own.id: NOW, other.id: None}
    # 把库内已读时刻改成另一个值，证明重复标记返回当前记录而不再次写入当前时刻，也不留下写入标记。
    db.session.execute(
        db.notifications.update().where(db.notifications.c.id == own.id).values(read_at=stored(earlier)),
    )
    repeated = service.mark_read(db.session, MEMBER, own.id)
    assert repeated == replace(first, read_at=earlier)
    assert NOTIFICATION_READ_KEY not in db.session.info
    assert read_at_values(db) == {own.id: earlier, other.id: None}
    assert service.list_notifications(db.session, MEMBER, NotificationQuery(unread_only=True)).total == 0
    with pytest.raises(NotFoundError):
        service.mark_read(db.session, MEMBER, other.id)
    with pytest.raises(NotFoundError):
        service.mark_read(db.session, MEMBER, 999)
    assert read_at_values(db) == {own.id: earlier, other.id: None}


@pytest.mark.parametrize("notification_id", [0, -1, True, 2**63, "7", None])
def test_mark_read_rejects_invalid_id_before_database_access(service, notification_id):
    session = Mock()
    verify = Mock(return_value=MEMBER)
    service._auth = SimpleNamespace(verify_actor=verify)
    with pytest.raises(InvalidInputError):
        service.mark_read(session, MEMBER, notification_id)
    verify.assert_not_called()
    session.execute.assert_not_called()


def test_mark_all_read_updates_only_own_unread_with_one_time_and_reports_zero_on_repeat(db, service):
    earlier = NOW - timedelta(hours=1)
    first = add(db)
    second = add(db)
    already = add(db, read_at=earlier)
    other = add(db, member_id=11)
    result = service.mark_all_read(db.session, MEMBER)
    assert (result.member_id, result.updated_count, result.read_at) == (10, 2, NOW)
    assert read_at_values(db) == {first.id: NOW, second.id: NOW, already.id: earlier, other.id: None}
    assert service.mark_all_read(db.session, MEMBER).updated_count == 0
    assert service.mark_all_read(db.session, LONE_MEMBER).updated_count == 0
    assert service.mark_all_read(db.session, OTHER_MEMBER).updated_count == 1
    assert read_at_values(db) == {first.id: NOW, second.id: NOW, already.id: earlier, other.id: NOW}


def test_mark_read_never_stores_read_at_before_created_at(db, service):
    """写入方机器时钟超前时，读取方的当前时刻可能早于创建时刻；此时已读时刻取创建时刻，而不是让 CHECK 约束拒绝。"""
    ahead = NOW + timedelta(hours=1)
    future = add(db, created_at=ahead)
    normal = add(db)

    assert service.mark_read(db.session, MEMBER, future.id).read_at == ahead
    assert service.mark_read(db.session, MEMBER, normal.id).read_at == NOW
    assert read_at_values(db) == {future.id: ahead, normal.id: NOW}


def test_mark_all_read_keeps_rows_created_in_the_future_readable(db, service):
    """一条创建时刻在未来的通知不能让整批全部已读失败：该行取创建时刻，其余行取当前时刻。"""
    ahead = NOW + timedelta(hours=1)
    future = add(db, created_at=ahead)
    first = add(db)
    second = add(db, created_at=NOW - timedelta(seconds=1))

    result = service.mark_all_read(db.session, MEMBER)

    assert (result.updated_count, result.read_at) == (3, NOW)
    assert read_at_values(db) == {future.id: ahead, first.id: NOW, second.id: NOW}


def test_scope_comes_from_verified_actor_not_the_passed_one(db, service):
    own = add(db)
    add(db, member_id=11)
    verify = Mock(side_effect=lambda session, actor: MEMBER if actor == RECEPTIONIST else actor)
    service._auth = SimpleNamespace(verify_actor=verify)
    page = service.list_notifications(db.session, RECEPTIONIST, NotificationQuery())
    assert page.total == 1 and page.items[0].id == own.id
    assert service.mark_read(db.session, RECEPTIONIST, own.id).read_at == NOW
    assert service.mark_all_read(db.session, RECEPTIONIST).updated_count == 0
    with pytest.raises(PermissionDenied):
        service.mark_read(db.session, COACH, own.id)
    assert verify.call_count == 4


def _record_statements(monkeypatch, db):
    """记录会话执行的 MySQL 方言语句；Core 查询渲染字面参数，text() 语句保留占位名。"""
    statements = []
    original = db.session.execute

    def record(statement, *args, **kwargs):
        if isinstance(statement, TextClause):
            sql = str(statement)
        else:
            sql = str(statement.compile(dialect=mysql.dialect(), compile_kwargs={"literal_binds": True}))
        statements.append(" ".join(sql.split()))
        return original(statement, *args, **kwargs)

    monkeypatch.setattr(db.session, "execute", record)
    return statements


def test_mark_read_locks_member_then_target_notification_row(db, service, monkeypatch):
    own = add(db)
    statements = _record_statements(monkeypatch, db)
    service.mark_read(db.session, MEMBER, own.id)
    assert len(statements) == 3
    assert statements[0] == (
        "SELECT members.id, members.name, members.phone, members.status, members.archived_at, "
        "members.created_at, members.updated_at FROM members WHERE members.id = 10 FOR UPDATE"
    )
    assert statements[1] == (
        "SELECT notifications.id, notifications.member_id, notifications.session_id, notifications.kind, "
        "notifications.title, notifications.body, notifications.created_at, notifications.read_at "
        "FROM notifications WHERE notifications.id = 1 AND notifications.member_id = 10 FOR UPDATE"
    )
    assert statements[2] == (
        "UPDATE notifications SET read_at = :read_at WHERE id = :notification_id "
        "AND member_id = :member_id AND read_at IS NULL"
    )
    # 已读记录只锁定，不再发出更新。
    statements.clear()
    service.mark_read(db.session, MEMBER, own.id)
    assert len(statements) == 2 and statements[0].endswith("FROM members WHERE members.id = 10 FOR UPDATE")


def test_mark_all_read_locks_member_then_unread_rows_in_id_order(db, service, monkeypatch):
    add(db)
    add(db)
    add(db, read_at=NOW)
    statements = _record_statements(monkeypatch, db)
    service.mark_all_read(db.session, MEMBER)
    assert len(statements) == 3
    assert statements[0].endswith("FROM members WHERE members.id = 10 FOR UPDATE")
    assert statements[1] == (
        "SELECT notifications.id FROM notifications WHERE notifications.member_id = 10 "
        "AND notifications.read_at IS NULL ORDER BY notifications.id FOR UPDATE"
    )
    assert statements[2] == (
        "UPDATE notifications SET read_at = CASE WHEN created_at > :read_at THEN created_at ELSE :read_at END "
        "WHERE member_id = :member_id AND read_at IS NULL"
    )


def test_create_locks_member_then_session_before_insert(db, service, monkeypatch):
    statements = _record_statements(monkeypatch, db)
    service.create_waitlist_notification(db.session, 10, 30, "waitlist_promoted", NOW)
    assert len(statements) == 3
    assert statements[0].endswith("FROM members WHERE members.id = 10 FOR UPDATE")
    assert statements[1] == "SELECT course_sessions.* FROM course_sessions WHERE course_sessions.id = 30 FOR UPDATE"
    assert statements[2].startswith("INSERT INTO notifications (member_id, session_id, kind, title, body, created_at, read_at)")


def test_repository_get_and_locking_read_are_scoped(db):
    own = add(db)
    repository = NotificationRepository(db.session)
    assert repository.get(own.id, 10) == own
    assert repository.get(own.id, 11) is None
    assert repository.get(999, 10) is None
    # 仓储只执行 SQL：范围外的锁定读返回 None，由服务转换为 NotFoundError。
    assert repository.mark_read(own.id, 11, NOW) is None
    assert repository.mark_read(999, 10, NOW) is None
    assert read_at_values(db) == {own.id: None}
    assert repository.mark_all_read(11, NOW) == 0


def test_logic_commits_mark_read_and_rolls_back_on_rejection(db, service):
    own = add(db)
    db.session.commit()
    logic = NotificationLogic(lambda: Session(db.engine), service)
    view = logic.mark_read(MEMBER, own.id)
    assert view.read_at == NOW
    with Session(db.engine) as check:
        assert NotificationRepository(check).get(own.id, 10).read_at == NOW
    with pytest.raises(NotFoundError):
        logic.mark_read(MEMBER, 999)
    with pytest.raises(PermissionDenied):
        logic.mark_all_read(COACH)
    with Session(db.engine) as check:
        assert NotificationRepository(check).list(10, NotificationQuery(unread_only=True)).total == 0
        assert check.scalar(select(db.notifications.c.read_at).where(db.notifications.c.id == own.id)) == stored(NOW)


def test_logic_maps_storage_failures_to_safe_messages(db):
    service = SimpleNamespace(
        list_notifications=Mock(side_effect=SQLAlchemyError("private SQL data")),
        mark_read=Mock(side_effect=SQLAlchemyError("private SQL data")),
        mark_all_read=Mock(side_effect=SQLAlchemyError("private SQL data")),
    )
    logic = NotificationLogic(lambda: Session(db.engine), service)
    for call, message in [
        (lambda: logic.list_notifications(MEMBER, NotificationQuery()), "查询通知失败"),
        (lambda: logic.mark_read(MEMBER, 1), "标记通知已读失败"),
        (lambda: logic.mark_all_read(MEMBER), "标记全部通知已读失败"),
    ]:
        with pytest.raises(StorageError) as caught:
            call()
        assert str(caught.value) == message
