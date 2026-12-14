"""后端容器引导脚本（deploy/bootstrap.py）的纯替身单元测试。

覆盖等待数据库、空库判断的统计口径、数据库子命令调用、演示密码校验、
演示数据生成与主流程分支。全部使用替身：不连接 MySQL、不读取配置文件、
不启动子进程。
"""
from __future__ import annotations

import contextlib
import subprocess
import sys
import types
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from deploy import bootstrap
from src.cmd.db import DemoPasswordInput


class _FakeResult:
    """execute 的返回替身，scalar_one 返回预设标量。"""

    def __init__(self, value):
        self._value = value

    def scalar_one(self):
        return self._value


class _FakeConnection:
    """连接替身：执行时记录 SQL 文本，剩余失败次数大于 0 时抛错。"""

    def __init__(self, engine):
        self._engine = engine

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def execute(self, statement):
        self._engine.statements.append(str(statement))
        if self._engine.failures > 0:
            self._engine.failures -= 1
            raise RuntimeError("数据库暂不可用")
        return _FakeResult(self._engine.scalar)


class _FakeEngine:
    """引擎替身：每次 connect 返回新连接，状态由引擎持有。"""

    def __init__(self, *, failures=0, scalar=None):
        self.failures = failures
        self.scalar = scalar
        self.statements: list[str] = []

    def connect(self):
        return _FakeConnection(self)


def _patch_sleep(monkeypatch) -> list[float]:
    """替换 bootstrap 模块的 time.sleep，返回记录到的间隔列表。"""
    sleeps: list[float] = []
    monkeypatch.setattr(
        bootstrap, "time", types.SimpleNamespace(sleep=lambda seconds: sleeps.append(seconds))
    )
    return sleeps


@contextlib.contextmanager
def _fake_transaction(session):
    yield


def _fake_session_factory(engine, factories):
    factories.append(engine)

    def factory():
        @contextlib.contextmanager
        def session_scope():
            yield object()

        return session_scope()

    return factory


def test_wait_for_database_succeeds_on_first_attempt_without_sleep(monkeypatch):
    sleeps = _patch_sleep(monkeypatch)
    engine = _FakeEngine()
    bootstrap.wait_for_database(engine)
    assert sleeps == []
    assert len(engine.statements) == 1


def test_wait_for_database_sleeps_twice_before_third_attempt(monkeypatch):
    sleeps = _patch_sleep(monkeypatch)
    engine = _FakeEngine(failures=2)
    bootstrap.wait_for_database(engine)
    assert sleeps == [2.0, 2.0]
    assert len(engine.statements) == 3


def test_wait_for_database_exits_with_code_1_after_attempt_limit(monkeypatch, capsys):
    sleeps = _patch_sleep(monkeypatch)
    monkeypatch.setattr(bootstrap, "_WAIT_ATTEMPTS", 3)
    engine = _FakeEngine(failures=99)
    with pytest.raises(SystemExit) as excinfo:
        bootstrap.wait_for_database(engine)
    assert excinfo.value.code == 1
    assert sleeps == [2.0, 2.0]
    assert len(engine.statements) == 3
    assert "等待数据库就绪超时" in capsys.readouterr().err


def test_count_tables_returns_scalar_and_counts_tables_and_views():
    engine = _FakeEngine(scalar=7)
    assert bootstrap.count_tables(engine) == 7
    sql = engine.statements[0]
    assert "information_schema.tables" in sql
    assert "BASE TABLE" in sql
    assert "VIEW" in sql


def test_run_db_command_runs_db_module_and_returns_on_zero_exit(monkeypatch):
    commands = []

    def fake_run(command):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(bootstrap, "subprocess", types.SimpleNamespace(run=fake_run))
    bootstrap.run_db_command("check")
    assert commands == [[sys.executable, "-m", "src.cmd.db", "check"]]


def test_run_db_command_propagates_nonzero_exit_code_as_system_exit(monkeypatch):
    monkeypatch.setattr(
        bootstrap,
        "subprocess",
        types.SimpleNamespace(run=lambda command: subprocess.CompletedProcess(command, 3)),
    )
    with pytest.raises(SystemExit) as excinfo:
        bootstrap.run_db_command("init")
    assert excinfo.value.code == 3


def test_read_demo_password_exits_when_variable_missing(monkeypatch, capsys):
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    with pytest.raises(SystemExit) as excinfo:
        bootstrap.read_demo_password()
    assert excinfo.value.code == 1
    assert "DEMO_PASSWORD" in capsys.readouterr().err


@pytest.mark.parametrize("password", ["ab12", "a" * 33, "abc de1", "密码六位以上中文"])
def test_read_demo_password_exits_on_invalid_values_without_echoing(monkeypatch, capsys, password):
    monkeypatch.setenv("DEMO_PASSWORD", password)
    with pytest.raises(SystemExit) as excinfo:
        bootstrap.read_demo_password()
    assert excinfo.value.code == 1
    assert password not in capsys.readouterr().err


