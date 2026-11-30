"""使用连接替身验证数据库维护命令。"""
from __future__ import annotations

from pathlib import Path
import re
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError, ProgrammingError

from src.cmd import db as db_command
from src.cmd.db import check_database_schema, init_database
from src.errors.business import InvalidState
from src.errors.storage import InitializationError, StorageError
from src.db.connection import (
    CURRENT_SCHEMA_VERSION,
    FRESH_DATABASE_HINT,
    REQUIRED_SCHEMA_TABLES,
    SCHEMA_CHECK_FAILED_MESSAGE,
    UNINITIALIZED_MESSAGE,
    VERSION_ROW_MISSING_MESSAGE,
    check_schema,
    incomplete_schema_message,
    version_mismatch_message,
)


class _InitResult:
    """提供初始化命令所需的最小 SQLAlchemy Result 接口。"""

    def __init__(self, row=None, scalar=None, rows=None):
        self._row = row
        self._scalar = scalar
        self._rows = rows or []

    def fetchone(self):
        return self._row

    def scalar_one(self):
        return self._scalar

    def fetchall(self):
        return self._rows



class _LostConnectionError(RuntimeError):
    """模拟连接失效后驱动抛出的异常；SQLAlchemy 的异常带同名属性 connection_invalidated。"""

    connection_invalidated = True


class _InitConnection:
    """不连接 MySQL，只记录结构维护器交给驱动的完整语句。"""

    def __init__(
        self,
        *,
        fail_on: str | None = None,
        error: BaseException | None = None,
        commit_error: BaseException | None = None,
        schema_version: int | None = None,
        existing_objects: set[tuple[str, str]] | None = None,
        actual_tables: set[str] | None = None,
    ):
        self.engine = SimpleNamespace(url=SimpleNamespace(database="gym_test"))
        self.fail_on = fail_on
        self.error = error
        self.commit_error = commit_error
        self.schema_version = schema_version
        self.existing_objects = existing_objects or set()
        self.actual_tables = set(REQUIRED_SCHEMA_TABLES) if actual_tables is None else actual_tables
        self.statements: list[str] = []
        self.committed = False
        self.invalidated = False

    def execute(self, statement, parameters=None):
        sql = str(statement).strip()
        self.statements.append(sql)
        if self.fail_on is not None and self.fail_on in sql:
            raise self.error if self.error is not None else RuntimeError("模拟 DDL 失败")
        if "GET_LOCK" in sql:
            return _InitResult(scalar=1)
        if "information_schema.statistics" in sql:
            key = (parameters["table_name"], parameters["object_name"])
            return _InitResult(row=(int(key in self.existing_objects),))
        if "information_schema.table_constraints" in sql:
            key = (parameters["table_name"], parameters["object_name"])
            return _InitResult(row=(int(key in self.existing_objects),))
        if "information_schema.tables" in sql:
            if "SELECT table_name" in sql:
                return _InitResult(rows=[(name,) for name in sorted(self.actual_tables)])
            return _InitResult(row=(0,))
        if sql.startswith("SELECT version FROM schema_versions"):
            row = None if self.schema_version is None else (self.schema_version,)
            return _InitResult(row=row)
        if sql.startswith("INSERT INTO schema_versions"):
            self.schema_version = int(sql.rsplit("(", 1)[1].rstrip(")"))
        index_match = re.match(
            r"ALTER TABLE (\w+)\s+ADD (?:KEY|INDEX) (\w+)", sql,
        )
        constraint_match = re.match(
            r"ALTER TABLE (\w+)\s+ADD CONSTRAINT (\w+)", sql,
        )
        match = index_match or constraint_match
        if match:
            self.existing_objects.add(match.groups())
        return _InitResult()

    def commit(self):
        if self.commit_error is not None:
            raise self.commit_error
        self.committed = True

    def invalidate(self):
        self.invalidated = True


class _SchemaEngine:
    """为连接层结构检查提供无数据库的 Engine 替身。"""

    def __init__(self, connection: _InitConnection):
        self.connection = connection

    def connect(self):
        return self

    def __enter__(self):
        return self.connection

    def __exit__(self, exc_type, exc_value, traceback):
        return False



