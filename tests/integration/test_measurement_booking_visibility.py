"""MEASURE-02：体测可见范围随真实预约的生命周期变化，在真实 MySQL 上验证。

预约与取消经 ReservationLogic.book / cancel 走完整用例层链路，体测经
MeasurementLogic 录入和读取；种子逐列对照 sql/001_initial_schema.sql。
MySQL 上等不到下课：需要「时间流逝」的用例用 SQL 把已预约课次的
starts_at、ends_at 改到过去来模拟；取消后的截止由取消时写入的
closed_at 决定，不需要改时间。教练历史可见范围与截止规则见
src/services/measurement_service.py 与 src/db/measurement_repo.py。
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.config import LogConfig
from src.errors import NotFoundError, PermissionDenied
from src.logic.measurement_logic import MeasurementLogic
from src.logic.reservation_logic import ReservationLogic
from src.models.contracts import Actor, BookingInput, MeasurementInput, MeasurementQuery
from src.services.auth_service import AuthService
from src.services.booking_service import BookingService
from src.services.course_service import CourseService
from src.services.measurement_service import MeasurementService
from src.services.notification_service import NotificationService
from src.services.waitlist_service import WaitlistService


PAST = datetime(2026, 1, 1, 0, 0, 0)
# 课次排在十四天后的未来，避开任何「已开课」边界；两个课次相邻（03:00 紧接
# 02:00 的结束时刻），同一会员先后约两节不算撞期。
SESSION_DAY = (datetime.now(timezone.utc) + timedelta(days=14)).replace(
    hour=2, minute=0, second=0, microsecond=0, tzinfo=None,
)
MEMBER10 = Actor(account_id=2, role="member", member_id=10, coach_id=None)
COACH_ID = 30
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=COACH_ID)
REQUEST_BOOK_1 = "30a1b2c3-0000-4000-8000-00000000010a"
REQUEST_BOOK_2 = "30a1b2c3-0000-4000-8000-00000000010b"
REQUEST_CANCEL = "30a1b2c3-0000-4000-8000-00000000020a"


def _at(day_offset: int, hour: int) -> str:
    """课次窗口的 UTC 时刻串：SESSION_DAY 之后第 day_offset 天的 hour 点整。"""
    return (SESSION_DAY + timedelta(days=day_offset)).replace(hour=hour).strftime("%Y-%m-%d %H:%M:%S")


def _seed(engine):
    """账号、档案、两节教练 30 的私教课与会员 10 的课包销售链路。

    列与 sql/001_initial_schema.sql 对齐；课次在未来、课包无期限，
    预约与取消都不受时间边界限制。
    """
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id,username,password_hash,role) VALUES "
            "(1,'measure_recep','test-unused','receptionist'),"
            "(2,'measure_member','test-unused','member'),"
            "(3,'measure_coach','test-unused','coach')"
        ))
        connection.execute(text(
            "INSERT INTO members (id,name,phone,status,archived_at,created_at,updated_at) "
            "VALUES (10,'Measure Alice',NULL,'active',NULL,:past,:past)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO member_account_links (account_id,member_id,linked_at,linked_by) "
            "VALUES (2,10,:past,1)"
        ), {"past": PAST})
        connection.execute(text("INSERT INTO coaches (id,name) VALUES (30,'Measure coach')"))
        connection.execute(text(
            "INSERT INTO coach_account_links (account_id,coach_id,linked_at,linked_by) "
            "VALUES (3,30,:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO courses (id,name,duration_minutes) VALUES (1,'Measure course',60)"
        ))
        connection.execute(text("INSERT INTO rooms (id,name) VALUES (1,'Measure room')"))
        connection.execute(text(
            "INSERT INTO course_sessions (id,course_id,coach_id,room_id,course_name,kind,capacity,"
            "starts_at,ends_at) VALUES "
            "(1,1,30,1,'Measure course','private',1,:s1_start,:s1_end),"
            "(2,1,30,1,'Measure course','private',1,:s2_start,:s2_end)"
        ), {
            "s1_start": _at(0, 2), "s1_end": _at(0, 3),
            "s2_start": _at(0, 3), "s2_end": _at(0, 4),
        })
        connection.execute(text(
            "INSERT INTO lesson_package_products (id,name,price,lesson_credits) VALUES (1,'Ten pack',999.00,10)"
        ))
        connection.execute(text(
            "INSERT INTO sale_orders (id,member_id,kind,total_amount,sold_at,operator_id) "
            "VALUES (1,10,'lesson_package',999.00,:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO sale_items (id,sale_order_id,member_id,kind,product_name,quantity,"
            "unit_price,line_amount) VALUES (1,1,10,'lesson_package','Ten pack',1,999.00,999.00)"
        ))
        connection.execute(text(
            "INSERT INTO lesson_package_sale_items (sale_item_id,member_id,kind,"
            "lesson_package_product_id) VALUES (1,10,'lesson_package',1)"
        ))
        connection.execute(text(
            "INSERT INTO lesson_packages (id,member_id,product_id,purchase_sale_item_id,name,"
            "total_lessons,remaining_lessons,reserved_lessons,valid_from,valid_until) "
            "VALUES (1,10,1,1,'Ten pack',10,10,0,'2026-01-01',NULL)"
        ))


def _reservation_logic(engine) -> ReservationLogic:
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


def _measurement_logic(engine) -> MeasurementLogic:
    """照 test_measurements.py 的构造：体测用例入口共享同一数据库引擎。"""
    return MeasurementLogic(
        lambda: Session(engine), MeasurementService(AuthService(log_config=LogConfig())),
    )


def _book(engine, session_id: int, request_id: str):
    """会员 10 经用例层真实预约教练 30 的课次。"""
    return _reservation_logic(engine).book(
        MEMBER10, BookingInput(member_id=10, session_id=session_id, lesson_package_id=1), request_id,
    )


def _record(engine, measured_at):
    """教练经用例层为会员 10 录入一条体测。"""
    return _measurement_logic(engine).record(COACH, MeasurementInput(
        member_id=10, measured_at=measured_at,
        height_cm=Decimal("170.00"), weight_kg=Decimal("60.00"), body_fat_pct=None,
    ))


def _coach_page(engine):
    """教练视角会员 10 的体测历史页。"""
    return _measurement_logic(engine).list_measurements(COACH, MeasurementQuery(member_id=10))


def _booking_id_of(engine) -> int:
    """当前库里唯一一条预约的编号。"""
    with engine.connect() as connection:
        return int(connection.execute(text("SELECT id FROM bookings")).scalar_one())


def _insert_measurement(engine, *, created_at, measured_at=None):
    """按表结构直插一条体测：created_at 是可见范围判断用的实际录入时刻。

    绕过服务层只为把 created_at 精确放在截止两侧；测量时刻参数可空，
    默认与录入时刻相同，补录用例用它把 measured_at 挪到更早。
    """
    if measured_at is None:
        measured_at = created_at
    with engine.begin() as connection:
        result = connection.execute(text(
            "INSERT INTO body_measurements (member_id,coach_id,measured_at,height_cm,weight_kg,"
            "body_fat_pct,created_at) VALUES (10,30,:measured_at,170.00,60.00,20.00,:created_at)"
        ), {
            "measured_at": _to_naive(measured_at), "created_at": _to_naive(created_at),
        })
    return int(result.lastrowid)


def _to_naive(value: datetime) -> datetime:
    """带时区的时刻转成表里 DATETIME 存的 UTC 无时区值。"""
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value


def test_real_booking_grants_record_and_history(initialized_mysql_database):
    """会员真实预约后教练录入体测，列表 total 与详情读到同一条记录。

    预置会员、教练 30、未来课次与课包；会员经 ReservationLogic.book 预约，
    教练经 MeasurementLogic.record 录入；断言列表 total 为 1、编号正确，
    详情读到刚录入的体重值。
    """
    engine = initialized_mysql_database
    _seed(engine)
    booking = _book(engine, 1, REQUEST_BOOK_1)
    assert booking.status == "reserved" and booking.session.id == 1

    recorded = _record(engine, datetime.now(timezone.utc))
    assert (recorded.member_id, recorded.coach_id) == (10, COACH_ID)

    page = _coach_page(engine)
    assert page.total == 1 and [item.id for item in page.items] == [recorded.id]
    assert _measurement_logic(engine).get_measurement(COACH, recorded.id).weight_kg == Decimal("60.00")


def test_cancel_cutoff_keeps_earlier_and_hides_later_records(initialized_mysql_database):
    """取消预约前录入的记录对教练仍可见；取消后才写入的记录不可见。

    预置同上；预约后教练录入一条，会员经 ReservationLogic.cancel 取消
    （课次在未来，取消不受截止时间限制）。取消后经服务录入被拒（没有当前
    授课预约），再用 SQL 直插一条 created_at 晚于取消时刻的记录，断言
    列表 total 保持 1、只剩取消前那条，晚插入的详情 NotFoundError。
    """
    engine = initialized_mysql_database
    _seed(engine)
    _book(engine, 1, REQUEST_BOOK_1)
    before_cancel = _record(engine, datetime.now(timezone.utc) - timedelta(seconds=1))

    cancelled = _reservation_logic(engine).cancel(MEMBER10, _booking_id_of(engine), REQUEST_CANCEL)
    cutoff = cancelled.closed_at
    assert cutoff is not None

    with pytest.raises(PermissionDenied):
        _record(engine, datetime.now(timezone.utc) - timedelta(seconds=1))
    hidden_id = _insert_measurement(engine, created_at=cutoff + timedelta(microseconds=1))

    page = _coach_page(engine)
    assert page.total == 1 and [item.id for item in page.items] == [before_cancel.id]
    assert _measurement_logic(engine).get_measurement(
        COACH, before_cancel.id).weight_kg == Decimal("60.00")
    with pytest.raises(NotFoundError):
        _measurement_logic(engine).get_measurement(COACH, hidden_id)


def test_session_end_hides_new_records_and_rebooking_restores_history(initialized_mysql_database):
    """课次结束后写入的记录不可见；再次真实预约后，最新历史恢复可见。

    预置同上；预约课次 1 后教练录入一条，随后用 SQL 把课次 1 的起止时刻改成刚刚结束
    （结束时刻取当前时刻，保持 60 分钟时长以满足表 CHECK），以此模拟时间流逝。
    断言：结束后经服务的录入被拒、SQL 直插的记录在列表与详情都不可见、课中录入那条
    仍可见；再经 ReservationLogic.book 约课次 2 后，历史（含结束后写入的那条）恢复
    可见，且能继续经服务录入。
    """
    engine = initialized_mysql_database
    _seed(engine)
    _book(engine, 1, REQUEST_BOOK_1)
    during_session = _record(engine, datetime.now(timezone.utc) - timedelta(seconds=1))

    # 结束时刻取当前时刻：晚于课中录入那条记录的 created_at，早于其后的每次读写。
    ended_at = datetime.now(timezone.utc).replace(tzinfo=None)
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE course_sessions SET starts_at = :start, ends_at = :end WHERE id = 1"
        ), {"start": ended_at - timedelta(hours=1), "end": ended_at})

    with pytest.raises(PermissionDenied):
        _record(engine, datetime.now(timezone.utc) - timedelta(seconds=1))
    # 录入时刻取课次结束后的 1 微秒，不依赖时钟已经走过结束时刻。
    ended_id = _insert_measurement(engine, created_at=ended_at + timedelta(microseconds=1))

    page = _coach_page(engine)
    assert page.total == 1 and [item.id for item in page.items] == [during_session.id]
    with pytest.raises(NotFoundError):
        _measurement_logic(engine).get_measurement(COACH, ended_id)

    _book(engine, 2, REQUEST_BOOK_2)
    page = _coach_page(engine)
    assert page.total == 2
    assert {item.id for item in page.items} == {during_session.id, ended_id}
    restored = _record(engine, datetime.now(timezone.utc))
    page = _coach_page(engine)
    assert page.total == 3 and restored.id in {item.id for item in page.items}


def test_backdated_measured_at_cannot_bypass_cancel_cutoff(initialized_mysql_database):
    """截止按实际录入时刻 created_at 判断：测量日期补到过去也绕不过取消截止。

    预置同上；预约后立即取消。SQL 直插三条对照记录：一条 created_at 在
    截止之后、measured_at 补到很早以前；一条 created_at 恰好等于截止时刻；一条 created_at
    在截止之前。断言后两条可见（截止时刻当刻录入的仍可见）、补录旧测量日期的那条详情
    NotFoundError，证明起作用的是 created_at 而不是 measured_at。
    """
    engine = initialized_mysql_database
    _seed(engine)
    _book(engine, 1, REQUEST_BOOK_1)
    cancelled = _reservation_logic(engine).cancel(MEMBER10, _booking_id_of(engine), REQUEST_CANCEL)
    cutoff = cancelled.closed_at

    backdated_id = _insert_measurement(
        engine, created_at=cutoff + timedelta(microseconds=1), measured_at=PAST,
    )
    at_cutoff_id = _insert_measurement(engine, created_at=cutoff)
    before_cutoff_id = _insert_measurement(engine, created_at=cutoff - timedelta(microseconds=1))

    page = _coach_page(engine)
    assert page.total == 2
    assert [item.id for item in page.items] == [at_cutoff_id, before_cutoff_id]
    with pytest.raises(NotFoundError):
        _measurement_logic(engine).get_measurement(COACH, backdated_id)


def test_member_without_booking_has_no_visible_history(initialized_mysql_database):
    """会员从未有过预约时，直插的体测对教练不可见：列表为空，详情 NotFoundError。

    其余用例里不可见的记录都来自「已有预约、但不满足截止条件」；这里没有任何预约，
    可见范围里按会员的预约判断的那一部分为假。经服务录入同样被拒。
    """
    engine = initialized_mysql_database
    _seed(engine)
    inserted_id = _insert_measurement(engine, created_at=datetime.now(timezone.utc) - timedelta(days=1))

    page = _coach_page(engine)
    assert page.total == 0 and page.items == []
    with pytest.raises(NotFoundError):
        _measurement_logic(engine).get_measurement(COACH, inserted_id)
    with pytest.raises(PermissionDenied):
        _record(engine, datetime.now(timezone.utc))
