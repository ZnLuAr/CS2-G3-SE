"""在 MySQL 上验证器械报修的请求编号幂等与按编号核实。

覆盖 INSERT 落行与操作记录、同号同内容重试回放、同号不同内容与不同操作者
拒绝、回放返回完成与报废后的当前记录、操作名 CHECK 只放行登记过的名字、
提交结果未知时凭编号核实、核实入口的可见范围与操作不匹配、同号并发不同
操作者后到者按幂等冲突收场。
"""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from src.config import LogConfig
from src.db.equipment_repo import EquipmentRepository
from src.db.operation_repo import OperationRepository
from src.errors import ConflictError, InvalidInputError, NotFoundError, OutcomeUnknownError
from src.logic.equipment_logic import EquipmentLogic
from src.models.contracts import Actor, EquipmentInput
from src.services.auth_service import AuthService
from src.services.equipment_service import EquipmentService, _payload_hash

MEMBER = Actor(account_id=1, role="member", member_id=10, coach_id=None)
MEMBER2 = Actor(account_id=7, role="member", member_id=11, coach_id=None)
ADMIN = Actor(account_id=5, role="admin", member_id=None, coach_id=None)
RECEPTIONIST = Actor(account_id=6, role="receptionist", member_id=None, coach_id=None)

REQUEST_ID = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"


@pytest.fixture
def equipment_request_env(initialized_mysql_database):
    """初始化两个会员、一个管理员与一个前台账号，返回 (engine, EquipmentLogic)。

    并发用例的两个线程用不同会员：账号行与会员档案行的锁都不互挡
    （见测试引擎的并发写法约定），器械行锁是被测的竞争面。
    """
    engine = initialized_mysql_database
    statements = [
        """INSERT INTO accounts (id, username, password_hash, role) VALUES
           (1, 'equipreq_member1', 'unused', 'member'),
           (5, 'equipreq_admin', 'unused', 'admin'),
           (6, 'equipreq_front', 'unused', 'receptionist'),
           (7, 'equipreq_member2', 'unused', 'member')""",
        "INSERT INTO members (id, name) VALUES "
        "(10, 'Equipreq member one'), (11, 'Equipreq member two')",
        """INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by)
           VALUES (1, 10, '2026-12-01 10:00:00', 5),
                  (7, 11, '2026-12-01 10:00:00', 5)""",
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
    return engine, EquipmentLogic(
        sessionmaker(bind=engine), EquipmentService(AuthService(log_config=LogConfig())),
    )


def _create(logic, asset_code="EQ-Q1", name="跑步机", location="一楼"):
    return logic.create_equipment(
        ADMIN, EquipmentInput(asset_code=asset_code, name=name, location=location),
    )


def _row(engine, statement, params=None):
    with engine.connect() as connection:
        return connection.execute(text(statement), params or {}).mappings().one()


def _scalar(engine, statement, params=None):
    with engine.connect() as connection:
        return connection.execute(text(statement), params or {}).scalar_one()


def _run_concurrent(work_a, work_b):
    """双线程同时开工；屏障与结果收集都带 60 秒超时，异常按 (状态, 值) 收集。"""
    barrier = threading.Barrier(2)

    def _run(work):
        barrier.wait(timeout=60)
        try:
            return ("ok", work())
        except Exception as exc:  # 用例内收集任意业务或数据库异常再分类断言
            return ("error", exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(_run, work_a), pool.submit(_run, work_b)]
        return [future.result(timeout=60) for future in futures]


# ===== 落行与操作记录 =====
def test_report_fault_writes_maintenance_and_operation_record(equipment_request_env):
    engine, logic = equipment_request_env
    created = _create(logic)

    view = logic.report_fault(MEMBER, created.id, "跑带异响", REQUEST_ID)

    assert view.equipment_id == created.id
    assert view.resolved_at is None and view.resolved_by is None
    assert view.operator_id == MEMBER.account_id
    assert _scalar(
        engine, "SELECT operator_id FROM maintenance_records WHERE id = :id", {"id": view.id},
    ) == MEMBER.account_id
    op = _row(engine,
              "SELECT actor_id, operation, payload_hash, result_id "
              "FROM operation_records WHERE request_id = :rid", {"rid": REQUEST_ID})
    assert (op.actor_id, op.operation, op.result_id) == (MEMBER.account_id, "report_fault", view.id)
    assert op.payload_hash == _payload_hash(created.id, "跑带异响")
    assert _scalar(
        engine, "SELECT status FROM equipment WHERE id = :id", {"id": created.id},
    ) == "maintenance"


def test_same_request_replays_without_second_write(equipment_request_env):
    engine, logic = equipment_request_env
    created = _create(logic)
    first = logic.report_fault(MEMBER, created.id, "跑带异响", REQUEST_ID)

    replayed = logic.report_fault(MEMBER, created.id, "  跑带异响  ", REQUEST_ID)

    # 描述去空白后的相同内容重放同一结果，维修记录与操作记录都不增加。
    assert replayed.id == first.id
    assert _scalar(engine, "SELECT COUNT(*) FROM maintenance_records") == 1
    assert _scalar(engine, "SELECT COUNT(*) FROM operation_records") == 1


def test_same_request_different_description_rejected(equipment_request_env):
    engine, logic = equipment_request_env
    created = _create(logic)
    logic.report_fault(MEMBER, created.id, "跑带异响", REQUEST_ID)

    with pytest.raises(ConflictError, match="该请求编号已用于其他内容"):
        logic.report_fault(MEMBER, created.id, "另一处故障", REQUEST_ID)

    assert _scalar(engine, "SELECT COUNT(*) FROM maintenance_records") == 1
    assert _scalar(engine, "SELECT COUNT(*) FROM operation_records") == 1


def test_same_request_different_actor_rejected(equipment_request_env):
    engine, logic = equipment_request_env
    created = _create(logic)
    first = logic.report_fault(MEMBER, created.id, "跑带异响", REQUEST_ID)

    with pytest.raises(ConflictError, match="该请求编号已用于其他内容"):
        logic.report_fault(MEMBER2, created.id, "跑带异响", REQUEST_ID)

    assert _scalar(engine, "SELECT COUNT(*) FROM maintenance_records") == 1
    assert _scalar(engine, "SELECT COUNT(*) FROM operation_records") == 1
    assert logic.get_fault_report_by_request(MEMBER, REQUEST_ID).id == first.id


def test_replay_returns_record_after_maintenance_finished_and_retire(equipment_request_env):
    engine, logic = equipment_request_env
    created = _create(logic)
    fault = logic.report_fault(MEMBER, created.id, "跑带异响", REQUEST_ID)
    logic.finish_maintenance(ADMIN, fault.id)
    logic.retire_equipment(ADMIN, created.id)

    replayed = logic.report_fault(MEMBER, created.id, "跑带异响", REQUEST_ID)

    # 同号重试回放原记录的当前视图：已完成的解决时刻如实展示，不重复写入。
    assert replayed.id == fault.id
    assert replayed.resolved_at is not None
    assert _scalar(engine, "SELECT COUNT(*) FROM maintenance_records") == 1


def test_operation_check_rejects_unregistered_name(equipment_request_env):
    """绕开服务直插未登记的操作名：CHECK 拒绝（MySQL 8 的 3819 归为 OperationalError）。"""
    engine, _logic_unused = equipment_request_env

    with pytest.raises((IntegrityError, OperationalError)):
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO operation_records (request_id, actor_id, operation, payload_hash, result_id) "
                "VALUES (:rid, :actor, 'nonsense', :hash, :result)"
            ), {"rid": str(uuid.uuid4()), "actor": ADMIN.account_id, "hash": "a" * 64, "result": 1})


