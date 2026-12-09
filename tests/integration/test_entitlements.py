"""权益查询、会员资格与作废的 MySQL 集成用例：CARD-03、09、10、12 与 PKG-05、06、08 的服务部分。

在真实 MySQL 上验证：售卡后的权益查询与购买来源追溯、卡作废与幂等；
次卡消耗与会员资格的有效期边界，查不存在的会员编号按记录不存在处理；
卡列表筛选与升序分页；课包不限期与日期筛选；有占用或有开放预约的
课包拒绝作废；越权查询按记录不存在处理；同一卡的并发作废只写一次；
作废与并发插入预约的锁内复核。

本机没有 MySQL，推送前经 labs 推送测试通道在服务器上执行；
编写阶段只以 pytest --collect-only 核对用例可收集。

预约与消课的写入口由预约功能交付，不在本文件的验证范围内；
需要预约数据的场景用直接 SQL 插入预约行构造，并同步把课包的
reserved_lessons 维护成一致的值；这一点写在相应用例的说明里。

并发用例照 tests/integration/test_sales.py 的既有模式：服务线程用不同
的管理员账号；固定竞态窗口用带超时的 Event；只直接用 SQL 连接的线程
不受操作者限制。每条并发用例的变异点与预期失败断言写在 docstring。
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from threading import Event, local
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.config import LogConfig
from src.db.gym_card_repo import GymCardRepository
from src.db.member_repo import MemberRepository
from src.errors import InvalidState, NotFoundError, PermissionDenied
from src.logic.entitlement_logic import EntitlementLogic
from src.logic.sales_logic import SalesLogic
from src.models.contracts import (
    Actor,
    GymCardQuery,
    GymCardSaleInput,
    LessonPackageQuery,
    PageRequest,
)
from src.services.auth_service import AuthService
from src.services.entitlement_query_service import EntitlementQueryService
from src.services.sales_service import SalesService


FRONT = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
MEMBER10 = Actor(account_id=3, role="member", member_id=10, coach_id=None)
MEMBER11 = Actor(account_id=4, role="member", member_id=11, coach_id=None)
COACH = Actor(account_id=5, role="coach", member_id=None, coach_id=20)
ADMIN1 = Actor(account_id=6, role="admin", member_id=None, coach_id=None)
ADMIN2 = Actor(account_id=7, role="admin", member_id=None, coach_id=None)
ZONE = "Asia/Shanghai"
REQUEST_ID = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"


def _today() -> date:
    """门店当天：与被测服务同一时区，从当前时刻取得。"""
    return datetime.now(timezone.utc).astimezone(ZoneInfo(ZONE)).date()


def _entitlement_logic(engine) -> EntitlementLogic:
    service = EntitlementQueryService(
        AuthService(log_config=LogConfig()), timezone_name=ZONE,
    )
    return EntitlementLogic(lambda: Session(engine), service)


def _sales_logic(engine) -> SalesLogic:
    service = SalesService(AuthService(log_config=LogConfig()), timezone_name=ZONE)
    return SalesLogic(lambda: Session(engine), service)


def _seed_people(engine, *, members=(10, 11)) -> None:
    """前台、两个会员、教练与两个管理员账号及档案关联。

    各列对照 accounts(id, username, password_hash, role)、members(id, name,
    status)、member_account_links(account_id, member_id, linked_at, linked_by)、
    coaches(id, name)、coach_account_links(account_id, coach_id, linked_at,
    linked_by)。
    """
    member_rows = ", ".join(
        f"({member_id}, 'Entitle member {member_id}', 'active')" for member_id in members
    )
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id, username, password_hash, role) VALUES "
            "(1, 'ent_front', 'unused', 'receptionist'), "
            "(3, 'ent_member1', 'unused', 'member'), "
            "(4, 'ent_member2', 'unused', 'member'), "
            "(5, 'ent_coach', 'unused', 'coach'), "
            "(6, 'ent_admin1', 'unused', 'admin'), "
            "(7, 'ent_admin2', 'unused', 'admin')"
        ))
        connection.execute(text(
            f"INSERT INTO members (id, name, status) VALUES {member_rows}"
        ))
        link_rows = ", ".join(
            f"(3, {member_id}, NOW(6), 6)" for member_id in members[:1]
        )
        connection.execute(text(
            f"INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by) "
            f"VALUES {link_rows}"
        ))
        if len(members) > 1:
            connection.execute(text(
                "INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by) "
                f"VALUES (4, {members[1]}, NOW(6), 6)"
            ))
        connection.execute(text("INSERT INTO coaches (id, name) VALUES (20, 'Entitle coach')"))
        connection.execute(text(
            "INSERT INTO coach_account_links (account_id, coach_id, linked_at, linked_by) "
            "VALUES (5, 20, NOW(6), 6)"
        ))


def _seed_card_products(engine) -> None:
    """期限卡产品 1（365 天立即生效）、次卡产品 2（10 次）与接续期限卡产品 3（30 天）。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO gym_card_products (id, kind, name, price) VALUES "
            "(1, 'duration', 'Year card', 1999.00), "
            "(2, 'visit', 'Entry card', 500.00), "
            "(3, 'duration', 'Season card', 699.00)"
        ))
        connection.execute(text(
            "INSERT INTO duration_gym_card_products (product_id, kind, valid_days, start_policy) "
            "VALUES (1, 'duration', 365, 'immediate'), (3, 'duration', 30, 'append')"
        ))
        connection.execute(text(
            "INSERT INTO visit_gym_card_products (product_id, kind, total_entries) "
            "VALUES (2, 'visit', 10)"
        ))


