"""MEM-02 / MEM-03 / MEM-04：在 MySQL 结构上验证会员列表筛选分页、改资料与时间戳。"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.config import LogConfig
from src.errors import InvalidInputError, NotFoundError, PermissionDenied
from src.logic.member_logic import MemberLogic
from src.models.contracts import Actor, MemberInput, MemberQuery, PageRequest
from src.services.auth_service import AuthService
from src.services.member_service import MemberService

# 种子档案的时间戳固定在过去，和仓储按当前 UTC 写入的时间戳区分开。
PAST = datetime(2026, 1, 1, 0, 0, 0)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
MEMBER = Actor(account_id=2, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=30)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
REQUEST_ID = "6f1c2d3e-4a5b-4c6d-8e7f-90a1b2c3d4e5"

# 姓名 11 含 LIKE 通配符字面量；姓名 12 含 "50xy"，用来证明 % 与 _ 按字面量匹配：
# 关键字 "50%" 和 "_x" 不应命中它。
SEEDED_NAMES = {10: "Alice", 11: "Bob 50%_\\", 12: "Carol 50xy", 13: "Alice Chen", 14: "Eve"}


def _seed(engine):
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id,username,password_hash,role) VALUES "
            "(1,'profile_reception','test-unused','receptionist'),"
            "(2,'profile_member','test-unused','member'),"
            "(3,'profile_coach','test-unused','coach'),"
            "(4,'profile_admin','test-unused','admin')"
        ))
        connection.execute(text("INSERT INTO coaches (id,name) VALUES (30,'Profile coach')"))
        connection.execute(text(
            "INSERT INTO members (id,name,phone,status,archived_at,created_at,updated_at) VALUES "
            "(10,:n10,'13800000010','active',NULL,:past,:past),"
            "(11,:n11,NULL,'active',NULL,:past,:past),"
            "(12,:n12,NULL,'active',NULL,:past,:past),"
            "(13,:n13,NULL,'active',NULL,:past,:past),"
            "(14,:n14,NULL,'archived',:past,:past,:past)"
        ), {"past": PAST, **{f"n{member_id}": name for member_id, name in SEEDED_NAMES.items()}})
        connection.execute(text(
            "INSERT INTO member_account_links (account_id,member_id,linked_at,linked_by) VALUES (2,10,:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO coach_account_links (account_id,coach_id,linked_at,linked_by) VALUES (3,30,:past,1)"
        ), {"past": PAST})


def _logic(engine):
    return MemberLogic(lambda: Session(engine), MemberService(AuthService(log_config=LogConfig())))


def _ids(logic, actor, **query):
    page = logic.list_members(actor, MemberQuery(paging=PageRequest(), **query))
    return [view.id for view in page.items], page.total


def test_list_pages_and_filters_with_escaped_wildcards(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)

    # 无条件：按 id 升序、总数与分页口径一致，越界页返回空 Page 但总数不变。
    assert _ids(logic, RECEPTIONIST) == ([10, 11, 12, 13, 14], 5)
    first = logic.list_members(RECEPTIONIST, MemberQuery(paging=PageRequest(page=1, page_size=2)))
    last = logic.list_members(RECEPTIONIST, MemberQuery(paging=PageRequest(page=3, page_size=2)))
    beyond = logic.list_members(RECEPTIONIST, MemberQuery(paging=PageRequest(page=4, page_size=2)))
    assert ([view.id for view in first.items], first.total, first.page, first.page_size) == ([10, 11], 5, 1, 2)
    assert ([view.id for view in last.items], last.total) == ([14], 5)
    assert ([view.id for view in beyond.items], beyond.total) == ([], 5)

    # 关键字按姓名包含匹配；输入里的 % 和 _ 按字面量处理（漏转义时会多出姓名 12）。
    assert _ids(logic, RECEPTIONIST, keyword="Alice") == ([10, 13], 2)
    assert _ids(logic, RECEPTIONIST, keyword="50%_\\") == ([11], 1)
    assert _ids(logic, RECEPTIONIST, keyword="50%") == ([11], 1)
    assert _ids(logic, RECEPTIONIST, keyword="_x") == ([], 0)
    assert _ids(logic, RECEPTIONIST, keyword="  50xy ") == ([12], 1)
    assert _ids(logic, RECEPTIONIST, keyword="nobody") == ([], 0)

    # 编号、状态、组合筛选，以及筛选与分页叠加。
    assert _ids(logic, RECEPTIONIST, member_id=12) == ([12], 1)
    assert _ids(logic, RECEPTIONIST, status="archived") == ([14], 1)
    assert _ids(logic, RECEPTIONIST, status="active") == ([10, 11, 12, 13], 4)
    assert _ids(logic, RECEPTIONIST, member_id=10, keyword="Alice", status="active") == ([10], 1)
    filtered = logic.list_members(
        RECEPTIONIST, MemberQuery(keyword="Alice", paging=PageRequest(page=2, page_size=1))
    )
    assert ([view.id for view in filtered.items], filtered.total) == ([13], 2)

    # 行映射：联系方式、归档时刻与时间戳（库内无时区 UTC 补回时区）。
    archived = logic.list_members(
        RECEPTIONIST, MemberQuery(status="archived", paging=PageRequest())
    ).items[0]
    assert archived.archived_at == PAST.replace(tzinfo=timezone.utc)
    assert first.items[0].phone == "13800000010"
    assert first.items[0].archived_at is None
    assert first.items[0].created_at == PAST.replace(tzinfo=timezone.utc)
    assert first.items[1].phone is None


def test_list_visibility_follows_roles(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)

    # 会员只能查到本人；指定他人编号返回空 Page；详情同样按可见范围。
    assert _ids(logic, MEMBER) == ([10], 1)
    assert _ids(logic, MEMBER, keyword="Alice") == ([10], 1)
    assert _ids(logic, MEMBER, member_id=13) == ([], 0)
    assert logic.get_member(MEMBER, 10).created_at == PAST.replace(tzinfo=timezone.utc)
    with pytest.raises(NotFoundError):
        logic.get_member(MEMBER, 13)
    with pytest.raises(PermissionDenied):
        logic.list_members(COACH, MemberQuery(paging=PageRequest()))

    # 管理员可查看全部档案与任意详情。
    assert _ids(logic, ADMIN) == ([10, 11, 12, 13, 14], 5)
    assert logic.get_member(ADMIN, 13).name == "Alice Chen"


def test_update_profile_changes_only_name_and_phone(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)
    before = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=2)

    view = logic.update_member(
        RECEPTIONIST, 10, MemberInput(name="  Alicia  ", phone=" 13900000001 ")
    )

    assert (view.id, view.name, view.phone) == (10, "Alicia", "13900000001")
    assert view.status == "active" and view.archived_at is None
    assert view.updated_at.tzinfo == timezone.utc
    assert before <= view.updated_at.replace(tzinfo=None) <= datetime.now(timezone.utc).replace(tzinfo=None)
    with Session(engine) as session:
        row = session.execute(text(
            "SELECT name,phone,status,archived_at,created_at,updated_at FROM members WHERE id = 10"
        )).mappings().one()
    assert row["name"] == "Alicia" and row["phone"] == "13900000001"
    assert row["status"] == "active" and row["archived_at"] is None
    assert row["created_at"] == PAST
    assert before <= row["updated_at"] <= datetime.now(timezone.utc).replace(tzinfo=None)
    assert row["updated_at"] == view.updated_at.replace(tzinfo=None)

    # phone=None 清空联系方式；其余档案的姓名与联系方式不受影响。
    cleared = logic.update_member(RECEPTIONIST, 10, MemberInput(name="Alicia", phone=None))
    assert (cleared.name, cleared.phone) == ("Alicia", None)
    with Session(engine) as session:
        assert session.execute(text("SELECT phone FROM members WHERE id = 10")).scalar_one() is None
    assert [(v.id, v.name, v.phone) for v in logic.list_members(
        RECEPTIONIST, MemberQuery(paging=PageRequest())
    ).items] == [
        (10, "Alicia", None), (11, "Bob 50%_\\", None), (12, "Carol 50xy", None),
        (13, "Alice Chen", None), (14, "Eve", None),
    ]

    # 非法输入在写库前被拒绝，旧值保持不变（MEM-03 验收）。
    with pytest.raises(InvalidInputError):
        logic.update_member(RECEPTIONIST, 10, MemberInput(name="Broken", phone=""))
    kept = logic.get_member(RECEPTIONIST, 10)
    assert (kept.name, kept.phone) == ("Alicia", None)

    with pytest.raises(NotFoundError):
        logic.update_member(RECEPTIONIST, 999, MemberInput(name="Nobody", phone=None))
    with pytest.raises(PermissionDenied):
        logic.update_member(MEMBER, 10, MemberInput(name="Self edit", phone=None))

    # 管理员同样可以改资料。
    edited = logic.update_member(ADMIN, 13, MemberInput(name="Admin edited", phone=None))
    assert (edited.id, edited.name) == (13, "Admin edited")


def test_create_member_writes_utc_timestamps(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)
    before = datetime.now(timezone.utc).replace(tzinfo=None)

    view = logic.create_member(RECEPTIONIST, MemberInput(name="Fresh member", phone=None), REQUEST_ID)

    after = datetime.now(timezone.utc).replace(tzinfo=None)
    created_at = view.created_at.replace(tzinfo=None)
    assert view.created_at.tzinfo == timezone.utc and before <= created_at <= after
    assert view.status == "active" and view.archived_at is None
    with Session(engine) as session:
        row = session.execute(text(
            "SELECT name,created_at,updated_at FROM members WHERE id = :member_id"
        ), {"member_id": view.id}).mappings().one()
    # 视图里的时间戳就是库内 DATETIME(6) 列的值；按 UTC 写入由上面的区间断言证明。
    assert row["name"] == "Fresh member"
    assert row["created_at"] == created_at
    assert row["updated_at"] == created_at == view.updated_at.replace(tzinfo=None)


# ---- MEM-06 归档与恢复（真实 MySQL 上走完整三层）----

def _seed_archive_relations(engine):
    """为会员 10 造 1 条预约、1 张期限卡、1 个课包、2 笔收款的最小关联数据。"""
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO courses (id,name,duration_minutes) VALUES (1,'Archive course',60)"))
        connection.execute(text("INSERT INTO rooms (id,name) VALUES (1,'Room A')"))
        connection.execute(text(
            "INSERT INTO course_sessions (id,course_id,coach_id,room_id,course_name,kind,capacity,starts_at,ends_at) "
            "VALUES (1,1,30,1,'Archive course','private',1,'2026-01-10 02:00:00','2026-01-10 03:00:00')"
        ))
        connection.execute(text(
            "INSERT INTO gym_card_products (id,kind,name,price) VALUES (1,'duration','Month card',199.00)"
        ))
        connection.execute(text(
            "INSERT INTO lesson_package_products (id,name,price,lesson_credits) VALUES (1,'Ten pack',999.00,10)"
        ))
        connection.execute(text(
            "INSERT INTO sale_orders (id,member_id,kind,total_amount,sold_at,operator_id) VALUES "
            "(1,10,'gym_card',199.00,:past,1),(2,10,'lesson_package',999.00,:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO sale_items (id,sale_order_id,member_id,kind,product_name,quantity,unit_price,line_amount) VALUES "
            "(1,1,10,'gym_card','Month card',1,199.00,199.00),"
            "(2,2,10,'lesson_package','Ten pack',1,999.00,999.00)"
        ))
        connection.execute(text(
            "INSERT INTO gym_card_sale_items (sale_item_id,member_id,kind,gym_card_product_id) VALUES (1,10,'gym_card',1)"
        ))
        connection.execute(text(
            "INSERT INTO lesson_package_sale_items (sale_item_id,member_id,kind,lesson_package_product_id) "
            "VALUES (2,10,'lesson_package',1)"
        ))
        connection.execute(text(
            "INSERT INTO payments (id,sale_order_id,member_id,amount,method,paid_at,operator_id) VALUES "
            "(1,1,10,199.00,'cash',:past,1),(2,2,10,999.00,'card',:past,1)"
        ), {"past": PAST})
        connection.execute(text(
            "INSERT INTO gym_cards (id,member_id,product_id,kind,purchase_sale_item_id,name,status) VALUES "
            "(1,10,1,'duration',1,'Month card','active')"
        ))
        connection.execute(text(
            "INSERT INTO duration_gym_cards (gym_card_id,member_id,kind,valid_days,start_policy,valid_from,valid_until) "
            "VALUES (1,10,'duration',30,'immediate','2026-01-01','2026-01-31')"
        ))
        connection.execute(text(
            "INSERT INTO lesson_packages (id,member_id,product_id,purchase_sale_item_id,name,total_lessons,"
            "remaining_lessons,reserved_lessons,valid_from) VALUES "
            "(1,10,1,2,'Ten pack',10,8,1,'2026-01-01')"
        ))
        connection.execute(text(
            "INSERT INTO bookings (id,member_id,session_id,lesson_package_id,status,booked_at) VALUES "
            "(1,10,1,1,'reserved',:past)"
        ), {"past": PAST})


def _related_rows(engine):
    """归档前后逐行核对的关联数据，按表分组返回主键与关键列。"""
    with Session(engine) as session:
        booking = session.execute(text(
            "SELECT id,member_id,session_id,lesson_package_id,status,booked_at FROM bookings WHERE id = 1"
        )).mappings().one()
        card = session.execute(text(
            "SELECT id,member_id,product_id,kind,purchase_sale_item_id,name,status FROM gym_cards WHERE id = 1"
        )).mappings().one()
        duration = session.execute(text(
            "SELECT gym_card_id,valid_days,start_policy,valid_from,valid_until FROM duration_gym_cards "
            "WHERE gym_card_id = 1"
        )).mappings().one()
        package = session.execute(text(
            "SELECT id,member_id,product_id,purchase_sale_item_id,name,total_lessons,remaining_lessons,"
            "reserved_lessons,valid_from,valid_until,status FROM lesson_packages WHERE id = 1"
        )).mappings().one()
        payments = session.execute(text(
            "SELECT id,sale_order_id,member_id,amount,method,paid_at,operator_id FROM payments ORDER BY id"
        )).mappings().all()
    return [dict(row) for row in (booking, card, duration, package, *payments)]


def test_archive_and_restore_write_status_and_archive_time(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)
    before = datetime.now(timezone.utc).replace(tzinfo=None)

    archived = logic.set_member_status(ADMIN, 10, "archived")

    after = datetime.now(timezone.utc).replace(tzinfo=None)
    assert archived.status == "archived" and archived.archived_at is not None
    assert archived.archived_at.tzinfo == timezone.utc
    assert before <= archived.archived_at.replace(tzinfo=None) <= after
    with Session(engine) as session:
        row = session.execute(text(
            "SELECT status,archived_at,updated_at FROM members WHERE id = 10"
        )).mappings().one()
    # ck_members_archive_state：archived 时 archived_at 非空，且与视图一致（无时区 UTC）。
    assert row["status"] == "archived"
    assert row["archived_at"] is not None
    assert row["archived_at"] == archived.archived_at.replace(tzinfo=None)
    assert row["updated_at"] >= before

    restored = logic.set_member_status(ADMIN, 10, "active")

    assert restored.status == "active" and restored.archived_at is None
    with Session(engine) as session:
        row = session.execute(text(
            "SELECT status,archived_at,updated_at FROM members WHERE id = 10"
        )).mappings().one()
    # 恢复后满足 CHECK：active 且 archived_at 清空。
    assert row["status"] == "active" and row["archived_at"] is None


def test_archive_requires_admin_and_rejects_missing(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)

    # 非管理员全部被拒（含与档案关联的会员本人）；档案未被改动。
    with pytest.raises(PermissionDenied):
        logic.set_member_status(RECEPTIONIST, 10, "archived")
    with pytest.raises(PermissionDenied):
        logic.set_member_status(COACH, 10, "archived")
    with pytest.raises(PermissionDenied):
        logic.set_member_status(MEMBER, 10, "archived")
    with pytest.raises(NotFoundError):
        logic.set_member_status(ADMIN, 999, "archived")
    with pytest.raises(InvalidInputError):
        logic.set_member_status(ADMIN, 10, "frozen")
    with pytest.raises(InvalidInputError):
        logic.set_member_status(ADMIN, 0, "archived")
    with Session(engine) as session:
        row = session.execute(text("SELECT status,archived_at FROM members WHERE id = 10")).mappings().one()
    assert row["status"] == "active" and row["archived_at"] is None


def test_archive_keeps_related_records(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    _seed_archive_relations(engine)
    logic = _logic(engine)
    before = _related_rows(engine)

    logic.set_member_status(ADMIN, 10, "archived")

    # 归档只改 members 行：预约、卡、课包、收款逐行原样保留。
    assert _related_rows(engine) == before

    logic.set_member_status(ADMIN, 10, "active")

    assert _related_rows(engine) == before


def test_concurrent_archive_and_update_profile(initialized_mysql_database):
    """行锁串行化：归档与改资料并发提交，两者效果叠加，无死锁无丢失更新。"""
    import threading

    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)
    errors = []

    def archive():
        try:
            logic.set_member_status(ADMIN, 10, "archived")
        except Exception:
            errors.append("archive failed")

    def rename():
        try:
            logic.update_member(RECEPTIONIST, 10, MemberInput(name="Archived Alice", phone=None))
        except Exception:
            errors.append("rename failed")

    threads = [threading.Thread(target=archive), threading.Thread(target=rename)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    with Session(engine) as session:
        row = session.execute(text(
            "SELECT name,status,archived_at FROM members WHERE id = 10"
        )).mappings().one()
    assert row["name"] == "Archived Alice"
    assert row["status"] == "archived" and row["archived_at"] is not None


def test_repeat_archive_is_idempotent(initialized_mysql_database):
    engine = initialized_mysql_database
    _seed(engine)
    logic = _logic(engine)

    first = logic.set_member_status(ADMIN, 10, "archived")
    second = logic.set_member_status(ADMIN, 10, "archived")

    # 重复归档返回当前视图，归档时刻不刷新；库内同样保持第一次的值。
    assert second.status == "archived"
    assert second.archived_at == first.archived_at
    with Session(engine) as session:
        row = session.execute(text("SELECT archived_at FROM members WHERE id = 10")).mappings().one()
    assert row["archived_at"] == first.archived_at.replace(tzinfo=None)
