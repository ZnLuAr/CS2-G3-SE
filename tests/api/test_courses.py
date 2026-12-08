"""课程模板路由的替身测试：路由把 HTTP 请求转成 CourseLogic 的入参并转换返回类型。

替身只替换 logic.courses，不依赖真实 Logic 与数据库；角色权限与输入校验由 Service 兜底，
这里只断言路由层的行为（类型转换、错误映射、422 的 fields）。
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.config import AppSettings, DatabaseConfig, WebConfig
from src.errors.business import InvalidInputError, NotFoundError, PermissionDenied
from src.errors.storage import OutcomeUnknownError, StorageError
from src.models.contracts import Actor, CourseInput, CourseView, NamedQuery, Page, PageRequest
from src.web.main import create_app
from src.web.security import TokenManager


ADMIN = Actor(account_id=4, role="admin", member_id=None, coach_id=None)
RECEPTIONIST = Actor(account_id=1, role="receptionist", member_id=None, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=13)
MEMBER = Actor(account_id=2, role="member", member_id=21, coach_id=None)
CREATED = datetime(2026, 10, 19, 2, 0, 0, tzinfo=timezone.utc)
BIG_ID = 2**53 + 1
VIEW = CourseView(
    id=7, name="体态评估", description="入门评估", kind="private",
    duration_minutes=60, is_active=True, created_at=CREATED, updated_at=CREATED,
)


def expected_view(view: CourseView, created: str = "2026-10-19T02:00:00Z") -> dict:
    return {
        "id": str(view.id), "name": view.name, "description": view.description, "kind": view.kind,
        "durationMinutes": view.duration_minutes, "isActive": view.is_active,
        "createdAt": created, "updatedAt": created,
    }


class FakeCourseLogic:
    """记录调用参数并返回预设结果；设置 error 时抛出业务异常。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Exception | None = None
        self.view = VIEW

    def _reply(self, result: object) -> object:
        if self.error is not None:
            raise self.error
        return result

    def _view_with(self, course_id: int) -> CourseView:
        """返回带请求编号的模板；真实 Logic 里返回的就是这条记录，编号与路径一致。"""
        view = self.view
        if course_id == view.id:
            return view
        return CourseView(
            id=course_id, name=view.name, description=view.description, kind=view.kind,
            duration_minutes=view.duration_minutes, is_active=view.is_active,
            created_at=view.created_at, updated_at=view.updated_at,
        )

    def list_courses(self, actor: Actor, query: NamedQuery) -> Page[CourseView]:
        self.calls.append(("list", actor, query))
        # 与服务合同一致：Page 带上实际使用的分页参数。
        return self._reply(Page(items=[self.view], total=1, page=query.paging.page, page_size=query.paging.page_size))

    def create_course(self, actor: Actor, data: CourseInput) -> CourseView:
        self.calls.append(("create", actor, data))
        return self._reply(self.view)

    def get_course(self, actor: Actor, course_id: int) -> CourseView:
        self.calls.append(("get", actor, course_id))
        return self._reply(self._view_with(course_id))

    def update_course(self, actor: Actor, course_id: int, data: CourseInput) -> CourseView:
        self.calls.append(("update", actor, course_id, data))
        return self._reply(self._view_with(course_id))

    def set_course_active(self, actor: Actor, course_id: int, is_active: bool) -> CourseView:
        self.calls.append(("set_active", actor, course_id, is_active))
        return self._reply(self._view_with(course_id))


class FakeRuntime:
    last: FakeRuntime | None = None

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.logic_bundle = SimpleNamespace(courses=FakeCourseLogic())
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


def logic() -> FakeCourseLogic:
    assert FakeRuntime.last is not None
    return FakeRuntime.last.logic_bundle.courses


