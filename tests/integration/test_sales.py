"""销售事务的 MySQL 集成用例：CARD-02、CARD-08、PKG-04 与 SALE-01 的服务部分。

在真实 MySQL 上验证：一笔销售的订单、项目、付款、卡或课包同事务写入；
期限卡接续日期；同请求编号的顺序重放与并发提交；赠卡同事务与日期接续；
失败回滚；按请求编号核实的回放、可见性与类型冲突；订单详情与列表范围。

本机没有 MySQL，推送前经 labs 推送测试通道在服务器上执行；
编写阶段只以 pytest --collect-only 核对用例可收集。

并发用例四条，均照 tests/integration/test_member_idempotency.py 的既有模式：
两个线程用不同的前台账号；竞态窗口用带超时的同步原语固定（预查未命中后的
Barrier，需要确定后续交错处再叠加 Event 或对称 Barrier），同步原语超时抛
BrokenBarrierError 后转成 AssertionError 并写明等待的是哪一步。
每条用例的变异点与预期失败断言写在 docstring。
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from threading import Barrier, BrokenBarrierError, Event, local
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.config import LogConfig
from src.db.connection import transaction
from src.db.operation_repo import OperationRepository
from src.db.payment_repo import PaymentRepository
from src.errors import (
    ConflictError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
    StorageError,
)
from src.logic.sales_logic import SalesLogic
from src.models.contracts import (
    Actor,
    GymCardSaleInput,
    LessonPackageSaleInput,
    PageRequest,
    SaleOrderQuery,
)
from src.services.auth_service import AuthService
from src.services.sales_service import SalesService


REQUEST_ID = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"
OTHER_REQUEST_ID = "37c9f611-4d1a-4d18-8cd0-6b0e73e90d31"
ACTOR1 = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ACTOR2 = Actor(account_id=2, role="receptionist", member_id=None, coach_id=None)
ZONE = "Asia/Shanghai"


def _today() -> date:
    """门店当天：与被测服务同一时区，从当前时刻取得。"""
    return datetime.now(timezone.utc).astimezone(ZoneInfo(ZONE)).date()


def _logic(engine) -> SalesLogic:
    service = SalesService(AuthService(log_config=LogConfig()), timezone_name=ZONE)
    return SalesLogic(lambda: Session(engine), service)


def _seed_base(engine, *, members=(7, 8)) -> None:
    """两个前台账号、会员与三类卡产品：365 天立即生效、10 次次卡、30 天接续。

    各列对照 sql/001_initial_schema.sql：accounts(id, username, password_hash,
    role)、members(id, name, phone, status)、gym_card_products(id, kind, name,
    price)、duration_gym_card_products(product_id, kind, valid_days,
    start_policy)、visit_gym_card_products(product_id, kind, total_entries)。
    """
    member_rows = ", ".join(
        f"({member_id}, 'Sale member {member_id}', NULL, 'active')" for member_id in members
    )
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id, username, password_hash, role) VALUES "
            "(1, 'sale_front1', 'unused', 'receptionist'), "
            "(2, 'sale_front2', 'unused', 'receptionist')"
        ))
        connection.execute(text(
            f"INSERT INTO members (id, name, phone, status) VALUES {member_rows}"
        ))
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


def _seed_lesson_product(engine, product_id=4, *, name="PT pack") -> None:
    """课包产品：10 课时、180 天有效期。（id, name, price, lesson_credits, valid_days）"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO lesson_package_products (id, name, price, lesson_credits, valid_days) "
            "VALUES (:id, :name, 3000.00, 10, 180)"
        ), {"id": product_id, "name": name})


def _seed_gift_rule(engine, *, trigger_product_id, reward_product_id,
                    reward_quantity, activation_policy) -> None:
    """启用中的赠卡规则（不含生成列 active_trigger_product_id）。"""
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO lesson_package_gift_rules "
            "(trigger_product_id, reward_gym_card_product_id, reward_quantity, "
            "activation_policy, version, is_active) "
            "VALUES (:trigger, :reward, :quantity, :policy, 1, TRUE)"
        ), {
            "trigger": trigger_product_id, "reward": reward_product_id,
            "quantity": reward_quantity, "policy": activation_policy,
        })


def _seed_existing_duration_card(engine, *, member_id, product_id, valid_from, valid_days) -> None:
    """一张已购期限卡：完整购买来源链路（订单、项目、卡项目、卡根、期限子行）。

    列对照 sale_orders(id, member_id, kind, total_amount, sold_at, operator_id)、
    sale_items(id, sale_order_id, member_id, kind, product_name, quantity,
    unit_price, line_amount)、gym_card_sale_items(sale_item_id, member_id, kind,
    gym_card_product_id)、gym_cards(id, member_id, product_id, kind,
    purchase_sale_item_id, name)、duration_gym_cards(gym_card_id, member_id,
    kind, valid_days, start_policy, valid_from, valid_until)；CHECK 要求
    DATEDIFF(valid_until, valid_from) = valid_days。
    """
    valid_until = valid_from + timedelta(days=valid_days)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO sale_orders (id, member_id, kind, total_amount, sold_at, operator_id) "
            "VALUES (400, :member_id, 'gym_card', 699.00, '2026-01-01 09:00:00', 1)"
        ), {"member_id": member_id})
        connection.execute(text(
            "INSERT INTO sale_items (id, sale_order_id, member_id, kind, product_name, "
            "quantity, unit_price, line_amount) "
            "VALUES (401, 400, :member_id, 'gym_card', 'Season card', 1, 699.00, 699.00)"
        ), {"member_id": member_id})
        connection.execute(text(
            "INSERT INTO gym_card_sale_items (sale_item_id, member_id, kind, gym_card_product_id) "
            "VALUES (401, :member_id, 'gym_card', :product_id)"
        ), {"member_id": member_id, "product_id": product_id})
        connection.execute(text(
            "INSERT INTO gym_cards (id, member_id, product_id, kind, purchase_sale_item_id, name) "
            "VALUES (402, :member_id, :product_id, 'duration', 401, 'Season card')"
        ), {"member_id": member_id, "product_id": product_id})
        connection.execute(text(
            "INSERT INTO duration_gym_cards (gym_card_id, member_id, kind, valid_days, "
            "start_policy, valid_from, valid_until) "
            "VALUES (402, :member_id, 'duration', :valid_days, 'append', :valid_from, :valid_until)"
        ), {
            "member_id": member_id, "valid_days": valid_days,
            "valid_from": valid_from.isoformat(), "valid_until": valid_until.isoformat(),
        })


