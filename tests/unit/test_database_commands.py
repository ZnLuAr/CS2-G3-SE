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
    missing_operation_check_values,
    outdated_operation_check_message,
    version_mismatch_message,
)

# 数据库对 operation_records 操作约束报告的当前定义。格式（列名带反引号、字符串带
# 字符集前缀、每个单引号前有一个转义用的反斜杠）与专用测试环境实取的文本一致，
# 取值与顺序跟初始脚本当前约束相同（create_coach 随教练建档并入脚本）。
CURRENT_OPERATION_CHECK_CLAUSE = (
    "(`operation` in (_utf8mb4\\'create_member\\',_utf8mb4\\'create_coach\\',"
    "_utf8mb4\\'sell_gym_card\\',_utf8mb4\\'sell_lesson_package\\',_utf8mb4\\'create_session\\',"
    "_utf8mb4\\'cancel_session\\',_utf8mb4\\'book\\',_utf8mb4\\'cancel_booking\\',"
    "_utf8mb4\\'register_entry\\',_utf8mb4\\'join_waitlist\\',_utf8mb4\\'report_fault\\'))"
)
# 只缺报修操作名的约束：取值里有教练建档操作名，没有报修操作名。这种形态只在教练建档
# 特性分支上产出过，开发分支主线上没有；这里构造它来覆盖只缺报修操作名的提示。
OUTDATED_OPERATION_CHECK_CLAUSE = CURRENT_OPERATION_CHECK_CLAUSE.replace(",_utf8mb4\\'report_fault\\'", "")
# 用教练建档合入（#81）之前的脚本建成的库：约束取值里有报修操作名，没有教练建档操作名。
COACH_MISSING_OPERATION_CHECK_CLAUSE = CURRENT_OPERATION_CHECK_CLAUSE.replace(
    ",_utf8mb4\\'create_coach\\'", ""
)
# 开发分支主线上加入报修之前的旧脚本建成的库：两个登记操作名都缺。
BOTH_MISSING_OPERATION_CHECK_CLAUSE = CURRENT_OPERATION_CHECK_CLAUSE.replace(
    ",_utf8mb4\\'report_fault\\'", ""
).replace(",_utf8mb4\\'create_coach\\'", "")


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
        operation_check_clauses: list[str] | None = None,
    ):
        self.engine = SimpleNamespace(url=SimpleNamespace(database="gym_test"))
        self.fail_on = fail_on
        self.error = error
        self.commit_error = commit_error
        self.schema_version = schema_version
        self.existing_objects = existing_objects or set()
        self.actual_tables = set(REQUIRED_SCHEMA_TABLES) if actual_tables is None else actual_tables
        self.operation_check_clauses = (
            [CURRENT_OPERATION_CHECK_CLAUSE] if operation_check_clauses is None else operation_check_clauses
        )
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
        if "information_schema.check_constraints" in sql:
            return _InitResult(rows=[(clause,) for clause in self.operation_check_clauses])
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
    """必需表、结构版本和操作约束的核对不执行 DDL。"""
    connection = _InitConnection(schema_version=4)

    result = check_database_schema(connection)

    assert result.current_version == 4
    assert result.required_version == 4
    assert connection.schema_version == 4
    assert connection.statements == [
        "SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'",
        "SELECT version FROM schema_versions ORDER BY version DESC LIMIT 1",
        "SELECT check_clause FROM information_schema.check_constraints "
        "WHERE constraint_schema = DATABASE() AND constraint_name = 'ck_operation_records_operation'",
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


def test_missing_operation_check_values_only_accepts_quoted_literals():
    """守护约束判定的纯函数：只认单引号里的字面量，不按子串算；取值齐全时返回空元组。"""
    assert missing_operation_check_values([CURRENT_OPERATION_CHECK_CLAUSE]) == ()
    assert missing_operation_check_values([OUTDATED_OPERATION_CHECK_CLAUSE]) == ("report_fault",)
    assert missing_operation_check_values([COACH_MISSING_OPERATION_CHECK_CLAUSE]) == ("create_coach",)
    # 两个登记操作名都缺时按登记顺序一并返回。
    assert missing_operation_check_values([BOTH_MISSING_OPERATION_CHECK_CLAUSE]) == (
        "report_fault", "create_coach",
    )
    assert missing_operation_check_values([]) == ("report_fault", "create_coach")
    # 前缀相同的操作名不算包含：缺少的取值按完整字面量比对。
    substring_only = "(`operation` in (_utf8mb4\\'report_fault_x\\'))"
    assert missing_operation_check_values([substring_only]) == ("report_fault", "create_coach")
    multiline = (
        "(`operation` in (\n    _utf8mb4\\'create_member\\', _utf8mb4\\'report_fault\\',"
        " _utf8mb4\\'create_coach\\'\n))"
    )
    assert missing_operation_check_values([multiline]) == ()


def test_missing_operation_check_values_parses_clause_reported_by_mysql():
    """守护对数据库真实报告文本的解析：单引号前带转义用的反斜杠时也认得出操作名。"""
    reported = (
        "(`operation` in (_utf8mb4\\'create_member\\',_utf8mb4\\'create_coach\\',"
        "_utf8mb4\\'sell_gym_card\\',_utf8mb4\\'sell_lesson_package\\',_utf8mb4\\'create_session\\',"
        "_utf8mb4\\'cancel_session\\',_utf8mb4\\'book\\',_utf8mb4\\'cancel_booking\\',"
        "_utf8mb4\\'register_entry\\',_utf8mb4\\'join_waitlist\\',_utf8mb4\\'report_fault\\'))"
    )
    assert "\\'" in reported
    assert missing_operation_check_values([reported]) == ()
    outdated = reported.replace(",_utf8mb4\\'report_fault\\'", "")
    assert missing_operation_check_values([outdated]) == ("report_fault",)
    coach_missing = reported.replace(",_utf8mb4\\'create_coach\\'", "")
    assert missing_operation_check_values([coach_missing]) == ("create_coach",)


def test_integration_old_constraint_scenarios_match_registered_values():
    """守护集成用例的旧约束样例与登记保持同步：样例实际缺少的操作名逐组等于用例标注的
    缺失元组，且生产函数生成的提示与集成模块手拼的期望逐字相同。集成用例只在专用测试
    环境运行，这条不连库，本地单元入口就能发现样例与登记不同步的问题。
    """
    from tests.integration.test_database_init import (
        OUTDATED_OPERATION_CHECK_SCENARIOS,
        expected_outdated_operation_check_message,
    )

    assert OUTDATED_OPERATION_CHECK_SCENARIOS
    for definition, missing, case_id in OUTDATED_OPERATION_CHECK_SCENARIOS:
        assert missing_operation_check_values([definition]) == missing, case_id
        assert outdated_operation_check_message(list(missing)) == (
            expected_outdated_operation_check_message(missing)
        ), case_id


@pytest.mark.parametrize(
    ("clause", "missing"),
    [
        (OUTDATED_OPERATION_CHECK_CLAUSE, ["report_fault"]),
        (COACH_MISSING_OPERATION_CHECK_CLAUSE, ["create_coach"]),
    ],
    ids=["missing-report-fault", "missing-create-coach"],
)
def test_outdated_operation_check_is_reported_by_check_and_startup(clause, missing):
    """约束缺少登记操作名的 v4 库被拒绝：check 与启动用同一句提示，指向换全新数据库重新初始化。

    两个场景：合成的只缺报修操作名的约束；教练建档合入（#81）之前的脚本建成的库只缺教练建档操作名。
    """
    message = outdated_operation_check_message(missing)

    command_connection = _InitConnection(
        schema_version=4, operation_check_clauses=[clause],
    )
    with pytest.raises(InvalidState) as command_error:
        check_database_schema(command_connection)

    startup_connection = _InitConnection(
        schema_version=4, operation_check_clauses=[clause],
    )
    with pytest.raises(InvalidState) as startup_error:
        check_schema(_SchemaEngine(startup_connection))

    assert str(command_error.value) == str(startup_error.value) == message
    assert message.endswith(f"；{FRESH_DATABASE_HINT}")
    assert "请先运行" not in message
    # 约束查询排在必需表与版本核对之后，是结构检查的第三条语句。
    for connection in (command_connection, startup_connection):
        assert len(connection.statements) == 3
        assert connection.statements[2].startswith(
            "SELECT check_clause FROM information_schema.check_constraints"
        )


def test_operation_constraint_query_failure_is_converted_to_storage_error():
    """约束查询失败时转为安全存储错误：消息隐藏底层连接信息，原因保留驱动异常。"""
    driver_error = OperationalError(
        "SELECT check_clause", None, Exception(2013, "private connection detail"),
    )

    class FailingOnConstraintConnection:
        def __init__(self):
            self.statements: list[str] = []

        def execute(self, statement):
            sql = str(statement).strip()
            self.statements.append(sql)
            if "information_schema.tables" in sql:
                return _InitResult(rows=[(name,) for name in REQUIRED_SCHEMA_TABLES])
            if sql.startswith("SELECT version FROM schema_versions"):
                return _InitResult(row=(4,))
            raise driver_error

    command_connection = FailingOnConstraintConnection()
    with pytest.raises(StorageError) as command_error:
        check_database_schema(command_connection)

    startup_connection = FailingOnConstraintConnection()
    with pytest.raises(StorageError) as startup_error:
        check_schema(_SchemaEngine(startup_connection))

    assert str(command_error.value) == str(startup_error.value) == SCHEMA_CHECK_FAILED_MESSAGE
    assert "private connection detail" not in str(command_error.value)
    assert command_error.value.__cause__ is driver_error
    assert startup_error.value.__cause__ is driver_error
    assert len(command_connection.statements) == 3
    assert command_connection.statements[2].startswith(
        "SELECT check_clause FROM information_schema.check_constraints"
    )


def _schema_states():
    """结构检查的七种失败状态：未初始化、部分表且无版本表、缺表、版本记录缺失、版本不符、
    操作约束过旧（缺少登记的操作名：构造的只缺报修形态，与教练建档合入（#81）之前的旧脚本各一）。"""
    return [
        _InitConnection(actual_tables=set()),
        _InitConnection(schema_version=None, actual_tables={"accounts"}),
        _InitConnection(schema_version=4, actual_tables=set(REQUIRED_SCHEMA_TABLES) - {"reviews"}),
        _InitConnection(schema_version=None),
        _InitConnection(schema_version=3),
        _InitConnection(schema_version=4, operation_check_clauses=[OUTDATED_OPERATION_CHECK_CLAUSE]),
        _InitConnection(schema_version=4, operation_check_clauses=[COACH_MISSING_OPERATION_CHECK_CLAUSE]),
    ]


@pytest.mark.parametrize(
    "state", _schema_states(),
    ids=[
        "uninitialized", "partial-tables-no-version-table", "missing-table",
        "no-version-row", "version-mismatch", "outdated-operation-check",
        "coach-missing-operation-check",
    ],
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
        outdated_operation_check_message(["report_fault"]),
        outdated_operation_check_message(["create_coach"]),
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
