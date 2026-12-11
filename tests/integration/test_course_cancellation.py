"""COURSE-03：在 MySQL 结构上验证取消课次的整体取消、占用释放、候选漂移重开与并发边界。

候选漂移用「另一连接持课次行锁」制造写事务阻塞，在阻塞窗口内变更候选集合；
等待与重试循环全部走真实 InnoDB 行锁。列与 sql/001_initial_schema.sql 对齐。
"""

from datetime import datetime, timedelta, timezone
from threading import Barrier, Event, Thread, local

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.config import LogConfig
from src.db.course_repo import SessionRepository
from src.db.member_repo import MemberRepository
from src.errors import InvalidState, StorageError
from src.logic.reservation_logic import ReservationLogic
from src.models.contracts import Actor, BookingInput
from src.services.auth_service import AuthService
from src.services.booking_service import BookingService
from src.services.course_service import CourseService
from src.services.notification_service import NotificationService
from src.services.waitlist_service import WaitlistService

# 种子档案的时间戳固定在过去。课次窗口取相对当前时刻的未来日期，避开任何「已开课」边界：
# 导入时取一次「十四天后的 02:00」（UTC，与表里 DATETIME 的无时区 UTC 值同一口径；门店时区
# 是当天上午 10 点），相邻课次与入场业务日期都由它推出。
PAST = datetime(2026, 1, 1, 0, 0, 0)
SESSION_DAY = (datetime.now(timezone.utc) + timedelta(days=14)).replace(
    hour=2, minute=0, second=0, microsecond=0, tzinfo=None,
)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
RID = "40b2c3d4-0000-4000-8000-00000000000a"
RID_ALT = "40b2c3d4-0000-4000-8000-00000000000b"
RID_CONCURRENT_CANCEL = "40b2c3d4-0000-4000-8000-00000000000c"
RID_CONCURRENT_BOOK = "40b2c3d4-0000-4000-8000-00000000000d"


def _at(day_offset: int, hour: int) -> str:
    """课次窗口的 UTC 时刻串：SESSION_DAY 之后第 day_offset 天的 hour 点整。"""
    return (SESSION_DAY + timedelta(days=day_offset)).replace(hour=hour).strftime("%Y-%m-%d %H:%M:%S")


def _day(day_offset: int) -> str:
    """SESSION_DAY 之后第 day_offset 天的日期串，供 DATE 列（入场业务日期）使用。"""
    return (SESSION_DAY + timedelta(days=day_offset)).strftime("%Y-%m-%d")