def _counts(engine, table) -> int:
    with engine.connect() as connection:
        return connection.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()


def _synchronize_on_first_miss(barrier):
    """预查未命中后同步一次的 monkeypatch 目标工厂（照 member 幂等用例）。

    两个线程都先错过预查，再在 Barrier 上会合，保证唯一键竞态同时发生。
    """
    thread_state = local()
    original_get = OperationRepository.get_by_request

    def synchronize_first_miss(repository, request_id):
        record = original_get(repository, request_id)
        if record is None and not getattr(thread_state, "synchronized", False):
            thread_state.synchronized = True
            try:
                barrier.wait(timeout=15)
            except BrokenBarrierError:
                raise AssertionError("等待另一线程完成预查未命中超时") from None
        return record

    return synchronize_first_miss


def test_sell_gym_card_creates_single_order_item_payment_and_card(initialized_mysql_database):
    """一笔售卡恰好写一行订单、一行项目、一行付款、一行卡与一条操作记录。"""
    engine = initialized_mysql_database
    _seed_base(engine)
    logic = _logic(engine)

    result = logic.sell_gym_card(
        ACTOR1, GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"), REQUEST_ID,
    )

    # 营业日期取这笔销售的售出时间：服务在取得全部业务锁之后才生成时间戳。
    sold_date = result.order.sold_at.astimezone(ZoneInfo(ZONE)).date()
    assert result.order.kind == "gym_card"
    assert result.order.total_amount == 1999.00
    assert result.item.product_name == "Year card"
    assert result.payment.method == "cash"
    assert result.payment.member_name == "Sale member 7"
    assert result.payment.operator_name == "sale_front1"
    assert result.card.kind == "duration"
    assert result.card.valid_from == sold_date
    assert result.card.valid_until == sold_date + timedelta(days=365)

    with engine.connect() as connection:
        order = connection.execute(text(
            "SELECT id, member_id, kind, total_amount, operator_id FROM sale_orders"
        )).one()
        item = connection.execute(text(
            "SELECT kind, product_name, quantity, unit_price, line_amount FROM sale_items"
        )).one()
        card_item = connection.execute(text(
            "SELECT gym_card_product_id FROM gym_card_sale_items"
        )).one()
        payment = connection.execute(text(
            "SELECT amount, method, operator_id FROM payments"
        )).one()
        card = connection.execute(text(
            "SELECT kind, purchase_sale_item_id, gift_grant_id, name FROM gym_cards"
        )).one()
        duration = connection.execute(text(
            "SELECT valid_days, start_policy, valid_from, valid_until FROM duration_gym_cards"
        )).one()
        operation = connection.execute(text(
            "SELECT operation, actor_id, result_id FROM operation_records"
        )).one()

    assert order.member_id == 7 and order.kind == "gym_card"
    assert float(order.total_amount) == 1999.00 and order.operator_id == 1
    assert item.kind == "gym_card" and item.product_name == "Year card"
    assert item.quantity == 1 and float(item.unit_price) == 1999.00
    assert float(item.line_amount) == 1999.00
    assert card_item.gym_card_product_id == 1
    assert float(payment.amount) == 1999.00 and payment.method == "cash"
    assert card.kind == "duration" and card.gift_grant_id is None
    assert card.purchase_sale_item_id is not None
    assert item.product_name == card.name
    assert duration.valid_days == 365 and duration.start_policy == "immediate"
    assert duration.valid_from == sold_date
    assert duration.valid_until == sold_date + timedelta(days=365)
    assert operation.operation == "sell_gym_card" and operation.actor_id == 1
    assert operation.result_id == order.id


def test_immediate_and_append_examples(initialized_mysql_database):
    """立即生效从门店当天开始；接续排在该会员现有期限卡之后，互不重叠。"""
    engine = initialized_mysql_database
    _seed_base(engine)
    # 种子卡的日期按采样当天推算；销售的营业日期另取各笔销售的售出时间。
    sampled_date = _today()
    # 会员 8 已有一张 30 天接续卡，采样当天起 10 天后到期；再买一张接续卡应从到期日接着排。
    _seed_existing_duration_card(
        engine, member_id=8, product_id=3,
        valid_from=sampled_date - timedelta(days=20), valid_days=30,
    )
    logic = _logic(engine)

    immediate = logic.sell_gym_card(
        ACTOR1, GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"), REQUEST_ID,
    )
    append = logic.sell_gym_card(
        ACTOR1, GymCardSaleInput(member_id=8, gym_card_product_id=3, method="cash"), OTHER_REQUEST_ID,
    )

    # 立即生效卡从这笔销售的营业日期开始：日期取售出时间，服务在取锁之后才生成它。
    immediate_date = immediate.order.sold_at.astimezone(ZoneInfo(ZONE)).date()
    assert immediate.card.valid_from == immediate_date
    assert immediate.card.valid_until == immediate_date + timedelta(days=365)
    existing_end = sampled_date + timedelta(days=10)
    # 接续销售仍以更晚的种子到期日为期望开始日，即使销售的营业日期已跨过门店零点。
    assert append.card.valid_from == existing_end
    assert append.card.valid_until == existing_end + timedelta(days=30)
    # 接续卡与已有卡的日期正好衔接，不重叠、不留空隙。
    with engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT valid_from, valid_until FROM duration_gym_cards d "
            "JOIN gym_cards c ON c.id = d.gym_card_id "
            "WHERE c.member_id = 8 ORDER BY valid_from"
        )).all()
    assert [row.valid_from for row in rows] == [sampled_date - timedelta(days=20), existing_end]
    assert rows[0].valid_until == rows[1].valid_from