def _seed_package_product(engine, product_id=4) -> None:
    """课包产品：10 课时、180 天有效期。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO lesson_package_products (id, name, price, lesson_credits, valid_days) "
            "VALUES (:id, 'PT pack', 3000.00, 10, 180)"
        ), {"id": product_id})


def _seed_duration_card(
    engine, *, member_id, card_id, item_id, order_id, product_id,
    valid_from, valid_days, status="active", name="Year card", start_policy="append",
) -> None:
    """一张期限卡：完整购买来源链路（订单、项目、卡项目、卡根、期限子行）。

    列对照 sale_orders(id, member_id, kind, total_amount, sold_at, operator_id)、
    sale_items(id, sale_order_id, member_id, kind, product_name, quantity,
    unit_price, line_amount)、gym_card_sale_items(sale_item_id, member_id, kind,
    gym_card_product_id)、gym_cards(id, member_id, product_id, kind,
    purchase_sale_item_id, name, status)、duration_gym_cards(gym_card_id,
    member_id, kind, valid_days, start_policy, valid_from, valid_until)；
    CHECK 要求 DATEDIFF(valid_until, valid_from) = valid_days。
    """
    valid_until = valid_from + timedelta(days=valid_days)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
            "VALUES (:order_id, :member_id, 'gym_card', 1999.00, '2026-01-01 09:00:00', 1)"
        ), {"order_id": order_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, "
            "quantity, unit_price, line_amount) "
            "VALUES (:item_id, :order_id, :member_id, 'gym_card', :name, 1, 1999.00, 1999.00)"
        ), {"item_id": item_id, "order_id": order_id, "member_id": member_id, "name": name})
        connection.execute(text(
            "INSERT INTO gym_card_sale_items (sale_item_id, member_id, kind, gym_card_product_id) "
            "VALUES (:item_id, :member_id, 'gym_card', :product_id)"
        ), {"item_id": item_id, "member_id": member_id, "product_id": product_id})
        connection.execute(text(
            "INSERT INTO gym_cards (id, member_id, product_id, kind, purchase_sale_item_id, "
            "name, status) VALUES (:card_id, :member_id, :product_id, 'duration', :item_id, "
            ":name, :status)"
        ), {
            "card_id": card_id, "member_id": member_id, "product_id": product_id,
            "item_id": item_id, "name": name, "status": status,
        })
        connection.execute(text(
            "INSERT INTO duration_gym_cards (gym_card_id, member_id, kind, valid_days, "
            "start_policy, valid_from, valid_until) "
            "VALUES (:card_id, :member_id, 'duration', :valid_days, :start_policy, "
            ":valid_from, :valid_until)"
        ), {
            "card_id": card_id, "member_id": member_id, "valid_days": valid_days,
            "start_policy": start_policy, "valid_from": valid_from.isoformat(),
            "valid_until": valid_until.isoformat(),
        })


def _seed_visit_card(
    engine, *, member_id, card_id, item_id, order_id, product_id,
    total_entries, remaining_entries, status="active",
) -> None:
    """一张次卡：订单、项目、卡项目、卡根与次卡子行。"""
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
            "INSERT INTO gym_card_sale_items (sale_item_id, member_id, kind, gym_card_product_id) "
            "VALUES (:item_id, :member_id, 'gym_card', :product_id)"
        ), {"item_id": item_id, "member_id": member_id, "product_id": product_id})
        connection.execute(text(
            "INSERT INTO gym_cards (id, member_id, product_id, kind, purchase_sale_item_id, "
            "name, status) VALUES (:card_id, :member_id, :product_id, 'visit', :item_id, "
            "'Entry card', :status)"
        ), {
            "card_id": card_id, "member_id": member_id, "product_id": product_id,
            "item_id": item_id, "status": status,
        })
        connection.execute(text(
            "INSERT INTO visit_gym_cards (gym_card_id, member_id, kind, total_entries, "
            "remaining_entries) VALUES (:card_id, :member_id, 'visit', :total, :remaining)"
        ), {
            "card_id": card_id, "member_id": member_id,
            "total": total_entries, "remaining": remaining_entries,
        })


def _seed_package(
    engine, *, member_id, package_id, item_id, order_id, product_id=4,
    total_lessons, remaining_lessons, reserved_lessons, valid_from, valid_until,
) -> None:
    """一个课包：订单、项目、课包项目与课包行（购买项目编号唯一）。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
            "VALUES (:order_id, :member_id, 'lesson_package', 3000.00, "
            "'2026-01-01 09:00:00', 1)"
        ), {"order_id": order_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, "
            "quantity, unit_price, line_amount) "
            "VALUES (:item_id, :order_id, :member_id, 'lesson_package', 'PT pack', 1, "
            "3000.00, 3000.00)"
        ), {"item_id": item_id, "order_id": order_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO lesson_package_sale_items (sale_item_id, member_id, "
            "lesson_package_product_id) VALUES (:item_id, :member_id, :product_id)"
        ), {"item_id": item_id, "member_id": member_id, "product_id": product_id})
        connection.execute(text(
            "INSERT INTO lesson_packages (id, member_id, product_id, purchase_sale_item_id, "
            "name, total_lessons, remaining_lessons, reserved_lessons, valid_from, valid_until) "
            "VALUES (:package_id, :member_id, :product_id, :item_id, 'PT pack', :total, "
            ":remaining, :reserved, :valid_from, :valid_until)"
        ), {
            "package_id": package_id, "member_id": member_id, "product_id": product_id,
            "item_id": item_id, "total": total_lessons, "remaining": remaining_lessons,
            "reserved": reserved_lessons, "valid_from": valid_from.isoformat(),
            "valid_until": valid_until.isoformat() if valid_until else None,
        })


