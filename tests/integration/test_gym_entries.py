"""CARD-11：在 MySQL 上验证门禁入场的并发恰一、原子扣次、幂等回放与结构约束。

预约来源所需的预约、课次与课包数据按当前结构逐列直接插入；列对照
sql/001_initial_schema.sql 的对应 CREATE TABLE。与取消预约、取消课次交叉的
并发用例通过预约用例入口调用真实的取消实现。
运行方式与其余 MySQL 用例一致：python -m src.cmd.test mysql --config <配置>。
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from threading import Barrier, BrokenBarrierError, Event, local
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from src.config import LogConfig
from src.db.booking_repo import BookingRepository
from src.db.gym_entry_repo import GymEntryRepository
from src.db.member_repo import MemberRepository
from src.db.operation_repo import OperationRepository
from src.errors import (
    BookingEntryNotEligible,
    ConflictError,
    InvalidState,
    NotFoundError,
    StorageError,
)
from src.logic.access_logic import AccessLogic
from src.logic.reservation_logic import ReservationLogic
from src.models.contracts import (
    Actor,
    BookingEntrySourceInput,
    DurationGymCardEntrySourceInput,
    EntryInput,
    VisitGymCardEntrySourceInput,
)
from src.services.access_service import AccessService
from src.services.auth_service import AuthService
from src.services.booking_service import BookingService
from src.services.course_service import CourseService
from src.services.notification_service import NotificationService
from src.services.waitlist_service import WaitlistService
from tests.support.clock import utc_clock_at


ZONE = "Asia/Shanghai"
# 服务时钟固定在这个时刻，门店日期与入场时刻不随真实时间变化；收集与执行
# 跨过门店零点也不会出现两个“今天”。时刻早于取消时钟（门店 08:30）与当天
# 课次的开始时刻（门店 09:00），入场先提交的并发用例因此测的是课前入场。
FROZEN_NOW = datetime(2026, 6, 15, 0, 0, tzinfo=timezone.utc)  # 门店时间 08:00
TODAY = FROZEN_NOW.astimezone(ZoneInfo(ZONE)).date()
# 课次的 starts_at 按无时区 UTC 存储、读取时补回 UTC：门店当天上午的课次存为
# UTC 01:00（门店 = UTC+8），门店日期与业务日期一致。
SESSION_STARTS_TODAY = datetime.combine(TODAY, time(1, 0))
DESK1 = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
DESK2 = Actor(account_id=2, role="receptionist", member_id=None, coach_id=None)
REQUEST_A = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"
REQUEST_B = "5d41402a-bcf4-4a60-98de-6d5c1e7d2f10"


def _duration_source(card_id):
    return DurationGymCardEntrySourceInput(kind="duration_gym_card", gym_card_id=card_id)


def _visit_source(card_id):
    return VisitGymCardEntrySourceInput(kind="visit_gym_card", gym_card_id=card_id)


def _booking_source(booking_id):
    return BookingEntrySourceInput(kind="booking", booking_id=booking_id)


@pytest.fixture
def access_logic(initialized_mysql_database):
    """基础账号、档案与产品：两名前台、两名 active 会员、课次所需的课程/场地/教练。

    列对照 accounts(id, username, password_hash, role)、members(id, name)、
    courses(id, name, duration_minutes)、rooms(id, name)、coaches(id, name)、
    gym_card_products(id, kind, name, price) 及两类产品子表、
    lesson_package_products(id, name, price, lesson_credits)。
    """
    engine = initialized_mysql_database
    statements = [
        """INSERT INTO accounts (id, username, password_hash, role) VALUES
           (1, 'entry_front1', 'unused', 'receptionist'),
           (2, 'entry_front2', 'unused', 'receptionist')""",
        "INSERT INTO members (id, name) VALUES (10, 'Entry member 1'), (11, 'Entry member 2')",
        "INSERT INTO coaches (id, name) VALUES (20, 'Entry coach')",
        "INSERT INTO courses (id, name, duration_minutes) VALUES (1, 'Private session', 60)",
        "INSERT INTO rooms (id, name) VALUES (1, 'Entry room')",
        """INSERT INTO gym_card_products (id, kind, name, price) VALUES
           (1, 'duration', 'Year card', 1999.00), (2, 'visit', 'Entry card', 500.00)""",
        "INSERT INTO duration_gym_card_products (product_id, kind, valid_days, start_policy) "
        "VALUES (1, 'duration', 365, 'immediate')",
        "INSERT INTO visit_gym_card_products (product_id, kind, total_entries) "
        "VALUES (2, 'visit', 10)",
        "INSERT INTO lesson_package_products (id, name, price, lesson_credits) "
        "VALUES (4, 'PT pack', 3000.00, 10)",
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
    with patch("src.services.access_service.datetime", utc_clock_at(FROZEN_NOW)):
        yield AccessLogic(
            sessionmaker(bind=engine),
            AccessService(AuthService(log_config=LogConfig()), timezone_name=ZONE),
        )


def _seed_duration_card(
    engine, *, member_id, card_id, item_id, order_id, valid_from=None, valid_days=365,
):
    """一张期限卡：订单、销售项目、卡项目、卡根与期限子行的完整购买链路。

    列对照 sale_orders(id, member_id, kind, total_amount, sold_at, operator_id)、
    sale_items(id, sale_order_id, member_id, kind, product_name, quantity,
    unit_price, line_amount)、gym_card_sale_items(sale_item_id, member_id,
    gym_card_product_id)、gym_cards(id, member_id, product_id, kind,
    purchase_sale_item_id, name)、duration_gym_cards(gym_card_id, member_id,
    valid_days, start_policy, valid_from, valid_until)；CHECK 要求
    DATEDIFF(valid_until, valid_from) = valid_days。
    """
    valid_from = valid_from or TODAY
    valid_until = valid_from + timedelta(days=valid_days)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
            "VALUES (:order_id, :member_id, 'gym_card', 1999.00, '2026-01-01 09:00:00', 1)"
        ), {"order_id": order_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, "
            "quantity, unit_price, line_amount) "
            "VALUES (:item_id, :order_id, :member_id, 'gym_card', 'Year card', 1, 1999.00, 1999.00)"
        ), {"item_id": item_id, "order_id": order_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO gym_card_sale_items (sale_item_id, member_id, gym_card_product_id) "
            "VALUES (:item_id, :member_id, 1)"
        ), {"item_id": item_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO gym_cards (id, member_id, product_id, kind, purchase_sale_item_id, name) "
            "VALUES (:card_id, :member_id, 1, 'duration', :item_id, 'Year card')"
        ), {"card_id": card_id, "item_id": item_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO duration_gym_cards (gym_card_id, member_id, valid_days, start_policy, "
            "valid_from, valid_until) "
            "VALUES (:card_id, :member_id, :valid_days, 'immediate', :valid_from, :valid_until)"
        ), {
            "card_id": card_id, "member_id": member_id, "valid_days": valid_days,
            "valid_from": valid_from.isoformat(), "valid_until": valid_until.isoformat(),
        })


def _seed_visit_card(engine, *, member_id, card_id, item_id, order_id, remaining):
    """一张次卡：订单、销售项目、卡项目、卡根与次卡子行（总次数固定 10）。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
            "VALUES (:order_id, :member_id, 'gym_card', 500.00, '2026-01-01 09:00:00', 1)"
        ), {"order_id": order_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, "
            "quantity, unit_price, line_amount) "
            "VALUES (:item_id, :order_id, :member_id, 'gym_card', 'Entry card', 1, 500.00, 500.00)"
        ), {"item_id": item_id, "order_id": order_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO gym_card_sale_items (sale_item_id, member_id, gym_card_product_id) "
            "VALUES (:item_id, :member_id, 2)"
        ), {"item_id": item_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO gym_cards (id, member_id, product_id, kind, purchase_sale_item_id, name) "
            "VALUES (:card_id, :member_id, 2, 'visit', :item_id, 'Entry card')"
        ), {"card_id": card_id, "item_id": item_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO visit_gym_cards (gym_card_id, member_id, total_entries, remaining_entries) "
            "VALUES (:card_id, :member_id, 10, :remaining)"
        ), {"card_id": card_id, "member_id": member_id, "remaining": remaining})


