"""REC-01：课程推荐的输入校验、权限、快照读取、实时过滤、分层排序与降级。"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy import (
    Boolean, Column, DateTime, Integer, MetaData, String, Table, UniqueConstraint, create_engine, text,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.errors import InvalidInputError, NotFoundError, PermissionDenied, ResourceError, StorageError
from src.logic.recommendation_logic import RecommendationLogic
from src.models.contracts import Actor, RecommendationQuery
from src.services.recommendation_service import RecommendationService
from src.services.recommendation_snapshot import RecommendationSnapshotStore
from tests.support.recommendation import clock_at, stored


NOW = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)
PAST = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
SERVICE_CLOCK = "src.services.recommendation_service.datetime"
LOGIC_CLOCK = "src.logic.recommendation_logic.datetime"
# 课程 3 与 7 在排序用例里同分，名称故意与编号顺序相反，用来区分按编号排序和按名称排序。
COURSE_NAMES = {1: "Yoga", 2: "HIIT", 3: "Spin", 4: "Pilates", 5: "Zumba", 6: "Quiet", 7: "Boxing"}


def actor(role, account_id, member_id=None, coach_id=None):
    return Actor(account_id=account_id, role=role, member_id=member_id, coach_id=coach_id)


MEMBER_100 = actor("member", account_id=10, member_id=100)
MEMBER_106 = actor("member", account_id=16, member_id=106)
MEMBER_103 = actor("member", account_id=13, member_id=103)
RECEPTIONIST = actor("receptionist", account_id=3)
ADMIN = actor("admin", account_id=1)


def summary(page):
    return [(item.course_id, item.score) for item in page.items]


@pytest.fixture
def db():
    metadata = MetaData()
    courses = Table("courses", metadata,
        Column("id", Integer, primary_key=True), Column("name", String), Column("description", String),
        Column("kind", String), Column("duration_minutes", Integer), Column("is_active", Boolean),
        Column("created_at", DateTime), Column("updated_at", DateTime),
    )
    coaches = Table("coaches", metadata,
        Column("id", Integer, primary_key=True), Column("name", String), Column("phone", String),
        Column("is_active", Boolean), Column("created_at", DateTime), Column("updated_at", DateTime),
    )
    rooms = Table("rooms", metadata,
        Column("id", Integer, primary_key=True), Column("name", String), Column("location", String),
        Column("is_active", Boolean), Column("created_at", DateTime), Column("updated_at", DateTime),
    )
    members = Table("members", metadata, Column("id", Integer, primary_key=True))
    sessions = Table("course_sessions", metadata,
        Column("id", Integer, primary_key=True), Column("course_id", Integer), Column("coach_id", Integer),
        Column("room_id", Integer), Column("course_name", String), Column("kind", String),
        Column("starts_at", DateTime), Column("ends_at", DateTime), Column("capacity", Integer),
        Column("status", String), Column("created_at", DateTime), Column("updated_at", DateTime),
    )
    bookings = Table("bookings", metadata,
        Column("id", Integer, primary_key=True), Column("member_id", Integer), Column("session_id", Integer),
        Column("status", String), Column("booked_at", DateTime),
    )
    waitlist = Table("waitlist_entries", metadata,
        Column("id", Integer, primary_key=True), Column("member_id", Integer), Column("session_id", Integer),
        Column("lesson_package_id", Integer), Column("status", String), Column("booking_id", Integer),
        Column("joined_at", DateTime), Column("closed_at", DateTime),
    )
    tags = Table("course_tags", metadata,
        Column("id", Integer, primary_key=True), Column("course_id", Integer),
        Column("tag", String), Column("created_at", DateTime),
        UniqueConstraint("course_id", "tag"),
    )
    engine = create_engine("sqlite://")
    metadata.create_all(engine)

    def session_row(session_id, course_id, start, status):
        return {
            "id": session_id, "course_id": course_id, "coach_id": 20, "room_id": 30,
            "course_name": COURSE_NAMES[course_id], "kind": "private", "starts_at": start,
            "ends_at": start + timedelta(hours=1), "capacity": 1, "status": status,
            "created_at": stored(PAST), "updated_at": stored(PAST),
        }

    def upcoming(session_id, course_id, offset_minutes, status="scheduled"):
        return session_row(session_id, course_id, stored(NOW) + timedelta(minutes=offset_minutes), status)

    def completed(session_id, member_id):
        return {"id": session_id, "member_id": member_id, "session_id": session_id + 1000,
                "status": "completed", "booked_at": stored(PAST)}

    with Session(engine) as setup:
        setup.execute(courses.insert(), [
            {"id": course_id, "name": name, "description": None, "kind": "private", "duration_minutes": 60,
             "is_active": course_id != 4, "created_at": stored(PAST), "updated_at": stored(PAST)}
            for course_id, name in COURSE_NAMES.items()
        ])
        setup.execute(coaches.insert(), [
            {"id": 20, "name": "Lin", "phone": None, "is_active": True,
             "created_at": stored(PAST), "updated_at": stored(PAST)},
        ])
        setup.execute(rooms.insert(), [
            {"id": 30, "name": "A", "location": None, "is_active": True,
             "created_at": stored(PAST), "updated_at": stored(PAST)},
        ])
        setup.execute(members.insert(), [{"id": member_id} for member_id in (100, 101, 103, 104, 105, 106)])
        # 已完成的历史课次 1001～1041：课程 1 有 5 人、课程 2 有 2 人、课程 4 有 1 人、课程 5 有 3 人完成。
        history = {1: 1, 2: 1, 3: 1, 4: 1, 5: 1, 11: 2, 12: 2, 21: 5, 22: 5, 23: 5, 41: 4}
        setup.execute(sessions.insert(), [
            session_row(1000 + number, course_id, stored(PAST) + timedelta(days=number), "completed")
            for number, course_id in history.items()
        ])
        setup.execute(bookings.insert(), [
            completed(1, 100), completed(11, 100),
            completed(2, 101), completed(12, 101), completed(21, 101),
            completed(3, 104), completed(22, 104),
            completed(4, 105), completed(23, 105),
            completed(5, 106), completed(41, 106),
        ])
        # 可约课次：课程 1 没有；课程 4 已禁用；其余见各用例断言。
        setup.execute(sessions.insert(), [
            upcoming(201, 2, 60),
            # 课程 3：301、302 同时开始按编号排序，303 已开始，304 已取消，305 已被预约满。
            upcoming(302, 3, 40), upcoming(301, 3, 40), upcoming(303, 3, -30),
            upcoming(304, 3, 45, "cancelled"), upcoming(305, 3, 50), upcoming(306, 3, 120),
            upcoming(401, 4, 60),
            # 课程 5：501 已被预约满，可约的是 502～505，每门最多附带 3 个。
            upcoming(501, 5, 60), upcoming(502, 5, 120), upcoming(503, 5, 180),
            upcoming(504, 5, 240), upcoming(505, 5, 300),
            upcoming(601, 6, 60), upcoming(701, 7, 60),
        ])
        setup.execute(bookings.insert(), [
            {"id": 900, "member_id": 101, "session_id": 501, "status": "reserved", "booked_at": stored(NOW)},
            {"id": 901, "member_id": 101, "session_id": 305, "status": "reserved", "booked_at": stored(NOW)},
        ])
        setup.execute(tags.insert(), [
            {"course_id": course_id, "tag": tag, "created_at": stored(PAST)}
            for course_id, tag in ((1, "stretch"), (1, "calm"), (2, "cardio"), (2, "hiit"), (3, "hiit"), (7, "hiit"))
        ])
        setup.commit()
        yield SimpleNamespace(engine=engine, bookings=bookings, waitlist=waitlist)
    engine.dispose()


@pytest.fixture(autouse=True)
def service_clock(monkeypatch):
    clock_at(monkeypatch, SERVICE_CLOCK, NOW)


@pytest.fixture
def reco(db, monkeypatch):
    """已构建快照的推荐用例：快照时刻与服务时钟都是 NOW，初始刷新请求已消费。"""
    clock_at(monkeypatch, LOGIC_CLOCK, NOW)
    sessions = []

    def factory():
        session = Session(db.engine)
        sessions.append(session)
        return session

    store = RecommendationSnapshotStore()
    auth = Mock()
    logic = RecommendationLogic(factory, RecommendationService(auth, store), store)
    logic.refresh_snapshot()
    return SimpleNamespace(logic=logic, store=store, auth=auth, sessions=sessions)


# ---- 排序、理由与课次 ----

def test_query_ranks_by_cooccurrence_then_tags_with_reasons_and_sessions(reco):
    reco.auth.verify_actor.return_value = MEMBER_100

    page = reco.logic.recommend_courses(MEMBER_100, RecommendationQuery(member_id=100, top_n=3))

    assert (page.page, page.page_size, page.total) == (1, 3, 3)
    assert summary(page) == [(5, 1.0), (3, 0.5), (7, 0.5)]
    # 课程 3「Spin」与 7「Boxing」同分：按编号升序，名称顺序恰好相反。
    assert [item.course_name for item in page.items] == ["Zumba", "Spin", "Boxing"]
    assert [item.reason for item in page.items] == [
        "常上《Yoga》的会员也约了《Zumba》",
        "与您上过的课程标签相近（hiit）",
        "与您上过的课程标签相近（hiit）",
    ]
    assert [[view.id for view in item.upcoming_sessions] for item in page.items] == [[502, 503, 504], [301, 302, 306], [701]]
    first = page.items[0].upcoming_sessions[0]
    assert (first.course.id, first.course.name, first.coach.id, first.room.id) == (5, "Zumba", 20, 30)
    assert (first.course_name, first.kind, first.duration_minutes) == ("Zumba", "private", 60)
    assert (first.starts_at, first.ends_at) == (NOW + timedelta(minutes=120), NOW + timedelta(minutes=180))
    assert (first.capacity, first.occupied_count, first.available_count, first.status) == (1, 0, 1, "scheduled")
    # 上过或没有可约课次的课程不出现：课程 1、2 是历史，课程 6 没有任何信号。
    assert all(item.course_id not in (1, 2, 6) for item in page.items)
    # 快照未过期且查询不写数据：不申请刷新，会话在用例结束时已释放。
    assert reco.store.take_refresh_request() is False
    reco.auth.verify_actor.assert_called_once()
    assert all(not session.in_transaction() for session in reco.sessions)


def test_query_scales_cooccurrence_and_uses_generic_reason_below_three(reco):
    reco.auth.verify_actor.return_value = MEMBER_106

    page = reco.logic.recommend_courses(MEMBER_106, RecommendationQuery(member_id=106))

    assert summary(page) == [(5, 1.0), (2, 0.8333)]
    assert [item.reason for item in page.items] == ["常上《Yoga》的会员也约了《Zumba》", "与您上过的课程相似"]
    assert page.total == 2


def test_query_for_member_without_history_falls_back_to_popularity(reco):
    reco.auth.verify_actor.return_value = MEMBER_103

    page = reco.logic.recommend_courses(MEMBER_103, RecommendationQuery(member_id=103, top_n=2))

    # 已禁用的课程 4 虽有完成记录也不推荐；没有完成记录的课程 3、6、7 不进入结果。
    assert summary(page) == [(5, 1.0), (2, 0.6667)]
    assert [item.reason for item in page.items] == ["3 位会员已完成的热门课程", "暂无足够偏好信号，按热门程度推荐"]
    assert (page.total, page.page_size) == (2, 2)


def test_query_top_n_limits_items_but_total_counts_all_candidates(reco):
    reco.auth.verify_actor.return_value = MEMBER_100

    page = reco.logic.recommend_courses(MEMBER_100, RecommendationQuery(member_id=100, top_n=1))

    assert summary(page) == [(5, 1.0)]
    assert (page.total, page.page, page.page_size) == (3, 1, 1)


def test_query_excludes_reserved_and_waitlisted_courses_read_at_request_time(reco, db):
    reco.auth.verify_actor.return_value = MEMBER_103
    with Session(db.engine) as writer:
        writer.execute(db.bookings.insert(), [
            {"id": 910, "member_id": 103, "session_id": 502, "status": "reserved", "booked_at": stored(NOW)},
        ])
        writer.execute(db.waitlist.insert(), [
            {"id": 911, "member_id": 103, "session_id": 201, "lesson_package_id": 1, "status": "waiting",
             "booking_id": None, "joined_at": stored(NOW), "closed_at": None},
        ])
        writer.commit()

    page = reco.logic.recommend_courses(MEMBER_103, RecommendationQuery(member_id=103))

    # 两个候选课程分别因已预约和候补中被排除，不依赖快照刷新。
    assert summary(page) == [] and page.total == 0
    assert reco.store.take_refresh_request() is False


def test_query_keeps_excluding_history_course_whose_booking_was_cancelled(reco, db):
    """会员 106 上过的课程 4 留在快照历史里；预约被更正为取消后实时排除集合不再含课程 4，仍不能推荐。"""
    reco.auth.verify_actor.return_value = MEMBER_106
    with Session(db.engine) as writer:
        writer.execute(text("UPDATE bookings SET status = 'cancelled' WHERE id = 41"))
        writer.execute(text("UPDATE courses SET is_active = 1 WHERE id = 4"))
        writer.commit()

    page = reco.logic.recommend_courses(MEMBER_106, RecommendationQuery(member_id=106))

    # 课程 4 启用且有可约课次 401、与历史共现 1 人；只因它是上过的课程而不进入结果。
    assert summary(page) == [(5, 1.0), (2, 0.8333)]
    assert page.total == 2


# ---- 输入校验 ----

@pytest.mark.parametrize("query", [None, {"member_id": 100}, "member_id=100", 3])
def test_query_rejects_non_query_object(reco, query):
    with pytest.raises(InvalidInputError):
        reco.logic.recommend_courses(MEMBER_100, query)
    reco.auth.verify_actor.assert_not_called()


@pytest.mark.parametrize("member_id", [0, -1, None, "100", True, 1.0])
def test_query_rejects_invalid_member_id(reco, member_id):
    with pytest.raises(InvalidInputError, match="^会员编号必须是有效的正整数$"):
        reco.logic.recommend_courses(MEMBER_100, RecommendationQuery(member_id=member_id))
    reco.auth.verify_actor.assert_not_called()


@pytest.mark.parametrize("top_n", [0, 21, -1, None, "3", 2.5, True])
def test_query_rejects_invalid_top_n(reco, top_n):
    with pytest.raises(InvalidInputError):
        reco.logic.recommend_courses(MEMBER_100, RecommendationQuery(member_id=100, top_n=top_n))
    reco.auth.verify_actor.assert_not_called()


def test_query_accepts_default_and_boundary_top_n(reco):
    reco.auth.verify_actor.return_value = MEMBER_100
    default = reco.logic.recommend_courses(MEMBER_100, RecommendationQuery(member_id=100))
    upper = reco.logic.recommend_courses(MEMBER_100, RecommendationQuery(member_id=100, top_n=20))
    assert (default.page_size, upper.page_size) == (3, 20)


# ---- 权限 ----

def test_query_denies_coach_even_with_forged_member_actor(reco):
    reco.auth.verify_actor.return_value = actor("coach", account_id=5, coach_id=20)

    with pytest.raises(PermissionDenied) as caught:
        reco.logic.recommend_courses(MEMBER_100, RecommendationQuery(member_id=100))
    assert str(caught.value) == "教练不能查询课程推荐"


def test_query_hides_other_members_from_member_role(reco):
    other = actor("member", account_id=11, member_id=101)
    reco.auth.verify_actor.return_value = other

    with pytest.raises(NotFoundError) as caught:
        reco.logic.recommend_courses(other, RecommendationQuery(member_id=100))
    assert str(caught.value) == "会员不存在或不可见"


@pytest.mark.parametrize("staff", [RECEPTIONIST, ADMIN])
def test_query_by_staff_requires_existing_member(reco, staff):
    reco.auth.verify_actor.return_value = staff

    with pytest.raises(NotFoundError) as caught:
        reco.logic.recommend_courses(staff, RecommendationQuery(member_id=999))
    assert str(caught.value) == "会员不存在或不可见"
    assert summary(reco.logic.recommend_courses(staff, RecommendationQuery(member_id=103))) == [(5, 1.0), (2, 0.6667)]


# ---- 快照状态 ----

def test_query_without_snapshot_returns_empty_page_and_logs_system_error(monkeypatch):
    events = []
    monkeypatch.setattr(
        "src.services.recommendation_service.log_event", Mock(side_effect=lambda *a, **kw: events.append((a, kw))),
    )
    store = RecommendationSnapshotStore()
    assert store.take_refresh_request() is True
    auth = Mock()
    auth.verify_actor.return_value = MEMBER_100

    page = RecommendationService(auth, store).recommend_courses(Mock(), MEMBER_100, RecommendationQuery(member_id=100, top_n=5))

    assert page.items == [] and (page.total, page.page, page.page_size) == (0, 1, 5)
    assert len(events) == 1
    (level, *_), fields = events[0]
    assert level == logging.ERROR
    assert fields["operation"] == "recommendation.query" and fields["outcome"] == "failed"
    assert fields["actor_id"] == 10
    assert isinstance(fields["error"], ResourceError) and fields["error"].message == "推荐快照不可用"


def test_query_without_snapshot_survives_log_failure(monkeypatch, capsys):
    monkeypatch.setattr("src.services.recommendation_service.log_event", Mock(side_effect=OSError("private")))
    store = RecommendationSnapshotStore()
    assert store.take_refresh_request() is True
    auth = Mock()
    auth.verify_actor.return_value = MEMBER_100

    page = RecommendationService(auth, store).recommend_courses(Mock(), MEMBER_100, RecommendationQuery(member_id=100))

    assert page.items == [] and page.total == 0
    assert capsys.readouterr().err == "操作日志记录失败（recommendation.query，OSError）\n"


def test_query_with_expired_snapshot_requests_refresh_and_keeps_serving(reco, monkeypatch):
    clock_at(monkeypatch, SERVICE_CLOCK, NOW + timedelta(minutes=10))
    reco.auth.verify_actor.return_value = MEMBER_100

    page = reco.logic.recommend_courses(MEMBER_100, RecommendationQuery(member_id=100))

    assert summary(page) == [(5, 1.0), (3, 0.5), (7, 0.5)]
    assert reco.store.take_refresh_request() is True


def test_query_with_fresh_snapshot_does_not_request_refresh(reco, monkeypatch):
    clock_at(monkeypatch, SERVICE_CLOCK, NOW + timedelta(minutes=9, seconds=59))
    reco.auth.verify_actor.return_value = MEMBER_100

    reco.logic.recommend_courses(MEMBER_100, RecommendationQuery(member_id=100))

    assert reco.store.take_refresh_request() is False


# ---- 存储故障 ----

def test_query_maps_storage_failure_to_safe_error(reco, monkeypatch):
    failing = SimpleNamespace(
        member_exists=Mock(return_value=True),
        list_courses=Mock(side_effect=SQLAlchemyError("SELECT private FROM bookings")),
        list_excluded_course_ids=Mock(), list_upcoming_sessions=Mock(),
    )
    monkeypatch.setattr("src.services.recommendation_service.RecommendationRepository", lambda session: failing)

    with pytest.raises(StorageError) as caught:
        reco.logic.recommend_courses(ADMIN, RecommendationQuery(member_id=103))
    assert str(caught.value) == "读取课程推荐数据失败"
    assert isinstance(caught.value.__cause__, SQLAlchemyError)
    failing.list_excluded_course_ids.assert_not_called()


def test_logic_maps_driver_failure_and_releases_session(db):
    sessions = []

    def factory():
        session = Session(db.engine)
        sessions.append(session)
        return session

    service = Mock(spec=RecommendationService)
    service.recommend_courses.side_effect = SQLAlchemyError("private SQL data")
    logic = RecommendationLogic(factory, service, RecommendationSnapshotStore())

    with pytest.raises(StorageError) as caught:
        logic.recommend_courses(MEMBER_100, RecommendationQuery(member_id=100))
    assert str(caught.value) == "查询课程推荐失败"
    assert not sessions[0].in_transaction()