def _seed_gift_origin(engine, *, member_id, card_id, valid_from) -> None:
    """一张赠卡来源的期限卡：课包销售项目、赠卡规则、赠送记录与卡根。

    规则与赠送记录各列对照 lesson_package_gift_rules(id, trigger_product_id,
    reward_gym_card_product_id, reward_quantity, activation_policy, version,
    is_active) 与 gift_grants(id, trigger_sale_item_id, trigger_product_id,
    gift_rule_id, member_id, reward_gym_card_product_id, gift_rule_version,
    activation_policy, reward_product_name, reward_valid_days, sequence,
    granted_at)。
    """
    valid_until = valid_from + timedelta(days=365)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
            "VALUES (500, :member_id, 'lesson_package', 3000.00, '2026-01-01 09:00:00', 1)"
        ), {"member_id": member_id})
        connection.execute(text(
            "INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, "
            "quantity, unit_price, line_amount) "
            "VALUES (501, 500, :member_id, 'lesson_package', 'PT pack', 1, 3000.00, 3000.00)"
        ), {"member_id": member_id})
        connection.execute(text(
            "INSERT INTO lesson_package_sale_items (sale_item_id, member_id, "
            "lesson_package_product_id) VALUES (501, :member_id, 4)"
        ), {"member_id": member_id})
        connection.execute(text(
            "INSERT INTO lesson_package_gift_rules (id, trigger_product_id, "
            "reward_gym_card_product_id, reward_quantity, activation_policy, version, "
            "is_active) VALUES (60, 4, 1, 1, 'append', 1, TRUE)"
        ))
        connection.execute(text(
            "INSERT INTO gift_grants (id, trigger_sale_item_id, trigger_product_id, "
            "gift_rule_id, member_id, reward_gym_card_product_id, gift_rule_version, "
            "activation_policy, reward_product_name, reward_valid_days, sequence, granted_at) "
            "VALUES (61, 501, 4, 60, :member_id, 1, 1, 'append', 'Year card', 365, 1, NOW(6))"
        ), {"member_id": member_id})
        connection.execute(text(
            "INSERT INTO gym_cards (id, member_id, product_id, kind, gift_grant_id, name, "
            "status) VALUES (:card_id, :member_id, 1, 'duration', 61, 'Year card', 'active')"
        ), {"card_id": card_id, "member_id": member_id})
        connection.execute(text(
            "INSERT INTO duration_gym_cards (gym_card_id, member_id, kind, valid_days, "
            "start_policy, valid_from, valid_until) "
            "VALUES (:card_id, :member_id, 'duration', 365, 'append', :valid_from, :valid_until)"
        ), {
            "card_id": card_id, "member_id": member_id,
            "valid_from": valid_from.isoformat(), "valid_until": valid_until.isoformat(),
        })