def _seed_today_booking(
    engine, *, member_id, session_id, package_id, item_id, order_id,
    booking_id, status="reserved",
):
    """一个今天开课的课次、一个课包和一张该课次的预约。

    列对照 course_sessions(id, course_id, coach_id, room_id, course_name, kind,
    starts_at, ends_at, capacity)、sale_orders/sale_items/lesson_package_sale_items
    的课包购买链路、lesson_packages(id, member_id, product_id,
    purchase_sale_item_id, name, total_lessons, remaining_lessons, reserved_lessons,
    valid_from)、bookings(id, member_id, session_id, lesson_package_id, status,
    booked_at, checked_in_at, closed_at)；completed 预约的签到与结束时刻由
    CHECK 要求同时非空。
    """
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO course_sessions (id, course_id, coach_id, room_id, course_name, kind, "
            "starts_at, ends_at, capacity) "
            "VALUES (:id, 1, 20, 1, 'Private session', 'private', :starts_at, :ends_at, 1)"
        ), {
            "id": session_id, "starts_at": SESSION_STARTS_TODAY,
            "ends_at": SESSION_STARTS_TODAY + timedelta(minutes=60),
        })
        connection.execute(text(
            "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
            "VALUES (:order_id, :member_id, 'lesson_package', 3000.00, '2026-01-01 09:00:00', 1)"
        ), {"order_id": order_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, "
            "quantity, unit_price, line_amount) "
            "VALUES (:item_id, :order_id, :member_id, 'lesson_package', 'PT pack', 1, 3000.00, 3000.00)"
        ), {"item_id": item_id, "order_id": order_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO lesson_package_sale_items (sale_item_id, member_id, lesson_package_product_id) "
            "VALUES (:item_id, :member_id, 4)"
        ), {"item_id": item_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO lesson_packages (id, member_id, product_id, purchase_sale_item_id, name, "
            "total_lessons, remaining_lessons, reserved_lessons, valid_from) "
            "VALUES (:id, :member_id, 4, :item_id, 'PT pack', 10, 10, 1, :valid_from)"
        ), {
            "id": package_id, "item_id": item_id, "member_id": member_id,
            "valid_from": (TODAY - timedelta(days=10)).isoformat(),
        })
        if status == "reserved":
            checked_in_at = None
            closed_at = None
        else:  # completed：签到与结束时刻按成对 CHECK 同时非空
            checked_in_at = "2026-01-02 09:00:00"
            closed_at = "2026-01-02 10:00:00"
        connection.execute(text(
            "INSERT INTO bookings (id, member_id, session_id, lesson_package_id, status, "
            "booked_at, checked_in_at, closed_at) "
            "VALUES (:id, :member_id, :session_id, :package_id, :status, "
            "'2026-01-01 09:00:00', :checked_in_at, :closed_at)"
        ), {
            "id": booking_id, "member_id": member_id, "session_id": session_id,
            "package_id": package_id, "status": status,
            "checked_in_at": checked_in_at, "closed_at": closed_at,
        })


def _archive_member(engine, member_id):
    """把会员档案置为已归档（归档时刻由成对 CHECK 要求同时非空）。"""
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE members SET status = 'archived', archived_at = '2026-01-03 08:00:00' "
            "WHERE id = :id"
        ), {"id": member_id})


