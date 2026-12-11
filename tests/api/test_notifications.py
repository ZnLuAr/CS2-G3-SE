from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import NotFoundError, PermissionDenied
from src.errors.storage import OutcomeUnknownError, StorageError
from src.models.contracts import (
    Actor,
    NotificationQuery,
    NotificationReadResultView,
    NotificationView,
    Page,
    PageRequest,
)
from src.web.main import create_app
from src.web.security import TokenManager


MEMBER = Actor(account_id=2, role="member", member_id=7, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
CREATED = datetime(2026, 10, 19, 2, 0, 0, tzinfo=timezone.utc)
BIG_ID = 2**53 + 1
PROMOTED = NotificationView(
    id=BIG_ID, member_id=7, session_id=31, kind="waitlist_promoted",
    title="候补递补", body="您候补的课次已有空位。", created_at=CREATED, read_at=None,
)
CLOSED = NotificationView(
    id=8, member_id=7, session_id=None, kind="waitlist_closed",
    title="候补关闭", body="您候补的课次已开课。", created_at=CREATED, read_at=CREATED,
)


class FakeNotificationLogic:
    """记录调用参数并返回预设结果；设置 error 时抛出业务异常。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view = PROMOTED
        self.page = Page(items=[PROMOTED, CLOSED], total=2, page=1, page_size=20)
        self.read_result = NotificationReadResultView(member_id=7, updated_count=2, read_at=CREATED)

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def list_notifications(self, actor: Actor, query: NotificationQuery) -> Page[NotificationView]:
        self.calls.append(("list", actor, query))
        # 与服务合同一致：Page 带上实际使用的分页参数。
        page = Page(items=self.page.items, total=self.page.total, page=query.paging.page, page_size=query.paging.page_size)
        return self._reply(page)

    def mark_read(self, actor: Actor, notification_id: int) -> NotificationView:
        self.calls.append(("mark_read", actor, notification_id))
        # 与服务合同一致：重复标记同一条已读返回当前 View，不报错。
        return self._reply(self.view)

    def mark_all_read(self, actor: Actor) -> NotificationReadResultView:
        self.calls.append(("mark_all_read", actor))
        return self._reply(self.read_result)


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(notifications=FakeNotificationLogic())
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


def logic() -> FakeNotificationLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.notifications


def expected_view(view: NotificationView) -> dict:
    return {
        "id": str(view.id), "memberId": str(view.member_id),
        "sessionId": None if view.session_id is None else str(view.session_id),
        "kind": view.kind, "title": view.title, "body": view.body,
        "createdAt": "2026-10-19T02:00:00Z",
        "readAt": None if view.read_at is None else "2026-10-19T02:00:00Z",
    }


def test_list_maps_query_parameters_and_serializes_camel_case(client):
    response = client.get("/api/notifications?unreadOnly=true&page=2&pageSize=50", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json() == {
        "items": [expected_view(PROMOTED), expected_view(CLOSED)], "total": 2, "page": 2, "pageSize": 50,
    }
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == MEMBER
    assert query == NotificationQuery(unread_only=True, paging=PageRequest(page=2, page_size=50))


def test_list_defaults_to_first_page_of_twenty(client):
    response = client.get("/api/notifications", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    assert logic().calls[-1][2] == NotificationQuery()


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=x", "page"), ("pageSize=0", "pageSize"), ("pageSize=101", "pageSize"),
    ("unreadOnly=abc", "unreadOnly"),
])
def test_list_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/notifications?{query}", headers=auth(MEMBER))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == []


@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/api/notifications"),
    ("POST", "/api/notifications/read-all"),
    ("POST", "/api/notifications/12/read"),
])
def test_notification_routes_require_login(client, method, path):
    response = client.request(method, path)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


def test_business_errors_keep_the_shared_contract(client):
    logic().error = PermissionDenied("只有会员可以查看和标记本人的通知")
    denied = client.get("/api/notifications", headers=auth(COACH))
    assert denied.status_code == 403
    assert denied.json()["action"] == "continue" and denied.json()["errorType"] == "PermissionDenied"
    assert denied.json()["message"] == "只有会员可以查看和标记本人的通知"

    logic().error = NotFoundError("通知不存在或不可见")
    missing = client.post("/api/notifications/12/read", headers=auth(MEMBER))
    assert missing.status_code == 404
    assert missing.json()["action"] == "continue"

    logic().error = StorageError("标记全部通知已读失败")
    unavailable = client.post("/api/notifications/read-all", headers=auth(MEMBER))
    assert unavailable.status_code == 503
    assert unavailable.json()["action"] == "exit"


def test_mark_read_passes_bigint_id_as_int(client):
    response = client.post(f"/api/notifications/{BIG_ID}/read", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json() == expected_view(PROMOTED)
    assert logic().calls[-1] == ("mark_read", MEMBER, BIG_ID)


@pytest.mark.parametrize("notification_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_path_id_is_rejected_before_logic(client, notification_id):
    response = client.post(f"/api/notifications/{notification_id}/read", headers=auth(MEMBER))
    assert response.status_code == 422
    assert response.json()["fields"] == ["notification_id"]
    assert logic().calls == []


def test_mark_read_reports_unknown_outcome_with_identifiers(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id="550e8400-e29b-41d4-a716-446655440000", record_id=12)
    response = client.post("/api/notifications/12/read", headers=auth(MEMBER))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["recordId"] == "12"


@pytest.mark.parametrize("updated_count", [0, 3])
def test_read_all_returns_actual_count_and_serializes(client, updated_count):
    logic().read_result = NotificationReadResultView(member_id=7, updated_count=updated_count, read_at=CREATED)
    response = client.post("/api/notifications/read-all", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json() == {
        "memberId": "7", "updatedCount": updated_count, "readAt": "2026-10-19T02:00:00Z",
    }
    # 固定路由 /read-all 与 /{notificationId}/read 路径段数不同，FastAPI 精确路由不会被吞。
    assert logic().calls[-1] == ("mark_all_read", MEMBER)


def test_naive_datetimes_are_serialized_as_utc(client):
    logic().view = NotificationView(
        id=7, member_id=7, session_id=None, kind="waitlist_promoted",
        title="候补递补", body="您候补的课次已有空位。",
        created_at=datetime(2026, 10, 19, 2, 0, 0), read_at=datetime(2026, 10, 19, 3, 0, 0),
    )
    response = client.post("/api/notifications/7/read", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json()["createdAt"] == "2026-10-19T02:00:00Z"
    assert response.json()["readAt"] == "2026-10-19T03:00:00Z"
