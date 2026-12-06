"""日志快照路由测试：替身 AuthLogic 记录调用参数，不连接数据库。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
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
    ResourceError,
)
from src.models.contracts import (
    Actor,
    AttendanceChange,
    DateWindow,
    LogEntry,
    LogFrame,
    LogQuery,
    LogSnapshot,
    Page,
    PageRequest,
)
from src.web.main import create_app
from src.web.security import TokenManager


RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
ADMIN_A = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
ADMIN_B = Actor(account_id=5, role="admin", member_id=None, coach_id=None)

CAPTURED = datetime(2026, 12, 6, 2, 0, 0, tzinfo=timezone.utc)
ENTRY_TIME = datetime(2026, 12, 6, 1, 30, 0, tzinfo=timezone.utc)
ENTRY_TIME_NAIVE = datetime(2026, 12, 6, 1, 30, 0)
SNAPSHOT_ID = "a" * 32

FRAME = LogFrame(filename="src/web/routers/logs.py", line_number=42, function_name="list_entries")
CHANGE = AttendanceChange(
    before="reserved",
    after="checked_in",
    before_checked_in_at=None,
    after_checked_in_at=ENTRY_TIME,
    corrected_at=ENTRY_TIME,
)
ENTRY_FULL = LogEntry(
    timestamp=ENTRY_TIME_NAIVE,
    level="ERROR",
    operation="attendance.check_in",
    outcome="failed",
    actor_id=7,
    request_id="550e8400-e29b-41d4-a716-446655440000",
    result_id=2**53 + 1,
    error_type="ScheduleConflict",
    error_message="该时段已被预约",
    attendance_change=CHANGE,
    frames=(FRAME,),
    truncated=True,
)
ENTRY_PLAIN = LogEntry(
    timestamp=ENTRY_TIME,
    level="INFO",
    operation="member.create",
    outcome="success",
    actor_id=7,
    request_id=None,
    result_id=None,
    error_type=None,
    error_message=None,
    attendance_change=None,
    frames=(),
    truncated=False,
)


def make_snapshot() -> LogSnapshot:
    """快照抓取时刻取当前时间：保存处按真实时钟判 10 分钟有效期。"""
    return LogSnapshot(
        captured_at=datetime.now(timezone.utc).replace(microsecond=0),
        entries=(ENTRY_FULL, ENTRY_PLAIN),
        skipped_lines=3,
    )


class FakeAuthLogic:
    """记录调用参数并返回预设快照与分页；设置 error 时抛出业务异常。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.snapshot = make_snapshot()

    def open_log_snapshot(self, actor: Actor) -> LogSnapshot:
        self.calls.append(("open", actor))
        if self.error is not None:
            raise self.error
        return self.snapshot

    def query_logs(self, actor: Actor, query: LogQuery, *, snapshot: LogSnapshot) -> Page[LogEntry]:
        self.calls.append(("query", actor, query, snapshot))
        if self.error is not None:
            raise self.error
        page = query.paging
        items = list(self.snapshot.entries)
        return Page(items=items, total=len(items), page=page.page, page_size=page.page_size)


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(auth=FakeAuthLogic())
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


def logic() -> FakeAuthLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.auth


def make_client() -> TestClient:
    """另建一个应用实例，用于验证保存处的应用间隔离。"""
    with TestClient(create_app(settings())) as client:
        yield client


def expected_entry(entry: LogEntry) -> dict:
    timestamp = "2026-12-06T01:30:00Z"
    return {
        "timestamp": timestamp,
        "level": entry.level,
        "operation": entry.operation,
        "outcome": entry.outcome,
        "actorId": None if entry.actor_id is None else str(entry.actor_id),
        "requestId": entry.request_id,
        "resultId": None if entry.result_id is None else str(entry.result_id),
        "errorType": entry.error_type,
        "errorMessage": entry.error_message,
        "attendanceChange": None if entry.attendance_change is None else {
            "before": entry.attendance_change.before,
            "after": entry.attendance_change.after,
            "beforeCheckedInAt": None if entry.attendance_change.before_checked_in_at is None else timestamp,
            "afterCheckedInAt": None if entry.attendance_change.after_checked_in_at is None else timestamp,
            "correctedAt": None if entry.attendance_change.corrected_at is None else timestamp,
        },
        "frames": [
            {"filename": frame.filename, "lineNumber": frame.line_number, "functionName": frame.function_name}
            for frame in entry.frames
        ],
        "truncated": entry.truncated,
    }


def test_create_snapshot_maps_actor_and_returns_info(client):
    response = client.post("/api/log-snapshots", headers=auth(ADMIN_A))
    assert response.status_code == 200
    body = response.json()
    assert len(body["snapshotId"]) == 32
    int(body["snapshotId"], 16)  # 32 位十六进制句柄
    captured = logic().snapshot.captured_at.astimezone(timezone.utc)
    assert body["capturedAt"] == captured.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert body["totalCount"] == 2
    assert body["skippedLines"] == 3
    # 快照内条目的操作名去重且升序，供操作筛选下拉使用。
    assert body["operations"] == ["attendance.check_in", "member.create"]
    assert logic().calls[-1] == ("open", ADMIN_A)