# 并发用例的会合等待统一带 60 秒超时；卡在数据库调用上的 worker 另由测试引擎
# 继承的 30 秒客户端读写超时兜底，用例在有限时间内结束。
barrier_timeout = 60


def _meet(barrier, step: str) -> None:
    """等待两路线程会合；超时转成写明是哪一步的断言失败。"""
    try:
        barrier.wait(barrier_timeout)
    except BrokenBarrierError:
        raise AssertionError(f"{step}未在限定时间内会合") from None


# ---- 并发恰一与原子扣次 ----


def test_same_member_same_day_concurrent_registers_produce_one_entry(
    initialized_mysql_database, access_logic, monkeypatch,
):
    """同会员同日两次并发登记：恰一条入场记录，两次都返回首次的入场视图。

    两名操作者用不同的前台账号，避免身份复核的账号行锁把两次登记提前串行化。
    交错钉死为：后到者（第二路）在取会员行锁之前先在本事务里做一次普通读，
    把一致性读快照钉在当日尚无记录的时刻，宣布到达后才去排队；先到者（第一路）
    取得会员行锁后等后到者宣布到达，再继续扣次、写入与提交。后到者取得会员行锁
    时先到者已经提交，它的事务快照里没有这条当日记录，只有锁定读能看到——后到者
    经同日路径为本次请求建指向首次记录的操作记录，不再扣次；次卡余额只被扣 1 次。
    变异点：把 `GymEntryRepository.lock_for_day` 的 `FOR UPDATE` 去掉（改成普通
    一致性读）。预期失败：后到者读不到当日记录、走首次登记路径，在资格校验处抛
    `GymCardNotEligible("次卡余额不足")`（次卡行取锁定读，余额已是 0），用例以
    该异常失败，不是超时。
    """
    engine = initialized_mysql_database
    _seed_visit_card(engine, member_id=10, card_id=102, item_id=502, order_id=902, remaining=1)
    barrier = Barrier(2)
    first_holds_lock = Event()
    second_snapshot_ready = Event()
    flags = local()
    snapshots = []
    original_lock = MemberRepository.lock

    def staged_lock(self, member_id):
        if getattr(flags, "gated", False):
            # 被死锁或唯一键冲突回滚后的重试事务不再经过窗口。
            return original_lock(self, member_id)
        flags.gated = True
        if flags.order == "second":
            # 后到者：先在本事务里做一次普通读，把快照钉在当日尚无记录的时刻
            #（先到者此时还没写入），宣布到达后去取会员行锁，在那里等到先到者提交。
            snapshots.append(GymEntryRepository(self._session).get_for_day(member_id, TODAY))
            second_snapshot_ready.set()
            if not first_holds_lock.wait(barrier_timeout):
                raise AssertionError("先到的登记没有在限定时间内取得会员行锁")
        else:
            row = original_lock(self, member_id)
            first_holds_lock.set()
            if not second_snapshot_ready.wait(barrier_timeout):
                raise AssertionError("后到的登记没有在限定时间内到达会员行锁之前")
            return row
        return original_lock(self, member_id)

    monkeypatch.setattr(MemberRepository, "lock", staged_lock)

    def register(order):
        flags.order = order
        _meet(barrier, "两路登记线程起跑前")
        request_id = REQUEST_A if order == "first" else REQUEST_B
        actor = DESK1 if order == "first" else DESK2
        return access_logic.register_entry(actor, EntryInput(
            member_id=10, source=_visit_source(102),
        ), request_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(register, "first"), pool.submit(register, "second")]
        views = [future.result(timeout=60) for future in futures]

    # 窗口成立：后到者的快照建立时当日没有记录。
    assert snapshots == [None]
    assert views[0].id == views[1].id
    assert views[0].authorization == views[1].authorization
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM gym_entries")) == 1
        assert connection.scalar(text(
            "SELECT remaining_entries FROM visit_gym_cards WHERE gym_card_id = 102"
        )) == 0
        assert connection.scalar(text("SELECT COUNT(*) FROM operation_records")) == 2


