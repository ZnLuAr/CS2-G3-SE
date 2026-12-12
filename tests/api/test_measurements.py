from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import InvalidInputError, InvalidState, NotFoundError, PermissionDenied
from src.errors.storage import OutcomeUnknownError
from src.models.contracts import (
    Actor,
    MeasurementComparison,
    MeasurementInput,
    MeasurementQuery,
    MeasurementView,
    Page,
    PageRequest,
)
from src.web.main import create_app
from src.web.security import TokenManager


MEMBER = Actor(account_id=2, role="member", member_id=12, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
MEASURED = datetime(2026, 10, 19, 2, 0, 0, tzinfo=timezone.utc)
CREATED = datetime(2026, 10, 19, 3, 0, 0, tzinfo=timezone.utc)
BIG_ID = 2**53 + 1


def view(record_id: int = 7) -> MeasurementView:
    return MeasurementView(
        id=record_id, member_id=12, coach_id=13, measured_at=MEASURED, created_at=CREATED,
        height_cm=Decimal("172.00"), weight_kg=Decimal("65.50"), body_fat_pct=Decimal("21.30"),
    )


class FakeMeasurementLogic:
    """记录调用参数并返回预设结果；设置 error 时抛出业务异常。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view = view()
        self.comparison = MeasurementComparison(
            before=view(7), after=view(9),
            height_delta_cm=Decimal("-2.50"), weight_delta_kg=Decimal("1.20"), body_fat_delta_pct=None,
        )

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def record(self, actor: Actor, data: MeasurementInput) -> MeasurementView:
        self.calls.append(("record", actor, data))
        return self._reply(self.view)

    def get_measurement(self, actor: Actor, measurement_id: int) -> MeasurementView:
        self.calls.append(("get", actor, measurement_id))
        return self._reply(self.view)

    def list_measurements(self, actor: Actor, query: MeasurementQuery) -> Page[MeasurementView]:
        self.calls.append(("list", actor, query))
        page = Page(items=[self.view], total=1, page=query.paging.page, page_size=query.paging.page_size)
        return self._reply(page)

    def compare(self, actor: Actor, before_id: int, after_id: int) -> MeasurementComparison:
        self.calls.append(("compare", actor, before_id, after_id))
        return self._reply(self.comparison)


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(measurements=FakeMeasurementLogic())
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


def logic() -> FakeMeasurementLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.measurements


def expected_view(record: MeasurementView) -> dict:
    return {
        "id": str(record.id), "memberId": "12", "coachId": "13",
        "measuredAt": "2026-10-19T02:00:00Z", "createdAt": "2026-10-19T03:00:00Z",
        "heightCm": "172.00", "weightKg": "65.50", "bodyFatPct": "21.30",
    }


def test_record_maps_body_fields_and_serializes_camel_case(client):
    response = client.post(
        "/api/measurements", headers=auth(COACH),
        json={
            "memberId": "12", "measuredAt": "2026-10-19T10:00:00+08:00",
            "heightCm": "172.00", "weightKg": "65.50", "bodyFatPct": "21.30",
        },
    )
    assert response.status_code == 200
    assert response.json() == expected_view(view())
    name, actor, data = logic().calls[-1]
    assert name == "record" and actor == COACH
    assert data == MeasurementInput(
        member_id=12, measured_at=datetime(2026, 10, 19, 2, 0, 0, tzinfo=timezone.utc),
        height_cm=Decimal("172.00"), weight_kg=Decimal("65.50"), body_fat_pct=Decimal("21.30"),
    )


def test_record_with_null_body_fat_round_trips(client):
    logic().view = MeasurementView(
        id=7, member_id=12, coach_id=13, measured_at=MEASURED, created_at=CREATED,
        height_cm=Decimal("172.00"), weight_kg=Decimal("65.50"), body_fat_pct=None,
    )
    response = client.post(
        "/api/measurements", headers=auth(COACH),
        json={"memberId": "12", "measuredAt": "2026-10-19T02:00:00Z", "heightCm": "172.00", "weightKg": "65.50", "bodyFatPct": None},
    )
    assert response.status_code == 200
    assert response.json()["bodyFatPct"] is None
    assert logic().calls[-1][2].body_fat_pct is None


@pytest.mark.parametrize("role_actor", [MEMBER, RECEPTIONIST, ADMIN])
def test_record_role_denied_maps_403(client, role_actor):
    logic().error = PermissionDenied("只有当前授课教练可以录入体测")
    response = client.post(
        "/api/measurements", headers=auth(role_actor),
        json={"memberId": "12", "measuredAt": "2026-10-19T02:00:00Z", "heightCm": "172.00", "weightKg": "65.50", "bodyFatPct": None},
    )
    assert response.status_code == 403
    assert response.json()["message"] == "只有当前授课教练可以录入体测"
    assert response.json()["action"] == "continue"


@pytest.mark.parametrize(("value", "field"), [
    ("172", "heightCm"), ("172.5", "heightCm"), ("0172.00", "heightCm"),
    ("-1.00", "weightKg"), ("1e2", "bodyFatPct"), ("65", "weightKg"),
])
def test_record_rejects_bad_decimal_format(client, value, field):
    body = {
        "memberId": "12", "measuredAt": "2026-10-19T02:00:00Z",
        "heightCm": "172.00", "weightKg": "65.50", "bodyFatPct": None,
    }
    body[field] = value
    response = client.post("/api/measurements", headers=auth(COACH), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == [field]
    assert logic().calls == []


def test_record_rejects_naive_measured_at(client):
    response = client.post(
        "/api/measurements", headers=auth(COACH),
        json={"memberId": "12", "measuredAt": "2026-10-19T02:00:00", "heightCm": "172.00", "weightKg": "65.50", "bodyFatPct": None},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["message"] == "时刻必须包含时区信息"
    assert "fields" not in body
    assert logic().calls == []


def test_range_error_maps_422_with_backend_message(client):
    logic().error = InvalidInputError("身高必须在 100.00 至 250.00 范围内")
    response = client.post(
        "/api/measurements", headers=auth(COACH),
        json={"memberId": "12", "measuredAt": "2026-10-19T02:00:00Z", "heightCm": "299.00", "weightKg": "65.50", "bodyFatPct": None},
    )
    assert response.status_code == 422
    assert response.json()["message"] == "身高必须在 100.00 至 250.00 范围内"


def test_record_without_booking_authorization_maps_403(client):
    logic().error = PermissionDenied("没有该会员当前有效的授课预约")
    response = client.post(
        "/api/measurements", headers=auth(COACH),
        json={"memberId": "12", "measuredAt": "2026-10-19T02:00:00Z", "heightCm": "172.00", "weightKg": "65.50", "bodyFatPct": None},
    )
    assert response.status_code == 403
    assert response.json()["message"] == "没有该会员当前有效的授课预约"


def test_record_invalid_state_maps_409(client):
    logic().error = InvalidState("归档会员不能新增体测记录")
    response = client.post(
        "/api/measurements", headers=auth(COACH),
        json={"memberId": "12", "measuredAt": "2026-10-19T02:00:00Z", "heightCm": "172.00", "weightKg": "65.50", "bodyFatPct": None},
    )
    assert response.status_code == 409
    assert response.json()["message"] == "归档会员不能新增体测记录"


def test_record_unknown_member_maps_404(client):
    logic().error = NotFoundError("会员档案不存在")
    response = client.post(
        "/api/measurements", headers=auth(COACH),
        json={"memberId": "999", "measuredAt": "2026-10-19T02:00:00Z", "heightCm": "172.00", "weightKg": "65.50", "bodyFatPct": None},
    )
    assert response.status_code == 404
    assert response.json()["message"] == "会员档案不存在"


def test_record_unknown_outcome_carries_record_id(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=None, record_id=12)
    response = client.post(
        "/api/measurements", headers=auth(COACH),
        json={"memberId": "12", "measuredAt": "2026-10-19T02:00:00Z", "heightCm": "172.00", "weightKg": "65.50", "bodyFatPct": None},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] is None and body["recordId"] == "12"


@pytest.mark.parametrize(("body", "fields"), [
    ({"measuredAt": "2026-10-19T02:00:00Z", "heightCm": "172.00", "weightKg": "65.50"}, ["memberId", "bodyFatPct"]),
    ({"memberId": "12", "measuredAt": "2026-10-19T02:00:00Z", "heightCm": "172.00", "weightKg": "65.50", "bodyFatPct": None, "extra": 1}, ["extra"]),
])
def test_invalid_record_shape_lists_fields_without_echoing_values(client, body, fields):
    response = client.post("/api/measurements", headers=auth(COACH), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields
    assert "172.00" not in response.text and "65.50" not in response.text


def test_list_maps_query_parameters_and_requires_member_id(client):
    response = client.get("/api/measurements?memberId=12&page=2&pageSize=50", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json() == {
        "items": [expected_view(view())], "total": 1, "page": 2, "pageSize": 50,
    }
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == MEMBER
    assert query == MeasurementQuery(member_id=12, window=None, paging=PageRequest(page=2, page_size=50))

    missing = client.get("/api/measurements", headers=auth(MEMBER))
    assert missing.status_code == 422
    assert missing.json()["fields"] == ["memberId"]
    assert len(logic().calls) == 1


@pytest.mark.parametrize(("query", "field"), [
    ("memberId=12&page=0", "page"), ("memberId=12&pageSize=101", "pageSize"),
    ("memberId=01", "memberId"), ("memberId=abc", "memberId"),
    ("memberId=9223372036854775808", "memberId"),
])
def test_list_rejects_invalid_query_parameters(client, query, field):
    response = client.get(f"/api/measurements?{query}", headers=auth(MEMBER))
    assert response.status_code == 422
    assert response.json()["fields"] == [field]
    assert logic().calls == []


def test_list_role_denied_maps_403(client):
    logic().error = PermissionDenied("当前身份不能读取个人体测记录")
    response = client.get("/api/measurements?memberId=12", headers=auth(RECEPTIONIST))
    assert response.status_code == 403
    assert response.json()["message"] == "当前身份不能读取个人体测记录"

    logic().error = PermissionDenied("会员只能查询本人的体测记录")
    other = client.get("/api/measurements?memberId=13", headers=auth(MEMBER))
    assert other.status_code == 403
    assert other.json()["message"] == "会员只能查询本人的体测记录"


def test_compare_maps_query_and_serializes_deltas(client):
    response = client.get("/api/measurements/compare?beforeId=7&afterId=9", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json() == {
        "before": expected_view(view(7)), "after": expected_view(view(9)),
        "heightDeltaCm": "-2.50", "weightDeltaKg": "1.20", "bodyFatDeltaPct": None,
    }
    assert logic().calls[-1] == ("compare", MEMBER, 7, 9)


def test_compare_route_is_matched_before_detail_route(client):
    response = client.get("/api/measurements/compare?beforeId=7&afterId=9", headers=auth(COACH))
    assert response.status_code == 200
    assert logic().calls[-1][0] == "compare"


@pytest.mark.parametrize(("query", "field"), [
    ("afterId=9", "beforeId"), ("beforeId=7", "afterId"),
    ("beforeId=abc&afterId=9", "beforeId"), ("beforeId=01&afterId=9", "beforeId"),
])
def test_compare_rejects_bad_or_missing_ids(client, query, field):
    response = client.get(f"/api/measurements/compare?{query}", headers=auth(COACH))
    assert response.status_code == 422
    assert response.json()["fields"] == [field]
    assert logic().calls == []


@pytest.mark.parametrize("message", ["请选择两条不同的体测记录。", "只能对比同一会员的体测记录。", "体测记录必须按测量时刻和编号从早到晚选择。"])
def test_compare_invalid_input_maps_422_with_backend_message(client, message):
    logic().error = InvalidInputError(message)
    response = client.get("/api/measurements/compare?beforeId=7&afterId=9", headers=auth(COACH))
    assert response.status_code == 422
    assert response.json()["message"] == message


def test_compare_invisible_or_missing_unifies_404(client):
    logic().error = NotFoundError("体测记录不存在或不可见")
    response = client.get("/api/measurements/compare?beforeId=7&afterId=9", headers=auth(MEMBER))
    assert response.status_code == 404
    assert response.json()["message"] == "体测记录不存在或不可见"


def test_detail_maps_path_id_and_serializes_naive_as_utc(client):
    logic().view = MeasurementView(
        id=BIG_ID, member_id=12, coach_id=13,
        measured_at=datetime(2026, 10, 19, 2, 0, 0), created_at=datetime(2026, 10, 19, 3, 0, 0),
        height_cm=Decimal("172.00"), weight_kg=Decimal("65.50"), body_fat_pct=Decimal("21.30"),
    )
    response = client.get(f"/api/measurements/{BIG_ID}", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json() == {
        "id": str(BIG_ID), "memberId": "12", "coachId": "13",
        "measuredAt": "2026-10-19T02:00:00Z", "createdAt": "2026-10-19T03:00:00Z",
        "heightCm": "172.00", "weightKg": "65.50", "bodyFatPct": "21.30",
    }
    assert logic().calls[-1] == ("get", MEMBER, BIG_ID)


@pytest.mark.parametrize("measurement_id", ["abc", "01", "0", "-1", "9223372036854775808"])
def test_invalid_path_id_rejected_before_logic(client, measurement_id):
    response = client.get(f"/api/measurements/{measurement_id}", headers=auth(MEMBER))
    assert response.status_code == 422
    assert response.json()["fields"] == ["measurement_id"]
    assert logic().calls == []


def test_detail_not_found_unifies_invisible_and_missing(client):
    logic().error = NotFoundError("体测记录不存在或不可见")
    response = client.get("/api/measurements/7", headers=auth(MEMBER))
    assert response.status_code == 404
    assert response.json()["message"] == "体测记录不存在或不可见"


@pytest.mark.parametrize(("method", "path"), [
    ("POST", "/api/measurements"),
    ("GET", "/api/measurements?memberId=12"),
    ("GET", "/api/measurements/compare?beforeId=7&afterId=9"),
    ("GET", "/api/measurements/7"),
])
def test_all_routes_require_login(client, method, path):
    response = client.request(method, path)
    assert response.status_code == 401
    assert response.json()["action"] == "login"