@pytest.mark.parametrize("password", ["abc123", "a" * 32])
def test_read_demo_password_returns_valid_boundary_values(monkeypatch, password):
    monkeypatch.setenv("DEMO_PASSWORD", password)
    assert bootstrap.read_demo_password() == password


def test_ensure_demo_data_skips_and_never_reads_password_when_demo_exists(monkeypatch, capsys):
    monkeypatch.setattr(bootstrap, "demo_member_exists", lambda engine: True)
    read_password = Mock()
    monkeypatch.setattr(bootstrap, "read_demo_password", read_password)
    bootstrap.ensure_demo_data(_FakeEngine())
    read_password.assert_not_called()
    assert "跳过" in capsys.readouterr().out


def test_ensure_demo_data_seeds_four_accounts_with_shared_password(monkeypatch, capsys):
    monkeypatch.setattr(bootstrap, "demo_member_exists", lambda engine: False)
    monkeypatch.setattr(bootstrap, "read_demo_password", lambda: "Pass_123")
    seeded: list[DemoPasswordInput] = []

    def fake_seed(session, passwords):
        seeded.append(passwords)
        return SimpleNamespace(accounts_created=4, members_created=1, coaches_created=1)

    monkeypatch.setattr("src.cmd.db.seed_demo_data", fake_seed)
    factories: list[object] = []
    monkeypatch.setattr(
        "src.db.connection.create_session_factory",
        lambda engine: _fake_session_factory(engine, factories),
    )
    monkeypatch.setattr("src.db.connection.transaction", _fake_transaction)
    engine = _FakeEngine()
    bootstrap.ensure_demo_data(engine)
    assert len(seeded) == 1
    passwords = seeded[0]
    assert isinstance(passwords, DemoPasswordInput)
    assert (
        passwords.member_password,
        passwords.coach_password,
        passwords.receptionist_password,
        passwords.admin_password,
    ) == ("Pass_123", "Pass_123", "Pass_123", "Pass_123")
    assert factories == [engine]
    out = capsys.readouterr().out
    assert "4 个账号" in out
    assert "1 个会员档案" in out
    assert "1 个教练档案" in out


def _patch_main_pipeline(monkeypatch, *, table_count: int):
    """替身替换 main 依赖的配置读取与引导步骤，返回各替身。"""
    engine = object()
    monkeypatch.setattr("src.config.load_config", lambda *arguments: object())
    monkeypatch.setattr("src.db.connection.create_engine", lambda settings: engine)
    close_engine = Mock()
    monkeypatch.setattr("src.db.connection.close_engine", close_engine)
    wait = Mock()
    count = Mock(return_value=table_count)
    run_command = Mock()
    ensure = Mock()
    monkeypatch.setattr(bootstrap, "wait_for_database", wait)
    monkeypatch.setattr(bootstrap, "count_tables", count)
    monkeypatch.setattr(bootstrap, "run_db_command", run_command)
    monkeypatch.setattr(bootstrap, "ensure_demo_data", ensure)
    return engine, wait, count, run_command, ensure, close_engine


def test_main_initializes_empty_database_and_skips_demo_data(monkeypatch, capsys):
    engine, wait, _, run_command, ensure, close_engine = _patch_main_pipeline(monkeypatch, table_count=0)
    monkeypatch.delenv("SEED_DEMO_DATA", raising=False)
    bootstrap.main()
    wait.assert_called_once_with(engine)
    run_command.assert_called_once_with("init")
    ensure.assert_not_called()
    close_engine.assert_called_once_with(engine)
    assert "目标数据库为空" in capsys.readouterr().out


def test_main_checks_structure_version_on_existing_database(monkeypatch, capsys):
    engine, _, count, run_command, ensure, close_engine = _patch_main_pipeline(monkeypatch, table_count=12)
    monkeypatch.delenv("SEED_DEMO_DATA", raising=False)
    bootstrap.main()
    count.assert_called_once_with(engine)
    run_command.assert_called_once_with("check")
    ensure.assert_not_called()
    close_engine.assert_called_once_with(engine)
    assert "12 个表或视图" in capsys.readouterr().out


def test_main_generates_demo_data_when_seed_variable_enabled(monkeypatch):
    engine, _, _, _, ensure, close_engine = _patch_main_pipeline(monkeypatch, table_count=5)
    monkeypatch.setenv("SEED_DEMO_DATA", "1")
    bootstrap.main()
    ensure.assert_called_once_with(engine)
    close_engine.assert_called_once_with(engine)


@pytest.mark.parametrize("failing_step", ["wait", "command", "ensure"])
def test_main_closes_engine_once_when_any_step_fails(monkeypatch, failing_step):
    engine, wait, _, run_command, ensure, close_engine = _patch_main_pipeline(monkeypatch, table_count=0)
    monkeypatch.setenv("SEED_DEMO_DATA", "1")
    error = RuntimeError("步骤失败")
    if failing_step == "wait":
        wait.side_effect = error
    elif failing_step == "command":
        run_command.side_effect = error
    else:
        ensure.side_effect = error
    with pytest.raises(RuntimeError):
        bootstrap.main()
    close_engine.assert_called_once_with(engine)
