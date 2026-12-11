"""EQ-01～07：在 MySQL v4 结构验证器械台账持久化、状态机、锁和并发。"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier, Event, local

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from src.config import LogConfig
from src.db.equipment_repo import MaintenanceRepository
from src.errors import ConflictError, InvalidState, NotFoundError, PermissionDenied, StorageError
from src.logic.equipment_logic import EquipmentLogic
from src.models.contracts import Actor, EquipmentInput, EquipmentQuery, EquipmentUpdateInput, PageRequest
from src.services.auth_service import AuthService
from src.services.equipment_service import EquipmentService


MEMBER = Actor(account_id=1, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=20)
RECEPTIONIST = Actor(account_id=6, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=5, role="admin", member_id=None, coach_id=None)


@pytest.fixture
def equipment_logic(initialized_mysql_database):
    engine = initialized_mysql_database
    statements = [
        """INSERT INTO accounts (id, username, password_hash, role) VALUES
           (1, 'equip_member', 'unused', 'member'), (3, 'equip_coach', 'unused', 'coach'),
           (5, 'equip_admin', 'unused', 'admin'), (6, 'equip_reception', 'unused', 'receptionist')""",
        "INSERT INTO members (id, name) VALUES (10, 'Equipment member')",
        "INSERT INTO coaches (id, name, is_active) VALUES (20, 'Equipment coach', 1)",
        """INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by)
           VALUES (1, 10, '2026-12-01 10:00:00', 5)""",
        """INSERT INTO coach_account_links (account_id, coach_id, linked_at, linked_by)
           VALUES (3, 20, '2026-12-01 10:00:00', 5)""",
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
    return EquipmentLogic(
        sessionmaker(bind=engine), EquipmentService(AuthService(log_config=LogConfig())),
    )


def _create(logic, asset_code="EQ-1", name="跑步机", location="一楼"):
    return logic.create_equipment(
        ADMIN, EquipmentInput(asset_code=asset_code, name=name, location=location),
    )


# ---- EQ-01 建档 ----


def test_create_persists_and_duplicate_asset_code_conflicts(
    initialized_mysql_database, equipment_logic,
):
    engine = initialized_mysql_database
    created = _create(equipment_logic)
    assert created.status == "available"
    assert created.created_at.tzinfo is timezone.utc
    assert equipment_logic.get_equipment(MEMBER, created.id).asset_code == "EQ-1"
    listed = equipment_logic.list_equipment(
        MEMBER, EquipmentQuery(keyword="EQ-1", paging=PageRequest()),
    )
    assert listed.total == 1
    # 同资产编号再建档冲突。
    with pytest.raises(ConflictError, match="资产编号已存在"):
        _create(equipment_logic, name="另一台")
    # 大小写敏感：仅一字母之差可共存。
    other = _create(equipment_logic, asset_code="eq-1", name="划船机")
    assert other.id != created.id
    with engine.connect() as connection:
        assert connection.scalar(
            text("SELECT COUNT(*) FROM equipment"),
        ) == 2


def test_create_concurrent_same_asset_code_one_wins(
    initialized_mysql_database, equipment_logic,
):
    barrier = Barrier(2)
    # 超时让 Barrier 破裂并抛 BrokenBarrierError；卡在数据库调用上的 worker 另由
    # 测试引擎继承的 30 秒客户端读写超时兜底，用例在有限时间内结束。
    barrier_timeout = 60

    def build(index):
        barrier.wait(barrier_timeout)
        try:
            return _create(equipment_logic, asset_code="EQ-C"), None
        except ConflictError as exc:
            return None, exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(build, range(2)))
    winners = [view for view, _ in outcomes if view is not None]
    conflicts = [exc for _, exc in outcomes if exc is not None]
    assert len(winners) == 1 and len(conflicts) == 1


# ---- EQ-03 列表与筛选 ----


def test_list_filters_sorts_and_pages_stably(initialized_mysql_database, equipment_logic):
    engine = initialized_mysql_database
    first = _create(equipment_logic, asset_code="EQ-A", name="跑步机", location="一楼")
    second = _create(equipment_logic, asset_code="EQ-B", name="划船机", location="二楼")
    third = _create(equipment_logic, asset_code="EQ-C", name="单车", location="一楼角落")
    equipment_logic.report_fault(COACH, third.id, "链条松动", str(uuid.uuid4()))

    by_name = equipment_logic.list_equipment(MEMBER, EquipmentQuery(keyword="跑步机"))
    assert [item.id for item in by_name.items] == [first.id]
    by_location = equipment_logic.list_equipment(MEMBER, EquipmentQuery(keyword="二楼"))
    assert [item.id for item in by_location.items] == [second.id]
    # LIKE 通配符按字面匹配，不扩大范围。
    literal = equipment_logic.list_equipment(MEMBER, EquipmentQuery(keyword="EQ_"))
    assert literal.total == 0
    in_maintenance = equipment_logic.list_equipment(
        MEMBER, EquipmentQuery(status="maintenance"),
    )
    assert [item.id for item in in_maintenance.items] == [third.id]
    # page_size=1 逐页按 id 升序，COUNT 与 total 一致。
    pages = []
    for number in (1, 2, 3):
        page = equipment_logic.list_equipment(
            MEMBER, EquipmentQuery(paging=PageRequest(page=number, page_size=1)),
        )
        pages.append(page)
    assert [page.items[0].id for page in pages] == sorted([first.id, second.id, third.id])
    assert all(page.total == 3 for page in pages)
    empty = equipment_logic.list_equipment(MEMBER, EquipmentQuery(keyword="不存在"))
    assert empty.total == 0 and empty.items == []
    # 列表查询使用一致性读，不带锁定读。
    statements = []

    def capture(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", capture)
    try:
        equipment_logic.list_equipment(MEMBER, EquipmentQuery())
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    # 只核对列表查询本身：身份复核等语句会带 FOR UPDATE 锁账号与关联行，不算列表读。
    equipment_statements = [s for s in statements if "FROM equipment" in s]
    assert equipment_statements
    assert all("FOR UPDATE" not in s for s in equipment_statements)


# ---- EQ-02 报修 ----


def test_report_fault_writes_record_and_status_in_one_transaction(
    initialized_mysql_database, equipment_logic,
):
    engine = initialized_mysql_database
    created = _create(equipment_logic)
    view = equipment_logic.report_fault(MEMBER, created.id, "跑带异响", str(uuid.uuid4()))
    assert view.equipment_id == created.id
    assert view.resolved_at is None and view.resolved_by is None
    assert view.operator_id == MEMBER.account_id
    assert view.reported_at.tzinfo is timezone.utc
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT resolved_at, resolved_by, operator_id FROM maintenance_records "
            "WHERE id = :id",
        ), {"id": view.id}).one()
        assert row.resolved_at is None and row.resolved_by is None
        assert row.operator_id == MEMBER.account_id
        assert connection.scalar(
            text("SELECT status FROM equipment WHERE id = :id"), {"id": created.id},
        ) == "maintenance"
    # 已有未完成维修再报抛冲突。
    with pytest.raises(ConflictError, match="已有未完成的维修"):
        equipment_logic.report_fault(COACH, created.id, "再次报修", str(uuid.uuid4()))
    # 前台也可报修（另一台器械）。
    other = _create(equipment_logic, asset_code="EQ-R")
    equipment_logic.report_fault(RECEPTIONIST, other.id, "屏幕闪烁", str(uuid.uuid4()))


def test_report_fault_rejects_retired(initialized_mysql_database, equipment_logic):
    created = _create(equipment_logic)
    equipment_logic.retire_equipment(ADMIN, created.id)
    with pytest.raises(InvalidState, match="已报废的器械不能报修"):
        equipment_logic.report_fault(MEMBER, created.id, "跑带异响", str(uuid.uuid4()))


def test_write_failure_rolls_back_all_writes(
    initialized_mysql_database, equipment_logic, monkeypatch,
):
    engine = initialized_mysql_database
    created = _create(equipment_logic)
    original = EquipmentService.report_fault

    def failing_report(self, session, actor, equipment_id, description, request_id):
        # 让仓储在状态写入前抛数据库错误，验证维修行与状态一起回滚。
        from src.db.equipment_repo import EquipmentRepository

        def broken_set_status(self, equipment_id, status):
            raise SQLAlchemyError("injected failure")

        monkeypatch.setattr(EquipmentRepository, "set_status", broken_set_status)
        return original(self, session, actor, equipment_id, description, request_id)

    monkeypatch.setattr(EquipmentService, "report_fault", failing_report)
    with pytest.raises(StorageError, match="登记报修失败"):
        equipment_logic.report_fault(MEMBER, created.id, "跑带异响", str(uuid.uuid4()))
    with engine.connect() as connection:
        assert connection.scalar(
            text("SELECT COUNT(*) FROM maintenance_records WHERE equipment_id = :id"),
            {"id": created.id},
        ) == 0
        assert connection.scalar(
            text("SELECT status FROM equipment WHERE id = :id"), {"id": created.id},
        ) == "available"


def test_concurrent_fault_reports_leave_single_record(
    initialized_mysql_database, equipment_logic,
):
    engine = initialized_mysql_database
    created = _create(equipment_logic)
    barrier = Barrier(2)
    # 超时让 Barrier 破裂并抛 BrokenBarrierError；卡在数据库调用上的 worker 另由
    # 测试引擎继承的 30 秒客户端读写超时兜底，用例在有限时间内结束。
    barrier_timeout = 60

    def report(index):
        barrier.wait(barrier_timeout)
        try:
            return equipment_logic.report_fault(index, created.id, f"报修{index}", str(uuid.uuid4())), None
        except ConflictError as exc:
            return None, exc

    actors = {0: MEMBER, 1: COACH}
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda i: report(actors[i]), range(2)))
    wins = [view for view, _ in outcomes if view is not None]
    conflicts = [exc for _, exc in outcomes if exc is not None]
    assert len(wins) == 1 and len(conflicts) == 1
    with engine.connect() as connection:
        assert connection.scalar(text(
            "SELECT COUNT(*) FROM maintenance_records WHERE equipment_id = :id "
            "AND resolved_at IS NULL",
        ), {"id": created.id}) == 1
        assert connection.scalar(
            text("SELECT status FROM equipment WHERE id = :id"), {"id": created.id},
        ) == "maintenance"


def test_concurrent_fault_reports_on_different_equipment_both_commit(
    initialized_mysql_database, equipment_logic, monkeypatch,
):
    """空表上两台不同器械并发报修都提交：间隙锁互等由 1213 重试兜底。

    has_open 未命中时在 maintenance_records 留间隙锁，报修取得器械行锁后
    还要在 operation_records 的唯一索引间隙上做锁定读复核。两个报修事务
    都取得间隙锁后再插入，彼此的插入意向锁都与对方的间隙锁冲突，MySQL
    以 1213 回滚其一；用例层用新会话重做一次后，两条报修都必须落库。
    被回滚的一方立刻重试时，另一方可能还停在插入阶段，双方再次互挡，
    因此给重试加节拍：同一线程第二次及以后取会话前先等对方线程结束，
    被测的仍是不同器械并发报修经 1213 重试一次后都成功。
    """
    engine = initialized_mysql_database
    first = _create(equipment_logic, asset_code="EQ-D1")
    second = _create(equipment_logic, asset_code="EQ-D2")
    barrier = Barrier(2)
    # 超时让 Barrier 破裂并抛 BrokenBarrierError；卡在数据库调用上的 worker 另由
    # 测试引擎继承的 30 秒客户端读写超时兜底，用例在有限时间内结束。
    barrier_timeout = 60
    # 两个事务都取得间隙锁之后才继续插入：死锁每次都发生，不依赖线程时序。
    holding_gap = Barrier(2)
    waited = local()
    original_has_open = MaintenanceRepository.has_open

    def has_open_then_wait(self, equipment_id):
        found = original_has_open(self, equipment_id)
        if not getattr(waited, "done", False):
            # 只在首次尝试时等待；被回滚的一方用新会话重做时不再等。
            waited.done = True
            holding_gap.wait(barrier_timeout)
        return found

    monkeypatch.setattr(MaintenanceRepository, "has_open", has_open_then_wait)

    # 两个操作者用不同账号：verify_actor 会锁定操作者自己的账号行与档案行，
    # 同一账号的两个报修在账号行上就排了队，走不到间隙锁。
    # 给重试加节拍：任一线程的工作结束时置位；同一线程第二次及以后取会话前
    # 等对方线程结束，败者的 1213 重试便不与胜者的事务重叠。
    finished = Event()
    attempts = local()

    def gated_logic() -> EquipmentLogic:
        factory = sessionmaker(bind=engine)

        def gated():
            if getattr(attempts, "count", 0) >= 1 and not finished.wait(timeout=60):
                raise AssertionError("另一线程未在限时内结束")
            attempts.count = getattr(attempts, "count", 0) + 1
            return factory()

        return EquipmentLogic(gated, EquipmentService(AuthService(log_config=LogConfig())))

    def report(actor, view):
        barrier.wait(barrier_timeout)
        try:
            return gated_logic().report_fault(actor, view.id, "不同器械并发报修", str(uuid.uuid4()))
        finally:
            finished.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        # 两个任务都提交后再收结果：先收会阻塞到对方到齐 Barrier 之前。
        first_future = pool.submit(report, MEMBER, first)
        second_future = pool.submit(report, COACH, second)
        reported = [first_future.result(timeout=60), second_future.result(timeout=60)]
    with engine.connect() as connection:
        for view in reported:
            assert connection.scalar(text(
                "SELECT COUNT(*) FROM maintenance_records WHERE equipment_id = :id "
                "AND resolved_at IS NULL",
            ), {"id": view.equipment_id}) == 1
        assert connection.scalar(
            text("SELECT COUNT(*) FROM maintenance_records"),
        ) == 2
        # 两条操作记录都登记为 report_fault，各自指向本线程的维修记录。
        for view in reported:
            record = connection.execute(text(
                "SELECT operation FROM operation_records WHERE result_id = :rid",
            ), {"rid": view.id}).scalar_one()
            assert record == "report_fault"


# ---- EQ-06 完成维修 ----


def test_finish_updates_pair_and_restores_equipment(
    initialized_mysql_database, equipment_logic,
):
    engine = initialized_mysql_database
    created = _create(equipment_logic)
    fault = equipment_logic.report_fault(MEMBER, created.id, "跑带异响", str(uuid.uuid4()))
    finished = equipment_logic.finish_maintenance(ADMIN, fault.id)
    assert finished.resolved_at is not None
    assert finished.resolved_at.tzinfo is timezone.utc
    assert finished.resolved_by == ADMIN.account_id
    assert finished.resolved_at >= finished.reported_at
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT resolved_at, resolved_by FROM maintenance_records WHERE id = :id",
        ), {"id": fault.id}).one()
        assert row.resolved_at is not None and row.resolved_by == ADMIN.account_id
        assert connection.scalar(
            text("SELECT status FROM equipment WHERE id = :id"), {"id": created.id},
        ) == "available"
    # 重复完成不重复写入：返回当前记录，解决时刻不变。
    again = equipment_logic.finish_maintenance(ADMIN, fault.id)
    assert again.resolved_at == finished.resolved_at
    with engine.connect() as connection:
        assert connection.scalar(text(
            "SELECT COUNT(*) FROM maintenance_records WHERE equipment_id = :id",
        ), {"id": created.id}) == 1
    # 不存在的维修记录。
    with pytest.raises(NotFoundError, match="维修记录不存在"):
        equipment_logic.finish_maintenance(ADMIN, 999)


def test_check_constraint_rejects_unpaired_resolution(
    initialized_mysql_database, equipment_logic,
):
    """结构约束负向用例：直接写违反成对 CHECK 的行，锁定 schema 不漂移。

    maintenance_records 的 CHECK（resolved_at 与 resolved_by 同时为空或同时非空）
    在契约测试里只核对列声明、不锁表达式；这里绕过业务层直接 INSERT 解决时刻
    非空而解决人编号为空的行，断言数据库以 CHECK 违反（MySQL 错误号 3819，
    按驱动版本映射为 OperationalError 或 IntegrityError）拒绝，且没有写入；
    再用成对齐备的同一行做对照插入，确认拒绝来自成对约束而不是缺列等其他错误。
    """
    engine = initialized_mysql_database
    created = _create(equipment_logic)
    with pytest.raises((IntegrityError, OperationalError)) as rejected:
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO maintenance_records "
                "(equipment_id, description, reported_at, resolved_at, operator_id) "
                "VALUES (:equipment_id, :description, :reported_at, :resolved_at, :operator_id)",
            ), {
                "equipment_id": created.id,
                "description": "成对约束负向用例",
                "reported_at": datetime(2026, 12, 7, 10, 0, 0),
                "resolved_at": datetime(2026, 12, 7, 11, 0, 0),
                "operator_id": ADMIN.account_id,
            })
    assert rejected.value.orig.args[0] == 3819
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO maintenance_records "
            "(equipment_id, description, reported_at, resolved_at, resolved_by, operator_id) "
            "VALUES (:equipment_id, :description, :reported_at, :resolved_at, :resolved_by, :operator_id)",
        ), {
            "equipment_id": created.id,
            "description": "成对约束对照用例",
            "reported_at": datetime(2026, 12, 7, 10, 0, 0),
            "resolved_at": datetime(2026, 12, 7, 11, 0, 0),
            "resolved_by": ADMIN.account_id,
            "operator_id": ADMIN.account_id,
        })
    with engine.connect() as connection:
        assert connection.scalar(
            text("SELECT COUNT(*) FROM maintenance_records WHERE equipment_id = :id"),
            {"id": created.id},
        ) == 1


def test_finish_requires_admin(initialized_mysql_database, equipment_logic):
    created = _create(equipment_logic)
    fault = equipment_logic.report_fault(MEMBER, created.id, "跑带异响", str(uuid.uuid4()))
    for actor in (MEMBER, COACH, RECEPTIONIST):
        with pytest.raises(PermissionDenied, match="仅管理员可以完成维修"):
            equipment_logic.finish_maintenance(actor, fault.id)


# ---- EQ-04 维修历史 ----


def test_history_orders_scopes_and_distinguishes_resolution(
    initialized_mysql_database, equipment_logic,
):
    created = _create(equipment_logic)
    first = equipment_logic.report_fault(MEMBER, created.id, "第一次故障", str(uuid.uuid4()))
    equipment_logic.finish_maintenance(ADMIN, first.id)
    second = equipment_logic.report_fault(COACH, created.id, "第二次故障", str(uuid.uuid4()))
    # 已修复在前（reported_at 较早），未修复在后。
    page = equipment_logic.list_maintenance(ADMIN, created.id, PageRequest())
    assert [item.id for item in page.items] == [second.id, first.id]
    resolved_items = [item for item in page.items if item.resolved_at is not None]
    open_items = [item for item in page.items if item.resolved_at is None]
    assert [item.id for item in resolved_items] == [first.id]
    assert [item.id for item in open_items] == [second.id]
    assert all(item.equipment_id == created.id for item in page.items)
    # 非管理员拒绝；不存在的器械按不存在处理。
    with pytest.raises(PermissionDenied, match="仅管理员可以查看维修明细"):
        equipment_logic.list_maintenance(MEMBER, created.id, PageRequest())
    with pytest.raises(NotFoundError, match="器械不存在"):
        equipment_logic.list_maintenance(ADMIN, 999, PageRequest())


# ---- EQ-05 修改资料 ----


def test_update_keeps_asset_code_status_and_history(
    initialized_mysql_database, equipment_logic,
):
    engine = initialized_mysql_database
    created = _create(equipment_logic)
    fault = equipment_logic.report_fault(MEMBER, created.id, "跑带异响", str(uuid.uuid4()))
    updated = equipment_logic.update_equipment(
        ADMIN, created.id, EquipmentUpdateInput(name="椭圆机", location="二楼"),
    )
    assert (updated.name, updated.location) == ("椭圆机", "二楼")
    assert (updated.asset_code, updated.status) == ("EQ-1", "maintenance")
    with engine.connect() as connection:
        assert connection.scalar(text(
            "SELECT COUNT(*) FROM maintenance_records WHERE equipment_id = :id",
        ), {"id": created.id}) == 1
        assert connection.scalar(text(
            "SELECT description FROM maintenance_records WHERE id = :id",
        ), {"id": fault.id}) == "跑带异响"
    # 已报废器械也可勘误位置，状态不受影响。
    equipment_logic.finish_maintenance(ADMIN, fault.id)
    equipment_logic.retire_equipment(ADMIN, created.id)
    corrected = equipment_logic.update_equipment(
        ADMIN, created.id, EquipmentUpdateInput(name="椭圆机", location="库房"),
    )
    assert (corrected.name, corrected.location) == ("椭圆机", "库房")
    assert (corrected.status, corrected.asset_code) == ("retired", "EQ-1")


def test_update_missing_raises(initialized_mysql_database, equipment_logic):
    with pytest.raises(NotFoundError, match="器械不存在"):
        equipment_logic.update_equipment(
            ADMIN, 999, EquipmentUpdateInput(name="椭圆机", location="二楼"),
        )


# ---- EQ-07 报废 ----


def test_retire_blocks_further_faults_and_keeps_history(
    initialized_mysql_database, equipment_logic,
):
    created = _create(equipment_logic)
    fault = equipment_logic.report_fault(MEMBER, created.id, "跑带异响", str(uuid.uuid4()))
    # 有未完成维修时报废被拦下。
    with pytest.raises(InvalidState, match="器械有未完成的维修"):
        equipment_logic.retire_equipment(ADMIN, created.id)
    equipment_logic.finish_maintenance(ADMIN, fault.id)
    retired = equipment_logic.retire_equipment(ADMIN, created.id)
    assert retired.status == "retired"
    # 报废后：报修、完成维修、再次报废全部拒绝；历史仍可查。
    with pytest.raises(InvalidState, match="已报废的器械不能报修"):
        equipment_logic.report_fault(MEMBER, created.id, "再次故障", str(uuid.uuid4()))
    with pytest.raises(InvalidState, match="器械已报废，不能完成维修"):
        equipment_logic.finish_maintenance(ADMIN, fault.id)
    with pytest.raises(InvalidState, match="器械已报废"):
        equipment_logic.retire_equipment(ADMIN, created.id)
    history = equipment_logic.list_maintenance(ADMIN, created.id, PageRequest())
    assert [item.id for item in history.items] == [fault.id]


def test_retire_requires_admin(initialized_mysql_database, equipment_logic):
    created = _create(equipment_logic)
    for actor in (MEMBER, COACH, RECEPTIONIST):
        with pytest.raises(PermissionDenied, match="仅管理员可以报废器械"):
            equipment_logic.retire_equipment(actor, created.id)


def test_concurrent_retire_races_fault_report(
    initialized_mysql_database, equipment_logic,
):
    engine = initialized_mysql_database
    created = _create(equipment_logic)
    barrier = Barrier(2)
    # 超时让 Barrier 破裂并抛 BrokenBarrierError；卡在数据库调用上的 worker 另由
    # 测试引擎继承的 30 秒客户端读写超时兜底，用例在有限时间内结束。
    barrier_timeout = 60

    def retire():
        barrier.wait(barrier_timeout)
        try:
            equipment_logic.retire_equipment(ADMIN, created.id)
            return "retired", None
        except InvalidState as exc:
            return None, exc

    def report():
        barrier.wait(barrier_timeout)
        try:
            equipment_logic.report_fault(MEMBER, created.id, "并发报修", str(uuid.uuid4()))
            return "reported", None
        except (InvalidState, ConflictError) as exc:
            return None, exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        # 两个任务都提交后再收结果：先收会阻塞到对方到齐 Barrier 之前。
        retire_future = pool.submit(retire)
        report_future = pool.submit(report)
        retire_outcome = retire_future.result(timeout=60)
        report_outcome = report_future.result(timeout=60)
    outcomes = [retire_outcome[0], report_outcome[0]]
    # 器械行锁串行化两个操作：恰一个成功，另一个因已报废或未完成维修被拒。
    assert sorted(o for o in outcomes if o is not None) in (["reported"], ["retired"])
    with engine.connect() as connection:
        status = connection.scalar(
            text("SELECT status FROM equipment WHERE id = :id"), {"id": created.id},
        )
        open_count = connection.scalar(text(
            "SELECT COUNT(*) FROM maintenance_records WHERE equipment_id = :id "
            "AND resolved_at IS NULL",
        ), {"id": created.id})
    # 终态与赢家绑定：报修赢时维修中且恰一条未解决记录；报废赢时已报废且零条。
    if retire_outcome[0] == "retired":
        assert report_outcome[0] is None
        assert status == "retired" and open_count == 0
    else:
        assert report_outcome[0] == "reported"
        assert status == "maintenance" and open_count == 1


def test_locking_read_uses_for_update(initialized_mysql_database, equipment_logic):
    engine = initialized_mysql_database
    created = _create(equipment_logic)
    statements = []

    def capture(connection, cursor, statement, parameters, context, executemany):
        if "FOR UPDATE" in statement and (
            "FROM equipment" in statement or "FROM maintenance_records" in statement
        ):
            statements.append(statement)

    event.listen(engine, "before_cursor_execute", capture)
    try:
        equipment_logic.report_fault(MEMBER, created.id, "跑带异响", str(uuid.uuid4()))
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    flattened = [" ".join(statement.split()) for statement in statements]
    equipment_locks = [
        index for index, statement in enumerate(flattened)
        if "FROM equipment" in statement
    ]
    maintenance_locks = [
        index for index, statement in enumerate(flattened)
        if "FROM maintenance_records" in statement
    ]
    # 锁序固定为器械行在前、维修记录在后：比较第一条器械锁与第一条维修记录锁的位置。
    assert equipment_locks and maintenance_locks
    assert min(equipment_locks) < min(maintenance_locks)
