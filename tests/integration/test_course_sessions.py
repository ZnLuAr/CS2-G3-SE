"""在 MySQL 上验证排课、按请求编号核实与结束课次。

覆盖 INSERT 落行与操作记录、真实 SQL 的撞期与相邻窗口、模板时长复核、
不同教练与场地并发排课互不挡道、同一请求编号与重叠排课的并发推演、
排课与停用教练的串行化、停用资源拒绝、快照独立性、结束课次的结算前置
与幂等并发、核实可见性、取消课次不再挡期与课表占用口径（与课表查询一致）。
"""

from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from src.config import LogConfig
from src.db.course_repo import CoachRepository, SessionRepository
from src.errors import InvalidInputError, InvalidState, NotFoundError, ScheduleConflict
from src.logic.course_logic import CourseLogic
from src.models.contracts import (
    Actor, CoachInput, CoachView, CourseInput, RoomInput, SessionInput, SessionView,
)
from src.services.auth_service import AuthService
from src.services.coach_service import CoachService
from src.services.course_service import CourseService
from src.services.room_service import RoomService

ADMIN = Actor(account_id=5, role="admin", member_id=None, coach_id=None)
ADMIN2 = Actor(account_id=7, role="admin", member_id=None, coach_id=None)
MEMBER = Actor(account_id=1, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=20)
RECEPTIONIST = Actor(account_id=6, role="receptionist", member_id=None, coach_id=None)

COURSE_DATA = CourseInput(name="私教体验课", description=None, kind="private", duration_minutes=60)
ROOM_DATA = RoomInput(name="一号房", location="二楼")

# 排课窗口取相对当前时刻的未来日期，避开「开始时刻已到，不能再排该课次」的边界：导入时取
# 一次「十四天后的 10:00」（UTC），_session_data 的各课次与 _seed_session 的默认窗口都由它推出。
DAY = (datetime.now(timezone.utc) + timedelta(days=14)).replace(
    hour=10, minute=0, second=0, microsecond=0,
)


@pytest.fixture
def course_logic(initialized_mysql_database):
    """初始化种子数据并返回 CourseLogic。

    种子建账号（含第二个管理员）、会员、教练 20/21 与关联；模板、场地与课次
    由用例创建，教练用种子编号 20 供本课教练角色（账号 3）判定权限。
    """
    engine = initialized_mysql_database
    statements = [
        """INSERT INTO accounts (id, username, password_hash, role) VALUES
           (1, 'session_member1', 'unused', 'member'), (2, 'session_member2', 'unused', 'member'),
           (3, 'session_coach1', 'unused', 'coach'), (4, 'session_coach2', 'unused', 'coach'),
           (5, 'session_admin', 'unused', 'admin'), (6, 'session_reception', 'unused', 'receptionist'),
           (7, 'session_admin2', 'unused', 'admin')""",
        "INSERT INTO members (id, name) VALUES (10, 'Member 1'), (11, 'Member 2'), (12, 'Member 3')",
        "INSERT INTO coaches (id, name) VALUES (20, 'Coach 1'), (21, 'Coach 2')",
        "INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by) VALUES (1, 10, :t, 5), (2, 11, :t, 5)",
        "INSERT INTO coach_account_links (account_id, coach_id, linked_at, linked_by) VALUES (3, 20, :t, 5), (4, 21, :t, 5)",
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement), {"t": "2026-12-01 10:00:00"})
    return _logic(engine)


def _logic(engine) -> CourseLogic:
    return CourseLogic(
        sessionmaker(bind=engine),
        CoachService(AuthService(log_config=LogConfig())),
        CourseService(AuthService(log_config=LogConfig())),
        RoomService(AuthService(log_config=LogConfig())),
    )


def _catalog(logic):
    """创建模板与场地，返回 (course, coach_id=20, room)。教练用种子的 20 号。"""
    course = logic.create_course(ADMIN, COURSE_DATA)
    room = logic.create_room(ADMIN, ROOM_DATA)
    return course, 20, room


