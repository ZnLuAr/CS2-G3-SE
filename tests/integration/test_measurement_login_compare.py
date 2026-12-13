"""MEASURE-01/MEASURE-03：经真实登录录入体测，并在 MySQL 上对比同会员两次记录。"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.config import LogConfig
from src.errors import AuthenticationError, InvalidInputError
from src.logic.auth_logic import AuthLogic
from src.logic.measurement_logic import MeasurementLogic
from src.models.contracts import MeasurementInput
from src.security.passwords import hash_password
from src.services.auth_service import AuthService
from src.services.measurement_service import MeasurementService


USERNAME = "mlogin_coach"
PASSWORD = "coach-pass-2026"


def _seed(engine):
    """预置教练账号、会员、进行中的私教课与预约；返回采样时刻。

    教练账号的密码哈希由 src.security.passwords.hash_password 生成，与登录
    校验使用的库和参数一致。预约需要的课包购买链路（订单、项目、课包）只为
    满足 bookings.lesson_package_id 的外键；各列对照 sql/001_initial_schema.sql。
    """
    now = datetime.now(timezone.utc)
    params = {
        "username": USERNAME, "password_hash": hash_password(PASSWORD),
        "now": now.replace(tzinfo=None),
        "start": (now - timedelta(minutes=30)).replace(tzinfo=None),
        "end": (now + timedelta(minutes=30)).replace(tzinfo=None),
    }
    statements = [
        "INSERT INTO accounts (id,username,password_hash,role) VALUES (1,:username,:password_hash,'coach')",
        "INSERT INTO members (id,name) VALUES (10,'Login compare member')",
        "INSERT INTO coaches (id,name) VALUES (20,'Login compare coach')",
        "INSERT INTO coach_account_links (account_id,coach_id,linked_at,linked_by) VALUES (1,20,:now,1)",
        "INSERT INTO courses (id,name,duration_minutes) VALUES (1,'Private session',60)",
        "INSERT INTO rooms (id,name) VALUES (1,'Test room')",
        "INSERT INTO course_sessions (id,course_id,coach_id,room_id,course_name,kind,starts_at,ends_at,"
        "capacity) VALUES (30,1,20,1,'Private session','private',:start,:end,1)",
        "INSERT INTO lesson_package_products (id,name,price,lesson_credits) VALUES (1,'Test lessons',100.00,10)",
        "INSERT INTO sale_orders (id,member_id,kind,total_amount,sold_at,operator_id) "
        "VALUES (1,10,'lesson_package',100.00,:now,1)",
        "INSERT INTO sale_items (id,sale_order_id,member_id,kind,product_name,quantity,unit_price,line_amount) "
        "VALUES (1,1,10,'lesson_package','Test lessons',1,100.00,100.00)",
        "INSERT INTO lesson_package_sale_items (sale_item_id,member_id,lesson_package_product_id) "
        "VALUES (1,10,1)",
        "INSERT INTO lesson_packages (id,member_id,product_id,purchase_sale_item_id,name,total_lessons,"
        "remaining_lessons,reserved_lessons,valid_from) VALUES (1,10,1,1,'Test lessons',10,10,1,'2026-01-01')",
        "INSERT INTO bookings (id,member_id,session_id,lesson_package_id,booked_at) "
        "VALUES (40,10,30,1,:start)",
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement), params)
    return now


def _auth_logic(engine) -> AuthLogic:
    return AuthLogic(lambda: Session(engine), AuthService(log_config=LogConfig()))


def _measurement_logic(engine) -> MeasurementLogic:
    return MeasurementLogic(
        lambda: Session(engine), MeasurementService(AuthService(log_config=LogConfig())),
    )


def test_login_coach_records_and_reads_back_measurement(initialized_mysql_database):
    """经 AuthLogic.login 取得教练身份后录入体测，再读回同一条记录。"""
    engine = initialized_mysql_database
    now = _seed(engine)
    actor = _auth_logic(engine).login(USERNAME, PASSWORD)
    assert (actor.account_id, actor.role, actor.member_id, actor.coach_id) == (1, "coach", None, 20)
    # 密码不匹配时登录被拒，证明身份确实来自预置哈希的校验。
    with pytest.raises(AuthenticationError):
        _auth_logic(engine).login(USERNAME, "wrong-password-1")

    logic = _measurement_logic(engine)
    recorded = logic.record(actor, MeasurementInput(
        member_id=10, measured_at=now,
        height_cm=Decimal("170.05"), weight_kg=Decimal("60.15"), body_fat_pct=None,
    ))
    assert recorded.member_id == 10 and recorded.coach_id == 20
    assert recorded.measured_at == now
    assert recorded.height_cm == Decimal("170.05")
    assert recorded.weight_kg == Decimal("60.15")
    assert recorded.body_fat_pct is None
    # 读回的整条记录与录入返回值相同：时刻保留微秒，数值保留两位小数。
    assert logic.get_measurement(actor, recorded.id) == recorded
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM body_measurements")).scalar_one() == 1


def test_compare_orders_by_measured_at_then_id_and_computes_deltas(initialized_mysql_database):
    """同会员两条记录按 (measured_at, id) 稳定排序，差值为后一条减前一条，体脂可空。

    测量时刻更早的记录即使编号更大也排在前；测量时刻相同的两条按编号排序。"""
    engine = initialized_mysql_database
    now = _seed(engine)
    actor = _auth_logic(engine).login(USERNAME, PASSWORD)
    logic = _measurement_logic(engine)

    before = logic.record(actor, MeasurementInput(
        member_id=10, measured_at=now - timedelta(days=2),
        height_cm=Decimal("170.00"), weight_kg=Decimal("60.00"), body_fat_pct=Decimal("20.00"),
    ))
    after = logic.record(actor, MeasurementInput(
        member_id=10, measured_at=now,
        height_cm=Decimal("170.50"), weight_kg=Decimal("58.25"), body_fat_pct=None,
    ))
    comparison = logic.compare(actor, before.id, after.id)
    assert comparison.before.id == before.id and comparison.after.id == after.id
    # 差值 = 后一条 - 前一条：体重下降得到负数。
    assert comparison.height_delta_cm == Decimal("0.50")
    assert comparison.weight_delta_kg == Decimal("-1.75")
    # 任一条体脂为空时差值为空，不当作 0 处理。
    assert comparison.body_fat_delta_pct is None

    # 测量时刻相同的两条按编号排序：先录入的编号小，可以作为前一条。
    tie_first = logic.record(actor, MeasurementInput(
        member_id=10, measured_at=now - timedelta(days=1),
        height_cm=Decimal("171.00"), weight_kg=Decimal("61.00"), body_fat_pct=Decimal("21.00"),
    ))
    tie_second = logic.record(actor, MeasurementInput(
        member_id=10, measured_at=now - timedelta(days=1),
        height_cm=Decimal("171.00"), weight_kg=Decimal("61.00"), body_fat_pct=Decimal("21.00"),
    ))
    tie = logic.compare(actor, tie_first.id, tie_second.id)
    assert (tie.before.id, tie.after.id) == (tie_first.id, tie_second.id)
    assert tie.height_delta_cm == 0 and tie.weight_delta_kg == 0

    # 晚录入但测量时刻更早：编号更大却排在前，先后由测量时刻决定而不是编号。
    backdated = logic.record(actor, MeasurementInput(
        member_id=10, measured_at=now - timedelta(days=5),
        height_cm=Decimal("169.00"), weight_kg=Decimal("62.00"), body_fat_pct=Decimal("22.00"),
    ))
    earlier = logic.compare(actor, backdated.id, before.id)
    assert (earlier.before.id, earlier.after.id) == (backdated.id, before.id)
    assert earlier.weight_delta_kg == Decimal("-2.00")

    # 顺序颠倒或两条同号都按输入错误拒绝，两种拒绝的理由不同。
    with pytest.raises(InvalidInputError, match="从早到晚"):
        logic.compare(actor, after.id, before.id)
    with pytest.raises(InvalidInputError, match="从早到晚"):
        logic.compare(actor, tie_second.id, tie_first.id)
    with pytest.raises(InvalidInputError, match="从早到晚"):
        logic.compare(actor, before.id, backdated.id)
    with pytest.raises(InvalidInputError, match="请选择两条不同的体测记录"):
        logic.compare(actor, before.id, before.id)