def _seed(engine):
    """账号、档案、课次、课包销售链路与期限卡入场来源；列与 001_initial_schema.sql 对齐。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id,username,password_hash,role) VALUES "
            "(1,'cancel_reception','test-unused','receptionist'),"
            "(2,'cancel_member','test-unused','member'),"
            "(3,'cancel_coach','test-unused','coach'),"
            "(4,'cancel_admin','test-unused','admin')"
        ))
        connection.execute(text(
            "INSERT INTO coaches (id,name) VALUES (30,'Cancel coach')"
        ))
        connection.execute(text(
            "INSERT INTO members (id,name,phone,status,archived_at,created_at,updated_at) VALUES "
            "(10,'Cancel Alice',NULL,'active',NULL,:past,:past),"
            "(11,'Cancel Bob',NULL,'active',NULL,:past,:past),"
            "(12,'Cancel Carol',NULL,'active',NULL,:past,:past),"
            "(13,'Cancel Dave',NULL,'active',NULL,:past,:past),"
            "(14,'Cancel Eve',NULL,'active',NULL,:past,:past)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO member_account_links (account_id,member_id,linked_at,linked_by) VALUES (2,10,:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO coach_account_links (account_id,coach_id,linked_at,linked_by) VALUES (3,30,:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO courses (id,name,duration_minutes) VALUES (1,'Cancel course',60)"
        ))
        connection.execute(text("INSERT INTO rooms (id,name) VALUES (1,'Cancel room')"))
        connection.execute(text(
            "INSERT INTO course_sessions (id,course_id,coach_id,room_id,course_name,kind,capacity,starts_at,ends_at) VALUES "
            "(1,1,30,1,'Cancel course','private',1,:s1_start,:s1_end),"
            "(4,1,30,1,'Cancel course','private',1,'2026-01-05 02:00:00','2026-01-05 03:00:00'),"
            "(6,1,30,1,'Cancel course','private',1,:s6_start,:s6_end)"
        ), {
            "s1_start": _at(0, 2), "s1_end": _at(0, 3),
            "s6_start": _at(2, 2), "s6_end": _at(2, 3),
        })
        connection.execute(text(
            "INSERT INTO lesson_package_products (id,name,price,lesson_credits) VALUES (1,'Ten pack',999.00,10)"
        ))
        connection.execute(text(
            "INSERT INTO sale_orders (id,member_id,kind,total_amount,sold_at,operator_id) VALUES "
            "(1,10,'lesson_package',999.00,:past,1),"
            "(2,11,'lesson_package',999.00,:past,1),"
            "(3,12,'lesson_package',999.00,:past,1),"
            "(4,13,'lesson_package',999.00,:past,1),"
            "(5,14,'lesson_package',999.00,:past,1),"
            "(6,10,'gym_card',199.00,:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO sale_items (id,sale_order_id,member_id,kind,product_name,quantity,unit_price,line_amount) VALUES "
            "(1,1,10,'lesson_package','Ten pack',1,999.00,999.00),"
            "(2,2,11,'lesson_package','Ten pack',1,999.00,999.00),"
            "(3,3,12,'lesson_package','Ten pack',1,999.00,999.00),"
            "(4,4,13,'lesson_package','Ten pack',1,999.00,999.00),"
            "(5,5,14,'lesson_package','Ten pack',1,999.00,999.00),"
            "(6,6,10,'gym_card','Month card',1,199.00,199.00)"
        ))
        connection.execute(text(
            "INSERT INTO lesson_package_sale_items (sale_item_id,member_id,kind,lesson_package_product_id) VALUES "
            "(1,10,'lesson_package',1),(2,11,'lesson_package',1),(3,12,'lesson_package',1),"
            "(4,13,'lesson_package',1),(5,14,'lesson_package',1)"
        ))
        connection.execute(text(
            "INSERT INTO lesson_packages (id,member_id,product_id,purchase_sale_item_id,name,total_lessons,"
            "remaining_lessons,reserved_lessons,valid_from,valid_until) VALUES "
            "(1,10,1,1,'Ten pack',10,10,0,'2026-01-01',NULL),"
            "(2,11,1,2,'Ten pack',10,10,0,'2026-01-01',NULL),"
            "(3,12,1,3,'Ten pack',10,10,0,'2026-01-01',NULL),"
            "(4,13,1,4,'Ten pack',10,10,0,'2026-01-01',NULL),"
            "(5,14,1,5,'Ten pack',10,10,0,'2026-01-01',NULL)"
        ))
        connection.execute(text(
            "INSERT INTO gym_card_products (id,kind,name,price) VALUES (1,'duration','Month card',199.00)"
        ))
        connection.execute(text(
            "INSERT INTO gym_card_sale_items (sale_item_id,member_id,kind,gym_card_product_id) VALUES (6,10,'gym_card',1)"
        ))
        connection.execute(text(
            "INSERT INTO gym_cards (id,member_id,product_id,kind,purchase_sale_item_id,name,status) VALUES "
            "(1,10,1,'duration',6,'Month card','active')"
        ))
        connection.execute(text(
            "INSERT INTO duration_gym_cards (gym_card_id,member_id,kind,valid_days,start_policy,valid_from,valid_until) "
            "VALUES (1,10,'duration',30,'immediate','2026-01-01','2026-01-31')"
        ))


def _logic(engine) -> ReservationLogic:
    """照 src/app.py 的装配构造预约用例入口（含取消课次编排）。"""
    auth = AuthService(log_config=LogConfig())
    zone = "Asia/Shanghai"
    return ReservationLogic(
        lambda: Session(engine),
        BookingService(auth, timezone_name=zone),
        CourseService(auth),
        NotificationService(auth, timezone_name=zone),
        WaitlistService(auth, timezone_name=zone),
    )


def _book_via_sql(engine, booking_id, member_id, session_id, package_id, *, status="reserved"):
    """SQL 夹具直接造预约行并同步课包占用，保持余额与预约一致。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO bookings (id,member_id,session_id,lesson_package_id,status,booked_at,checked_in_at,closed_at) "
            "VALUES (:id,:member_id,:session_id,:package_id,:status,:past,"
            "CASE WHEN :status IN ('checked_in','completed') THEN :past END,"
            "CASE WHEN :status IN ('completed','cancelled','no_show') THEN :past END)"
        ), {"id": booking_id, "member_id": member_id, "session_id": session_id,
            "package_id": package_id, "status": status, "past": PAST})
        connection.execute(text(
            "UPDATE lesson_packages SET reserved_lessons = reserved_lessons + 1 WHERE id = :package_id"
        ), {"package_id": package_id})