def test_entries_maps_query_parameters(client):
    snapshot_id = client.post("/api/log-snapshots", headers=auth(ADMIN_A)).json()["snapshotId"]
    start = "2026-12-01T00:00:00%2B00:00"
    end = "2026-12-31T00:00:00%2B00:00"
    query = (
        f"?page=2&pageSize=50&start={start}&end={end}"
        "&level=WARNING&operation=member.create&actorId=7"
        "&requestId=550e8400-e29b-41d4-a716-446655440000"
    )
    response = client.get(f"/api/log-snapshots/{snapshot_id}/entries{query}", headers=auth(ADMIN_A))
    assert response.status_code == 200
    name, actor, sent_query, sent_snapshot = logic().calls[-1]
    assert name == "query" and actor == ADMIN_A
    assert sent_query == LogQuery(
        window=DateWindow(start=datetime(2026, 12, 1, tzinfo=timezone.utc), end=datetime(2026, 12, 31, tzinfo=timezone.utc)),
        level="WARNING",
        operation="member.create",
        actor_id=7,
        request_id="550e8400-e29b-41d4-a716-446655440000",
        paging=PageRequest(page=2, page_size=50),
    )
    # 保存处取回的正是替身返回的同一快照对象。
    assert sent_snapshot is logic().snapshot
    body = response.json()
    assert body == {
        "items": [expected_entry(ENTRY_FULL), expected_entry(ENTRY_PLAIN)],
        "total": 2,
        "page": 2,
        "pageSize": 50,
    }


def test_entries_naive_datetimes_serialized_as_utc(client):
    snapshot_id = client.post("/api/log-snapshots", headers=auth(ADMIN_A)).json()["snapshotId"]
    response = client.get(f"/api/log-snapshots/{snapshot_id}/entries", headers=auth(ADMIN_A))
    assert response.status_code == 200
    assert response.json()["items"][0]["timestamp"] == "2026-12-06T01:30:00Z"


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"),
    ("pageSize=0", "pageSize"),
    ("pageSize=101", "pageSize"),
    ("level=TRACE", "level"),
    ("operation=" + "x" * 65, "operation"),
    ("actorId=abc", "actorId"),
    ("actorId=01", "actorId"),
    ("actorId=9223372036854775808", "actorId"),
    ("requestId=", "requestId"),
    ("start=2026-12-01T00:00:00", "start"),
    ("end=2026-12-01T00:00:00", "end"),
])
def test_entries_invalid_query_parameters(client, query, field):
    snapshot_id = client.post("/api/log-snapshots", headers=auth(ADMIN_A)).json()["snapshotId"]
    response = client.get(f"/api/log-snapshots/{snapshot_id}/entries?{query}", headers=auth(ADMIN_A))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == [("open", ADMIN_A)]


def test_entries_rejects_half_window_without_fields(client):
    snapshot_id = client.post("/api/log-snapshots", headers=auth(ADMIN_A)).json()["snapshotId"]
    response = client.get(f"/api/log-snapshots/{snapshot_id}/entries?start=2026-12-01T00:00:00%2B00:00", headers=auth(ADMIN_A))
    assert response.status_code == 422
    body = response.json()
    assert body["message"] == "时间范围必须同时提供开始和结束"
    assert "fields" not in body
    assert logic().calls == [("open", ADMIN_A)]


def test_entries_rejects_reversed_window(client):
    snapshot_id = client.post("/api/log-snapshots", headers=auth(ADMIN_A)).json()["snapshotId"]
    logic().error = InvalidInputError("日志时间范围的开始必须早于结束")
    response = client.get(
        f"/api/log-snapshots/{snapshot_id}/entries"
        "?start=2026-12-31T00:00:00%2B00:00&end=2026-12-01T00:00:00%2B00:00",
        headers=auth(ADMIN_A),
    )
    assert response.status_code == 422
    body = response.json()
    assert body["errorType"] == "InvalidInputError"
    assert body["message"] == "日志时间范围的开始必须早于结束"


def test_entries_rejects_invalid_snapshot_id_before_logic(client):
    for snapshot_id in ("abc", "A" * 32, "g" * 32):
        response = client.get(f"/api/log-snapshots/{snapshot_id}/entries", headers=auth(ADMIN_A))
        assert response.status_code == 422
        assert response.json().get("fields") == ["snapshot_id"]
    # 空串使路径出现双斜杠、路由不匹配，按「请求地址不存在」处理。
    missing = client.get("/api/log-snapshots//entries", headers=auth(ADMIN_A))
    assert missing.status_code == 404


@pytest.mark.parametrize(("method", "path"), [
    ("POST", "/api/log-snapshots"),
    ("GET", f"/api/log-snapshots/{SNAPSHOT_ID}/entries"),
])
def test_snapshot_routes_require_login(client, method, path):
    response = client.request(method, path)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