# ===== 提交结果未知与核实 =====
class _FailingCommitSession:
    """首笔提交失败的会话代理：只拦 commit 制造提交结果未知，其余转发真实会话。"""

    def __init__(self, session):
        self._session = session
        self.fail_next_commit = True

    def __enter__(self):
        self._session.__enter__()
        return self

    def __exit__(self, exc_type, exc, tb):
        return self._session.__exit__(exc_type, exc, tb)

    def commit(self):
        if self.fail_next_commit:
            self.fail_next_commit = False
            raise SQLAlchemyError("提交被测试用例打断")
        return self._session.commit()

    def __getattr__(self, name):
        return getattr(self._session, name)


def test_verify_before_and_after_commit(equipment_request_env):
    engine, logic = equipment_request_env
    created = _create(logic)

    def failing_factory():
        return _FailingCommitSession(sessionmaker(bind=engine)())

    interrupted = EquipmentLogic(failing_factory, EquipmentService(AuthService(log_config=LogConfig())))
    with pytest.raises(OutcomeUnknownError) as ctx:
        interrupted.report_fault(MEMBER, created.id, "跑带异响", REQUEST_ID)

    # 提交结果未知时异常带请求编号与新维修记录编号；行已回滚，按编号核实查不到结果。
    assert ctx.value.request_id == REQUEST_ID
    assert ctx.value.record_id is not None
    assert _scalar(engine, "SELECT COUNT(*) FROM maintenance_records") == 0
    with pytest.raises(NotFoundError, match="该请求编号没有对应的报修结果"):
        logic.get_fault_report_by_request(MEMBER, REQUEST_ID)

    # 同一编号正常重提：报修成功，本人与管理员都能核实到当前视图。
    view = logic.report_fault(MEMBER, created.id, "跑带异响", REQUEST_ID)
    assert logic.get_fault_report_by_request(MEMBER, REQUEST_ID).id == view.id
    assert logic.get_fault_report_by_request(ADMIN, REQUEST_ID).id == view.id