def _rows(engine, sql, **params):
    with Session(engine) as session:
        return [dict(row) for row in session.execute(text(sql), params).mappings().all()]


def _one(engine, sql, **params):
    return _rows(engine, sql, **params)[0]


def _hold_session_lock(engine, session_id):
    """返回持有课次行锁的连接与事务；用 with 使用，退出即放锁。"""
    from contextlib import contextmanager

    @contextmanager
    def hold():
        connection = engine.connect()
        transaction = connection.begin()
        connection.execute(
            text("SELECT id FROM course_sessions WHERE id = :sid FOR UPDATE"), {"sid": session_id},
        )
        try:
            yield connection
        finally:
            transaction.rollback()
            connection.close()

    return hold()


def _run_concurrent(fns):
    """并发执行一批无参函数，收集 (结果, 异常)；屏障保证同时起跑，join 上限 60 秒。"""
    barrier = Barrier(len(fns))
    outcomes: list[tuple[object, Exception | None]] = []

    def run(fn):
        try:
            barrier.wait(60)
            outcomes.append((fn(), None))
        except Exception as exc:  # noqa: BLE001 - 并发用例收集任一业务异常
            outcomes.append((None, exc))

    threads = [Thread(target=run, args=(fn,)) for fn in fns]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    return outcomes


# ---- COURSE-03 取消课次 ----


def test_cancel_session_releases_packages_and_cancels_bookings(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 10, 1, 1)
    _book_via_sql(engine, 2, 11, 1, 2, status="checked_in")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO gym_entries (member_id,source_kind,duration_gym_card_id,business_date,entered_at,operator_id) "
            "VALUES (10,'duration_gym_card',1,:business_date,:entered,1)"
        ), {"business_date": _day(0), "entered": now})
    logic = _logic(engine)

    view = logic.cancel_session(ADMIN, 1, RID)

    assert view.id == 1 and view.status == "cancelled"
    bookings = {row["id"]: row for row in _rows(
        engine, "SELECT id,status,checked_in_at,closed_at FROM bookings")}
    assert {row["status"] for row in bookings.values()} == {"cancelled"}
    assert all(row["checked_in_at"] is None and row["closed_at"] is not None for row in bookings.values())
    packages = {row["id"]: row["reserved_lessons"] for row in _rows(
        engine, "SELECT id,reserved_lessons FROM lesson_packages WHERE id IN (1,2)")}
    assert packages == {1: 0, 2: 0}
    session_row = _one(engine, "SELECT status FROM course_sessions WHERE id = 1")
    assert session_row["status"] == "cancelled"
    records = _rows(engine, "SELECT request_id,operation,result_id FROM operation_records")
    assert [(r["request_id"], r["operation"], r["result_id"]) for r in records] == [
        (RID, "cancel_session", 1),
    ]
    # 非预约来源的入场记录保留，不被取消课次波及。
    assert len(_rows(engine, "SELECT id FROM gym_entries")) == 1


def test_cancel_session_no_bookings_direct_cancel(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)

    view = logic.cancel_session(ADMIN, 6, RID)

    assert view.status == "cancelled"
    session_row = _one(engine, "SELECT status FROM course_sessions WHERE id = 6")
    assert session_row["status"] == "cancelled"
    assert len(_rows(engine, "SELECT id FROM operation_records")) == 1