def test_init_database_creates_v4_schema():
    """新库一次创建 v4 全部表并直接记录版本 4。"""
    connection = _InitConnection()

    result = init_database(connection)

    assert result.tables_created == 35
    assert result.schema_version == 4
    assert connection.committed is True
    assert sum(sql.startswith("CREATE TABLE") for sql in connection.statements) == 35
    assert any(sql.startswith("ALTER TABLE accounts") for sql in connection.statements)
    assert connection.schema_version == 4
    assert not any("ADD KEY" in sql or "ADD CONSTRAINT" in sql for sql in connection.statements)



def test_init_database_reports_the_failing_alter_without_losing_completed_tables():
    """ALTER 失败时只把已成功 CREATE 的表列入 completed_tables。"""
    connection = _InitConnection(fail_on="ALTER TABLE accounts MODIFY COLUMN role")

    with pytest.raises(InitializationError) as caught:
        init_database(connection)

    assert caught.value.completed_tables == ("schema_versions", "accounts")
    assert caught.value.failed_step == "accounts.alter[4]"



@pytest.mark.parametrize(
    "script_error",
    [OSError("模拟初始化脚本缺失"), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "模拟编码错误")],
)
def test_init_database_reports_initial_script_read_failure(monkeypatch, script_error):
    """初始脚本无法读取时应在执行 DDL 前报告存储错误。"""
    original_read_text = Path.read_text

    def read_schema(path: Path, *args, **kwargs):
        if path.name == "001_initial_schema.sql":
            raise script_error
        return original_read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_schema)
    connection = _InitConnection()

    with pytest.raises(StorageError):
        init_database(connection)

    assert connection.statements == []
    assert connection.schema_version is None



def test_check_database_schema_accepts_complete_v4_without_changing_schema():
    """必需表和结构版本核对不执行 DDL。"""
    connection = _InitConnection(schema_version=4)

    result = check_database_schema(connection)

    assert result.current_version == 4
    assert result.required_version == 4
    assert connection.schema_version == 4
    assert connection.statements == [
        "SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'",
        "SELECT version FROM schema_versions ORDER BY version DESC LIMIT 1",
    ]



def test_check_database_schema_reports_missing_required_tables():
    connection = _InitConnection(
        schema_version=4,
        actual_tables=set(REQUIRED_SCHEMA_TABLES) - {"waitlist_entries"},
    )

    with pytest.raises(InvalidState, match="数据库结构不完整，缺少：waitlist_entries"):
        check_database_schema(connection)

    assert len(connection.statements) == 1


def test_connection_check_schema_reports_missing_required_tables():
    connection = _InitConnection(
        schema_version=4,
        actual_tables=set(REQUIRED_SCHEMA_TABLES) - {"waitlist_entries"},
    )

    with pytest.raises(InvalidState, match="数据库结构不完整，缺少：waitlist_entries"):
        check_schema(_SchemaEngine(connection))

    assert len(connection.statements) == 1


@pytest.mark.parametrize("schema_version", [0, 3, 5])
def test_check_database_schema_rejects_other_versions(schema_version):
    """只有 v4 属于当前结构；其他版本不得执行 DDL。"""
    connection = _InitConnection(schema_version=schema_version)

    with pytest.raises(InvalidState):
        check_database_schema(connection)

    assert connection.schema_version == schema_version
    assert len(connection.statements) == 2
    assert connection.statements[-1].startswith("SELECT version FROM schema_versions")


@pytest.mark.parametrize(
    ("driver_error", "expected_error", "safe_message"),
    [
        (
            ProgrammingError("SELECT version", None, Exception(1146, "private schema name")),
            InvalidState,
            VERSION_ROW_MISSING_MESSAGE,
        ),
        (
            OperationalError("SELECT version", None, Exception(2013, "private connection detail")),
            StorageError,
            SCHEMA_CHECK_FAILED_MESSAGE,
        ),
    ],
)
def test_check_database_schema_converts_query_failures(driver_error, expected_error, safe_message):
    """表不存在按版本记录缺失提示，其他查询故障保留原因并隐藏底层连接信息。"""
    class FailingConnection:
        def execute(self, statement):
            if "information_schema.tables" in str(statement):
                return _InitResult(rows=[(name,) for name in REQUIRED_SCHEMA_TABLES])
            raise driver_error

    with pytest.raises(expected_error) as caught:
        check_database_schema(FailingConnection())
    assert str(caught.value) == safe_message
    assert caught.value.__cause__ is driver_error


