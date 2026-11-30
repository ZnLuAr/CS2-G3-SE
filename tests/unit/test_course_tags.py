"""TAG-01/02/03：标签校验、管理员权限、课程锁、冲突幂等与用例层事务；SQLite 验证查询语义。"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy import (
    Boolean, Column, DateTime, Integer, MetaData, String, Table, UniqueConstraint, create_engine, select,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from src.db.recommendation_repo import RecommendationRepository
from src.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDenied, StorageError
from src.logic.recommendation_logic import RecommendationLogic
from src.models.contracts import Actor, CourseTagInput, CourseTagView, PageRequest
from src.services.recommendation_service import RecommendationService
from src.services.recommendation_snapshot import RecommendationSnapshotStore


NOW = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)
PAST = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
ADMIN = Actor(account_id=1, role="admin", member_id=None, coach_id=None)
RECEPTIONIST = Actor(account_id=2, role="receptionist", member_id=None, coach_id=None)
MEMBER = Actor(account_id=3, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=4, role="coach", member_id=None, coach_id=20)
OTHER_ADMIN = Actor(account_id=5, role="admin", member_id=None, coach_id=None)


def stored(value):
    return value.astimezone(timezone.utc).replace(tzinfo=None)


class RecordingSession:
    """包装真实会话，按顺序记录执行的语句，用于核对加锁与写入的先后。"""

    def __init__(self, session):
        self._session = session
        self.statements = []

    def execute(self, statement, *args, **kwargs):
        self.statements.append(statement)
        return self._session.execute(statement, *args, **kwargs)


class MysqlDuplicateSession:
    """包装 SQLite 会话：唯一键冲突改写为 MySQL 驱动层的 1062 错误码，其余调用原样转交。"""

    def __init__(self, session):
        self._session = session

    def execute(self, statement, *args, **kwargs):
        try:
            return self._session.execute(statement, *args, **kwargs)
        except IntegrityError as exc:
            if isinstance(exc.orig, sqlite3.IntegrityError):
                raise IntegrityError(exc.statement, exc.params, Exception(1062, "Duplicate entry")) from exc
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return self._session.__exit__(*exc_info)

    def __getattr__(self, name):
        return getattr(self._session, name)


@pytest.fixture
def db(monkeypatch):
    class ClockMeta(type):
        def __instancecheck__(cls, value):
            return isinstance(value, datetime)

    class Clock(datetime, metaclass=ClockMeta):
        @classmethod
        def now(cls, tz=None):
            return NOW if tz is not None else stored(NOW)

    monkeypatch.setattr("src.db.recommendation_repo.datetime", Clock)
    metadata = MetaData()
    courses = Table("courses", metadata,
        Column("id", Integer, primary_key=True), Column("name", String), Column("description", String),
        Column("kind", String), Column("duration_minutes", Integer), Column("is_active", Boolean),
        Column("created_at", DateTime), Column("updated_at", DateTime),
    )
    tags = Table("course_tags", metadata,
        Column("id", Integer, primary_key=True), Column("course_id", Integer),
        Column("tag", String), Column("created_at", DateTime),
        UniqueConstraint("course_id", "tag"),
    )
    engine = create_engine("sqlite://")
    metadata.create_all(engine)
    with Session(engine) as session:
        session.execute(courses.insert(), [
            {"id": 1, "name": "Yoga", "description": None, "kind": "private", "duration_minutes": 60,
             "is_active": True, "created_at": stored(PAST), "updated_at": stored(PAST)},
            {"id": 2, "name": "HIIT", "description": "High intensity", "kind": "private", "duration_minutes": 45,
             "is_active": False, "created_at": stored(PAST), "updated_at": stored(PAST)},
        ])
        session.commit()
        yield SimpleNamespace(engine=engine, session=session, courses=courses, tags=tags)
    engine.dispose()


@pytest.fixture
def auth():
    verify = Mock(side_effect=lambda session, actor: actor)
    return SimpleNamespace(verify_actor=verify)


def service_for(auth):
    return RecommendationService(auth, RecommendationSnapshotStore())


def tag_rows(db):
    with Session(db.engine) as session:
        return session.execute(
            select(db.tags.c.course_id, db.tags.c.tag, db.tags.c.created_at).order_by(db.tags.c.id)
        ).all()


def listed(db, service, actor, course_id, paging=PageRequest()):
    with Session(db.engine) as session:
        return service.list_course_tags(session, actor, course_id, paging)


# ---- TAG-02 添加 ----

@pytest.mark.parametrize("actor", [MEMBER, RECEPTIONIST, COACH])
def test_only_admin_can_add_or_remove_tags(db, auth, actor):
    service = service_for(auth)
    with pytest.raises(PermissionDenied):
        service.add_course_tag(db.session, actor, CourseTagInput(course_id=1, tag="yoga"))
    with pytest.raises(PermissionDenied):
        service.remove_course_tag(db.session, actor, 1, "yoga")
    assert tag_rows(db) == []
    auth.verify_actor.assert_called_with(db.session, actor)


def test_add_uses_verified_actor_not_passed_one(db, auth):
    auth.verify_actor = Mock(side_effect=lambda session, actor: MEMBER)
    with pytest.raises(PermissionDenied):
        service_for(auth).add_course_tag(db.session, ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    assert tag_rows(db) == []


@pytest.mark.parametrize("data", [
    CourseTagInput(course_id=0, tag="yoga"), CourseTagInput(course_id=-1, tag="yoga"),
    CourseTagInput(course_id=True, tag="yoga"), CourseTagInput(course_id="1", tag="yoga"),
    CourseTagInput(course_id=1, tag=""), CourseTagInput(course_id=1, tag="Yoga"),
    CourseTagInput(course_id=1, tag="1yoga"), CourseTagInput(course_id=1, tag="_yoga"),
    CourseTagInput(course_id=1, tag="a" * 33), CourseTagInput(course_id=1, tag="yo ga"),
    CourseTagInput(course_id=1, tag="瑜伽"), CourseTagInput(course_id=1, tag="yo.ga"),
    CourseTagInput(course_id=1, tag=5), CourseTagInput(course_id=1, tag=None),
    "not an input",
])
def test_invalid_tag_or_course_is_rejected_before_database_access(auth, data):
    session = Mock()
    with pytest.raises(InvalidInputError):
        service_for(auth).add_course_tag(session, ADMIN, data)
    session.execute.assert_not_called()
    auth.verify_actor.assert_not_called()


def test_add_strips_surrounding_whitespace_and_accepts_longest_tag(db, auth):
    service = service_for(auth)
    view = service.add_course_tag(db.session, ADMIN, CourseTagInput(course_id=1, tag="  yoga-1_2 "))
    assert (view.course_id, view.tag, view.created_at) == (1, "yoga-1_2", NOW)
    view = service.add_course_tag(db.session, ADMIN, CourseTagInput(course_id=1, tag="a" * 32))
    assert view.tag == "a" * 32
    db.session.rollback()
    assert tag_rows(db) == []


def test_add_locks_course_before_writing(db, auth):
    recording = RecordingSession(db.session)
    view = service_for(auth).add_course_tag(recording, ADMIN, CourseTagInput(course_id=2, tag="hiit"))
    assert (view.course_id, view.tag) == (2, "hiit")
    lock, insert = (str(statement.compile(dialect=mysql.dialect())) for statement in recording.statements)
    assert "FROM courses" in lock and "FOR UPDATE" in lock
    assert "INSERT INTO course_tags" in insert
    db.session.commit()
    assert tag_rows(db) == [(2, "hiit", stored(NOW))]


def test_add_requires_existing_course(db, auth):
    with pytest.raises(NotFoundError):
        service_for(auth).add_course_tag(db.session, ADMIN, CourseTagInput(course_id=999, tag="yoga"))
    assert tag_rows(db) == []
    with pytest.raises(NotFoundError):
        service_for(auth).remove_course_tag(db.session, ADMIN, 999, "yoga")


def test_duplicate_tag_conflicts_and_keeps_original_record(db, auth):
    service = service_for(auth)
    first = service.add_course_tag(db.session, ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    db.session.commit()
    with pytest.raises(ConflictError):
        service.add_course_tag(MysqlDuplicateSession(db.session), ADMIN, CourseTagInput(course_id=1, tag=" yoga "))
    db.session.rollback()
    assert tag_rows(db) == [(1, "yoga", stored(NOW))]
    assert listed(db, service, ADMIN, 1).items == [first]
    # 同一标签可以挂在不同课程上。
    assert service.add_course_tag(db.session, ADMIN, CourseTagInput(course_id=2, tag="yoga")).course_id == 2


@pytest.mark.parametrize("code, expected", [(1062, ConflictError), (1452, IntegrityError)])
def test_insert_only_maps_mysql_duplicate_key_to_conflict(code, expected):
    session = Mock()
    session.execute.side_effect = IntegrityError("INSERT", {}, Exception(code, "driver details"))
    with pytest.raises(expected):
        RecommendationRepository(session).add_tag(CourseTagInput(course_id=1, tag="yoga"))


# ---- TAG-03 删除 ----

def test_remove_is_idempotent_and_reports_whether_deleted(db, auth):
    service = service_for(auth)
    service.add_course_tag(db.session, ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    service.add_course_tag(db.session, ADMIN, CourseTagInput(course_id=1, tag="stretch"))
    db.session.commit()
    removed = service.remove_course_tag(db.session, ADMIN, 1, "yoga")
    assert (removed.course_id, removed.tag, removed.removed) == (1, "yoga", True)
    again = service.remove_course_tag(db.session, ADMIN, 1, " yoga ")
    assert (again.course_id, again.tag, again.removed) == (1, "yoga", False)
    db.session.commit()
    assert [row.tag for row in tag_rows(db)] == ["stretch"]
    # 删除不会影响其他课程的同名标签。
    service.add_course_tag(db.session, ADMIN, CourseTagInput(course_id=2, tag="yoga"))
    db.session.commit()
    service.remove_course_tag(db.session, ADMIN, 1, "yoga")
    assert [item.tag for item in listed(db, service, ADMIN, 2).items] == ["yoga"]


@pytest.mark.parametrize("course_id, tag", [(0, "yoga"), (True, "yoga"), (1, "Yoga"), (1, ""), (1, None)])
def test_remove_validates_course_and_tag_before_database_access(auth, course_id, tag):
    session = Mock()
    with pytest.raises(InvalidInputError):
        service_for(auth).remove_course_tag(session, ADMIN, course_id, tag)
    session.execute.assert_not_called()
    auth.verify_actor.assert_not_called()


@pytest.mark.parametrize("call", [
    lambda service: service.add_course_tag(Mock(), ADMIN, CourseTagInput(course_id=0, tag="yoga")),
    lambda service: service.remove_course_tag(Mock(), ADMIN, 0, "yoga"),
], ids=["add", "remove"])
def test_invalid_course_id_is_named_in_the_message(auth, call):
    """编号校验并入共享模块后，提示仍点明是课程编号。"""
    with pytest.raises(InvalidInputError, match="^课程编号必须是有效的正整数$"):
        call(service_for(auth))


# ---- TAG-01 查询 ----

def test_list_returns_tags_of_course_sorted_and_paged(db, auth):
    service = service_for(auth)
    for tag in ("zumba", "aerobics", "boxfit"):
        service.add_course_tag(db.session, ADMIN, CourseTagInput(course_id=1, tag=tag))
    service.add_course_tag(db.session, ADMIN, CourseTagInput(course_id=2, tag="hiit"))
    db.session.commit()

    page = listed(db, service, MEMBER, 1, PageRequest(page=1, page_size=2))
    assert (page.total, page.page, page.page_size) == (3, 1, 2)
    assert [(item.course_id, item.tag, item.created_at) for item in page.items] == [
        (1, "aerobics", NOW), (1, "boxfit", NOW),
    ]
    last = listed(db, service, MEMBER, 1, PageRequest(page=2, page_size=2))
    assert ([item.tag for item in last.items], last.total) == (["zumba"], 3)
    beyond = listed(db, service, MEMBER, 1, PageRequest(page=3, page_size=2))
    assert (beyond.items, beyond.total) == ([], 3)
    assert [item.tag for item in listed(db, service, COACH, 2).items] == ["hiit"]


def test_list_of_course_without_tags_is_empty_page(db, auth):
    page = listed(db, service_for(auth), RECEPTIONIST, 1)
    assert (page.items, page.total, page.page, page.page_size) == ([], 0, 1, 20)


def test_list_requires_existing_course(db, auth):
    with pytest.raises(NotFoundError):
        listed(db, service_for(auth), ADMIN, 999)


@pytest.mark.parametrize("paging", [
    PageRequest(page=0), PageRequest(page=True), PageRequest(page_size=0), PageRequest(page_size=101),
    PageRequest(page=10**100, page_size=100), PageRequest(page=2**63, page_size=1),
    PageRequest(page=2**63 - 1, page_size=2), None,
])
def test_invalid_paging_is_rejected_before_database_access(paging):
    session = Mock()
    with pytest.raises(InvalidInputError):
        service_for(SimpleNamespace(verify_actor=lambda s, a: a)).list_course_tags(session, ADMIN, 1, paging)
    session.execute.assert_not_called()


def test_largest_supported_page_offset_returns_empty_page(db, auth):
    page = listed(db, service_for(auth), ADMIN, 1, PageRequest(page=2**63 - 1, page_size=1))
    assert (page.items, page.total, page.page) == ([], 0, 2**63 - 1)


def test_lock_course_emits_mysql_locking_current_read():
    session = Mock()
    session.execute.return_value.mappings.return_value.first.return_value = None
    assert RecommendationRepository(session).lock_course(7) is None
    statement = session.execute.call_args.args[0]
    assert "FOR UPDATE" in str(statement.compile(dialect=mysql.dialect()))


# ---- Logic：事务、刷新申请与日志 ----

def _logic(db, service, store=None, factory=None):
    store = store or RecommendationSnapshotStore()
    return RecommendationLogic(factory or (lambda: Session(db.engine)), service, store), store


def test_logic_commits_add_requests_refresh_and_logs_identifiers(db, auth, monkeypatch):
    events = []
    monkeypatch.setattr("src.logging.events.log_event", lambda *args, **kwargs: events.append(kwargs))
    service = service_for(auth)
    logic, store = _logic(db, service)
    assert store.take_refresh_request() is True and store.take_refresh_request() is False

    view = logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="yoga"))

    assert tag_rows(db) == [(1, "yoga", stored(NOW))]
    assert isinstance(view, CourseTagView) and listed(db, service, ADMIN, 1).items == [view]
    assert store.take_refresh_request() is True
    assert events == [{"operation": "course_tag.add", "outcome": "success", "actor_id": 1, "result_id": 1}]


def test_logic_commits_remove_and_requests_refresh_only_when_deleted(db, auth, monkeypatch):
    events = []
    monkeypatch.setattr("src.logging.events.log_event", lambda *args, **kwargs: events.append(kwargs))
    logic, store = _logic(db, service_for(auth))
    logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    store.take_refresh_request()

    removed = logic.remove_course_tag(OTHER_ADMIN, 1, "yoga")
    assert removed.removed is True and store.take_refresh_request() is True
    kept = logic.remove_course_tag(OTHER_ADMIN, 1, "yoga")
    assert kept.removed is False and store.take_refresh_request() is False
    assert tag_rows(db) == []
    assert events == [
        {"operation": "course_tag.add", "outcome": "success", "actor_id": 1, "result_id": 1},
        {"operation": "course_tag.remove", "outcome": "success", "actor_id": 5, "result_id": 1},
        {"operation": "course_tag.remove", "outcome": "success", "actor_id": 5, "result_id": 1},
    ]


def test_logic_lists_tags_with_fresh_session(db, auth, monkeypatch):
    monkeypatch.setattr("src.logging.events.log_event", lambda *args, **kwargs: True)
    logic, store = _logic(db, service_for(auth))
    logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    assert store.take_refresh_request() is True
    page = logic.list_course_tags(MEMBER, 1, PageRequest())
    assert [item.tag for item in page.items] == ["yoga"]
    assert store.take_refresh_request() is False


def test_logic_rolls_back_and_closes_after_service_failure(db):
    sessions = []

    def factory():
        session = Session(db.engine)
        sessions.append(session)
        return session

    def fail(session, actor, data):
        RecommendationRepository(session).add_tag(data)
        raise PermissionDenied("拒绝新增")

    logic, store = _logic(db, SimpleNamespace(add_course_tag=fail), factory=factory)
    with pytest.raises(PermissionDenied):
        logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    assert tag_rows(db) == []
    assert not sessions[0].in_transaction()
    assert store.take_refresh_request() is True and store.take_refresh_request() is False


def test_logic_keeps_conflict_result_without_refresh(db):
    factory = lambda: MysqlDuplicateSession(Session(db.engine))
    logic, store = _logic(db, service_for(SimpleNamespace(verify_actor=lambda s, a: a)), factory=factory)
    logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    store.take_refresh_request()
    with pytest.raises(ConflictError):
        logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    assert store.take_refresh_request() is False
    assert [row.tag for row in tag_rows(db)] == ["yoga"]


@pytest.mark.parametrize("method, args, message", [
    ("add_course_tag", (ADMIN, CourseTagInput(course_id=1, tag="yoga")), "保存课程标签失败"),
    ("remove_course_tag", (ADMIN, 1, "yoga"), "删除课程标签失败"),
    ("list_course_tags", (ADMIN, 1, PageRequest()), "查询课程标签失败"),
])
def test_logic_maps_database_failure_to_safe_storage_error(db, method, args, message):
    failing = SimpleNamespace(**{method: Mock(side_effect=SQLAlchemyError("private SQL data"))})
    logic, store = _logic(db, failing)
    with pytest.raises(StorageError) as caught:
        getattr(logic, method)(*args)
    assert str(caught.value) == message
    assert store.take_refresh_request() is True and store.take_refresh_request() is False


def test_logic_audit_failure_keeps_committed_result(db, auth, monkeypatch, capsys):
    monkeypatch.setattr("src.logging.events.log_event", Mock(side_effect=RuntimeError("private")))
    logic, _ = _logic(db, service_for(auth))
    result = logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    assert result.tag == "yoga"
    assert [row.tag for row in tag_rows(db)] == ["yoga"]
    assert capsys.readouterr().err == "操作日志记录失败（course_tag.add，RuntimeError）\n"


def test_logic_audit_failure_keeps_result_when_stderr_is_unwritable(db, auth, monkeypatch):
    monkeypatch.setattr("src.logging.events.log_event", Mock(side_effect=OSError("private")))
    with monkeypatch.context() as patch:
        patch.setattr("sys.stderr", Mock(write=Mock(side_effect=OSError("stream unavailable"))))
        result = RecommendationLogic(
            lambda: Session(db.engine), service_for(auth), RecommendationSnapshotStore(),
        ).add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    assert result.tag == "yoga"
