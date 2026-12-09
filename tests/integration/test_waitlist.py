"""WAI-01～05 与 JOB-02：在 MySQL 结构上验证候补的入队、退出、查询、递补、关闭与核对。

种子照 test_bookings.py 的直插模式，销售链路（订单、销售行、课包）逐列对照
sql/001_initial_schema.sql 补齐非空列；依赖队列次序的候补行显式给出加入时刻。
递补、关闭与通知的断言全部读库，不经命令行界面。并发用例的两个线程各用
不同的账号，系统入口的递补没有操作者与账号锁；两个线程只在被测的行锁上
排队，窗口用带超时的屏障与事件固定。
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier, BrokenBarrierError, Event, Thread, local

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.config import LogConfig
from src.db.course_repo import SessionRepository
from src.db.member_repo import MemberRepository
from src.errors import (
    ConflictError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
    SessionNotFull,
    StorageError,
)
from src.logic.reservation_logic import ReservationLogic
from src.models.contracts import (
    Actor,
    BookingInput,
    PageRequest,
    WaitlistInput,
    WaitlistQuery,
)
from src.services.auth_service import AuthService
from src.services.booking_service import BookingService
from src.services.course_service import CourseService
from src.services.notification_service import NotificationService
from src.services.waitlist_service import WaitlistService

# 种子档案的时间戳固定在过去；课次用远未来时刻避开「已开课」边界，
# 已开课场景用过去的开始时刻直接预置。
PAST = datetime(2026, 1, 1, 0, 0, 0)
JOINED_A = datetime(2026, 6, 1, 0, 0, 0)
JOINED_B = datetime(2026, 6, 1, 0, 0, 1)
JOINED_C = datetime(2026, 6, 1, 0, 0, 2)
DESK1 = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
MEMBER10 = Actor(account_id=2, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=30)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
MEMBER11 = Actor(account_id=5, role="member", member_id=11, coach_id=None)
# 并发用例的第二操作者：身份复核先锁定操作者账号行，同一账号的两线程会在
# 账号行锁上排队，走不到被测的竞争面，所以每个并发场景都另建操作者账号。
DESK2 = Actor(account_id=6, role="receptionist", member_id=None, coach_id=None)
MEMBER13 = Actor(account_id=8, role="member", member_id=13, coach_id=None)
RID_A = "6a1d2e3f-0000-4000-8000-00000000000a"
RID_B = "6a1d2e3f-0000-4000-8000-00000000000b"
RID_C = "6a1d2e3f-0000-4000-8000-00000000000c"
RID_CANCEL = "6a1d2e3f-0000-4000-8000-00000000000d"
RID_BOOK = "6a1d2e3f-0000-4000-8000-00000000000e"


def _seed(engine):
    """账号、档案、课次与五名会员的课包销售链路；列与 001_initial_schema.sql 对齐。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id,username,password_hash,role) VALUES "
            "(1,'waitlist_reception','test-unused','receptionist'),"
            "(2,'waitlist_member10','test-unused','member'),"
            "(3,'waitlist_coach','test-unused','coach'),"
            "(4,'waitlist_admin','test-unused','admin'),"
            "(5,'waitlist_member11','test-unused','member'),"
            "(6,'waitlist_reception2','test-unused','receptionist'),"
            "(8,'waitlist_member13','test-unused','member')"
        ))
        connection.execute(text(
            "INSERT INTO coaches (id,name) VALUES (30,'Waitlist coach'),(31,'Other coach')"
        ))
        connection.execute(text(
            "INSERT INTO members (id,name,phone,status,archived_at,created_at,updated_at) VALUES "
            "(10,'Waitlist Alice',NULL,'active',NULL,:past,:past),"
            "(11,'Waitlist Bob',NULL,'active',NULL,:past,:past),"
            "(12,'Waitlist Carol',NULL,'active',NULL,:past,:past),"
            "(13,'Waitlist Dave',NULL,'active',NULL,:past,:past),"
            "(14,'Waitlist Eve',NULL,'active',NULL,:past,:past)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO member_account_links (account_id,member_id,linked_at,linked_by) VALUES "
            "(2,10,:past,1),(5,11,:past,1),(8,13,:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO coach_account_links (account_id,coach_id,linked_at,linked_by) VALUES (3,30,:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO courses (id,name,duration_minutes) VALUES (1,'Waitlist course',60)"
        ))
        connection.execute(text("INSERT INTO rooms (id,name) VALUES (1,'Waitlist room')"))
        connection.execute(text(
            "INSERT INTO course_sessions (id,course_id,coach_id,room_id,course_name,kind,capacity,starts_at,ends_at) VALUES "
            "(1,1,30,1,'Waitlist course','private',1,'2028-01-10 02:00:00','2028-01-10 03:00:00'),"
            "(2,1,30,1,'Waitlist course','private',1,'2028-01-11 02:00:00','2028-01-11 03:00:00'),"
            "(3,1,30,1,'Waitlist course','private',1,'2028-01-12 02:00:00','2028-01-12 03:00:00'),"
            "(4,1,30,1,'Waitlist course','private',1,'2026-01-05 02:00:00','2026-01-05 03:00:00'),"
            "(5,1,31,1,'Waitlist course','private',1,'2028-01-13 02:00:00','2028-01-13 03:00:00'),"
            "(6,1,30,1,'Waitlist course','private',1,'2028-01-14 02:00:00','2028-01-14 03:00:00')"
        ))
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
        connection.execute(text(
            "INSERT INTO lesson_packages (id,member_id,product_id,purchase_sale_item_id,name,total_lessons,"
            "remaining_lessons,reserved_lessons,valid_from,valid_until) VALUES "
            "(1,10,1,1,'Ten pack',10,10,0,'2026-01-01',NULL),"
            "(2,11,1,2,'Ten pack',10,10,0,'2026-01-01',NULL),"
            "(3,12,1,3,'Ten pack',10,10,0,'2026-01-01',NULL),"
            "(4,13,1,4,'Ten pack',10,10,0,'2026-01-01',NULL),"
            "(5,14,1,5,'Ten pack',10,10,0,'2026-01-01',NULL)"
        ))


