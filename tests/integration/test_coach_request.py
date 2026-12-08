"""在 MySQL 上验证教练建档的请求编号幂等与按编号核实。

覆盖 INSERT 落行与操作记录、同号同内容重试回放、同号不同内容与不同操作者拒绝、
操作名 CHECK 只放行登记过的名字、提交结果未知时凭编号核实、同号并发只落一名
教练（败者按操作者回放冲突）与不同编号并发在唯一索引间隙锁上互挡后由 1213
重试兜底（双方都成功）。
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
from src.db.operation_repo import OperationRepository
from src.errors import ConflictError, NotFoundError, OutcomeUnknownError
from src.logic.course_logic import CourseLogic
from src.models.contracts import Actor, CoachInput
from src.services.auth_service import AuthService
from src.services.coach_service import CoachService, _payload_hash

ADMIN = Actor(account_id=5, role="admin", member_id=None, coach_id=None)
ADMIN2 = Actor(account_id=7, role="admin", member_id=None, coach_id=None)

COACH_DATA = CoachInput(name="张教练", phone="13800000000")
OTHER_COACH_DATA = CoachInput(name="李教练", phone=None)

REQUEST_ID = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"


@pytest.fixture
def coach_request_env(initialized_mysql_database):
    """初始化两个无档案关联的管理员账号，返回 (engine, CourseLogic)。

    并发用例的两个线程用不同操作者（账号行锁与档案关联都不互挡，
    见测试引擎的并发写法约定）：管理员没有会员或教练档案关联。
    """
    engine = initialized_mysql_database
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id, username, password_hash, role) VALUES "
            "(5, 'coach_req_admin', 'unused', 'admin'), "
            "(7, 'coach_req_admin2', 'unused', 'admin')"
        ))
    return engine, _logic(engine)


def _logic(engine) -> CourseLogic:
    return CourseLogic(
        sessionmaker(bind=engine),
        _coach_service(),
        None,
        None,
    )


def _coach_service() -> CoachService:
    return CoachService(AuthService(log_config=LogConfig()))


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
def test_create_coach_writes_coach_and_operation_record(coach_request_env):
    engine, logic = coach_request_env

    view = logic.create_coach(ADMIN, COACH_DATA, REQUEST_ID)

    assert (view.name, view.phone, view.is_active) == ("张教练", "13800000000", True)
    row = _row(engine, "SELECT name, phone, is_active FROM coaches WHERE id = :id", {"id": view.id})
    assert (row.name, row.phone, bool(row.is_active)) == ("张教练", "13800000000", True)
    op = _row(engine,
              "SELECT actor_id, operation, payload_hash, result_id "
              "FROM operation_records WHERE request_id = :rid", {"rid": REQUEST_ID})
    assert (op.actor_id, op.operation, op.result_id) == (ADMIN.account_id, "create_coach", view.id)
    assert op.payload_hash == _payload_hash(COACH_DATA)


def test_same_request_replays_without_second_write(coach_request_env):
    engine, logic = coach_request_env
    first = logic.create_coach(ADMIN, COACH_DATA, REQUEST_ID)

    replayed = logic.create_coach(ADMIN, CoachInput(name="  张教练  ", phone=" 13800000000 "), REQUEST_ID)

    # 归一化后的相同内容重放同一结果，教练与操作记录都不增加。
    assert replayed.id == first.id
    assert _scalar(engine, "SELECT COUNT(*) FROM coaches") == 1
    assert _scalar(engine, "SELECT COUNT(*) FROM operation_records") == 1


def test_same_request_different_payload_rejected(coach_request_env):
    engine, logic = coach_request_env
    first = logic.create_coach(ADMIN, COACH_DATA, REQUEST_ID)

    with pytest.raises(ConflictError, match="该请求编号已用于其他内容"):
        logic.create_coach(ADMIN, OTHER_COACH_DATA, REQUEST_ID)

    assert _scalar(engine, "SELECT COUNT(*) FROM coaches") == 1
    assert _scalar(engine, "SELECT COUNT(*) FROM operation_records") == 1
    assert logic.get_coach_by_request(ADMIN, REQUEST_ID).id == first.id


def test_same_request_different_actor_rejected(coach_request_env):
    engine, logic = coach_request_env
    first = logic.create_coach(ADMIN, COACH_DATA, REQUEST_ID)

    with pytest.raises(ConflictError, match="该请求编号已用于其他内容"):
        logic.create_coach(ADMIN2, COACH_DATA, REQUEST_ID)

    assert _scalar(engine, "SELECT COUNT(*) FROM coaches") == 1
    assert _scalar(engine, "SELECT COUNT(*) FROM operation_records") == 1
    assert logic.get_coach_by_request(ADMIN, REQUEST_ID).id == first.id


def test_operation_check_rejects_unregistered_name(coach_request_env):
    """绕开服务直插未登记的操作名：CHECK 拒绝（MySQL 8 的 3819 归为 OperationalError）。"""
    engine, _logic_unused = coach_request_env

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


def test_verify_before_and_after_commit(coach_request_env):
    engine, logic = coach_request_env

    def failing_factory():
        return _FailingCommitSession(sessionmaker(bind=engine)())

    interrupted = CourseLogic(failing_factory, _coach_service(), None, None)
    with pytest.raises(OutcomeUnknownError) as ctx:
        interrupted.create_coach(ADMIN, COACH_DATA, REQUEST_ID)

    # 提交结果未知时异常带请求编号与新教练编号；行已回滚，按编号核实查不到结果。
    assert ctx.exception.request_id == REQUEST_ID
    assert ctx.exception.record_id is not None
    assert _scalar(engine, "SELECT COUNT(*) FROM coaches") == 0
    with pytest.raises(NotFoundError, match="该请求编号没有对应的教练建档结果"):
        logic.get_coach_by_request(ADMIN, REQUEST_ID)

    # 同一编号正常重提：立档成功，核实返回当前视图。
    view = logic.create_coach(ADMIN, COACH_DATA, REQUEST_ID)
    assert logic.get_coach_by_request(ADMIN, REQUEST_ID).id == view.id
    assert logic.get_coach_by_request(ADMIN2, REQUEST_ID).id == view.id


# ===== 并发 =====
def test_concurrent_same_request_single_coach_loser_conflicts(
    coach_request_env, initialized_mysql_database, monkeypatch,
):
    """同一请求编号的两路并发建档只落一名教练，后到者按操作者不同回放冲突。

    两个线程用不同管理员（账号与档案关联都不互挡）。固定窗口照销售单元的
    同编号用例：两线程预查未命中后在 Barrier 会合；败者线程在进入锁定复核
    之前等一个 Event，胜者线程包装 OperationRepository.create、真调用返回后
    置位该 Event。这样败者的 FOR UPDATE 阻塞在胜者未提交的行上，胜者提交后
    败者读到记录，回放核对因操作者不同抛 ConflictError。
    变异点一（去掉 _replay_create 的三项冲突核对）：败者拿到记录后直接按
    result_id 读教练行——回放里的一致性读沿用等锁前的快照，读不到胜者提交
    的教练行，败者改以 StorageError("原请求的教练档案不存在，无法重放结果")
    收场，「恰好一个线程返回视图」的断言失败。变异点二（去掉 1213 重试）：
    本用例的固定窗口不经过 1213，重试开关的守护由不同编号的死锁用例核对。
    """
    engine, logic = coach_request_env

    precheck_missed = threading.Barrier(2)
    loser_may_recheck = threading.Event()
    role = threading.local()
    original_precheck = OperationRepository.get_by_request
    original_recheck = OperationRepository.get_by_request_for_update
    original_create = OperationRepository.create

    def precheck_then_meet(self, request_id):
        record = original_precheck(self, request_id)
        if record is None and not getattr(role, "met", False):
            role.met = True
            precheck_missed.wait(timeout=60)
        return record

    def recheck_after_winner_wrote(self, request_id):
        if getattr(role, "loser", False) and not loser_may_recheck.wait(timeout=15):
            raise AssertionError("胜者未在限时内写入操作记录")
        return original_recheck(self, request_id)

    def create_then_release_loser(self, **kwargs):
        record = original_create(self, **kwargs)
        loser_may_recheck.set()
        return record

    monkeypatch.setattr(OperationRepository, "get_by_request", precheck_then_meet)
    monkeypatch.setattr(OperationRepository, "get_by_request_for_update", recheck_after_winner_wrote)
    monkeypatch.setattr(OperationRepository, "create", create_then_release_loser)

    def attempt_first():
        return logic.create_coach(ADMIN, COACH_DATA, REQUEST_ID)

    def attempt_second():
        role.loser = True
        return logic.create_coach(ADMIN2, COACH_DATA, REQUEST_ID)

    outcomes = _run_concurrent(attempt_first, attempt_second)
    views = [value for status, value in outcomes if status == "ok"]
    errors = [value for status, value in outcomes if status == "error"]
    assert len(views) == 1 and len(errors) == 1
    assert isinstance(errors[0], ConflictError)
    assert str(errors[0]) == "该请求编号已用于其他内容，请使用新的请求编号"

    assert _scalar(engine, "SELECT COUNT(*) FROM coaches") == 1
    assert _scalar(engine, "SELECT COUNT(*) FROM operation_records WHERE request_id = :rid",
                   {"rid": REQUEST_ID}) == 1
    # 核实返回胜者视图；非原操作者的管理员也能核实（admin 口径）。
    assert logic.get_coach_by_request(ADMIN, REQUEST_ID).id == views[0].id
    assert logic.get_coach_by_request(ADMIN2, REQUEST_ID).id == views[0].id


def test_concurrent_different_requests_deadlock_retries_both_succeed(
    coach_request_env, initialized_mysql_database, monkeypatch,
):
    """不同请求编号的并发建档在唯一索引间隙锁上互挡，1213 回滚一方重试后双方成功。

    两个线程用不同管理员与不同请求编号；第二个 Barrier 固定在锁定复核之后、
    插入之前会合：两个事务都过复核、都在 uq_operation_request 的间隙上持有
    间隙锁，随后的插入落入对方间隙互相等待成环，MySQL 以 1213 回滚其一。
    被回滚的一方带同一请求编号开新会话重走（预查、锁定复核都在内）：两个
    编号不同，败者的预查与锁定复核都查不到胜者的记录，照常插入自己的教练
    行与操作记录；换成同编号时这一步会读到胜者已提交的记录并回放（见上一
    条用例）。胜者的编号被调用 1 次、败者的编号经重试共 2 次，包装
    CoachService.create_coach 按次计数，两个编号的出现次数排序后是 [1, 2]。
    重试可能再与胜者收尾的事务重叠，因此同一线程第二次及以后取会话前等对
    方线程结束（照排课并发用例的节拍）。
    变异点（去掉 _create_coach_once 的 1213 重试开关）：被回滚一方不再重试，
    以 StorageError("保存教练档案失败") 从收结果处抛出，「无异常外溢」的
    断言失败；间歇窗口下也可能双方都被回滚，结局同样是 StorageError。
    """
    engine, logic = coach_request_env
    request_id_a = str(uuid.uuid4())
    request_id_b = str(uuid.uuid4())

    # 首次尝试在锁定复核之后会合；重试走同一包装，但只等一次。
    holding_gap = threading.Barrier(2)
    waited = threading.local()
    original_recheck = OperationRepository.get_by_request_for_update

    def recheck_then_wait(self, request_id):
        record = original_recheck(self, request_id)
        if record is None and not getattr(waited, "done", False):
            waited.done = True
            holding_gap.wait(timeout=60)
        return record

    monkeypatch.setattr(OperationRepository, "get_by_request_for_update", recheck_then_wait)

    # 计数口径：1213 重试发生在 Logic 内部，包装服务层入口按尝试次数计数。
    attempts_lock = threading.Lock()
    attempt_counts: list[str] = []
    original_service_create = CoachService.create_coach

    def counted_create(self, session, actor, data, request_id):
        with attempts_lock:
            attempt_counts.append(request_id)
        return original_service_create(self, session, actor, data, request_id)

    monkeypatch.setattr(CoachService, "create_coach", counted_create)

    # 给重试加节拍：任一线程结束时置位；同一线程第二次及以后取会话前等对方结束。
    finished = threading.Event()
    attempts = threading.local()

    def gated_logic() -> CourseLogic:
        factory = sessionmaker(bind=engine)

        def gated():
            if getattr(attempts, "count", 0) >= 1 and not finished.wait(timeout=60):
                raise AssertionError("另一线程未在限时内结束")
            attempts.count = getattr(attempts, "count", 0) + 1
            return factory()

        return CourseLogic(gated, _coach_service(), None, None)

    def attempt_a():
        try:
            return gated_logic().create_coach(ADMIN, COACH_DATA, request_id_a)
        finally:
            finished.set()

    def attempt_b():
        try:
            return gated_logic().create_coach(ADMIN2, COACH_DATA, request_id_b)
        finally:
            finished.set()

    outcomes = _run_concurrent(attempt_a, attempt_b)
    assert [status for status, _ in outcomes] == ["ok", "ok"]  # 无异常外溢
    view_a, view_b = (value for _, value in outcomes)
    assert view_a.id != view_b.id
    assert _scalar(engine, "SELECT COUNT(*) FROM coaches") == 2
    # 重试只发生一次：两个编号的尝试次数合计 3 次，各自出现次数排序后是 [1, 2]。
    assert len(attempt_counts) == 3
    assert sorted(attempt_counts.count(rid) for rid in (request_id_a, request_id_b)) == [1, 2]
    for request_id, actor, view in ((request_id_a, ADMIN, view_a), (request_id_b, ADMIN2, view_b)):
        record = _row(engine, "SELECT operation, result_id FROM operation_records "
                              "WHERE request_id = :rid", {"rid": request_id})
        assert (record.operation, record.result_id) == ("create_coach", view.id)
        assert logic.get_coach_by_request(actor, request_id).id == view.id


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
