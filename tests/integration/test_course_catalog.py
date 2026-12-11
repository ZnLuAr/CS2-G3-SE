"""在 MySQL 上验证教练、课程模板与场地管理及课次只读查询。

覆盖持久化回读、校验失败保留原值、停用前 scheduled 检查、可见范围、
名额口径、稳定分页与停用不删历史；并发停用对排课的互斥不做双线程推演，
由停用检查的锁定当前读与排课事务的锁序合同（backend.md 12.4）保证。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import sessionmaker

import src.services.course_service as course_service_module
from src.config import LogConfig
from src.errors import AuthenticationError, InvalidInputError, InvalidState, NotFoundError, PermissionDenied
from src.logic.course_logic import CourseLogic
from src.models.contracts import (
    Actor, CoachInput, CourseInput, DateWindow, NamedQuery, PageRequest, RoomInput, SessionQuery,
)
from src.services.auth_service import AuthService
from src.services.coach_service import CoachService
from src.services.course_service import CourseService
from src.services.room_service import RoomService
from tests.support.clock import utc_clock_at


ADMIN = Actor(account_id=5, role="admin", member_id=None, coach_id=None)
MEMBER = Actor(account_id=1, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=20)
OTHER_COACH = Actor(account_id=4, role="coach", member_id=None, coach_id=21)
RECEPTIONIST = Actor(account_id=6, role="receptionist", member_id=None, coach_id=None)

COACH_DATA = CoachInput(name="张教练", phone="13800000000")
COURSE_DATA = CourseInput(name="私教体验课", description="一节体验课", kind="private", duration_minutes=60)
ROOM_DATA = RoomInput(name="一号房", location="二楼")

# 会员可见性以「课次开始晚于服务当前时刻」判定；固定日期的种子课次不固定时钟，
# 用例会在种子日期过后随真实时间失效。固定时刻选在「过去的课次」（12-02）与
# 被测未来课次（12-20、12-25）之间，两侧对照断言都由种子时刻决定。
FROZEN_NOW = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def frozen_service_clock():
    """把课程服务的 datetime 固定到 FROZEN_NOW，使会员可见性断言与运行日期无关。"""
    with patch.object(course_service_module, "datetime", utc_clock_at(FROZEN_NOW)):
        yield


@pytest.fixture
def course_logic(initialized_mysql_database):
    """初始化种子数据并返回 CourseLogic。

    种子只建账号和关联：业务资源（教练/模板/场地/课次）由用例自己创建，
    保证编号由自增分配、用例之间无隐藏依赖。
    """
    engine = initialized_mysql_database
    statements = [
        """INSERT INTO accounts (id, username, password_hash, role) VALUES
           (1, 'catalog_member1', 'unused', 'member'), (2, 'catalog_member2', 'unused', 'member'),
           (3, 'catalog_coach1', 'unused', 'coach'), (4, 'catalog_coach2', 'unused', 'coach'),
           (5, 'catalog_admin', 'unused', 'admin'), (6, 'catalog_reception', 'unused', 'receptionist')""",
        "INSERT INTO members (id, name) VALUES (10, 'Member 1'), (11, 'Member 2'), (12, 'Member 3')",
        "INSERT INTO coaches (id, name) VALUES (20, 'Coach 1'), (21, 'Coach 2')",
        "INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by) VALUES (1, 10, :t, 5), (2, 11, :t, 5)",
        "INSERT INTO coach_account_links (account_id, coach_id, linked_at, linked_by) VALUES (3, 20, :t, 5), (4, 21, :t, 5)",
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement), {"t": "2026-12-01 10:00:00"})
    return CourseLogic(
        sessionmaker(bind=engine),
        CoachService(AuthService(log_config=LogConfig())),
        CourseService(AuthService(log_config=LogConfig())),
        RoomService(AuthService(log_config=LogConfig())),
    )


def _utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")


def _seed_session(engine, *, session_id, course_id=1, coach_id=20, room_id=1, status="scheduled",
                  starts_at="2026-12-20 10:00:00", ends_at="2026-12-20 11:00:00",
                  capacity=1):
    """直插一节已排课次，用于停用检查与课次查询；course_id 由调用方传入。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO course_sessions (id, course_id, coach_id, room_id, course_name, kind, "
            "starts_at, ends_at, capacity, status) "
            "VALUES (:id, :course, :coach, :room, '私教体验课', 'private', :starts, :ends, :capacity, :status)"
        ), {"id": session_id, "course": course_id, "coach": coach_id, "room": room_id,
            "starts": starts_at, "ends": ends_at, "capacity": capacity, "status": status})