def _seed_private_session(engine, session_id) -> None:
    """一节私教课次；教练、会员等前置档案由 _seed_people 提供。

    预约行由用例按场景直接插入（预约写入口由预约功能交付）；列对照
    courses(id, name, duration_minutes)、rooms(id, name) 与 course_sessions
    (id, course_id, coach_id, room_id, course_name, kind, starts_at, ends_at,
    capacity)。
    """
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO courses (id, name, duration_minutes) VALUES (1, 'Private session', 60)"
        ))
        connection.execute(text("INSERT INTO rooms (id, name) VALUES (1, 'Entitle room')"))
        connection.execute(text(
            "INSERT INTO course_sessions (id, course_id, coach_id, room_id, course_name, "
            "kind, starts_at, ends_at, capacity) "
            "VALUES (:session_id, 1, 20, 1, 'Private session', 'private', "
            "DATE_ADD(NOW(6), INTERVAL 24 HOUR), DATE_ADD(NOW(6), INTERVAL 25 HOUR), 1)"
        ), {"session_id": session_id})


def test_sell_card_query_void_query(initialized_mysql_database):
    """售卡 → 会员按种类查列表与详情（购买来源可追溯）→ 管理员作废 → 状态与订单付款不变。"""
    engine = initialized_mysql_database
    _seed_people(engine, members=(10,))
    _seed_card_products(engine)
    sales = _sales_logic(engine)
    entitlement = _entitlement_logic(engine)

    sold = sales.sell_gym_card(
        FRONT, GymCardSaleInput(member_id=10, gym_card_product_id=1, method="cash"),
        REQUEST_ID,
    )

    # 期望日期取自售卡时刻：门店午夜落在取日期与售卡之间时，两者会差一天。
    sold_day = sold.order.sold_at.astimezone(ZoneInfo(ZONE)).date()

    page = entitlement.list_gym_cards(
        MEMBER10, GymCardQuery(kind="duration", paging=PageRequest()),
    )
    assert page.total == 1
    card = page.items[0]
    assert card.id == sold.card.id
    assert (card.valid_from, card.valid_until) == (sold_day, sold_day + timedelta(days=365))

    detail = entitlement.get_gym_card(MEMBER10, sold.card.id)
    assert detail.origin.sale_order_id == sold.order.id
    assert detail.origin.sale_item_id == sold.item.id

    voided = entitlement.void_gym_card(ADMIN1, sold.card.id)
    assert voided.status == "void"

    after = entitlement.get_gym_card(MEMBER10, sold.card.id)
    assert after.status == "void"
    remaining = entitlement.list_gym_cards(
        MEMBER10, GymCardQuery(status="void", paging=PageRequest()),
    )
    assert remaining.total == 1 and remaining.items[0].status == "void"

    order_detail = sales.get_sale_order(FRONT, sold.order.id)
    assert order_detail.order.id == sold.order.id
    assert order_detail.payment.id == sold.payment.id
    assert float(order_detail.payment.amount) == 1999.00
    assert order_detail.payment.method == "cash"


def test_visit_card_membership_and_boundary(initialized_mysql_database):
    """次卡有余额时资格有效、耗尽后失效；期限卡生效日当天命中、失效日当天与次日起不命中。"""
    engine = initialized_mysql_database
    _seed_people(engine)
    _seed_card_products(engine)
    today = _today()
    _seed_duration_card(
        engine, member_id=11, card_id=101, item_id=201, order_id=301, product_id=1,
        valid_from=today, valid_days=30,
    )
    sales = _sales_logic(engine)
    entitlement = _entitlement_logic(engine)

    sold = sales.sell_gym_card(
        FRONT, GymCardSaleInput(member_id=10, gym_card_product_id=2, method="cash"),
        REQUEST_ID,
    )
    assert entitlement.get_gym_membership(ADMIN1, 10, today).is_member is True

    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE visit_gym_cards SET remaining_entries = 0 WHERE gym_card_id = :card_id"
        ), {"card_id": sold.card.id})
    assert entitlement.get_gym_membership(ADMIN1, 10, today).is_member is False

    valid = entitlement.get_gym_membership(ADMIN1, 11, today)
    assert valid.is_member is True and valid.eligible_card_ids == (101,)
    assert entitlement.get_gym_membership(ADMIN1, 11, today + timedelta(days=30)).is_member is False
    assert entitlement.get_gym_membership(ADMIN1, 11, today + timedelta(days=31)).is_member is False