def _logic(engine) -> ReservationLogic:
    """照 src/app.py 的装配构造预约用例入口（含候补编排与核对任务）。"""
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


def _cancel_via_sql(engine, booking_id, package_id):
    """SQL 夹具把预约改成已取消并释放课包占用，模拟取消已提交、递补尚未发生。"""
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE bookings SET status = 'cancelled', closed_at = :past WHERE id = :id"
        ), {"past": PAST, "id": booking_id})
        connection.execute(text(
            "UPDATE lesson_packages SET reserved_lessons = reserved_lessons - 1 WHERE id = :package_id"
        ), {"package_id": package_id})


def _waitlist_via_sql(engine, waitlist_id, member_id, session_id, package_id, *, status, joined_at):
    """SQL 夹具直接造候补行；加入时刻显式给出以固定队列次序。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO waitlist_entries (id,member_id,session_id,lesson_package_id,status,joined_at) "
            "VALUES (:id,:member_id,:session_id,:package_id,:status,:joined_at)"
        ), {"id": waitlist_id, "member_id": member_id, "session_id": session_id,
            "package_id": package_id, "status": status, "joined_at": joined_at})


def _rows(engine, sql, **params):
    with Session(engine) as session:
        return [dict(row) for row in session.execute(text(sql), params).mappings().all()]


def _one(engine, sql, **params):
    return _rows(engine, sql, **params)[0]


def _occupied(engine, session_id):
    """数课次当前占用：与预约服务占用计数的口径一致（已预约与已签到）。"""
    return _one(
        engine,
        "SELECT COUNT(*) AS n FROM bookings "
        "WHERE session_id = :sid AND status IN ('reserved','checked_in')",
        sid=session_id,
    )["n"]


def _meet(barrier: Barrier, step: str) -> None:
    """在屏障会合；超时说明对方线程没有到达，转成写明步骤的断言失败。"""
    try:
        barrier.wait(60)
    except BrokenBarrierError:
        raise AssertionError(f"并发会合超时：{step}") from None


def _await(event: Event, step: str) -> None:
    """等待另一线程的宣布；超时转成写明步骤的断言失败。"""
    if not event.wait(15):
        raise AssertionError(f"并发等待超时：{step}")


def _run_pair(fns):
    """并发执行两个无参函数并收集 (结果, 异常) 列表。

    两个任务都提交之后才收结果，各带 60 秒超时；线程里的异常经结果传回
    主线程断言，不在工作线程内直接失败。
    """
    outcomes: list[tuple[object, BaseException | None]] = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(fn) for fn in fns]
        for future in futures:
            try:
                outcomes.append((future.result(timeout=60), None))
            except BaseException as exc:  # noqa: BLE001 - 并发用例收集任一异常
                outcomes.append((None, exc))
    return outcomes


# ---- WAI-01 加入候补 ----


def test_join_requires_full_session(initialized_mysql_database):
    """课次尚有空位时不能入队：候补只为满员课次存在，抛 SessionNotFull（合同 16.3.2）。"""
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)

    with pytest.raises(SessionNotFull) as exc:
        logic.join_waitlist(
            DESK1, WaitlistInput(member_id=10, session_id=1, lesson_package_id=1), RID_A,
        )

    assert isinstance(exc.value, InvalidState)
    assert str(exc.value) == "该课次尚有空位，请直接预约"
    assert _rows(engine, "SELECT id FROM waitlist_entries") == []
    assert _rows(engine, "SELECT id FROM operation_records") == []


def test_join_and_rejoin_history(initialized_mysql_database):
    """退出的候补可以重新入队生成新记录；被关闭的候补历史不允许再次加入。"""
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    logic = _logic(engine)
    payload = WaitlistInput(member_id=10, session_id=1, lesson_package_id=1)

    first = logic.join_waitlist(DESK1, payload, RID_A)
    assert first.status == "waiting" and first.queue_position == 1
    left = logic.leave_waitlist(DESK1, first.id)
    assert left.status == "cancelled" and left.closed_at is not None

    again = logic.join_waitlist(DESK1, payload, RID_B)
    assert again.id != first.id and again.status == "waiting"

    # 关闭是系统动作，SQL 夹具直接预置终态后再尝试入队。
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE waitlist_entries SET status = 'closed', closed_at = :past WHERE id = :id"
        ), {"past": PAST, "id": again.id})

    with pytest.raises(InvalidState) as exc:
        logic.join_waitlist(DESK1, payload, RID_C)

    assert str(exc.value) == "该会员在该课次的候补已被关闭，不能再次加入"
    entries = _rows(engine, "SELECT id,status FROM waitlist_entries ORDER BY id")
    assert [(row["id"], row["status"]) for row in entries] == [(1, "cancelled"), (2, "closed")]
    records = _rows(engine, "SELECT request_id FROM operation_records ORDER BY id")
    assert [row["request_id"] for row in records] == [RID_A, RID_B]


def test_join_keeps_package_reserved(initialized_mysql_database):
    """候补期间不改课包的课节占用：入队后课包余额与占用列保持原样（合同 15.2.7）。"""
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    logic = _logic(engine)

    view = logic.join_waitlist(
        DESK1, WaitlistInput(member_id=10, session_id=1, lesson_package_id=1), RID_A,
    )

    assert view.status == "waiting"
    packages = {
        row["id"]: (row["remaining_lessons"], row["reserved_lessons"])
        for row in _rows(
            engine,
            "SELECT id,remaining_lessons,reserved_lessons FROM lesson_packages WHERE id IN (1,4)",
        )
    }
    assert packages == {1: (10, 0), 4: (10, 1)}
    assert _occupied(engine, 1) == 1


def test_join_request_id_replay(initialized_mysql_database):
    """同一请求编号重试回放原候补；内容或操作者不同抛冲突（合同 12.7.1）。"""
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    logic = _logic(engine)
    payload = WaitlistInput(member_id=10, session_id=1, lesson_package_id=1)

    first = logic.join_waitlist(DESK1, payload, RID_A)

    replayed = logic.join_waitlist(DESK1, payload, RID_A)
    assert replayed.id == first.id and replayed.status == "waiting"
    with pytest.raises(ConflictError):
        logic.join_waitlist(
            DESK1, WaitlistInput(member_id=11, session_id=1, lesson_package_id=2), RID_A,
        )
    with pytest.raises(ConflictError):
        logic.join_waitlist(ADMIN, payload, RID_A)
    # 原操作者可以按编号核实当前结果；其他账号对同一编号按不存在处理。
    assert logic.get_waitlist_by_request(DESK1, RID_A).id == first.id
    with pytest.raises(NotFoundError):
        logic.get_waitlist_by_request(MEMBER10, RID_A)
    assert len(_rows(engine, "SELECT id FROM waitlist_entries")) == 1
    assert len(_rows(engine, "SELECT id FROM operation_records")) == 1


# ---- WAI-02 退出候补 ----


def test_leave_states(initialized_mysql_database):
    """退出候补的状态分支：等待中改已退出，重复退出与已关闭幂等，已转正拒绝。"""
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    _waitlist_via_sql(engine, 1, 10, 1, 1, status="waiting", joined_at=JOINED_A)
    _waitlist_via_sql(engine, 2, 11, 1, 2, status="waiting", joined_at=JOINED_B)
    logic = _logic(engine)

    left = logic.leave_waitlist(DESK1, 1)
    assert left.status == "cancelled" and left.closed_at is not None
    assert left.booking_id is None
    again = logic.leave_waitlist(DESK1, 1)
    assert again.status == "cancelled" and again.closed_at == left.closed_at

    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE waitlist_entries SET status = 'closed', closed_at = :past WHERE id = 2"
        ), {"past": PAST})
    closed_view = logic.leave_waitlist(DESK1, 2)
    assert closed_view.status == "closed"

    # 已转正的候补引导走取消预约：预置一条属于会员 10 的预约并关联候补 1。
    _book_via_sql(engine, 2, 10, 1, 1)
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE waitlist_entries SET status = 'promoted', booking_id = 2, closed_at = :past WHERE id = 1"
        ), {"past": PAST})
    with pytest.raises(InvalidState) as exc:
        logic.leave_waitlist(DESK1, 1)
    assert str(exc.value) == "候补已转正为正式预约，请按取消预约流程处理"


# ---- WAI-03 查询可见范围 ----


def test_member_visibility(initialized_mysql_database):
    """会员只能看到本人候补：他人详情按不存在处理，列表 total 不泄露他人记录。"""
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    _waitlist_via_sql(engine, 1, 10, 1, 1, status="waiting", joined_at=JOINED_A)
    _waitlist_via_sql(engine, 2, 11, 1, 2, status="waiting", joined_at=JOINED_B)
    logic = _logic(engine)

    assert logic.get_waitlist(MEMBER10, 1).member_id == 10
    with pytest.raises(NotFoundError):
        logic.get_waitlist(MEMBER10, 2)

    page = logic.list_waitlist(MEMBER10, WaitlistQuery(paging=PageRequest()))
    assert page.total == 1 and [view.id for view in page.items] == [1]
    # 用他人编号筛选不会扩大范围：会员范围覆盖查询条件。
    filtered = logic.list_waitlist(MEMBER10, WaitlistQuery(member_id=11, paging=PageRequest()))
    assert filtered.total == 0 and filtered.items == []
    assert logic.get_waitlist(DESK1, 2).member_id == 11


def test_coach_summary_only(initialized_mysql_database):
    """教练只能查本人课次的候补人数：详情按不存在、列表按角色拒绝（合同 15.2.7）。"""
    engine = initialized_mysql_database
    _seed(engine)
    _waitlist_via_sql(engine, 1, 10, 1, 1, status="waiting", joined_at=JOINED_A)
    _waitlist_via_sql(engine, 2, 11, 1, 2, status="waiting", joined_at=JOINED_B)
    _waitlist_via_sql(engine, 3, 12, 5, 3, status="waiting", joined_at=JOINED_C)
    logic = _logic(engine)

    summary = logic.get_waitlist_summary(COACH, 1)
    assert summary.session_id == 1 and summary.waiting_count == 2
    with pytest.raises(NotFoundError):
        logic.get_waitlist_summary(COACH, 5)  # 教练 31 的课次，越权按不存在
    with pytest.raises(NotFoundError):
        logic.get_waitlist_summary(MEMBER10, 1)  # 会员使用列表入口
    with pytest.raises(NotFoundError):
        logic.get_waitlist(COACH, 1)
    with pytest.raises(PermissionDenied) as exc:
        logic.list_waitlist(COACH, WaitlistQuery(paging=PageRequest()))
    assert str(exc.value) == "教练请使用候补人数查询"
    assert logic.get_waitlist_summary(ADMIN, 1).waiting_count == 2


def test_receptionist_full_queue(initialized_mysql_database):
    """前台列表见完整队列并可按会员、课次与状态筛选；total 与内容同条件同快照。"""
    engine = initialized_mysql_database
    _seed(engine)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO waitlist_entries (id,member_id,session_id,lesson_package_id,status,joined_at,closed_at) VALUES "
            "(1,10,1,1,'cancelled',:a,:past),"
            "(2,11,1,2,'waiting',:b,NULL),"
            "(3,10,1,1,'waiting',:c,NULL)"
        ), {"a": JOINED_A, "b": JOINED_B, "c": JOINED_C, "past": PAST})
    logic = _logic(engine)

    page = logic.list_waitlist(DESK1, WaitlistQuery(paging=PageRequest()))
    assert page.total == 3
    assert [(view.id, view.status, view.queue_position) for view in page.items] == [
        (1, "cancelled", None), (2, "waiting", 1), (3, "waiting", 2),
    ]
    by_member = logic.list_waitlist(DESK1, WaitlistQuery(member_id=10, paging=PageRequest()))
    assert by_member.total == 2 and [view.id for view in by_member.items] == [1, 3]
    waiting = logic.list_waitlist(DESK1, WaitlistQuery(status="waiting", paging=PageRequest()))
    assert waiting.total == 2 and [view.id for view in waiting.items] == [2, 3]
    other_session = logic.list_waitlist(DESK1, WaitlistQuery(session_id=2, paging=PageRequest()))
    assert other_session.total == 0
    paged = logic.list_waitlist(DESK1, WaitlistQuery(paging=PageRequest(page=1, page_size=2)))
    assert paged.total == 3 and [view.id for view in paged.items] == [1, 2]
    mine = logic.list_waitlist(MEMBER10, WaitlistQuery(paging=PageRequest()))
    assert mine.total == 2 and [view.id for view in mine.items] == [1, 3]


# ---- WAI-04 递补 ----


def test_promote_after_cancel(initialized_mysql_database):
    """取消预约提交后自动递补：预约、占用、转正与通知在各自事务里全部可见。"""
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    _waitlist_via_sql(engine, 1, 11, 1, 2, status="waiting", joined_at=JOINED_A)
    logic = _logic(engine)

    cancelled = logic.cancel(MEMBER13, 1, RID_CANCEL)

    assert cancelled.status == "cancelled"
    booking = _one(
        engine,
        "SELECT id,member_id,session_id,lesson_package_id,status FROM bookings WHERE member_id = 11",
    )
    assert (booking["member_id"], booking["session_id"], booking["lesson_package_id"],
            booking["status"]) == (11, 1, 2, "reserved")
    entry = _one(engine, "SELECT status,booking_id,closed_at FROM waitlist_entries WHERE id = 1")
    assert entry["status"] == "promoted" and entry["booking_id"] == booking["id"]
    assert entry["closed_at"] is not None
    notes = _rows(engine, "SELECT member_id,session_id,kind FROM notifications")
    assert [(row["member_id"], row["session_id"], row["kind"]) for row in notes] == [
        (11, 1, "waitlist_promoted"),
    ]
    packages = {
        row["id"]: row["reserved_lessons"]
        for row in _rows(
            engine, "SELECT id,reserved_lessons FROM lesson_packages WHERE id IN (2,4)",
        )
    }
    assert packages == {2: 1, 4: 0}
    assert _occupied(engine, 1) == 1


def test_promote_rolls_back_together(initialized_mysql_database, monkeypatch):
    """递补事务内通知写入失败：预约创建、课节占用与转正整体回滚，候补仍等待中。"""
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    _waitlist_via_sql(engine, 1, 11, 1, 2, status="waiting", joined_at=JOINED_A)
    _cancel_via_sql(engine, 1, 4)  # 空位已存在，只差递补事务
    logic = _logic(engine)
    original_create = NotificationService.create_waitlist_notification

    def create_fails_on_promote(self, session, member_id, session_id, kind, created_at):
        if kind == "waitlist_promoted":
            raise SQLAlchemyError("INSERT INTO notifications ...")
        return original_create(self, session, member_id, session_id, kind, created_at)

    monkeypatch.setattr(NotificationService, "create_waitlist_notification", create_fails_on_promote)

    with pytest.raises(StorageError) as exc:
        logic._promote_session(1)

    assert str(exc.value) == "候补递补失败"
    entry = _one(engine, "SELECT status,booking_id,closed_at FROM waitlist_entries WHERE id = 1")
    assert entry["status"] == "waiting" and entry["booking_id"] is None
    assert entry["closed_at"] is None
    assert _rows(engine, "SELECT id FROM bookings WHERE member_id = 11") == []
    package = _one(engine, "SELECT reserved_lessons FROM lesson_packages WHERE id = 2")
    assert package["reserved_lessons"] == 0
    assert _rows(engine, "SELECT id FROM notifications") == []
    assert _occupied(engine, 1) == 0


def test_promote_skips_when_no_vacancy(initialized_mysql_database):
    """取消腾出的空位被普通预约占走时递补零写入：候补保持等待、不发通知。"""
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    _waitlist_via_sql(engine, 1, 11, 1, 2, status="waiting", joined_at=JOINED_A)
    _cancel_via_sql(engine, 1, 4)
    _book_via_sql(engine, 2, 12, 1, 3)  # 另一会员的普通预约占住唯一席位
    logic = _logic(engine)

    assert logic._promote_session(1) is False

    entry = _one(engine, "SELECT status,booking_id,closed_at FROM waitlist_entries WHERE id = 1")
    assert entry["status"] == "waiting" and entry["booking_id"] is None
    assert entry["closed_at"] is None
    assert _rows(engine, "SELECT id FROM bookings WHERE member_id = 11") == []
    assert _rows(engine, "SELECT id FROM notifications") == []
    package = _one(engine, "SELECT reserved_lessons FROM lesson_packages WHERE id = 2")
    assert package["reserved_lessons"] == 0
    assert _occupied(engine, 1) == 1


def test_promote_closes_ineligible_head(initialized_mysql_database, monkeypatch):
    """队首资格失效时关闭并通知，再在独立事务里递补下一位（合同 16.3.3）。

    预置会员 10 的课包已作废（队首资格失效）、会员 11 的课包资格完好。
    包装关闭单个候补的内部方法：原方法返回后立刻读库，确认队首已关闭且有
    关闭通知、第二位仍在等待且没有预约——证明下一位的递补发生在关闭提交
    之后的新事务里，而不是同一事务里的顺手写入。
    """
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 2, 4)
    _waitlist_via_sql(engine, 1, 10, 2, 1, status="waiting", joined_at=JOINED_A)
    _waitlist_via_sql(engine, 2, 11, 2, 2, status="waiting", joined_at=JOINED_B)
    with engine.begin() as connection:
        connection.execute(text("UPDATE lesson_packages SET status = 'void' WHERE id = 1"))
    _cancel_via_sql(engine, 1, 4)
    logic = _logic(engine)
    original_close = ReservationLogic._close_one
    closed_ids: list[int] = []

    def close_then_probe(self, head):
        original_close(self, head)
        closed_ids.append(head.id)
        if head.id == 1:
            entry = _one(engine, "SELECT status,closed_at FROM waitlist_entries WHERE id = 1")
            assert entry["status"] == "closed" and entry["closed_at"] is not None
            notes = _rows(
                engine,
                "SELECT kind FROM notifications WHERE member_id = 10 AND session_id = 2",
            )
            assert [row["kind"] for row in notes] == ["waitlist_closed"]
            head2 = _one(engine, "SELECT status,booking_id FROM waitlist_entries WHERE id = 2")
            assert head2["status"] == "waiting" and head2["booking_id"] is None
            assert _rows(
                engine, "SELECT id FROM bookings WHERE member_id = 11 AND session_id = 2",
            ) == []

    monkeypatch.setattr(ReservationLogic, "_close_one", close_then_probe)

    assert logic._promote_session(2) is True

    assert closed_ids == [1]
    entry = _one(engine, "SELECT status,booking_id FROM waitlist_entries WHERE id = 2")
    booking = _one(
        engine, "SELECT id,status FROM bookings WHERE member_id = 11 AND session_id = 2",
    )
    assert entry["status"] == "promoted" and entry["booking_id"] == booking["id"]
    assert booking["status"] == "reserved"
    kinds = [row["kind"] for row in _rows(engine, "SELECT kind FROM notifications ORDER BY id")]
    assert kinds == ["waitlist_closed", "waitlist_promoted"]
    package = _one(engine, "SELECT reserved_lessons FROM lesson_packages WHERE id = 2")
    assert package["reserved_lessons"] == 1


# ---- WAI-05 关闭候补 ----


def test_promote_stops_at_session_boundary(initialized_mysql_database):
    """课次已开课时递补转关闭：全部等待中的候补关闭并逐条写关闭通知。"""
    engine = initialized_mysql_database
    _seed(engine)
    _waitlist_via_sql(engine, 1, 10, 4, 1, status="waiting", joined_at=JOINED_A)
    _waitlist_via_sql(engine, 2, 11, 4, 2, status="waiting", joined_at=JOINED_B)
    logic = _logic(engine)

    assert logic._promote_session(4) is False

    entries = _rows(engine, "SELECT id,status,closed_at FROM waitlist_entries ORDER BY id")
    assert all(row["status"] == "closed" and row["closed_at"] is not None for row in entries)
    notes = _rows(engine, "SELECT member_id,kind FROM notifications ORDER BY id")
    assert [(row["member_id"], row["kind"]) for row in notes] == [
        (10, "waitlist_closed"), (11, "waitlist_closed"),
    ]
    assert _rows(engine, "SELECT id FROM bookings") == []


# ---- JOB-02 候补核对任务 ----


def test_reconcile_finds_interrupted_promotion(initialized_mysql_database):
    """核对任务补做中断遗漏的递补：定位有空位的等待候补并完成转正（合同 16.3.3）。"""
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    _waitlist_via_sql(engine, 1, 11, 1, 2, status="waiting", joined_at=JOINED_A)
    _cancel_via_sql(engine, 1, 4)  # 取消已提交、递补未发生
    logic = _logic(engine)

    logic.reconcile_waitlists()

    entry = _one(engine, "SELECT status,booking_id FROM waitlist_entries WHERE id = 1")
    booking = _one(engine, "SELECT id,status FROM bookings WHERE member_id = 11")
    assert entry["status"] == "promoted" and entry["booking_id"] == booking["id"]
    assert booking["status"] == "reserved"
    kinds = [row["kind"] for row in _rows(engine, "SELECT kind FROM notifications")]
    assert kinds == ["waitlist_promoted"]
    assert _occupied(engine, 1) == 1


def test_reconcile_closes_stale_waiting(initialized_mysql_database):
    """核对任务关闭已开课课次上残留的等待候补并逐条写关闭通知。"""
    engine = initialized_mysql_database
    _seed(engine)
    _waitlist_via_sql(engine, 1, 10, 4, 1, status="waiting", joined_at=JOINED_A)
    _waitlist_via_sql(engine, 2, 11, 4, 2, status="waiting", joined_at=JOINED_B)
    logic = _logic(engine)

    logic.reconcile_waitlists()

    entries = _rows(engine, "SELECT status,closed_at FROM waitlist_entries ORDER BY id")
    assert all(row["status"] == "closed" and row["closed_at"] is not None for row in entries)
    assert len(_rows(
        engine, "SELECT id FROM notifications WHERE kind = 'waitlist_closed'",
    )) == 2
    assert _rows(engine, "SELECT id FROM bookings") == []


def test_reconcile_continues_after_failure(initialized_mysql_database, monkeypatch):
    """单个课次处理失败只记脱敏日志：后续课次仍然处理。"""
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    _waitlist_via_sql(engine, 1, 11, 1, 2, status="waiting", joined_at=JOINED_A)
    _cancel_via_sql(engine, 1, 4)
    _waitlist_via_sql(engine, 2, 10, 3, 1, status="waiting", joined_at=JOINED_B)
    logic = _logic(engine)
    original_promote = ReservationLogic._promote_session

    def promote_fails_on_first(self, session_id):
        if session_id == 1:
            raise RuntimeError("单课次处理失败")
        return original_promote(self, session_id)

    monkeypatch.setattr(ReservationLogic, "_promote_session", promote_fails_on_first)

    logic.reconcile_waitlists()

    first = _one(engine, "SELECT status FROM waitlist_entries WHERE id = 1")
    second = _one(engine, "SELECT status,booking_id FROM waitlist_entries WHERE id = 2")
    booking = _one(engine, "SELECT id FROM bookings WHERE member_id = 10 AND session_id = 3")
    assert first["status"] == "waiting"
    assert second["status"] == "promoted" and second["booking_id"] == booking["id"]


def test_empty_database_reconcile_is_silent(initialized_mysql_database):
    """没有任何候选时核对任务零副作用：不抛异常、不写任何数据。

    命令行子进程层的标准错误输出断言由入口集成用例覆盖，这里核对数据面。
    """
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)

    assert logic.reconcile_waitlists() is None

    assert _rows(engine, "SELECT id FROM waitlist_entries") == []
    assert _rows(engine, "SELECT id FROM notifications") == []
    assert _rows(engine, "SELECT id FROM operation_records") == []


# ---- 并发边界 ----


def test_concurrent_join_same_request_conflict(initialized_mysql_database, monkeypatch):
    """两个前台并发用同一请求编号为不同会员入队：后到者在锁定复核处抛冲突。

    线程甲（前台账号 A）为会员 10 入队的加锁路径：账号 1 行、档案关联读、
    会员 10 行、课次行、课包 1 行、候补行插入、操作记录插入。线程乙（前台
    账号 B）为会员 11 入队的加锁路径：账号 6 行、档案关联读、会员 11 行、
    课次行（等甲提交）、课包 2 行、候补行插入、操作记录插入。两个线程的
    账号、会员与课包互不相同，只在被测的课次行锁上排队。固定窗口放在课次
    仓储的锁定读上：两线程各自完成身份复核、幂等预查与会员行锁后在屏障
    会合，甲先取得课次行锁并宣布，乙等该宣布后再取课次行锁。守护点是
    入队服务在全部业务检查之后的请求编号锁定复核与回放核对：乙的锁定读
    命中甲已提交的同编号操作记录，操作者不同抛 ConflictError。若去掉回放
    时对操作者与内容摘要的比对，乙会直接拿到甲的候补视图返回，本用例对
    乙抛 ConflictError 与「候补表恰一行」的断言失败。
    """
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    logic = _logic(engine)
    both_ready = Barrier(2)
    first_locked = Event()
    marks = local()
    original_lock = SessionRepository.lock

    def lock_then_coordinate(self, session_id):
        if not getattr(marks, "done", False):
            marks.done = True
            _meet(both_ready, "两线程各自完成身份复核与会员行锁后等待会合")
            if marks.name == "first":
                target = original_lock(self, session_id)
                first_locked.set()
                return target
            _await(first_locked, "等待甲取得课次行锁")
        return original_lock(self, session_id)

    monkeypatch.setattr(SessionRepository, "lock", lock_then_coordinate)

    def join_as(name, actor, member_id, package_id):
        marks.name = name
        return logic.join_waitlist(
            actor, WaitlistInput(member_id=member_id, session_id=1, lesson_package_id=package_id),
            RID_A,
        )

    outcomes = _run_pair([
        lambda: join_as("first", DESK1, 10, 1),
        lambda: join_as("second", DESK2, 11, 2),
    ])

    assert outcomes[0][1] is None and outcomes[0][0].member_id == 10, outcomes
    assert isinstance(outcomes[1][1], ConflictError), outcomes
    entries = _rows(engine, "SELECT member_id,status FROM waitlist_entries")
    assert [(row["member_id"], row["status"]) for row in entries] == [(10, "waiting")]
    records = _rows(
        engine, "SELECT id FROM operation_records WHERE request_id = :rid", rid=RID_A,
    )
    assert len(records) == 1


def test_concurrent_join_same_member_single_waiting(initialized_mysql_database, monkeypatch):
    """同会员的两路并发入队只留一条等待：后到者在锁定当前读处被互斥拦截。

    线程甲（会员 10 本人账号）入队的加锁路径：账号 2 行、档案关联连带锁定
    会员 10 行（持有到事务结束）、会员 10 行（业务锁，同事务重复锁定不
    等待）、课次行、课包 1 行、候补扫描锁、候补行插入、操作记录插入。线程
    乙（前台账号 B）同为会员 10 入队的加锁路径：账号 6 行、会员 10 行（等
    甲提交）、课次行、课包 1 行、候补扫描锁。两个线程的账号不同；会员与
    课次、课包相同，这正是被测的竞争面。固定窗口放在会员仓储的锁定读上：
    两线程各自完成身份复核与幂等预查后在屏障会合（乙的读取快照建立于甲
    提交之前），甲先取得会员行锁并宣布，乙等该宣布后再取，排队到甲提交。
    守护点是等待中互斥检查的锁定当前读：乙的当前读到甲已提交的等待行，
    抛 ConflictError。若把该检查改成普通一致性读，乙沿用等锁前的旧快照
    看不到这行，也成功插入，「会员 10 只有一条等待记录」的计数断言失败。
    """
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    logic = _logic(engine)
    both_ready = Barrier(2)
    member_locked = Event()
    marks = local()
    original_lock = MemberRepository.lock

    def lock_then_coordinate(self, member_id):
        if not getattr(marks, "done", False):
            marks.done = True
            _meet(both_ready, "两线程各自完成身份复核与幂等预查后等待会合")
            if marks.name == "first":
                target = original_lock(self, member_id)
                member_locked.set()
                return target
            _await(member_locked, "等待甲取得会员行锁")
        return original_lock(self, member_id)

    monkeypatch.setattr(MemberRepository, "lock", lock_then_coordinate)

    def join_as(name, actor, request_id):
        marks.name = name
        return logic.join_waitlist(
            actor, WaitlistInput(member_id=10, session_id=1, lesson_package_id=1), request_id,
        )

    outcomes = _run_pair([
        lambda: join_as("first", MEMBER10, RID_A),
        lambda: join_as("second", DESK2, RID_B),
    ])

    assert outcomes[0][1] is None and outcomes[0][0].status == "waiting", outcomes
    assert isinstance(outcomes[1][1], ConflictError), outcomes
    entries = _rows(engine, "SELECT status FROM waitlist_entries")
    assert [row["status"] for row in entries] == ["waiting"]
    package = _one(
        engine, "SELECT remaining_lessons,reserved_lessons FROM lesson_packages WHERE id = 1",
    )
    assert (package["remaining_lessons"], package["reserved_lessons"]) == (10, 0)


def test_cancel_vs_booking_race_keeps_waitlist(initialized_mysql_database, monkeypatch):
    """取消腾出的空位被并发普通预约占走：递补容量复核后零写入（合同 16.3.5）。

    线程甲（会员 13 本人账号）取消预约的加锁路径：账号 8 行、会员 13 行、
    课次行、课包 4 行、预约行、操作记录插入；取消提交后的递补事务没有
    操作者，路径是会员 11 行、课次行、课包 2 行、预约创建与候补行。线程乙
    （前台账号 B）为会员 12 普通预约的加锁路径：账号 6 行、会员 12 行、
    课次行、课包 3 行、预约行插入、操作记录插入。固定窗口：递补入口的
    包装在取消已提交后宣布并等乙的预约返回，主线程等该宣布后再启动乙：
    乙先取得课次行锁完成预约提交，甲的递补后取得课次行锁。守护点是递补
    路径上预约服务的容量复核（锁定当前读）：乙的预约已提交占用一席，甲
    的递补发现无空位，按无空位结局返回，候补保持等待、零写入。若去掉该
    复核，甲的递补照样创建预约，「会员 11 无预约」与「课次占用数 1」的
    断言失败。
    """
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    _waitlist_via_sql(engine, 1, 11, 1, 2, status="waiting", joined_at=JOINED_A)
    logic = _logic(engine)
    cancel_committed = Event()
    book_committed = Event()
    original_promote = ReservationLogic._try_promote_after_cancel

    def promote_after_book(self, session_id):
        cancel_committed.set()
        _await(book_committed, "等待乙的普通预约返回")
        return original_promote(self, session_id)

    monkeypatch.setattr(ReservationLogic, "_try_promote_after_cancel", promote_after_book)
    outcomes: list[tuple[str, object, BaseException | None]] = []

    def do_cancel():
        try:
            outcomes.append(("cancel", logic.cancel(MEMBER13, 1, RID_CANCEL), None))
        except BaseException as exc:  # noqa: BLE001 - 并发用例收集任一异常
            outcomes.append(("cancel", None, exc))

    def do_book():
        try:
            outcomes.append(("book", logic.book(
                DESK2, BookingInput(member_id=12, session_id=1, lesson_package_id=3), RID_BOOK,
            ), None))
        except BaseException as exc:  # noqa: BLE001 - 并发用例收集任一异常
            outcomes.append(("book", None, exc))
        finally:
            book_committed.set()

    cancel_thread = Thread(target=do_cancel)
    cancel_thread.start()
    assert cancel_committed.wait(60), "等待取消提交超时"
    book_thread = Thread(target=do_book)
    book_thread.start()
    cancel_thread.join(timeout=60)
    book_thread.join(timeout=60)

    by_name = {name: (value, exc) for name, value, exc in outcomes}
    assert len(outcomes) == 2, outcomes
    assert by_name["cancel"][1] is None and by_name["cancel"][0].status == "cancelled", outcomes
    assert by_name["book"][1] is None and by_name["book"][0].status == "reserved", outcomes
    entry = _one(engine, "SELECT status,booking_id,closed_at FROM waitlist_entries WHERE id = 1")
    assert entry["status"] == "waiting" and entry["booking_id"] is None
    assert entry["closed_at"] is None
    assert _rows(engine, "SELECT id FROM bookings WHERE member_id = 11") == []
    assert _rows(engine, "SELECT id FROM notifications") == []
    package = _one(engine, "SELECT reserved_lessons FROM lesson_packages WHERE id = 2")
    assert package["reserved_lessons"] == 0
    assert _occupied(engine, 1) == 1


def test_concurrent_promotes_single_seat(initialized_mysql_database, monkeypatch):
    """两个递补事务争同一空位只转正一人：后到者复核后零写入返回。

    两个线程都是系统入口（没有操作者与账号锁），各用一个预约用例入口实例
    调用同一课次的递补编排；每个线程的加锁路径是先定位只读事务，随后写
    事务依序锁定会员 11 行、课次行、课包 2 行、预约创建、候补行与通知
    插入。固定窗口放在会员仓储的锁定读上：两线程都完成定位后在屏障会合，
    甲先取得会员行锁并宣布，乙等该宣布再取，排队到甲提交；乙的定位快照
    仍把候补 1 当作队首，而锁定当前读已看到会员 11 在该课次有预约。守护
    点自前向后：创建预约之前的资格复核（锁定当前读）依次是同课次已有
    预约检查、容量复核与撞期检查，同课次已有预约或撞期命中时按队首资格
    失效收场（关闭时发现它已转正，不写入），容量命中时按无空位收场；
    之后是预约表同会员同课次的唯一约束与锁到候补行后的状态判断。去掉
    其中一道或两道，乙被后面的兜住，不写预约、返回 False；三道一起去掉
    时，乙的插入落在唯一约束上，以存储失败异常结束，「两个线程都不抛
    异常」的断言失败。本用例只守护不重复创建预约，不区分哪一道命中；
    候补行状态判断在本场景走不到，由递补与退出候补并发的用例守护。
    """
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 1, 4)
    _waitlist_via_sql(engine, 1, 11, 1, 2, status="waiting", joined_at=JOINED_A)
    _cancel_via_sql(engine, 1, 4)  # 取消已提交、递补中断，空位等待递补
    first_logic = _logic(engine)
    second_logic = _logic(engine)
    both_ready = Barrier(2)
    member_locked = Event()
    marks = local()
    original_lock = MemberRepository.lock

    def lock_then_coordinate(self, member_id):
        if not getattr(marks, "done", False):
            marks.done = True
            _meet(both_ready, "两个递补事务完成定位后等待会合")
            if marks.name == "first":
                target = original_lock(self, member_id)
                member_locked.set()
                return target
            _await(member_locked, "等待甲取得会员行锁")
        return original_lock(self, member_id)

    monkeypatch.setattr(MemberRepository, "lock", lock_then_coordinate)

    def promote_as(name, logic):
        marks.name = name
        return logic._promote_session(1)

    outcomes = _run_pair([
        lambda: promote_as("first", first_logic),
        lambda: promote_as("second", second_logic),
    ])

    assert all(exc is None for _, exc in outcomes), outcomes
    assert sorted(outcome for outcome, _ in outcomes) == [False, True]
    bookings = _rows(engine, "SELECT id,status FROM bookings WHERE member_id = 11")
    assert len(bookings) == 1 and bookings[0]["status"] == "reserved"
    entry = _one(engine, "SELECT status,booking_id FROM waitlist_entries WHERE id = 1")
    assert entry["status"] == "promoted" and entry["booking_id"] == bookings[0]["id"]
    promoted_notes = _rows(
        engine, "SELECT id FROM notifications WHERE kind = 'waitlist_promoted'",
    )
    assert len(promoted_notes) == 1
    assert _occupied(engine, 1) == 1


def test_concurrent_promote_vs_leave_keeps_cancelled(initialized_mysql_database, monkeypatch):
    """递补与本人退出并发：退出已提交时递补事务回滚，候补保持已退出。

    线程甲（系统入口递补，没有操作者与账号锁）的加锁路径：定位只读事务，
    随后写事务依序锁定会员 11 行、课次行、课包 2 行、预约创建、候补行；
    资格失效后的关闭事务再锁会员 11 行、课次行、候补行。线程乙（会员 11
    本人账号）退出的加锁路径：账号 5 行、档案关联连带锁定会员 11 行（持有
    到事务结束）、候补预读、会员 11 行、课次行、课包 2 行、候补行更新。
    固定窗口：甲的会员仓储锁定读包装在取锁前宣布并等乙的退出返回，主
    线程等该宣布后再启动乙：乙的退出先提交，甲的递补后拿到会员行锁。守护
    点是递补写事务锁到候补行后的状态复核与转正写入自身的状态复核：候补
    已不是等待中，递补事务连同刚创建的预约一起回滚。候补表对状态迁移
    没有数据库约束兜底，把已退出记录覆盖成已转正的更新不违反任何约束，
    全靠这两道复核；若去掉它们，「候补仍是已退出」与「会员 11 无预约」
    的断言失败。
    """
    engine = initialized_mysql_database
    _seed(engine)
    _book_via_sql(engine, 1, 13, 2, 4)
    _waitlist_via_sql(engine, 1, 11, 2, 2, status="waiting", joined_at=JOINED_A)
    _cancel_via_sql(engine, 1, 4)  # 空位出现，等待递补
    logic = _logic(engine)
    promote_at_lock = Event()
    leave_committed = Event()
    marks = local()
    original_lock = MemberRepository.lock

    def lock_then_coordinate(self, member_id):
        if marks.name == "promote" and not getattr(marks, "done", False):
            marks.done = True
            promote_at_lock.set()
            _await(leave_committed, "等待乙的退出候补返回")
        return original_lock(self, member_id)

    monkeypatch.setattr(MemberRepository, "lock", lock_then_coordinate)
    outcomes: list[tuple[str, object, BaseException | None]] = []

    def do_promote():
        marks.name = "promote"
        try:
            outcomes.append(("promote", logic._promote_session(2), None))
        except BaseException as exc:  # noqa: BLE001 - 并发用例收集任一异常
            outcomes.append(("promote", None, exc))

    def do_leave():
        marks.name = "leave"
        try:
            outcomes.append(("leave", logic.leave_waitlist(MEMBER11, 1), None))
        except BaseException as exc:  # noqa: BLE001 - 并发用例收集任一异常
            outcomes.append(("leave", None, exc))
        finally:
            leave_committed.set()

    promote_thread = Thread(target=do_promote)
    promote_thread.start()
    assert promote_at_lock.wait(60), "等待递补事务到达会员行锁超时"
    leave_thread = Thread(target=do_leave)
    leave_thread.start()
    promote_thread.join(timeout=60)
    leave_thread.join(timeout=60)

    by_name = {name: (value, exc) for name, value, exc in outcomes}
    assert len(outcomes) == 2, outcomes
    assert by_name["promote"][1] is None and by_name["promote"][0] is False, outcomes
    assert by_name["leave"][1] is None and by_name["leave"][0].status == "cancelled", outcomes
    entry = _one(engine, "SELECT status,booking_id,closed_at FROM waitlist_entries WHERE id = 1")
    assert entry["status"] == "cancelled" and entry["booking_id"] is None
    assert entry["closed_at"] is not None
    assert _rows(engine, "SELECT id FROM bookings WHERE member_id = 11") == []
    package = _one(engine, "SELECT reserved_lessons FROM lesson_packages WHERE id = 2")
    assert package["reserved_lessons"] == 0
    assert _rows(engine, "SELECT id FROM notifications") == []