def test_visit_card_concurrent_entry_deducts_once(
    initialized_mysql_database, access_logic, monkeypatch,
):
    """余额 1 的次卡被卡来源与预约来源两路并发登记：预约先提交，次卡后到不扣次。

    交错钉死为预约来源先提交、次卡来源后到：后到的次卡来源当天已有记录，
    经同日路径返回首次记录，不再扣次，余额保持 1。核对办法：去掉「同日路径
    不再扣次」这项保护（同日路径上对次卡来源也扣一次）后，余额会被扣到 0，
    `remaining == 1` 的断言失败。
    """
    engine = initialized_mysql_database
    _seed_visit_card(engine, member_id=10, card_id=102, item_id=502, order_id=902, remaining=1)
    _seed_today_booking(
        engine, member_id=10, session_id=30, package_id=401, item_id=601,
        order_id=701, booking_id=801,
    )
    barrier = Barrier(2)
    booking_committed = Event()
    flags = local()
    original_lock = MemberRepository.lock

    def gated_lock(self, member_id):
        if getattr(flags, "wait_booking", False):
            # 只等一次：被数据库死锁回滚后的重试事务不再等。
            flags.wait_booking = False
            if not booking_committed.wait(barrier_timeout):
                raise AssertionError("预约来源的登记没有在限定时间内提交")
        return original_lock(self, member_id)

    monkeypatch.setattr(MemberRepository, "lock", gated_lock)

    def register(source):
        flags.wait_booking = source == "visit"
        _meet(barrier, "卡来源与预约来源的两路登记起跑前")
        request_id = REQUEST_A if source == "visit" else REQUEST_B
        actor = DESK1 if source == "visit" else DESK2
        source_input = _visit_source(102) if source == "visit" else _booking_source(801)
        view = access_logic.register_entry(
            actor, EntryInput(member_id=10, source=source_input), request_id,
        )
        if source == "booking":
            # 预约来源的调用返回即事务已提交，之后才放行等在会员行锁前的次卡来源。
            booking_committed.set()
        return view

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(register, "visit"), pool.submit(register, "booking")]
        views = [future.result(timeout=60) for future in futures]

    assert views[0].id == views[1].id
    with engine.connect() as connection:
        entry = connection.execute(text(
            "SELECT source_kind FROM gym_entries"
        )).one()
        remaining = connection.scalar(text(
            "SELECT remaining_entries FROM visit_gym_cards WHERE gym_card_id = 102"
        ))
    assert entry.source_kind == "booking"
    assert remaining == 1


def test_entry_decrement_and_operation_rollback_together(
    initialized_mysql_database, access_logic, monkeypatch,
):
    """操作记录写失败时，入场行与已执行的扣次在同一事务里一起回滚。"""
    engine = initialized_mysql_database
    _seed_visit_card(engine, member_id=10, card_id=102, item_id=502, order_id=902, remaining=1)

    def failing_create(self, **kwargs):
        raise SQLAlchemyError("operation write failed")

    monkeypatch.setattr(OperationRepository, "create", failing_create)
    with pytest.raises(StorageError):
        access_logic.register_entry(DESK1, EntryInput(
            member_id=10, source=_visit_source(102),
        ), REQUEST_A)

    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM gym_entries")) == 0
        assert connection.scalar(text(
            "SELECT remaining_entries FROM visit_gym_cards WHERE gym_card_id = 102"
        )) == 1


# ---- 同日重复与幂等回放 ----


def test_same_day_duplicate_keeps_first_source(
    initialized_mysql_database, access_logic,
):
    """同日换来源再登记：入场记录保持首次来源与视图，第二次不再扣次。"""
    engine = initialized_mysql_database
    _seed_visit_card(engine, member_id=10, card_id=102, item_id=502, order_id=902, remaining=1)
    _seed_duration_card(engine, member_id=10, card_id=101, item_id=501, order_id=901)

    first = access_logic.register_entry(DESK1, EntryInput(
        member_id=10, source=_visit_source(102),
    ), REQUEST_A)
    second = access_logic.register_entry(DESK1, EntryInput(
        member_id=10, source=_duration_source(101),
    ), REQUEST_B)

    assert second.id == first.id
    assert second.authorization == first.authorization
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM gym_entries")) == 1
        assert connection.scalar(text(
            "SELECT source_kind FROM gym_entries"
        )) == "visit_gym_card"
        assert connection.scalar(text(
            "SELECT remaining_entries FROM visit_gym_cards WHERE gym_card_id = 102"
        )) == 0
        assert connection.scalar(text("SELECT COUNT(*) FROM operation_records")) == 2


def test_entry_request_replay_after_commit(initialized_mysql_database, access_logic):
    """登记提交后按请求编号核实返回原记录；核实不写新入场或操作记录。"""
    engine = initialized_mysql_database
    _seed_visit_card(engine, member_id=10, card_id=102, item_id=502, order_id=902, remaining=1)
    view = access_logic.register_entry(DESK1, EntryInput(
        member_id=10, source=_visit_source(102),
    ), REQUEST_A)

    replayed = access_logic.get_entry_by_request(DESK1, REQUEST_A)

    assert replayed == view
    with pytest.raises(NotFoundError, match="该请求编号没有对应的入场结果"):
        access_logic.get_entry_by_request(DESK1, REQUEST_B)
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM gym_entries")) == 1
        assert connection.scalar(text("SELECT COUNT(*) FROM operation_records")) == 1


# ---- 归档会员的两条入场规则 ----


def test_archived_member_card_source_rejected(initialized_mysql_database, access_logic):
    """已归档会员用健身房卡来源登记被拒，且不写任何入场记录。"""
    engine = initialized_mysql_database
    _seed_duration_card(engine, member_id=10, card_id=101, item_id=501, order_id=901)
    _archive_member(engine, 10)

    with pytest.raises(InvalidState, match="会员已归档，不能使用健身房卡入场"):
        access_logic.register_entry(DESK1, EntryInput(
            member_id=10, source=_duration_source(101),
        ), REQUEST_A)

    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM gym_entries")) == 0