def _seed_booking(engine, *, booking_id, session_id, member_id=10, status="reserved",
                  lesson_package_id=1):
    """直插一条预约，用于预约占用统计；非 reserved 状态按表约束补签到与结束时刻。

    课包默认 1（会员 10 的），其他会员传对应编号：外键要求
    (lesson_package_id, member_id) 指向该会员本人的课包。
    """
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO bookings (id, member_id, session_id, lesson_package_id, status, booked_at, "
            "checked_in_at, closed_at) "
            "VALUES (:id, :member, :session, :package, :status, :booked, :checked_in, :closed)"
        ), {"id": booking_id, "member": member_id, "session": session_id,
            "package": lesson_package_id,
            "status": status, "booked": "2026-12-01 11:00:00",
            "checked_in": None if status == "reserved" else "2026-12-01 11:01:00",
            "closed": "2026-12-01 11:02:00" if status == "completed" else None})


def _seed_package(engine):
    """建一个课包产品，并为会员 10、11、12 各建一条销售链与课包（1/2/3），
    供预约外键 (lesson_package_id, member_id) 使用。"""
    statements = [
        "INSERT INTO lesson_package_products (id, name, price, lesson_credits) VALUES (1, '体验课包', 100.00, 10)",
    ]
    for member, order, item, package in ((10, 1, 1, 1), (11, 2, 2, 2), (12, 3, 3, 3)):
        statements.extend([
            f"INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) VALUES ({order}, {member}, 'lesson_package', 100.00, :t, 5)",
            f"INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, quantity, unit_price, line_amount) VALUES ({item}, {order}, {member}, 'lesson_package', '体验课包', 1, 100.00, 100.00)",
            f"INSERT INTO lesson_package_sale_items (sale_item_id, member_id, lesson_package_product_id) VALUES ({item}, {member}, 1)",
            f"INSERT INTO lesson_packages (id, member_id, product_id, purchase_sale_item_id, name, total_lessons, remaining_lessons, reserved_lessons, valid_from) VALUES ({package}, {member}, 1, {item}, '体验课包', 10, 10, 0, '2026-12-01')",
        ])
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement), {"t": "2026-12-01 10:00:00"})


# ===== 教练 =====
def test_create_coach_persists_and_reads_back(course_logic):
    # 这些用例验证课程目录的业务规则，不测建档幂等；每次建档传入新的请求编号。
    view = course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    assert view.name == "张教练"
    assert view.phone == "13800000000"
    assert view.is_active is True
    assert view.created_at.tzinfo is timezone.utc
    assert course_logic.get_coach(ADMIN, view.id) == view


def test_update_coach_overwrites_and_invalid_input_leaves_row_unchanged(course_logic, initialized_mysql_database):
    view = course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    updated = course_logic.update_coach(ADMIN, view.id, CoachInput(name="李教练", phone=None))
    assert (updated.name, updated.phone) == ("李教练", None)
    assert course_logic.get_coach(ADMIN, view.id) == updated

    with pytest.raises(InvalidInputError):
        course_logic.update_coach(ADMIN, view.id, CoachInput(name="   ", phone=None))
    assert course_logic.get_coach(ADMIN, view.id) == updated