def test_cancel_session_twice_no_double_release(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 10, 1, 1)
    logic = _logic(engine)
    first = logic.cancel_session(ADMIN, 1, RID)

    replay = logic.cancel_session(ADMIN, 1, RID)
    with pytest.raises(InvalidState):
        logic.cancel_session(ADMIN, 1, RID_ALT)

    # 同编号回放返回同一结果；占用与预约状态不再变化。
    assert replay.id == first.id and replay.status == "cancelled"
    package = _one(engine, "SELECT reserved_lessons FROM lesson_packages WHERE id = 1")
    assert package["reserved_lessons"] == 0
    cancels = _rows(engine, "SELECT id FROM operation_records WHERE operation = 'cancel_session'")
    assert len(cancels) == 1


def test_cancel_session_candidates_change_reopens(initialized_mysql_database, monkeypatch):
    """读候选后另一连接插入新预约并提交：写事务重取集合发现漂移，回滚重开后成功。

    被测的保护是「候选漂移 → 整体回滚 → 重开后的会员行锁来自新快照」：没有
    重开时写事务只锁定首次快照里的会员，会员 12 不会被锁定；取消范围用的是
    写事务内重取的集合，所以最终数据相同，只能靠重开次数与锁序区分。Event 编排
    不依赖线程时序：取消线程读完候选快照后通知主线程，主线程插入新预约并提交
    后放行；写事务重取集合与快照不一致，整体回滚并从只读步骤重开，重开轮次
    不再等待（threading.local 只等首次）。持续漂移导致重开名额耗尽抛
    ConflictError 的循环逻辑不依赖真实 SQL 时序，已由 tests/unit/test_reservation_
    logic.py 的替身用例覆盖，不在集成层重复制造。
    """
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 10, 1, 1)
    logic = _logic(engine)
    snapshot_read = Event()
    drift_inserted = Event()
    waited = local()
    reads: list[int] = []
    lock_events: list[tuple[str, int]] = []
    original_read = ReservationLogic._read_candidates
    original_member_lock = MemberRepository.lock
    original_session_lock = SessionRepository.lock

    def read_then_coordinate(self, actor, session_id, request_id):
        result = original_read(self, actor, session_id, request_id)
        reads.append(session_id)
        if not getattr(waited, "done", False):
            waited.done = True
            snapshot_read.set()
            drift_inserted.wait(60)
        return result

    def member_lock_then_record(self, member_id):
        lock_events.append(("member", member_id))
        return original_member_lock(self, member_id)

    def session_lock_then_record(self, session_id):
        lock_events.append(("session", session_id))
        return original_session_lock(self, session_id)

    monkeypatch.setattr(ReservationLogic, "_read_candidates", read_then_coordinate)
    monkeypatch.setattr(MemberRepository, "lock", member_lock_then_record)
    monkeypatch.setattr(SessionRepository, "lock", session_lock_then_record)
    cancel_outcome: list[tuple[object, Exception | None]] = []

    def cancel_once():
        try:
            cancel_outcome.append((logic.cancel_session(ADMIN, 1, RID), None))
        except Exception as exc:  # noqa: BLE001 - 并发用例收集任一业务异常
            cancel_outcome.append((None, exc))

    thread = Thread(target=cancel_once)
    thread.start()
    assert snapshot_read.wait(60)
    # 快照已建立：另一连接插入新预约（含课包占用）并提交，再放行取消线程。
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO bookings (id,member_id,session_id,lesson_package_id,status,booked_at) "
            "VALUES (2,12,1,3,'reserved',:past)"
        ), {"past": PAST})
        connection.execute(text(
            "UPDATE lesson_packages SET reserved_lessons = reserved_lessons + 1 WHERE id = 3"
        ))
    drift_inserted.set()
    thread.join(timeout=60)
    assert cancel_outcome and cancel_outcome[0][1] is None, cancel_outcome
    assert cancel_outcome[0][0].status == "cancelled"
    # 重开确实发生：候选快照读了两次（首次 + 漂移重开一次）。
    assert len(reads) == 2, reads
    # 重开轮次的写事务锁定新快照里的全部预约会员（含新预约的会员 12），
    # 且会员行锁在课次行锁之前取得；没有重开时会员 12 从未被锁。
    last_session_lock = max(
        index for index, (kind, _) in enumerate(lock_events) if kind == "session")
    assert ("member", 12) in lock_events[:last_session_lock], lock_events
    bookings = {row["id"]: row["status"] for row in _rows(engine, "SELECT id,status FROM bookings")}
    assert bookings == {1: "cancelled", 2: "cancelled"}
    packages = {row["id"]: row["reserved_lessons"] for row in _rows(
        engine, "SELECT id,reserved_lessons FROM lesson_packages WHERE id IN (1,3)")}
    assert packages == {1: 0, 3: 0}
    assert len(_rows(engine, "SELECT id FROM operation_records")) == 1


