"""课程标签路由的 API 用例：参数映射、序列化、异常映射与请求校验。"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import ConflictError, NotFoundError, PermissionDenied
from src.errors.storage import OutcomeUnknownError
from src.models.contracts import (
    Actor,
    CourseTagInput,
    CourseTagRemovalView,
    CourseTagView,
    Page,
    PageRequest,
)
from src.web.main import create_app
from src.web.security import TokenManager


ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
MEMBER = Actor(account_id=5, role="member", member_id=15, coach_id=None)
CREATED = datetime(2026, 10, 19, 2, 0, 0, tzinfo=timezone.utc)
BIG_ID = 2**53 + 1
STRENGTH = CourseTagView(course_id=7, tag="strength", created_at=CREATED)
CARDIO = CourseTagView(course_id=7, tag="cardio", created_at=CREATED)
BIG_TAG = CourseTagView(course_id=BIG_ID, tag="strength", created_at=CREATED)
REMOVED = CourseTagRemovalView(course_id=7, tag="strength", removed=True)
KEPT = CourseTagRemovalView(course_id=7, tag="strength", removed=False)


class FakeRecommendationLogic:
    """记录调用参数并返回预设结果；设置 error 时抛出业务异常。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view = STRENGTH
        self.page = Page(items=[CARDIO, STRENGTH], total=2, page=1, page_size=20)
        self.removal = REMOVED

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def list_course_tags(self, actor: Actor, course_id: int, paging: PageRequest) -> Page[CourseTagView]:
        self.calls.append(("list", actor, course_id, paging))
        # 与服务合同一致：Page 带上实际使用的分页参数。
        page = Page(items=self.page.items, total=self.page.total, page=paging.page, page_size=paging.page_size)
        return self._reply(page)

    def add_course_tag(self, actor: Actor, data: CourseTagInput) -> CourseTagView:
        self.calls.append(("add", actor, data))
        return self._reply(self.view)

    def remove_course_tag(self, actor: Actor, course_id: int, tag: str) -> CourseTagRemovalView:
        self.calls.append(("remove", actor, course_id, tag))
        return self._reply(self.removal)


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(recommendations=FakeRecommendationLogic())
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


def logic() -> FakeRecommendationLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.recommendations


def expected_tag(view: CourseTagView) -> dict:
    return {"courseId": str(view.course_id), "tag": view.tag, "createdAt": "2026-10-19T02:00:00Z"}