def test_list_coaches_stable_order_and_pagination(course_logic):
    ids = [course_logic.create_coach(ADMIN, CoachInput(name=f"教练{n}", phone=None), str(uuid.uuid4())).id for n in range(25)]
    page1 = course_logic.list_coaches(ADMIN, NamedQuery(keyword="教练", paging=PageRequest(page=1, page_size=20)))
    page2 = course_logic.list_coaches(ADMIN, NamedQuery(keyword="教练", paging=PageRequest(page=2, page_size=20)))
    assert (page1.total, page1.page_size) == (25, 20)
    assert [item.id for item in page1.items + page2.items] == sorted(ids)
    assert all(item.name.startswith("教练") for item in page1.items + page2.items)


def test_deactivate_coach_rejected_with_scheduled_session(course_logic, initialized_mysql_database):
    _seed_package(initialized_mysql_database)
    view = course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    course = course_logic.create_course(ADMIN, COURSE_DATA)
    room = course_logic.create_room(ADMIN, ROOM_DATA)
    _seed_session(initialized_mysql_database, session_id=90, course_id=course.id, coach_id=view.id, room_id=room.id)
    with pytest.raises(InvalidState, match="该教练仍有未结束课次，不能停用"):
        course_logic.set_coach_active(ADMIN, view.id, False)
    assert course_logic.get_coach(ADMIN, view.id).is_active is True
    # 结束该课次后可停用。
    with initialized_mysql_database.begin() as connection:
        connection.execute(text("UPDATE course_sessions SET status = 'completed' WHERE id = 90"))
    after = course_logic.set_coach_active(ADMIN, view.id, False)
    assert after.is_active is False


def test_deactivate_coach_keeps_history(course_logic, initialized_mysql_database):
    _seed_package(initialized_mysql_database)
    view = course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    course = course_logic.create_course(ADMIN, COURSE_DATA)
    course_logic.create_room(ADMIN, ROOM_DATA)
    _seed_session(initialized_mysql_database, session_id=91, course_id=course.id, coach_id=view.id, status="completed")
    course_logic.set_coach_active(ADMIN, view.id, False)
    with initialized_mysql_database.connect() as connection:
        row = connection.execute(
            text("SELECT is_active FROM coaches WHERE id = :id"), {"id": view.id},
        ).scalar()
    assert row == 0
    # 完成的历史课次仍可查询。
    detail = course_logic.get_session(ADMIN, 91)
    assert detail.coach.id == view.id


def test_non_admin_sees_only_active_coaches(course_logic, initialized_mysql_database):
    active = course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    inactive = course_logic.create_coach(ADMIN, CoachInput(name="停用教练", phone=None), str(uuid.uuid4()))
    course_logic.set_coach_active(ADMIN, inactive.id, False)

    # 种子里的教练 20、21 仍启用，会员列表含它们与新启用教练，不含停用教练。
    page = course_logic.list_coaches(MEMBER, NamedQuery(paging=PageRequest()))
    ids = [item.id for item in page.items]
    assert active.id in ids
    assert inactive.id not in ids
    assert page.total == 3
    with pytest.raises(NotFoundError):
        course_logic.get_coach(MEMBER, inactive.id)
    assert course_logic.get_coach(ADMIN, inactive.id).is_active is False
    with pytest.raises(PermissionDenied):
        course_logic.create_coach(MEMBER, COACH_DATA, str(uuid.uuid4()))


# ===== 课程模板 =====
def test_create_course_persists_and_validates_duration(course_logic):
    view = course_logic.create_course(ADMIN, COURSE_DATA)
    assert (view.name, view.kind, view.duration_minutes) == ("私教体验课", "private", 60)
    assert course_logic.get_course(ADMIN, view.id) == view
    for bad in (0, 151):
        with pytest.raises(InvalidInputError):
            course_logic.create_course(
                ADMIN, CourseInput(name="越界课", description=None, kind="private", duration_minutes=bad),
            )