def test_cancel_session_concurrent_same_request_replays(
    initialized_mysql_database, monkeypatch,
):
    """空课次的并发同编号取消：后到者在课次锁内复核请求记录，回放胜者结果。

    会合点固定竞态窗口：先手线程取得课次行锁后在屏障等待，后手线程读完候选
    快照后在同一屏障会合。这条编排的身份复核在编排末尾，串行两个写事务的是
    课次行锁：后到的事务在课次行锁上等到胜者提交，靠课次锁内的锁定读复核命中
    请求记录，返回当前 View 而不是误判「课次已取消」（空课次不走候选漂移重开）。
    同一管理员在这条用例里是合理的场景前提。
    """
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)
    both_holding = Barrier(2)
    marks = local()
    original_lock = SessionRepository.lock
    original_read = ReservationLogic._read_candidates

    def lock_then_wait(self, session_id):
        target = original_lock(self, session_id)
        # 编排与 CourseService.cancel_session 各调一次 lock；只在首次调用处等待，
        # 事务重开（死锁重试）再进 lock 时不再等，避免后手等满屏障超时。
        if getattr(marks, "name", None) == "first" and not getattr(marks, "done", False):
            marks.done = True
            both_holding.wait(60)
        return target

    def read_then_wait(self, actor, session_id, request_id):
        result = original_read(self, actor, session_id, request_id)
        if getattr(marks, "name", None) == "second" and not getattr(marks, "done", False):
            marks.done = True
            both_holding.wait(60)
        return result

    monkeypatch.setattr(SessionRepository, "lock", lock_then_wait)
    monkeypatch.setattr(ReservationLogic, "_read_candidates", read_then_wait)

    def cancel_as(name, session_id, request_id):
        marks.name = name
        return logic.cancel_session(ADMIN, session_id, request_id)

    outcomes = _run_concurrent([
        lambda: cancel_as("first", 6, RID),
        lambda: cancel_as("second", 6, RID),
    ])

    assert all(exc is None for _, exc in outcomes), outcomes
    assert all(view.status == "cancelled" for view, _ in outcomes)
    assert len(_rows(engine, "SELECT id FROM operation_records")) == 1
    session_row = _one(engine, "SELECT status FROM course_sessions WHERE id = 6")
    assert session_row["status"] == "cancelled"


def test_cancel_session_after_start_rejected(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 10, 4, 1)
    logic = _logic(engine)

    with pytest.raises(InvalidState):
        logic.cancel_session(ADMIN, 4, RID)

    session_row = _one(engine, "SELECT status FROM course_sessions WHERE id = 4")
    booking = _one(engine, "SELECT status FROM bookings WHERE id = 1")
    package = _one(engine, "SELECT reserved_lessons FROM lesson_packages WHERE id = 1")
    assert session_row["status"] == "scheduled" and booking["status"] == "reserved"
    assert package["reserved_lessons"] == 1
    assert _rows(engine, "SELECT id FROM operation_records") == []


def test_cancel_session_failure_rolls_back_all(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 10, 1, 1)
    _book_via_sql(engine, 2, 11, 1, 2)
    # 制造占用不一致：课包 1 的占用清零，释放复核必然失败。
    with engine.begin() as connection:
        connection.execute(text("UPDATE lesson_packages SET reserved_lessons = 0 WHERE id = 1"))
    logic = _logic(engine)

    with pytest.raises(InvalidState):
        logic.cancel_session(ADMIN, 1, RID)

    session_row = _one(engine, "SELECT status FROM course_sessions WHERE id = 1")
    bookings = {row["id"]: row["status"] for row in _rows(engine, "SELECT id,status FROM bookings")}
    packages = {row["id"]: row["reserved_lessons"] for row in _rows(
        engine, "SELECT id,reserved_lessons FROM lesson_packages WHERE id IN (1,2)")}
    assert session_row["status"] == "scheduled"
    assert bookings == {1: "reserved", 2: "reserved"}
    assert packages == {1: 0, 2: 1}
    assert _rows(engine, "SELECT id FROM operation_records") == []