def test_gym_card_sale_reads_member_committed_after_snapshot(initialized_mysql_database):
    """会员行在销售事务读快照之后提交：售卡照常返回，收款视图带该会员姓名。

    交错固定为两会话顺序执行：甲会话先做一次普通读建立读快照，乙会话随后
    插入一个在档会员并提交，甲会话在同一个事务里把自己的会话传给销售服务、
    给这个新会员售卡。锁定读看得到快照之后提交的会员行，销售正常进行；
    收款回读只读 payments 单表、会员姓名由调用方传入。旧实现（插入后联表
    会员回读）在这条交错下于回读处抛 StorageError("保存后未能读取收款记录")，
    整笔销售回滚。
    """
    engine = initialized_mysql_database
    _seed_base(engine)
    service = SalesService(AuthService(log_config=LogConfig()), timezone_name=ZONE)

    with Session(engine) as seller:
        with transaction(seller):
            seller.execute(text("SELECT COUNT(*) FROM members"))
            with engine.begin() as connection:
                connection.execute(text(
                    "INSERT INTO members (id, name, phone, status) VALUES "
                    "(70, 'Late commit member', NULL, 'active')"
                ))
            result = service.sell_gym_card(
                seller, ACTOR1,
                GymCardSaleInput(member_id=70, gym_card_product_id=1, method="cash"),
                REQUEST_ID,
            )

    assert result.payment.member_name == "Late commit member"
    with Session(engine) as reader:
        recorded = PaymentRepository(reader).get_by_order(result.order.id)
    assert recorded == result.payment


def test_lesson_package_sale_reads_member_committed_after_snapshot(initialized_mysql_database):
    """同一条交错下的售课包：收款回读同样不依赖联表会员，整笔销售提交。

    与售卡用例相同的两会话交错（甲会话先建立读快照，乙会话之后提交新会员，
    甲会话在同一事务里售课包）；旧实现在这条交错下同样在回读处抛
    StorageError("保存后未能读取收款记录")，整笔销售回滚。
    """
    engine = initialized_mysql_database
    _seed_base(engine)
    _seed_lesson_product(engine, 4)
    service = SalesService(AuthService(log_config=LogConfig()), timezone_name=ZONE)

    with Session(engine) as seller:
        with transaction(seller):
            seller.execute(text("SELECT COUNT(*) FROM members"))
            with engine.begin() as connection:
                connection.execute(text(
                    "INSERT INTO members (id, name, phone, status) VALUES "
                    "(71, 'Late commit buyer', NULL, 'active')"
                ))
            result = service.sell_lesson_package(
                seller, ACTOR1,
                LessonPackageSaleInput(member_id=71, lesson_package_product_id=4, method="card"),
                REQUEST_ID,
            )

    assert result.payment.member_name == "Late commit buyer"
    with Session(engine) as reader:
        recorded = PaymentRepository(reader).get_by_order(result.order.id)
    assert recorded == result.payment


def test_same_request_id_replay_does_not_double_charge(initialized_mysql_database):
    """顺序重试同一请求编号：返回原结果，各表不追加行，只扣一次款。"""
    engine = initialized_mysql_database
    _seed_base(engine)
    logic = _logic(engine)
    data = GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash")

    first = logic.sell_gym_card(ACTOR1, data, REQUEST_ID)
    second = logic.sell_gym_card(ACTOR1, data, REQUEST_ID)

    assert second == first
    assert second.order.id == first.order.id
    assert _counts(engine, "sale_orders") == 1
    assert _counts(engine, "sale_items") == 1
    assert _counts(engine, "payments") == 1
    assert _counts(engine, "gym_cards") == 1
    assert _counts(engine, "operation_records") == 1