def test_check_database_schema_reports_missing_version_row_with_fresh_database_hint():
    """表都在但版本表没有记录时不能再提示运行 init（init 会拒绝非空库），改为提示换全新数据库。"""
    connection = _InitConnection(schema_version=None)

    with pytest.raises(InvalidState) as caught:
        check_database_schema(connection)

    assert str(caught.value) == VERSION_ROW_MISSING_MESSAGE
    assert "请先运行" not in str(caught.value)
    assert "全新数据库" in str(caught.value)


def test_check_database_schema_tells_an_empty_database_to_run_init():
    """库里一张表都没有时才提示运行 init。"""
    connection = _InitConnection(actual_tables=set())

    with pytest.raises(InvalidState) as caught:
        check_database_schema(connection)

    assert str(caught.value) == UNINITIALIZED_MESSAGE
    assert "全新数据库" not in str(caught.value)


def test_check_database_schema_hints_fresh_database_when_tables_exist_without_version_table():
    """init 中途失败会留下部分表而没有版本表；init 拒绝非空库，所以不能提示运行 init。"""
    connection = _InitConnection(schema_version=None, actual_tables={"accounts"})

    with pytest.raises(InvalidState) as caught:
        check_database_schema(connection)

    assert str(caught.value) == VERSION_ROW_MISSING_MESSAGE
    assert "请先运行" not in str(caught.value)
    assert len(connection.statements) == 1


def test_check_database_schema_hints_fresh_database_for_missing_tables():
    """缺表提示列出缺少的表，并指向用全新数据库重新初始化（合同 7.3）。"""
    connection = _InitConnection(
        schema_version=4, actual_tables=set(REQUIRED_SCHEMA_TABLES) - {"waitlist_entries"},
    )

    with pytest.raises(InvalidState) as caught:
        check_database_schema(connection)

    assert str(caught.value) == incomplete_schema_message(["waitlist_entries"])
    assert str(caught.value).endswith(f"；{FRESH_DATABASE_HINT}")


@pytest.mark.parametrize("schema_version", [0, 3, 5])
def test_check_database_schema_names_both_versions_when_they_differ(schema_version):
    """版本不是要求版本时提示当前版本、要求版本和符合目标结构的数据库，高于或低于用同一句话。"""
    connection = _InitConnection(schema_version=schema_version)

    with pytest.raises(InvalidState) as caught:
        check_database_schema(connection)

    assert str(caught.value) == version_mismatch_message(schema_version, CURRENT_SCHEMA_VERSION)


def _schema_states():
    """结构检查的五种失败状态：未初始化、部分表且无版本表、缺表、版本记录缺失、版本不符。"""
    return [
        _InitConnection(actual_tables=set()),
        _InitConnection(schema_version=None, actual_tables={"accounts"}),
        _InitConnection(schema_version=4, actual_tables=set(REQUIRED_SCHEMA_TABLES) - {"reviews"}),
        _InitConnection(schema_version=None),
        _InitConnection(schema_version=3),
    ]


@pytest.mark.parametrize(
    "state", _schema_states(),
    ids=["uninitialized", "partial-tables-no-version-table", "missing-table", "no-version-row", "version-mismatch"],
)
def test_check_command_and_startup_share_the_same_messages(state):
    """check 命令与普通启动（seed 也走同一函数）对同一状态给出逐字相同的提示。"""
    with pytest.raises(InvalidState) as command_error:
        check_database_schema(state)
    with pytest.raises(InvalidState) as startup_error:
        check_schema(_SchemaEngine(state))

    assert str(command_error.value) == str(startup_error.value)
    assert str(command_error.value) in {
        UNINITIALIZED_MESSAGE,
        incomplete_schema_message(["reviews"]),
        VERSION_ROW_MISSING_MESSAGE,
        version_mismatch_message(3, CURRENT_SCHEMA_VERSION),
    }


def test_check_command_and_startup_share_the_query_failure_message():
    """查询失败的存储错误在两条路径上也用同一句话，并隐藏底层连接信息。"""
    class FailingConnection:
        def execute(self, statement):
            if "information_schema.tables" in str(statement):
                return _InitResult(rows=[(name,) for name in REQUIRED_SCHEMA_TABLES])
            raise OperationalError("SELECT version", None, Exception(2013, "private connection detail"))

    with pytest.raises(StorageError) as command_error:
        check_database_schema(FailingConnection())
    with pytest.raises(StorageError) as startup_error:
        check_schema(_SchemaEngine(FailingConnection()))

    assert str(command_error.value) == str(startup_error.value) == SCHEMA_CHECK_FAILED_MESSAGE
    assert "private connection detail" not in str(startup_error.value)