def test_cancel_session_with_waitlist_closes_all(initialized_mysql_database):
    """取消课次在同一事务里取消开放预约、释放占用、关闭全部等待中的候补并逐条写关闭通知。"""
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 10, 1, 1)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO waitlist_entries (member_id,session_id,lesson_package_id,status) "
            "VALUES (11,1,2,'waiting'),(12,1,3,'waiting')"
        ))
    logic = _logic(engine)

    view = logic.cancel_session(ADMIN, 1, RID)

    assert view.id == 1 and view.status == "cancelled"
    session_row = _one(engine, "SELECT status FROM course_sessions WHERE id = 1")
    assert session_row["status"] == "cancelled"
    booking = _one(engine, "SELECT status,closed_at FROM bookings WHERE id = 1")
    assert booking["status"] == "cancelled" and booking["closed_at"] is not None
    # 只有预约占用的课节被释放；候补不占课节，候补所用课包的占用保持不变。
    packages = {row["id"]: row["reserved_lessons"] for row in _rows(
        engine, "SELECT id,reserved_lessons FROM lesson_packages WHERE id IN (1,2,3)")}
    assert packages == {1: 0, 2: 0, 3: 0}
    entries = _rows(
        engine,
        "SELECT id,member_id,status,booking_id,closed_at FROM waitlist_entries ORDER BY id",
    )
    assert [(row["id"], row["member_id"], row["status"], row["booking_id"]) for row in entries] == [
        (1, 11, "closed", None), (2, 12, "closed", None),
    ]
    notifications = _rows(
        engine,
        "SELECT member_id,session_id,kind,created_at FROM notifications ORDER BY id",
    )
    assert [(row["member_id"], row["session_id"], row["kind"]) for row in notifications] == [
        (11, 1, "waitlist_closed"), (12, 1, "waitlist_closed"),
    ]
    # 预约关闭、候补关闭与两封通知共用同一次生成的当前时刻，微秒一致。
    moments = {
        booking["closed_at"],
        *(row["closed_at"] for row in entries),
        *(row["created_at"] for row in notifications),
    }
    assert len(moments) == 1
    records = _rows(engine, "SELECT request_id,operation,result_id FROM operation_records")
    assert [(row["request_id"], row["operation"], row["result_id"]) for row in records] == [
        (RID, "cancel_session", 1),
    ]


def test_cancel_session_rollback(initialized_mysql_database, monkeypatch):
    """关闭第二条候补时数据库写入失败：课次状态、预约取消、课包释放与候补关闭整体回滚。"""
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 10, 1, 1)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO waitlist_entries (member_id,session_id,lesson_package_id,status) "
            "VALUES (11,1,2,'waiting'),(12,1,3,'waiting')"
        ))
    logic = _logic(engine)
    original_close = WaitlistService.close_waitlist
    close_calls: list[int] = []

    def close_until_second(self, session, waitlist_id, closed_at):
        # 第一条候补照常关闭；第二条在写入时失败，模拟事务中途的数据库故障。
        close_calls.append(waitlist_id)
        if len(close_calls) == 2:
            raise SQLAlchemyError("UPDATE waitlist_entries SET status = 'closed' ...")
        return original_close(self, session, waitlist_id, closed_at)

    monkeypatch.setattr(WaitlistService, "close_waitlist", close_until_second)

    with pytest.raises(StorageError) as exc:
        logic.cancel_session(ADMIN, 1, RID)

    assert str(exc.value) == "取消课次失败"
    assert len(close_calls) == 2
    session_row = _one(engine, "SELECT status FROM course_sessions WHERE id = 1")
    assert session_row["status"] == "scheduled"
    booking = _one(engine, "SELECT status,closed_at FROM bookings WHERE id = 1")
    assert booking["status"] == "reserved" and booking["closed_at"] is None
    package = _one(engine, "SELECT reserved_lessons FROM lesson_packages WHERE id = 1")
    assert package["reserved_lessons"] == 1
    entries = _rows(
        engine, "SELECT status,booking_id,closed_at FROM waitlist_entries ORDER BY id",
    )
    assert [(row["status"], row["booking_id"], row["closed_at"]) for row in entries] == [
        ("waiting", None, None), ("waiting", None, None),
    ]
    assert _rows(engine, "SELECT id FROM notifications") == []
    assert _rows(engine, "SELECT id FROM operation_records") == []