def test_concurrent_same_request_id_single_commit(initialized_mysql_database, monkeypatch):
    """并发同编号：败者的锁定复核阻塞到胜者提交，读到胜者记录回放冲突。

    两个前台账号（不同操作者、不同会员）竞用同一请求编号。新库的
    operation_records 几乎为空，两条事务的锁定复核落在同一个索引间隙上，
    任凭同时插入会以死锁收场，结局不确定；这里用固定窗口把交错钉死：
    预查未命中后 Barrier 会合，胜者线程（账号 1）直接通过锁定复核写入，
    操作记录插入返回后置位 Event；败者线程（账号 2）在进入锁定复核前
    等待该 Event，其 FOR UPDATE 阻塞在胜者未提交的行上，胜者提交后读到
    胜者记录，操作者与内容摘要都与自己的请求不同，按冲突回放 ConflictError。

    变异点：去掉 SalesService._replay_gym_card 的整个冲突判断（操作者、
    内容摘要与操作名三条件的那个 if）。预期失败断言：败者拿等锁前的
    一致性读快照去 get_detail，看不到胜者刚提交的订单，败者的
    StorageError("原请求对应的销售订单不完整，无法回放结果") 从收结果处
    （future.result()）直接抛出——sell 闭包只捕获 ConflictError，用例
    以该异常收场，而不是超时或其他异常。
    """
    engine = initialized_mysql_database
    _seed_base(engine)
    logic = _logic(engine)
    barrier = Barrier(2, timeout=15)
    monkeypatch.setattr(
        OperationRepository, "get_by_request", _synchronize_on_first_miss(barrier),
    )

    operation_committed = Event()
    original_for_update = OperationRepository.get_by_request_for_update
    original_create = OperationRepository.create
    thread_state = local()

    def lock_after_winner_write(repository, request_id):
        if getattr(thread_state, "is_loser", False):
            if not operation_committed.wait(timeout=15):
                raise AssertionError("等待胜者线程写入操作记录超时")
        return original_for_update(repository, request_id)

    def create_then_release(repository, **kwargs):
        record = original_create(repository, **kwargs)
        operation_committed.set()
        return record

    monkeypatch.setattr(
        OperationRepository, "get_by_request_for_update", lock_after_winner_write,
    )
    monkeypatch.setattr(OperationRepository, "create", create_then_release)

    def sell(index):
        actor, member_id, product_id = (
            (ACTOR1, 7, 1) if index == 0 else (ACTOR2, 8, 2)
        )
        thread_state.is_loser = index == 1
        data = GymCardSaleInput(member_id=member_id, gym_card_product_id=product_id, method="cash")
        try:
            return logic.sell_gym_card(actor, data, REQUEST_ID)
        except ConflictError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(sell, index) for index in range(2)]
        results = [future.result(timeout=30) for future in futures]

    # 败者的锁定复核等到胜者提交后才执行，读到胜者记录并按冲突回放（操作者与内容都不同）。
    winners = [result for result in results if not isinstance(result, ConflictError)]
    losers = [result for result in results if isinstance(result, ConflictError)]
    assert len(winners) == 1 and len(losers) == 1
    assert losers[0].message == "该请求编号已用于其他内容，请使用新的请求编号"
    with engine.connect() as connection:
        order_rows = connection.execute(text(
            "SELECT member_id FROM sale_orders"
        )).all()
        payment_count, operation_count = connection.execute(text(
            "SELECT (SELECT COUNT(*) FROM payments), "
            "(SELECT COUNT(*) FROM operation_records WHERE request_id = :request_id)"
        ), {"request_id": REQUEST_ID}).one()
        card_members = connection.execute(text(
            "SELECT member_id FROM gym_cards"
        )).all()
    assert len(order_rows) == 1 and order_rows[0].member_id == winners[0].order.member_id
    assert payment_count == 1
    assert operation_count == 1
    assert [row.member_id for row in card_members] == [winners[0].order.member_id]


def test_append_sales_dates_do_not_overlap_under_concurrency(initialized_mysql_database, monkeypatch):
    """并发接续销售同一会员：members 行锁串行化，后到者锁内读到最新到期日接续。

    变异点：把 GymCardRepository.latest_term_end_locked 的 FOR UPDATE 去掉，
    改成普通一致性读。预期失败断言：后到线程沿用等锁前的一致性读快照读不到
    先到线程刚提交的卡，接续日期重叠，「第二张的生效日等于第一张的到期日」
    断言必然失败，而不是超时或其他异常。
    """
    engine = initialized_mysql_database
    _seed_base(engine, members=(7,))
    logic = _logic(engine)
    barrier = Barrier(2, timeout=15)
    monkeypatch.setattr(
        OperationRepository, "get_by_request", _synchronize_on_first_miss(barrier),
    )

    def sell(index):
        actor = ACTOR1 if index == 0 else ACTOR2
        request_id = REQUEST_ID if index == 0 else OTHER_REQUEST_ID
        return logic.sell_gym_card(
            actor, GymCardSaleInput(member_id=7, gym_card_product_id=3, method="cash"),
            request_id,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(sell, index) for index in range(2)]
        results = [future.result(timeout=30) for future in futures]

    assert all(not isinstance(result, Exception) for result in results)
    # 先售出的一张从它自己售出时刻的营业日期开始；两张卡按开始日区分先后。
    first = min(results, key=lambda view: view.card.valid_from)
    first_date = first.order.sold_at.astimezone(ZoneInfo(ZONE)).date()
    with engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT valid_from, valid_until FROM duration_gym_cards d "
            "JOIN gym_cards c ON c.id = d.gym_card_id WHERE c.member_id = 7 "
            "ORDER BY valid_from"
        )).all()
    assert len(rows) == 2
    assert rows[0].valid_from == first_date
    assert rows[0].valid_until == first_date + timedelta(days=30)
    assert rows[1].valid_from == rows[0].valid_until
    assert rows[1].valid_until == rows[0].valid_until + timedelta(days=30)
    assert _counts(engine, "payments") == 2


def _hold_lock_review_gap(monkeypatch):
    """两个事务都在锁定复核返回后到 Barrier 会合（照器械并发报修用例）。

    新库的 operation_records 几乎为空，两个编号的锁定复核（FOR UPDATE
    未命中）落在同一个唯一索引间隙上；两个事务都取得间隙锁后再各自插入
    操作记录，插入意向锁与对方的间隙锁互成死锁环，MySQL 以 1213 回滚其一。
    threading.local 的 done 标记让死锁牺牲者重试（新事务再进锁定复核）时
    不再等屏障。
    """
    holding_gap = Barrier(2)
    waited = local()
    original_for_update = OperationRepository.get_by_request_for_update

    def for_update_then_hold(repository, request_id):
        record = original_for_update(repository, request_id)
        if not getattr(waited, "done", False):
            waited.done = True
            try:
                holding_gap.wait(timeout=15)
            except BrokenBarrierError:
                raise AssertionError("等待另一事务到齐锁定复核屏障超时") from None
        return record

    monkeypatch.setattr(
        OperationRepository, "get_by_request_for_update", for_update_then_hold,
    )


