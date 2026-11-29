"""REC-02：快照输入读取、去重权重、刷新入口的请求消费、10 分钟期限与失败保留。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import MappingProxyType, SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy import (
    Boolean, Column, DateTime, Integer, MetaData, String, Table, UniqueConstraint, create_engine,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.errors import InvalidInputError, ResourceError, StorageError
from src.logic.recommendation_logic import RecommendationLogic
from src.models.contracts import CourseTagView, CourseView
from src.models.recommendation import RecommendationSignal, RecommendationSource
from src.services.recommendation_service import RecommendationService
from src.services.recommendation_snapshot import (
    SNAPSHOT_MAX_AGE, RecommendationSnapshotStore, build_recommendation_snapshot,
)
from tests.support.recommendation import clock_at, stored


NOW = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)
PAST = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
LOGIC_CLOCK = "src.logic.recommendation_logic.datetime"


def course(course_id):
    return CourseView(
        id=course_id, name=f"C{course_id}", description=None, kind="private", duration_minutes=60,
        is_active=True, created_at=PAST, updated_at=PAST,
    )


def signal(member_id, course_id, weight):
    return RecommendationSignal(member_id=member_id, course_id=course_id, weight=weight)


def tag(course_id, name, created_at=PAST):
    return CourseTagView(course_id=course_id, tag=name, created_at=created_at)


def empty_source(as_of):
    return RecommendationSource(as_of=as_of, courses=(), signals=(), tags=())


# ---- 快照输入读取 ----

@pytest.fixture
def db():
    metadata = MetaData()
    courses = Table("courses", metadata,
        Column("id", Integer, primary_key=True), Column("name", String), Column("description", String),
        Column("kind", String), Column("duration_minutes", Integer), Column("is_active", Boolean),
        Column("created_at", DateTime), Column("updated_at", DateTime),
    )
    sessions = Table("course_sessions", metadata, Column("id", Integer, primary_key=True), Column("course_id", Integer))
    bookings = Table("bookings", metadata,
        Column("id", Integer, primary_key=True), Column("member_id", Integer), Column("session_id", Integer),
        Column("status", String), Column("booked_at", DateTime),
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
            {"id": 2, "name": "HIIT", "description": None, "kind": "private", "duration_minutes": 45,
             "is_active": False, "created_at": stored(PAST), "updated_at": stored(PAST)},
            {"id": 3, "name": "Boxing", "description": None, "kind": "private", "duration_minutes": 45,
             "is_active": True, "created_at": stored(PAST), "updated_at": stored(PAST)},
        ])
        # 课次 10、11 属于课程 1，课次 20 属于课程 2，课次 30 属于课程 3。
        session.execute(sessions.insert(), [
            {"id": 10, "course_id": 1}, {"id": 11, "course_id": 1},
            {"id": 20, "course_id": 2}, {"id": 30, "course_id": 3},
        ])
        session.execute(bookings.insert(), [
            # 会员 100：课程 1 完成一次、签到一次，课程 2 完成；取消与缺席不产生信号。
            {"id": 1, "member_id": 100, "session_id": 10, "status": "completed", "booked_at": stored(PAST)},
            {"id": 2, "member_id": 100, "session_id": 11, "status": "checked_in", "booked_at": stored(PAST)},
            {"id": 3, "member_id": 100, "session_id": 20, "status": "completed", "booked_at": stored(PAST)},
            {"id": 4, "member_id": 100, "session_id": 11, "status": "cancelled", "booked_at": stored(PAST)},
            {"id": 5, "member_id": 100, "session_id": 30, "status": "no_show", "booked_at": stored(PAST)},
            # 会员 101：课程 1 两次签到（同一课程只计一次 0.5），课程 3 完成。
            {"id": 6, "member_id": 101, "session_id": 10, "status": "checked_in", "booked_at": stored(PAST)},
            {"id": 7, "member_id": 101, "session_id": 11, "status": "checked_in", "booked_at": stored(PAST)},
            {"id": 8, "member_id": 101, "session_id": 30, "status": "completed", "booked_at": stored(PAST)},
            # 会员 102：课程 2 签到；晚于 as_of 才预约的记录不进入快照。
            {"id": 9, "member_id": 102, "session_id": 20, "status": "checked_in", "booked_at": stored(PAST)},
            {"id": 10, "member_id": 102, "session_id": 10, "status": "completed",
             "booked_at": stored(NOW + timedelta(minutes=1))},
        ])
        session.execute(tags.insert(), [
            {"course_id": 1, "tag": "stretch", "created_at": stored(PAST)},
            {"course_id": 1, "tag": "calm", "created_at": stored(PAST)},
            {"course_id": 3, "tag": "hiit", "created_at": stored(PAST)},
        ])
        session.commit()
        yield SimpleNamespace(engine=engine, session=session, courses=courses, sessions=sessions, bookings=bookings)
    engine.dispose()


def test_load_source_dedups_max_weight_and_reads_all_courses_and_tags(db):
    service = RecommendationService(Mock(), RecommendationSnapshotStore())
    as_of = NOW.astimezone(timezone(timedelta(hours=8)))

    source = service.load_snapshot_source(db.session, as_of)

    assert source.as_of == NOW
    assert [(item.id, item.is_active) for item in source.courses] == [(1, True), (2, False), (3, True)]
    assert source.signals == (
        signal(100, 1, 1.0), signal(100, 2, 1.0), signal(101, 1, 0.5), signal(101, 3, 1.0), signal(102, 2, 0.5),
    )
    assert source.tags == (tag(1, "calm"), tag(1, "stretch"), tag(3, "hiit"))
    # 服务不提交也不回滚：读取留在调用方的事务里，由用例层结束。
    assert db.session.in_transaction()
    db.session.rollback()


@pytest.mark.parametrize("as_of", [None, "2026-11-30T08:00:00+00:00", NOW.replace(tzinfo=None), 5])
def test_load_source_requires_timezone_aware_moment(as_of):
    session = Mock()
    with pytest.raises(InvalidInputError):
        RecommendationService(Mock(), RecommendationSnapshotStore()).load_snapshot_source(session, as_of)
    session.execute.assert_not_called()


def test_load_source_maps_database_failure_to_safe_storage_error(db, monkeypatch):
    failing = SimpleNamespace(
        list_courses=Mock(side_effect=SQLAlchemyError("SELECT private FROM bookings")),
        list_behaviors=Mock(), list_tags=Mock(),
    )
    monkeypatch.setattr("src.services.recommendation_service.RecommendationRepository", lambda session: failing)
    with pytest.raises(StorageError) as caught:
        RecommendationService(Mock(), RecommendationSnapshotStore()).load_snapshot_source(db.session, NOW)
    assert str(caught.value) == "读取推荐快照输入失败"
    assert isinstance(caught.value.__cause__, SQLAlchemyError)
    failing.list_behaviors.assert_not_called()


# ---- 刷新入口 ----

def test_refresh_skips_database_without_request_or_expiry(db, monkeypatch):
    clock_at(monkeypatch, LOGIC_CLOCK, NOW)
    store = RecommendationSnapshotStore()
    assert store.take_refresh_request() is True
    store.replace(build_recommendation_snapshot(empty_source(NOW - timedelta(minutes=9))))
    factory = Mock()
    logic = RecommendationLogic(factory, Mock(spec=RecommendationService), store)

    logic.refresh_snapshot()

    factory.assert_not_called()
    assert store.current().generated_at == NOW - timedelta(minutes=9)
    assert store.take_refresh_request() is False


def test_refresh_rebuilds_on_request_with_fresh_session_and_consumes_it(db, monkeypatch):
    clock_at(monkeypatch, LOGIC_CLOCK, NOW)
    store = RecommendationSnapshotStore()
    sessions = []

    def factory():
        session = Session(db.engine)
        sessions.append(session)
        return session

    logic = RecommendationLogic(factory, RecommendationService(Mock(), store), store)
    store.replace(build_recommendation_snapshot(empty_source(NOW - timedelta(minutes=1))))
    store.take_refresh_request()
    store.request_refresh()

    logic.refresh_snapshot()

    snapshot = store.current()
    assert snapshot.generated_at == NOW
    assert snapshot.member_weights[100] == ((1, 1.0), (2, 1.0))
    assert snapshot.cooccurrence[1][2] == 1 and dict(snapshot.popularity) == {1: 1, 2: 1, 3: 1}
    assert dict(snapshot.course_tags) == {1: ("calm", "stretch"), 3: ("hiit",)}
    assert store.take_refresh_request() is False
    assert not sessions[0].in_transaction()


def test_refresh_rebuilds_when_snapshot_reaches_ten_minutes(db, monkeypatch):
    built = []
    service = Mock(spec=RecommendationService)
    service.load_snapshot_source.side_effect = lambda session, as_of: built.append(as_of) or empty_source(as_of)
    store = RecommendationSnapshotStore()
    logic = RecommendationLogic(lambda: Session(db.engine), service, store)
    assert store.take_refresh_request() is True
    clock_at(monkeypatch, LOGIC_CLOCK, NOW)

    store.replace(build_recommendation_snapshot(empty_source(NOW - SNAPSHOT_MAX_AGE + timedelta(seconds=1))))
    logic.refresh_snapshot()
    assert built == []

    store.replace(build_recommendation_snapshot(empty_source(NOW - SNAPSHOT_MAX_AGE)))
    logic.refresh_snapshot()
    assert built == [NOW]
    assert store.current().generated_at == NOW


def test_refresh_keeps_request_arriving_during_build(db, monkeypatch):
    clock_at(monkeypatch, LOGIC_CLOCK, NOW)
    store = RecommendationSnapshotStore()
    assert store.take_refresh_request() is True

    def load(session, as_of):
        store.request_refresh()
        return empty_source(as_of)

    logic = RecommendationLogic(lambda: Session(db.engine), SimpleNamespace(load_snapshot_source=load), store)
    store.request_refresh()

    logic.refresh_snapshot()

    assert store.current().generated_at == NOW
    assert store.take_refresh_request() is True and store.take_refresh_request() is False


def test_refresh_without_snapshot_builds_even_without_request(db, monkeypatch):
    clock_at(monkeypatch, LOGIC_CLOCK, NOW)
    store = RecommendationSnapshotStore()
    assert store.take_refresh_request() is True
    logic = RecommendationLogic(lambda: Session(db.engine), RecommendationService(Mock(), store), store)

    logic.refresh_snapshot()

    assert store.current().generated_at == NOW
    assert store.take_refresh_request() is False


@pytest.mark.parametrize("failure, expected", [
    (StorageError("读取推荐快照输入失败"), StorageError),
    (ResourceError("推荐快照输入与课程或行为权重不一致"), ResourceError),
])
def test_refresh_failure_keeps_old_snapshot_requests_retry_and_logs(db, monkeypatch, capsys, failure, expected):
    clock_at(monkeypatch, LOGIC_CLOCK, NOW)
    events = []
    monkeypatch.setattr("src.logic.recommendation_logic.log_event", lambda *args, **kwargs: events.append(kwargs))
    store = RecommendationSnapshotStore()
    old = build_recommendation_snapshot(empty_source(NOW - timedelta(hours=1)))
    store.replace(old)
    assert store.take_refresh_request() is True
    store.request_refresh()
    sessions = []

    def factory():
        session = Session(db.engine)
        sessions.append(session)
        return session

    if expected is ResourceError:
        service = SimpleNamespace(load_snapshot_source=Mock(return_value=RecommendationSource(
            as_of=NOW, courses=(course(1),), signals=(signal(100, 999, 1.0),), tags=(),
        )))
    else:
        service = SimpleNamespace(load_snapshot_source=Mock(side_effect=failure))
    logic = RecommendationLogic(factory, service, store)

    with pytest.raises(expected):
        logic.refresh_snapshot()

    assert store.current() is old
    assert store.take_refresh_request() is True and store.take_refresh_request() is False
    assert not sessions[0].in_transaction()
    assert len(events) == 1
    assert events[0]["operation"] == "recommendation.refresh" and events[0]["outcome"] == "failed"
    assert isinstance(events[0]["error"], expected)
    assert capsys.readouterr().err == ""


def test_refresh_maps_driver_failure_and_survives_log_failure(db, monkeypatch, capsys):
    clock_at(monkeypatch, LOGIC_CLOCK, NOW)
    store = RecommendationSnapshotStore()
    assert store.take_refresh_request() is True
    service = SimpleNamespace(load_snapshot_source=Mock(side_effect=SQLAlchemyError("private SQL data")))
    logic = RecommendationLogic(lambda: Session(db.engine), service, store)
    monkeypatch.setattr("src.logic.recommendation_logic.log_event", Mock(side_effect=OSError("private")))
    with pytest.raises(StorageError) as caught:
        logic.refresh_snapshot()
    assert str(caught.value) == "读取推荐快照输入失败"
    assert store.current() is None and store.take_refresh_request() is True
    assert capsys.readouterr().err == "操作日志记录失败（recommendation.refresh，OSError）\n"


# ---- 纯计算 ----

def test_build_counts_cooccurrence_once_per_member():
    source = RecommendationSource(
        as_of=NOW, courses=tuple(course(i) for i in (1, 2, 3, 4)),
        signals=(
            signal(100, 1, 1.0), signal(100, 2, 0.5), signal(101, 1, 1.0),
            signal(102, 1, 0.5), signal(102, 2, 1.0), signal(102, 3, 1.0),
        ),
        tags=(tag(2, "b"), tag(2, "a"), tag(4, "z")),
    )

    snapshot = build_recommendation_snapshot(source)

    assert snapshot.generated_at == NOW
    assert dict(snapshot.member_weights) == {
        100: ((1, 1.0), (2, 0.5)), 101: ((1, 1.0),), 102: ((1, 0.5), (2, 1.0), (3, 1.0)),
    }
    assert {i: dict(row) for i, row in snapshot.cooccurrence.items()} == {
        1: {1: 3, 2: 2, 3: 1}, 2: {1: 2, 2: 2, 3: 1}, 3: {1: 1, 2: 1, 3: 1},
    }
    assert dict(snapshot.popularity) == {1: 2, 2: 1, 3: 1}
    assert dict(snapshot.course_tags) == {2: ("a", "b"), 4: ("z",)}
    assert dict(snapshot.course_vectors) == {} and dict(snapshot.member_vectors) == {}


def test_build_of_empty_source_is_empty_snapshot():
    snapshot = build_recommendation_snapshot(empty_source(NOW))
    assert snapshot.generated_at == NOW
    assert all(dict(mapping) == {} for mapping in (
        snapshot.course_vectors, snapshot.member_vectors, snapshot.member_weights,
        snapshot.cooccurrence, snapshot.popularity, snapshot.course_tags,
    ))


@pytest.mark.parametrize("weight", [0.0, -1.0, 1.5])
def test_build_rejects_out_of_range_weight(weight):
    with pytest.raises(ResourceError):
        build_recommendation_snapshot(RecommendationSource(
            as_of=NOW, courses=(course(1),), signals=(signal(100, 1, weight),), tags=(),
        ))


def test_build_rejects_signal_or_tag_of_unknown_course():
    with pytest.raises(ResourceError):
        build_recommendation_snapshot(RecommendationSource(
            as_of=NOW, courses=(course(1),), signals=(signal(100, 2, 1.0),), tags=(),
        ))
    with pytest.raises(ResourceError):
        build_recommendation_snapshot(RecommendationSource(
            as_of=NOW, courses=(course(1),), signals=(), tags=(tag(2, "x"),),
        ))


def test_build_output_is_read_only():
    snapshot = build_recommendation_snapshot(RecommendationSource(
        as_of=NOW, courses=(course(1), course(2)), signals=(signal(100, 1, 1.0), signal(100, 2, 0.5)),
        tags=(tag(1, "a"),),
    ))
    for mapping in (
        snapshot.course_vectors, snapshot.member_vectors, snapshot.member_weights,
        snapshot.cooccurrence, snapshot.popularity, snapshot.course_tags,
    ):
        assert isinstance(mapping, MappingProxyType)
    assert isinstance(snapshot.cooccurrence[1], MappingProxyType)
    with pytest.raises(TypeError):
        snapshot.popularity[3] = 1
    with pytest.raises(TypeError):
        snapshot.cooccurrence[1][3] = 1
    with pytest.raises(AttributeError):
        snapshot.course_tags[1].append("b")
