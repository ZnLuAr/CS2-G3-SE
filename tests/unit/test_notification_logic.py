"""通知用例层的事务边界与成功日志：用替身服务验证会话释放、提交、回滚、异常映射与日志调用，不连接数据库。"""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import Mock, call

import pytest
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from src.db.notification_repo import NOTIFICATION_READ_KEY
from src.errors import NotFoundError, OutcomeUnknownError, PermissionDenied, StorageError
from src.logic.notification_logic import NotificationLogic
from src.models.contracts import Actor, NotificationQuery, NotificationReadResultView, NotificationView, Page
from src.services.notification_service import NotificationService


NOW = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)
MEMBER = Actor(account_id=1, role="member", member_id=10, coach_id=None)
QUERY = NotificationQuery(unread_only=True)
PAGE = Page(items=[], total=0, page=1, page_size=20)
VIEW = NotificationView(
    id=7, member_id=10, session_id=30, kind="waitlist_promoted", title="候补递补成功：私教体验",
    body="正文", created_at=NOW, read_at=NOW,
)
RESULT = NotificationReadResultView(member_id=10, updated_count=2, read_at=NOW)
READ_SUCCESS = {"operation": "notification.read", "outcome": "success", "actor_id": 1, "result_id": 7}
READ_ALL_SUCCESS = {"operation": "notification.read_all", "outcome": "success", "actor_id": 1, "result_id": None}


def failure(code):
    return OperationalError("UPDATE notifications", {}, Exception(code, "driver details with table names"))


@pytest.fixture
def parts():
    session = Mock(spec=Session)
    session.info = {}
    factory = Mock(return_value=nullcontext(session))
    service = Mock(spec=NotificationService)
    return session, factory, service


@pytest.fixture
def events(monkeypatch):
    """收集用例层发出的成功日志调用（关键字参数）。"""
    captured = []
    monkeypatch.setattr("src.logic.notification_logic.log_event", lambda *args, **kwargs: captured.append(kwargs))
    return captured


def test_list_uses_one_session_and_commits_before_release(parts):
    session, factory, service = parts
    service.list_notifications.return_value = PAGE

    assert NotificationLogic(factory, service).list_notifications(MEMBER, QUERY) == PAGE

    service.list_notifications.assert_called_once_with(session, MEMBER, QUERY)
    session.commit.assert_called_once_with()
    session.rollback.assert_not_called()
    factory.assert_called_once_with()


@pytest.mark.parametrize("invoke,message", [
    (lambda logic: logic.list_notifications(MEMBER, QUERY), "查询通知失败"),
    (lambda logic: logic.mark_read(MEMBER, 7), "标记通知已读失败"),
    (lambda logic: logic.mark_all_read(MEMBER), "标记全部通知已读失败"),
])
def test_storage_failures_roll_back_and_hide_driver_details(parts, invoke, message):
    session, factory, service = parts
    for method in (service.list_notifications, service.mark_read, service.mark_all_read):
        method.side_effect = failure(1205)
    logic = NotificationLogic(factory, service)

    with pytest.raises(StorageError) as caught:
        invoke(logic)

    assert str(caught.value) == message
    assert not isinstance(caught.value, OutcomeUnknownError)
    assert "driver details" not in str(caught.value)
    assert isinstance(caught.value.__cause__, SQLAlchemyError)
    session.rollback.assert_called_once_with()
    session.commit.assert_not_called()
    factory.assert_called_once_with()


@pytest.mark.parametrize("invoke,error", [
    (lambda logic: logic.list_notifications(MEMBER, QUERY), PermissionDenied("只有会员可以查看和标记本人的通知")),
    (lambda logic: logic.mark_read(MEMBER, 7), NotFoundError("通知不存在或不可见")),
    (lambda logic: logic.mark_all_read(MEMBER), PermissionDenied("只有会员可以查看和标记本人的通知")),
])
def test_business_rejections_roll_back_and_keep_their_type(parts, invoke, error):
    session, factory, service = parts
    for method in (service.list_notifications, service.mark_read, service.mark_all_read):
        method.side_effect = error

    with pytest.raises(type(error)) as caught:
        invoke(NotificationLogic(factory, service))

    assert caught.value is error
    session.rollback.assert_called_once_with()
    session.commit.assert_not_called()


def test_flush_failure_is_a_definite_rollback_not_an_unknown_commit(parts):
    session, factory, service = parts
    service.mark_read.return_value = VIEW
    session.flush.side_effect = SQLAlchemyError("constraint violated")

    with pytest.raises(StorageError, match="^标记通知已读失败$"):
        NotificationLogic(factory, service).mark_read(MEMBER, 7)

    session.rollback.assert_called_once_with()
    session.commit.assert_not_called()


def test_mark_read_commits_once_and_returns_the_view(parts):
    session, factory, service = parts
    service.mark_read.return_value = VIEW

    assert NotificationLogic(factory, service).mark_read(MEMBER, 7) == VIEW

    service.mark_read.assert_called_once_with(session, MEMBER, 7)
    session.commit.assert_called_once_with()
    session.rollback.assert_not_called()