def test_concurrent_different_request_deadlock_retries_and_both_commit(
    initialized_mysql_database, monkeypatch,
):
    """不同请求编号的并发售卡都提交：间隙锁互等由 1213 重试兜底。

    变异点：去掉 _sell_gym_card_once 的 1213 重试。预期失败断言：被回滚
    一方的 StorageError("保存销售订单失败") 从收结果处（future.result()）
    直接抛出，用例以该异常收场，而不是超时或其他异常。
    """
    engine = initialized_mysql_database
    _seed_base(engine)
    logic = _logic(engine)
    _hold_lock_review_gap(monkeypatch)

    # 1213 重试在 _once 内部的循环里完成，重试不会多调一次 _once；
    # 计数放在服务层：每次尝试（含被回滚一方的新事务重试）各调一次。
    attempts = []
    original_sell = SalesService.sell_gym_card

    def counting_sell(self, session, actor, data, request_id):
        attempts.append(request_id)
        return original_sell(self, session, actor, data, request_id)

    monkeypatch.setattr(SalesService, "sell_gym_card", counting_sell)

    def sell(actor, member_id, product_id, request_id):
        return logic.sell_gym_card(
            actor,
            GymCardSaleInput(member_id=member_id, gym_card_product_id=product_id, method="cash"),
            request_id,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(sell, ACTOR1, 7, 1, REQUEST_ID)
        second = executor.submit(sell, ACTOR2, 8, 2, OTHER_REQUEST_ID)
        # 两个任务都提交后再收结果：先收会阻塞到对方到齐 Barrier 之前。
        results = [first.result(timeout=30), second.result(timeout=30)]

    # 牺牲者经重试成功：两个结果都是视图，共尝试 3 次（胜者 1 + 牺牲者 2），
    # 被回滚一方用同一编号重试，两个编号的出现次数是 [1, 2]。
    for result in results:
        assert result.order.kind == "gym_card"
    assert len(attempts) == 3
    assert sorted(attempts.count(rid) for rid in (REQUEST_ID, OTHER_REQUEST_ID)) == [1, 2]
    with engine.connect() as connection:
        order_count, payment_count, card_count = connection.execute(text(
            "SELECT (SELECT COUNT(*) FROM sale_orders), "
            "(SELECT COUNT(*) FROM payments), "
            "(SELECT COUNT(*) FROM gym_cards)"
        )).one()
        request_ids = connection.execute(text(
            "SELECT request_id FROM operation_records"
        )).scalars().all()
    assert order_count == 2
    assert payment_count == 2
    assert card_count == 2
    assert set(request_ids) == {REQUEST_ID, OTHER_REQUEST_ID}


def test_concurrent_lesson_package_deadlock_retries_and_both_commit(
    initialized_mysql_database, monkeypatch,
):
    """不同请求编号的并发售课包都提交：间隙锁互等由 1213 重试兜底。

    变异点：去掉 _sell_lesson_package_once 的 1213 重试。预期失败断言：
    被回滚一方的 StorageError("保存销售订单失败") 从收结果处
    （future.result()）直接抛出，用例以该异常收场，而不是超时或其他异常。
    """
    engine = initialized_mysql_database
    _seed_base(engine)
    _seed_lesson_product(engine, 4)
    _seed_lesson_product(engine, 5)
    logic = _logic(engine)
    _hold_lock_review_gap(monkeypatch)

    # 计数放在服务层：每次尝试（含被回滚一方的新事务重试）各调一次。
    attempts = []
    original_sell = SalesService.sell_lesson_package

    def counting_sell(self, session, actor, data, request_id):
        attempts.append(request_id)
        return original_sell(self, session, actor, data, request_id)

    monkeypatch.setattr(SalesService, "sell_lesson_package", counting_sell)

    def sell(actor, member_id, product_id, request_id):
        return logic.sell_lesson_package(
            actor,
            LessonPackageSaleInput(member_id=member_id, lesson_package_product_id=product_id, method="cash"),
            request_id,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(sell, ACTOR1, 7, 4, REQUEST_ID)
        second = executor.submit(sell, ACTOR2, 8, 5, OTHER_REQUEST_ID)
        results = [first.result(timeout=30), second.result(timeout=30)]

    for result in results:
        assert result.order.kind == "lesson_package"
    assert len(attempts) == 3
    assert sorted(attempts.count(rid) for rid in (REQUEST_ID, OTHER_REQUEST_ID)) == [1, 2]
    with engine.connect() as connection:
        order_count, payment_count, package_count = connection.execute(text(
            "SELECT (SELECT COUNT(*) FROM sale_orders), "
            "(SELECT COUNT(*) FROM payments), "
            "(SELECT COUNT(*) FROM lesson_packages)"
        )).one()
        request_ids = connection.execute(text(
            "SELECT request_id FROM operation_records"
        )).scalars().all()
    assert order_count == 2
    assert payment_count == 2
    assert package_count == 2
    assert set(request_ids) == {REQUEST_ID, OTHER_REQUEST_ID}


def test_failed_sale_rolls_back_everything(initialized_mysql_database, monkeypatch):
    """收款阶段失败：订单、项目、卡项目、卡、付款与操作记录全部回滚。"""
    engine = initialized_mysql_database
    _seed_base(engine)
    logic = _logic(engine)

    def broken_create(self, *args, **kwargs):
        raise SQLAlchemyError("收款写入失败")

    monkeypatch.setattr(PaymentRepository, "create", broken_create)

    with pytest.raises(StorageError):
        logic.sell_gym_card(
            ACTOR1, GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"), REQUEST_ID,
        )

    for table in (
        "sale_orders", "sale_items", "gym_card_sale_items", "payments",
        "gym_cards", "duration_gym_cards", "operation_records",
    ):
        assert _counts(engine, table) == 0


def test_archived_member_rejected(initialized_mysql_database):
    """归档会员拒绝新销售，不写任何行。"""
    engine = initialized_mysql_database
    _seed_base(engine)
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE members SET status = 'archived', archived_at = '2026-12-01 08:00:00' "
            "WHERE id = 8"
        ))
    logic = _logic(engine)

    with pytest.raises(InvalidState) as caught:
        logic.sell_gym_card(
            ACTOR1, GymCardSaleInput(member_id=8, gym_card_product_id=1, method="cash"), REQUEST_ID,
        )
    assert "已归档" in caught.value.message
    assert caught.value.message == "会员档案已归档，不能办理新销售"

    assert _counts(engine, "sale_orders") == 0
    assert _counts(engine, "payments") == 0
    assert _counts(engine, "gym_cards") == 0
    assert _counts(engine, "operation_records") == 0


