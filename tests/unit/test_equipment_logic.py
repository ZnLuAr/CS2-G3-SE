"""器械用例层隔离回归：异常映射、请求编号幂等、死锁重试、日志时机与提交未知编号。"""

from contextlib import nullcontext
from datetime import datetime, timezone
from unittest.mock import Mock, call

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

from src.errors import ConflictError, InvalidInputError, OutcomeUnknownError, StorageError
from src.logic.equipment_logic import EquipmentLogic
from src.models.contracts import (
    Actor, EquipmentInput, EquipmentQuery, EquipmentUpdateInput, EquipmentView,
    MaintenanceView, PageRequest,
)
from src.services.equipment_service import EquipmentService

MEMBER = Actor(account_id=1, role="member", member_id=10, coach_id=None)
ADMIN = Actor(account_id=5, role="admin", member_id=None, coach_id=None)
NOW = datetime(2026, 12, 6, 8, 0, 0, tzinfo=timezone.utc)
REQUEST_ID = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"

EQUIPMENT_VIEW = EquipmentView(
    id=7, asset_code="EQ-1", name="跑步机", location="一楼", status="available",
    created_at=NOW, updated_at=NOW,
)
MAINTENANCE_VIEW = MaintenanceView(
    id=30, equipment_id=7, description="跑带异响", reported_at=NOW,
    resolved_at=None, operator_id=1, resolved_by=None,
)


def equipment_input():
    return EquipmentInput(asset_code="EQ-1", name="跑步机", location="一楼")


@pytest.fixture
def logic_parts(monkeypatch):
    session = Mock()
    factory = Mock(return_value=nullcontext(session))
    service = Mock(spec=EquipmentService)
    logic = EquipmentLogic(factory, service)
    logged = []
    monkeypatch.setattr(
        "src.logic.equipment_logic.log_success",
        lambda operation, **event: logged.append((operation, event)),
    )
    request_logged = []
    monkeypatch.setattr(
        "src.logic.equipment_logic.log_event",
        lambda level, **event: request_logged.append(event),
    )
    return logic, factory, service, session, logged, request_logged


def test_create_maps_duplicate_asset_key_to_conflict(logic_parts):
    logic, factory, service, _, _, _request = logic_parts
    service.create_equipment.side_effect = IntegrityError(
        "INSERT", {}, Exception(1062, "duplicate"),
    )
    with pytest.raises(ConflictError, match="资产编号已存在"):
        logic.create_equipment(ADMIN, equipment_input())
    assert service.create_equipment.call_count == 1


def test_create_maps_other_integrity_errors_to_storage(logic_parts):
    logic, _, service, _, _, _request = logic_parts
    service.create_equipment.side_effect = IntegrityError(
        "INSERT", {}, Exception(1452, "foreign key"),
    )
    with pytest.raises(StorageError, match="保存器械失败"):
        logic.create_equipment(ADMIN, equipment_input())
    assert service.create_equipment.call_count == 1


@pytest.mark.parametrize("method,args,message", [
    ("create_equipment", (ADMIN, equipment_input()), "保存器械失败"),
    ("get_equipment", (MEMBER, 7), "查询器械失败"),
    ("list_equipment", (MEMBER, EquipmentQuery()), "查询器械列表失败"),
    ("update_equipment", (ADMIN, 7, EquipmentUpdateInput(name="名", location="位")), "保存器械资料失败"),
    ("report_fault", (MEMBER, 7, "跑带异响", REQUEST_ID), "登记报修失败"),
    ("finish_maintenance", (ADMIN, 30), "完成维修失败"),
    ("retire_equipment", (ADMIN, 7), "报废器械失败"),
    ("list_maintenance", (ADMIN, 7, PageRequest()), "查询维修历史失败"),
])
def test_sqlalchemy_errors_map_to_storage_without_retry(logic_parts, method, args, message):
    logic, factory, service, session, _, _request = logic_parts
    service_method = getattr(service, method)
    service_method.side_effect = SQLAlchemyError("connection lost")
    with pytest.raises(StorageError, match=message):
        getattr(logic, method)(*args)
    assert service_method.call_count == 1
    session.rollback.assert_called_once_with()
    session.commit.assert_not_called()


@pytest.mark.parametrize("method,args,operation,result_id", [
    ("create_equipment", (ADMIN, equipment_input()), "equipment.create", EQUIPMENT_VIEW.id),
    ("update_equipment", (ADMIN, 7, EquipmentUpdateInput(name="名", location="位")), "equipment.update", 7),
    ("finish_maintenance", (ADMIN, 30), "equipment.finish_maintenance", 30),
    ("retire_equipment", (ADMIN, 7), "equipment.retire", 7),
])
def test_success_logging_after_commit(logic_parts, method, args, operation, result_id):
    logic, _, service, session, logged, request_logged = logic_parts
    results = {
        "create_equipment": EQUIPMENT_VIEW, "update_equipment": EQUIPMENT_VIEW,
        "finish_maintenance": MAINTENANCE_VIEW, "retire_equipment": EQUIPMENT_VIEW,
    }
    getattr(service, method).return_value = results[method]
    view = getattr(logic, method)(*args)
    assert view is results[method]
    session.commit.assert_called_once_with()
    assert logged == [(operation, {"actor_id": args[0].account_id, "result_id": result_id})]