def test_list_sessions_ignores_course_active(course_logic, initialized_mysql_database):
    _seed_package(initialized_mysql_database)
    view = course_logic.create_course(ADMIN, COURSE_DATA)
    coach = course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    room = course_logic.create_room(ADMIN, ROOM_DATA)
    _seed_session(initialized_mysql_database, session_id=92, course_id=view.id, coach_id=coach.id, room_id=room.id)
    course_logic.set_course_active(ADMIN, view.id, False)
    # 归档模板的已有课次仍可处理与查询。
    assert course_logic.get_session(ADMIN, 92).course.id == view.id
    page = course_logic.list_sessions(ADMIN, SessionQuery(paging=PageRequest()))
    assert 92 in [item.id for item in page.items]


def test_update_course_keeps_session_snapshots(course_logic, initialized_mysql_database):
    """修改模板名称与时长不改变已发布课次的快照列与起止时间。"""
    coach = course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    course = course_logic.create_course(ADMIN, COURSE_DATA)
    room = course_logic.create_room(ADMIN, ROOM_DATA)
    _seed_session(initialized_mysql_database, session_id=110, course_id=course.id, coach_id=coach.id, room_id=room.id)

    updated = course_logic.update_course(
        ADMIN, course.id, CourseInput(name="改名课", description=None, kind="private", duration_minutes=90),
    )
    assert (updated.name, updated.duration_minutes) == ("改名课", 90)

    detail = course_logic.get_session(ADMIN, 110)
    # 课次快照列不变，时长由起止差得出也不变；联查的模板资料是当前值。
    assert (detail.course_name, detail.kind, detail.duration_minutes) == ("私教体验课", "private", 60)
    assert detail.course.id == course.id and detail.course.name == "改名课"
    with initialized_mysql_database.connect() as connection:
        row = connection.execute(text(
            "SELECT course_name, kind, starts_at, ends_at FROM course_sessions WHERE id = 110"
        )).one()
    assert row.course_name == "私教体验课" and row.kind == "private"
    assert (row.starts_at, row.ends_at) == (datetime(2026, 12, 20, 10, 0), datetime(2026, 12, 20, 11, 0))


# ===== 场地 =====
def test_create_room_persists_and_reads_back(course_logic):
    view = course_logic.create_room(ADMIN, ROOM_DATA)
    assert (view.name, view.location) == ("一号房", "二楼")
    assert course_logic.get_room(ADMIN, view.id) == view
    assert course_logic.list_rooms(ADMIN, NamedQuery(paging=PageRequest())).total == 1


def test_deactivate_room_rejected_with_scheduled_session(course_logic, initialized_mysql_database):
    _seed_package(initialized_mysql_database)
    coach = course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    course = course_logic.create_course(ADMIN, COURSE_DATA)
    room = course_logic.create_room(ADMIN, ROOM_DATA)
    _seed_session(initialized_mysql_database, session_id=93, course_id=course.id, coach_id=coach.id, room_id=room.id)
    with pytest.raises(InvalidState, match="该场地仍有未结束课次，不能停用"):
        course_logic.set_room_active(ADMIN, room.id, False)
    assert course_logic.get_room(ADMIN, room.id).is_active is True


def test_deactivate_room_keeps_history(course_logic, initialized_mysql_database):
    _seed_package(initialized_mysql_database)
    coach = course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    course = course_logic.create_course(ADMIN, COURSE_DATA)
    room = course_logic.create_room(ADMIN, ROOM_DATA)
    _seed_session(initialized_mysql_database, session_id=94, course_id=course.id, coach_id=coach.id, room_id=room.id, status="completed")
    after = course_logic.set_room_active(ADMIN, room.id, False)
    assert after.is_active is False
    assert course_logic.get_session(ADMIN, 94).room.id == room.id