def test_unknown_commit_identifies_the_notification(parts):
    session, factory, service = parts
    service.mark_read.return_value = VIEW
    session.commit.side_effect = SQLAlchemyError("connection lost")

    with pytest.raises(OutcomeUnknownError) as caught:
        NotificationLogic(factory, service).mark_read(MEMBER, 7)

    assert (caught.value.record_id, caught.value.request_id) == (VIEW.id, None)
    assert "connection lost" not in str(caught.value)
    session.rollback.assert_called_once_with()
    factory.assert_called_once_with()


def test_unknown_commit_without_a_service_result_has_no_record_id(parts):
    session, factory, service = parts
    service.mark_read.return_value = None
    session.commit.side_effect = SQLAlchemyError("connection lost")

    with pytest.raises(OutcomeUnknownError) as caught:
        NotificationLogic(factory, service).mark_read(MEMBER, 7)

    assert caught.value.record_id is None
    assert caught.value.__cause__ is session.commit.side_effect


def test_mark_all_read_commits_once_and_returns_the_count(parts):
    session, factory, service = parts
    service.mark_all_read.return_value = RESULT

    assert NotificationLogic(factory, service).mark_all_read(MEMBER) == RESULT

    service.mark_all_read.assert_called_once_with(session, MEMBER)
    session.commit.assert_called_once_with()
    session.rollback.assert_not_called()


def test_mark_all_read_unknown_commit_has_no_single_record(parts, events):
    session, factory, service = parts
    service.mark_all_read.return_value = RESULT
    session.commit.side_effect = SQLAlchemyError("connection lost")

    with pytest.raises(OutcomeUnknownError) as caught:
        NotificationLogic(factory, service).mark_all_read(MEMBER)

    assert caught.value.record_id is None
    session.commit.assert_called_once_with()
    session.rollback.assert_called_once_with()
    assert events == []


def test_each_use_case_gets_its_own_session(parts):
    session, factory, service = parts
    second = Mock(spec=Session)
    factory.side_effect = [nullcontext(session), nullcontext(second)]
    service.list_notifications.return_value = PAGE
    service.mark_all_read.return_value = RESULT
    logic = NotificationLogic(factory, service)

    logic.list_notifications(MEMBER, QUERY)
    logic.mark_all_read(MEMBER)

    assert factory.call_count == 2
    assert service.list_notifications.call_args == call(session, MEMBER, QUERY)
    assert service.mark_all_read.call_args == call(second, MEMBER)


def test_mark_read_logs_success_once_after_commit_when_it_wrote(parts, events):
    session, factory, service = parts
    service.mark_read.return_value = VIEW
    session.info[NOTIFICATION_READ_KEY] = True

    assert NotificationLogic(factory, service).mark_read(MEMBER, 7) == VIEW

    assert events == [READ_SUCCESS]
    assert NOTIFICATION_READ_KEY not in session.info


def test_repeated_mark_read_without_a_write_does_not_log(parts, events):
    session, factory, service = parts
    service.mark_read.return_value = VIEW

    NotificationLogic(factory, service).mark_read(MEMBER, 7)

    assert events == []


def test_unknown_commit_does_not_log_even_when_the_row_was_written(parts, events):
    session, factory, service = parts
    service.mark_read.return_value = VIEW
    session.info[NOTIFICATION_READ_KEY] = True
    session.commit.side_effect = SQLAlchemyError("connection lost")

    with pytest.raises(OutcomeUnknownError):
        NotificationLogic(factory, service).mark_read(MEMBER, 7)

    assert events == []


def test_storage_failure_does_not_log(parts, events):
    session, factory, service = parts
    service.mark_read.side_effect = failure(1205)
    session.info[NOTIFICATION_READ_KEY] = True

    with pytest.raises(StorageError):
        NotificationLogic(factory, service).mark_read(MEMBER, 7)

    assert events == []


@pytest.mark.parametrize("updated_count,expected", [(2, [READ_ALL_SUCCESS]), (0, [])])
def test_mark_all_read_logs_only_when_rows_changed(parts, events, updated_count, expected):
    session, factory, service = parts
    service.mark_all_read.return_value = replace(RESULT, updated_count=updated_count)

    result = NotificationLogic(factory, service).mark_all_read(MEMBER)

    assert result.updated_count == updated_count
    assert events == expected


def test_list_does_not_log_success(parts, events):
    session, factory, service = parts
    service.list_notifications.return_value = PAGE

    NotificationLogic(factory, service).list_notifications(MEMBER, QUERY)

    assert events == []


def test_log_failure_keeps_the_result_and_reports_the_operation_once(parts, monkeypatch, capsys):
    session, factory, service = parts
    service.mark_all_read.return_value = RESULT
    monkeypatch.setattr("src.logic.notification_logic.log_event", Mock(side_effect=OSError("private path")))

    assert NotificationLogic(factory, service).mark_all_read(MEMBER) == RESULT

    stderr = capsys.readouterr().err
    assert stderr == "操作日志记录失败（notification.read_all，OSError）\n"
    assert "private path" not in stderr