def test_sale_disabled_product_rejected(initialized_mysql_database):
    """停售产品拒绝销售。is_sale_enabled 列对照 gym_card_products 建表行。"""
    engine = initialized_mysql_database
    _seed_base(engine)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO gym_card_products (id, kind, name, price, is_sale_enabled) "
            "VALUES (9, 'visit', 'Old entry card', 300.00, FALSE)"
        ))
        connection.execute(text(
            "INSERT INTO visit_gym_card_products (product_id, kind, total_entries) "
            "VALUES (9, 'visit', 5)"
        ))
    logic = _logic(engine)

    with pytest.raises(InvalidState) as caught:
        logic.sell_gym_card(
            ACTOR1, GymCardSaleInput(member_id=7, gym_card_product_id=9, method="cash"), REQUEST_ID,
        )
    assert caught.value.message == "产品已停售"
    assert _counts(engine, "sale_orders") == 0
    assert _counts(engine, "operation_records") == 0


def test_gift_grants_and_cards_same_transaction(initialized_mysql_database):
    """有启用规则：订单、付款、课包、两条赠送记录与两张赠卡同事务；无规则：无赠送行。

    赠卡不产生第二笔付款；赠送记录快照列对照 gift_grants 建表行。
    """
    engine = initialized_mysql_database
    _seed_base(engine)
    _seed_lesson_product(engine, 4, name="PT pack with gift")
    _seed_gift_rule(
        engine, trigger_product_id=4, reward_product_id=1,
        reward_quantity=2, activation_policy="append",
    )
    _seed_lesson_product(engine, 5, name="PT pack plain")
    logic = _logic(engine)

    with_gift = logic.sell_lesson_package(
        ACTOR1, LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
        REQUEST_ID,
    )

    # 首张赠卡从这笔销售的营业日期开始：日期取售出时间，而不是提交前的采样值。
    sold_date = with_gift.order.sold_at.astimezone(ZoneInfo(ZONE)).date()
    assert len(with_gift.gift_grants) == 2
    assert len(with_gift.gifted_cards) == 2
    assert _counts(engine, "payments") == 1  # 赠卡没有第二笔付款
    assert with_gift.payment.member_name == "Sale member 7"
    assert with_gift.payment.operator_name == "sale_front1"
    assert _counts(engine, "gift_grants") == 2
    assert _counts(engine, "lesson_packages") == 1
    with engine.connect() as connection:
        grants = connection.execute(text(
            "SELECT trigger_product_id, gift_rule_id, gift_rule_version, activation_policy, "
            "reward_product_name, reward_valid_days, sequence, member_id, trigger_sale_item_id "
            "FROM gift_grants ORDER BY sequence"
        )).all()
    rule_id = grants[0].gift_rule_id
    assert [grant.sequence for grant in grants] == [1, 2]
    assert all(grant.member_id == 7 for grant in grants)
    assert all(grant.trigger_product_id == 4 for grant in grants)
    assert all(grant.gift_rule_version == 1 for grant in grants)
    assert all(grant.activation_policy == "append" for grant in grants)
    assert all(grant.reward_product_name == "Year card" for grant in grants)
    assert all(grant.reward_valid_days == 365 for grant in grants)
    assert grants[0].trigger_sale_item_id == grants[1].trigger_sale_item_id
    assert with_gift.gifted_cards[0].valid_from == sold_date
    assert with_gift.gifted_cards[0].valid_until == sold_date + timedelta(days=365)
    assert with_gift.gifted_cards[1].valid_from == with_gift.gifted_cards[0].valid_until
    assert with_gift.gifted_cards[1].valid_until == (
        with_gift.gifted_cards[0].valid_until + timedelta(days=365)
    )
    assert all(card.origin.gift_grant_id is not None for card in with_gift.gifted_cards)

    without_gift = logic.sell_lesson_package(
        ACTOR1, LessonPackageSaleInput(member_id=8, lesson_package_product_id=5, method="card"),
        OTHER_REQUEST_ID,
    )

    assert without_gift.gift_grants == ()
    assert without_gift.gifted_cards == ()
    assert _counts(engine, "payments") == 2
    assert _counts(engine, "gift_grants") == 2  # 仍是第一次销售的赠送行
    assert _counts(engine, "lesson_packages") == 2
    assert _counts(engine, "gym_cards") == 2  # 仍是第一次销售的两张赠卡