def test_update_room_keeps_sessions(course_logic, initialized_mysql_database):
    """修改场地名称与位置不改变该场地课次的关联与起止时间。"""
    coach = course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    course = course_logic.create_course(ADMIN, COURSE_DATA)
    room = course_logic.create_room(ADMIN, ROOM_DATA)
    _seed_session(initialized_mysql_database, session_id=111, course_id=course.id, coach_id=coach.id, room_id=room.id)

    updated = course_logic.update_room(ADMIN, room.id, RoomInput(name="二号房", location="三楼"))
    assert (updated.name, updated.location) == ("二号房", "三楼")

    detail = course_logic.get_session(ADMIN, 111)
    # 课次仍关联原场地，场地资料联查当前值。
    assert detail.room.id == room.id and detail.room.name == "二号房"
    with initialized_mysql_database.connect() as connection:
        row = connection.execute(text(
            "SELECT room_id, starts_at, ends_at FROM course_sessions WHERE id = 111"
        )).one()
    assert row.room_id == room.id
    assert (row.starts_at, row.ends_at) == (datetime(2026, 12, 20, 10, 0), datetime(2026, 12, 20, 11, 0))


# ===== 课次查询 =====
def test_list_sessions_counts_occupied_correctly(course_logic, initialized_mysql_database, frozen_service_clock):
    _seed_package(initialized_mysql_database)
    coach = course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    course = course_logic.create_course(ADMIN, COURSE_DATA)
    room = course_logic.create_room(ADMIN, ROOM_DATA)
    _seed_session(initialized_mysql_database, session_id=95, course_id=course.id, coach_id=coach.id, room_id=room.id)
    # 同一课次的预约分属不同会员（uq_booking_member_session）；completed 不计入占用。
    _seed_booking(initialized_mysql_database, booking_id=70, session_id=95, member_id=10, status="reserved", lesson_package_id=1)
    _seed_booking(initialized_mysql_database, booking_id=71, session_id=95, member_id=11, status="checked_in", lesson_package_id=2)
    _seed_booking(initialized_mysql_database, booking_id=72, session_id=95, member_id=12, status="completed", lesson_package_id=3)

    view = course_logic.get_session(ADMIN, 95)
    assert (view.capacity, view.occupied_count, view.available_count) == (1, 2, 0)
    detail = course_logic.get_session(MEMBER, 95)
    assert detail.starts_at.tzinfo is timezone.utc
    # 会员视图不含学员资料：SessionView 无 member 字段。
    assert not any("member" in field for field in vars(detail))


def test_list_sessions_orders_by_starts_at_and_id(course_logic, initialized_mysql_database):
    _seed_package(initialized_mysql_database)
    coach = course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    course = course_logic.create_course(ADMIN, COURSE_DATA)
    room = course_logic.create_room(ADMIN, ROOM_DATA)
    # 96 在 97/98 之后开始但先插入；同开始的 97/98 按编号稳定排序。
    _seed_session(initialized_mysql_database, session_id=96, course_id=course.id, coach_id=coach.id, room_id=room.id,
                  starts_at="2026-12-22 10:00:00", ends_at="2026-12-22 11:00:00")
    _seed_session(initialized_mysql_database, session_id=97, course_id=course.id, coach_id=coach.id, room_id=room.id,
                  starts_at="2026-12-21 10:00:00", ends_at="2026-12-21 11:00:00")
    _seed_session(initialized_mysql_database, session_id=98, course_id=course.id, coach_id=coach.id, room_id=room.id,
                  starts_at="2026-12-21 10:00:00", ends_at="2026-12-21 11:00:00")
    page = course_logic.list_sessions(ADMIN, SessionQuery(paging=PageRequest()))
    assert [item.id for item in page.items] == [97, 98, 96]