@pytest.mark.parametrize("method,args", [
    ("get_equipment", (MEMBER, 7)),
    ("list_equipment", (MEMBER, EquipmentQuery())),
    ("list_maintenance", (ADMIN, 7, PageRequest())),
])
def test_query_entries_do_not_log_success(logic_parts, method, args):
    logic, _, service, session, logged, request_logged = logic_parts
    getattr(logic, method)(*args)
    assert logged == []
    session.commit.assert_called_once_with()


def test_log_failure_does_not_affect_return_value(monkeypatch, capsys):
    session = Mock()
    factory = Mock(return_value=nullcontext(session))
    service = Mock(spec=EquipmentService)
    service.create_equipment.return_value = EQUIPMENT_VIEW

    def fail_after_commit(level, **event):
        session.commit.assert_called_once_with()
        raise OSError("log writer unavailable")

    # log_success 合同：日志故障不抛出、只向标准错误输出提示，不改变已提交业务。
    monkeypatch.setattr("src.logging.events.log_event", fail_after_commit)
    view = EquipmentLogic(factory, service).create_equipment(ADMIN, equipment_input())
    assert view is EQUIPMENT_VIEW
    assert "操作日志记录失败" in capsys.readouterr().err


@pytest.mark.parametrize("method,args,record_id", [
    ("update_equipment", (ADMIN, 7, EquipmentUpdateInput(name="名", location="位")), 7),
    ("finish_maintenance", (ADMIN, 30), 30),
    ("retire_equipment", (ADMIN, 7), 7),
])
def test_unknown_commit_carries_record_id(method, args, record_id):
    session = Mock()
    session.commit.side_effect = SQLAlchemyError("connection lost")
    factory = Mock(return_value=nullcontext(session))
    service = Mock(spec=EquipmentService)
    results = {
        "update_equipment": EQUIPMENT_VIEW, "finish_maintenance": MAINTENANCE_VIEW,
        "retire_equipment": EQUIPMENT_VIEW,
    }
    getattr(service, method).return_value = results[method]
    with pytest.raises(OutcomeUnknownError) as error:
        getattr(EquipmentLogic(factory, service), method)(*args)
    assert error.value.record_id == record_id


# 服务在提交前就返回含主键的结果；create_equipment 的事务不预带编号，
# 提交未知时由用例层把结果里的主键补到异常上；report_fault 的事务带请求编号。


@pytest.mark.parametrize("method,args,result", [
    ("create_equipment", (ADMIN, equipment_input()), EQUIPMENT_VIEW),
])
def test_generated_records_carry_id_on_unknown_commit(logic_parts, method, args, result):
    logic, _, service, session, logged, request_logged = logic_parts
    session.commit.side_effect = SQLAlchemyError("connection lost")
    getattr(service, method).return_value = result
    with pytest.raises(OutcomeUnknownError) as error:
        getattr(logic, method)(*args)
    assert error.value.record_id == result.id
    assert logged == []


# ---- report_fault 的请求编号幂等 ----


def test_report_fault_success_passes_request_id_and_logs_with_it(logic_parts, monkeypatch):
    """成功路径：服务收到规范化编号，事务带请求编号，成功日志带请求编号。"""
    logic, _, service, session, logged, request_logged = logic_parts
    service.report_fault.return_value = MAINTENANCE_VIEW
    from src.db.connection import transaction as original_transaction

    transaction_kwargs = []

    def spying_transaction(session, **kwargs):
        transaction_kwargs.append(kwargs)
        return original_transaction(session, **kwargs)

    monkeypatch.setattr("src.logic.equipment_logic.transaction", spying_transaction)
    view = logic.report_fault(MEMBER, 7, "  跑带异响  ", REQUEST_ID)
    assert view is MAINTENANCE_VIEW
    service.report_fault.assert_called_once_with(session, MEMBER, 7, "  跑带异响  ", REQUEST_ID)
    assert transaction_kwargs == [{"request_id": REQUEST_ID}]
    session.commit.assert_called_once_with()
    assert logged == []
    assert request_logged == [{
        "operation": "equipment.report_fault", "outcome": "success",
        "actor_id": MEMBER.account_id, "request_id": REQUEST_ID,
        "result_id": MAINTENANCE_VIEW.id,
    }]


def _duplicate_key():
    return IntegrityError("INSERT", {}, Exception(1062, "duplicate"))


def test_report_fault_duplicate_key_replays_in_new_transaction(logic_parts):
    """后到者撞请求编号唯一约束：换新事务在同一编号上回放胜者结果。"""
    logic, _, service, _, _, _ = logic_parts
    service.report_fault.side_effect = [_duplicate_key(), MAINTENANCE_VIEW]
    view = logic.report_fault(MEMBER, 7, "跑带异响", REQUEST_ID)
    assert view is MAINTENANCE_VIEW
    assert service.report_fault.call_count == 2


