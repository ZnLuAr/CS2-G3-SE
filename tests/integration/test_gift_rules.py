"""GIFT-01/02/03 与 CARD-07 衔接：在 MySQL 上验证赠卡规则约束、SQL、锁序与并发。"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event, local

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import sessionmaker

from src.config import LogConfig
from src.errors import (
    ConflictError,
    InvalidInputError,
    InvalidState,
    StorageError,
)
from src.logic.product_logic import ProductLogic
from src.models.contracts import (
    Actor,
    GiftRuleRevisionInput,
    LessonPackageGiftRuleInput,
    LessonPackageGiftRuleQuery,
    PageRequest,
)
from src.services.auth_service import AuthService
from src.services.gym_card_product_service import GymCardProductService
from src.services.lesson_package_product_service import LessonPackageProductService


ADMIN = Actor(account_id=1, role="admin", member_id=None, coach_id=None)
OTHER_ADMIN = Actor(account_id=2, role="admin", member_id=None, coach_id=None)


@pytest.fixture
def product_logic(initialized_mysql_database):
    """插入两个课包产品、期限卡与次卡产品，返回装配好的产品用例层。"""
    engine = initialized_mysql_database
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id, username, password_hash, role) VALUES "
            "(1, 'gift_admin1', 'unused', 'admin'), (2, 'gift_admin2', 'unused', 'admin')"
        ))
        connection.execute(text(
            "INSERT INTO lesson_package_products (id, name, price, lesson_credits, valid_days) "
            "VALUES (3, 'Gift lessons', 100.00, 10, 180), (4, 'Gift lessons B', 200.00, 20, 180)"
        ))
        connection.execute(text(
            "INSERT INTO gym_card_products (id, kind, name, price) "
            "VALUES (7, 'duration', 'Gift year card', 1999.00), "
            "(8, 'duration', 'Gift year card B', 2999.00), "
            "(9, 'visit', 'Gift entry card', 500.00)"
        ))
        connection.execute(text(
            "INSERT INTO duration_gym_card_products (product_id, kind, valid_days, start_policy) "
            "VALUES (7, 'duration', 365, 'immediate'), (8, 'duration', 180, 'immediate')"
        ))
        connection.execute(text(
            "INSERT INTO visit_gym_card_products (product_id, kind, total_entries) "
            "VALUES (9, 'visit', 10)"
        ))
    services = ProductLogic(
        sessionmaker(bind=engine),
        GymCardProductService(AuthService(log_config=LogConfig())),
        LessonPackageProductService(AuthService(log_config=LogConfig())),
    )
    return services


def _rule_input(trigger_product_id=3, reward_gym_card_product_id=7,
                reward_quantity=1, activation_policy="immediate"):
    return LessonPackageGiftRuleInput(
        trigger_product_id=trigger_product_id,
        reward_gym_card_product_id=reward_gym_card_product_id,
        reward_quantity=reward_quantity,
        activation_policy=activation_policy,
    )


def test_unique_active_trigger_generated_column(product_logic, initialized_mysql_database):
    created = product_logic.create_gift_rule(ADMIN, _rule_input())

    assert created.is_active is True
    assert created.version == 1
    with initialized_mysql_database.connect() as connection:
        active = connection.execute(text(
            "SELECT active_trigger_product_id FROM lesson_package_gift_rules "
            "WHERE id = :id"
        ), {"id": created.id}).scalar_one()
    assert active == created.trigger_product_id

    # 同触发产品的第二条启用版本被生成列唯一约束拒绝：先 SQL 层验证（合同 12.6.5）。
    with pytest.raises(IntegrityError):
        engine = initialized_mysql_database
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO lesson_package_gift_rules "
                "(trigger_product_id, reward_gym_card_product_id, reward_quantity, "
                "activation_policy, version, is_active) "
                "VALUES (3, 8, 1, 'immediate', 2, TRUE)"
            ))

    # 停用后替换：新版本继承原版本的停用状态（合同 12.3.3 的既定语义）。
    product_logic.set_gift_rule_active(ADMIN, created.id, False)
    replaced = product_logic.replace_gift_rule(
        ADMIN, created.id, GiftRuleRevisionInput(
            reward_gym_card_product_id=8, reward_quantity=1,
            activation_policy="immediate",
        )
    )
    assert replaced.version == 2
    assert replaced.is_active is False

    # 原版本处于启用状态时替换（正常替换路径）：新版本继承启用状态，原版本被停用。
    enabled_rule = product_logic.create_gift_rule(
        ADMIN, _rule_input(trigger_product_id=4, reward_gym_card_product_id=8)
    )
    succeeded = product_logic.replace_gift_rule(
        ADMIN, enabled_rule.id, GiftRuleRevisionInput(
            reward_gym_card_product_id=7, reward_quantity=2,
            activation_policy="append",
        )
    )
    assert succeeded.version == 2
    assert succeeded.is_active is True
    with initialized_mysql_database.connect() as connection:
        original_active = connection.execute(text(
            "SELECT is_active FROM lesson_package_gift_rules WHERE id = :id"
        ), {"id": enabled_rule.id}).scalar_one()
    assert not bool(original_active)

    # 对非最新版本替换被拒（合同 12.3.3：历史版本不可原地修改、不允许分叉）。
    with pytest.raises(ConflictError, match="只能替换最新版本"):
        product_logic.replace_gift_rule(
            ADMIN, enabled_rule.id, GiftRuleRevisionInput(
                reward_gym_card_product_id=8, reward_quantity=1,
                activation_policy="immediate",
            )
        )

    # 重复启停幂等：返回当前视图且 updated_at 不变（合同 12.3.3 的幂等取向）。
    with initialized_mysql_database.connect() as connection:
        before = connection.execute(text(
            "SELECT is_active, updated_at FROM lesson_package_gift_rules WHERE id = :id"
        ), {"id": enabled_rule.id}).mappings().first()
    again_replaced = product_logic.set_gift_rule_active(ADMIN, enabled_rule.id, False)
    assert again_replaced.is_active is False
    assert again_replaced.id == enabled_rule.id
    with initialized_mysql_database.connect() as connection:
        after = connection.execute(text(
            "SELECT is_active, updated_at FROM lesson_package_gift_rules WHERE id = :id"
        ), {"id": enabled_rule.id}).mappings().first()
    assert bool(after["is_active"]) is False
    assert after["updated_at"] == before["updated_at"]


def test_trigger_version_unique(product_logic, initialized_mysql_database):
    created = product_logic.create_gift_rule(ADMIN, _rule_input())
    engine = initialized_mysql_database
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO lesson_package_gift_rules "
                "(trigger_product_id, reward_gym_card_product_id, reward_quantity, "
                "activation_policy, version, is_active) "
                "VALUES (3, 7, 1, 'immediate', 1, FALSE)"
            ))


def test_reward_fk_rejects_visit_product(product_logic, initialized_mysql_database):
    # Service 校验先拦：次卡不能作为赠品。
    with pytest.raises(InvalidState, match="奖励产品必须是期限卡产品"):
        product_logic.create_gift_rule(ADMIN, _rule_input(reward_gym_card_product_id=9))

    # 直接 SQL 写入被外键 fk_gift_rule_reward_duration_product 拒绝（合同 15.2.7）。
    engine = initialized_mysql_database
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO lesson_package_gift_rules "
                "(trigger_product_id, reward_gym_card_product_id, reward_quantity, "
                "activation_policy, version, is_active) "
                "VALUES (3, 9, 1, 'immediate', 1, FALSE)"
            ))


def test_immediate_quantity_check(product_logic, initialized_mysql_database):
    # Service 先拦 immediate + 2。
    with pytest.raises(InvalidInputError, match="immediate"):
        product_logic.create_gift_rule(
            ADMIN, _rule_input(activation_policy="immediate", reward_quantity=2)
        )
    # SQL 层 ck_gift_rule_immediate_quantity 兜底。
    # MySQL 8 的 CHECK 违反报 3819，pymysql 归类为 OperationalError；唯一键与外键仍是 IntegrityError。
    # 断言驱动错误码，连接中断等其他数据库错误不会让用例通过。
    engine = initialized_mysql_database
    with pytest.raises((IntegrityError, OperationalError)) as rejected:
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO lesson_package_gift_rules "
                "(trigger_product_id, reward_gym_card_product_id, reward_quantity, "
                "activation_policy, version, is_active) "
                "VALUES (3, 7, 2, 'immediate', 1, FALSE)"
            ))
    assert rejected.value.orig.args[0] == 3819


def test_create_gift_rule_end_to_end(product_logic, initialized_mysql_database):
    view = product_logic.create_gift_rule(
        ADMIN, _rule_input(activation_policy="append", reward_quantity=3)
    )

    with initialized_mysql_database.connect() as connection:
        row = connection.execute(text(
            "SELECT trigger_product_id, reward_gym_card_product_id, reward_quantity, "
            "activation_policy, version, is_active, active_trigger_product_id, "
            "created_at, updated_at FROM lesson_package_gift_rules WHERE id = :id"
        ), {"id": view.id}).mappings().first()

    assert row["trigger_product_id"] == 3
    assert row["reward_gym_card_product_id"] == 7
    assert row["reward_quantity"] == 3
    assert row["activation_policy"] == "append"
    assert row["version"] == 1
    assert bool(row["is_active"]) is True
    assert row["active_trigger_product_id"] == 3
    assert row["created_at"] is not None
    assert row["updated_at"] is not None


def test_replace_preserves_history(product_logic, initialized_mysql_database):
    original = product_logic.create_gift_rule(ADMIN, _rule_input())
    replaced = product_logic.replace_gift_rule(
        ADMIN, original.id, GiftRuleRevisionInput(
            reward_gym_card_product_id=8, reward_quantity=2, activation_policy="append",
        )
    )

    assert replaced.version == 2
    assert replaced.is_active is True
    with initialized_mysql_database.connect() as connection:
        original_row = connection.execute(text(
            "SELECT reward_gym_card_product_id, reward_quantity, activation_policy, "
            "version, is_active FROM lesson_package_gift_rules WHERE id = :id"
        ), {"id": original.id}).mappings().first()
        unrelated_before = connection.execute(text(
            "SELECT (SELECT COUNT(*) FROM gift_grants) AS grants, "
            "(SELECT COUNT(*) FROM gym_cards) AS cards"
        )).mappings().first()

    # 原版本条款字段原样，仅启用状态被停用。
    assert original_row["reward_gym_card_product_id"] == 7
    assert original_row["reward_quantity"] == 1
    assert original_row["activation_policy"] == "immediate"
    assert original_row["version"] == 1
    assert bool(original_row["is_active"]) is False
    # 启停与替换不触碰赠送记录与已发卡。
    assert unrelated_before["grants"] == 0
    assert unrelated_before["cards"] == 0


def test_replace_requires_saleable_trigger_when_inheriting_active(
    product_logic, initialized_mysql_database,
):
    """替换启用中的版本视同启用：触发课包停售时拒绝且无数据变更，边界两条路径可继续。

    覆盖：创建启用的版本 1 → 触发课包停售 → 替换抛 InvalidState、库里仍只有
    版本 1 且启用 → 停用版本 1 → 替换成功得到停用的版本 2 → 触发课包恢复
    在售 → 启用版本 2 成功。
    """
    created = product_logic.create_gift_rule(ADMIN, _rule_input())

    # 触发课包停售后替换启用中的版本 1：视同启用规则，写入前被拒。
    product_logic.set_lesson_package_product_sale_enabled(ADMIN, 3, False)
    with pytest.raises(InvalidState, match="触发课包产品已停售"):
        product_logic.replace_gift_rule(
            ADMIN, created.id, GiftRuleRevisionInput(
                reward_gym_card_product_id=8, reward_quantity=1,
                activation_policy="immediate",
            )
        )
    with initialized_mysql_database.connect() as connection:
        rows = connection.execute(text(
            "SELECT id, version, is_active FROM lesson_package_gift_rules "
            "WHERE trigger_product_id = 3"
        )).mappings().all()
    assert [row["id"] for row in rows] == [created.id]
    assert rows[0]["version"] == 1
    assert bool(rows[0]["is_active"]) is True

    # 原版本停用后替换不受课包停售限制：新版本继承停用状态。
    product_logic.set_gift_rule_active(ADMIN, created.id, False)
    replaced = product_logic.replace_gift_rule(
        ADMIN, created.id, GiftRuleRevisionInput(
            reward_gym_card_product_id=8, reward_quantity=1,
            activation_policy="immediate",
        )
    )
    assert replaced.version == 2
    assert replaced.is_active is False

    # 触发课包恢复在售后，启用版本 2 走正常的启用校验。
    product_logic.set_lesson_package_product_sale_enabled(ADMIN, 3, True)
    activated = product_logic.set_gift_rule_active(ADMIN, replaced.id, True)
    assert activated.is_active is True
    with initialized_mysql_database.connect() as connection:
        active_count = connection.execute(text(
            "SELECT COUNT(*) FROM lesson_package_gift_rules "
            "WHERE trigger_product_id = 3 AND is_active = TRUE"
        )).scalar_one()
    assert active_count == 1


def test_list_filters_and_pagination(product_logic):
    first = product_logic.create_gift_rule(ADMIN, _rule_input())
    second = product_logic.create_gift_rule(
        ADMIN, _rule_input(trigger_product_id=4, reward_gym_card_product_id=8)
    )

    all_page = product_logic.list_gift_rules(ADMIN, LessonPackageGiftRuleQuery())
    assert all_page.total == 2
    assert [item.id for item in all_page.items] == sorted([first.id, second.id])

    filtered = product_logic.list_gift_rules(
        ADMIN, LessonPackageGiftRuleQuery(trigger_product_id=4)
    )
    assert filtered.total == 1
    assert filtered.items[0].id == second.id

    active_only = product_logic.list_gift_rules(
        ADMIN,
        LessonPackageGiftRuleQuery(is_active=True, paging=PageRequest(page=1, page_size=1)),
    )
    assert active_only.total == 2
    assert len(active_only.items) == 1

    empty = product_logic.list_gift_rules(
        ADMIN, LessonPackageGiftRuleQuery(trigger_product_id=999)
    )
    assert empty.total == 0
    assert empty.items == []


def test_concurrent_create_version1_single_winner(product_logic, initialized_mysql_database):
    start = Barrier(2)

    def submit(actor):
        start.wait(timeout=10)
        try:
            return product_logic.create_gift_rule(actor, _rule_input())
        except ConflictError:
            return None

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(submit, ADMIN)
        second = workers.submit(submit, OTHER_ADMIN)
        results = [first.result(timeout=30), second.result(timeout=30)]

    winners = [view for view in results if view is not None]
    assert len(winners) == 1
    with initialized_mysql_database.connect() as connection:
        rows = connection.execute(text(
            "SELECT version, is_active FROM lesson_package_gift_rules "
            "WHERE trigger_product_id = 3"
        )).mappings().all()
    assert len(rows) == 1
    assert rows[0]["version"] == 1
    assert bool(rows[0]["is_active"]) is True


def _lock_after_snapshot_window(
    monkeypatch, snapshot_ready: Event, release: Event, gate, repo_class=None,
):
    """固定竞态窗口：后到者快照建立后宣布，先到者提交后才放行取锁。

    monkeypatch 指定仓储类的 get：带 gate.hold 标记的线程在首次普通读（REPEATABLE
    READ 快照建立）之后 set snapshot_ready 并等待 release；等待发生在取得任何
    业务行锁之前。先到者等 snapshot_ready 再执行写入，提交后 set release，
    后到者才继续取锁。后续回读不再等待。两个 Event 缺一不可：只等提交不等
    宣布时，先到者可能在后到者快照建立之前就提交，窗口失效。repo_class 缺省
    为赠卡规则仓储，卡产品根记录的窗口传 GymCardProductRepository。
    """
    from src.db.lesson_package_gift_rule_repo import LessonPackageGiftRuleRepository

    if repo_class is None:
        repo_class = LessonPackageGiftRuleRepository

    original_get = repo_class.get

    def get_then_wait(self, record_id):
        found = original_get(self, record_id)
        if getattr(gate, "hold", False) and not getattr(gate, "waited", False):
            gate.waited = True
            snapshot_ready.set()
            if not release.wait(60):
                raise AssertionError("先到事务未在 60 秒内提交，固定窗口失败")
        return found

    monkeypatch.setattr(repo_class, "get", get_then_wait)


def test_replace_and_toggle_concurrency_max_one_active(
    product_logic, initialized_mysql_database, monkeypatch,
):
    """替换与启用并发：替换以锁定读继承启用事务提交后的状态，仍只有一个启用版本。

    窗口固定在 replace_gift_rule 的普通读（REPEATABLE READ 快照建立）之后、
    锁定版本行之前：替换线程先宣布快照已建立并等放行，启用事务（另一管理员）
    在此窗口内提交，替换必须用锁定当前读继承启用状态，并先停用原版本再插入
    新版本，避免生成列唯一约束在并发中拒绝插入。
    """
    original = product_logic.create_gift_rule(ADMIN, _rule_input())
    product_logic.set_gift_rule_active(ADMIN, original.id, False)
    engine = initialized_mysql_database

    start = Barrier(2)
    snapshot_ready = Event()
    release = Event()
    gate = local()
    _lock_after_snapshot_window(monkeypatch, snapshot_ready, release, gate)

    def toggle():
        start.wait(timeout=60)
        # 等替换线程宣布快照已建立后再启用，保证启用提交晚于快照建立。
        if not snapshot_ready.wait(60):
            raise AssertionError("替换线程未在 60 秒内建立快照，固定窗口失败")
        try:
            # 与替换线程用不同账号：身份复核先锁操作者自己的账号行并持有到事务
            # 结束，同一账号的两个事务在账号行锁上排队，走不到课包产品的行锁交错。
            return product_logic.set_gift_rule_active(OTHER_ADMIN, original.id, True)
        finally:
            release.set()

    def replace():
        gate.hold = True
        start.wait(timeout=60)
        return product_logic.replace_gift_rule(
            ADMIN, original.id, GiftRuleRevisionInput(
                reward_gym_card_product_id=8, reward_quantity=1,
                activation_policy="immediate",
            )
        )

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(replace)
        second = workers.submit(toggle)
        replaced = first.result(timeout=60)
        toggled = second.result(timeout=60)

    # 启用事务先提交：替换的锁定读看到启用中的原版本，新版本继承启用状态，
    # 原版本被同一事务停用，同触发产品仍只有一个启用版本。
    assert toggled.is_active is True
    assert replaced.version == 2
    assert replaced.is_active is True
    with engine.connect() as connection:
        active_rows = connection.execute(text(
            "SELECT id FROM lesson_package_gift_rules "
            "WHERE trigger_product_id = 3 AND is_active = TRUE"
        )).mappings().all()
        total = connection.execute(text(
            "SELECT COUNT(*) FROM lesson_package_gift_rules WHERE trigger_product_id = 3"
        )).scalar_one()
    assert total == 2
    assert [row["id"] for row in active_rows] == [replaced.id]


def test_gift_disable_vs_activate_concurrency(
    product_logic, initialized_mysql_database, monkeypatch,
):
    """停赠资格与启用规则并发：停赠先提交时，启用被锁定复核出的「产品已停赠」拒绝。

    窗口固定在 set_gift_rule_active 的普通读（REPEATABLE READ 快照建立）之后、
    锁定奖励产品行之前：启用线程先宣布快照已建立并等放行，停赠事务（另一
    管理员）在此窗口内提交，启用规则必须在锁内复核奖励产品仍在赠送资格内，
    否则出现「产品停赠且规则启用」。
    """
    # 建立启用规则（奖励产品 7）后先停用，再并发执行「停用产品赠送资格」与「启用规则」。
    rule = product_logic.create_gift_rule(ADMIN, _rule_input())
    product_logic.set_gift_rule_active(ADMIN, rule.id, False)
    engine = initialized_mysql_database

    start = Barrier(2)
    snapshot_ready = Event()
    release = Event()
    gate = local()
    _lock_after_snapshot_window(monkeypatch, snapshot_ready, release, gate)

    def disable_gift():
        start.wait(timeout=60)
        # 等启用线程宣布快照已建立后再停赠，保证停赠提交晚于快照建立。
        if not snapshot_ready.wait(60):
            raise AssertionError("启用线程未在 60 秒内建立快照，固定窗口失败")
        try:
            return product_logic.set_gym_card_product_gift_enabled(ADMIN, 7, False)
        finally:
            release.set()

    def activate_rule():
        gate.hold = True
        start.wait(timeout=60)
        # 与停用线程用不同账号：身份复核先锁操作者自己的账号行并持有到事务
        # 结束，同一账号的两个事务在账号行锁上排队，走不到被测的锁交错。
        return product_logic.set_gift_rule_active(OTHER_ADMIN, rule.id, True)

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(disable_gift)
        second = workers.submit(activate_rule)
        disabled = first.result(timeout=60)
        with pytest.raises(InvalidState, match="奖励产品未启用赠送资格"):
            second.result(timeout=60)

    # 停赠成功提交，启用被拒绝：不出现「产品停赠且规则启用」。
    assert disabled.is_gift_enabled is False
    with engine.connect() as connection:
        gift_enabled = connection.execute(text(
            "SELECT is_gift_enabled FROM duration_gym_card_products WHERE product_id = 7"
        )).scalar_one()
        active_rule = connection.execute(text(
            "SELECT COUNT(*) FROM lesson_package_gift_rules "
            "WHERE reward_gym_card_product_id = 7 AND is_active = TRUE"
        )).scalar_one()
    assert bool(gift_enabled) is False
    assert active_rule == 0


def test_gift_disable_without_reference_rejects_reference_added_before_lock(
    product_logic, initialized_mysql_database, monkeypatch
):
    """普通查询返回空之后、锁定复核之前有并发事务启用引用规则：停用被拒（5.4 案一回归）。

    修正前无引用路径直接写子表，这条会以「停用成功、产品停赠且规则启用」失败。
    启用线程在停用事务的普通查询返回空之后启动；若 30 秒内未结束（固定窗口
    失效），钩子直接抛 AssertionError 让用例失败，不带着空快照结果继续——该
    异常不匹配被测的 InvalidState，会原样穿出用例层与产品用例层的 except
    子句（两者都只捕业务与数据库异常），用例以这条 AssertionError 失败。
    用例收尾再等启用线程退出，避免夹具清理时它还在运行。
    """
    import src.services.gym_card_product_service as gym_card_module
    from threading import Thread

    rule = product_logic.create_gift_rule(ADMIN, _rule_input())
    product_logic.set_gift_rule_active(ADMIN, rule.id, False)

    original_find = gym_card_module._find_active_reference_triggers
    activator_error: list[Exception] = []
    holders: list[Thread] = []

    def find_and_activate_in_between(session, reward_product_id):
        found = original_find(session, reward_product_id)
        if found:
            return found
        # 用另一个线程与另一个管理员账号完成启用并提交，避开停用事务的身份锁。
        def activate():
            try:
                product_logic.set_gift_rule_active(OTHER_ADMIN, rule.id, True)
            except Exception as error:  # noqa: BLE001 - 失败原因要进断言
                activator_error.append(error)

        worker = Thread(target=activate)
        holders.append(worker)
        worker.start()
        worker.join(timeout=30)
        if worker.is_alive():
            # 等待超时说明固定窗口失效，直接失败而不是带着空快照结果继续。
            raise AssertionError("启用线程未在 30 秒内结束，固定窗口失败")
        return found

    monkeypatch.setattr(
        gym_card_module, "_find_active_reference_triggers", find_and_activate_in_between
    )

    try:
        with pytest.raises(InvalidState, match="赠卡规则以该产品为奖励"):
            product_logic.set_gym_card_product_gift_enabled(ADMIN, 7, False)
    finally:
        for worker in holders:
            if worker.is_alive():
                # 主事务此时已回滚或提交，不再挡住启用线程；仍不退出即失败。
                worker.join(timeout=30)
                assert not worker.is_alive(), "启用线程在用例结束后仍在运行"

    assert activator_error == []
    with initialized_mysql_database.connect() as connection:
        gift_enabled = connection.execute(text(
            "SELECT is_gift_enabled FROM duration_gym_card_products WHERE product_id = 7"
        )).scalar_one()
        rule_active = connection.execute(text(
            "SELECT is_active FROM lesson_package_gift_rules WHERE id = :id"
        ), {"id": rule.id}).scalar_one()
    assert bool(gift_enabled) is True
    assert bool(rule_active) is True


def test_gift_disable_vs_activate_from_disabled_concurrent(product_logic, initialized_mysql_database):
    """规则初始停用时并发「停赠资格」与「启用规则」：恰一方成功，不变量成立（5.4 案一并发）。

    允许结局：恰一方成功，另一方被 InvalidState 拒绝或死于 1213 死锁
    （StorageError，根因 1213）。ConflictError 与 NotFoundError 不是允许结局，
    出现时经 future.result() 直接抛出让用例失败；两个调用都成功或都失败
    同样让用例失败。

    两个线程用不同管理员账号：停赠事务的规则表锁定读在空结果上留间隙锁，会
    挡住启用事务更新规则行直到本事务提交；交错时构成间隙锁与卡产品行锁的环，
    1213 死锁由允许集合接住。同一账号时两个事务在身份锁上排队，这些面都走不到。
    """
    rule = product_logic.create_gift_rule(ADMIN, _rule_input())
    product_logic.set_gift_rule_active(ADMIN, rule.id, False)
    engine = initialized_mysql_database

    start = Barrier(2)

    def outcome_of(call):
        try:
            return ("ok", call())
        except InvalidState as error:
            return ("rejected", error)
        except StorageError as error:
            cause = error.__cause__
            if isinstance(cause, OperationalError) and cause.orig.args[0] == 1213:
                return ("deadlock", error)
            raise

    def disable_gift():
        start.wait(timeout=60)
        return outcome_of(
            lambda: product_logic.set_gym_card_product_gift_enabled(ADMIN, 7, False)
        )

    def activate_rule():
        start.wait(timeout=60)
        return outcome_of(
            lambda: product_logic.set_gift_rule_active(OTHER_ADMIN, rule.id, True)
        )

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(disable_gift)
        second = workers.submit(activate_rule)
        disabled = first.result(timeout=60)
        activated = second.result(timeout=60)

    kinds = [disabled[0], activated[0]]
    assert kinds.count("ok") == 1
    assert next(kind for kind in kinds if kind != "ok") in ("rejected", "deadlock")

    with engine.connect() as connection:
        gift_enabled = connection.execute(text(
            "SELECT is_gift_enabled FROM duration_gym_card_products WHERE product_id = 7"
        )).scalar_one()
        active_rule = connection.execute(text(
            "SELECT COUNT(*) FROM lesson_package_gift_rules "
            "WHERE reward_gym_card_product_id = 7 AND is_active = TRUE"
        )).scalar_one()

    if disabled[0] == "ok":
        # 成功的是停赠：视图与数据库都停赠，且没有仍启用的引用规则。
        assert disabled[1].is_gift_enabled is False
        assert bool(gift_enabled) is False
        assert active_rule == 0
    else:
        # 成功的是启用：视图与数据库规则都启用，赠送开关保持开启。
        assert activated[1].is_active is True
        assert bool(active_rule) is True
        assert bool(gift_enabled) is True


def test_gift_disable_rejects_101_reference_rules(
    product_logic, initialized_mysql_database, monkeypatch,
):
    """引用规则超过单页（101 条）时停赠的引用翻页按累计条数读完：停用被拒。

    断言两点：翻页页号序列为 [1, 2]（第 1 页读 100 条、第 2 页读 1 条即读完，
    只数调用次数时分不清「第 1 页请求两次」）；两页读到的 101 个触发课包按
    主键升序逐个锁定（编号 1001～1101）。
    """
    engine = initialized_mysql_database
    with engine.begin() as connection:
        # 101 个课包产品，编号从 1001 起避开夹具已有编号；插入列与
        # sql/001_initial_schema.sql 里 lesson_package_products 建表语句逐列对照，
        # 启用开关与时间列用默认值。
        connection.execute(
            text(
                "INSERT INTO lesson_package_products "
                "(id, name, price, lesson_credits, valid_days) "
                "VALUES (:id, :name, :price, :lesson_credits, :valid_days)"
            ),
            [
                {
                    "id": 1000 + seq,
                    "name": f"引用课包 {seq}",
                    "price": 100.00,
                    "lesson_credits": 10,
                    "valid_days": 180,
                }
                for seq in range(1, 102)
            ],
        )
        # 101 条启用规则：各以一个不同的课包产品为触发产品、都以期限卡产品 7
        # 为奖励；生成列 active_trigger_product_id 不插，插入列与
        # lesson_package_gift_rules 建表语句逐列对照。
        connection.execute(
            text(
                "INSERT INTO lesson_package_gift_rules "
                "(trigger_product_id, reward_gym_card_product_id, reward_quantity, "
                "activation_policy, version, is_active) "
                "VALUES (:trigger_product_id, 7, 1, 'immediate', 1, TRUE)"
            ),
            [{"trigger_product_id": 1000 + seq} for seq in range(1, 102)],
        )

    from src.db.lesson_package_gift_rule_repo import LessonPackageGiftRuleRepository
    from src.db.lesson_package_product_repo import LessonPackageProductRepository

    original_list = LessonPackageGiftRuleRepository.list
    list_calls = []
    pages = []

    def list_with_hang_guard(self, query):
        # 防止修正回归时用例挂死（旧结束条件对 101 条永不成立），属于用例的
        # 防护，不是被测逻辑的一部分。
        list_calls.append(query)
        pages.append(query.paging.page)
        if len(list_calls) > 3:
            raise AssertionError("引用规则的翻页超过 3 页仍未结束")
        return original_list(self, query)

    monkeypatch.setattr(LessonPackageGiftRuleRepository, "list", list_with_hang_guard)

    # 记录停用路径锁定的触发课包编号：第 2 页的触发课包也必须被锁定，
    # 只数 list 调用次数时分不清「第 1 页请求两次」的回归。
    original_lock = LessonPackageProductRepository.lock
    locked_triggers = []

    def recording_lock(self, product_id):
        locked_triggers.append(product_id)
        return original_lock(self, product_id)

    monkeypatch.setattr(LessonPackageProductRepository, "lock", recording_lock)

    with pytest.raises(InvalidState, match="101"):
        product_logic.set_gym_card_product_gift_enabled(ADMIN, 7, False)

    # 第 1 页读 100 条、第 2 页读 1 条即读完（total 恒为 101），翻页到此结束；
    # 页号序列与锁定的触发课包都断言：只数调用次数时分不清「第 1 页请求两次」。
    assert pages == [1, 2]
    assert len(list_calls) == 2
    # 两页读到的 101 个触发课包按主键升序逐个锁定（合同 12.4.2 同表多行按主键升序）。
    assert locked_triggers == list(range(1001, 1102))
    with engine.connect() as connection:
        gift_enabled = connection.execute(text(
            "SELECT is_gift_enabled FROM duration_gym_card_products WHERE product_id = 7"
        )).scalar_one()
    assert bool(gift_enabled) is True


def test_replace_after_concurrent_deactivate_inherits_disabled(
    product_logic, initialized_mysql_database, monkeypatch,
):
    """并发停用先提交，之后的替换以锁定读继承停用状态：新版本为停用。

    替换线程的快照里原版本仍启用；停用线程（另一管理员）在替换取锁前提交。
    替换若用快照行继承启用状态，新版本会复活被停用的规则。
    """
    original = product_logic.create_gift_rule(ADMIN, _rule_input())
    engine = initialized_mysql_database

    start = Barrier(2)
    snapshot_ready = Event()
    deactivate_done = Event()
    gate = local()
    _lock_after_snapshot_window(monkeypatch, snapshot_ready, deactivate_done, gate)

    def deactivate():
        start.wait(timeout=60)
        # 等替换线程宣布快照已建立后再执行停用，保证停用提交晚于快照建立。
        if not snapshot_ready.wait(60):
            raise AssertionError("替换线程未在 60 秒内建立快照，固定窗口失败")
        try:
            return product_logic.set_gift_rule_active(OTHER_ADMIN, original.id, False)
        finally:
            deactivate_done.set()

    def replace():
        gate.hold = True
        start.wait(timeout=60)
        return product_logic.replace_gift_rule(
            ADMIN, original.id, GiftRuleRevisionInput(
                reward_gym_card_product_id=8, reward_quantity=1,
                activation_policy="immediate",
            )
        )

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(replace)
        second = workers.submit(deactivate)
        replaced = first.result(timeout=60)
        deactivated = second.result(timeout=60)

    assert deactivated.is_active is False
    assert replaced.version == 2
    assert replaced.is_active is False
    with engine.connect() as connection:
        is_active = connection.execute(text(
            "SELECT is_active FROM lesson_package_gift_rules WHERE id = :id"
        ), {"id": replaced.id}).scalar_one()
    assert bool(is_active) is False


def test_replace_same_value_deactivate_readback_uses_locked_row(
    product_logic, initialized_mysql_database, monkeypatch,
):
    """替换线程的同值停用后，仓储回读用锁定行：返回并发停用后的状态，不带快照旧值。

    替换线程的快照里原版本仍启用；另一管理员在替换取锁前停用并提交。替换沿合同
    无条件停用原版本：行当前已是停用，同值 UPDATE 不产生可见变更，回读若用普通
    一致性读会带回快照里的启用行（旧状态）。替换的返回视图取自新版本，不受回读
    影响，本用例直接核对仓储 set_active 两次调用的回读行。
    """
    from src.db.lesson_package_gift_rule_repo import LessonPackageGiftRuleRepository

    original = product_logic.create_gift_rule(ADMIN, _rule_input())
    engine = initialized_mysql_database

    original_set_active = LessonPackageGiftRuleRepository.set_active
    set_active_returns = []

    def set_active_and_record(self, rule_id, active):
        updated = original_set_active(self, rule_id, active)
        set_active_returns.append(updated)
        return updated

    monkeypatch.setattr(
        LessonPackageGiftRuleRepository, "set_active", set_active_and_record
    )

    start = Barrier(2)
    snapshot_ready = Event()
    deactivate_done = Event()
    gate = local()
    _lock_after_snapshot_window(monkeypatch, snapshot_ready, deactivate_done, gate)

    def deactivate():
        start.wait(timeout=60)
        # 等替换线程宣布快照已建立后再执行停用，保证停用提交晚于快照建立。
        if not snapshot_ready.wait(60):
            raise AssertionError("替换线程未在 60 秒内建立快照，固定窗口失败")
        try:
            return product_logic.set_gift_rule_active(OTHER_ADMIN, original.id, False)
        finally:
            deactivate_done.set()

    def replace():
        gate.hold = True
        start.wait(timeout=60)
        return product_logic.replace_gift_rule(
            ADMIN, original.id, GiftRuleRevisionInput(
                reward_gym_card_product_id=8, reward_quantity=1,
                activation_policy="immediate",
            )
        )

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(replace)
        second = workers.submit(deactivate)
        replaced = first.result(timeout=60)
        deactivated = second.result(timeout=60)

    assert deactivated.is_active is False
    assert replaced.version == 2
    assert replaced.is_active is False
    # set_active 被调用两次：先到的停用真改写行；替换线程那次是同值 UPDATE。
    # 两次的回读都必须是停用行——替换线程那次带回启用行即回读了快照旧值。
    assert len(set_active_returns) == 2
    assert all(rule.is_active is False for rule in set_active_returns)
    with engine.connect() as connection:
        replaced_active = connection.execute(text(
            "SELECT is_active FROM lesson_package_gift_rules WHERE id = :id"
        ), {"id": replaced.id}).scalar_one()
        original_active = connection.execute(text(
            "SELECT is_active FROM lesson_package_gift_rules WHERE id = :id"
        ), {"id": original.id}).scalar_one()
    assert bool(replaced_active) is False
    assert bool(original_active) is False


def test_deactivate_after_concurrent_activate_writes_disabled(
    product_logic, initialized_mysql_database, monkeypatch,
):
    """并发启用先提交，之后的停用以锁定读判断为启用：照常写入，最终数据库为停用。

    停用线程的快照里规则仍停用；启用线程（另一管理员）在停用取锁前提交。
    停用若按快照行判为「已停用」走幂等分支不写入，启用状态会静默留在数据库。
    """
    rule = product_logic.create_gift_rule(ADMIN, _rule_input())
    product_logic.set_gift_rule_active(ADMIN, rule.id, False)
    engine = initialized_mysql_database

    start = Barrier(2)
    snapshot_ready = Event()
    activate_done = Event()
    gate = local()
    _lock_after_snapshot_window(monkeypatch, snapshot_ready, activate_done, gate)

    def activate():
        start.wait(timeout=60)
        # 等停用线程宣布快照已建立后再执行启用，保证启用提交晚于快照建立。
        if not snapshot_ready.wait(60):
            raise AssertionError("停用线程未在 60 秒内建立快照，固定窗口失败")
        try:
            return product_logic.set_gift_rule_active(OTHER_ADMIN, rule.id, True)
        finally:
            activate_done.set()

    def deactivate():
        gate.hold = True
        start.wait(timeout=60)
        return product_logic.set_gift_rule_active(ADMIN, rule.id, False)

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(deactivate)
        second = workers.submit(activate)
        deactivated = first.result(timeout=60)
        activated = second.result(timeout=60)

    assert activated.is_active is True
    assert deactivated.is_active is False
    with engine.connect() as connection:
        is_active = connection.execute(text(
            "SELECT is_active FROM lesson_package_gift_rules WHERE id = :id"
        ), {"id": rule.id}).scalar_one()
    assert bool(is_active) is False


def test_activate_after_concurrent_deactivate_writes_enabled(
    product_logic, initialized_mysql_database, monkeypatch,
):
    """并发停用先提交，之后的启用以锁定读判断为停用：照常写入，最终数据库为启用。

    启用线程的快照里规则仍启用；停用线程（另一管理员）在启用取锁前提交。
    启用若按快照行判为「已启用」走幂等分支不写入，停用状态会静默留在数据库。
    """
    rule = product_logic.create_gift_rule(ADMIN, _rule_input())
    engine = initialized_mysql_database

    start = Barrier(2)
    snapshot_ready = Event()
    deactivate_done = Event()
    gate = local()
    _lock_after_snapshot_window(monkeypatch, snapshot_ready, deactivate_done, gate)

    def deactivate():
        start.wait(timeout=60)
        # 等启用线程宣布快照已建立后再执行停用，保证停用提交晚于快照建立。
        if not snapshot_ready.wait(60):
            raise AssertionError("启用线程未在 60 秒内建立快照，固定窗口失败")
        try:
            return product_logic.set_gift_rule_active(OTHER_ADMIN, rule.id, False)
        finally:
            deactivate_done.set()

    def activate():
        gate.hold = True
        start.wait(timeout=60)
        return product_logic.set_gift_rule_active(ADMIN, rule.id, True)

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(activate)
        second = workers.submit(deactivate)
        activated = first.result(timeout=60)
        deactivated = second.result(timeout=60)

    assert deactivated.is_active is False
    assert activated.is_active is True
    with engine.connect() as connection:
        is_active = connection.execute(text(
            "SELECT is_active FROM lesson_package_gift_rules WHERE id = :id"
        ), {"id": rule.id}).scalar_one()
    assert bool(is_active) is True


def test_gift_disable_view_reflects_concurrent_sale_toggle(
    product_logic, initialized_mysql_database, monkeypatch,
):
    """并发停售先提交，之后的停赠返回视图的根记录取锁定行：视图与数据库都是停售。

    停赠线程的快照里产品 7 仍可销售（fixture 不覆盖两个默认值，销售与赠送都
    开启）；停售线程（另一管理员）在停赠取得任何业务行锁之前提交停售。停赠
    返回视图的根记录若取锁前快照，会带回可销售状态；根记录取锁定行时，视图
    与数据库都反映停售。
    """
    from src.db.gym_card_product_repo import GymCardProductRepository

    engine = initialized_mysql_database

    start = Barrier(2)
    snapshot_ready = Event()
    sale_done = Event()
    gate = local()
    _lock_after_snapshot_window(
        monkeypatch, snapshot_ready, sale_done, gate, GymCardProductRepository
    )

    def disable_sale():
        start.wait(timeout=60)
        # 等停赠线程宣布快照已建立后再执行停售，保证停售提交晚于快照建立。
        if not snapshot_ready.wait(60):
            raise AssertionError("停赠线程未在 60 秒内建立快照，固定窗口失败")
        try:
            return product_logic.set_gym_card_product_sale_enabled(OTHER_ADMIN, 7, False)
        finally:
            sale_done.set()

    def disable_gift():
        gate.hold = True
        start.wait(timeout=60)
        return product_logic.set_gym_card_product_gift_enabled(ADMIN, 7, False)

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(disable_gift)
        second = workers.submit(disable_sale)
        disabled = first.result(timeout=60)
        sale_toggled = second.result(timeout=60)

    # 停赠返回的视图：根记录取锁定行（停售已提交），赠送开关已停用。
    assert sale_toggled.is_sale_enabled is False
    assert disabled.is_sale_enabled is False
    assert disabled.is_gift_enabled is False
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT root.is_sale_enabled AS is_sale_enabled, "
            "child.is_gift_enabled AS is_gift_enabled "
            "FROM gym_card_products AS root "
            "JOIN duration_gym_card_products AS child ON child.product_id = root.id "
            "WHERE root.id = 7"
        )).mappings().one()
    assert bool(row["is_sale_enabled"]) is False
    assert bool(row["is_gift_enabled"]) is False