def test_list_cards_filters_and_stable_paging(initialized_mysql_database):
    """跨种类、状态与来源的四张卡：筛选语义、id 升序分页与总数一致。

    日期口径：valid_on 天次卡照常命中；expires_before 严格小于，次卡不命中；
    已作废的过期期限卡不命中 valid_on（有效期已过），命中 expires_before
    （只比较失效日、不看状态）。会员身份查询自动限定本人。
    """
    engine = initialized_mysql_database
    _seed_people(engine, members=(10,))
    _seed_card_products(engine)
    _seed_package_product(engine)
    today = _today()
    _seed_duration_card(
        engine, member_id=10, card_id=101, item_id=201, order_id=301, product_id=1,
        valid_from=today - timedelta(days=10), valid_days=365,
    )
    _seed_visit_card(
        engine, member_id=10, card_id=102, item_id=202, order_id=302,
        product_id=2, total_entries=10, remaining_entries=5,
    )
    _seed_duration_card(
        engine, member_id=10, card_id=103, item_id=203, order_id=303, product_id=3,
        valid_from=today - timedelta(days=100), valid_days=30, status="void",
        name="Season card",
    )
    _seed_gift_origin(engine, member_id=10, card_id=104, valid_from=today - timedelta(days=1))
    entitlement = _entitlement_logic(engine)

    everything = entitlement.list_gym_cards(MEMBER10, GymCardQuery(paging=PageRequest()))
    assert everything.total == 4
    assert [card.id for card in everything.items] == [101, 102, 103, 104]

    visits = entitlement.list_gym_cards(
        MEMBER10, GymCardQuery(kind="visit", paging=PageRequest()),
    )
    assert [card.id for card in visits.items] == [102]

    voided = entitlement.list_gym_cards(
        MEMBER10, GymCardQuery(status="void", paging=PageRequest()),
    )
    assert [card.id for card in voided.items] == [103]

    gifted = entitlement.list_gym_cards(
        MEMBER10, GymCardQuery(origin_kind="gift", paging=PageRequest()),
    )
    assert [card.id for card in gifted.items] == [104]
    assert gifted.items[0].origin.gift_grant_id == 61

    valid_on = entitlement.list_gym_cards(
        MEMBER10, GymCardQuery(valid_on=today, paging=PageRequest()),
    )
    assert [card.id for card in valid_on.items] == [101, 102, 104]

    expires_before = entitlement.list_gym_cards(
        MEMBER10, GymCardQuery(expires_before=today + timedelta(days=1), paging=PageRequest()),
    )
    assert [card.id for card in expires_before.items] == [103]

    combined = entitlement.list_gym_cards(
        MEMBER10, GymCardQuery(
            kind="duration", status="active", origin_kind="purchase",
            paging=PageRequest(page=1, page_size=2),
        ),
    )
    assert combined.total == 1
    assert [card.id for card in combined.items] == [101]

    first_page = entitlement.list_gym_cards(
        MEMBER10, GymCardQuery(paging=PageRequest(page=1, page_size=2)),
    )
    second_page = entitlement.list_gym_cards(
        MEMBER10, GymCardQuery(paging=PageRequest(page=2, page_size=2)),
    )
    assert first_page.total == 4 and second_page.total == 4
    assert [card.id for card in first_page.items] == [101, 102]
    assert [card.id for card in second_page.items] == [103, 104]

    empty = entitlement.list_gym_cards(
        MEMBER10, GymCardQuery(kind="visit", status="void", paging=PageRequest()),
    )
    assert empty.total == 0 and empty.items == []


def test_list_packages_null_expiry(initialized_mysql_database):
    """限期与不限期课包：valid_on 与无筛选都命中两者；expires_before 是严格小于
    （valid_until < 参数），给一个晚于限期课包到期日的日期，只命中限期课包，
    不限期课包（valid_until 为 NULL）不命中；余额三值一致。"""
    engine = initialized_mysql_database
    _seed_people(engine, members=(10,))
    _seed_package_product(engine)
    today = _today()
    _seed_package(
        engine, member_id=10, package_id=401, item_id=501, order_id=601,
        total_lessons=10, remaining_lessons=8, reserved_lessons=2,
        valid_from=today - timedelta(days=1), valid_until=today + timedelta(days=180),
    )
    _seed_package(
        engine, member_id=10, package_id=402, item_id=502, order_id=602,
        total_lessons=5, remaining_lessons=5, reserved_lessons=0,
        valid_from=today - timedelta(days=1), valid_until=None,
    )
    entitlement = _entitlement_logic(engine)

    everything = entitlement.list_lesson_packages(
        MEMBER10, LessonPackageQuery(paging=PageRequest()),
    )
    assert everything.total == 2
    assert [package.id for package in everything.items] == [401, 402]

    valid_on = entitlement.list_lesson_packages(
        MEMBER10, LessonPackageQuery(valid_on=today, paging=PageRequest()),
    )
    assert [package.id for package in valid_on.items] == [401, 402]

    # expires_before 是严格小于：参数取晚于限期课包到期日（today + 180 天）
    # 一天的日期，401 命中；不限期课包 402 的 valid_until 为 NULL，不命中。
    expires_before = entitlement.list_lesson_packages(
        MEMBER10, LessonPackageQuery(
            expires_before=today + timedelta(days=181), paging=PageRequest(),
        ),
    )
    assert [package.id for package in expires_before.items] == [401]

    limited = entitlement.get_lesson_package(MEMBER10, 401)
    assert (limited.remaining_lessons, limited.reserved_lessons) == (8, 2)
    assert limited.available_lessons == 6
    unlimited = entitlement.get_lesson_package(MEMBER10, 402)
    assert unlimited.valid_until is None

    with engine.connect() as connection:
        stored = connection.execute(text(
            "SELECT available_lessons FROM lesson_packages WHERE id = 401"
        )).scalar_one()
    assert stored == 6 == limited.available_lessons