def test_list_sessions_member_scope_and_window_filter(
    course_logic, initialized_mysql_database, frozen_service_clock,
):
    _seed_package(initialized_mysql_database)
    course = course_logic.create_course(ADMIN, COURSE_DATA)
    room = course_logic.create_room(ADMIN, ROOM_DATA)
    # 课次排给种子里的教练 20（COACH 关联的本人教练）；未来 scheduled：会员可见；过去 scheduled：会员不可见。
    _seed_session(initialized_mysql_database, session_id=99, course_id=course.id, coach_id=20, room_id=room.id,
                  starts_at="2026-12-25 10:00:00", ends_at="2026-12-25 11:00:00")
    _seed_session(initialized_mysql_database, session_id=100, course_id=course.id, coach_id=20, room_id=room.id,
                  starts_at="2026-12-02 10:00:00", ends_at="2026-12-02 11:00:00")
    _seed_booking(initialized_mysql_database, booking_id=73, session_id=99)

    page = course_logic.list_sessions(MEMBER, SessionQuery(paging=PageRequest()))
    assert [item.id for item in page.items] == [99]
    window = DateWindow(
        start=datetime(2026, 12, 25, 0, 0, tzinfo=timezone.utc),
        end=datetime(2026, 12, 26, 0, 0, tzinfo=timezone.utc),
    )
    staff_page = course_logic.list_sessions(ADMIN, SessionQuery(window=window, paging=PageRequest()))
    assert [item.id for item in staff_page.items] == [99]
    # 会员查过去的课次详情：NotFoundError 隐藏存在性。
    with pytest.raises(NotFoundError):
        course_logic.get_session(MEMBER, 100)
    # 教练看到本人全部课次（含过去的 100），看不到他人课次。
    assert [item.id for item in course_logic.list_sessions(COACH, SessionQuery(paging=PageRequest())).items] == [100, 99]
    _seed_session(initialized_mysql_database, session_id=101, course_id=course.id, coach_id=21, room_id=room.id,
                  starts_at="2026-12-25 12:00:00", ends_at="2026-12-25 13:00:00")
    assert [item.id for item in course_logic.list_sessions(COACH, SessionQuery(paging=PageRequest())).items] == [100, 99]
    # 其他教练只见本人的 101。
    other = course_logic.list_sessions(OTHER_COACH, SessionQuery(paging=PageRequest()))
    assert [item.id for item in other.items] == [101]
    # 教练传他人 coach_id 参数被覆盖回本人范围：不泄露他人课次。
    scoped = course_logic.list_sessions(OTHER_COACH, SessionQuery(coach_id=20, paging=PageRequest()))
    assert [item.id for item in scoped.items] == [101]


def test_concurrent_deactivate_vs_schedule(course_logic, initialized_mysql_database):
    """停用与排课的锁序合同：锁定当前读不沿用先前快照，能看见已提交的新课次。

    双线程推演由排课功能承接；这里验证锁定读不沿用快照：
    同一事务先做普通读建立快照（0 条 scheduled），另一连接插入 scheduled
    课次并提交，同一事务再走停用流程（锁定教练行 + 锁定当前读检查），
    锁定读必须看见新提交的课次 → 停用抛 InvalidState。
    若检查退化为普通一致性读，本事务的快照仍认为 0 条，停用会通过，
    用例即失败——以此区分锁定读与快照读。
    """
    _seed_package(initialized_mysql_database)
    view = course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    course = course_logic.create_course(ADMIN, COURSE_DATA)
    room = course_logic.create_room(ADMIN, ROOM_DATA)
    engine = initialized_mysql_database

    coach_service = CoachService(AuthService(log_config=LogConfig()))
    factory = sessionmaker(bind=engine)
    with factory() as session:
        # 同一事务内先做普通读建立快照：此刻该教练没有 scheduled 课次。
        before = session.execute(text(
            "SELECT COUNT(*) FROM course_sessions WHERE coach_id = :coach_id AND status = 'scheduled'"
        ), {"coach_id": view.id}).scalar_one()
        assert before == 0
        # 另一连接插入 scheduled 课次并提交。
        with engine.begin() as other:
            other.execute(text(
                "INSERT INTO course_sessions (id, course_id, coach_id, room_id, course_name, kind, "
                "starts_at, ends_at, capacity, status) "
                "VALUES (102, :course, :coach, :room, '私教体验课', 'private', "
                "'2026-12-26 10:00:00', '2026-12-26 11:00:00', 1, 'scheduled')"
            ), {"course": course.id, "coach": view.id, "room": room.id})
        # 同一事务内走停用流程：锁定当前读不沿用先前快照，必须拒绝停用。
        with pytest.raises(InvalidState, match="该教练仍有未结束课次，不能停用"):
            coach_service.set_coach_active(session, ADMIN, view.id, False)