def test_verify_visibility_and_operation_mismatch(equipment_request_env):
    engine, logic = equipment_request_env
    created = _create(logic)
    fault = logic.report_fault(MEMBER, created.id, "跑带异响", REQUEST_ID)

    # 其他会员与前台不可见：与没有记录同一句，不泄露他人请求的登记情况。
    for actor in (MEMBER2, RECEPTIONIST):
        with pytest.raises(NotFoundError, match="该请求编号没有对应的报修结果"):
            logic.get_fault_report_by_request(actor, REQUEST_ID)
    with pytest.raises(NotFoundError, match="该请求编号没有对应的报修结果"):
        logic.get_fault_report_by_request(MEMBER, str(uuid.uuid4()))

    # 编号对应其他操作：直插一条 create_member 的操作记录后按该编号核实。
    other_rid = str(uuid.uuid4())
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO operation_records (request_id, actor_id, operation, payload_hash, result_id) "
            "VALUES (:rid, :actor, 'create_member', :hash, :result)"
        ), {"rid": other_rid, "actor": MEMBER.account_id, "hash": "b" * 64, "result": fault.id})
    with pytest.raises(ConflictError, match="该请求编号对应其他操作"):
        logic.get_fault_report_by_request(MEMBER, other_rid)

    with pytest.raises(InvalidInputError, match="请求编号"):
        logic.get_fault_report_by_request(MEMBER, REQUEST_ID.upper())


# ===== 并发 =====
def test_concurrent_same_request_different_actors_loser_gets_idempotency_conflict(
    equipment_request_env, initialized_mysql_database, monkeypatch,
):
    """同一请求编号、不同会员并发报修同一器械：后到者以幂等冲突收场。

    被测路径：两个线程预查未命中后在 Barrier 会合；后到线程在进入器械行锁
    之前等一个 Event，先到线程写完操作记录后置位。后到线程随后阻塞在先到
    线程未提交的器械行锁上，取得锁后锁定复核命中胜者已提交的操作记录，
    按操作者不同抛幂等冲突，不按已被胜者改变的器械状态重新判定。
    变异点（去掉取得器械行锁之后的锁定复核）：后到线程落入业务检查，改以
    「这件器械已有未完成的维修，不能重复报修」收场，下方文案断言失败。
    """
    engine, logic = equipment_request_env
    created = _create(logic)

    precheck_missed = threading.Barrier(2)
    winner_wrote = threading.Event()
    role = threading.local()
    original_precheck = OperationRepository.get_by_request
    original_lock = EquipmentRepository.lock
    original_create = OperationRepository.create

    def precheck_then_meet(self, request_id):
        record = original_precheck(self, request_id)
        if record is None and not getattr(role, "met", False):
            role.met = True
            precheck_missed.wait(timeout=60)
        return record

    def lock_after_winner_wrote(self, equipment_id):
        if getattr(role, "late", False) and not winner_wrote.wait(timeout=15):
            raise AssertionError("先到线程未在限时内写入操作记录")
        return original_lock(self, equipment_id)

    def create_then_release(self, **kwargs):
        record = original_create(self, **kwargs)
        winner_wrote.set()
        return record

    monkeypatch.setattr(OperationRepository, "get_by_request", precheck_then_meet)
    monkeypatch.setattr(EquipmentRepository, "lock", lock_after_winner_wrote)
    monkeypatch.setattr(OperationRepository, "create", create_then_release)

    def attempt_first():
        return logic.report_fault(MEMBER, created.id, "跑带异响", REQUEST_ID)

    def attempt_second():
        role.late = True
        return logic.report_fault(MEMBER2, created.id, "跑带异响", REQUEST_ID)

    outcomes = _run_concurrent(attempt_first, attempt_second)
    views = [value for status, value in outcomes if status == "ok"]
    errors = [value for status, value in outcomes if status == "error"]
    assert len(views) == 1 and len(errors) == 1
    assert isinstance(errors[0], ConflictError)
    assert str(errors[0]) == "该请求编号已用于其他内容，请使用新的请求编号"

    assert _scalar(engine, "SELECT COUNT(*) FROM maintenance_records") == 1
    assert _scalar(
        engine, "SELECT COUNT(*) FROM operation_records WHERE request_id = :rid",
        {"rid": REQUEST_ID},
    ) == 1
    assert _scalar(
        engine, "SELECT status FROM equipment WHERE id = :id", {"id": created.id},
    ) == "maintenance"
    assert logic.get_fault_report_by_request(MEMBER, REQUEST_ID).id == views[0].id


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