def test_gifted_card_dates_sequence(initialized_mysql_database):
    """append 规则一次赠三张：逐张接续，序号与日期链对应，快照一致。"""
    engine = initialized_mysql_database
    _seed_base(engine)
    _seed_lesson_product(engine, 4)
    _seed_gift_rule(
        engine, trigger_product_id=4, reward_product_id=3,
        reward_quantity=3, activation_policy="append",
    )
    logic = _logic(engine)

    result = logic.sell_lesson_package(
        ACTOR1, LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="cash"),
        REQUEST_ID,
    )

    # 首张赠卡从这笔销售的营业日期开始：日期取售出时间，而不是提交前的采样值。
    sold_date = result.order.sold_at.astimezone(ZoneInfo(ZONE)).date()
    assert len(result.gifted_cards) == 3
    starts = [card.valid_from for card in result.gifted_cards]
    ends = [card.valid_until for card in result.gifted_cards]
    assert starts == [sold_date, sold_date + timedelta(days=30), sold_date + timedelta(days=60)]
    assert ends == [sold_date + timedelta(days=30), sold_date + timedelta(days=60), sold_date + timedelta(days=90)]
    assert [grant.sequence for grant in result.gift_grants] == [1, 2, 3]
    assert [card.origin.gift_grant_id for card in result.gifted_cards] == [
        grant.id for grant in result.gift_grants
    ]
    with engine.connect() as connection:
        policies = connection.execute(text(
            "SELECT d.start_policy FROM duration_gym_cards d "
            "JOIN gym_cards c ON c.id = d.gym_card_id WHERE c.gift_grant_id IS NOT NULL"
        )).scalars().all()
    assert policies == ["append", "append", "append"]


def test_gift_rule_reward_not_gift_enabled_rejected(initialized_mysql_database):
    """锁内复核奖励产品可赠：停赠产品的启用规则拒绝销售并整体回滚。

    is_gift_enabled 列对照 duration_gym_card_products 建表行；规则行直接
    SQL 插入以构造「规则仍引用停赠产品」的现场。
    """
    engine = initialized_mysql_database
    _seed_base(engine)
    _seed_lesson_product(engine, 4)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO gym_card_products (id, kind, name, price) VALUES "
            "(6, 'duration', 'Gift30 disabled', 100.00)"
        ))
        connection.execute(text(
            "INSERT INTO duration_gym_card_products (product_id, kind, valid_days, "
            "start_policy, is_gift_enabled) VALUES (6, 'duration', 30, 'append', FALSE)"
        ))
    _seed_gift_rule(
        engine, trigger_product_id=4, reward_product_id=6,
        reward_quantity=1, activation_policy="immediate",
    )
    logic = _logic(engine)

    with pytest.raises(InvalidState) as caught:
        logic.sell_lesson_package(
            ACTOR1, LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="cash"),
            REQUEST_ID,
        )
    assert caught.value.message == "启用的赠卡规则引用了不允许赠送的健身房卡产品"

    for table in (
        "sale_orders", "sale_items", "lesson_package_sale_items", "payments",
        "lesson_packages", "gift_grants", "gym_cards", "operation_records",
    ):
        assert _counts(engine, table) == 0


def test_get_sale_by_request_replays_committed_result(initialized_mysql_database):
    """核实入口回放已提交结果；非创建者与未知编号统一按查无结果处理。"""
    engine = initialized_mysql_database
    _seed_base(engine)
    _seed_lesson_product(engine, 4)
    logic = _logic(engine)

    card_result = logic.sell_gym_card(
        ACTOR1, GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"), REQUEST_ID,
    )
    package_result = logic.sell_lesson_package(
        ACTOR1, LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
        OTHER_REQUEST_ID,
    )

    assert logic.get_gym_card_sale_by_request(ACTOR1, REQUEST_ID) == card_result
    assert logic.get_lesson_package_sale_by_request(ACTOR1, OTHER_REQUEST_ID) == package_result
    assert package_result.gift_grants == ()

    with pytest.raises(NotFoundError):
        logic.get_gym_card_sale_by_request(ACTOR2, REQUEST_ID)
    with pytest.raises(NotFoundError):
        logic.get_lesson_package_sale_by_request(
            ACTOR2, "5d4c02f8-90ab-4c1e-9b6f-2f7c8d3a10e4",
        )


def test_get_sale_by_request_conflict_on_operation_mismatch(initialized_mysql_database):
    """编号被其他操作占用：核实抛冲突，不泄露占用内容。

    operation_records 各列对照建表行；payload_hash 须匹配 64 位十六进制
    的 CHECK 约束，这里用全 0。
    """
    engine = initialized_mysql_database
    _seed_base(engine)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO operation_records (request_id, actor_id, operation, payload_hash, result_id) "
            "VALUES (:request_id, 1, 'create_member', :payload_hash, 7)"
        ), {
            "request_id": REQUEST_ID,
            "payload_hash": "0" * 64,
        })
    logic = _logic(engine)

    with pytest.raises(ConflictError) as caught:
        logic.get_gym_card_sale_by_request(ACTOR1, REQUEST_ID)
    assert caught.value.message == "该请求编号对应其他操作"
    with pytest.raises(ConflictError):
        logic.get_lesson_package_sale_by_request(ACTOR1, REQUEST_ID)