def test_disabled_account_cannot_query_catalog(course_logic, initialized_mysql_database):
    """停用账号的 Actor 被身份复核拦截，仓储不触达。"""
    course_logic.create_coach(ADMIN, COACH_DATA, str(uuid.uuid4()))
    engine = initialized_mysql_database
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE accounts SET is_active = FALSE WHERE id = 5"
        ))
    logic = CourseLogic(
        sessionmaker(bind=engine),
        CoachService(AuthService(log_config=LogConfig())),
        CourseService(AuthService(log_config=LogConfig())),
        RoomService(AuthService(log_config=LogConfig())),
    )
    stale = Actor(account_id=5, role="admin", member_id=None, coach_id=None)
    with pytest.raises(AuthenticationError):
        logic.list_coaches(stale, NamedQuery(paging=PageRequest()))
    with pytest.raises(AuthenticationError):
        logic.list_sessions(stale, SessionQuery(paging=PageRequest()))


# ===== 目录筛选与约束防线 =====
def test_catalog_keyword_escapes_like_wildcards(course_logic):
    """关键词按字面匹配，% 与 _ 不当作 LIKE 通配符。"""
    pct = course_logic.create_coach(ADMIN, CoachInput(name="百分%号教练", phone=None), str(uuid.uuid4()))
    line = course_logic.create_coach(ADMIN, CoachInput(name="百分_号教练", phone=None), str(uuid.uuid4()))
    plain = course_logic.create_coach(ADMIN, CoachInput(name="百分号教练", phone=None), str(uuid.uuid4()))

    hit_pct = course_logic.list_coaches(ADMIN, NamedQuery(keyword="百分%"))
    assert [item.id for item in hit_pct.items] == [pct.id]
    hit_line = course_logic.list_coaches(ADMIN, NamedQuery(keyword="百分_"))
    assert [item.id for item in hit_line.items] == [line.id]
    # 不含通配符的关键词只匹配字面相同的名称。
    hit_plain = course_logic.list_coaches(ADMIN, NamedQuery(keyword="百分号"))
    assert [item.id for item in hit_plain.items] == [plain.id]


def test_catalog_tables_reject_rows_violating_checks(initialized_mysql_database):
    """服务层校验之外，数据库 CHECK 约束是最终防线：非法行被拒绝且未写入。"""
    engine = initialized_mysql_database
    violations = [
        # 教练姓名为空串违反 ck_coaches_name（1～100 字）。
        "INSERT INTO coaches (name, phone) VALUES ('', NULL)",
        # 时长 151 违反 ck_courses_duration（1～150）。
        "INSERT INTO courses (name, description, kind, duration_minutes) VALUES ('越界课', NULL, 'private', 151)",
        # 位置空串违反 ck_rooms_location（1～200 字）；上界与列宽同为 200 字，
        # 超长输入会先触发列宽错误（1406）而轮不到 CHECK，故用下界验证。
        "INSERT INTO rooms (name, location) VALUES ('越界房', '')",
    ]
    for statement in violations:
        with pytest.raises((IntegrityError, OperationalError)):
            with engine.begin() as connection:
                connection.execute(text(statement))
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM coaches")).scalar_one() == 0
        assert connection.execute(text("SELECT COUNT(*) FROM courses")).scalar_one() == 0
        assert connection.execute(text("SELECT COUNT(*) FROM rooms")).scalar_one() == 0