def test_void_package_with_open_booking_rejected(initialized_mysql_database):
    """有占用或有开放预约的课包拒绝作废，两类消息分别命中；取消预约后可作废且历史保留。

    占用清零后仍因开放预约被拒，说明开放预约守卫独立于 reserved_lessons
    计数；本用例的预约行在作废调用之前已在独立事务里提交，普通快照读也
    看得到。锁定当前读对早先快照的复核由并发用例
    test_concurrent_void_single_writer 覆盖。

    本用例不经过预约的写入口：预约行用直接 SQL 插入构造，用例在步骤之间
    直接 UPDATE 课包的 reserved_lessons 与预约状态来推进场景（真实系统里
    两者由预约与取消事务一起维护）。
    """
    engine = initialized_mysql_database
    _seed_people(engine, members=(10,))
    _seed_package_product(engine)
    today = _today()
    _seed_package(
        engine, member_id=10, package_id=401, item_id=501, order_id=601,
        total_lessons=10, remaining_lessons=9, reserved_lessons=1,
        valid_from=today - timedelta(days=1), valid_until=today + timedelta(days=180),
    )
    _seed_private_session(engine, 801)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO bookings (id, member_id, session_id, lesson_package_id, status, "
            "booked_at) VALUES (701, 10, 801, 401, 'reserved', NOW(6))"
        ))
    entitlement = _entitlement_logic(engine)

    with pytest.raises(InvalidState) as occupied:
        entitlement.void_lesson_package(ADMIN1, 401)
    assert occupied.value.message == "课包尚有预约占用的课节，不能作废"

    # 占用清零但预约仍开放：开放预约守卫独立于 reserved_lessons 计数；
    # 预约行已在独立事务里提交，普通快照读也看得到。
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE lesson_packages SET reserved_lessons = 0 WHERE id = 401"
        ))
    with pytest.raises(InvalidState) as open_booking:
        entitlement.void_lesson_package(ADMIN1, 401)
    assert open_booking.value.message == "课包存在未结束的预约，不能作废"

    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE bookings SET status = 'cancelled', closed_at = NOW(6) WHERE id = 701"
        ))
    voided = entitlement.void_lesson_package(ADMIN1, 401)
    assert voided.status == "void"

    with engine.connect() as connection:
        booking_status, package_status = connection.execute(text(
            "SELECT b.status, p.status FROM bookings b "
            "JOIN lesson_packages p ON p.id = :package_id WHERE b.id = :booking_id"
        ), {"package_id": 401, "booking_id": 701}).one()
    assert (booking_status, package_status) == ("cancelled", "void")


def test_repeat_void_idempotent(initialized_mysql_database):
    """卡与课包各作废两次：第二次返回同一 void 视图，不再改动数据。"""
    engine = initialized_mysql_database
    _seed_people(engine, members=(10,))
    _seed_card_products(engine)
    _seed_package_product(engine)
    today = _today()
    _seed_duration_card(
        engine, member_id=10, card_id=101, item_id=201, order_id=301, product_id=1,
        valid_from=today - timedelta(days=1), valid_days=365,
    )
    _seed_package(
        engine, member_id=10, package_id=401, item_id=501, order_id=601,
        total_lessons=10, remaining_lessons=10, reserved_lessons=0,
        valid_from=today - timedelta(days=1), valid_until=today + timedelta(days=180),
    )
    entitlement = _entitlement_logic(engine)

    first_card = entitlement.void_gym_card(ADMIN1, 101)
    second_card = entitlement.void_gym_card(ADMIN2, 101)
    assert first_card.status == "void" and second_card == first_card

    first_package = entitlement.void_lesson_package(ADMIN1, 401)
    second_package = entitlement.void_lesson_package(ADMIN2, 401)
    assert first_package.status == "void" and second_package == first_package


