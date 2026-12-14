"""器械服务隔离回归：输入校验、权限矩阵、状态机、锁定顺序与报修请求编号幂等。"""

import hashlib
import json
from datetime import datetime, timezone
from unittest.mock import Mock, call

import pytest
from sqlalchemy.orm import Session

from src.errors import (
    ConflictError, InvalidInputError, InvalidState, NotFoundError, PermissionDenied, StorageError,
)
from src.models.contracts import (
    Actor, EquipmentInput, EquipmentQuery, EquipmentUpdateInput, EquipmentView,
    MaintenanceView, PageRequest,
)
from src.models.operation import OperationRecord
from src.services.auth_service import AuthService
from src.services.equipment_service import EquipmentService, _payload_hash

MEMBER = Actor(account_id=1, role="member", member_id=10, coach_id=None)
OTHER_MEMBER = Actor(account_id=9, role="member", member_id=None, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=20)
ADMIN = Actor(account_id=5, role="admin", member_id=None, coach_id=None)
RECEPTIONIST = Actor(account_id=6, role="receptionist", member_id=None, coach_id=None)
NOW = datetime(2026, 12, 6, 8, 0, 0, tzinfo=timezone.utc)
REQUEST_ID = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"


def equipment_input(**overrides):
    values = {"asset_code": "EQ-1", "name": "跑步机", "location": "一楼", **overrides}
    return EquipmentInput(**values)


def equipment_view(status="available"):
    return EquipmentView(
        id=7, asset_code="EQ-1", name="跑步机", location="一楼", status=status,
        created_at=NOW, updated_at=NOW,
    )


def maintenance_view(equipment_id=7, resolved_at=None):
    return MaintenanceView(
        id=30, equipment_id=equipment_id, description="跑带异响", reported_at=NOW,
        resolved_at=resolved_at, operator_id=MEMBER.account_id,
        resolved_by=None if resolved_at is None else ADMIN.account_id,
    )


def operation_record(**overrides):
    values = {
        "id": 1,
        "request_id": REQUEST_ID,
        "actor_id": MEMBER.account_id,
        "operation": "report_fault",
        "payload_hash": _payload_hash(7, "跑带异响"),
        "result_id": 30,
        "created_at": NOW,
    }
    values.update(overrides)
    return OperationRecord(**values)


@pytest.fixture
def repositories(monkeypatch):
    # 三个仓储替身挂到同一父替身：跨仓储的锁序断言用 parent.mock_calls 这份
    # 统一的有序调用列表；几个替身各自的 mock_calls 索引互不相干，拼不出先后。
    parent = Mock()
    equipment = parent.equipment
    maintenance = parent.maintenance
    operations = parent.operations
    # 预查与锁定复核默认未命中，走首次报修路径；用例按需覆盖为命中。
    operations.get_by_request.return_value = None
    operations.get_by_request_for_update.return_value = None
    monkeypatch.setattr(
        "src.services.equipment_service.EquipmentRepository",
        Mock(return_value=equipment),
    )
    monkeypatch.setattr(
        "src.services.equipment_service.MaintenanceRepository",
        Mock(return_value=maintenance),
    )
    monkeypatch.setattr(
        "src.services.equipment_service.OperationRepository",
        Mock(return_value=operations),
    )
    return equipment, maintenance, operations, parent


@pytest.fixture
def auth():
    auth = Mock(spec=AuthService)
    auth.verify_actor.side_effect = lambda session, actor: actor
    return auth


def _service(auth) -> EquipmentService:
    return EquipmentService(auth)


# ---- create_equipment ----


@pytest.mark.parametrize("actor", [MEMBER, COACH, RECEPTIONIST])
def test_create_requires_admin(repositories, auth, actor):
    with pytest.raises(PermissionDenied, match="仅管理员可以录入器械"):
        _service(auth).create_equipment(Mock(spec=Session), actor, equipment_input())
    assert not repositories[0].mock_calls


