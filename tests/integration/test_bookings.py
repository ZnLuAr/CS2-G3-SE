"""BOOK-01～05：在 MySQL 结构上验证预约的落行、幂等、并发竞争、资格边界与列表生命周期。

种子照 test_member_profile.py 的直插模式；销售链路（订单、销售行、课包）逐列对照
sql/001_initial_schema.sql 补齐非空列。候补互斥与入场拒绝的锁定读在真实 InnoDB 上验证。
"""

from datetime import datetime, timedelta, timezone
from threading import Barrier, Thread, local

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.config import LogConfig
from src.errors import (
    CapacityExceeded,
    ConflictError,
    InvalidState,
    LessonPackageNotEligible,
    NotFoundError,
    PermissionDenied,
    ScheduleConflict,
)
from src.logic.reservation_logic import ReservationLogic
from src.models.contracts import Actor, BookingInput, BookingQuery, PageRequest
from src.db.booking_repo import BookingRepository
from src.db.operation_repo import OperationRepository
from src.services.auth_service import AuthService
from src.services.booking_service import BookingService
from src.services.course_service import CourseService
from src.services.notification_service import NotificationService
from src.services.waitlist_service import WaitlistService

# 种子档案的时间戳固定在过去。课次窗口取相对当前时刻的未来日期，避开任何「已开课」边界：
# 导入时取一次「十四天后的 02:00」（UTC，与表里 DATETIME 的无时区 UTC 值同一口径；门店时区
# 是当天上午 10 点），相邻课次、课包有效期与断言里的业务日期都由它推出。
PAST = datetime(2026, 1, 1, 0, 0, 0)
SESSION_DAY = (datetime.now(timezone.utc) + timedelta(days=14)).replace(
    hour=2, minute=0, second=0, microsecond=0, tzinfo=None,
)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
MEMBER10 = Actor(account_id=2, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=30)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
# 并发用例的第二操作者：verify_actor 首步锁定操作者账号行，同账号的两线程
# 会在账号行锁上排队，走不到被测的竞争面。
MEMBER11 = Actor(account_id=5, role="member", member_id=11, coach_id=None)


def _at(day_offset: int, hour: int) -> str:
    """课次窗口的 UTC 时刻串：SESSION_DAY 之后第 day_offset 天的 hour 点整。"""
    return (SESSION_DAY + timedelta(days=day_offset)).replace(hour=hour).strftime("%Y-%m-%d %H:%M:%S")


def _day(day_offset: int) -> str:
    """SESSION_DAY 之后第 day_offset 天的日期串，供 DATE 列（课包有效期、入场业务日期）使用。"""
    return (SESSION_DAY + timedelta(days=day_offset)).strftime("%Y-%m-%d")