def test_archived_member_booking_source_allowed_and_completed_rejected(
    initialized_mysql_database, access_logic,
):
    """已归档会员的当日 reserved 预约仍可作入场来源，completed 预约被拒。"""
    engine = initialized_mysql_database
    _seed_today_booking(
        engine, member_id=10, session_id=30, package_id=401, item_id=601,
        order_id=701, booking_id=801, status="reserved",
    )
    _seed_today_booking(
        engine, member_id=11, session_id=31, package_id=411, item_id=611,
        order_id=711, booking_id=811, status="completed",
    )
    _archive_member(engine, 10)
    _archive_member(engine, 11)

    view = access_logic.register_entry(DESK1, EntryInput(
        member_id=10, source=_booking_source(801),
    ), REQUEST_A)
    assert view.authorization.kind == "booking"

    with pytest.raises(BookingEntryNotEligible, match="预约状态不允许作为入场来源"):
        access_logic.register_entry(DESK1, EntryInput(
            member_id=11, source=_booking_source(811),
        ), REQUEST_B)

    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM gym_entries")) == 1


# ---- 结构约束 ----


def test_source_xor_check_rejects_multiple_sources(initialized_mysql_database, access_logic):
    """结构约束负向用例：两路来源编号同时非空的行被 CHECK（3819）拒绝。

    先绕过业务层直接插入两路编号齐备的行，断言数据库以 CHECK 违反拒绝且没有
    写入；再用只有期限卡一路的同一行做对照插入，确认拒绝来自来源互斥约束
    而不是缺列或外键等其他错误。
    """
    engine = initialized_mysql_database
    _seed_duration_card(engine, member_id=10, card_id=101, item_id=501, order_id=901)
    _seed_visit_card(engine, member_id=10, card_id=102, item_id=502, order_id=902, remaining=1)
    with pytest.raises((IntegrityError, OperationalError)) as rejected:
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO gym_entries (member_id, source_kind, duration_gym_card_id, "
                "visit_gym_card_id, booking_id, business_date, entered_at, operator_id) "
                "VALUES (10, 'duration_gym_card', 101, 102, NULL, :business_date, "
                ":entered_at, 1)"
            ), {
                "business_date": TODAY.isoformat(),
                "entered_at": "2026-01-01 01:00:00",
            })
    assert rejected.value.orig.args[0] == 3819
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO gym_entries (member_id, source_kind, duration_gym_card_id, "
            "visit_gym_card_id, booking_id, business_date, entered_at, operator_id) "
            "VALUES (10, 'duration_gym_card', 101, NULL, NULL, :business_date, "
            ":entered_at, 1)"
        ), {
            "business_date": TODAY.isoformat(),
            "entered_at": "2026-01-01 01:00:00",
        })
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM gym_entries")) == 1


def test_booking_unique_constraint(initialized_mysql_database, access_logic):
    """结构约束负向用例：同一预约第二次入场插入被 uq_entry_booking（1062）拒绝。"""
    engine = initialized_mysql_database
    _seed_today_booking(
        engine, member_id=10, session_id=30, package_id=401, item_id=601,
        order_id=701, booking_id=801,
    )
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO gym_entries (member_id, source_kind, duration_gym_card_id, "
            "visit_gym_card_id, booking_id, business_date, entered_at, operator_id) "
            "VALUES (10, 'booking', NULL, NULL, 801, :business_date, :entered_at, 1)"
        ), {
            "business_date": TODAY.isoformat(),
            "entered_at": "2026-01-01 01:00:00",
        })
    with pytest.raises((IntegrityError, OperationalError)) as rejected:
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO gym_entries (member_id, source_kind, duration_gym_card_id, "
                "visit_gym_card_id, booking_id, business_date, entered_at, operator_id) "
                "VALUES (10, 'booking', NULL, NULL, 801, :business_date, :entered_at, 1)"
            ), {
                "business_date": (TODAY + timedelta(days=1)).isoformat(),
                "entered_at": "2026-01-02 01:00:00",
            })
    assert rejected.value.orig.args[0] == 1062


# ---- 并发幂等与死锁重试 ----


def test_concurrent_same_request_id_different_operators_conflict(
    initialized_mysql_database, access_logic,
):
    """两名前台用同一请求编号并发登记：恰一人成功，另一人按幂等冲突拒绝。

    会员行锁把两次登记串行化：后到者经预查或锁定复核读到先到者的请求记录，
    操作者不符抛 ConflictError；入场记录与操作记录都只有先到者的一条。
    """
    engine = initialized_mysql_database
    _seed_visit_card(engine, member_id=10, card_id=102, item_id=502, order_id=902, remaining=1)
    barrier = Barrier(2)

    def register(actor):
        _meet(barrier, "同请求编号的两路登记起跑前")
        try:
            return access_logic.register_entry(actor, EntryInput(
                member_id=10, source=_visit_source(102),
            ), REQUEST_A), None
        except ConflictError as exc:
            return None, exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(register, (DESK1, DESK2)))
    wins = [view for view, _ in outcomes if view is not None]
    conflicts = [exc for _, exc in outcomes if exc is not None]
    assert len(wins) == 1 and len(conflicts) == 1
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM gym_entries")) == 1
        assert connection.scalar(text("SELECT COUNT(*) FROM operation_records")) == 1