def test_member_cannot_query_others(initialized_mysql_database):
    """会员查他人卡与课包按记录不存在处理；教练查任何权益与资格都被拒绝。"""
    engine = initialized_mysql_database
    _seed_people(engine)
    _seed_card_products(engine)
    _seed_package_product(engine)
    today = _today()
    _seed_duration_card(
        engine, member_id=10, card_id=101, item_id=201, order_id=301, product_id=1,
        valid_from=today - timedelta(days=1), valid_days=365,
    )
    _seed_package(
        engine, member_id=10, package_id=401, item_id=501, order_id=601,
        total_lessons=10, remaining_lessons=10, reserved_lessons=0,
        valid_from=today - timedelta(days=1), valid_until=today + timedelta(days=180),
    )
    entitlement = _entitlement_logic(engine)

    with pytest.raises(NotFoundError) as card_hidden:
        entitlement.get_gym_card(MEMBER11, 101)
    assert card_hidden.value.message == "健身房卡不存在"
    with pytest.raises(NotFoundError) as card_list_hidden:
        entitlement.list_gym_cards(
            MEMBER11, GymCardQuery(member_id=10, paging=PageRequest()),
        )
    assert card_list_hidden.value.message == "健身房卡不存在"

    with pytest.raises(NotFoundError) as package_hidden:
        entitlement.get_lesson_package(MEMBER11, 401)
    assert package_hidden.value.message == "课包不存在"
    with pytest.raises(NotFoundError) as package_list_hidden:
        entitlement.list_lesson_packages(
            MEMBER11, LessonPackageQuery(member_id=10, paging=PageRequest()),
        )
    assert package_list_hidden.value.message == "课包不存在"
    with pytest.raises(NotFoundError):
        entitlement.get_gym_membership(MEMBER11, 10, today)

    with pytest.raises(PermissionDenied):
        entitlement.get_gym_card(COACH, 101)
    with pytest.raises(PermissionDenied):
        entitlement.list_gym_cards(COACH, GymCardQuery(paging=PageRequest()))
    with pytest.raises(PermissionDenied):
        entitlement.get_lesson_package(COACH, 401)
    with pytest.raises(PermissionDenied):
        entitlement.list_lesson_packages(COACH, LessonPackageQuery(paging=PageRequest()))
    with pytest.raises(PermissionDenied):
        entitlement.get_gym_membership(COACH, 10, today)


def test_membership_of_missing_member_not_found(initialized_mysql_database):
    """前台与管理员查不存在的会员编号按记录不存在处理；已有会员没有可用卡仍是无资格。"""
    engine = initialized_mysql_database
    _seed_people(engine, members=(10,))
    entitlement = _entitlement_logic(engine)
    today = _today()

    with pytest.raises(NotFoundError) as missing:
        entitlement.get_gym_membership(FRONT, 999, today)
    assert missing.value.message == "会员不存在"
    with pytest.raises(NotFoundError) as missing_admin:
        entitlement.get_gym_membership(ADMIN1, 999, today)
    assert missing_admin.value.message == "会员不存在"

    no_card = entitlement.get_gym_membership(FRONT, 10, today)
    assert no_card.is_member is False
    assert no_card.eligible_card_ids == ()