@pytest.mark.parametrize("overrides,label", [
    ({"asset_code": "  "}, "资产编号"),
    ({"asset_code": "E" * 51}, "资产编号"),
    ({"asset_code": None}, "资产编号"),
    ({"name": ""}, "名称"),
    ({"name": "名" * 101}, "名称"),
    ({"location": ""}, "位置"),
    ({"location": "位" * 101}, "位置"),
])
def test_create_rejects_blank_and_overlong_fields(repositories, auth, overrides, label):
    with pytest.raises(InvalidInputError, match=label):
        _service(auth).create_equipment(Mock(spec=Session), ADMIN, equipment_input(**overrides))
    assert not repositories[0].mock_calls


def test_create_normalizes_and_persists_normalized_input(repositories, auth):
    equipment, _, _operations, _witness = repositories
    view = equipment_view()
    equipment.create.return_value = view
    result = _service(auth).create_equipment(
        Mock(spec=Session), ADMIN, equipment_input(asset_code="  EQ-1  ", name=" 跑步机 "),
    )
    assert result is view
    submitted = equipment.create.call_args[0][0]
    assert (submitted.asset_code, submitted.name, submitted.location) == ("EQ-1", "跑步机", "一楼")


def test_create_rejects_non_equipment_input(repositories, auth):
    with pytest.raises(InvalidInputError):
        _service(auth).create_equipment(Mock(spec=Session), ADMIN, object())
    assert not repositories[0].mock_calls


# ---- get_equipment / list_equipment ----


@pytest.mark.parametrize("actor", [MEMBER, COACH, RECEPTIONIST, ADMIN])
def test_get_available_to_all_roles(repositories, auth, actor):
    equipment, _, _operations, _witness = repositories
    view = equipment_view()
    equipment.get.return_value = view
    assert _service(auth).get_equipment(Mock(spec=Session), actor, 7) is view
    equipment.get.assert_called_once_with(7)


def test_get_missing_raises_not_found(repositories, auth):
    equipment, _, _operations, _witness = repositories
    equipment.get.return_value = None
    with pytest.raises(NotFoundError, match="器械不存在"):
        _service(auth).get_equipment(Mock(spec=Session), MEMBER, 99)


def test_list_passes_filters_and_paging(repositories, auth):
    equipment, _, _operations, _witness = repositories
    equipment.list.return_value = Mock()
    query = EquipmentQuery(keyword="跑步", status="maintenance")
    _service(auth).list_equipment(Mock(spec=Session), COACH, query)
    submitted = equipment.list.call_args[0][0]
    assert (submitted.keyword, submitted.status) == ("跑步", "maintenance")


@pytest.mark.parametrize("query,message", [
    (EquipmentQuery(status="broken"), "状态筛选"),
    (EquipmentQuery(status=[]), "状态筛选"),
    (EquipmentQuery(paging=None), "器械查询格式不正确"),
    (EquipmentQuery(paging=PageRequest(page=0)), "页码"),
    (EquipmentQuery(paging=PageRequest(page_size=101)), "页码"),
    (EquipmentQuery(keyword="关" * 101), "查询关键词最多 100 字"),
    (EquipmentQuery(keyword=None), "查询关键词必须是文本"),
])
def test_list_validates_query_and_passes_filters(repositories, auth, query, message):
    with pytest.raises(InvalidInputError, match=message):
        _service(auth).list_equipment(Mock(spec=Session), MEMBER, query)
    assert not repositories[0].mock_calls


def test_list_accepts_blank_keyword_without_filter(repositories, auth):
    equipment, _, _operations, _witness = repositories
    equipment.list.return_value = Mock()
    _service(auth).list_equipment(Mock(spec=Session), MEMBER, EquipmentQuery(keyword="  "))
    submitted = equipment.list.call_args[0][0]
    assert submitted.keyword == ""


# ---- update_equipment ----


def test_update_changes_only_name_and_location(repositories, auth):
    equipment, maintenance, _operations, _witness = repositories
    equipment.get.return_value = equipment_view()
    equipment.update.return_value = equipment_view()
    _service(auth).update_equipment(
        Mock(spec=Session), ADMIN, 7, EquipmentUpdateInput(name="椭圆机", location="二楼"),
    )
    submitted = equipment.update.call_args[0][1]
    assert not hasattr(submitted, "asset_code") or not getattr(submitted, "asset_code", None)
    assert (submitted.name, submitted.location) == ("椭圆机", "二楼")
    maintenance.assert_not_called()