def test_concurrent_first_day_registers_deadlock_retry(
    initialized_mysql_database, access_logic, monkeypatch,
):
    """两名前台给两个会员做当日首次登记：间隙锁互等成环，1213 后重试都成功。

    lock_for_day 与 get_by_request_for_update 在记录不存在时都在唯一索引上留
    间隙锁；两个事务各自取得全部间隙锁后同时插入，插入意向锁与对方间隙锁
    冲突，MySQL 以 1213 回滚其一，被回滚的一方在同一请求编号上重试后成功。
    不同的操作者账号避免 verify_actor 的账号行锁把两次登记提前串行化。
    变异点：去掉 _register_once 的 1213 重试，败者抛 StorageError，只剩一条入场。
    """
    engine = initialized_mysql_database
    _seed_duration_card(engine, member_id=10, card_id=101, item_id=501, order_id=901)
    _seed_duration_card(engine, member_id=11, card_id=111, item_id=511, order_id=911)
    barrier = Barrier(2)
    # 两个事务都取得间隙锁之后才继续插入：死锁每次都发生，不依赖线程时序。
    holding_gap = Barrier(2)
    waited = local()
    original_recheck = OperationRepository.get_by_request_for_update

    def recheck_then_wait(self, request_id):
        found = original_recheck(self, request_id)
        if not getattr(waited, "done", False):
            # 只在首次尝试时等待；被回滚的一方用新事务重试时不再等。
            waited.done = True
            _meet(holding_gap, "两路登记都完成锁定复核之后、插入之前")
        return found

    monkeypatch.setattr(OperationRepository, "get_by_request_for_update", recheck_then_wait)

    calls = []
    original_register = AccessService.register_entry

    def counting_register(self, session, actor, data, request_id):
        calls.append(request_id)
        return original_register(self, session, actor, data, request_id)

    monkeypatch.setattr(AccessService, "register_entry", counting_register)

    def register(member_id, card_id, actor, request_id):
        return access_logic.register_entry(
            actor, EntryInput(member_id=member_id, source=_duration_source(card_id)),
            request_id,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        first_future = pool.submit(register, 10, 101, DESK1, REQUEST_A)
        second_future = pool.submit(register, 11, 111, DESK2, REQUEST_B)
        views = [first_future.result(timeout=60), second_future.result(timeout=60)]

    assert sorted(view.member_id for view in views) == [10, 11]
    # 首次尝试 2 次 + 死锁被回滚一方的重试 1 次。
    assert len(calls) == 3
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM gym_entries")) == 2
        assert connection.scalar(text("SELECT COUNT(*) FROM operation_records")) == 2


# ---- 与取消预约、取消课次的交叉并发 ----

ADMIN = Actor(account_id=3, role="admin", member_id=None, coach_id=None)
REQUEST_C = "8a1bd17d-08bd-4137-b908-71445e439dfd"
REQUEST_D = "0152ac47-3faf-4670-979c-8d72b1c6d363"
# 取消预约与取消课次的开课边界判断用各自模块的 datetime.now，固定在门店 08:30：
# 晚于入场时钟（门店 08:00）、早于 09:00 开课，又与入场是同一个门店日期
# （入场服务的时钟仍由 access_logic 夹具固定）。
CANCEL_CLOCK = datetime(2026, 6, 15, 0, 30, tzinfo=timezone.utc)  # 门店时间 08:30


@pytest.fixture
def reservation_logic(initialized_mysql_database):
    """预约用例入口，按命令行装配的方式接入真实的服务与仓储，另加一名管理员账号。

    取消预约与取消课次的服务时钟固定在 CANCEL_CLOCK。取消课次只允许管理员，账号 3 是管理员。
    """
    engine = initialized_mysql_database
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id, username, password_hash, role) "
            "VALUES (3, 'entry_admin', 'unused', 'admin')"
        ))
    auth = AuthService(log_config=LogConfig())
    logic = ReservationLogic(
        sessionmaker(bind=engine),
        BookingService(auth, timezone_name=ZONE),
        CourseService(auth),
        NotificationService(auth, timezone_name=ZONE),
        WaitlistService(auth, timezone_name=ZONE),
    )
    with patch("src.services.booking_service.datetime", utc_clock_at(CANCEL_CLOCK)), patch(
        "src.logic.reservation_logic.datetime", utc_clock_at(CANCEL_CLOCK),
    ):
        yield logic


def _pause_entry_before_member_lock(
    monkeypatch, *, booking_id, cancelled, at_window, snapshots,
):
    """取消先提交的交错：入场一线在取会员行锁之前停住，取消一线走到取预约行锁之前才继续。

    线程标记 flags.role 取 entry 或 cancel。入场一线停住前先在本事务里普通读预约状态，
    把读快照钉在取消提交之前，读到的状态记入 snapshots 作窗口证据，然后置位 at_window
    并等 cancelled；取消一线在第一次取预约行锁之前等 at_window。等待只发生一次：
    被数据库死锁回滚后的重试事务不再等。
    """
    flags = local()
    original_member_lock = MemberRepository.lock
    original_booking_lock = BookingRepository.lock

    def member_lock(self, member_id):
        if getattr(flags, "role", None) == "entry" and not getattr(flags, "waited", False):
            flags.waited = True
            snapshots.append(BookingRepository(self._session).get(booking_id).status)
            at_window.set()
            if not cancelled.wait(barrier_timeout):
                raise AssertionError("取消没有在限定时间内提交")
        return original_member_lock(self, member_id)

    def booking_lock(self, target_id):
        if getattr(flags, "role", None) == "cancel" and not getattr(flags, "waited", False):
            flags.waited = True
            if not at_window.wait(barrier_timeout):
                raise AssertionError("入场登记没有在限定时间内到达会员行锁之前")
        return original_booking_lock(self, target_id)

    monkeypatch.setattr(MemberRepository, "lock", member_lock)
    monkeypatch.setattr(BookingRepository, "lock", booking_lock)
    return flags


