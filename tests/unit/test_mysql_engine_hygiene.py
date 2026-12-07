"""测试引擎归还监听的单元测试：用替身连接核对恢复逻辑，不需要 MySQL。"""

from __future__ import annotations

from tests.support.mysql import _restore_session_settings


class _FakeCursor:
    def __init__(self, fail: bool = False) -> None:
        self.executed: list[str] = []
        self.closed = False
        self._fail = fail

    def execute(self, statement: str) -> None:
        self.executed.append(statement)
        if self._fail:
            raise RuntimeError("连接已经断开")

    def close(self) -> None:
        self.closed = True


class _FakeConnection:
    def __init__(self, fail: bool = False) -> None:
        self.cursor_ = _FakeCursor(fail)

    def cursor(self) -> _FakeCursor:
        return self.cursor_


def test_invalidated_connection_is_skipped_without_touching_the_connection():
    # 连接失效时 SQLAlchemy 以空连接调用归还监听，监听里不能访问连接对象。
    _restore_session_settings(None, None)


def test_checkin_restores_only_lock_wait_timeout_to_server_default():
    connection = _FakeConnection()
    _restore_session_settings(connection, None)
    assert connection.cursor_.executed == [
        "SET SESSION innodb_lock_wait_timeout = DEFAULT",
    ]
    assert connection.cursor_.closed


def test_checkin_tolerates_disconnected_connection_and_closes_cursor():
    connection = _FakeConnection(fail=True)
    _restore_session_settings(connection, None)
    assert connection.cursor_.executed == [
        "SET SESSION innodb_lock_wait_timeout = DEFAULT",
    ]
    assert connection.cursor_.closed