def test_snapshot_routes_forbid_non_admin(client):
    logic().error = PermissionDenied("只有管理员可以执行该操作")
    denied = client.post("/api/log-snapshots", headers=auth(RECEPTIONIST))
    assert denied.status_code == 403
    assert denied.json()["action"] == "continue"
    assert denied.json()["errorType"] == "PermissionDenied"
    assert denied.json()["message"] == "只有管理员可以执行该操作"

    # 前台账号先有一份自己的快照，请求才能穿过保存处到达 Service 的权限复核。
    store = client.app.state.log_snapshot_store
    local_id = store.save(RECEPTIONIST.account_id, logic().snapshot)
    forbidden = client.get(f"/api/log-snapshots/{local_id}/entries", headers=auth(RECEPTIONIST))
    assert forbidden.status_code == 403


def test_expired_snapshot_returns_409(client):
    snapshot_id = client.post("/api/log-snapshots", headers=auth(ADMIN_A)).json()["snapshotId"]
    store = client.app.state.log_snapshot_store
    store.lifetime = timedelta(seconds=0)
    response = client.get(f"/api/log-snapshots/{snapshot_id}/entries", headers=auth(ADMIN_A))
    assert response.status_code == 409
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "ConflictError"
    assert body["message"] == "日志快照已过期，请重新创建"


def test_replaced_and_foreign_snapshots_return_404(client):
    first_id = client.post("/api/log-snapshots", headers=auth(ADMIN_A)).json()["snapshotId"]
    second_id = client.post("/api/log-snapshots", headers=auth(ADMIN_A)).json()["snapshotId"]
    assert first_id != second_id

    replaced = client.get(f"/api/log-snapshots/{first_id}/entries", headers=auth(ADMIN_A))
    assert replaced.status_code == 404
    assert replaced.json()["message"] == "日志快照不存在，请重新创建"

    foreign = client.get(f"/api/log-snapshots/{second_id}/entries", headers=auth(ADMIN_B))
    assert foreign.status_code == 404

    missing = client.get(f"/api/log-snapshots/{'f' * 32}/entries", headers=auth(ADMIN_A))
    assert missing.status_code == 404


def test_each_test_app_instance_gets_fresh_store(client):
    first_app_id = client.post("/api/log-snapshots", headers=auth(ADMIN_A)).json()["snapshotId"]
    with TestClient(create_app(settings())) as second:
        second_app_id = second.post("/api/log-snapshots", headers=auth(ADMIN_A)).json()["snapshotId"]
        ok = second.get(f"/api/log-snapshots/{second_app_id}/entries", headers=auth(ADMIN_A))
        assert ok.status_code == 200
        # 第一个应用保存的标识在第二个应用里不可见：保存处随应用隔离。
        assert second.get(f"/api/log-snapshots/{first_app_id}/entries", headers=auth(ADMIN_A)).status_code == 404
        # 第二个应用的保存处也不影响第一个应用。
        assert client.get(f"/api/log-snapshots/{second_app_id}/entries", headers=auth(ADMIN_A)).status_code == 404


def test_business_error_contract(client):
    snapshot_id = client.post("/api/log-snapshots", headers=auth(ADMIN_A)).json()["snapshotId"]

    logic().error = InvalidInputError("日志查询条件格式不正确")
    invalid = client.get(f"/api/log-snapshots/{snapshot_id}/entries", headers=auth(ADMIN_A))
    assert invalid.status_code == 422
    assert invalid.json()["errorType"] == "InvalidInputError"

    logic().error = ResourceError("读取日志快照失败")
    unavailable = client.post("/api/log-snapshots", headers=auth(ADMIN_A))
    assert unavailable.status_code == 503
    assert unavailable.json()["action"] == "exit"

    logic().error = ConflictError("冲突")
    conflict = client.get(f"/api/log-snapshots/{snapshot_id}/entries", headers=auth(ADMIN_A))
    assert conflict.status_code == 409
    assert conflict.json()["errorType"] == "ConflictError"


def test_snapshot_store_lifecycle(client):
    """过期清理只删本人记录：他人过期条目不被本次访问触碰，仍能按 409 报告。"""
    store = client.app.state.log_snapshot_store
    snapshot_id = client.post("/api/log-snapshots", headers=auth(ADMIN_A)).json()["snapshotId"]
    # 管理员 B 保存一份早已过期的快照，之后管理员 A 的访问不应清理它。
    old = LogSnapshot(captured_at=CAPTURED - timedelta(hours=1), entries=(), skipped_lines=0)
    foreign_id = store.save(ADMIN_B.account_id, old)
    store.lifetime = timedelta(seconds=0)

    own = client.get(f"/api/log-snapshots/{snapshot_id}/entries", headers=auth(ADMIN_A))
    assert own.status_code == 409

    # 管理员 B 恢复足够长的有效期后再访问自己的过期快照，仍应得到 409 而不是 404。
    store.lifetime = timedelta(minutes=10)
    foreign = client.get(f"/api/log-snapshots/{foreign_id}/entries", headers=auth(ADMIN_B))
    assert foreign.status_code == 409
    assert foreign.json()["errorType"] == "ConflictError"
