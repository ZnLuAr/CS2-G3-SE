from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import InvalidInputError, PermissionDenied, ResourceError
from src.models.contracts import (
    Actor, CoachStatsView, CsvExport, DateWindow, MembershipStats, Page,
    PageRequest, PaymentQuery, PaymentMethod, RevenueBreakdownView, RevenueView,
    SessionQuery, SessionStatsView,
)
from src.web.main import create_app
from src.web.security import TokenManager


ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
BOM = b"\xef\xbb\xbf"
NOW = datetime(2026, 12, 6, 6, 30, 0, tzinfo=timezone.utc)


class FakeReportsLogic:
    """记录调用参数并返回预设结果；设置 error 时抛出业务异常。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.revenue_view = RevenueView(
            window=DateWindow(
                start=datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc),
                end=datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc),
            ),
            total_payment_count=128, total_amount=Decimal("12345.00"),
            breakdowns=(
                RevenueBreakdownView(sale_kind="gym_card", payment_count=100, total_amount=Decimal("10000.00")),
                RevenueBreakdownView(sale_kind="lesson_package", payment_count=28, total_amount=Decimal("2345.00")),
            ),
        )
        self.stats = MembershipStats(as_of=NOW, business_date=datetime(2026, 12, 6).date(), **{
            name: 0 for name in (
                "active_member_profiles", "archived_member_profiles", "valid_duration_gym_card_count",
                "usable_visit_gym_card_count", "members_with_gym_access", "future_duration_gym_cards",
                "expired_duration_gym_cards", "exhausted_visit_gym_cards", "void_gym_cards",
                "remaining_visit_entries", "active_lesson_package_count", "future_lesson_packages",
                "expired_lesson_packages", "void_lesson_packages", "exhausted_lesson_packages",
                "remaining_lessons", "available_lessons", "reserved_lessons",
            )
        })
        self.session_page = Page(
            items=[
                SessionStatsView(
                    session_id=12, starts_at=datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc),
                    reserved_count=0, checked_in_count=0, completed_count=5, no_show_count=1,
                    cancelled_count=2, attendance_rate=Decimal("0.8333333333"),
                ),
                SessionStatsView(
                    session_id=13, starts_at=datetime(2026, 12, 2, 2, 0, tzinfo=timezone.utc),
                    reserved_count=3, checked_in_count=1, completed_count=0, no_show_count=0,
                    cancelled_count=0, attendance_rate=None,
                ),
            ],
            total=2, page=1, page_size=20,
        )
        self.coach_page = Page(
            items=[CoachStatsView(coach_id=7, coach_name="林教练", completed_sessions=12, attended_members=30)],
            total=1, page=1, page_size=20,
        )
        self.csv = CsvExport(filename="payments.csv", content=BOM + b"id,amount\n1,100.00\n", row_count=1)

    def _reply(self, name: str, result: object, *args: object) -> object:
        self.calls.append((name, *args))
        if self.error is not None:
            raise self.error
        return result

    def revenue(self, actor: Actor, window: DateWindow) -> RevenueView:
        return self._reply("revenue", self.revenue_view, actor, window)

    def membership_stats(self, actor: Actor) -> MembershipStats:
        return self._reply("membership_stats", self.stats, actor)

    def session_stats(self, actor: Actor, query: SessionQuery) -> Page[SessionStatsView]:
        # 与服务合同一致：Page 带上实际使用的分页参数。
        page = Page(items=self.session_page.items, total=self.session_page.total,
                    page=query.paging.page, page_size=query.paging.page_size)
        return self._reply("session_stats", page, actor, query)

    def coach_stats(self, actor: Actor, window: DateWindow, paging: PageRequest) -> Page[CoachStatsView]:
        page = Page(items=self.coach_page.items, total=self.coach_page.total,
                    page=paging.page, page_size=paging.page_size)
        return self._reply("coach_stats", page, actor, window, paging)

    def export_payments(self, actor: Actor, query: PaymentQuery) -> CsvExport:
        return self._reply("export_payments", self.csv, actor, query)

    def export_revenue(self, actor: Actor, window: DateWindow) -> CsvExport:
        return self._reply("export_revenue", self.csv, actor, window)

    def export_memberships(self, actor: Actor) -> CsvExport:
        return self._reply("export_memberships", self.csv, actor)

    def export_sessions(self, actor: Actor, query: SessionQuery) -> CsvExport:
        return self._reply("export_sessions", self.csv, actor, query)

    def export_coaches(self, actor: Actor, window: DateWindow) -> CsvExport:
        return self._reply("export_coaches", self.csv, actor, window)


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(reports=FakeReportsLogic())
        FakeRuntime.last = self

    def start(self, *, with_worker: bool = False) -> None:
        assert with_worker is True

    def close(self) -> None:
        pass


def settings(**web_overrides) -> AppSettings:
    web = WebConfig(token_lifetime_seconds=3600, **web_overrides)
    return AppSettings(
        timezone_name="Asia/Shanghai",
        database=DatabaseConfig(host="localhost", port=3306, database="gym_test", username="tester", password=""),
        web=web,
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


@pytest.fixture
def cross_origin_client(monkeypatch):
    import src.web.main as web_main

    monkeypatch.setattr(web_main, "App", FakeRuntime)
    monkeypatch.setenv("GYM_JWT_SECRET", "x" * 32)
    with TestClient(create_app(settings(allowed_origins=("https://a.example",)))) as client:
        yield client


def logic() -> FakeReportsLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.reports


SHANGHAI_MIDNIGHT = datetime(2026, 12, 1, 0, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
# Asia/Shanghai 的当天零点是前一天 16:00Z。
EXPECTED_WINDOW = DateWindow(
    start=datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc),
    end=datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc),
)


def test_revenue_serializes_window_breakdowns_and_totals(client):
    response = client.get("/api/reports/revenue?start=2026-12-01&end=2026-12-08", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == {
        "window": {"start": "2026-11-30T16:00:00Z", "end": "2026-12-07T16:00:00Z"},
        "totalPaymentCount": 128,
        "totalAmount": "12345.00",
        "breakdowns": [
            {"saleKind": "gym_card", "paymentCount": 100, "totalAmount": "10000.00"},
            {"saleKind": "lesson_package", "paymentCount": 28, "totalAmount": "2345.00"},
        ],
    }
    name, actor, window = logic().calls[-1]
    assert name == "revenue" and actor == ADMIN
    assert window == EXPECTED_WINDOW


def test_revenue_maps_dates_to_store_timezone_window(client):
    response = client.get("/api/reports/revenue?start=2026-12-01&end=2026-12-08", headers=auth(ADMIN))
    assert response.status_code == 200
    assert logic().calls[-1][2] == EXPECTED_WINDOW


def test_revenue_maps_dates_with_expected_utc_boundary(client):
    """门店时区 Asia/Shanghai 的 00:00 换算成 UTC 是前一天 16:00。"""
    assert EXPECTED_WINDOW.start == SHANGHAI_MIDNIGHT.astimezone(timezone.utc)
    assert EXPECTED_WINDOW.end == datetime(2026, 12, 8, 0, 0, tzinfo=ZoneInfo("Asia/Shanghai")).astimezone(timezone.utc)


@pytest.mark.parametrize("query", [
    "start=2026-02-30&end=2026-12-08",
    "start=20261101&end=2026-12-08",
    "start=2026-12-01&end=2026/12/08",
    "start=2026-12-01",
    "end=2026-12-08",
    "start=2026-12-08&end=2026-12-08",
    "start=2026-12-08&end=2026-12-01",
])
def test_revenue_rejects_invalid_dates(client, query):
    response = client.get(f"/api/reports/revenue?{query}", headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] in ("RequestValidationError", "InvalidInputError")
    assert logic().calls == []


def test_entitlements_serializes_all_membership_stats_fields(client):
    stats = FakeReportsLogic().stats
    response = client.get("/api/reports/entitlements", headers=auth(ADMIN))
    assert response.status_code == 200
    body = response.json()
    assert body["asOf"] == "2026-12-06T06:30:00Z"
    assert body["businessDate"] == "2026-12-06"
    counts = {key: value for key, value in body.items() if key not in ("asOf", "businessDate")}
    assert len(counts) == 18 and all(value == 0 for value in counts.values())
    assert body["activeMemberProfiles"] == stats.active_member_profiles


def test_entitlements_requires_admin(client):
    logic().error = PermissionDenied("当前角色无权查询此报表")
    response = client.get("/api/reports/entitlements", headers=auth(COACH))
    assert response.status_code == 403
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "PermissionDenied"
    assert body["message"] == "当前角色无权查询此报表"


def test_sessions_serializes_page_and_rate(client):
    response = client.get("/api/reports/sessions?start=2026-12-01&end=2026-12-08", headers=auth(ADMIN))
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2 and body["page"] == 1 and body["pageSize"] == 20
    first, second = body["items"]
    assert first["sessionId"] == "12" and first["startsAt"] == "2026-12-01T02:00:00Z"
    assert first["attendanceRate"] == "0.8333"
    assert second["attendanceRate"] is None


def test_sessions_maps_filters_and_paging(client):
    response = client.get(
        "/api/reports/sessions?kind=private&coachId=7&roomId=3&start=2026-12-01&end=2026-12-08"
        "&status=completed&page=2&pageSize=50",
        headers=auth(ADMIN),
    )
    assert response.status_code == 200
    name, actor, query = logic().calls[-1]
    assert name == "session_stats" and actor == ADMIN
    assert query == SessionQuery(
        kind="private", coach_id=7, room_id=3, window=EXPECTED_WINDOW,
        status="completed", paging=PageRequest(page=2, page_size=50),
    )


def test_sessions_optional_window_must_be_paired(client):
    response = client.get("/api/reports/sessions?start=2026-12-01", headers=auth(ADMIN))
    assert response.status_code == 422
    assert response.json()["message"] == "开始日期与结束日期必须同时提供"
    assert logic().calls == []


def test_sessions_rejects_bad_enum_and_id(client):
    for query in ("status=bogus", "coachId=0", "coachId=9223372036854775808", "kind=group"):
        response = client.get(f"/api/reports/sessions?{query}", headers=auth(ADMIN))
        assert response.status_code == 422
        assert response.json()["errorType"] == "RequestValidationError"
    assert logic().calls == []


def test_coaches_serializes_page(client):
    response = client.get("/api/reports/coaches?start=2026-12-01&end=2026-12-08&page=2&pageSize=50", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == {
        "items": [{"coachId": "7", "coachName": "林教练", "completedSessions": 12, "attendedMembers": 30}],
        "total": 1, "page": 2, "pageSize": 50,
    }
    name, actor, window, paging = logic().calls[-1]
    assert name == "coach_stats" and actor == ADMIN
    assert window == EXPECTED_WINDOW and paging == PageRequest(page=2, page_size=50)


def test_coaches_requires_window(client):
    response = client.get("/api/reports/coaches?end=2026-12-08", headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["fields"] == ["start"]
    assert logic().calls == []


def test_export_payments_streams_csv_with_disposition(client):
    response = client.get(
        "/api/export/payments?start=2026-12-01&end=2026-12-08&memberId=12&method=cash", headers=auth(ADMIN),
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"] == 'attachment; filename="payments.csv"'
    assert response.content.startswith(BOM)
    name, actor, query = logic().calls[-1]
    assert name == "export_payments" and actor == ADMIN
    assert query == PaymentQuery(window=EXPECTED_WINDOW, member_id=12, method="cash")


def test_export_revenue_and_coaches_map_window(client):
    for path in ("/api/export/revenue", "/api/export/coaches"):
        response = client.get(f"{path}?start=2026-12-01&end=2026-12-08", headers=auth(ADMIN))
        assert response.status_code == 200
    assert logic().calls[-2][0] == "export_revenue" and logic().calls[-1][0] == "export_coaches"
    for call in logic().calls[-2:]:
        assert call[2] == EXPECTED_WINDOW


def test_export_sessions_ignores_paging_params(client):
    response = client.get(
        "/api/export/sessions?start=2026-12-01&end=2026-12-08&page=3&pageSize=99", headers=auth(ADMIN),
    )
    assert response.status_code == 200
    name, actor, query = logic().calls[-1]
    assert name == "export_sessions"
    assert query == SessionQuery(window=EXPECTED_WINDOW, paging=PageRequest(page=1, page_size=20))


def test_export_limit_returns_422(client):
    logic().error = InvalidInputError("导出超过 10000 行，请缩小筛选范围")
    response = client.get("/api/export/payments", headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["message"] == "导出超过 10000 行，请缩小筛选范围"


def test_export_resource_error_maps_503_exit(client):
    logic().error = ResourceError("导出读取快照失败")
    response = client.get("/api/export/payments", headers=auth(ADMIN))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "exit"
    assert body["message"] == "服务暂时不可用，请联系维护人员检查。"


def test_export_filename_falls_back_when_unsafe(client):
    logic().csv = CsvExport(filename="pay;ments.csv", content=BOM + b"x\n", row_count=1)
    response = client.get("/api/export/payments", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="export.csv"'


def test_export_unauthenticated_is_401(client):
    response = client.get("/api/export/payments")
    assert response.status_code == 401
    assert response.json()["action"] == "login"


def test_reports_routes_are_registered(client):
    openapi = client.get("/openapi.json").json()
    expected = {
        "/api/reports/revenue", "/api/reports/entitlements", "/api/reports/sessions", "/api/reports/coaches",
        "/api/export/payments", "/api/export/revenue", "/api/export/memberships", "/api/export/sessions",
        "/api/export/coaches",
    }
    assert expected <= set(openapi["paths"])


def test_cors_exposes_content_disposition(cross_origin_client):
    response = cross_origin_client.get("/api/export/payments", headers={"Origin": "https://a.example", **auth(ADMIN)})
    assert response.status_code == 200
    assert response.headers["access-control-expose-headers"] == "Content-Disposition"


def test_pagination_bounds_rejected_before_logic(client):
    for path, query in (
        ("/api/reports/sessions", "pageSize=101"),
        ("/api/reports/sessions", "page=0"),
        ("/api/reports/coaches?start=2026-12-01&end=2026-12-08", "pageSize=101"),
    ):
        response = client.get(f"{path}?{query}", headers=auth(ADMIN))
        assert response.status_code == 422
    assert logic().calls == []
