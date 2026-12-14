"""TAG-01/02/03：在 MySQL 结构验证标签持久化、唯一键冲突、幂等删除、授权与课程行锁。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timezone
from threading import Barrier

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from src.config import LogConfig
from src.db.recommendation_repo import RecommendationRepository
from src.errors import AuthenticationError, ConflictError, InvalidInputError, NotFoundError, PermissionDenied
from src.logic.recommendation_logic import RecommendationLogic
from src.models.contracts import Actor, CourseTagInput, PageRequest
from src.services.auth_service import AuthService
from src.services.recommendation_service import RecommendationService
from src.services.recommendation_snapshot import RecommendationSnapshotStore


ADMIN = Actor(account_id=1, role="admin", member_id=None, coach_id=None)
OTHER_ADMIN = Actor(account_id=5, role="admin", member_id=None, coach_id=None)
MEMBER = Actor(account_id=2, role="member", member_id=10, coach_id=None)
RECEPTIONIST = Actor(account_id=3, role="receptionist", member_id=None, coach_id=None)
COACH = Actor(account_id=4, role="coach", member_id=None, coach_id=20)
FORGED_ADMIN = Actor(account_id=2, role="admin", member_id=None, coach_id=None)


@pytest.fixture
def tags(initialized_mysql_database):
    engine = initialized_mysql_database
    statements = [
        """INSERT INTO accounts (id, username, password_hash, role) VALUES
           (1, 'tag_admin1', 'unused', 'admin'), (5, 'tag_admin2', 'unused', 'admin'),
           (2, 'tag_member', 'unused', 'member'), (3, 'tag_receptionist', 'unused', 'receptionist'),
           (4, 'tag_coach', 'unused', 'coach')""",
        "INSERT INTO members (id, name) VALUES (10, 'Tag member')",
        "INSERT INTO coaches (id, name) VALUES (20, 'Tag coach')",
        """INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by)
           VALUES (2, 10, '2026-11-01 10:00:00', 1)""",
        """INSERT INTO coach_account_links (account_id, coach_id, linked_at, linked_by)
           VALUES (4, 20, '2026-11-01 10:00:00', 1)""",
        "INSERT INTO courses (id, name, duration_minutes) VALUES (1, 'Yoga', 60), (2, 'HIIT', 45)",
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
    store = RecommendationSnapshotStore()
    assert store.take_refresh_request() is True
    service = RecommendationService(AuthService(log_config=LogConfig()), store)
    return RecommendationLogic(sessionmaker(bind=engine), service, store), store


def tag_rows(engine):
    with engine.connect() as connection:
        return connection.execute(text("SELECT course_id, tag FROM course_tags ORDER BY id")).all()


def test_add_returns_persisted_view_and_lists_for_every_role(initialized_mysql_database, tags):
    logic, store = tags
    added = logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="  yoga "))
    assert (added.course_id, added.tag) == (1, "yoga")
    assert added.created_at.tzinfo is timezone.utc
    assert store.take_refresh_request() is True
    assert tag_rows(initialized_mysql_database) == [(1, "yoga")]
    for actor in (ADMIN, MEMBER, RECEPTIONIST, COACH):
        page = logic.list_course_tags(actor, 1, PageRequest())
        assert (page.total, page.page, page.page_size) == (1, 1, 20)
        assert page.items == [added]
    assert logic.list_course_tags(ADMIN, 2, PageRequest()).total == 0


def test_duplicate_conflicts_and_keeps_original_record(initialized_mysql_database, tags):
    logic, store = tags
    original = logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    store.take_refresh_request()
    with pytest.raises(ConflictError, match="该课程已存在相同标签"):
        logic.add_course_tag(OTHER_ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    assert store.take_refresh_request() is False
    assert tag_rows(initialized_mysql_database) == [(1, "yoga")]
    assert logic.list_course_tags(MEMBER, 1, PageRequest()).items == [original]
    # 同一标签可以挂到另一门课程上。
    assert logic.add_course_tag(ADMIN, CourseTagInput(course_id=2, tag="yoga")).course_id == 2


def test_duplicate_is_raised_by_unique_key_after_course_lock(initialized_mysql_database, tags):
    logic, _ = tags
    logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    with Session(initialized_mysql_database) as session, pytest.raises(ConflictError) as duplicate:
        RecommendationRepository(session).add_tag(CourseTagInput(course_id=1, tag="yoga"))
    assert isinstance(duplicate.value.__cause__, IntegrityError)
    assert duplicate.value.__cause__.orig.args[0] == 1062
    session.rollback()


def test_concurrent_duplicate_adds_leave_one_record(initialized_mysql_database, tags):
    logic, _ = tags
    barrier = Barrier(2)

    def attempt(actor):
        barrier.wait(timeout=10)
        try:
            return "added", logic.add_course_tag(actor, CourseTagInput(course_id=1, tag="yoga"))
        except ConflictError:
            return "conflict", None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, (ADMIN, OTHER_ADMIN)))
    assert sorted(kind for kind, _ in results) == ["added", "conflict"]
    assert [view for kind, view in results if view is not None] == logic.list_course_tags(
        MEMBER, 1, PageRequest()).items
    assert tag_rows(initialized_mysql_database) == [(1, "yoga")]


def test_removal_is_idempotent_and_reports_whether_deleted(initialized_mysql_database, tags):
    logic, store = tags
    logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="stretch"))
    store.take_refresh_request()

    removed = logic.remove_course_tag(OTHER_ADMIN, 1, " yoga ")
    assert (removed.course_id, removed.tag, removed.removed) == (1, "yoga", True)
    assert store.take_refresh_request() is True
    for _ in range(2):
        repeated = logic.remove_course_tag(OTHER_ADMIN, 1, "yoga")
        assert (repeated.course_id, repeated.tag, repeated.removed) == (1, "yoga", False)
    assert store.take_refresh_request() is False
    assert tag_rows(initialized_mysql_database) == [(1, "stretch")]


def test_non_admin_and_forged_actors_cannot_maintain_tags(initialized_mysql_database, tags):
    logic, _ = tags
    for actor in (MEMBER, RECEPTIONIST, COACH):
        with pytest.raises(PermissionDenied, match="只有管理员可以维护课程标签"):
            logic.add_course_tag(actor, CourseTagInput(course_id=1, tag="yoga"))
        with pytest.raises(PermissionDenied, match="只有管理员可以维护课程标签"):
            logic.remove_course_tag(actor, 1, "yoga")
    with pytest.raises(AuthenticationError, match="当前登录身份已失效"):
        logic.add_course_tag(FORGED_ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    assert tag_rows(initialized_mysql_database) == []


def test_invalid_input_and_unknown_course_leave_no_record(initialized_mysql_database, tags):
    logic, _ = tags
    with pytest.raises(InvalidInputError):
        logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="Yoga"))
    with pytest.raises(InvalidInputError):
        logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="瑜伽"))
    with pytest.raises(NotFoundError, match="课程不存在"):
        logic.add_course_tag(ADMIN, CourseTagInput(course_id=999, tag="yoga"))
    with pytest.raises(NotFoundError, match="课程不存在"):
        logic.remove_course_tag(ADMIN, 999, "yoga")
    with pytest.raises(NotFoundError, match="课程不存在"):
        logic.list_course_tags(ADMIN, 999, PageRequest())
    assert tag_rows(initialized_mysql_database) == []


def test_deactivated_admin_loses_tag_maintenance(initialized_mysql_database, tags):
    logic, _ = tags
    added = logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="yoga"))
    with initialized_mysql_database.begin() as connection:
        connection.execute(text("UPDATE accounts SET is_active = 0 WHERE id = 1"))
    with pytest.raises(AuthenticationError, match="当前登录身份已失效"):
        logic.add_course_tag(ADMIN, CourseTagInput(course_id=1, tag="stretch"))
    assert logic.list_course_tags(OTHER_ADMIN, 1, PageRequest()).items == [added]


def test_tag_format_and_course_foreign_key_are_enforced_by_database(initialized_mysql_database, tags):
    engine = initialized_mysql_database
    with pytest.raises(SQLAlchemyError) as invalid:
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO course_tags (course_id, tag) VALUES (1, 'Yoga')"))
    assert not isinstance(invalid.value, IntegrityError)
    assert invalid.value.orig.args[0] == 3819
    with pytest.raises(IntegrityError) as missing:
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO course_tags (course_id, tag) VALUES (999, 'yoga')"))
    assert missing.value.orig.args[0] == 1452
    assert tag_rows(engine) == []


def test_course_lock_blocks_another_writer_until_transaction_ends(initialized_mysql_database, tags):
    engine = initialized_mysql_database
    with Session(engine) as first, Session(engine) as second:
        second.execute(text("SET SESSION innodb_lock_wait_timeout = 1"))
        assert RecommendationRepository(first).lock_course(1).id == 1
        with pytest.raises(OperationalError) as error:
            RecommendationRepository(second).lock_course(1)
        assert error.value.orig.args[0] == 1205
        second.rollback()
        first.rollback()
        assert RecommendationRepository(second).lock_course(1).name == "Yoga"
