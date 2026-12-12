from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import (
    BookingEntryNotEligible,
    ConflictError,
    GymCardNotEligible,
    NotFoundError,
    PermissionDenied,
)
from src.errors.storage import OutcomeUnknownError
from src.models.contracts import (
    Actor,
    BookingEntryAuthorization,
    BookingEntrySourceInput,
    DurationGymCardEntryAuthorization,
    DurationGymCardEntrySourceInput,
    EntryInput,
    EntryView,
    VisitGymCardEntryAuthorization,
    VisitGymCardEntrySourceInput,
)
from src.web.main import create_app
from src.web.security import TokenManager


MEMBER = Actor(account_id=7, role="member", member_id=12, coach_id=None)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
REQUEST_ID = "3b0b1a4e-8f2c-4d1a-9a6b-2f5e7c9d0a11"
OTHER_REQUEST_ID = "5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c"
STAMP = datetime(2026, 12, 9, 1, 12, 30, tzinfo=timezone.utc)
BUSINESS_DATE = date(2026, 12, 9)

DURATION_AUTHORIZATION = DurationGymCardEntryAuthorization(
    kind="duration_gym_card", entry_id=501, member_id=12, business_date=BUSINESS_DATE,
    gym_card_id=31, authorized_at=STAMP,
)
VISIT_AUTHORIZATION = VisitGymCardEntryAuthorization(
    kind="visit_gym_card", entry_id=502, member_id=12, business_date=BUSINESS_DATE,
    gym_card_id=32, remaining_entries=26, authorized_at=STAMP,
)
BOOKING_AUTHORIZATION = BookingEntryAuthorization(
    kind="booking", entry_id=503, member_id=12, business_date=BUSINESS_DATE,
    booking_id=61, authorized_at=STAMP,
)
DURATION_ENTRY = EntryView(
    id=501, member_id=12, authorization=DURATION_AUTHORIZATION,
    business_date=BUSINESS_DATE, entered_at=STAMP, operator_id=1,
)
VISIT_ENTRY = EntryView(
    id=502, member_id=12, authorization=VISIT_AUTHORIZATION,
    business_date=BUSINESS_DATE, entered_at=STAMP, operator_id=1,
)
BOOKING_ENTRY = EntryView(
    id=503, member_id=12, authorization=BOOKING_AUTHORIZATION,
    business_date=BUSINESS_DATE, entered_at=STAMP, operator_id=1,
)


def entry_body(entry_id: str = "502") -> dict:
    """次卡来源形的响应体；授权三形的差异在各用例里单独断言。"""
    return {
        "id": entry_id, "memberId": "12",
        "authorization": {
            "kind": "visit_gym_card", "entryId": entry_id, "memberId": "12",
            "businessDate": "2026-12-09", "gymCardId": "32",
            "remainingEntries": 26, "authorizedAt": "2026-12-09T01:12:30Z",
        },
        "businessDate": "2026-12-09", "enteredAt": "2026-12-09T01:12:30Z",
        "operatorId": "1",
    }


