"""器械用例层隔离回归：异常映射、日志时机与提交未知编号。"""

from contextlib import nullcontext
from datetime import datetime, timezone
from unittest.mock import Mock, call

import pytest
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from src.errors import ConflictError, OutcomeUnknownError, StorageError
from src.logic.equipment_logic import EquipmentLogic
from src.models.contracts import (
    Actor, EquipmentInput, EquipmentQuery, EquipmentUpdateInput, EquipmentView,
    MaintenanceView, PageRequest,
)
from src.services.equipment_service import EquipmentService

MEMBER = Actor(account_id=1, role="member", member_id=10, coach_id=None)
ADMIN = Actor(account_id=5, role="admin", member_id=None, coach_id=None)
NOW = datetime(2026, 12, 6, 8, 0, 0, tzinfo=timezone.utc)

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
    return logic, factory, service, session, logged


def test_create_maps_duplicate_asset_key_to_conflict(logic_parts):
    logic, factory, service, _, _ = logic_parts
    service.create_equipment.side_effect = IntegrityError(
        "INSERT", {}, Exception(1062, "duplicate"),
    )
    with pytest.raises(ConflictError, match="资产编号已存在"):
        logic.create_equipment(ADMIN, equipment_input())
    assert service.create_equipment.call_count == 1


def test_create_maps_other_integrity_errors_to_storage(logic_parts):
    logic, _, service, _, _ = logic_parts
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
    ("report_fault", (MEMBER, 7, "跑带异响"), "登记报修失败"),
    ("finish_maintenance", (ADMIN, 30), "完成维修失败"),
    ("retire_equipment", (ADMIN, 7), "报废器械失败"),
    ("list_maintenance", (ADMIN, 7, PageRequest()), "查询维修历史失败"),
])
def test_sqlalchemy_errors_map_to_storage_without_retry(logic_parts, method, args, message):
    logic, factory, service, session, _ = logic_parts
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
    ("report_fault", (MEMBER, 7, "跑带异响"), "equipment.report_fault", MAINTENANCE_VIEW.id),
    ("finish_maintenance", (ADMIN, 30), "equipment.finish_maintenance", 30),
    ("retire_equipment", (ADMIN, 7), "equipment.retire", 7),
])
def test_success_logging_after_commit(logic_parts, method, args, operation, result_id):
    logic, _, service, session, logged = logic_parts
    results = {
        "create_equipment": EQUIPMENT_VIEW, "update_equipment": EQUIPMENT_VIEW,
        "report_fault": MAINTENANCE_VIEW, "finish_maintenance": MAINTENANCE_VIEW,
        "retire_equipment": EQUIPMENT_VIEW,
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
    logic, _, service, session, logged = logic_parts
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