def _session_data(course_id, coach_id, room_id, *, start_hour=10, start_minute=0, minutes=60):
    starts_at = DAY.replace(hour=start_hour, minute=start_minute)
    return SessionInput(course_id=course_id, coach_id=coach_id, room_id=room_id,
                        starts_at=starts_at, ends_at=starts_at + timedelta(minutes=minutes))


def _row(engine, statement, params=None):
    with engine.connect() as connection:
        return connection.execute(text(statement), params or {}).mappings().one()


def _scalar(engine, statement, params=None):
    with engine.connect() as connection:
        return connection.execute(text(statement), params or {}).scalar_one()


def _seed_session(engine, *, session_id, course_id, coach_id=20, room_id, status="scheduled",
                  starts_at=DAY.strftime("%Y-%m-%d %H:%M:%S"),
                  ends_at=(DAY + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"), capacity=1):
    """直插一节已排课次；结束课次用例传过去时刻，冲突用例传取消状态。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO course_sessions (id, course_id, coach_id, room_id, course_name, kind, "
            "starts_at, ends_at, capacity, status) "
            "VALUES (:id, :course, :coach, :room, '私教体验课', 'private', :starts, :ends, :capacity, :status)"
        ), {"id": session_id, "course": course_id, "coach": coach_id, "room": room_id,
            "starts": starts_at, "ends": ends_at, "capacity": capacity, "status": status})


def _past_window() -> tuple[str, str]:
    """返回一段已结束的 UTC 时刻串（25～26 小时前），结束课次用例取该窗口。"""
    end = datetime.now(timezone.utc) - timedelta(hours=25)
    start = end - timedelta(hours=1)
    return start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S")


def _seed_booking(engine, *, booking_id, session_id, member_id=10, status="reserved",
                  lesson_package_id=1):
    """直插一条预约；按表 CHECK 补齐签到与结束时刻（no_show/cancelled 有 closed 无签到）。"""
    closed = "2026-12-01 11:02:00" if status in {"completed", "cancelled", "no_show"} else None
    checked_in = None if status in {"reserved", "cancelled", "no_show"} else "2026-12-01 09:30:00"
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO bookings (id, member_id, session_id, lesson_package_id, status, booked_at, "
            "checked_in_at, closed_at) "
            "VALUES (:id, :member, :session, :package, :status, :booked, :checked_in, :closed)"
        ), {"id": booking_id, "member": member_id, "session": session_id,
            "package": lesson_package_id, "status": status, "booked": "2026-12-01 09:00:00",
            "checked_in": checked_in, "closed": closed})


def _seed_package(engine):
    """建一个课包产品，并为会员 10、11、12 各建一条销售链与课包（1/2/3）。"""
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


def _run_concurrent(work_a, work_b):
    """双线程同时开工；屏障与结果收集都带 60 秒超时，异常按 (状态, 值) 收集。"""
    barrier = threading.Barrier(2)

    def _run(work):
        barrier.wait(timeout=60)
        try:
            return ("ok", work())
        except Exception as exc:  # 用例内收集任意业务或数据库异常再分类断言
            return ("error", exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(_run, work_a), pool.submit(_run, work_b)]
        return [future.result(timeout=60) for future in futures]


# ===== 排课：落行与约束 =====
def test_create_session_writes_row_and_operation_record(course_logic, initialized_mysql_database):
    logic = course_logic
    engine = initialized_mysql_database
    course, coach_id, room = _catalog(logic)
    data = _session_data(course.id, coach_id, room.id)
    request_id = str(uuid.uuid4())

    view = logic.create_session(ADMIN, data, request_id)

    # SessionView 由三表联查与占用子查询组装。
    assert (view.course_name, view.kind, view.capacity) == ("私教体验课", "private", 1)
    assert (view.occupied_count, view.available_count, view.status) == (0, 1, "scheduled")
    assert view.coach.id == coach_id and view.room.id == room.id
    assert view.starts_at.tzinfo is timezone.utc

    row = _row(engine, "SELECT course_name, kind, capacity, status, starts_at, ends_at "
                       "FROM course_sessions WHERE id = :id", {"id": view.id})
    assert (row.course_name, row.kind, row.capacity, row.status) == ("私教体验课", "private", 1, "scheduled")
    # DATETIME(6) 存无时区 UTC 值，写入前由服务换算。
    assert row.starts_at == data.starts_at.astimezone(timezone.utc).replace(tzinfo=None)
    assert row.ends_at == data.ends_at.astimezone(timezone.utc).replace(tzinfo=None)
    op = _row(engine, "SELECT actor_id, operation, payload_hash, result_id "
                      "FROM operation_records WHERE request_id = :rid", {"rid": request_id})
    assert (op.actor_id, op.operation, op.result_id) == (ADMIN.account_id, "create_session", view.id)
    assert op.payload_hash == op.payload_hash.lower() and len(op.payload_hash) == 64


def test_create_session_conflict_and_adjacent_windows(course_logic, initialized_mysql_database):
    logic = course_logic
    engine = initialized_mysql_database
    course, coach_id, room = _catalog(logic)
    other_coach = logic.create_coach(ADMIN, CoachInput(name="李教练", phone=None), str(uuid.uuid4()))
    other_room = logic.create_room(ADMIN, RoomInput(name="二号房", location=None))

    first = logic.create_session(ADMIN, _session_data(course.id, coach_id, room.id), str(uuid.uuid4()))
    # 相邻窗口可排：11:00–12:00 与 10:00–11:00 共享端点但不重叠。
    adjacent = logic.create_session(
        ADMIN, _session_data(course.id, coach_id, room.id, start_hour=11), str(uuid.uuid4()))
    assert first.id != adjacent.id
    # 半开区间 [starts, ends)：10:30–11:30 与第一节重叠。
    with pytest.raises(ScheduleConflict, match="教练或场地在该时段已有课次"):
        logic.create_session(
            ADMIN, _session_data(course.id, coach_id, room.id, start_minute=30), str(uuid.uuid4()))
    # 同场地不同教练：撞的是场地。
    with pytest.raises(ScheduleConflict):
        logic.create_session(
            ADMIN, _session_data(course.id, other_coach.id, room.id), str(uuid.uuid4()))
    # 同教练不同场地：撞的是教练。
    with pytest.raises(ScheduleConflict):
        logic.create_session(
            ADMIN, _session_data(course.id, coach_id, other_room.id), str(uuid.uuid4()))
    assert _scalar(engine, "SELECT COUNT(*) FROM course_sessions") == 2


def test_create_session_rejects_when_time_gap_differs_from_course(course_logic, initialized_mysql_database):
    logic = course_logic
    engine = initialized_mysql_database
    course, coach_id, room = _catalog(logic)
    starts_at = DAY.replace(hour=13)
    # 非整分钟差在输入校验就被拒绝，消息与锁内复核不同。
    bad_gap = SessionInput(course_id=course.id, coach_id=coach_id, room_id=room.id,
                           starts_at=starts_at, ends_at=starts_at + timedelta(minutes=60, seconds=1))
    with pytest.raises(InvalidInputError, match="起止时间差必须是整分钟"):
        logic.create_session(ADMIN, bad_gap, str(uuid.uuid4()))
    # 整分钟但不等于模板时长，通过输入校验后在锁内以模板时长复核拒绝。
    data = SessionInput(course_id=course.id, coach_id=coach_id, room_id=room.id,
                        starts_at=starts_at, ends_at=starts_at + timedelta(minutes=90))
    with pytest.raises(InvalidInputError, match="起止时间差必须等于模板时长"):
        logic.create_session(ADMIN, data, str(uuid.uuid4()))
    assert _scalar(engine, "SELECT COUNT(*) FROM course_sessions") == 0


def test_create_session_inactive_resources_rejected(course_logic, initialized_mysql_database):
    logic = course_logic
    engine = initialized_mysql_database
    course, coach_id, room = _catalog(logic)
    cases = [
        ("课程模板已停用，不能排课",
         lambda: logic.set_course_active(ADMIN, course.id, False),
         lambda: logic.set_course_active(ADMIN, course.id, True)),
        ("教练已停用，不能排课",
         lambda: logic.set_coach_active(ADMIN, coach_id, False),
         lambda: logic.set_coach_active(ADMIN, coach_id, True)),
        ("场地已停用，不能排课",
         lambda: logic.set_room_active(ADMIN, room.id, False),
         lambda: logic.set_room_active(ADMIN, room.id, True)),
    ]
    for message, disable, enable in cases:
        disable()
        data = _session_data(course.id, coach_id, room.id)
        with pytest.raises(InvalidState, match=message):
            logic.create_session(ADMIN, data, str(uuid.uuid4()))
        enable()
        assert _scalar(engine, "SELECT COUNT(*) FROM course_sessions") == 0


def test_course_rename_keeps_session_snapshot(course_logic, initialized_mysql_database):
    logic = course_logic
    engine = initialized_mysql_database
    course, coach_id, room = _catalog(logic)
    view = logic.create_session(ADMIN, _session_data(course.id, coach_id, room.id), str(uuid.uuid4()))

    logic.update_course(
        ADMIN, course.id, CourseInput(name="改名课", description=None, kind="private", duration_minutes=90))

    detail = logic.get_session(ADMIN, view.id)
    # 快照列与派生时长不变；联查出的模板资料是当前值。
    assert (detail.course_name, detail.kind, detail.duration_minutes) == ("私教体验课", "private", 60)
    assert detail.course.id == course.id and detail.course.name == "改名课"
    row = _row(engine, "SELECT course_name, kind FROM course_sessions WHERE id = :id", {"id": view.id})
    assert (row.course_name, row.kind) == ("私教体验课", "private")


def test_has_conflict_ignores_cancelled_sessions(course_logic, initialized_mysql_database):
    logic = course_logic
    course, coach_id, room = _catalog(logic)
    _seed_session(initialized_mysql_database, session_id=220, course_id=course.id,
                  coach_id=coach_id, room_id=room.id, status="cancelled")
    # 同教练同场地的同窗口：取消的课次不挡期，可再排。
    view = logic.create_session(ADMIN, _session_data(course.id, coach_id, room.id), str(uuid.uuid4()))
    assert view.status == "scheduled"


# ===== 排课：并发 =====
def test_concurrent_create_session_disjoint_resources_both_succeed(
    course_logic, initialized_mysql_database, monkeypatch,
):
    """不同教练与场地的并发排课互不挡道，双方都成功。

    被测的锁路径：按「教练或场地时段重叠」的非主键条件做锁定读可能不命中
    任何行，InnoDB 退而在扫描范围上加间隙锁；两个不相交事务的间隙锁互相
    兼容，随后各自的插入落入对方间隙被挡。屏障包装 SessionRepository.has_conflict，
    双方都持间隙锁、都未写入时在第二个 Barrier 会合，此后插入互挡，其中一个
    事务收到 1213 由 Logic 内重试成功。去掉 Logic._create_session_once 里
    1213 的重试条件后，该事务转成 StorageError("排课失败")，用例失败。
    第二次 1213 是用例自己造出来的竞态：屏障让双方都持有很宽的间隙锁，败者
    回滚后立刻重试时，胜者可能还停在二级索引的插入阶段，败者重试的锁定读
    又在相邻间隙上加锁，双方再次互挡；因此同一线程第二次及以后取会话前先
    等对方线程结束，让重试不与对方事务重叠。被测的仍是不同资源的并发排课
    经 1213 重试一次后都成功，合同的重试次数不变。
    """
    engine = initialized_mysql_database
    # 教练用种子的 20/21；模板与场地各建独立的一套——共用模板会先被模板行锁
    # 串行，测不到间隙锁面。
    course_a = course_logic.create_course(ADMIN, COURSE_DATA)
    course_b = course_logic.create_course(
        ADMIN, CourseInput(name="私教体能课", description=None, kind="private", duration_minutes=60))
    room_a = course_logic.create_room(ADMIN, ROOM_DATA)
    room_b = course_logic.create_room(ADMIN, RoomInput(name="二号房", location=None))
    request_id_a = str(uuid.uuid4())
    request_id_b = str(uuid.uuid4())

    # 两个事务都完成撞期锁定读（已持间隙锁、尚未插入）后才会合继续。
    holding_gap = threading.Barrier(2)
    waited = threading.local()
    original_has_conflict = SessionRepository.has_conflict

    def has_conflict_then_wait(self, **kwargs):
        found = original_has_conflict(self, **kwargs)
        if not getattr(waited, "done", False):
            # 只在首次尝试时等待；1213 回滚的一方重试时不再等。
            waited.done = True
            holding_gap.wait(timeout=60)
        return found

    monkeypatch.setattr(SessionRepository, "has_conflict", has_conflict_then_wait)

    # 给重试加节拍：任一线程的工作结束（返回或抛出）时置位；同一线程第二次
    # 及以后取会话前等对方线程结束，败者的 1213 重试便不与胜者的事务重叠。
    finished = threading.Event()
    attempts = threading.local()

    def gated_logic() -> CourseLogic:
        factory = sessionmaker(bind=engine)

        def gated():
            if getattr(attempts, "count", 0) >= 1 and not finished.wait(timeout=60):
                raise AssertionError("另一线程未在限时内结束")
            attempts.count = getattr(attempts, "count", 0) + 1
            return factory()

        return CourseLogic(
            gated,
            CoachService(AuthService(log_config=LogConfig())),
            CourseService(AuthService(log_config=LogConfig())),
            RoomService(AuthService(log_config=LogConfig())),
        )

    def schedule_a():
        try:
            return gated_logic().create_session(
                ADMIN, _session_data(course_a.id, 20, room_a.id), request_id_a)
        finally:
            finished.set()

    def schedule_b():
        try:
            return gated_logic().create_session(
                ADMIN2, _session_data(course_b.id, 21, room_b.id), request_id_b)
        finally:
            finished.set()

    outcomes = _run_concurrent(schedule_a, schedule_b)
    assert [status for status, _ in outcomes] == ["ok", "ok"]  # 无异常外溢
    view_a, view_b = (value for _, value in outcomes)
    assert view_a.status == view_b.status == "scheduled"
    assert view_a.id != view_b.id
    assert _scalar(engine, "SELECT COUNT(*) FROM course_sessions") == 2
    # 两个请求编号各留一条操作记录，分别指向各自的课次。
    for request_id, view in ((request_id_a, view_a), (request_id_b, view_b)):
        record = _row(engine, "SELECT operation, result_id FROM operation_records "
                              "WHERE request_id = :rid", {"rid": request_id})
        assert (record.operation, record.result_id) == ("create_session", view.id)


def test_create_session_same_request_id_concurrent_plays_back_winner(course_logic, initialized_mysql_database):
    """同一请求编号的两路并发排课返回同一结果，只落一条课次与一条操作记录。

    被测的保护是账号行锁：两个线程用同一操作者（合同 12.7.2 要求同一请求
    编号的操作者一致，不能换人），verify_actor 的账号行锁把第二个事务串行到
    第一个提交之后，后到者开头的操作记录读取即命中并回放胜者结果——并发竞态
    落到 operation_records 唯一约束是账号锁之后仍同帧提交时的最后防线。
    """
    logic_source = course_logic
    engine = initialized_mysql_database
    course, coach_id, room = _catalog(logic_source)
    data = _session_data(course.id, coach_id, room.id)
    request_id = str(uuid.uuid4())

    def attempt():
        return _logic(engine).create_session(ADMIN, data, request_id)

    outcomes = _run_concurrent(attempt, attempt)
    ids = []
    for status, value in outcomes:
        assert status == "ok", value  # 败者以 1062 回放胜者结果，不外溢异常
        ids.append(value.id)
    assert ids[0] == ids[1]
    assert _scalar(engine, "SELECT COUNT(*) FROM course_sessions WHERE coach_id = :c",
                   {"c": coach_id}) == 1
    assert _scalar(engine, "SELECT COUNT(*) FROM operation_records WHERE request_id = :rid",
                   {"rid": request_id}) == 1


def test_concurrent_overlapping_create_session_one_wins(course_logic, initialized_mysql_database):
    """不同请求编号的相同重叠内容并发排课，恰好一节成功。

    被测的锁路径：两个事务锁同一模板、教练、场地三行，资源行锁把后到者
    串行到先到者提交之后，不需要第二个固定窗口；后到者锁内的撞期锁定读
    命中先到者的课次，抛 ScheduleConflict。去掉 SessionRepository.has_conflict
    的撞期检查（恒返回无撞期）后两节都成功，恰好一胜者的断言失败；不去
    资源行锁——去掉后由间隙锁加 1213 重试得到同一结局，属多层防线。
    """
    engine = initialized_mysql_database
    course, coach_id, room = _catalog(course_logic)
    data = _session_data(course.id, coach_id, room.id)

    def attempt_a():
        return _logic(engine).create_session(ADMIN, data, str(uuid.uuid4()))

    def attempt_b():
        # 不同请求编号的相同重叠内容：恰好一节成功，另一节 ScheduleConflict。
        return _logic(engine).create_session(ADMIN2, data, str(uuid.uuid4()))

    outcomes = _run_concurrent(attempt_a, attempt_b)
    ok = [value for status, value in outcomes if status == "ok"]
    errors = [value for status, value in outcomes if status == "error"]
    assert len(ok) == 1 and len(errors) == 1
    assert isinstance(errors[0], ScheduleConflict)
    assert _scalar(engine, "SELECT COUNT(*) FROM course_sessions WHERE coach_id = :c "
                           "AND starts_at < :e AND ends_at > :s",
                   {"c": coach_id, "s": data.starts_at.strftime("%Y-%m-%d %H:%M:%S"),
                    "e": data.ends_at.strftime("%Y-%m-%d %H:%M:%S")}) == 1


def test_create_session_vs_coach_deactivation_deadlock_serializes(
    course_logic, initialized_mysql_database, monkeypatch,
):
    """排课与停用教练并发时不出现「停用成功又有新排课」的中间态。

    被测的锁路径：停用对 course_sessions 的锁定当前读必须看见已提交的新课次。
    第二个 Barrier 固定窗口：排课线程包装 SessionRepository.has_conflict，
    返回后（已持教练行锁、未写入）等待；停用线程包装 CoachRepository.lock，
    调用前（尚未取教练锁）等待——排课与停用两条调用链都会经过教练行锁，
    threading.local 里按线程角色区分，两边各在指定位置只等一次。会合后排课
    先插入并提交，停用等到教练锁后以锁定当前读看到新课次被拒。去掉
    SessionRepository.has_scheduled_for_coach 的检查（恒返回无未结束课次）
    后停用也成功，恰好一个操作生效的断言失败。
    """
    engine = initialized_mysql_database
    course, coach_id, room = _catalog(course_logic)
    data = _session_data(course.id, coach_id, room.id)

    race = threading.Barrier(2)
    local = threading.local()
    original_has_conflict = SessionRepository.has_conflict
    original_lock_coach = CoachRepository.lock

    def has_conflict_then_wait(self, **kwargs):
        found = original_has_conflict(self, **kwargs)
        if getattr(local, "role", "") == "schedule" and not getattr(local, "waited", False):
            # 排课线程：已持教练行锁、尚未写入。
            local.waited = True
            race.wait(timeout=60)
        return found

    def lock_coach_after_wait(self, target_id):
        if getattr(local, "role", "") == "deactivate" and not getattr(local, "waited", False):
            # 停用线程：尚未取教练行锁，只让这一侧在会合前等。
            local.waited = True
            race.wait(timeout=60)
        return original_lock_coach(self, target_id)

    monkeypatch.setattr(SessionRepository, "has_conflict", has_conflict_then_wait)
    monkeypatch.setattr(CoachRepository, "lock", lock_coach_after_wait)

    def schedule():
        local.role = "schedule"
        return _logic(engine).create_session(ADMIN, data, str(uuid.uuid4()))

    def deactivate():
        local.role = "deactivate"
        return _logic(engine).set_coach_active(ADMIN2, coach_id, False)

    outcomes = _run_concurrent(schedule, deactivate)
    created = [value for status, value in outcomes if status == "ok" and isinstance(value, SessionView)]
    deactivated = [value for status, value in outcomes if status == "ok" and isinstance(value, CoachView)]
    errors = [value for status, value in outcomes if status == "error"]
    # 恰好一个操作生效；失败的以 InvalidState 拒绝（1213 重试发生在 Logic 内部）。
    assert len(created) + len(deactivated) == 1
    assert all(isinstance(exc, InvalidState) for exc in errors)

    final_active = _scalar(engine, "SELECT is_active FROM coaches WHERE id = :c", {"c": coach_id})
    scheduled = _scalar(engine, "SELECT COUNT(*) FROM course_sessions "
                                "WHERE coach_id = :c AND status = 'scheduled'", {"c": coach_id})
    assert (scheduled == 1) == (final_active == 1)


# ===== 结束课次 =====
def test_complete_session_after_settlement(course_logic, initialized_mysql_database):
    logic = course_logic
    engine = initialized_mysql_database
    _seed_package(engine)
    course, coach_id, room = _catalog(logic)
    starts, ends = _past_window()
    _seed_session(engine, session_id=200, course_id=course.id, coach_id=coach_id, room_id=room.id,
                  starts_at=starts, ends_at=ends)
    # 无开放预约：completed / no_show / cancelled 各一条，分属三个会员。
    _seed_booking(engine, booking_id=70, session_id=200, member_id=10, status="completed", lesson_package_id=1)
    _seed_booking(engine, booking_id=71, session_id=200, member_id=11, status="no_show", lesson_package_id=2)
    _seed_booking(engine, booking_id=72, session_id=200, member_id=12, status="cancelled", lesson_package_id=3)
    before = _row(engine, "SELECT created_at, updated_at FROM course_sessions WHERE id = 200")

    result = logic.complete_session(ADMIN, 200)

    assert (result.status, result.available_count) == ("completed", 0)
    after = _row(engine, "SELECT status, created_at, updated_at FROM course_sessions WHERE id = 200")
    assert after.status == "completed"
    assert after.updated_at > before.updated_at  # ON UPDATE 刷新

    # 仍有 reserved：拒绝且课次状态不变（事务回滚验证）。
    _seed_session(engine, session_id=201, course_id=course.id, coach_id=coach_id, room_id=room.id,
                  starts_at=starts, ends_at=ends)
    _seed_booking(engine, booking_id=73, session_id=201, member_id=10, status="reserved", lesson_package_id=1)
    with pytest.raises(InvalidState, match="仍有已预约或已签到的学员"):
        logic.complete_session(ADMIN, 201)
    assert _scalar(engine, "SELECT status FROM course_sessions WHERE id = 201") == "scheduled"

    # 本课教练可结束自己的课次；其他教练越权统一 NotFoundError。
    _seed_session(engine, session_id=202, course_id=course.id, coach_id=coach_id, room_id=room.id,
                  starts_at=starts, ends_at=ends)
    assert logic.complete_session(COACH, 202).status == "completed"
    with pytest.raises(NotFoundError, match="课次不存在"):
        logic.complete_session(
            Actor(account_id=4, role="coach", member_id=None, coach_id=21), 202)


def test_complete_session_idempotent_concurrent(course_logic, initialized_mysql_database, monkeypatch):
    """并发结束同一课次双方都成功，只写一次数据。

    被测的锁路径：后到者的身份复核先建立事务快照（课次尚为 scheduled），
    随后在课次行锁上排队；先到者写状态提交后，后到者锁定当前读看到
    completed 走状态复核分支直接返回当前视图，不再写数据。用例固定两个
    时序点：先到者写状态前等后到者抵达取锁处（此时快照已建立），后到者
    拿锁前用独立连接轮询等先到者提交完成——快照早于提交、取锁晚于提交
    两个条件同时成立，幂等分支必须证明自己不沿用旧快照。去掉
    CourseService.complete_session 里「课次已完成则直接返回」的分支后，
    后到者重走结算检查并再次写状态，幂等语义的断言失败。
    """
    engine = initialized_mysql_database
    course, coach_id, room = _catalog(course_logic)
    starts, ends = _past_window()
    _seed_session(engine, session_id=210, course_id=course.id, coach_id=coach_id, room_id=room.id,
                  starts_at=starts, ends_at=ends)

    snapshot_ready = threading.Barrier(2)   # 后到者抵达取锁处：其快照已建立
    role = threading.local()
    original_lock = SessionRepository.lock
    original_set_status = SessionRepository.set_status

    def lock_then_wait_for_commit(self, session_id):
        if not getattr(role, "late", False):
            return original_lock(self, session_id)
        # 后到者：取锁前先宣布快照已建立，再等先到者提交（独立连接轮询，
        # 普通读不阻塞行锁；先到者提交后 status 变为 completed）。
        snapshot_ready.wait(timeout=60)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            with engine.connect() as probe:
                if probe.execute(text(
                        "SELECT status FROM course_sessions WHERE id = 210")).scalar() == "completed":
                    break
            time.sleep(0.05)
        else:
            raise AssertionError("先到者未在限时内提交")
        return original_lock(self, session_id)

    def set_status_after_snapshot(self, session_id, status):
        # 先到者：写状态前等后到者的快照建立，保证其快照早于本次提交。
        snapshot_ready.wait(timeout=60)
        return original_set_status(self, session_id, status)

    monkeypatch.setattr(SessionRepository, "lock", lock_then_wait_for_commit)
    monkeypatch.setattr(SessionRepository, "set_status", set_status_after_snapshot)

    def finish_a():
        return _logic(engine).complete_session(ADMIN, 210)

    def finish_b():
        role.late = True
        return _logic(engine).complete_session(ADMIN2, 210)

    outcomes = _run_concurrent(finish_a, finish_b)
    # 一次 UPDATE 与一次状态复核直接返回并发完成，双方都拿到 completed。
    for status, value in outcomes:
        assert status == "ok", value
        assert value.status == "completed"
    assert _scalar(engine, "SELECT status FROM course_sessions WHERE id = 210") == "completed"


# ===== 按请求编号核实 =====
def test_get_session_by_request_visibility(course_logic, initialized_mysql_database):
    logic = course_logic
    engine = initialized_mysql_database
    course, coach_id, room = _catalog(logic)
    request_id = str(uuid.uuid4())
    view = logic.create_session(ADMIN, _session_data(course.id, coach_id, room.id), request_id)

    # 原操作者与非关联管理员各自核实成功；其余角色与不存在统一 NotFoundError。
    assert logic.get_session_by_request(ADMIN, request_id).id == view.id
    assert logic.get_session_by_request(ADMIN2, request_id).id == view.id
    for actor in (MEMBER, RECEPTIONIST):
        with pytest.raises(NotFoundError, match="该请求编号没有对应的课次结果"):
            logic.get_session_by_request(actor, request_id)
    with pytest.raises(InvalidInputError):
        logic.get_session_by_request(ADMIN, "not-a-uuid")

    # 取消课次的记录（cancel_session）也被核实入口接受。
    cancel_request_id = str(uuid.uuid4())
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO operation_records (request_id, actor_id, operation, payload_hash, result_id) "
            "VALUES (:rid, :actor, 'cancel_session', :hash, :result)"
        ), {"rid": cancel_request_id, "actor": ADMIN.account_id, "hash": "a" * 64, "result": view.id})
    assert logic.get_session_by_request(ADMIN, cancel_request_id).id == view.id
    with pytest.raises(NotFoundError):
        logic.get_session_by_request(MEMBER, cancel_request_id)


# ===== 课表占用口径回归 =====
def test_booking_check_constraints_guard(course_logic, initialized_mysql_database):
    logic = course_logic
    engine = initialized_mysql_database
    _seed_package(engine)
    course, coach_id, room = _catalog(logic)
    _seed_session(engine, session_id=230, course_id=course.id, coach_id=coach_id, room_id=room.id)
    _seed_booking(engine, booking_id=80, session_id=230, member_id=10, status="reserved", lesson_package_id=1)
    _seed_booking(engine, booking_id=81, session_id=230, member_id=11, status="checked_in", lesson_package_id=2)
    _seed_booking(engine, booking_id=82, session_id=230, member_id=12, status="cancelled", lesson_package_id=3)

    view = logic.get_session(ADMIN, 230)
    # 开放预约（reserved/checked_in）计占用，取消不计；容量 1 时余位不为负。
    assert (view.occupied_count, view.available_count) == (2, 0)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