def test_init_database_names_version_record_step_when_insert_fails():
    """版本记录写入失败时措辞与失败步骤一致，已建成的 35 张表全部列为已完成。"""
    connection = _InitConnection(fail_on="INSERT INTO schema_versions")

    with pytest.raises(InitializationError) as caught:
        init_database(connection)

    assert caught.value.message == "写入结构版本记录失败（已确认完成 35 张表）"
    assert caught.value.completed_tables == REQUIRED_SCHEMA_TABLES
    assert caught.value.failed_step == "schema_versions.version"
    assert caught.value.outcome_unknown is False
    assert connection.committed is False


@pytest.mark.parametrize(
    ("error", "outcome_unknown"),
    [(RuntimeError("模拟 DDL 失败"), False), (_LostConnectionError("模拟连接失效"), True)],
    ids=["plain-error", "lost-connection"],
)
def test_init_database_marks_outcome_unknown_only_when_connection_was_lost(error, outcome_unknown):
    """建表语句失败时，只有驱动报告连接失效才把结果标为未知；已完成表与失败步骤照常保留。"""
    connection = _InitConnection(fail_on="CREATE TABLE coaches (", error=error)

    with pytest.raises(InitializationError) as caught:
        init_database(connection)

    assert caught.value.message == "建表失败（已确认完成 3 张表）"
    assert caught.value.completed_tables == ("schema_versions", "accounts", "members")
    assert caught.value.failed_step == "coaches"
    assert caught.value.outcome_unknown is outcome_unknown


def test_init_database_reports_commit_of_version_record_as_unknown():
    """版本记录提交失败时结果未知，提示核实 schema_versions，失败步骤仍是版本记录。"""
    connection = _InitConnection(commit_error=OperationalError("COMMIT", None, Exception(2013, "lost")))

    with pytest.raises(InitializationError) as caught:
        init_database(connection)

    assert caught.value.message == "版本记录提交结果未知，请核实 schema_versions"
    assert caught.value.completed_tables == REQUIRED_SCHEMA_TABLES
    assert caught.value.failed_step == "schema_versions.version"
    assert caught.value.outcome_unknown is True


def test_init_database_reports_interruption_after_tables_were_created():
    """建表途中 Ctrl+C 转为初始化失败：列出已完成表，结果标为未知。"""
    connection = _InitConnection(fail_on="CREATE TABLE coaches (", error=KeyboardInterrupt())

    with pytest.raises(InitializationError) as caught:
        init_database(connection)

    assert caught.value.message == "初始化被中断，部分结构可能已经存在"
    assert caught.value.completed_tables == ("schema_versions", "accounts", "members")
    assert caught.value.failed_step == "coaches"
    assert caught.value.outcome_unknown is True


@pytest.mark.parametrize("command", ["init", "check", "seed"])
def test_every_command_reports_connection_failure_before_touching_schema(monkeypatch, capsys, command):
    """三个命令都先检查连接：连接失败统一输出「数据库错误：数据库连接失败」，不再往下执行。"""
    from src.db import connection as connection_module

    def unexpected(*_, **__):
        raise AssertionError("连接失败时不应继续结构检查、初始化或读取密码")

    def connection_failure(_engine):
        raise StorageError("数据库连接失败")

    monkeypatch.setattr("src.config.load_config", lambda _: SimpleNamespace())
    monkeypatch.setattr(connection_module, "create_engine", lambda _: object())
    monkeypatch.setattr(connection_module, "close_engine", lambda _: None)
    monkeypatch.setattr(connection_module, "check_connection", connection_failure)
    monkeypatch.setattr(connection_module, "check_schema", unexpected)
    monkeypatch.setattr(db_command, "init_database", unexpected)
    monkeypatch.setattr(db_command, "check_database_schema", unexpected)
    monkeypatch.setattr("src.ui.cli.prompts.prompt_password", unexpected)

    assert db_command.main([command, "--config", "unused.json"]) == 1
    assert capsys.readouterr().err == "数据库错误：数据库连接失败\n"