def test_cancel_session_vs_book_concurrent(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)

    # 场景 A（串行）：取消先提交，随后创建预约被课次状态拒绝。
    assert logic.cancel_session(ADMIN, 1, RID).status == "cancelled"
    with pytest.raises(InvalidState):
        logic.book(
            RECEPTIONIST,
            BookingInput(member_id=12, session_id=1, lesson_package_id=3),
            RID_ALT,
        )
    assert _rows(engine, "SELECT id FROM bookings WHERE session_id = 1 AND member_id = 12") == []

    # 场景 B（并发）：取消课次与创建预约在课次行锁上串行化。课次容量由建表语句
    # 固定为 1（CHECK capacity = 1），课次 6 初始为空。book 先拿到课次锁则有席位
    # 可成功，取消侧重取候选发现漂移、回滚重开后连同新预约一起取消；cancel 先拿
    # 到则 book 拿到锁后读到已取消课次抛 InvalidState。两种结局都不留下「课次已
    # 取消但预约开放」的中间态。
    hold = _hold_session_lock(engine, 6)
    with hold:
        results: list[tuple[str, object, Exception | None]] = []
        barrier = Barrier(2)

        def do_cancel():
            try:
                barrier.wait(60)
                results.append(("cancel", logic.cancel_session(ADMIN, 6, RID_CONCURRENT_CANCEL), None))
            except Exception as exc:  # noqa: BLE001 - 并发用例收集任一业务异常
                results.append(("cancel", None, exc))

        def do_book():
            try:
                barrier.wait(60)
                results.append(("book", logic.book(
                    RECEPTIONIST,
                    BookingInput(member_id=12, session_id=6, lesson_package_id=3),
                    RID_CONCURRENT_BOOK,
                ), None))
            except Exception as exc:  # noqa: BLE001 - 并发用例收集任一业务异常
                results.append(("book", None, exc))

        import time
        threads = [Thread(target=do_cancel), Thread(target=do_book)]
        for thread in threads:
            thread.start()
        time.sleep(1.0)  # 两个编排各自走到课次行锁等待
    for thread in threads:
        thread.join(timeout=60)

    by_name = {name: (value, exc) for name, value, exc in results}
    assert len(results) == 2
    session_row = _one(engine, "SELECT status FROM course_sessions WHERE id = 6")
    assert session_row["status"] == "cancelled"
    if by_name["book"][1] is None:
        # book 胜出：取消侧漂移重开后把新预约一并取消（回滚的那一轮不写记录）。
        booking = _one(engine, "SELECT id,status FROM bookings WHERE member_id = 12 AND session_id = 6")
        assert booking["status"] == "cancelled"
        packages = {row["id"]: row["reserved_lessons"] for row in _rows(
            engine, "SELECT id,reserved_lessons FROM lesson_packages WHERE id IN (1,3)")}
        assert packages == {1: 0, 3: 0}
        assert by_name["cancel"][1] is None
        # 场景 A 与场景 B 各提交一条 cancel_session 操作记录。
        assert len(_rows(engine, "SELECT id FROM operation_records WHERE operation = 'cancel_session'")) == 2
    else:
        # cancel 胜出：book 读到已取消课次被拒，无预约行与占用变化。
        assert isinstance(by_name["book"][1], InvalidState)
        assert _rows(engine, "SELECT id FROM bookings WHERE member_id = 12") == []
        package = _one(engine, "SELECT reserved_lessons FROM lesson_packages WHERE id = 3")
        assert package["reserved_lessons"] == 0
        # 场景 A 与场景 B 各提交一条 cancel_session 操作记录。
        assert len(_rows(engine, "SELECT id FROM operation_records WHERE operation = 'cancel_session'")) == 2