def test_list_maps_query_parameters_and_serializes_camel_case(client):
    response = client.get("/api/courses?page=2&pageSize=50&keyword=体态&isActive=false", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json() == {
        "items": [expected_view(VIEW)], "total": 1, "page": 2, "pageSize": 50,
    }
    name, actor, query = logic().calls[-1]
    assert name == "list" and actor == ADMIN
    assert query == NamedQuery(keyword="体态", is_active=False, paging=PageRequest(page=2, page_size=50))


def test_list_defaults_to_first_page_of_twenty_without_filters(client):
    response = client.get("/api/courses", headers=auth(ADMIN))
    assert response.status_code == 200
    assert response.json()["page"] == 1 and response.json()["pageSize"] == 20
    name, _, query = logic().calls[-1]
    assert name == "list"
    assert query == NamedQuery(keyword="", is_active=None, paging=PageRequest(page=1, page_size=20))


@pytest.mark.parametrize(("query", "field"), [
    ("page=0", "page"), ("page=abc", "page"), ("page=1.5", "page"),
    ("pageSize=0", "pageSize"), ("pageSize=101", "pageSize"), ("isActive=maybe", "isActive"),
])
def test_list_rejects_invalid_query_parameters_before_logic(client, query, field):
    response = client.get(f"/api/courses?{query}", headers=auth(RECEPTIONIST))
    assert response.status_code == 422
    body = response.json()
    assert body["action"] == "continue" and body["errorType"] == "RequestValidationError"
    assert body["fields"] == [field]
    assert logic().calls == []


WRITE_ROUTES = [
    ("POST", "/api/courses", {"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 60}),
    ("GET", "/api/courses/7", None),
    ("PUT", "/api/courses/7", {"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 60}),
    ("POST", "/api/courses/7/active", {"isActive": True}),
]


@pytest.mark.parametrize(("method", "path", "body"), WRITE_ROUTES)
def test_course_routes_require_login(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["action"] == "login"


def test_course_routes_reject_non_admin_writes_with_403(client):
    logic().error = PermissionDenied("只有管理员可以维护课程模板")
    created = client.post(
        "/api/courses", headers=auth(RECEPTIONIST),
        json={"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 60},
    )
    assert created.status_code == 403
    assert created.json()["action"] == "continue"
    assert created.json()["message"] == "只有管理员可以维护课程模板"

    updated = client.put(
        "/api/courses/7", headers=auth(COACH),
        json={"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 60},
    )
    assert updated.status_code == 403 and updated.json()["message"] == "只有管理员可以维护课程模板"

    logic().error = PermissionDenied("只有管理员可以归档或恢复课程模板")
    toggled = client.post("/api/courses/7/active", headers=auth(MEMBER), json={"isActive": True})
    assert toggled.status_code == 403
    assert toggled.json()["message"] == "只有管理员可以归档或恢复课程模板"
    assert logic().calls[-1] == ("set_active", MEMBER, 7, True)


@pytest.mark.parametrize("actor", [MEMBER, COACH, RECEPTIONIST, ADMIN])
def test_list_and_detail_serve_all_four_roles(client, actor):
    listed = client.get("/api/courses", headers=auth(actor))
    assert listed.status_code == 200 and listed.json()["items"][0]["id"] == "7"
    detailed = client.get("/api/courses/7", headers=auth(actor))
    assert detailed.status_code == 200 and detailed.json() == expected_view(VIEW)


def test_storage_error_maps_to_503_exit(client):
    logic().error = StorageError("查询课程模板失败")
    response = client.get("/api/courses/7", headers=auth(RECEPTIONIST))
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "exit"
    assert body["message"] == "服务暂时不可用，请联系维护人员检查。"


def test_create_maps_body_fields(client):
    response = client.post(
        "/api/courses", headers=auth(ADMIN),
        json={"name": " 体态评估 ", "description": None, "kind": "private", "durationMinutes": 60},
    )
    assert response.status_code == 200
    assert response.json() == expected_view(VIEW)
    name, actor, data = logic().calls[-1]
    assert name == "create" and actor == ADMIN
    # 名称原样交给 Service 去空白并校验，路由层不做长度限制。
    assert data == CourseInput(name=" 体态评估 ", description=None, kind="private", duration_minutes=60)


def test_create_reports_unknown_outcome_without_identifiers(client):
    logic().error = OutcomeUnknownError("事务提交结果未知")
    response = client.post(
        "/api/courses", headers=auth(ADMIN),
        json={"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 60},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    # 异常在服务返回前抛出，新模板的编号还不知道：没有可核实的编号，前端按名称筛选人工核对。
    assert body["requestId"] is None and body["recordId"] is None
    assert body["message"] == "服务暂时不可用，请联系维护人员检查。"


def test_create_unknown_outcome_with_record_id_reports_record_id(client):
    # 编号由 CourseLogic.create_course 在提交阶段失败时回填进异常（回填逻辑见 tests/unit/test_course_logic.py）；
    # 这里只测 Web 层的映射：503 verify 的错误体把异常带回的编号原样输出，前端按它查询详情核实结果。
    logic().error = OutcomeUnknownError("事务提交结果未知", record_id=7)
    response = client.post(
        "/api/courses", headers=auth(ADMIN),
        json={"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 60},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    assert body["requestId"] is None and body["recordId"] == "7"
    assert body["message"] == "服务暂时不可用，请联系维护人员检查。"


@pytest.mark.parametrize(("body", "fields"), [
    ({"description": None, "kind": "private", "durationMinutes": 60}, ["name"]),
    ({"name": 12, "description": None, "kind": "private", "durationMinutes": 60}, ["name"]),
    ({"name": "体态评估", "kind": "private", "durationMinutes": 60}, ["description"]),
    ({"name": "体态评估", "description": None, "kind": "group", "durationMinutes": 60}, ["kind"]),
    ({"name": "体态评估", "description": None, "kind": "private", "durationMinutes": "60"}, ["durationMinutes"]),
    ({"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 60.0}, ["durationMinutes"]),
    ({"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 0}, ["durationMinutes"]),
    ({"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 151}, ["durationMinutes"]),
    ({"name": "体态评估", "description": None, "kind": "private", "durationMinutes": True}, ["durationMinutes"]),
    ({"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 60, "extra": 1}, ["extra"]),
])
def test_invalid_create_shape_lists_fields_without_echoing_values(client, body, fields):
    response = client.post("/api/courses", headers=auth(RECEPTIONIST), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields
    # 错误响应不回显输入值。
    assert "体态评估" not in response.text


@pytest.mark.parametrize("course_id", ["abc", "01", "0", "-1", "1.0", "9223372036854775808"])
def test_invalid_path_id_is_rejected_before_logic(client, course_id):
    responses = (
        client.get(f"/api/courses/{course_id}", headers=auth(RECEPTIONIST)),
        client.put(f"/api/courses/{course_id}", headers=auth(RECEPTIONIST), json={"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 60}),
        client.post(f"/api/courses/{course_id}/active", headers=auth(RECEPTIONIST), json={"isActive": True}),
    )
    for response in responses:
        assert response.status_code == 422
        assert response.json()["fields"] == ["course_id"]
    assert logic().calls == []


@pytest.mark.parametrize(("path", "method", "body"), [
    ("/api/courses/{}", "GET", None),
    ("/api/courses/{}/active", "POST", {"isActive": True}),
    ("/api/courses/{}", "PUT", {"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 60}),
])
@pytest.mark.parametrize(("course_id", "expected"), [(BIG_ID, BIG_ID), ("12", 12)])
def test_detail_update_and_status_pass_bigint_id_as_int(client, path, method, body, course_id, expected):
    response = client.request(method, path.format(course_id), headers=auth(ADMIN), json=body)
    assert response.status_code == 200
    assert response.json()["id"] == str(expected)
    name, _, passed_id = logic().calls[-1][:3]
    # Logic 收到的是 int（BIGINT 编号不在小整数缓存里，用值与类型双重断言）。
    assert name in ("get", "set_active", "update") and type(passed_id) is int
    assert passed_id == expected


@pytest.mark.parametrize(("method", "path", "body"), [
    ("GET", "/api/courses/999", None),
    ("PUT", "/api/courses/999", {"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 60}),
    ("POST", "/api/courses/999/active", {"isActive": True}),
])
def test_detail_update_and_status_not_found_map_to_404(client, method, path, body):
    logic().error = NotFoundError("课程模板不存在")
    response = client.request(method, path, headers=auth(ADMIN), json=body)
    assert response.status_code == 404
    assert response.json()["action"] == "continue"
    assert response.json()["message"] == "课程模板不存在"


SERVICE_MESSAGES = [
    "课程名称须为 1 至 100 字",
    "课程说明须为空或 1 至 1000 字",
    "课程类型当前只支持私教",
    "默认时长须为 1 至 150 的整数分钟",
]


@pytest.mark.parametrize("message", SERVICE_MESSAGES)
def test_service_validation_error_maps_to_422_without_fields(client, message):
    logic().error = InvalidInputError(message)
    response = client.post(
        "/api/courses", headers=auth(ADMIN),
        json={"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 60},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["message"] == message
    assert "fields" not in body or body["fields"] in (None, [])


@pytest.mark.parametrize("is_active", [True, False])
def test_set_active_maps_body_flag(client, is_active):
    response = client.post("/api/courses/7/active", headers=auth(ADMIN), json={"isActive": is_active})
    assert response.status_code == 200
    assert response.json() == expected_view(VIEW)
    assert logic().calls[-1] == ("set_active", ADMIN, 7, is_active)
    assert type(logic().calls[-1][3]) is bool


@pytest.mark.parametrize(("body", "fields"), [
    ({}, ["isActive"]),
    ({"isActive": None}, ["isActive"]),
    ({"isActive": "archived"}, ["isActive"]),
    ({"isActive": []}, ["isActive"]),
    ({"isActive": True, "extra": 1}, ["extra"]),
])
def test_invalid_active_shape_lists_fields(client, body, fields):
    response = client.post("/api/courses/7/active", headers=auth(ADMIN), json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == fields


@pytest.mark.parametrize(("method", "path", "body"), [
    ("PUT", "/api/courses/7", {"name": "体态评估", "description": None, "kind": "private", "durationMinutes": 60}),
    ("POST", "/api/courses/7/active", {"isActive": True}),
])
def test_update_and_set_active_report_unknown_outcome_with_record_id(client, method, path, body):
    # 与 Logic 一致：这两个事务带 record_id=course_id，异常里保存了核实编号。
    logic().error = OutcomeUnknownError("事务提交结果未知", record_id=7)
    response = client.request(method, path, headers=auth(ADMIN), json=body)
    assert response.status_code == 503
    body = response.json()
    assert body["action"] == "verify" and body["errorType"] == "OutcomeUnknownError"
    # 修改与归档恢复的事务带模板编号：recordId 是路径里的编号，requestId 为 null。
    assert body["requestId"] is None and body["recordId"] == "7"


def test_naive_datetimes_are_serialized_as_utc(client):
    logic().view = CourseView(
        id=7, name="体态评估", description=None, kind="private",
        duration_minutes=60, is_active=True,
        created_at=datetime(2026, 10, 19, 2, 0, 0), updated_at=datetime(2026, 10, 19, 2, 0, 0),
    )
    response = client.get("/api/courses/7", headers=auth(RECEPTIONIST))
    assert response.status_code == 200
    assert response.json()["createdAt"] == "2026-10-19T02:00:00Z"
    assert response.json()["updatedAt"] == "2026-10-19T02:00:00Z"