@pytest.mark.parametrize("status", ["available", "maintenance", "retired"])
def test_update_allowed_in_every_status_without_touching_state(repositories, auth, status):
    equipment, maintenance, _operations, _witness = repositories
    equipment.get.return_value = equipment_view(status=status)
    equipment.update.return_value = equipment_view(status=status)
    _service(auth).update_equipment(
        Mock(spec=Session), ADMIN, 7, EquipmentUpdateInput(name="椭圆机", location="二楼"),
    )
    equipment.set_status.assert_not_called()
    maintenance.assert_not_called()


def test_update_missing_raises_not_found(repositories, auth):
    equipment, _, _operations, _witness = repositories
    equipment.get.return_value = None
    with pytest.raises(NotFoundError, match="器械不存在"):
        _service(auth).update_equipment(
            Mock(spec=Session), ADMIN, 99, EquipmentUpdateInput(name="椭圆机", location="二楼"),
        )
    equipment.update.assert_not_called()


@pytest.mark.parametrize("actor", [MEMBER, COACH, RECEPTIONIST])
def test_update_requires_admin(repositories, auth, actor):
    with pytest.raises(PermissionDenied, match="仅管理员可以修改器械资料"):
        _service(auth).update_equipment(
            Mock(spec=Session), actor, 7, EquipmentUpdateInput(name="椭圆机", location="二楼"),
        )
    assert not repositories[0].mock_calls


# ---- report_fault ----


def _locked_equipment(status="available"):
    # lock 返回领域模型 Equipment 的替身；服务只读 status 字段。
    return equipment_view(status=status)