def test_list_maps_path_and_query_and_serializes_camel_case(client):
    response = client.get("/api/courses/7/tags?page=2&pageSize=50", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json() == {
        "items": [expected_tag(CARDIO), expected_tag(STRENGTH)], "total": 2, "page": 2, "pageSize": 50,
    }
    name, actor, course_id, paging = logic().calls[-1]
    assert name == "list" and actor == RECEPTIONIST and course_id == 7
    assert paging == PageRequest(page=2, page_size=50)


def test_list_defaults_to_first_page_of_twenty(client):
    response = client.get("/api/courses/7/tags", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    assert logic().calls[-1][3] == PageRequest()


def test_list_passes_bigint_course_id_and_returns_string(client):
    logic().page = Page(items=[BIG_TAG], total=1, page=1, page_size=20)
    response = client.get(f"/api/courses/{BIG_ID}/tags", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["items"] == [expected_tag(BIG_TAG)]
    assert logic().calls[-1][2] == BIG_ID


def test_add_maps_body_and_path_to_input(client):
    response = client.post("/api/courses/7/tags", headers=auth(ADMIN), json={"tag": "strength"})
    assert response.status_code == 200
    assert response.json() == expected_tag(STRENGTH)
    name, actor, data = logic().calls[-1]
    assert name == "add" and actor == ADMIN
    assert data == CourseTagInput(course_id=7, tag="strength")


def test_remove_reports_removal_result(client):
    response = client.post("/api/courses/7/tags/remove", headers=auth(ADMIN), json={"tag": "strength"})
    assert response.status_code == 200
    assert response.json() == {"courseId": "7", "tag": "strength", "removed": True}
    assert logic().calls[-1] == ("remove", ADMIN, 7, "strength")


def test_repeated_removal_reports_removed_false(client):
    logic().removal = KEPT
    response = client.post("/api/courses/7/tags/remove", headers=auth(ADMIN), json={"tag": "strength"})
    assert response.status_code == 200
    assert response.json() == {"courseId": "7", "tag": "strength", "removed": False}


@pytest.mark.parametrize("actor", [ADMIN, RECEPTIONIST, COACH, MEMBER])
def test_route_passes_each_actor_as_is(client, actor):
    response = client.get("/api/courses/7/tags", headers=auth(actor))
    assert response.status_code == 200
    assert logic().calls[-1][1] == actor


def test_receptionist_add_is_denied_with_forbidden(client):
    logic().error = PermissionDenied("只有管理员可以维护课程标签")
    response = client.post("/api/courses/7/tags", headers=auth(RECEPTIONIST), json={"tag": "strength"})
    assert response.status_code == 403
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "PermissionDenied"
    assert body["message"] == "只有管理员可以维护课程标签"


def test_business_errors_keep_the_shared_contract(client):
    logic().error = NotFoundError("课程不存在")
    missing = client.get("/api/courses/999/tags", headers=auth(RECEPTIONIST))
    assert missing.status_code == 404
    assert missing.json()["action"] == "continue" and missing.json()["errorType"] == "NotFoundError"

    logic().error = ConflictError("课程已有相同标签")
    conflict = client.post("/api/courses/7/tags", headers=auth(ADMIN), json={"tag": "strength"})
    assert conflict.status_code == 409
    assert conflict.json()["errorType"] == "ConflictError"


def test_add_reports_unknown_outcome(client):
    # 提交结果未知：503、动作是核实，两个编号为 null，消息固定，异常自带的消息不进响应。
    logic().error = OutcomeUnknownError("提交结果未知")
    response = client.post("/api/courses/7/tags", headers=auth(ADMIN), json={"tag": "strength"})
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] is None and body["recordId"] is None
    assert body["message"] == "请求结果尚未确认，请查询原请求"
    assert "提交结果未知" not in response.text


def test_naive_created_at_is_serialized_as_utc(client):
    # 列表路由经 from_page 逐项调用 from_view：无时区的 created_at 按 UTC 解释，输出带 Z 后缀。
    logic().page = Page(
        items=[CourseTagView(course_id=7, tag="strength", created_at=datetime(2026, 10, 19, 2, 0, 0))],
        total=1,
        page=1,
        page_size=20,
    )
    response = client.get("/api/courses/7/tags", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json()["items"][-1]["createdAt"] == "2026-10-19T02:00:00Z"


@pytest.mark.parametrize("course_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_path_id_is_rejected_before_logic(client, course_id):
    responses = (
        client.get(f"/api/courses/{course_id}/tags", headers=auth(RECEPTIONIST)),
        client.post(f"/api/courses/{course_id}/tags", headers=auth(RECEPTIONIST), json={"tag": "strength"}),
        client.post(f"/api/courses/{course_id}/tags/remove", headers=auth(RECEPTIONIST), json={"tag": "strength"}),
    )
    for response in responses:
        assert response.status_code == 422
        assert response.json()["fields"] == ["course_id"]
    assert logic().calls == []


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=x", "page"), ("pageSize=0", "pageSize"), ("pageSize=101", "pageSize"),
])
def test_invalid_query_parameters_are_rejected_before_logic(client, query, field):
    response = client.get(f"/api/courses/7/tags?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    assert response.json()["fields"] == [field]
    assert logic().calls == []


@pytest.mark.parametrize(("body", "fields"), [
    ({"tag": "strength", "extra": 1}, ["extra"]),
    ({}, ["tag"]),
    ({"tag": 123}, ["tag"]),
])
def test_invalid_body_shape_lists_fields_without_echoing_values(client, body, fields):
    for path in ("/api/courses/7/tags", "/api/courses/7/tags/remove"):
        response = client.post(path, headers=auth(RECEPTIONIST), json=body)
        assert response.status_code == 422
        assert response.json()["fields"] == fields
    assert logic().calls == []


@pytest.mark.parametrize(("method", "path", "body"), [
    ("GET", "/api/courses/7/tags", None),
    ("POST", "/api/courses/7/tags", {"tag": "strength"}),
    ("POST", "/api/courses/7/tags/remove", {"tag": "strength"}),
])
def test_tag_routes_require_login(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["action"] == "login"
