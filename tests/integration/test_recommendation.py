"""REC-01/REC-02：在 MySQL 结构验证快照构建与交换、冷启动兜底、实时过滤和权限。"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from src.config import LogConfig
from src.errors import AuthenticationError, InvalidInputError, NotFoundError, PermissionDenied
from src.logic.recommendation_logic import RecommendationLogic
from src.models.contracts import Actor, CourseTagInput, RecommendationQuery
from src.services.auth_service import AuthService
from src.services.recommendation_service import RecommendationService
from src.services.recommendation_snapshot import RecommendationSnapshotStore


ADMIN = Actor(account_id=1, role="admin", member_id=None, coach_id=None)
MEMBER_10 = Actor(account_id=2, role="member", member_id=10, coach_id=None)
RECEPTIONIST = Actor(account_id=3, role="receptionist", member_id=None, coach_id=None)
MEMBER_11 = Actor(account_id=4, role="member", member_id=11, coach_id=None)
COACH = Actor(account_id=5, role="coach", member_id=None, coach_id=20)
MEMBER_12 = Actor(account_id=6, role="member", member_id=12, coach_id=None)

# 历史课次：(课次编号, 会员, 课程, 距今天数)
HISTORY = [
    (1001, 10, 1, -20), (1002, 10, 2, -19), (1003, 11, 1, -18), (1004, 11, 2, -17), (1005, 11, 5, -16),
    (1006, 14, 1, -15), (1007, 14, 5, -14), (1008, 15, 1, -13), (1009, 15, 5, -12),
    (1010, 16, 1, -11), (1011, 16, 5, -10),
]
# 未来课次：(课次编号, 课程, 距今天数)；1300 已过开始时刻但仍为 scheduled。
FUTURE = [
    (1101, 1, 1), (1102, 1, 2), (1201, 2, 1), (1300, 3, -1), (1301, 3, 1), (1302, 3, 2),
    (1401, 4, 1), (1501, 5, 3), (1502, 5, 1), (1503, 5, 2), (1504, 5, 4), (1505, 5, 5),
]
COURSE_NAMES = {1: "Yoga", 2: "HIIT", 3: "Boxing", 4: "Pilates", 5: "Zumba"}


def _seed(engine):
    now = datetime.now(timezone.utc).replace(microsecond=0)

    def moment(days, hour=10):
        return (now + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)

    def naive(value):
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    statements = [
        """INSERT INTO accounts (id, username, password_hash, role) VALUES
           (1, 'rec_admin', 'unused', 'admin'), (3, 'rec_receptionist', 'unused', 'receptionist'),
           (2, 'rec_member10', 'unused', 'member'), (4, 'rec_member11', 'unused', 'member'),
           (6, 'rec_member12', 'unused', 'member'), (5, 'rec_coach', 'unused', 'coach')""",
        """INSERT INTO members (id, name) VALUES
           (10, 'Member 10'), (11, 'Member 11'), (12, 'Member 12'),
           (14, 'Member 14'), (15, 'Member 15'), (16, 'Member 16')""",
        "INSERT INTO coaches (id, name) VALUES (20, 'Coach 20')",
        "INSERT INTO rooms (id, name) VALUES (1, 'Room 1'), (2, 'Room 2')",
        """INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by)
           VALUES (2, 10, '2026-11-01 10:00:00', 1), (4, 11, '2026-11-01 10:00:00', 1),
                  (6, 12, '2026-11-01 10:00:00', 1)""",
        """INSERT INTO coach_account_links (account_id, coach_id, linked_at, linked_by)
           VALUES (5, 20, '2026-11-01 10:00:00', 1)""",
        """INSERT INTO courses (id, name, duration_minutes, is_active) VALUES
           (1, 'Yoga', 60, TRUE), (2, 'HIIT', 45, TRUE), (3, 'Boxing', 45, TRUE),
           (4, 'Pilates', 50, FALSE), (5, 'Zumba', 45, TRUE)""",
        """INSERT INTO course_tags (course_id, tag) VALUES
           (1, 'calm'), (1, 'stretch'), (2, 'hiit'), (2, 'cardio'), (3, 'hiit'), (4, 'stretch')""",
        "INSERT INTO lesson_package_products (id, name, price, lesson_credits) VALUES (1, 'Rec lessons', 100.00, 50)",
    ]
    executed = [(text(statement), None) for statement in statements]
    for member_id in (10, 11, 12, 14, 15, 16):
        parameter = dict(id=member_id, member_id=member_id, now=naive(now))
        executed += [
            (text("INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
                  "VALUES (:id, :member_id, 'lesson_package', 100.00, :now, 1)"), parameter),
            (text("INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, quantity, unit_price, "
                  "line_amount) VALUES (:id, :id, :member_id, 'lesson_package', 'Rec lessons', 1, 100.00, 100.00)"),
             parameter),
            (text("INSERT INTO lesson_package_sale_items (sale_item_id, member_id, lesson_package_product_id) "
                  "VALUES (:id, :member_id, 1)"), parameter),
            (text("INSERT INTO lesson_packages (id, member_id, product_id, purchase_sale_item_id, name, total_lessons, "
                  "remaining_lessons, reserved_lessons, valid_from) "
                  "VALUES (:id, :member_id, 1, :id, 'Rec lessons', 50, 50, 0, '2026-01-01')"), parameter),
        ]

    def session_statement(session_id, course_id, days, status):
        return text(
            "INSERT INTO course_sessions (id, course_id, coach_id, room_id, course_name, kind, starts_at, ends_at, "
            "capacity, status) VALUES (:id, :course_id, 20, :room_id, :name, 'private', :start, :end, 1, :status)"
        ), dict(id=session_id, course_id=course_id, room_id=1 + session_id % 2, name=COURSE_NAMES[course_id],
                start=naive(moment(days)), end=naive(moment(days, 11)), status=status)

    for session_id, _member_id, course_id, days in HISTORY:
        executed.append(session_statement(session_id, course_id, days, "completed"))
    for session_id, course_id, days in FUTURE:
        executed.append(session_statement(session_id, course_id, days, "scheduled"))
    for session_id, member_id, _course_id, days in HISTORY:
        executed.append((
            text("INSERT INTO bookings (id, member_id, session_id, lesson_package_id, status, booked_at, "
                 "checked_in_at, closed_at) VALUES (:id, :member_id, :session_id, :member_id, 'completed', :booked, "
                 ":start, :end)"),
            dict(id=session_id, member_id=member_id, session_id=session_id, booked=naive(moment(days - 1)),
                 start=naive(moment(days)), end=naive(moment(days, 11))),
        ))
    # 会员 11 预约了 Boxing 1301 和 Zumba 1504（容量 1，均已满）；会员 12 预约了 Yoga 1102，并在 HIIT 1201 候补。
    executed.append((
        text("INSERT INTO bookings (id, member_id, session_id, lesson_package_id, status, booked_at) VALUES "
             "(1301, 11, 1301, 11, 'reserved', :now), (1504, 11, 1504, 11, 'reserved', :now), "
             "(1102, 12, 1102, 12, 'reserved', :now)"),
        dict(now=naive(now - timedelta(hours=1))),
    ))
    executed.append((
        text("INSERT INTO waitlist_entries (member_id, session_id, lesson_package_id, status, joined_at) "
             "VALUES (12, 1201, 12, 'waiting', :now)"),
        dict(now=naive(now - timedelta(hours=1))),
    ))
    with engine.begin() as connection:
        for statement, parameter in executed:
            connection.execute(statement, parameter)
    return now


@pytest.fixture
def recommendation(initialized_mysql_database):
    engine = initialized_mysql_database
    now = _seed(engine)
    store = RecommendationSnapshotStore()
    assert store.take_refresh_request() is True
    service = RecommendationService(AuthService(log_config=LogConfig()), store)
    logic = RecommendationLogic(sessionmaker(bind=engine), service, store)
    return logic, store, now


def test_refresh_builds_snapshot_from_mysql_and_consumes_request(recommendation):
    logic, store, now = recommendation
    assert store.current() is None

    logic.refresh_snapshot()

    first = store.current()
    assert first.generated_at.tzinfo is timezone.utc
    assert now <= first.generated_at <= datetime.now(timezone.utc)
    assert dict(first.member_weights) == {
        10: ((1, 1.0), (2, 1.0)), 11: ((1, 1.0), (2, 1.0), (5, 1.0)), 14: ((1, 1.0), (5, 1.0)),
        15: ((1, 1.0), (5, 1.0)), 16: ((1, 1.0), (5, 1.0)),
    }
    assert {course_id: dict(row) for course_id, row in first.cooccurrence.items()} == {
        1: {1: 5, 2: 2, 5: 4}, 2: {1: 2, 2: 2, 5: 1}, 5: {1: 4, 2: 1, 5: 4},
    }
    assert dict(first.popularity) == {1: 5, 2: 2, 5: 4}
    assert dict(first.course_tags) == {
        1: ("calm", "stretch"), 2: ("cardio", "hiit"), 3: ("hiit",), 4: ("stretch",),
    }
    assert store.take_refresh_request() is False

    logic.refresh_snapshot()
    assert store.current() is first


def test_tag_change_refreshes_snapshot_and_inactive_course_keeps_tags(recommendation, initialized_mysql_database):
    logic, store, _ = recommendation
    logic.refresh_snapshot()
    built = store.current()
    logic.add_course_tag(ADMIN, CourseTagInput(course_id=5, tag="dance"))

    logic.refresh_snapshot()

    snapshot = store.current()
    assert snapshot is not built and snapshot.course_tags[5] == ("dance",)
    with initialized_mysql_database.begin() as connection:
        connection.execute(text("UPDATE courses SET is_active = 0 WHERE id = 1"))
    store.request_refresh()
    logic.refresh_snapshot()
    refreshed = store.current()
    assert refreshed is not snapshot
    assert refreshed.course_tags[1] == ("calm", "stretch")
    assert refreshed.member_weights[10] == ((1, 1.0), (2, 1.0))


def _summary(page):
    return [(item.course_id, item.score) for item in page.items]


def test_recommend_ranks_courses_and_attaches_available_sessions(recommendation):
    logic, _, now = recommendation
    logic.refresh_snapshot()

    page = logic.recommend_courses(MEMBER_10, RecommendationQuery(member_id=10))

    # 会员 10 上过 Yoga、HIIT：Zumba 以共现排第一，Boxing 以标签相近排第二；没有信号的 Pilates 不出现。
    assert (page.page, page.page_size, page.total) == (1, 3, 2)
    assert _summary(page) == [(5, 1.0), (3, 0.5)]
    assert [item.reason for item in page.items] == [
        "常上《Yoga》的会员也约了《Zumba》", "与您上过的课程标签相近（hiit）",
    ]
    zumba = page.items[0].upcoming_sessions
    # 1504 已被预约满不附带；其余按开始时刻升序，最多 3 个。
    assert [view.id for view in zumba] == [1502, 1503, 1501]
    first = zumba[0]
    assert (first.course.id, first.course.name, first.coach.id, first.room.id) == (5, "Zumba", 20, 1)
    assert (first.capacity, first.occupied_count, first.available_count, first.status) == (1, 0, 1, "scheduled")
    assert first.starts_at == (now + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    assert first.ends_at == first.starts_at + timedelta(hours=1)
    assert [view.id for view in page.items[1].upcoming_sessions] == [1302]


def test_recommend_top_n_limits_items_but_total_counts_candidates(recommendation):
    logic, _, _ = recommendation
    logic.refresh_snapshot()

    page = logic.recommend_courses(MEMBER_10, RecommendationQuery(member_id=10, top_n=1))

    assert _summary(page) == [(5, 1.0)]
    assert (page.total, page.page, page.page_size) == (2, 1, 1)


def test_recommend_excludes_reserved_and_waitlisted_courses_without_refresh(recommendation, initialized_mysql_database):
    logic, store, now = recommendation
    logic.refresh_snapshot()
    # 会员 11 上过 Yoga、HIIT、Zumba，又预约了 Boxing 1301 和 Zumba 1504：按课程整体排除后没有可推荐课程。
    page = logic.recommend_courses(MEMBER_11, RecommendationQuery(member_id=11))
    assert _summary(page) == [] and (page.total, page.page_size) == (0, 3)
    # 会员 12 没有历史：按热门程度推荐；已预约的 Yoga 和候补中的 HIIT 被排除。
    cold = logic.recommend_courses(MEMBER_12, RecommendationQuery(member_id=12))
    assert _summary(cold) == [(5, 1.0)] and cold.items[0].reason == "4 位会员已完成的热门课程"

    with initialized_mysql_database.begin() as connection:
        connection.execute(text(
            "INSERT INTO bookings (id, member_id, session_id, lesson_package_id, status, booked_at) "
            "VALUES (1302, 10, 1302, 10, 'reserved', :now)"
        ), {"now": now.replace(tzinfo=None)})

    # 快照未变，但会员 10 刚预约的 Boxing 1302 立即从推荐中消失。
    assert _summary(logic.recommend_courses(MEMBER_10, RecommendationQuery(member_id=10))) == [(5, 1.0)]
    assert store.take_refresh_request() is False


def test_recommend_without_snapshot_returns_empty_page(recommendation):
    logic, store, _ = recommendation

    page = logic.recommend_courses(MEMBER_10, RecommendationQuery(member_id=10))

    assert store.current() is None
    assert page.items == [] and (page.total, page.page, page.page_size) == (0, 1, 3)


def test_recommend_enforces_roles_and_target_member(recommendation):
    logic, _, _ = recommendation
    logic.refresh_snapshot()

    with pytest.raises(PermissionDenied):
        logic.recommend_courses(COACH, RecommendationQuery(member_id=10))
    with pytest.raises(AuthenticationError):
        logic.recommend_courses(Actor(account_id=2, role="member", member_id=11, coach_id=None),
                                RecommendationQuery(member_id=11))
    with pytest.raises(NotFoundError):
        logic.recommend_courses(MEMBER_10, RecommendationQuery(member_id=11))
    for staff in (RECEPTIONIST, ADMIN):
        with pytest.raises(NotFoundError):
            logic.recommend_courses(staff, RecommendationQuery(member_id=999))
    assert _summary(logic.recommend_courses(RECEPTIONIST, RecommendationQuery(member_id=12))) == [(5, 1.0)]
    assert _summary(logic.recommend_courses(ADMIN, RecommendationQuery(member_id=10, top_n=20))) == [(5, 1.0), (3, 0.5)]


@pytest.mark.parametrize("query", [
    RecommendationQuery(member_id=0), RecommendationQuery(member_id=10, top_n=0),
    RecommendationQuery(member_id=10, top_n=21), "member_id=10",
])
def test_recommend_rejects_invalid_query_before_database_access(recommendation, query):
    logic, _, _ = recommendation

    with pytest.raises(InvalidInputError):
        logic.recommend_courses(MEMBER_10, query)
