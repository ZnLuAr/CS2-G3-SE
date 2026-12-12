from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import ConflictError, InvalidInputError, InvalidState, NotFoundError, PermissionDenied
from src.errors.storage import OutcomeUnknownError, StorageError
from src.models.contracts import Actor, Page, PageRequest, ReviewInput, ReviewQuery, ReviewView
from src.web.main import create_app
from src.web.security import TokenManager


MEMBER = Actor(account_id=2, role="member", member_id=11, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
RECEPTIONIST = Actor(account_id=5, role="receptionist", member_id=None, coach_id=None)
CREATED = datetime(2026, 10, 19, 2, 0, 0, tzinfo=timezone.utc)
BIG_ID = 2**53 + 1
REVIEW = ReviewView(
    id=BIG_ID, booking_id=8, member_id=11, session_id=5, coach_id=13,
    rating=4, comment=" 教练很专业 ", created_at=CREATED,
)


def expected_view(view: ReviewView, created: str = "2026-10-19T02:00:00Z") -> dict:
    return {
        "id": str(view.id), "bookingId": str(view.booking_id), "memberId": str(view.member_id),
        "sessionId": str(view.session_id), "coachId": str(view.coach_id), "rating": view.rating,
        "comment": view.comment, "createdAt": created,
    }


class FakeReviewLogic:
    """记录调用参数并返回预设结果；设置 error 时抛出业务异常。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view = REVIEW
        self.page = Page(items=[REVIEW], total=1, page=1, page_size=20)

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def list_reviews(self, actor: Actor, query: ReviewQuery) -> Page[ReviewView]:
        self.calls.append(("list", actor, query))
        page = Page(items=self.page.items, total=self.page.total, page=query.paging.page, page_size=query.paging.page_size)
        return self._reply(page)

    def create_review(self, actor: Actor, data: ReviewInput) -> ReviewView:
        self.calls.append(("create", actor, data))
        return self._reply(self.view)

    def get_review(self, actor: Actor, review_id: int) -> ReviewView:
        self.calls.append(("get", actor, review_id))
        return self._reply(self.view)


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(reviews=FakeReviewLogic())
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


def logic() -> FakeReviewLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.reviews


def test_list_maps_query_parameters_and_serializes_camel_case(client):
    response = client.get(
        "/api/reviews?page=2&pageSize=50&memberId=12&coachId=13", headers=auth(ADMIN),
    )
    assert response.status_code == 200
    assert response.json() == {
        "items": [expected_view(REVIEW)], "total": 1, "page": 2, "pageSize": 50,
    }
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == ADMIN
    assert query == ReviewQuery(member_id=12, coach_id=13, paging=PageRequest(page=2, page_size=50))


def test_list_defaults_to_first_page_of_twenty_without_filters(client):
    response = client.get("/api/reviews", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    assert logic().calls[-1][2] == ReviewQuery()


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=x", "page"), ("pageSize=0", "pageSize"), ("pageSize=101", "pageSize"),
    ("memberId=abc", "memberId"), ("memberId=01", "memberId"), ("memberId=9223372036854775808", "memberId"),
    ("coachId=abc", "coachId"), ("coachId=01", "coachId"),
])
def test_list_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/reviews?{query}", headers=auth(ADMIN))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == []


@pytest.mark.parametrize(("method", "path", "body"), [
    ("GET", "/api/reviews", None),
    ("POST", "/api/reviews", {"bookingId": "8", "rating": 5, "comment": ""}),
    ("GET", "/api/reviews/12", None),
])
def test_review_routes_require_login(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


def test_business_errors_keep_the_shared_contract(client):
    logic().error = PermissionDenied("当前角色无权查看评价")
    denied = client.get("/api/reviews", headers=auth(RECEPTIONIST))
    assert denied.status_code == 403
    assert denied.json()["action"] == "continue" and denied.json()["errorType"] == "PermissionDenied"
    assert denied.json()["message"] == "当前角色无权查看评价"

    logic().error = PermissionDenied("只有会员可以提交本人课程的评价")
    denied_create = client.post(
        "/api/reviews", headers=auth(COACH), json={"bookingId": "8", "rating": 5, "comment": ""},
    )
    assert denied_create.status_code == 403
    assert denied_create.json()["message"] == "只有会员可以提交本人课程的评价"

    logic().error = PermissionDenied("当前角色无权查看评价")
    denied_detail = client.get("/api/reviews/12", headers=auth(RECEPTIONIST))
    assert denied_detail.status_code == 403

    logic().error = NotFoundError("这条预约编号不存在，或不是你本人的预约")
    missing = client.get("/api/reviews/999", headers=auth(MEMBER))
    assert missing.status_code == 404
    assert missing.json()["action"] == "continue"

    logic().error = StorageError("查询评价失败")
    unavailable = client.get("/api/reviews/999", headers=auth(MEMBER))
    assert unavailable.status_code == 503
    assert unavailable.json()["action"] == "exit"


def test_create_maps_body_fields_without_stripping_comment(client):
    response = client.post(
        "/api/reviews", headers=auth(MEMBER), json={"bookingId": "8", "rating": 4, "comment": " 教练很专业 "},
    )
    assert response.status_code == 200
    assert response.json() == expected_view(REVIEW)
    name, actor, data = logic().calls[-1]
    assert name == "create" and actor == MEMBER
    assert data == ReviewInput(booking_id=8, rating=4, comment=" 教练很专业 ")


@pytest.mark.parametrize(("body", "fields"), [
    ({"rating": 5, "comment": ""}, ["bookingId"]),
    ({"bookingId": "8", "comment": ""}, ["rating"]),
    ({"bookingId": "8", "rating": 5}, ["comment"]),
    ({"bookingId": "8", "rating": 4.5, "comment": ""}, ["rating"]),
    ({"bookingId": "8", "rating": 4.0, "comment": ""}, ["rating"]),
    ({"bookingId": "8", "rating": "4", "comment": ""}, ["rating"]),
    ({"bookingId": "8", "rating": True, "comment": ""}, ["rating"]),
    ({"bookingId": "8", "rating": 0, "comment": ""}, ["rating"]),
    ({"bookingId": "8", "rating": 6, "comment": ""}, ["rating"]),
    ({"bookingId": "8", "rating": 5, "comment": "", "extra": 1}, ["extra"]),
])
def test_invalid_create_shape_lists_fields_without_echoing_values(client, body, fields):
    response = client.post("/api/reviews", headers=auth(MEMBER), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields
    assert logic().calls == []


def test_service_input_errors_keep_contract(client):
    logic().error = InvalidInputError("评价留言最多 1000 字")
    too_long = client.post("/api/reviews", headers=auth(MEMBER), json={"bookingId": "8", "rating": 5, "comment": "x" * 1001})
    assert too_long.status_code == 422
    body = too_long.json()
    assert body["action"] == "continue" and body["errorType"] == "InvalidInputError"
    assert body["message"] == "评价留言最多 1000 字"

    logic().error = InvalidState("这条预约还没有完成，完成后才能评价")
    not_completed = client.post("/api/reviews", headers=auth(MEMBER), json={"bookingId": "8", "rating": 5, "comment": ""})
    assert not_completed.status_code == 409
    assert not_completed.json()["errorType"] == "InvalidState"

    logic().error = ConflictError("这条预约已经评价过了")
    conflict = client.post("/api/reviews", headers=auth(MEMBER), json={"bookingId": "8", "rating": 5, "comment": ""})
    assert conflict.status_code == 409
    assert conflict.json()["errorType"] == "ConflictError"


def test_create_reports_unknown_outcome_with_identifiers(client):
    logic().error = OutcomeUnknownError("提交结果未知", request_id="verify", record_id=12)
    response = client.post("/api/reviews", headers=auth(MEMBER), json={"bookingId": "8", "rating": 5, "comment": ""})
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["recordId"] == "12"


@pytest.mark.parametrize("review_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_path_id_is_rejected_before_logic(client, review_id):
    response = client.get(f"/api/reviews/{review_id}", headers=auth(MEMBER))
    assert response.status_code == 422
    assert response.json()["fields"] == ["review_id"]
    assert logic().calls == []


def test_detail_passes_bigint_id_as_int(client):
    response = client.get(f"/api/reviews/{BIG_ID}", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json()["id"] == str(BIG_ID)
    assert logic().calls[-1] == ("get", MEMBER, BIG_ID)


def test_naive_datetimes_are_serialized_as_utc(client):
    logic().view = ReviewView(
        id=7, booking_id=8, member_id=11, session_id=5, coach_id=13,
        rating=5, comment="很好", created_at=datetime(2026, 10, 19, 2, 0, 0),
    )
    response = client.get("/api/reviews/7", headers=auth(MEMBER))
    assert response.status_code == 200
    assert response.json()["createdAt"] == "2026-10-19T02:00:00Z"