def _pause_cancel_before_member_lock(
    monkeypatch, *, booking_id, entered, at_window, snapshots,
):
    """入场先提交的交错：取消一线在取会员行锁之前停住，入场提交之后才继续。

    线程标记 flags.role 取 entry 或 cancel。取消一线停住前先在本事务里普通读该预约的
    入场记录，把读快照钉在入场提交之前，读到的结果记入 snapshots 作窗口证据，然后
    置位 at_window 并等 entered；入场一线等 at_window 之后才取会员行锁。等待只发生一次。
    """
    flags = local()
    original_member_lock = MemberRepository.lock

    def member_lock(self, member_id):
        role = getattr(flags, "role", None)
        if role in ("entry", "cancel") and not getattr(flags, "waited", False):
            flags.waited = True
            if role == "cancel":
                snapshots.append(GymEntryRepository(self._session).get_by_booking(booking_id))
                at_window.set()
                if not entered.wait(barrier_timeout):
                    raise AssertionError("入场登记没有在限定时间内提交")
            elif not at_window.wait(barrier_timeout):
                raise AssertionError("取消没有在限定时间内到达会员行锁之前")
        return original_member_lock(self, member_id)

    monkeypatch.setattr(MemberRepository, "lock", member_lock)
    return flags


def _booking_state(engine):
    """读回交叉用例共用的核对项（预约 801、课包 401）。

    返回预约状态与结束时刻、课包的（剩余节数，占用节数）、入场记录对应的预约编号、
    各操作名的记录条数。
    """
    with engine.connect() as connection:
        booking = connection.execute(text(
            "SELECT status, closed_at FROM bookings WHERE id = 801"
        )).one()
        package = connection.execute(text(
            "SELECT remaining_lessons, reserved_lessons FROM lesson_packages WHERE id = 401"
        )).one()
        entry_bookings = connection.scalars(text(
            "SELECT booking_id FROM gym_entries ORDER BY id"
        )).all()
        operations = connection.execute(text(
            "SELECT operation, COUNT(*) AS total FROM operation_records GROUP BY operation"
        )).all()
    return {
        "booking_status": booking.status,
        "booking_closed_at": booking.closed_at,
        "package": (package.remaining_lessons, package.reserved_lessons),
        "entry_bookings": entry_bookings,
        "operations": sorted((row.operation, row.total) for row in operations),
    }


def test_cancel_booking_committed_first_rejects_booking_entry(
    initialized_mysql_database, access_logic, reservation_logic, monkeypatch,
):
    """取消预约先提交：随后取得行锁的预约来源入场被拒，没有入场记录。

    交错钉死为入场一线在取会员行锁之前停住，取消一线走到取预约行锁之前才继续，
    取消提交后放行入场（见 _pause_entry_before_member_lock）。入场随后取得的预约行
    已是 cancelled，在预约来源校验处抛 BookingEntryNotEligible；课包占用只由取消
    释放一次。两路用不同的前台账号，避免身份复核的账号行锁把两路提前串行化。
    变异点：把入场服务里课次与预约的锁定读换成普通读，入场沿用旧快照里的 reserved
    与 scheduled。预期失败：入场登记成功，`pytest.raises` 落空。
    """
    engine = initialized_mysql_database
    _seed_today_booking(
        engine, member_id=10, session_id=30, package_id=401, item_id=601,
        order_id=701, booking_id=801,
    )
    at_window = Event()
    cancelled = Event()
    snapshots = []
    flags = _pause_entry_before_member_lock(
        monkeypatch, booking_id=801, cancelled=cancelled, at_window=at_window,
        snapshots=snapshots,
    )

    def register():
        flags.role = "entry"
        try:
            return access_logic.register_entry(DESK1, EntryInput(
                member_id=10, source=_booking_source(801),
            ), REQUEST_A)
        finally:
            # 入场一线没能到达窗口时也放行取消一线，不让它等到超时。
            at_window.set()

    def cancel():
        flags.role = "cancel"
        try:
            return reservation_logic.cancel(DESK2, 801, REQUEST_C)
        finally:
            # 取消一线返回或失败都放行入场一线；成功时事务已提交。
            cancelled.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        entry_future = pool.submit(register)
        cancel_future = pool.submit(cancel)
        view = cancel_future.result(timeout=60)
        with pytest.raises(BookingEntryNotEligible, match="预约状态不允许作为入场来源"):
            entry_future.result(timeout=60)

    # 窗口成立：入场一线停住时预约仍是 reserved。
    assert snapshots == ["reserved"]
    assert view.status == "cancelled"
    state = _booking_state(engine)
    assert state["booking_status"] == "cancelled"
    assert state["package"] == (10, 0)
    assert state["entry_bookings"] == []
    assert state["operations"] == [("cancel_booking", 1)]