def test_concurrent_void_single_writer(initialized_mysql_database, monkeypatch):
    """两个管理员并发作废同一张卡：卡行锁串行化，恰一次写入，两个调用都返回 void 视图；
    另一线程在作废等待会员锁期间插入开放预约，锁定读复核后拒绝作废。

    卡并发部分：两个线程用不同的管理员账号（账号 6、7，不排在同一账号行锁
    上），交错固定为「后到者先建立快照 → 先到者作废并提交 → 后到者进入
    锁定读」：后到者（管理员 7）包装 GymCardRepository.lock，先做一次普通
    一致性读建立本事务的快照，通知先到者并等它提交后才进入锁定读；先到者
    （管理员 6）等快照就绪后再作废。未变异时后到者的锁定读读到已作废，
    按幂等路径直接返回，不再写入，恰一次写入。

    变异点：把 GymCardRepository.lock 的 FOR UPDATE 去掉（改普通一致性读）。
    预期失败断言：后到者沿用快照读到 active 并再写一次；这次写入的值与先到者
    已提交的相同，行不产生新的版本，set_status 紧随写入之后的回读此时也是
    普通一致性读，仍读到快照里的 active，所以后到者返回的视图状态不是 void，
    用例先失败在 assert all(view.status == "void" for view in card_views)，
    不是超时或其他异常。

    预约竞态部分：作废线程（管理员 6）走完普通读课包后在会员行锁上等待；
    另一线程不等服务入口，直接用 SQL 连接插入一条 reserved 预约行并提交，
    再放行作废线程。作废对预约的检查是锁定当前读，读到刚提交的开放预约，
    按拒绝收场。

    变异点：把 BookingRepository.has_open_for_package 的 FOR UPDATE 去掉
    （改普通一致性读）。预期失败断言：作废线程沿用等锁前的快照看不见
    刚提交的预约行，作废成功提交，用例在 pytest.raises(InvalidState) 处
    以 DidNotError（未抛出预期异常）失败，而不是超时或其他异常。
    """
    engine = initialized_mysql_database
    _seed_people(engine, members=(10,))
    _seed_card_products(engine)
    _seed_package_product(engine)
    today = _today()
    _seed_duration_card(
        engine, member_id=10, card_id=101, item_id=201, order_id=301, product_id=1,
        valid_from=today - timedelta(days=1), valid_days=365,
    )
    _seed_package(
        engine, member_id=10, package_id=401, item_id=501, order_id=601,
        total_lessons=10, remaining_lessons=10, reserved_lessons=0,
        valid_from=today - timedelta(days=1), valid_until=today + timedelta(days=180),
    )
    entitlement = _entitlement_logic(engine)

    # —— 第一段：同一张卡的并发作废 ——
    set_status_calls = []
    original_set_status = GymCardRepository.set_status

    def counting_set_status(repository, gym_card_id, status):
        set_status_calls.append(gym_card_id)
        return original_set_status(repository, gym_card_id, status)

    monkeypatch.setattr(GymCardRepository, "set_status", counting_set_status)

    snapshot_ready = Event()
    first_done = Event()
    flags = local()
    original_lock = GymCardRepository.lock

    def locking_after_first_commit(repository, gym_card_id):
        # 后到者（flags.hold 为 True）的快照必须先于先到者的作废提交建立：
        # 先做一次普通一致性读，等先到者提交后放行，最后才进入锁定读。
        if not getattr(flags, "hold", False):
            return original_lock(repository, gym_card_id)
        flags.hold = False  # 只在首次进入时等待，后续调用直接走原方法
        repository.get(gym_card_id)
        snapshot_ready.set()
        if not first_done.wait(timeout=15):
            raise AssertionError("先到的作废没有在 15 秒内提交，固定窗口失败")
        return original_lock(repository, gym_card_id)

    monkeypatch.setattr(GymCardRepository, "lock", locking_after_first_commit)

    def void_as_first():
        # 先到者等后到者的快照建立后再作废；快照在先，变异下后到者的
        # 锁定读才可能沿用旧值。
        if not snapshot_ready.wait(timeout=15):
            raise AssertionError("后到者没有在 15 秒内建立卡快照，固定窗口失败")
        try:
            return entitlement.void_gym_card(ADMIN1, 101)
        finally:
            first_done.set()

    def void_as_second():
        flags.hold = True
        return entitlement.void_gym_card(ADMIN2, 101)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(void_as_first), executor.submit(void_as_second)]
        card_views = [future.result(timeout=30) for future in futures]

    assert all(view.status == "void" for view in card_views)
    assert card_views[0] == card_views[1]
    assert set_status_calls == [101]

    # —— 第二段：作废等待会员锁期间插入开放预约，锁定读复核拒绝 ——
    _seed_private_session(engine, 802)

    member_lock_reached = Event()
    booking_committed = Event()
    original_member_lock = MemberRepository.lock

    def parked_member_lock(repository, member_id):
        member_lock_reached.set()
        if not booking_committed.wait(timeout=15):
            raise AssertionError("等待预约行提交超时")
        return original_member_lock(repository, member_id)

    monkeypatch.setattr(MemberRepository, "lock", parked_member_lock)

    def void_while_booking_inserted():
        return entitlement.void_lesson_package(ADMIN1, 401)

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(void_while_booking_inserted)
        assert member_lock_reached.wait(timeout=15), "等待作废线程到达会员锁超时"
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO bookings (id, member_id, session_id, lesson_package_id, "
                "status, booked_at) VALUES (703, 10, 802, 401, 'reserved', NOW(6))"
            ))
        booking_committed.set()
        with pytest.raises(InvalidState) as rejected:
            future.result(timeout=30)
    assert rejected.value.message == "课包存在未结束的预约，不能作废"

    with engine.connect() as connection:
        package_status = connection.execute(text(
            "SELECT status FROM lesson_packages WHERE id = 401"
        )).scalar_one()
    assert package_status == "active"
