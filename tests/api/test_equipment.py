from __future__ import annotations

import inspect
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import (
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PermissionDenied,
)
from src.errors.storage import OutcomeUnknownError, StorageError
from src.models.contracts import (
    Actor,
    EquipmentInput,
    EquipmentQuery,
    EquipmentUpdateInput,
    EquipmentView,
    MaintenanceView,
    Page,
    PageRequest,
)
from src.web.main import create_app
from src.web.security import TokenManager


RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
REQUEST_ID = "3f2504e0-4f89-41d3-9a0c-0305e82c3301"
CREATED = datetime(2026, 10, 19, 2, 0, 0, tzinfo=timezone.utc)
BIG_ID = 2**53 + 1
TREADMILL = EquipmentView(
    id=BIG_ID, asset_code="TM-01", name="跑步机 01", location="一楼有氧区",
    status="available", created_at=CREATED, updated_at=CREATED,
)
RECORD = MaintenanceView(
    id=31, equipment_id=BIG_ID, description="阻力调节失灵", reported_at=CREATED,
    resolved_at=None, operator_id=3, resolved_by=None,
)


class FakeEquipmentLogic:
    """记录调用参数并返回预设结果；fail_on 指定的入口抛 error。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.fail_on: str | None = None
        self.view = TREADMILL
        self.maintenance = RECORD
        self.page = Page(items=[TREADMILL], total=1, page=1, page_size=20)
        # 维修记录按页返回；默认只有第 1 页含目标记录。
        self.maintenance_pages: dict[int, list[MaintenanceView]] = {1: [RECORD]}
        self.maintenance_total = 1

    def _reply(self, name: str, result: object) -> object:
        if self.fail_on == name and self.error is not None:
            raise self.error
        return result

    def list_equipment(self, actor: Actor, query: EquipmentQuery) -> Page[EquipmentView]:
        self.calls.append(("list", actor, query))
        # 与服务合同一致：Page 带上实际使用的分页参数。
        page = Page(
            items=self.page.items, total=self.page.total,
            page=query.paging.page, page_size=query.paging.page_size,
        )
        return self._reply("list", page)

    def create_equipment(self, actor: Actor, data: EquipmentInput) -> EquipmentView:
        self.calls.append(("create", actor, data))
        return self._reply("create", self.view)

    def get_equipment(self, actor: Actor, equipment_id: int) -> EquipmentView:
        self.calls.append(("get", actor, equipment_id))
        return self._reply("get", self.view)

    def update_equipment(
        self, actor: Actor, equipment_id: int, data: EquipmentUpdateInput,
    ) -> EquipmentView:
        self.calls.append(("update", actor, equipment_id, data))
        return self._reply("update", self.view)

    def report_fault(
        self, actor: Actor, equipment_id: int, description: str, request_id: str,
    ) -> MaintenanceView:
        self.calls.append(("fault", actor, equipment_id, description, request_id))
        return self._reply("fault", self.maintenance)

    def get_fault_report_by_request(self, actor: Actor, request_id: str) -> MaintenanceView:
        self.calls.append(("fault-by-request", actor, request_id))
        return self._reply("fault-by-request", self.maintenance)

    def finish_maintenance(self, actor: Actor, maintenance_id: int) -> MaintenanceView:
        self.calls.append(("finish", actor, maintenance_id))
        return self._reply("finish", self.maintenance)

    def retire_equipment(self, actor: Actor, equipment_id: int) -> EquipmentView:
        self.calls.append(("retire", actor, equipment_id))
        return self._reply("retire", self.view)

    def list_maintenance(
        self, actor: Actor, equipment_id: int, paging: PageRequest,
    ) -> Page[MaintenanceView]:
        self.calls.append(("maintenance", actor, equipment_id, paging))
        page = Page(
            items=self.maintenance_pages.get(paging.page, []),
            total=self.maintenance_total,
            page=paging.page, page_size=paging.page_size,
        )
        return self._reply("maintenance", page)


def test_fake_equipment_logic_matches_real_logic_signatures():
    """替身与真实入口的参数一旦不一致，路由调用会在真实环境里抛 TypeError，而替身用例发现不了。"""
    from src.logic.equipment_logic import EquipmentLogic

    for name in (
        "create_equipment", "get_equipment", "list_equipment", "update_equipment",
        "report_fault", "get_fault_report_by_request", "finish_maintenance",
        "retire_equipment", "list_maintenance",
    ):
        real = list(inspect.signature(getattr(EquipmentLogic, name)).parameters)[1:]
        fake = list(inspect.signature(getattr(FakeEquipmentLogic, name)).parameters)[1:]
        assert fake == real, f"{name} 的替身参数与真实 Logic 不一致"


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(equipment=FakeEquipmentLogic())
        FakeRuntime.last = self

    def start(self, *, with_worker: bool = False) -> None:
        assert with_worker is True

    def close(self) -> None:
        pass


def settings() -> AppSettings:
    return AppSettings(
        database=DatabaseConfig(host="localhost", port=3306, database="gym_test", username="tester", password=""),
        web=WebConfig(token_lifetime_seconds=3600),
    )


def auth(actor: Actor) -> dict[str, str]:
    token, _ = TokenManager("x" * 32, WebConfig()).issue(actor)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def client(monkeypatch):
    import src.web.main as web_main

    monkeypatch.setattr(web_main, "App", FakeRuntime)
    monkeypatch.setenv("GYM_JWT_SECRET", "x" * 32)
    with TestClient(create_app(settings())) as client:
        yield client


def logic() -> FakeEquipmentLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.equipment


def expected_view(view: EquipmentView, created: str = "2026-10-19T02:00:00Z") -> dict:
    return {
        "id": str(view.id), "assetCode": view.asset_code, "name": view.name,
        "location": view.location, "status": view.status,
        "createdAt": created, "updatedAt": created,
    }


def expected_record(view: MaintenanceView, created: str = "2026-10-19T02:00:00Z") -> dict:
    return {
        "id": str(view.id), "equipmentId": str(view.equipment_id), "description": view.description,
        "reportedAt": created,
        "resolvedAt": None if view.resolved_at is None else created,
        "operatorId": str(view.operator_id),
        "resolvedBy": None if view.resolved_by is None else str(view.resolved_by),
    }


def test_list_maps_query_parameters_and_serializes_camel_case(client):
    response = client.get(
        "/api/equipment?page=2&pageSize=50&keyword=tm&status=available", headers=auth(RECEPTIONIST),
    )
    assert response.status_code == 200
    assert response.json() == {
        "items": [expected_view(TREADMILL)], "total": 1, "page": 2, "pageSize": 50,
    }
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == RECEPTIONIST
    assert query == EquipmentQuery(
        keyword="tm", status="available", paging=PageRequest(page=2, page_size=50),
    )


def test_list_defaults_to_first_page_of_twenty_without_filters(client):
    response = client.get("/api/equipment", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    assert logic().calls[-1][2] == EquipmentQuery()


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=x", "page"), ("pageSize=0", "pageSize"), ("pageSize=101", "pageSize"),
    ("status=broken", "status"),
])
def test_list_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/equipment?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == []


@pytest.mark.parametrize(("method", "path", "body"), [
    ("GET", "/api/equipment", None),
    ("POST", "/api/equipment", {"assetCode": "TM-01", "name": "跑步机 01", "location": "一楼有氧区"}),
    ("GET", "/api/equipment/12", None),
    ("PUT", "/api/equipment/12", {"name": "跑步机 01", "location": "一楼有氧区"}),
    ("POST", "/api/equipment/12/faults", {"description": "阻力调节失灵", "requestId": REQUEST_ID}),
    ("GET", f"/api/equipment/faults/by-request/{REQUEST_ID}", None),
    ("GET", "/api/equipment/12/maintenance", None),
    ("POST", "/api/equipment/12/maintenance/31/finish", None),
    ("POST", "/api/equipment/12/retire", None),
])
def test_equipment_routes_require_login(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


def test_business_errors_keep_the_shared_contract(client):
    logic().fail_on = "create"
    logic().error = PermissionDenied("仅管理员可以录入器械")
    denied = client.post(
        "/api/equipment", headers=auth(COACH),
        json={"assetCode": "TM-01", "name": "跑步机 01", "location": "一楼有氧区"},
    )
    assert denied.status_code == 403
    assert denied.json()["action"] == "continue" and denied.json()["errorType"] == "PermissionDenied"
    assert denied.json()["message"] == "仅管理员可以录入器械"

    logic().fail_on = "get"
    logic().error = NotFoundError("器械不存在")
    missing = client.get("/api/equipment/999", headers=auth(RECEPTIONIST))
    assert missing.status_code == 404
    assert missing.json()["action"] == "continue"

    logic().fail_on = "fault"
    logic().error = ConflictError("这件器械已有未完成的维修，不能重复报修")
    conflict = client.post(
        "/api/equipment/999/faults", headers=auth(RECEPTIONIST),
        json={"description": "阻力调节失灵", "requestId": REQUEST_ID},
    )
    assert conflict.status_code == 409
    assert conflict.json()["errorType"] == "ConflictError"


def test_create_maps_body_fields(client):
    response = client.post(
        "/api/equipment", headers=auth(ADMIN),
        json={"assetCode": " TM-01 ", "name": " 跑步机 01 ", "location": " 一楼有氧区 "},
    )
    assert response.status_code == 200
    assert response.json() == expected_view(TREADMILL)
    name, actor, data = logic().calls[-1]
    assert name == "create" and actor == ADMIN
    assert data == EquipmentInput(
        asset_code=" TM-01 ", name=" 跑步机 01 ", location=" 一楼有氧区 ",
    )


@pytest.mark.parametrize(("body", "fields"), [
    ({"name": "跑步机 01", "location": "一楼有氧区"}, ["assetCode"]),
    ({"assetCode": "TM-01", "location": "一楼有氧区"}, ["name"]),
    ({"assetCode": "TM-01", "name": "跑步机 01"}, ["location"]),
    ({"assetCode": "TM-01", "name": "跑步机 01", "location": "一楼有氧区", "extra": 1}, ["extra"]),
    ({"assetCode": "", "name": "跑步机 01", "location": "一楼有氧区"}, ["assetCode"]),
    ({"assetCode": "TM-01", "name": "", "location": "一楼有氧区"}, ["name"]),
    ({"assetCode": "TM-01", "name": "跑步机 01", "location": ""}, ["location"]),
    ({"assetCode": "A" * 51, "name": "跑步机 01", "location": "一楼有氧区"}, ["assetCode"]),
    ({"assetCode": "TM-01", "name": "跑" * 101, "location": "一楼有氧区"}, ["name"]),
    ({"assetCode": "TM-01", "name": "跑步机 01", "location": "位" * 101}, ["location"]),
])
def test_create_rejects_invalid_body_shape_and_length(client, body, fields):
    response = client.post("/api/equipment", headers=auth(ADMIN), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields
    assert response.json()["message"] == "请求字段格式不正确"
    assert "A" * 51 not in response.text


def test_create_conflict_maps_to_409(client):
    logic().fail_on = "create"
    logic().error = ConflictError("资产编号已存在")
    response = client.post(
        "/api/equipment", headers=auth(ADMIN),
        json={"assetCode": "TM-01", "name": "跑步机 01", "location": "一楼有氧区"},
    )
    assert response.status_code == 409
    assert response.json()["errorType"] == "ConflictError"
    assert response.json()["message"] == "资产编号已存在"


def test_create_reports_unknown_outcome_without_identifiers(client):
    logic().fail_on = "create"
    logic().error = OutcomeUnknownError("提交结果未知")
    response = client.post(
        "/api/equipment", headers=auth(ADMIN),
        json={"assetCode": "TM-01", "name": "跑步机 01", "location": "一楼有氧区"},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] is None and body["recordId"] is None


def test_detail_update_and_retire_pass_bigint_id_as_int(client):
    headers = auth(RECEPTIONIST)
    detail = client.get(f"/api/equipment/{BIG_ID}", headers=headers)
    assert detail.status_code == 200 and detail.json()["id"] == str(BIG_ID)
    assert logic().calls[-1] == ("get", RECEPTIONIST, BIG_ID)

    updated = client.put(
        f"/api/equipment/{BIG_ID}", headers=auth(ADMIN),
        json={"name": "跑步机 02", "location": "二楼力量区"},
    )
    assert updated.status_code == 200
    assert logic().calls[-1] == (
        "update", ADMIN, BIG_ID, EquipmentUpdateInput(name="跑步机 02", location="二楼力量区"),
    )

    retired = client.post(f"/api/equipment/{BIG_ID}/retire", headers=auth(ADMIN))
    assert retired.status_code == 200
    assert logic().calls[-1] == ("retire", ADMIN, BIG_ID)


def test_update_rejects_extra_asset_code(client):
    response = client.put(
        "/api/equipment/12", headers=auth(ADMIN),
        json={"name": "跑步机 01", "location": "一楼有氧区", "assetCode": "TM-01"},
    )
    assert response.status_code == 422
    assert response.json()["fields"] == ["assetCode"]


def test_update_reports_unknown_outcome_with_equipment_id(client):
    logic().fail_on = "update"
    logic().error = OutcomeUnknownError("提交结果未知", record_id=BIG_ID)
    response = client.put(
        f"/api/equipment/{BIG_ID}", headers=auth(ADMIN),
        json={"name": "跑步机 01", "location": "一楼有氧区"},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["recordId"] == str(BIG_ID)


def test_report_fault_maps_body_and_returns_maintenance_view(client):
    response = client.post(
        f"/api/equipment/{BIG_ID}/faults", headers=auth(RECEPTIONIST),
        json={"description": "阻力调节失灵", "requestId": REQUEST_ID},
    )
    assert response.status_code == 200
    assert response.json() == expected_record(RECORD)
    assert logic().calls[-1] == ("fault", RECEPTIONIST, BIG_ID, "阻力调节失灵", REQUEST_ID)


@pytest.mark.parametrize(("body", "fields"), [
    ({"description": "", "requestId": REQUEST_ID}, ["description"]),
    ({"description": "故" * 1001, "requestId": REQUEST_ID}, ["description"]),
    ({"description": 123, "requestId": REQUEST_ID}, ["description"]),
    ({"description": "阻力调节失灵"}, ["requestId"]),
    ({"description": "阻力调节失灵", "requestId": 42}, ["requestId"]),
    ({"description": "阻力调节失灵", "requestId": None}, ["requestId"]),
    ({}, ["description", "requestId"]),
])
def test_report_fault_rejects_invalid_body(client, body, fields):
    response = client.post("/api/equipment/12/faults", headers=auth(RECEPTIONIST), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields
    assert logic().calls == []


def test_report_fault_rejects_malformed_request_id_without_fields(client):
    logic().fail_on = "fault"
    logic().error = InvalidInputError("请求编号格式不合法")
    response = client.post(
        "/api/equipment/12/faults", headers=auth(RECEPTIONIST),
        json={"description": "阻力调节失灵", "requestId": "not-a-uuid"},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "InvalidInputError"
    assert body["message"] == "请求编号格式不合法"
    assert "fields" not in body
    # 格式校验在 Logic 里做，请求体已经完整传到替身。
    assert logic().calls == [("fault", RECEPTIONIST, 12, "阻力调节失灵", "not-a-uuid")]


def test_report_fault_unknown_outcome_carries_request_id_without_record_id(client):
    logic().fail_on = "fault"
    logic().error = OutcomeUnknownError("提交结果未知", request_id=REQUEST_ID)
    response = client.post(
        "/api/equipment/12/faults", headers=auth(RECEPTIONIST),
        json={"description": "阻力调节失灵", "requestId": REQUEST_ID},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["recordId"] is None
    assert body["requestId"] == REQUEST_ID


def test_fault_report_by_request_returns_maintenance_view(client):
    for actor in (COACH, ADMIN):
        response = client.get(f"/api/equipment/faults/by-request/{REQUEST_ID}", headers=auth(actor))
        assert response.status_code == 200
        assert response.json() == expected_record(RECORD)
        assert logic().calls[-1] == ("fault-by-request", actor, REQUEST_ID)


def test_fault_report_by_request_requires_login(client):
    response = client.get(f"/api/equipment/faults/by-request/{REQUEST_ID}")
    assert response.status_code == 401
    assert response.json()["action"] == "login"
    assert logic().calls == []


@pytest.mark.parametrize(("error", "status", "action"), [
    (NotFoundError("该请求编号没有对应的报修结果"), 404, "continue"),
    (ConflictError("该请求编号对应其他操作"), 409, "continue"),
    (PermissionDenied("只能核实自己的报修"), 403, "continue"),
    (InvalidInputError("请求编号格式不合法"), 422, "continue"),
    (StorageError("查询报修结果失败"), 503, "exit"),
])
def test_fault_report_by_request_maps_service_errors(client, error, status, action):
    logic().fail_on = "fault-by-request"
    logic().error = error
    response = client.get(f"/api/equipment/faults/by-request/{REQUEST_ID}", headers=auth(RECEPTIONIST))
    assert response.status_code == status
    body = response.json()
    assert body["action"] == action and body["errorType"] == type(error).__name__
    # 服务层的格式拒绝不带字段清单；503 换成统一的服务不可用提示。
    if status == 422:
        assert body["message"] == "请求编号格式不合法"
        assert "fields" not in body
    elif status == 503:
        assert body["message"] == "服务暂时不可用，请联系维护人员检查。"
    else:
        assert body["message"] == error.message


def test_maintenance_list_requires_admin_and_maps_paging(client):
    logic().fail_on = "maintenance"
    logic().error = PermissionDenied("仅管理员可以查看维修明细")
    denied = client.get("/api/equipment/12/maintenance", headers=auth(RECEPTIONIST))
    assert denied.status_code == 403
    assert denied.json()["message"] == "仅管理员可以查看维修明细"

    logic().fail_on = None
    logic().error = None
    allowed = client.get(
        "/api/equipment/12/maintenance?page=2&pageSize=50", headers=auth(ADMIN),
    )
    assert allowed.status_code == 200
    assert allowed.json()["page"] == 2 and allowed.json()["pageSize"] == 50
    assert logic().calls[-1] == (
        "maintenance", ADMIN, 12, PageRequest(page=2, page_size=50),
    )


@pytest.mark.parametrize("query", ["page=0", "pageSize=101"])
def test_maintenance_list_rejects_invalid_paging(client, query):
    response = client.get(f"/api/equipment/12/maintenance?{query}", headers=auth(ADMIN))
    assert response.status_code == 422
    assert response.json()["action"] == "continue"
    assert logic().calls == []


def test_finish_checks_record_belongs_to_equipment_before_finishing(client):
    response = client.post(f"/api/equipment/{BIG_ID}/maintenance/31/finish", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == expected_record(RECORD)
    assert logic().calls == [
        ("maintenance", ADMIN, BIG_ID, PageRequest(page=1, page_size=100)),
        ("finish", ADMIN, 31),
    ]


def test_finish_returns_404_without_finishing_when_record_belongs_to_another_equipment(client):
    logic().maintenance_pages = {1: [MaintenanceView(
        id=77, equipment_id=BIG_ID, description="异响", reported_at=CREATED,
        resolved_at=None, operator_id=3, resolved_by=None,
    )]}
    response = client.post(f"/api/equipment/{BIG_ID}/maintenance/31/finish", headers=auth(ADMIN))
    assert response.status_code == 404
    assert response.json()["message"] == "维修记录不存在"
    assert all(name != "finish" for name, *_ in logic().calls)


def test_finish_searches_later_pages_for_the_record(client):
    filler = [MaintenanceView(
        id=i, equipment_id=BIG_ID, description="历史故障", reported_at=CREATED,
        resolved_at=CREATED, operator_id=3, resolved_by=4,
    ) for i in range(101, 201)]
    logic().maintenance_pages = {1: filler, 2: [RECORD]}
    logic().maintenance_total = 150
    response = client.post(f"/api/equipment/{BIG_ID}/maintenance/31/finish", headers=auth(ADMIN))
    assert response.status_code == 200
    assert logic().calls == [
        ("maintenance", ADMIN, BIG_ID, PageRequest(page=1, page_size=100)),
        ("maintenance", ADMIN, BIG_ID, PageRequest(page=2, page_size=100)),
        ("finish", ADMIN, 31),
    ]


def test_finish_returns_404_when_equipment_missing(client):
    logic().fail_on = "maintenance"
    logic().error = NotFoundError("器械不存在")
    response = client.post("/api/equipment/999/maintenance/31/finish", headers=auth(ADMIN))
    assert response.status_code == 404
    assert response.json()["message"] == "器械不存在"
    assert all(name != "finish" for name, *_ in logic().calls)


def test_finish_unknown_outcome_reports_maintenance_id(client):
    logic().fail_on = "finish"
    logic().error = OutcomeUnknownError("提交结果未知", record_id=31)
    response = client.post(f"/api/equipment/{BIG_ID}/maintenance/31/finish", headers=auth(ADMIN))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["recordId"] == "31"


INVALID_IDS = ["abc", "01", "0", "-1", "1.0", "9223372036854775808"]


@pytest.mark.parametrize("equipment_id", INVALID_IDS)
def test_invalid_equipment_id_is_rejected_before_logic(client, equipment_id):
    response = client.get(f"/api/equipment/{equipment_id}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    assert response.json()["fields"] == ["equipment_id"]
    assert logic().calls == []


@pytest.mark.parametrize("maintenance_id", INVALID_IDS)
def test_invalid_maintenance_id_is_rejected_before_logic(client, maintenance_id):
    response = client.post(
        f"/api/equipment/{BIG_ID}/maintenance/{maintenance_id}/finish", headers=auth(ADMIN),
    )
    assert response.status_code == 422
    assert response.json()["fields"] == ["maintenance_id"]
    assert logic().calls == []


def test_both_invalid_path_ids_list_fields_in_parameter_order(client):
    response = client.post("/api/equipment/abc/maintenance/01/finish", headers=auth(ADMIN))
    assert response.status_code == 422
    assert response.json()["fields"] == ["equipment_id", "maintenance_id"]
    assert logic().calls == []


def test_naive_datetimes_are_serialized_as_utc(client):
    naive = datetime(2026, 10, 19, 2, 0, 0)
    logic().view = EquipmentView(
        id=7, asset_code="TM-07", name="椭圆机 01", location="一楼有氧区",
        status="maintenance", created_at=naive, updated_at=naive,
    )
    detail = client.get("/api/equipment/7", headers=auth(RECEPTIONIST))
    assert detail.status_code == 200
    assert detail.json()["createdAt"] == "2026-10-19T02:00:00Z"
    assert detail.json()["updatedAt"] == "2026-10-19T02:00:00Z"

    logic().maintenance = MaintenanceView(
        id=31, equipment_id=7, description="阻力调节失灵", reported_at=naive,
        resolved_at=naive, operator_id=3, resolved_by=4,
    )
    record = client.post(
        "/api/equipment/7/faults", headers=auth(RECEPTIONIST),
        json={"description": "阻力调节失灵", "requestId": REQUEST_ID},
    )
    assert record.status_code == 200
    assert record.json()["reportedAt"] == "2026-10-19T02:00:00Z"
    assert record.json()["resolvedAt"] == "2026-10-19T02:00:00Z"