def _seed(engine):
    """账号、档案、课次与五名会员的课包销售链路；列与 001_initial_schema.sql 对齐。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id,username,password_hash,role) VALUES "
            "(1,'booking_reception','test-unused','receptionist'),"
            "(2,'booking_member','test-unused','member'),"
            "(3,'booking_coach','test-unused','coach'),"
            "(4,'booking_admin','test-unused','admin'),"
            "(5,'booking_member2','test-unused','member')"
        ))
        connection.execute(text(
            "INSERT INTO coaches (id,name) VALUES (30,'Booking coach'),(31,'Other coach')"
        ))
        connection.execute(text(
            "INSERT INTO members (id,name,phone,status,archived_at,created_at,updated_at) VALUES "
            "(10,'Booking Alice',NULL,'active',NULL,:past,:past),"
            "(11,'Booking Bob',NULL,'active',NULL,:past,:past),"
            "(12,'Booking Carol',NULL,'active',NULL,:past,:past),"
            "(13,'Booking Dave',NULL,'active',NULL,:past,:past),"
            "(14,'Booking Eve',NULL,'active',NULL,:past,:past)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO member_account_links (account_id,member_id,linked_at,linked_by) VALUES "
            "(2,10,:past,1),(5,11,:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO coach_account_links (account_id,coach_id,linked_at,linked_by) VALUES (3,30,:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO courses (id,name,duration_minutes) VALUES (1,'Booking course',60)"
        ))
        connection.execute(text("INSERT INTO rooms (id,name) VALUES (1,'Booking room')"))
        connection.execute(text(
            "INSERT INTO course_sessions (id,course_id,coach_id,room_id,course_name,kind,capacity,starts_at,ends_at) VALUES "
            "(1,1,30,1,'Booking course','private',1,:s1_start,:s1_end),"
            "(2,1,30,1,'Booking course','private',1,:s1_start,:s1_end),"
            "(3,1,30,1,'Booking course','private',1,:s3_start,:s3_end),"
            "(4,1,30,1,'Booking course','private',1,'2026-01-05 02:00:00','2026-01-05 03:00:00'),"
            "(5,1,31,1,'Booking course','private',1,:s5_start,:s5_end),"
            "(6,1,30,1,'Booking course','private',1,:s6_start,:s6_end)"
        ), {
            "s1_start": _at(0, 2), "s1_end": _at(0, 3),
            "s3_start": _at(0, 3), "s3_end": _at(0, 4),
            "s5_start": _at(1, 2), "s5_end": _at(1, 3),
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
            "(5,14,'lesson_package',999.00,:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO sale_items (id,sale_order_id,member_id,kind,product_name,quantity,unit_price,line_amount) VALUES "
            "(1,1,10,'lesson_package','Ten pack',1,999.00,999.00),"
            "(2,2,11,'lesson_package','Ten pack',1,999.00,999.00),"
            "(3,3,12,'lesson_package','Ten pack',1,999.00,999.00),"
            "(4,4,13,'lesson_package','Ten pack',1,999.00,999.00),"
            "(5,5,14,'lesson_package','Ten pack',1,999.00,999.00)"
        ))
        connection.execute(text(
            "INSERT INTO lesson_package_sale_items (sale_item_id,member_id,kind,lesson_package_product_id) VALUES "
            "(1,10,'lesson_package',1),(2,11,'lesson_package',1),(3,12,'lesson_package',1),"
            "(4,13,'lesson_package',1),(5,14,'lesson_package',1)"
        ))
        # 课包 1～5 无期限；6 未生效（课次日期之后第 22 天起生效）；7 窗口覆盖课次日期（课次日期之后第 5 天截止）。
        # 课包 6、7 走独立销售链路：purchase_sale_item_id 有唯一约束，不能复用课包 1 的销售行。
        connection.execute(text(
            "INSERT INTO lesson_package_products (id,name,price,lesson_credits) VALUES (2,'Ten pack',999.00,10)"
        ))
        connection.execute(text(
            "INSERT INTO sale_orders (id,member_id,kind,total_amount,sold_at,operator_id) VALUES "
            "(6,10,'lesson_package',999.00,:past,1),(7,10,'lesson_package',999.00,:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO sale_items (id,sale_order_id,member_id,kind,product_name,quantity,unit_price,line_amount) VALUES "
            "(6,6,10,'lesson_package','Ten pack',1,999.00,999.00),"
            "(7,7,10,'lesson_package','Ten pack',1,999.00,999.00)"
        ))
        connection.execute(text(
            "INSERT INTO lesson_package_sale_items (sale_item_id,member_id,kind,lesson_package_product_id) VALUES "
            "(6,10,'lesson_package',2),(7,10,'lesson_package',2)"
        ))
        connection.execute(text(
            "INSERT INTO lesson_packages (id,member_id,product_id,purchase_sale_item_id,name,total_lessons,"
            "remaining_lessons,reserved_lessons,valid_from,valid_until) VALUES "
            "(1,10,1,1,'Ten pack',10,10,0,'2026-01-01',NULL),"
            "(2,11,1,2,'Ten pack',10,10,0,'2026-01-01',NULL),"
            "(3,12,1,3,'Ten pack',10,10,0,'2026-01-01',NULL),"
            "(4,13,1,4,'Ten pack',10,10,0,'2026-01-01',NULL),"
            "(5,14,1,5,'Ten pack',10,10,0,'2026-01-01',NULL),"
            "(6,10,2,6,'Ten pack',10,10,0,:pack6_from,NULL),"
            "(7,10,2,7,'Ten pack',10,10,0,'2026-12-01',:pack7_until)"
        ), {"pack6_from": _day(22), "pack7_until": _day(5)})


def _logic(engine) -> ReservationLogic:
    """照 src/app.py 的装配构造预约用例入口。"""
    auth = AuthService(log_config=LogConfig())
    zone = "Asia/Shanghai"
    return ReservationLogic(
        lambda: Session(engine),
        BookingService(auth, timezone_name=zone),
        CourseService(auth),
        NotificationService(auth, timezone_name=zone),
        WaitlistService(auth, timezone_name=zone),
    )


def _book(engine, actor, member_id, session_id, package_id, request_id):
    logic = _logic(engine)
    return logic.book(
        actor, BookingInput(member_id=member_id, session_id=session_id, lesson_package_id=package_id),
        request_id,
    )


def _rows(engine, sql, **params):
    with Session(engine) as session:
        return [dict(row) for row in session.execute(text(sql), params).mappings().all()]


def _one(engine, sql, **params):
    return _rows(engine, sql, **params)[0]


def _concurrent_book(engine, requests):
    """并发提交一批预约请求，返回 (结果, 异常) 列表；屏障保证同时起跑。"""
    barrier = Barrier(len(requests))
    outcomes: list[tuple[object, Exception | None]] = []

    def run(request):
        try:
            barrier.wait(60)
            view = _book(engine, *request)
            outcomes.append((view, None))
        except Exception as exc:  # noqa: BLE001 - 并发用例收集任一业务异常
            outcomes.append((None, exc))

    threads = [Thread(target=run, args=(request,)) for request in requests]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    return outcomes


REQUEST_A = "30a1b2c3-0000-4000-8000-00000000000a"
REQUEST_B = "30a1b2c3-0000-4000-8000-00000000000b"
REQUEST_C = "30a1b2c3-0000-4000-8000-00000000000c"


# ---- BOOK-01 创建预约 ----


def test_book_row_and_operation_record(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    before = datetime.now(timezone.utc).replace(tzinfo=None)

    view = _book(engine, RECEPTIONIST, 10, 1, 1, REQUEST_A)

    after = datetime.now(timezone.utc).replace(tzinfo=None)
    assert view.id > 0 and view.status == "reserved"
    assert view.member_id == 10 and view.member_name == "Booking Alice"
    assert view.session.id == 1 and view.lesson_package_id == 1
    assert view.checked_in_at is None and view.closed_at is None
    assert before <= view.booked_at.replace(tzinfo=None) <= after
    booking = _one(engine, "SELECT member_id,session_id,lesson_package_id,status,booked_at FROM bookings")
    assert (booking["member_id"], booking["session_id"], booking["lesson_package_id"]) == (10, 1, 1)
    assert booking["status"] == "reserved"
    assert before <= booking["booked_at"] <= after  # UTC 写入
    package = _one(engine, "SELECT remaining_lessons,reserved_lessons FROM lesson_packages WHERE id = 1")
    assert (package["remaining_lessons"], package["reserved_lessons"]) == (10, 1)
    record = _one(engine, "SELECT request_id,actor_id,operation,payload_hash,result_id FROM operation_records")
    assert record["request_id"] == REQUEST_A
    assert record["actor_id"] == RECEPTIONIST.account_id
    assert record["operation"] == "book" and record["result_id"] == view.id
    assert len(record["payload_hash"]) == 64


def test_book_last_seat_concurrent_one_wins(initialized_mysql_database, monkeypatch):
    """同一课次最后一席的两路并发预约只成功一个。

    被测的保护是「count_occupied 用锁定当前读」。第二个 Barrier 放在幂等预查
    get_by_request 之后：两个事务都已建立读取快照（计数 0）、尚未取任何业务锁。
    放行后胜者先取课次行锁完成预约提交；败者在课次行锁上等到胜者提交，随后
    count_occupied 以锁定当前读重新计数读到占满抛 CapacityExceeded，不沿用旧
    快照放行第二人。两个线程用不同会员账号（账号行、会员行、课包行互不相同），
    只在被测的课次锁上排队。
    """
    engine = initialized_mysql_database
    _seed(engine)
    holding_snapshot = Barrier(2)
    waited = local()
    original_get_request = OperationRepository.get_by_request

    def get_request_then_wait(self, request_id):
        result = original_get_request(self, request_id)
        if not getattr(waited, "done", False):
            waited.done = True
            holding_snapshot.wait(60)
        return result

    monkeypatch.setattr(OperationRepository, "get_by_request", get_request_then_wait)
    outcomes = _concurrent_book(engine, [
        (MEMBER10, 10, 1, 1, REQUEST_A),
        (MEMBER11, 11, 1, 2, REQUEST_B),
    ])

    assert sum(1 for _, exc in outcomes if exc is None) == 1
    assert sum(1 for _, exc in outcomes if isinstance(exc, CapacityExceeded)) == 1
    assert len(_rows(engine, "SELECT id FROM bookings WHERE session_id = 1")) == 1
    # 胜者可能是任一会员（各自竞争同一席位），两课包合计恰有一份占用。
    packages = {row["id"]: row["reserved_lessons"] for row in _rows(
        engine, "SELECT id,reserved_lessons FROM lesson_packages WHERE id IN (1,2)")}
    assert sorted(packages.values()) == [0, 1]


def test_book_distinct_rows_concurrent_both_commit(initialized_mysql_database, monkeypatch):
    """不同会员、不同课次、不同课包的并发预约都提交。

    空表上 find_for_member_session / count_occupied / has_member_conflict 都是
    不命中行的锁定读，在 bookings 留下间隙锁；两个事务都持锁后插入彼此成环，
    MySQL 以 1213 回滚一方，由 _book_once 在原请求编号上重试一次兜底。第二个
    Barrier 放在插入前的最后一个锁定读之后，让死锁每次都发生，不依赖线程时序。
    """
    engine = initialized_mysql_database
    _seed(engine)
    holding_reads = Barrier(2)
    waited = local()
    original_conflict = BookingRepository.has_member_conflict

    def conflict_then_wait(self, member_id, window):
        conflicted = original_conflict(self, member_id, window)
        if not getattr(waited, "done", False):
            waited.done = True
            holding_reads.wait(60)
        return conflicted

    monkeypatch.setattr(BookingRepository, "has_member_conflict", conflict_then_wait)
    outcomes = _concurrent_book(engine, [
        (MEMBER10, 10, 1, 1, REQUEST_A),
        (MEMBER11, 11, 6, 2, REQUEST_B),
    ])

    assert all(exc is None for _, exc in outcomes), outcomes
    assert len(_rows(engine, "SELECT id FROM bookings")) == 2
    packages = {row["id"]: row["reserved_lessons"] for row in _rows(
        engine, "SELECT id,reserved_lessons FROM lesson_packages WHERE id IN (1,2)")}
    assert packages == {1: 1, 2: 1}
    assert len(_rows(engine, "SELECT id FROM operation_records")) == 2


def test_book_same_request_id_concurrent_plays_back_winner(initialized_mysql_database):
    """同一请求编号的两路并发预约返回同一结果，只落一条记录。

    被测的保护是账号行锁：两个线程用同一操作者，verify_actor 的账号行锁把第二
    个事务串行到第一个提交之后，后到者首次读取操作记录即命中并回放胜者结果——
    并发竞态落到 operation_records 唯一约束是账号锁之后仍同帧提交时的最后防线。
    """
    engine = initialized_mysql_database
    _seed(engine)

    outcomes = _concurrent_book(engine, [
        (RECEPTIONIST, 10, 1, 1, REQUEST_A),
        (RECEPTIONIST, 10, 1, 1, REQUEST_A),
    ])

    assert all(exc is None for _, exc in outcomes), outcomes
    assert outcomes[0][0].id == outcomes[1][0].id
    assert len(_rows(engine, "SELECT id FROM operation_records")) == 1
    assert len(_rows(engine, "SELECT id FROM bookings")) == 1


def test_book_same_member_session_concurrent_conflict(initialized_mysql_database):
    """同一会员同一课次的两路并发预约只成功一个。

    两个操作者（不同账号）的事务在会员行锁上排队：胜者提交后败者取得锁，锁内
    重复检查 find_for_member_session 命中既有预约抛 ConflictError；
    uq_booking_member_session 唯一约束是重复检查遗漏时的最后防线。
    """
    engine = initialized_mysql_database
    _seed(engine)

    outcomes = _concurrent_book(engine, [
        (RECEPTIONIST, 10, 1, 1, REQUEST_A),
        (ADMIN, 10, 1, 1, REQUEST_B),
    ])

    assert sum(1 for _, exc in outcomes if exc is None) == 1
    assert sum(1 for _, exc in outcomes if isinstance(exc, ConflictError)) == 1


def test_book_member_overlap_conflict(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)
    payload = lambda session_id: BookingInput(member_id=10, session_id=session_id, lesson_package_id=1)

    assert _book(engine, RECEPTIONIST, 10, 1, 1, REQUEST_A).id > 0
    # 同时段课次重叠：半开区间判定冲突；相邻课次（紧邻不算冲突）可约。
    with pytest.raises(ScheduleConflict):
        logic.book(RECEPTIONIST, payload(2), REQUEST_B)
    with pytest.raises(PermissionDenied):
        logic.book(MEMBER10, BookingInput(member_id=11, session_id=3, lesson_package_id=1), REQUEST_B)
    assert _book(engine, RECEPTIONIST, 10, 3, 1, REQUEST_B).id > 0
    package = _one(engine, "SELECT reserved_lessons FROM lesson_packages WHERE id = 1")
    assert package["reserved_lessons"] == 2


def test_book_archived_member_rejected(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE members SET status = 'archived', archived_at = :past WHERE id = 10"
        ), {"past": PAST})
    logic = _logic(engine)

    with pytest.raises(InvalidState):
        logic.book(
            RECEPTIONIST,
            BookingInput(member_id=10, session_id=1, lesson_package_id=1),
            REQUEST_A,
        )
    assert _rows(engine, "SELECT id FROM bookings") == []
    assert _rows(engine, "SELECT id FROM operation_records") == []
    package = _one(engine, "SELECT reserved_lessons FROM lesson_packages WHERE id = 1")
    assert package["reserved_lessons"] == 0


def test_book_package_date_eligibility(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)

    # 课次日期是 SESSION_DAY 当天（门店时区上午）：未生效的课包不合格。
    with pytest.raises(LessonPackageNotEligible):
        logic.book(RECEPTIONIST, BookingInput(member_id=10, session_id=1, lesson_package_id=6), REQUEST_A)
    assert _rows(engine, "SELECT id FROM bookings") == []
    # 窗口覆盖课次日期的课包与无期限课包可正常预约（两个课次避免同会员同课次唯一约束）；
    # 过期拒绝的边界由服务单元用例覆盖。
    assert _book(engine, RECEPTIONIST, 10, 1, 7, REQUEST_B).id > 0
    assert _book(engine, RECEPTIONIST, 10, 3, 1, REQUEST_C).id > 0


def test_book_failure_leaves_no_residue(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)

    assert _book(engine, RECEPTIONIST, 10, 1, 1, REQUEST_A).id > 0
    with pytest.raises(ScheduleConflict):
        logic.book(
            RECEPTIONIST,
            BookingInput(member_id=10, session_id=2, lesson_package_id=1),
            REQUEST_B,
        )
    assert len(_rows(engine, "SELECT id FROM bookings")) == 1
    package = _one(engine, "SELECT reserved_lessons FROM lesson_packages WHERE id = 1")
    assert package["reserved_lessons"] == 1
    assert len(_rows(engine, "SELECT id FROM operation_records")) == 1


def test_book_foreign_package_fk_guard(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)

    # 课包 2 属会员 11：复合外键 (lesson_package_id, member_id) 拒绝他人课包的预约行。
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO bookings (member_id,session_id,lesson_package_id,status,booked_at) "
                "VALUES (10,1,2,'reserved',:past)"
            ), {"past": PAST})


# ---- BOOK-02 取消预约 ----


def test_cancel_updates_package_and_booking(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    view = _book(engine, RECEPTIONIST, 10, 1, 1, REQUEST_A)
    before = datetime.now(timezone.utc).replace(tzinfo=None)
    logic = _logic(engine)

    cancelled = logic.cancel(RECEPTIONIST, view.id, REQUEST_B)

    after = datetime.now(timezone.utc).replace(tzinfo=None)
    assert cancelled.status == "cancelled" and cancelled.closed_at is not None
    assert cancelled.checked_in_at is None
    assert before <= cancelled.closed_at.replace(tzinfo=None) <= after
    row = _one(engine, "SELECT status,checked_in_at,closed_at FROM bookings")
    assert row["status"] == "cancelled" and row["checked_in_at"] is None
    assert before <= row["closed_at"] <= after
    package = _one(engine, "SELECT remaining_lessons,reserved_lessons FROM lesson_packages WHERE id = 1")
    assert (package["remaining_lessons"], package["reserved_lessons"]) == (10, 0)
    operations = _rows(engine, "SELECT operation FROM operation_records ORDER BY id")
    assert [item["operation"] for item in operations] == ["book", "cancel_booking"]


def test_cancel_twice_no_double_release(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    view = _book(engine, RECEPTIONIST, 10, 1, 1, REQUEST_A)
    logic = _logic(engine)
    first = logic.cancel(RECEPTIONIST, view.id, REQUEST_B)

    replay = logic.cancel(RECEPTIONIST, view.id, REQUEST_B)
    with pytest.raises(InvalidState):
        logic.cancel(RECEPTIONIST, view.id, REQUEST_A.replace("a", "c"))

    # 同编号回放返回同一结果不重复释放；不同编号对已取消预约抛状态冲突。
    assert replay.id == first.id and replay.closed_at == first.closed_at
    package = _one(engine, "SELECT remaining_lessons,reserved_lessons FROM lesson_packages WHERE id = 1")
    assert (package["remaining_lessons"], package["reserved_lessons"]) == (10, 0)
    cancels = _rows(engine, "SELECT id FROM operation_records WHERE operation = 'cancel_booking'")
    assert len(cancels) == 1


def test_cancel_rejected_after_entry(initialized_mysql_database):
    """已有入场记录的预约拒绝取消（入场侧由入场单元覆盖，本分支交付取消侧）。"""
    engine = initialized_mysql_database
    _seed(engine)
    view = _book(engine, RECEPTIONIST, 10, 1, 1, REQUEST_A)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO gym_entries (member_id,source_kind,booking_id,business_date,entered_at,operator_id) "
            "VALUES (10,'booking',:booking_id,:business_date,:entered,1)"
        ), {"booking_id": view.id, "business_date": _day(0),
            "entered": datetime.now(timezone.utc).replace(tzinfo=None)})
    logic = _logic(engine)

    with pytest.raises(InvalidState):
        logic.cancel(RECEPTIONIST, view.id, REQUEST_B)

    row = _one(engine, "SELECT status,closed_at FROM bookings")
    assert row["status"] == "reserved" and row["closed_at"] is None
    package = _one(engine, "SELECT reserved_lessons FROM lesson_packages WHERE id = 1")
    assert package["reserved_lessons"] == 1
    assert len(_rows(engine, "SELECT id FROM gym_entries")) == 1


# ---- BOOK-03/04/05 查询、名单与列表 ----


def test_list_bookings_statuses_reflect_lifecycle(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    with engine.begin() as connection:
        # 五个课次各一条预约，覆盖全部状态；时间列按表 CHECK 组合填写。
        connection.execute(text(
            "INSERT INTO bookings (id,member_id,session_id,lesson_package_id,status,booked_at,checked_in_at,closed_at) VALUES "
            "(1,10,1,1,'reserved',:past,NULL,NULL),"
            "(2,10,2,1,'checked_in',:past,:checkin,NULL),"
            "(3,10,3,1,'completed',:past,:checkin,:closed),"
            "(4,10,4,1,'cancelled',:past,NULL,:closed),"
            "(5,10,6,1,'no_show',:past,NULL,:closed)"
        ), {"past": PAST, "checkin": PAST + timedelta(hours=1), "closed": PAST + timedelta(hours=2)})
    logic = _logic(engine)

    page = logic.list_bookings(RECEPTIONIST, BookingQuery(paging=PageRequest()))
    # 排序按课次开始时刻降序、预约 id 降序：课次 6 → 3 → 2 → 1 → 4。
    assert [view.id for view in page.items] == [5, 3, 2, 1, 4] and page.total == 5
    assert [view.status for view in page.items] == [
        "no_show", "completed", "checked_in", "reserved", "cancelled",
    ]
    for status in ("reserved", "checked_in", "completed", "cancelled", "no_show"):
        filtered = logic.list_bookings(RECEPTIONIST, BookingQuery(status=status, paging=PageRequest()))
        assert filtered.total == 1 and filtered.items[0].status == status
    # 会员本人只看到自己的记录；不存在的筛选返回空页。
    mine = logic.list_bookings(MEMBER10, BookingQuery(paging=PageRequest()))
    assert mine.total == 5
    assert logic.list_bookings(
        RECEPTIONIST, BookingQuery(status="reserved", member_id=11, paging=PageRequest()),
    ).total == 0


def test_list_bookings_coach_roster(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    with engine.begin() as connection:
        # 教练 30 的课次 1、6 与教练 31 的课次 5 各一条预约。
        connection.execute(text(
            "INSERT INTO bookings (id,member_id,session_id,lesson_package_id,status,booked_at) VALUES "
            "(1,10,1,1,'reserved',:past),(2,11,6,2,'reserved',:past),(3,10,5,1,'reserved',:past)"
        ), {"past": PAST})
    logic = _logic(engine)

    roster = logic.list_bookings(COACH, BookingQuery(paging=PageRequest()))
    # 教练名单只含本人课次的预约：课次 5（教练 31）不在结果里；开始时刻降序。
    assert [view.id for view in roster.items] == [2, 1] and roster.total == 2
    assert {view.session.id for view in roster.items} == {1, 6}
    assert logic.list_bookings(ADMIN, BookingQuery(paging=PageRequest())).total == 3


def test_coaching_authorization_follows_booking_lifecycle(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    view = _book(engine, RECEPTIONIST, 10, 1, 1, REQUEST_A)
    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        with session.begin():
            repo = BookingRepository(session)
            # 预约创建后体测授权关系成立；课次未开课时段内查询为真。
            assert repo.has_current_coaching_booking(10, 30, at=now) is True
    logic = _logic(engine)
    logic.cancel(RECEPTIONIST, view.id, REQUEST_B)
    with Session(engine) as session:
        with session.begin():
            assert BookingRepository(session).has_current_coaching_booking(10, 30, at=now) is False


def test_waitlist_mutex_rejects_book(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO waitlist_entries (member_id,session_id,lesson_package_id,status) "
            "VALUES (10,1,1,'waiting')"
        ))
    logic = _logic(engine)

    with pytest.raises(ConflictError):
        logic.book(
            RECEPTIONIST,
            BookingInput(member_id=10, session_id=1, lesson_package_id=1),
            REQUEST_A,
        )
    assert _rows(engine, "SELECT id FROM bookings") == []
    assert _rows(engine, "SELECT id FROM operation_records") == []


def test_get_booking_by_request_replays_view(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    view = _book(engine, RECEPTIONIST, 10, 1, 1, REQUEST_A)
    other = _book(engine, RECEPTIONIST, 12, 5, 3, REQUEST_B)  # 课次 5 的教练是 31
    logic = _logic(engine)

    replayed = logic.get_booking_by_request(RECEPTIONIST, REQUEST_A)
    assert replayed.id == view.id and replayed.status == "reserved"
    with pytest.raises(NotFoundError):
        logic.get_booking_by_request(RECEPTIONIST, REQUEST_C)
    # 教练 30 看不到教练 31 课次的预约；会员本人可见。
    with pytest.raises(NotFoundError):
        logic.get_booking_by_request(COACH, REQUEST_B)
    assert logic.get_booking_by_request(MEMBER10, REQUEST_A).id == view.id