def test_report_fault_second_duplicate_key_raises_storage(logic_parts):
    """回放后仍撞唯一约束：不再重试，按并发冲突映射为 StorageError。"""
    logic, _, service, _, _, _ = logic_parts
    service.report_fault.side_effect = [_duplicate_key(), _duplicate_key()]
    with pytest.raises(StorageError, match="同一请求编号并发提交"):
        logic.report_fault(MEMBER, 7, "跑带异响", REQUEST_ID)
    assert service.report_fault.call_count == 2


def test_report_fault_other_integrity_error_maps_to_storage(logic_parts):
    """非唯一约束的完整性错误不重试，直接映射为 StorageError。"""
    logic, _, service, _, _, _ = logic_parts
    service.report_fault.side_effect = IntegrityError("INSERT", {}, Exception(1452, "foreign key"))
    with pytest.raises(StorageError, match="登记报修失败"):
        logic.report_fault(MEMBER, 7, "跑带异响", REQUEST_ID)
    assert service.report_fault.call_count == 1


def test_report_fault_unknown_commit_carries_request_and_record_id(logic_parts):
    """提交结果未知：异常保留请求编号，并回填服务返回的维修记录编号。"""
    logic, _, service, session, logged, request_logged = logic_parts
    session.commit.side_effect = SQLAlchemyError("connection lost")
    service.report_fault.return_value = MAINTENANCE_VIEW
    with pytest.raises(OutcomeUnknownError) as error:
        logic.report_fault(MEMBER, 7, "跑带异响", REQUEST_ID)
    assert error.value.request_id == REQUEST_ID
    assert error.value.record_id == MAINTENANCE_VIEW.id
    assert logged == []
    assert request_logged == []


@pytest.mark.parametrize("request_id", [REQUEST_ID.upper(), "not-a-uuid", "", 123, None])
def test_report_fault_rejects_malformed_request_id_before_session(logic_parts, request_id):
    logic, factory, service, _, _, _ = logic_parts
    with pytest.raises(InvalidInputError, match="请求编号"):
        logic.report_fault(MEMBER, 7, "跑带异响", request_id)
    factory.assert_not_called()
    service.report_fault.assert_not_called()


# ---- get_fault_report_by_request ----


def test_get_fault_report_by_request_passes_canonical_id(logic_parts):
    logic, _, service, session, logged, _ = logic_parts
    service.get_fault_report_by_request.return_value = MAINTENANCE_VIEW
    view = logic.get_fault_report_by_request(MEMBER, REQUEST_ID)
    assert view is MAINTENANCE_VIEW
    service.get_fault_report_by_request.assert_called_once_with(session, MEMBER, REQUEST_ID)
    session.commit.assert_called_once_with()
    assert logged == []


def test_get_fault_report_by_request_maps_database_error(logic_parts):
    logic, _, service, _, _, _ = logic_parts
    service.get_fault_report_by_request.side_effect = SQLAlchemyError("connection lost")
    with pytest.raises(StorageError, match="查询报修结果失败"):
        logic.get_fault_report_by_request(MEMBER, REQUEST_ID)


def _deadlock():
    return OperationalError("INSERT", {}, Exception(1213, "Deadlock found when trying to get lock"))


def test_report_fault_retries_once_on_deadlock_and_logs_once(logic_parts):
    logic, _, service, session, logged, request_logged = logic_parts
    service.report_fault.side_effect = [_deadlock(), MAINTENANCE_VIEW]
    view = logic.report_fault(MEMBER, 7, "跑带异响", REQUEST_ID)
    assert view is MAINTENANCE_VIEW
    assert service.report_fault.call_count == 2
    # 重试后的成功只记一次带请求编号的操作日志，重试前的回滚不记成功。
    assert logged == []
    assert request_logged == [{
        "operation": "equipment.report_fault", "outcome": "success",
        "actor_id": MEMBER.account_id, "request_id": REQUEST_ID,
        "result_id": MAINTENANCE_VIEW.id,
    }]


def test_report_fault_maps_deadlock_to_storage_after_retry(logic_parts):
    logic, _, service, _, logged, _ = logic_parts
    service.report_fault.side_effect = [_deadlock(), _deadlock()]
    with pytest.raises(StorageError, match="登记报修失败"):
        logic.report_fault(MEMBER, 7, "跑带异响", REQUEST_ID)
    assert service.report_fault.call_count == 2
    assert logged == []


def test_report_fault_does_not_retry_other_operational_errors(logic_parts):
    logic, _, service, session, _, _request = logic_parts
    service.report_fault.side_effect = OperationalError(
        "INSERT", {}, Exception(2003, "Can't connect to MySQL server"),
    )
    with pytest.raises(StorageError, match="登记报修失败"):
        logic.report_fault(MEMBER, 7, "跑带异响", REQUEST_ID)
    assert service.report_fault.call_count == 1