def test_entry_committed_first_blocks_booking_cancellation(
    initialized_mysql_database, access_logic, reservation_logic, monkeypatch,
):
    """入场先提交：随后取得行锁的取消预约被拒，课包占用不释放。

    交错钉死为取消一线在取会员行锁之前停住，入场提交之后才继续（见
    _pause_cancel_before_member_lock）。取消用锁定当前读核对入场，读到已提交的入场
    记录，抛 InvalidState；预约保持 reserved。
    变异点：把取消服务里核对入场的锁定读换成普通读，沿用旧快照读不到入场记录。
    预期失败：取消成功，`pytest.raises` 落空。
    """
    engine = initialized_mysql_database
    _seed_today_booking(
        engine, member_id=10, session_id=30, package_id=401, item_id=601,
        order_id=701, booking_id=801,
    )
    at_window = Event()
    entered = Event()
    snapshots = []
    flags = _pause_cancel_before_member_lock(
        monkeypatch, booking_id=801, entered=entered, at_window=at_window,
        snapshots=snapshots,
    )

    def register():
        flags.role = "entry"
        try:
            return access_logic.register_entry(DESK1, EntryInput(
                member_id=10, source=_booking_source(801),
            ), REQUEST_A)
        finally:
            # 入场一线返回或失败都放行取消一线；成功时事务已提交。
            entered.set()

    def cancel():
        flags.role = "cancel"
        try:
            return reservation_logic.cancel(DESK2, 801, REQUEST_C)
        finally:
            # 取消一线没能到达窗口时也放行入场一线，不让它等到超时。
            at_window.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        entry_future = pool.submit(register)
        cancel_future = pool.submit(cancel)
        view = entry_future.result(timeout=60)
        with pytest.raises(InvalidState, match="该预约已用于入场，不能取消"):
            cancel_future.result(timeout=60)

    # 窗口成立：取消一线停住时该预约还没有入场记录。
    assert snapshots == [None]
    assert view.authorization.kind == "booking"
    state = _booking_state(engine)
    assert state["booking_status"] == "reserved"
    assert state["package"] == (10, 1)
    assert state["entry_bookings"] == [801]
    assert state["operations"] == [("register_entry", 1)]


def test_cancel_session_committed_first_rejects_booking_entry(
    initialized_mysql_database, access_logic, reservation_logic, monkeypatch,
):
    """取消课次先提交：随后取得行锁的预约来源入场被拒，没有入场记录。

    交错与 test_cancel_booking_committed_first_rejects_booking_entry 相同，取消一线
    改为管理员取消课次：预约随课次置为 cancelled、课包占用释放。入场随后在预约
    来源校验处抛 BookingEntryNotEligible（预约状态的判断先于课次状态）。
    变异点：把入场服务里课次与预约的锁定读换成普通读。预期失败：入场登记成功，
    `pytest.raises` 落空。
    """
    engine = initialized_mysql_database
    _seed_today_booking(
        engine, member_id=10, session_id=30, package_id=401, item_id=601,
        order_id=701, booking_id=801,
    )
    at_window = Event()
    cancelled = Event()
    snapshots = []
    flags = _pause_entry_before_member_lock(
        monkeypatch, booking_id=801, cancelled=cancelled, at_window=at_window,
        snapshots=snapshots,
    )

    def register():
        flags.role = "entry"
        try:
            return access_logic.register_entry(DESK1, EntryInput(
                member_id=10, source=_booking_source(801),
            ), REQUEST_A)
        finally:
            at_window.set()

    def cancel():
        flags.role = "cancel"
        try:
            return reservation_logic.cancel_session(ADMIN, 30, REQUEST_D)
        finally:
            cancelled.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        entry_future = pool.submit(register)
        cancel_future = pool.submit(cancel)
        view = cancel_future.result(timeout=60)
        with pytest.raises(BookingEntryNotEligible, match="预约状态不允许作为入场来源"):
            entry_future.result(timeout=60)

    # 窗口成立：入场一线停住时预约仍是 reserved。
    assert snapshots == ["reserved"]
    assert view.status == "cancelled"
    state = _booking_state(engine)
    assert state["booking_status"] == "cancelled"
    assert state["package"] == (10, 0)
    assert state["entry_bookings"] == []
    assert state["operations"] == [("cancel_session", 1)]


def test_entry_kept_when_session_cancelled_after_entry(
    initialized_mysql_database, access_logic, reservation_logic, monkeypatch,
):
    """入场先提交后管理员取消课次：课次照常取消，入场记录保留。

    交错与 test_entry_committed_first_blocks_booking_cancellation 相同，取消一线改为
    管理员取消课次。取消课次处理的是场馆侧取消，不受入场记录限制：该预约随课次
    取消、课包占用释放，已登记的入场记录不删除，今日入场查询仍返回这条记录。
    变异点：在随课次取消预约的服务方法（BookingService.cancel_for_session）里加上
    「已有入场记录就拒绝」的守卫。预期失败：取消课次抛 InvalidState，用例以该异常
    失败。
    """
    engine = initialized_mysql_database
    _seed_today_booking(
        engine, member_id=10, session_id=30, package_id=401, item_id=601,
        order_id=701, booking_id=801,
    )
    at_window = Event()
    entered = Event()
    snapshots = []
    flags = _pause_cancel_before_member_lock(
        monkeypatch, booking_id=801, entered=entered, at_window=at_window,
        snapshots=snapshots,
    )

    def register():
        flags.role = "entry"
        try:
            return access_logic.register_entry(DESK1, EntryInput(
                member_id=10, source=_booking_source(801),
            ), REQUEST_A)
        finally:
            entered.set()

    def cancel():
        flags.role = "cancel"
        try:
            return reservation_logic.cancel_session(ADMIN, 30, REQUEST_D)
        finally:
            at_window.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        entry_future = pool.submit(register)
        cancel_future = pool.submit(cancel)
        view = entry_future.result(timeout=60)
        assert cancel_future.result(timeout=60).status == "cancelled"

    # 窗口成立：取消一线停住时该预约还没有入场记录。
    assert snapshots == [None]
    assert view.authorization.kind == "booking"
    state = _booking_state(engine)
    assert state["booking_status"] == "cancelled"
    assert state["booking_closed_at"] is not None
    assert state["package"] == (10, 0)
    assert state["entry_bookings"] == [801]
    assert state["operations"] == [("cancel_session", 1), ("register_entry", 1)]
    today = access_logic.get_today_entry(DESK1, 10)
    assert today.id == view.id
    assert today.authorization.kind == "booking"