def test_sale_order_detail_and_list(initialized_mysql_database):
    """详情一次装齐订单、项目、付款、卡与课包；列表稳定倒序且会员只看本人。

    会员与教练账号及关联的种子列对照 accounts(id, username, password_hash,
    role)、member_account_links(account_id, member_id, linked_at, linked_by)、
    coaches(id, name)、coach_account_links(account_id, coach_id, linked_at,
    linked_by)。
    """
    engine = initialized_mysql_database
    _seed_base(engine)
    _seed_lesson_product(engine, 4)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id, username, password_hash, role) VALUES "
            "(3, 'sale_member1', 'unused', 'member'), (4, 'sale_coach1', 'unused', 'coach')"
        ))
        connection.execute(text(
            "INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by) "
            "VALUES (3, 7, '2026-12-01 08:00:00', 1)"
        ))
        connection.execute(text(
            "INSERT INTO coaches (id, name) VALUES (5, 'Sale coach')"
        ))
        connection.execute(text(
            "INSERT INTO coach_account_links (account_id, coach_id, linked_at, linked_by) "
            "VALUES (4, 5, '2026-12-01 08:00:00', 1)"
        ))
    logic = _logic(engine)
    member_actor = Actor(account_id=3, role="member", member_id=7, coach_id=None)
    coach_actor = Actor(account_id=4, role="coach", member_id=None, coach_id=5)

    card_result = logic.sell_gym_card(
        ACTOR1, GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"), REQUEST_ID,
    )
    package_result = logic.sell_lesson_package(
        ACTOR1, LessonPackageSaleInput(member_id=7, lesson_package_product_id=4, method="card"),
        OTHER_REQUEST_ID,
    )

    card_detail = logic.get_sale_order(ACTOR1, card_result.order.id)
    assert card_detail.order.id == card_result.order.id
    assert len(card_detail.items) == 1
    assert card_detail.payment.id == card_result.payment.id
    assert len(card_detail.gym_cards) == 1
    assert card_detail.lesson_packages == ()
    assert card_detail.gift_grants == ()

    package_detail = logic.get_sale_order(ACTOR1, package_result.order.id)
    assert len(package_detail.lesson_packages) == 1
    assert package_detail.lesson_packages[0].total_lessons == 10
    assert package_detail.gym_cards == ()

    # 列表按 sold_at DESC, id DESC 排序。两次销售的 sold_at 取自时钟，时钟回拨时
    # 先后会被颠倒；先把两张订单的 sold_at 改成同一个已知时刻，顺序只由 id DESC 决定。
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE sale_orders SET sold_at = '2026-12-01 09:00:00' "
            "WHERE id IN (:card_order_id, :package_order_id)"
        ), {
            "card_order_id": card_result.order.id,
            "package_order_id": package_result.order.id,
        })

    page = logic.list_sale_orders(ACTOR1, SaleOrderQuery(paging=PageRequest(page=1, page_size=20)))
    assert page.total == 2
    assert [item.id for item in page.items] == [
        package_result.order.id, card_result.order.id,
    ]

    own = logic.list_sale_orders(member_actor, SaleOrderQuery(paging=PageRequest()))
    assert own.total == 2
    assert logic.get_sale_order(member_actor, card_result.order.id).order.id == card_result.order.id

    # 会员显式传他人编号与查不存在的订单是同一句话，不泄露存在性。
    with pytest.raises(NotFoundError) as caught:
        logic.list_sale_orders(
            member_actor, SaleOrderQuery(member_id=8, paging=PageRequest()),
        )
    assert caught.value.message == "订单不存在"
    with pytest.raises(NotFoundError):
        logic.get_sale_order(member_actor, card_result.order.id + 100)

    with pytest.raises(PermissionDenied):
        logic.get_sale_order(coach_actor, card_result.order.id)
    with pytest.raises(PermissionDenied):
        logic.list_sale_orders(coach_actor, SaleOrderQuery(paging=PageRequest()))


def test_order_without_payment_hidden_from_other_members(initialized_mysql_database):
    """缺收款记录的订单：别的会员按不存在处理，本人、前台与管理员得到存储错误。

    会员账号及关联的种子列对照 accounts(id, username, password_hash, role)、
    member_account_links(account_id, member_id, linked_at, linked_by)；
    订单、付款与卡在同一事务写入，这里直接删掉付款行来模拟持久化不完整的订单。
    """
    engine = initialized_mysql_database
    _seed_base(engine)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id, username, password_hash, role) VALUES "
            "(3, 'sale_member1', 'unused', 'member'), (4, 'sale_member2', 'unused', 'member'), "
            "(5, 'sale_admin1', 'unused', 'admin')"
        ))
        connection.execute(text(
            "INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by) "
            "VALUES (3, 7, '2026-12-01 08:00:00', 1), (4, 8, '2026-12-01 08:00:00', 1)"
        ))
    logic = _logic(engine)
    owner = Actor(account_id=3, role="member", member_id=7, coach_id=None)
    other = Actor(account_id=4, role="member", member_id=8, coach_id=None)
    admin = Actor(account_id=5, role="admin", member_id=None, coach_id=None)
    result = logic.sell_gym_card(
        ACTOR1, GymCardSaleInput(member_id=7, gym_card_product_id=1, method="cash"), REQUEST_ID,
    )
    with engine.begin() as connection:
        connection.execute(
            text("DELETE FROM payments WHERE sale_order_id = :order_id"),
            {"order_id": result.order.id},
        )

    # 别的会员：与不存在的订单是同一句话，不泄露存在性。
    with pytest.raises(NotFoundError) as caught:
        logic.get_sale_order(other, result.order.id)
    assert caught.value.message == "订单不存在"
    # 有权查看的调用者：持久化不完整仍是存储错误。
    for actor in (owner, ACTOR1, admin):
        with pytest.raises(StorageError) as caught:
            logic.get_sale_order(actor, result.order.id)
        assert caught.value.message == "订单缺少收款记录"