class FakeAccessLogic:
    """记录调用参数并返回预设结果；设置 error 时抛出业务异常。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view: EntryView = VISIT_ENTRY

    def _reply(self, result: EntryView) -> EntryView:
        if self.error is not None:
            raise self.error
        return result

    def get_today_entry(self, actor: Actor, member_id: int) -> EntryView:
        self.calls.append(("today", actor, member_id))
        return self._reply(self.view)

    def register_entry(self, actor: Actor, data: EntryInput, request_id: str) -> EntryView:
        self.calls.append(("register", actor, data, request_id))
        return self._reply(self.view)

    def get_entry_by_request(self, actor: Actor, request_id: str) -> EntryView:
        self.calls.append(("by_request", actor, request_id))
        return self._reply(self.view)


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(access=FakeAccessLogic())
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


def logic() -> FakeAccessLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.access


def register_payload(source: dict, request_id: str = REQUEST_ID) -> dict:
    return {"requestId": request_id, "memberId": "12", "source": source}


def test_register_entry_maps_three_source_shapes(client):
    logic().view = DURATION_ENTRY
    duration = client.post(
        "/api/entries",
        json=register_payload({"kind": "duration_gym_card", "gymCardId": "31"}),
        headers=auth(RECEPTIONIST),
    )
    assert duration.status_code == 200
    assert duration.json() == {
        "id": "501", "memberId": "12",
        "authorization": {
            "kind": "duration_gym_card", "entryId": "501", "memberId": "12",
            "businessDate": "2026-12-09", "gymCardId": "31",
            "authorizedAt": "2026-12-09T01:12:30Z",
        },
        "businessDate": "2026-12-09", "enteredAt": "2026-12-09T01:12:30Z",
        "operatorId": "1",
    }
    assert logic().calls[-1] == (
        "register", RECEPTIONIST,
        EntryInput(member_id=12, source=DurationGymCardEntrySourceInput(
            kind="duration_gym_card", gym_card_id=31,
        )),
        REQUEST_ID,
    )

    logic().view = VISIT_ENTRY
    visit = client.post(
        "/api/entries",
        json=register_payload({"kind": "visit_gym_card", "gymCardId": "32"}),
        headers=auth(ADMIN),
    )
    assert visit.status_code == 200
    assert visit.json() == entry_body()
    assert logic().calls[-1] == (
        "register", ADMIN,
        EntryInput(member_id=12, source=VisitGymCardEntrySourceInput(
            kind="visit_gym_card", gym_card_id=32,
        )),
        REQUEST_ID,
    )

    logic().view = BOOKING_ENTRY
    booking = client.post(
        "/api/entries",
        json=register_payload({"kind": "booking", "bookingId": "61"}),
        headers=auth(RECEPTIONIST),
    )
    assert booking.status_code == 200
    authorization = booking.json()["authorization"]
    assert authorization["kind"] == "booking" and authorization["bookingId"] == "61"
    assert "gymCardId" not in authorization and "remainingEntries" not in authorization
    assert logic().calls[-1] == (
        "register", RECEPTIONIST,
        EntryInput(member_id=12, source=BookingEntrySourceInput(
            kind="booking", booking_id=61,
        )),
        REQUEST_ID,
    )


def test_register_entry_replay_returns_first_record(client):
    body = register_payload({"kind": "visit_gym_card", "gymCardId": "32"})
    first = client.post("/api/entries", json=body, headers=auth(RECEPTIONIST))
    replay = client.post("/api/entries", json=body, headers=auth(RECEPTIONIST))
    assert first.status_code == replay.status_code == 200
    assert replay.json() == first.json() == entry_body()
    # 替身两次都被调用：重放与首次在 Web 层走同一条路径，去重由 Service 判定。
    assert [call[0] for call in logic().calls] == ["register", "register"]


@pytest.mark.parametrize(("body", "fields"), [
    (register_payload({"kind": "visit_gym_card", "gymCardId": "32"}, request_id="not-a-uuid"), ["requestId"]),
    (register_payload({"kind": "visit_gym_card", "gymCardId": "32"}, request_id="3B0B1A4E-8F2C-4D1A-9A6B-2F5E7C9D0A11"), ["requestId"]),
    ({"requestId": REQUEST_ID, "memberId": "abc", "source": {"kind": "visit_gym_card", "gymCardId": "32"}}, ["memberId"]),
    ({"requestId": REQUEST_ID, "memberId": "12"}, ["source"]),
    ({"requestId": REQUEST_ID, "memberId": "12", "source": {"kind": "loyalty", "gymCardId": "32"}}, ["source"]),
    # 判别联合的校验失败路径里，fields 带判别键的值（如 source.visit_gym_card.gymCardId）。
    ({"requestId": REQUEST_ID, "memberId": "12", "source": {"kind": "visit_gym_card", "gymCardId": "abc"}}, ["source.visit_gym_card.gymCardId"]),
    ({"requestId": REQUEST_ID, "memberId": "12", "source": {"kind": "visit_gym_card"}}, ["source.visit_gym_card.gymCardId"]),
    ({"requestId": REQUEST_ID, "memberId": "12", "source": {"kind": "booking", "bookingId": "01"}}, ["source.booking.bookingId"]),
    ({"requestId": REQUEST_ID, "memberId": "12", "source": {"kind": "visit_gym_card", "gymCardId": "32", "bookingId": "61"}}, ["source.visit_gym_card.bookingId"]),
])
def test_register_entry_rejects_invalid_bodies_before_logic(client, body, fields):
    response = client.post("/api/entries", json=body, headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    payload = response.json()
    assert payload["action"] == "continue" and payload["errorType"] == "RequestValidationError"
    assert payload["fields"] == fields
    assert logic().calls == []


@pytest.mark.parametrize("actor", [MEMBER, COACH])
def test_register_entry_role_gates(client, actor):
    logic().error = PermissionDenied("只有前台和管理员可以登记入场")
    response = client.post(
        "/api/entries",
        json=register_payload({"kind": "visit_gym_card", "gymCardId": "32"}),
        headers=auth(actor),
    )
    assert response.status_code == 403
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "PermissionDenied"
    assert body["message"] == "只有前台和管理员可以登记入场"


def test_register_entry_eligibility_conflicts(client):
    logic().error = GymCardNotEligible("健身房卡不在有效期内")
    card = client.post(
        "/api/entries",
        json=register_payload({"kind": "duration_gym_card", "gymCardId": "31"}),
        headers=auth(RECEPTIONIST),
    )
    assert card.status_code == 409
    body = card.json()
    assert body["action"] == "continue" and body["errorType"] == "GymCardNotEligible"
    assert body["message"] == "健身房卡不在有效期内"

    logic().error = BookingEntryNotEligible("预约课次不在今天")
    booking = client.post(
        "/api/entries",
        json=register_payload({"kind": "booking", "bookingId": "61"}),
        headers=auth(ADMIN),
    )
    assert booking.status_code == 409
    booking_body = booking.json()
    assert booking_body["action"] == "continue"
    assert booking_body["errorType"] == "BookingEntryNotEligible"
    assert booking_body["message"] == "预约课次不在今天"


def test_register_entry_outcome_unknown_verify(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id=REQUEST_ID, record_id=502)
    response = client.post(
        "/api/entries",
        json=register_payload({"kind": "visit_gym_card", "gymCardId": "32"}),
        headers=auth(RECEPTIONIST),
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] == REQUEST_ID
    # Logic 在提交未知时把已建立的入场记录编号挂进错误，供按编号核实（合同 12.7.4）。
    assert body["recordId"] == "502"


def test_get_today_entry_found_and_missing(client):
    logic().view = DURATION_ENTRY
    found = client.get("/api/entries/today?memberId=12", headers=auth(RECEPTIONIST))
    assert found.status_code == 200
    assert found.json()["authorization"]["kind"] == "duration_gym_card"
    assert logic().calls[-1] == ("today", RECEPTIONIST, 12)

    logic().error = NotFoundError("该会员今日尚无入场记录")
    missing = client.get("/api/entries/today?memberId=12", headers=auth(RECEPTIONIST))
    assert missing.status_code == 404
    body = missing.json()
    assert body["action"] == "continue" and body["errorType"] == "NotFoundError"
    assert body["message"] == "该会员今日尚无入场记录"


@pytest.mark.parametrize(("query", "field"), [
    ("", "memberId"), ("memberId=", "memberId"), ("memberId=abc", "memberId"), ("memberId=0", "memberId"),
])
def test_get_today_entry_requires_valid_member_id(client, query, field):
    response = client.get(f"/api/entries/today?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    assert response.json()["fields"] == [field]
    assert logic().calls == []


def test_get_today_entry_role_gates(client):
    logic().error = PermissionDenied("教练不能查询门禁记录")
    denied = client.get("/api/entries/today?memberId=12", headers=auth(COACH))
    assert denied.status_code == 403
    assert denied.json()["message"] == "教练不能查询门禁记录"

    logic().error = NotFoundError("会员档案不存在")
    foreign = client.get("/api/entries/today?memberId=13", headers=auth(MEMBER))
    assert foreign.status_code == 404
    assert foreign.json()["message"] == "会员档案不存在"


def test_get_entry_by_request_owner_only(client):
    logic().view = VISIT_ENTRY
    found = client.get(f"/api/entries/by-request/{REQUEST_ID}", headers=auth(RECEPTIONIST))
    assert found.status_code == 200
    assert found.json() == entry_body()
    assert logic().calls[-1] == ("by_request", RECEPTIONIST, REQUEST_ID)

    logic().error = NotFoundError("该请求编号没有对应的入场结果")
    foreign = client.get(f"/api/entries/by-request/{REQUEST_ID}", headers=auth(ADMIN))
    assert foreign.status_code == 404
    assert foreign.json()["message"] == "该请求编号没有对应的入场结果"

    logic().error = ConflictError("该请求编号对应其他操作")
    mismatch = client.get(f"/api/entries/by-request/{OTHER_REQUEST_ID}", headers=auth(RECEPTIONIST))
    assert mismatch.status_code == 409
    assert mismatch.json()["errorType"] == "ConflictError"
    assert mismatch.json()["message"] == "该请求编号对应其他操作"


def test_get_entry_by_request_rejects_invalid_request_id(client):
    response = client.get("/api/entries/by-request/not-a-uuid", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    assert response.json()["fields"] == ["request_id"]
    assert logic().calls == []