def test_report_fault_happy_path_lock_order_and_single_now(repositories, auth, monkeypatch):
    equipment, maintenance, operations, parent = repositories
    equipment.lock.return_value = _locked_equipment("available")
    maintenance.has_open.return_value = False
    maintenance.create.return_value = maintenance_view()
    equipment.set_status.return_value = equipment_view(status="maintenance")
    times = iter([NOW])
    monkeypatch.setattr(
        "src.services.equipment_service.datetime",
        Mock(now=lambda tz: next(times)),
    )
    view = _service(auth).report_fault(Mock(spec=Session), MEMBER, 7, "  跑带异响  ", REQUEST_ID)
    assert view is maintenance.create.return_value
    # 首次报修的调用顺序恰好是：预查操作记录 → 锁器械 → 锁定复核 → 查未完成
    # 维修 → 写维修记录 → 改器械状态 → 写操作记录；跨仓储顺序在父替身的
    # 统一调用列表里比较，不在列表里的调用（仓储构造等）被过滤。
    watched = (
        "operations.get_by_request", "equipment.lock", "operations.get_by_request_for_update",
        "maintenance.has_open", "maintenance.create", "equipment.set_status", "operations.create",
    )
    names = [str(entry).split("(")[0].replace("call.", "", 1) for entry in parent.mock_calls]
    assert [name for name in names if name in watched] == list(watched)
    created = maintenance.create.call_args.kwargs
    assert created == {
        "equipment_id": 7, "description": "跑带异响", "reported_at": NOW,
        "operator_id": MEMBER.account_id,
    }
    maintenance.has_open.assert_called_once_with(7)
    # 操作记录写规范化编号、复核后的账号、登记的操作名与结果编号；内容摘要
    # 按去空白后的描述计算，与描述带首尾空白时相同。
    expected_hash = hashlib.sha256(json.dumps(
        {"equipment_id": 7, "description": "跑带异响"},
        separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    assert operations.create.call_args.kwargs == {
        "request_id": REQUEST_ID, "actor_id": MEMBER.account_id,
        "operation": "report_fault", "payload_hash": expected_hash,
        "result_id": maintenance_view().id,
    }


def test_report_fault_precheck_hit_replays_without_locking(repositories, auth):
    """预查命中：回放原维修记录的当前视图，不取锁、不做状态检查、不写入。"""
    equipment, maintenance, operations, _parent = repositories
    replayed = maintenance_view()
    maintenance.get.return_value = replayed
    operations.get_by_request.return_value = operation_record()
    equipment.lock.side_effect = AssertionError("预查命中不应再取器械锁")
    maintenance.has_open.side_effect = AssertionError("预查命中不应检查未完成维修")
    maintenance.create.side_effect = AssertionError("预查命中不应写维修记录")
    equipment.set_status.side_effect = AssertionError("预查命中不应改器械状态")
    operations.create.side_effect = AssertionError("预查命中不应写操作记录")
    view = _service(auth).report_fault(Mock(spec=Session), MEMBER, 7, "  跑带异响  ", REQUEST_ID)
    assert view is replayed
    maintenance.get.assert_called_once_with(maintenance_view().id)


def test_report_fault_locked_recheck_hit_replays_with_locking_read(repositories, auth):
    """锁定复核命中：用锁定当前读回放，不按胜者改变后的器械状态重新判定。"""
    equipment, maintenance, operations, _parent = repositories
    replayed = maintenance_view()
    maintenance.lock.return_value = replayed
    # 胜者已把器械改为维修中：复核若放在状态检查之后，这里会以业务冲突收场。
    equipment.lock.return_value = _locked_equipment("maintenance")
    operations.get_by_request_for_update.return_value = operation_record()
    maintenance.has_open.side_effect = AssertionError("复核命中不应检查未完成维修")
    maintenance.create.side_effect = AssertionError("复核命中不应写维修记录")
    equipment.set_status.side_effect = AssertionError("复核命中不应改器械状态")
    operations.create.side_effect = AssertionError("复核命中不应写操作记录")
    maintenance.get.side_effect = AssertionError("复核命中的回放应使用锁定当前读")
    view = _service(auth).report_fault(Mock(spec=Session), MEMBER, 7, "跑带异响", REQUEST_ID)
    assert view is replayed
    maintenance.lock.assert_called_once_with(maintenance_view().id)


@pytest.mark.parametrize("overrides,reason", [
    ({"payload_hash": "b" * 64}, "同号不同描述"),
    ({"actor_id": ADMIN.account_id}, "同号不同操作者"),
    ({"operation": "create_member"}, "同号不同操作名"),
])
def test_report_fault_same_request_conflict_variants(repositories, auth, overrides, reason):
    equipment, maintenance, operations, _parent = repositories
    operations.get_by_request.return_value = operation_record(**overrides)
    with pytest.raises(ConflictError, match="该请求编号已用于其他内容"):
        _service(auth).report_fault(Mock(spec=Session), MEMBER, 7, "跑带异响", REQUEST_ID)
    maintenance.create.assert_not_called()
    operations.create.assert_not_called()
    equipment.set_status.assert_not_called()


def test_report_fault_replay_missing_maintenance_record(repositories, auth):
    _, maintenance, operations, _parent = repositories
    operations.get_by_request.return_value = operation_record()
    maintenance.get.return_value = None
    with pytest.raises(StorageError, match="原请求的维修记录不存在，无法重放结果"):
        _service(auth).report_fault(Mock(spec=Session), MEMBER, 7, "跑带异响", REQUEST_ID)


@pytest.mark.parametrize("request_id", [REQUEST_ID.upper(), "not-a-uuid", "", 123, None])
def test_report_fault_rejects_malformed_request_id(repositories, auth, request_id):
    equipment, maintenance, operations, _parent = repositories
    with pytest.raises(InvalidInputError, match="请求编号"):
        _service(auth).report_fault(Mock(spec=Session), MEMBER, 7, "跑带异响", request_id)
    assert not equipment.mock_calls
    assert not maintenance.mock_calls
    assert not operations.mock_calls


def test_payload_hash_matches_contract_form():
    """内容摘要按合同 12.7.1 的字段顺序与序列化参数计算。"""
    encoded = json.dumps(
        {"equipment_id": 7, "description": "跑带异响"},
        separators=(",", ":"), ensure_ascii=False,
    )
    assert _payload_hash(7, "跑带异响") == hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    assert _payload_hash(7, "跑带异响") == _payload_hash(7, " 跑带异响 ".strip())


@pytest.mark.parametrize("status,error,message", [
    ("retired", InvalidState, "已报废的器械不能报修"),
    ("maintenance", ConflictError, "已有未完成的维修"),
])
def test_report_fault_rejects_non_available_states(repositories, auth, status, error, message):
    equipment, maintenance, _operations, _witness = repositories
    equipment.lock.return_value = _locked_equipment(status)
    maintenance.has_open.return_value = True
    with pytest.raises(error, match=message):
        _service(auth).report_fault(Mock(spec=Session), MEMBER, 7, "跑带异响", REQUEST_ID)
    maintenance.create.assert_not_called()


def test_report_fault_rejects_dirty_state_without_open_maintenance(repositories, auth):
    equipment, maintenance, _operations, _witness = repositories
    equipment.lock.return_value = _locked_equipment("maintenance")
    maintenance.has_open.return_value = False
    with pytest.raises(InvalidState, match="器械当前状态不允许报修"):
        _service(auth).report_fault(Mock(spec=Session), MEMBER, 7, "跑带异响", REQUEST_ID)
    maintenance.create.assert_not_called()


def test_report_fault_missing_equipment(repositories, auth):
    equipment, _, _operations, _witness = repositories
    equipment.lock.return_value = None
    with pytest.raises(NotFoundError, match="器械不存在"):
        _service(auth).report_fault(Mock(spec=Session), MEMBER, 99, "跑带异响", REQUEST_ID)


@pytest.mark.parametrize("description", [None, "", "  ", "故" * 1001])
def test_report_fault_validates_description(repositories, auth, description):
    with pytest.raises(InvalidInputError):
        _service(auth).report_fault(Mock(spec=Session), MEMBER, 7, description, REQUEST_ID)
    assert not repositories[0].mock_calls


# ---- get_fault_report_by_request ----


def test_get_fault_report_allows_owner_and_admin(repositories, auth):
    _, maintenance, operations, _parent = repositories
    operations.get_by_request.return_value = operation_record()
    view = maintenance_view()
    maintenance.get.return_value = view
    for actor in (MEMBER, ADMIN):
        assert _service(auth).get_fault_report_by_request(
            Mock(spec=Session), actor, REQUEST_ID,
        ) is view
    maintenance.get.assert_called_with(operation_record().result_id)


@pytest.mark.parametrize("actor", [OTHER_MEMBER, COACH, RECEPTIONIST])
def test_get_fault_report_hides_records_from_other_actors(repositories, auth, actor):
    _, maintenance, operations, _parent = repositories
    operations.get_by_request.return_value = operation_record()
    with pytest.raises(NotFoundError, match="该请求编号没有对应的报修结果"):
        _service(auth).get_fault_report_by_request(Mock(spec=Session), actor, REQUEST_ID)
    maintenance.get.assert_not_called()


def test_get_fault_report_missing_request_same_not_found(repositories, auth):
    _, maintenance, operations, _parent = repositories
    operations.get_by_request.return_value = None
    with pytest.raises(NotFoundError, match="该请求编号没有对应的报修结果"):
        _service(auth).get_fault_report_by_request(Mock(spec=Session), MEMBER, REQUEST_ID)


def test_get_fault_report_rejects_other_operation(repositories, auth):
    _, maintenance, operations, _parent = repositories
    operations.get_by_request.return_value = operation_record(operation="create_member")
    with pytest.raises(ConflictError, match="该请求编号对应其他操作"):
        _service(auth).get_fault_report_by_request(Mock(spec=Session), MEMBER, REQUEST_ID)
    maintenance.get.assert_not_called()


def test_get_fault_report_missing_maintenance_record(repositories, auth):
    _, maintenance, operations, _parent = repositories
    operations.get_by_request.return_value = operation_record()
    maintenance.get.return_value = None
    with pytest.raises(NotFoundError, match="原请求的维修记录不存在"):
        _service(auth).get_fault_report_by_request(Mock(spec=Session), MEMBER, REQUEST_ID)


@pytest.mark.parametrize("request_id", [REQUEST_ID.upper(), "not-a-uuid", "", 123, None])
def test_get_fault_report_rejects_malformed_request_id(repositories, auth, request_id):
    _, maintenance, operations, _parent = repositories
    with pytest.raises(InvalidInputError, match="请求编号"):
        _service(auth).get_fault_report_by_request(Mock(spec=Session), MEMBER, request_id)
    assert not operations.mock_calls
    assert not maintenance.mock_calls


# ---- finish_maintenance ----


def test_finish_follows_lock_order(repositories, auth, monkeypatch):
    equipment, maintenance, _operations, parent = repositories
    located = maintenance_view()
    maintenance.get.return_value = located
    equipment.lock.return_value = _locked_equipment("maintenance")
    locked = maintenance_view(resolved_at=None)
    maintenance.lock.return_value = locked
    maintenance.finish.return_value = maintenance_view(resolved_at=NOW)
    equipment.set_status.return_value = equipment_view()
    times = iter([NOW])
    monkeypatch.setattr(
        "src.services.equipment_service.datetime",
        Mock(now=lambda tz: next(times)),
    )
    view = _service(auth).finish_maintenance(Mock(spec=Session), ADMIN, 30)
    assert view is maintenance.finish.return_value
    # 普通读定位器械编号 → 锁器械 → 锁维修记录，跨仓储顺序在父替身的统一列表里比较。
    names = [str(entry).split("(")[0].replace("call.", "", 1) for entry in parent.mock_calls]
    assert names.index("maintenance.get") < names.index("equipment.lock")
    assert names.index("equipment.lock") < names.index("maintenance.lock")
    finished = maintenance.finish.call_args.kwargs
    assert finished == {"resolved_at": NOW, "resolved_by": ADMIN.account_id}
    equipment.set_status.assert_called_once_with(7, "available")


def test_finish_returns_current_view_when_already_resolved(repositories, auth):
    equipment, maintenance, _operations, _witness = repositories
    resolved = maintenance_view(resolved_at=NOW)
    maintenance.get.return_value = resolved
    equipment.lock.return_value = _locked_equipment("maintenance")
    maintenance.lock.return_value = resolved
    view = _service(auth).finish_maintenance(Mock(spec=Session), ADMIN, 30)
    assert view is resolved
    maintenance.finish.assert_not_called()
    equipment.set_status.assert_not_called()


def test_finish_rejects_retired_even_when_record_resolved(repositories, auth):
    # 器械已报废时完成维修无效：状态复核先于幂等返回，已完成记录也不放行。
    equipment, maintenance, _operations, _witness = repositories
    maintenance.get.return_value = maintenance_view(resolved_at=NOW)
    equipment.lock.return_value = _locked_equipment("retired")
    maintenance.lock.return_value = maintenance_view(resolved_at=NOW)
    with pytest.raises(InvalidState, match="器械已报废，不能完成维修"):
        _service(auth).finish_maintenance(Mock(spec=Session), ADMIN, 30)
    maintenance.finish.assert_not_called()
    equipment.set_status.assert_not_called()


@pytest.mark.parametrize("status,error,message", [
    ("retired", InvalidState, "器械已报废，不能完成维修"),
    ("available", InvalidState, "器械状态与维修记录不一致"),
])
def test_finish_rejects_inconsistent_states(repositories, auth, status, error, message):
    equipment, maintenance, _operations, _witness = repositories
    maintenance.get.return_value = maintenance_view()
    equipment.lock.return_value = _locked_equipment(status)
    maintenance.lock.return_value = maintenance_view()
    with pytest.raises(error, match=message):
        _service(auth).finish_maintenance(Mock(spec=Session), ADMIN, 30)
    maintenance.finish.assert_not_called()


def test_finish_missing_record(repositories, auth):
    _, maintenance, _operations, _witness = repositories
    maintenance.get.return_value = None
    with pytest.raises(NotFoundError, match="维修记录不存在"):
        _service(auth).finish_maintenance(Mock(spec=Session), ADMIN, 999)


@pytest.mark.parametrize("actor", [MEMBER, COACH, RECEPTIONIST])
def test_finish_requires_admin(repositories, auth, actor):
    with pytest.raises(PermissionDenied, match="仅管理员可以完成维修"):
        _service(auth).finish_maintenance(Mock(spec=Session), actor, 30)
    assert not repositories[0].mock_calls


# ---- retire_equipment ----


def test_retire_requires_no_open_maintenance(repositories, auth):
    equipment, maintenance, _operations, _witness = repositories
    equipment.lock.return_value = _locked_equipment("available")
    maintenance.has_open.return_value = True
    with pytest.raises(InvalidState, match="器械有未完成的维修"):
        _service(auth).retire_equipment(Mock(spec=Session), ADMIN, 7)
    equipment.set_status.assert_not_called()


def test_retire_rejects_already_retired(repositories, auth):
    equipment, _, _operations, _witness = repositories
    equipment.lock.return_value = _locked_equipment("retired")
    with pytest.raises(InvalidState, match="器械已报废"):
        _service(auth).retire_equipment(Mock(spec=Session), ADMIN, 7)
    equipment.set_status.assert_not_called()


def test_retire_success_sets_terminal_status(repositories, auth):
    equipment, maintenance, _operations, _witness = repositories
    equipment.lock.return_value = _locked_equipment("available")
    maintenance.has_open.return_value = False
    equipment.set_status.return_value = equipment_view(status="retired")
    view = _service(auth).retire_equipment(Mock(spec=Session), ADMIN, 7)
    assert view.status == "retired"
    equipment.set_status.assert_called_once_with(7, "retired")


@pytest.mark.parametrize("actor", [MEMBER, COACH, RECEPTIONIST])
def test_retire_requires_admin(repositories, auth, actor):
    with pytest.raises(PermissionDenied, match="仅管理员可以报废器械"):
        _service(auth).retire_equipment(Mock(spec=Session), actor, 7)
    assert not repositories[0].mock_calls


# ---- list_maintenance ----


def test_list_maintenance_admin_only_and_scopes_equipment(repositories, auth):
    equipment, maintenance, _operations, _witness = repositories
    equipment.get.return_value = equipment_view()
    maintenance.list.return_value = Mock()
    query = _service(auth).list_maintenance(Mock(spec=Session), ADMIN, 7, PageRequest())
    assert query is maintenance.list.return_value
    maintenance.list.assert_called_once_with(7, PageRequest())
    for actor in (MEMBER, COACH, RECEPTIONIST):
        with pytest.raises(PermissionDenied, match="仅管理员可以查看维修明细"):
            _service(auth).list_maintenance(Mock(spec=Session), actor, 7, PageRequest())


def test_list_maintenance_missing_equipment(repositories, auth):
    equipment, _, _operations, _witness = repositories
    equipment.get.return_value = None
    with pytest.raises(NotFoundError, match="器械不存在"):
        _service(auth).list_maintenance(Mock(spec=Session), ADMIN, 99, PageRequest())


def test_list_maintenance_validates_paging(repositories, auth):
    equipment, _, _operations, _witness = repositories
    equipment.get.return_value = equipment_view()
    with pytest.raises(InvalidInputError, match="页码"):
        _service(auth).list_maintenance(
            Mock(spec=Session), ADMIN, 7, PageRequest(page_size=101),
        )
    maintenance_view_count = equipment.get.call_count
    with pytest.raises(InvalidInputError):
        _service(auth).list_maintenance(Mock(spec=Session), ADMIN, 7, paging=None)
    assert equipment.get.call_count == maintenance_view_count


# ---- identity ----


def test_permissions_use_the_verified_actor(repositories, monkeypatch):
    equipment, maintenance, _operations, _witness = repositories
    # 按调用顺序：报修锁到 available、完成维修锁到 maintenance、报废锁到 available。
    equipment.lock.side_effect = [
        _locked_equipment("available"), _locked_equipment("maintenance"),
        _locked_equipment("available"),
    ]
    equipment.get.return_value = equipment_view()
    maintenance.has_open.return_value = False
    maintenance.create.return_value = maintenance_view()
    maintenance.get.return_value = maintenance_view()
    maintenance.lock.return_value = maintenance_view()
    maintenance.list.return_value = Mock()
    equipment.update.return_value = equipment_view()
    equipment.set_status.return_value = equipment_view(status="retired")
    actor_input = Actor(account_id=9, role="admin", member_id=None, coach_id=None)
    verified = ADMIN
    auth = Mock(spec=AuthService)
    auth.verify_actor.return_value = verified
    session = Mock(spec=Session)
    service = _service(auth)

    service.create_equipment(session, actor_input, equipment_input())
    service.get_equipment(session, actor_input, 7)
    service.list_equipment(session, actor_input, EquipmentQuery())
    service.update_equipment(session, actor_input, 7, EquipmentUpdateInput(name="名", location="位"))
    service.report_fault(session, actor_input, 7, "描述", REQUEST_ID)
    service.finish_maintenance(session, actor_input, 30)
    service.retire_equipment(session, actor_input, 7)
    service.list_maintenance(session, actor_input, 7, PageRequest())

    assert auth.verify_actor.call_args_list == [call(session, actor_input)] * 8
