"""TEST-08 / SYS-03 / SYS-05：在真实 MySQL 上验证空库初始化、结构核对、重复初始化与演示数据。

init、check 与普通启动通过命令行子进程执行，结果从 information_schema 回读并与初始脚本比对；
初始化失败路径在进程内把指定步骤换成异常，其余 DDL 仍在真实 MySQL 上执行。
"""

from __future__ import annotations

from dataclasses import asdict
import json
import os
from pathlib import Path
import random
import re

import pytest
from sqlalchemy import text

from src.cmd import db as db_command
from src.db.connection import check_schema, missing_operation_check_values
from src.errors.business import InvalidState
from tests.support.mysql import EXPECTED_TABLES
from tests.support.schema_script import (
    index_mismatches,
    script_columns,
    script_foreign_keys,
    script_modified_unique_indexes,
    script_primary_key,
    script_source,
    script_tables,
    without_comments,
)

INIT_HINT = "请先运行：python -m src.cmd.db init"
FRESH_HINT = "请使用全新数据库重新运行：python -m src.cmd.db init"
VERSION_ROW_MISSING = f"数据库版本记录缺失；{FRESH_HINT}"
# 连接失败用例使用的本机端口：没有服务监听，连接被直接拒绝，不必等待超时。
CLOSED_PORT = 1
DEMO_ACCOUNTS = (
    ("demo_member", "member"), ("demo_coach", "coach"),
    ("demo_receptionist", "receptionist"), ("demo_admin", "admin"),
)


class _LostConnection(RuntimeError):
    """模拟连接失效后驱动抛出的异常；SQLAlchemy 的异常带同名属性 connection_invalidated。"""

    connection_invalidated = True


class _FailOnStep:
    """真实连接的代理：含 fail_on 的语句抛出指定异常（默认模拟建表中途失败），其余语句、提交和失效原样交给 MySQL。"""

    def __init__(self, connection, fail_on: str, error: Exception | None = None):
        self._connection = connection
        self._fail_on = fail_on
        self._error = error
        self.engine = connection.engine

    def execute(self, statement, parameters=None):
        if self._fail_on in str(statement):
            raise self._error if self._error is not None else RuntimeError("模拟建表中途失败")
        return self._connection.execute(statement, parameters)

    def commit(self):
        return self._connection.commit()

    def invalidate(self):
        return self._connection.invalidate()


def _write_config(test_settings, tmp_path, **database_overrides) -> Path:
    """按测试库连接生成命令行用的配置文件；密码经 DB_PASSWORD 传入，不写入文件。

    database_overrides 覆盖 database 段的连接字段，例如指向无法连接的地址。
    """
    config = asdict(test_settings.app)
    config["log"]["directory"] = str(tmp_path / "logs")
    config["database"]["password"] = ""
    config["database"].update(database_overrides)
    path = tmp_path / "db-config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


def _env_with_password(test_settings) -> dict[str, str]:
    env = os.environ.copy()
    env["DB_PASSWORD"] = test_settings.app.database.password
    return env


def _schema_snapshot(engine):
    """返回基表名与版本行，用来比较一次命令前后结构是否被改动。"""
    with engine.connect() as connection:
        tables = tuple(row[0] for row in connection.execute(text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE' ORDER BY table_name"
        )))
        versions = ()
        if "schema_versions" in tables:
            versions = tuple(row[0] for row in connection.execute(
                text("SELECT version FROM schema_versions ORDER BY version")
            ))
    return tables, versions


def _demo_snapshot(engine) -> dict[str, list[tuple]]:
    """返回演示数据涉及的账号、档案和关联表的全部行。"""
    with engine.connect() as connection:
        return {
            table: [tuple(row) for row in connection.execute(text(f"SELECT * FROM {table} ORDER BY 1"))]
            for table in ("accounts", "members", "coaches", "member_account_links", "coach_account_links")
        }


def _assert_schema_matches_script(engine) -> None:
    """从 information_schema 核对初始脚本建立的表、列、主键、外键、索引和 CHECK 约束。"""
    source = script_source()
    script = script_tables(source)
    assert tuple(script) == EXPECTED_TABLES
    with engine.connect() as connection:
        table_rows = connection.execute(text(
            "SELECT table_name, engine FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'"
        )).all()
        column_rows = connection.execute(text(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = DATABASE() ORDER BY table_name, ordinal_position"
        )).all()
        primary_rows = connection.execute(text(
            "SELECT table_name, column_name FROM information_schema.key_column_usage "
            "WHERE table_schema = DATABASE() AND constraint_name = 'PRIMARY'"
        )).all()
        foreign_rows = connection.execute(text(
            "SELECT table_name, constraint_name, column_name, referenced_table_name, referenced_column_name "
            "FROM information_schema.key_column_usage "
            "WHERE table_schema = DATABASE() AND referenced_table_name IS NOT NULL "
            "ORDER BY table_name, constraint_name, ordinal_position"
        )).all()
        index_rows = connection.execute(text(
            "SELECT table_name, index_name, non_unique, column_name "
            "FROM information_schema.statistics WHERE table_schema = DATABASE() "
            "ORDER BY table_name, index_name, seq_in_index"
        )).all()
        check_rows = connection.execute(text(
            "SELECT table_name, COUNT(*) FROM information_schema.table_constraints "
            "WHERE table_schema = DATABASE() AND constraint_type = 'CHECK' GROUP BY table_name"
        )).all()

    assert {row[0] for row in table_rows} == set(EXPECTED_TABLES)
    assert {row[1] for row in table_rows} == {"InnoDB"}

    live_columns: dict[str, list[str]] = {}
    for table, column in column_rows:
        live_columns.setdefault(table, []).append(column)
    live_primary = {table: column for table, column in primary_rows}
    live_foreign: dict[tuple[str, str], list] = {}
    for table, constraint, column, ref_table, ref_column in foreign_rows:
        entry = live_foreign.setdefault((table, constraint), [[], ref_table, []])
        entry[0].append(column)
        entry[2].append(ref_column)
    live_foreign_keys = {
        (table, tuple(columns), ref_table, tuple(ref_columns))
        for (table, _), (columns, ref_table, ref_columns) in live_foreign.items()
    }
    live_indexes: dict[tuple[str, str], list] = {}
    for table, index, non_unique, column in index_rows:
        live_indexes.setdefault((table, index), [non_unique == 0, []])[1].append(column)
    live_checks = {table: count for table, count in check_rows}
    modified_unique = script_modified_unique_indexes(source)

    for table, body in script.items():
        live_foreign_of_table = {key[1:] for key in live_foreign_keys if key[0] == table}
        assert tuple(live_columns[table]) == script_columns(body), table
        assert live_primary.get(table) == script_primary_key(body), table
        assert live_foreign_of_table == {
            (columns, target, target_columns)
            for _, columns, target, target_columns in script_foreign_keys(body)
        }, table
        # 声明的索引逐个核对；没有声明的索引必须与没有声明前缀索引的外键一一对应（规则见 schema_script）。
        live_of_table = {
            index: (unique, columns)
            for (owner, index), (unique, columns) in live_indexes.items() if owner == table
        }
        duplicated = {index: column for (owner, column), index in modified_unique.items() if owner == table}
        problems = index_mismatches(table, body, live_of_table, duplicated)
        assert not problems, problems
        assert (live_checks.get(table) or 0) == len(re.findall(r"\bCHECK\s*\(", without_comments(body))), table


def _assert_key_constraints(engine) -> None:
    """固定几条最容易走样的 v4 约束：复合来源外键、级联删除规则和预约唯一索引。"""
    with engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT table_name, constraint_name, column_name, referenced_table_name, referenced_column_name "
            "FROM information_schema.key_column_usage "
            "WHERE table_schema = DATABASE() AND referenced_table_name IS NOT NULL "
            "ORDER BY table_name, constraint_name, ordinal_position"
        )).all()
        delete_rules = {
            row[0]: row[1] for row in connection.execute(text(
                "SELECT constraint_name, delete_rule FROM information_schema.referential_constraints "
                "WHERE constraint_schema = DATABASE()"
            ))
        }
        indexes = {}
        for table, index, non_unique, column in connection.execute(text(
            "SELECT table_name, index_name, non_unique, column_name FROM information_schema.statistics "
            "WHERE table_schema = DATABASE() ORDER BY table_name, index_name, seq_in_index"
        )):
            indexes.setdefault((table, index), [non_unique == 0, []])[1].append(column)

    foreign_keys = {}
    for table, constraint, column, ref_table, ref_column in rows:
        entry = foreign_keys.setdefault((table, constraint), [[], ref_table, []])
        entry[0].append(column)
        entry[2].append(ref_column)

    assert foreign_keys[("gym_cards", "fk_gym_cards_purchase_origin")] == [
        ["purchase_sale_item_id", "member_id", "product_id"], "gym_card_sale_items",
        ["sale_item_id", "member_id", "gym_card_product_id"],
    ]
    assert foreign_keys[("gift_grants", "fk_gift_grant_rule_version")] == [
        ["gift_rule_id", "trigger_product_id", "reward_gym_card_product_id", "gift_rule_version"],
        "lesson_package_gift_rules", ["id", "trigger_product_id", "reward_gym_card_product_id", "version"],
    ]
    assert foreign_keys[("waitlist_entries", "fk_waitlist_package_owner")] == [
        ["lesson_package_id", "member_id"], "lesson_packages", ["id", "member_id"],
    ]
    assert delete_rules["fk_notifications_session"] == "SET NULL"
    assert indexes[("bookings", "uq_booking_member_session")] == [True, ["member_id", "session_id"]]
    assert indexes[("gym_entries", "uq_entry_member_day")] == [True, ["member_id", "business_date"]]
    assert indexes[("lesson_package_gift_rules", "uq_gift_rule_active_trigger")] == [True, ["active_trigger_product_id"]]
    assert indexes[("course_sessions", "ix_session_coach")] == [False, ["coach_id", "starts_at", "id"]]
    assert indexes[("bookings", "ix_booking_member_status_session")] == [False, ["member_id", "status", "session_id"]]


def test_init_creates_v4_schema_on_empty_database(empty_mysql_database, test_settings, tmp_path, run_module):
    engine = empty_mysql_database
    config = _write_config(test_settings, tmp_path)
    env = _env_with_password(test_settings)
    assert _schema_snapshot(engine) == ((), ())

    result = run_module("src.cmd.db", ["init", "--config", str(config)], env=env)

    assert result.returncode == 0, result.stderr
    assert "成功创建 35 张表" in result.stdout
    assert "数据库版本：4" in result.stdout
    assert not result.stderr
    _assert_schema_matches_script(engine)
    _assert_key_constraints(engine)
    with engine.connect() as connection:
        versions = connection.execute(text("SELECT version, applied_at FROM schema_versions")).all()
        checked = db_command.check_database_schema(connection)
    assert [(row[0], row[1] is not None) for row in versions] == [(4, True)]
    assert (checked.current_version, checked.required_version) == (4, 4)
    check_schema(engine, required_version=4)

    verified = run_module("src.cmd.db", ["check", "--config", str(config)], env=env)
    assert verified.returncode == 0, verified.stderr
    assert "当前结构版本：4" in verified.stdout
    assert "要求结构版本：4" in verified.stdout
    assert _schema_snapshot(engine) == (tuple(sorted(EXPECTED_TABLES)), (4,))


def test_second_init_is_rejected_and_keeps_existing_rows(empty_mysql_database, test_settings, tmp_path, run_module):
    engine = empty_mysql_database
    config = _write_config(test_settings, tmp_path)
    env = _env_with_password(test_settings)
    first = run_module("src.cmd.db", ["init", "--config", str(config)], env=env)
    assert first.returncode == 0, first.stderr
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (id, username, password_hash, role) "
            "VALUES (1, 'kept_member', 'test-unused', 'member')"
        ))
        connection.execute(text(
            "INSERT INTO members (id, name, phone) VALUES (1, '重复初始化前的会员', '13800000000')"
        ))
        connection.execute(text(
            "INSERT INTO member_account_links (account_id, member_id, linked_at, linked_by) "
            "VALUES (1, 1, '2026-01-01 00:00:00.000000', 1)"
        ))
    before = _schema_snapshot(engine)

    second = run_module("src.cmd.db", ["init", "--config", str(config)], env=env)

    assert second.returncode == 1
    assert "操作失败：数据库不为空，请使用全新数据库" in second.stderr
    assert "成功创建" not in second.stdout
    with engine.connect() as connection:
        accounts = connection.execute(text("SELECT id, username, role FROM accounts")).all()
        members = connection.execute(text("SELECT id, name, phone FROM members")).all()
        links = connection.execute(text("SELECT account_id, member_id FROM member_account_links")).all()
    assert [tuple(row) for row in accounts] == [(1, "kept_member", "member")]
    assert [tuple(row) for row in members] == [(1, "重复初始化前的会员", "13800000000")]
    assert [tuple(row) for row in links] == [(1, 1)]
    assert _schema_snapshot(engine) == before == (tuple(sorted(EXPECTED_TABLES)), (4,))


def test_check_and_startup_reject_uninitialized_database(empty_mysql_database, test_settings, tmp_path, run_module, run_cli):
    engine = empty_mysql_database
    config = _write_config(test_settings, tmp_path)
    env = _env_with_password(test_settings)

    checked = run_module("src.cmd.db", ["check", "--config", str(config)], env=env)
    assert checked.returncode == 1
    assert f"操作失败：数据库未初始化，{INIT_HINT}" in checked.stderr

    started = run_cli(["--config", str(config)], env=env)
    assert started.returncode == 1
    assert f"启动失败：数据库未初始化，{INIT_HINT}" in started.stderr
    assert "1 登录" not in started.stdout
    assert _schema_snapshot(engine) == ((), ())


def test_missing_table_is_reported_by_check_and_startup_without_repair(empty_mysql_database, test_settings, tmp_path, run_module, run_cli):
    engine = empty_mysql_database
    config = _write_config(test_settings, tmp_path)
    env = _env_with_password(test_settings)
    assert run_module("src.cmd.db", ["init", "--config", str(config)], env=env).returncode == 0
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE reviews"))

    checked = run_module("src.cmd.db", ["check", "--config", str(config)], env=env)
    assert checked.returncode == 1
    assert f"操作失败：数据库结构不完整，缺少：reviews；{FRESH_HINT}" in checked.stderr

    started = run_cli(["--config", str(config)], env=env)
    assert started.returncode == 1
    assert f"启动失败：数据库结构不完整，缺少：reviews；{FRESH_HINT}" in started.stderr
    assert "1 登录" not in started.stdout
    # 普通启动只读检查：缺表没有被重建，版本行也没有被改写。
    assert _schema_snapshot(engine) == (tuple(sorted(set(EXPECTED_TABLES) - {"reviews"})), (4,))


def test_missing_version_row_is_reported_with_fresh_database_hint(
    empty_mysql_database, test_settings, tmp_path, monkeypatch, capsys, run_module, run_cli,
):
    """表都在但版本表没有记录：这个库不为空，再次 init 会被拒绝，所以 check、启动和 seed 都提示改用全新数据库。"""
    engine = empty_mysql_database
    config = _write_config(test_settings, tmp_path)
    env = _env_with_password(test_settings)
    assert run_module("src.cmd.db", ["init", "--config", str(config)], env=env).returncode == 0
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM schema_versions"))

    checked = run_module("src.cmd.db", ["check", "--config", str(config)], env=env)
    assert checked.returncode == 1
    assert f"操作失败：{VERSION_ROW_MISSING}" in checked.stderr

    started = run_cli(["--config", str(config)], env=env)
    assert started.returncode == 1
    assert f"启动失败：{VERSION_ROW_MISSING}" in started.stderr
    assert "1 登录" not in started.stdout

    def unexpected_prompt(label):
        raise AssertionError("结构检查失败时不应读取密码")

    monkeypatch.setenv("DB_PASSWORD", test_settings.app.database.password)
    monkeypatch.setattr("src.ui.cli.prompts.prompt_password", unexpected_prompt)
    assert db_command.main(["seed", "--config", str(config)]) == 1
    assert f"操作失败：{VERSION_ROW_MISSING}" in capsys.readouterr().err

    # 提示不是“请先运行 init”：库不为空，再次 init 只会被拒绝，且结构保持原样。
    retried = run_module("src.cmd.db", ["init", "--config", str(config)], env=env)
    assert retried.returncode == 1
    assert "操作失败：数据库不为空，请使用全新数据库" in retried.stderr
    assert _schema_snapshot(engine) == (tuple(sorted(EXPECTED_TABLES)), ())


def test_connection_failure_is_reported_the_same_way_by_every_command(
    test_settings, tmp_path, run_module, run_cli,
):
    """连不上 MySQL 时 init、check、seed 和普通启动都先报告连接失败：不做结构检查，也不读取密码。"""
    config = _write_config(test_settings, tmp_path, host="127.0.0.1", port=CLOSED_PORT)
    env = _env_with_password(test_settings)

    for command in ("init", "check", "seed"):
        result = run_module("src.cmd.db", [command, "--config", str(config)], env=env)

        assert result.returncode == 1, command
        assert result.stderr == "数据库错误：数据库连接失败\n", command
        assert not result.stdout, command

    started = run_cli(["--config", str(config)], env=env)
    assert started.returncode == 1
    assert "启动失败：数据库连接失败" in started.stderr
    assert "1 登录" not in started.stdout


@pytest.mark.parametrize("version", [3, 5], ids=["version-3", "version-5"])
def test_version_mismatch_is_reported_by_check_and_startup_without_upgrade(
    empty_mysql_database, test_settings, tmp_path, run_module, run_cli, version,
):
    engine = empty_mysql_database
    config = _write_config(test_settings, tmp_path)
    env = _env_with_password(test_settings)
    assert run_module("src.cmd.db", ["init", "--config", str(config)], env=env).returncode == 0
    with engine.begin() as connection:
        connection.execute(text("UPDATE schema_versions SET version = :version WHERE version = 4"), {"version": version})

    # 版本低于或高于 4 用同一句话，check 与启动一致。
    message = f"数据库结构版本为 {version}，要求版本为 4；请使用符合目标结构版本的数据库"
    checked = run_module("src.cmd.db", ["check", "--config", str(config)], env=env)
    assert checked.returncode == 1
    assert f"操作失败：{message}" in checked.stderr

    started = run_cli(["--config", str(config)], env=env)
    assert started.returncode == 1
    assert f"启动失败：{message}" in started.stderr
    assert "1 登录" not in started.stdout
    # 普通启动不改表也不改版本行：既不会把 3 升到 4，也不会把 5 降回 4。
    assert _schema_snapshot(engine) == (tuple(sorted(EXPECTED_TABLES)), (version,))


OUTDATED_OPERATION_CHECK = (
    "operation IN ('create_member', 'sell_gym_card', 'sell_lesson_package', 'create_session', "
    "'cancel_session', 'book', 'cancel_booking', 'register_entry', 'join_waitlist')"
)
# 教练建档合入（#81）之前的脚本建成的库：约束取值里有报修操作名，没有教练建档操作名。
COACH_MISSING_OPERATION_CHECK = (
    "operation IN ('create_member', 'sell_gym_card', 'sell_lesson_package', 'create_session', "
    "'cancel_session', 'book', 'cancel_booking', 'register_entry', 'join_waitlist', 'report_fault')"
)
# 只缺报修操作名的约束：取值里有教练建档操作名，没有报修操作名。教练建档特性分支的
# 脚本先有 create_coach 而没有 report_fault，报修稍后在器械线加入，两条线合并后才同时
# 有两个值；开发分支主线上没有产出过这种约束，这里构造它来覆盖只缺报修操作名的提示。
REPORT_FAULT_MISSING_OPERATION_CHECK = (
    "operation IN ('create_member', 'create_coach', 'sell_gym_card', 'sell_lesson_package', "
    "'create_session', 'cancel_session', 'book', 'cancel_booking', 'register_entry', 'join_waitlist')"
)

# 结构检查拒绝旧约束的场景：约束定义与它实际缺少的登记操作名（按登记顺序排列）。
# 与单元目录的守护用例共用同一份数据，样例与登记不同步时本地单元入口就能发现。
OUTDATED_OPERATION_CHECK_SCENARIOS = [
    # 开发分支主线上加入报修之前的旧脚本建成的库：两个登记操作名都缺。
    (OUTDATED_OPERATION_CHECK, ("report_fault", "create_coach"), "missing-both"),
    (REPORT_FAULT_MISSING_OPERATION_CHECK, ("report_fault",), "missing-report-fault"),
    (COACH_MISSING_OPERATION_CHECK, ("create_coach",), "missing-create-coach"),
]


def expected_outdated_operation_check_message(missing: tuple[str, ...]) -> str:
    """按字面文本拼出旧约束的期望提示，不调用生产函数；守护用例逐字比对两边。"""
    return f"数据库结构过期，操作记录表的操作约束不含 {', '.join(missing)}；{FRESH_HINT}"


def _current_operation_check_clause() -> str:
    """从初始脚本取出操作约束当前的括号内定义，用来在用例结束时恢复约束。"""
    match = re.search(
        r"CONSTRAINT\s+ck_operation_records_operation\s+CHECK\s*\((.*?)\)\s*,\s*CONSTRAINT",
        script_source(), re.S,
    )
    assert match is not None
    return match.group(1)


@pytest.mark.parametrize(
    ("definition", "missing"),
    [(definition, missing) for definition, missing, _ in OUTDATED_OPERATION_CHECK_SCENARIOS],
    ids=[case_id for _, _, case_id in OUTDATED_OPERATION_CHECK_SCENARIOS],
)
def test_outdated_operation_check_is_reported_by_check_and_startup_without_repair(
    empty_mysql_database, test_settings, tmp_path, run_module, run_cli, definition, missing,
):
    """用旧约束建成的 v4 库：表和版本都对，只有操作记录表的操作约束缺少登记的操作名；
    check 与普通启动拒绝并提示换全新数据库，库不被改动。
    三个场景：加入报修之前的旧脚本两个登记操作名都缺；合成的约束只缺报修操作名；
    教练建档合入（#81）之前的脚本建成的库只缺教练建档操作名。
    约束是 DDL，不能回滚，用 try/finally 保证断言失败时也恢复。
    """
    engine = empty_mysql_database
    config = _write_config(test_settings, tmp_path)
    env = _env_with_password(test_settings)
    assert run_module("src.cmd.db", ["init", "--config", str(config)], env=env).returncode == 0
    current = _current_operation_check_clause()
    assert "'report_fault'" in current
    assert "'create_coach'" in current
    # 新建的库先通过结构检查，后面的拒绝才是换回旧定义造成的。
    check_schema(engine, required_version=4)
    try:
        # 同一事务里把约束换回旧定义；MySQL 的 DDL 隐式提交，事务退出不影响结果。
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE operation_records DROP CHECK ck_operation_records_operation")
            )
            connection.execute(text(
                "ALTER TABLE operation_records ADD CONSTRAINT ck_operation_records_operation "
                f"CHECK ({definition})"
            ))

        message = expected_outdated_operation_check_message(missing)
        with pytest.raises(InvalidState) as caught:
            check_schema(engine, required_version=4)
        assert str(caught.value) == message

        checked = run_module("src.cmd.db", ["check", "--config", str(config)], env=env)
        assert checked.returncode == 1
        assert f"操作失败：{message}" in checked.stderr

        started = run_cli(["--config", str(config)], env=env)
        assert started.returncode == 1
        assert f"启动失败：{message}" in started.stderr
        assert "1 登录" not in started.stdout

        # 只读核对没有被修复：约束定义里仍缺登记的操作名，表和版本行保持原样。
        with engine.connect() as connection:
            clause_rows = connection.execute(text(
                "SELECT check_clause FROM information_schema.check_constraints "
                "WHERE constraint_schema = DATABASE() "
                "AND constraint_name = 'ck_operation_records_operation'"
            )).all()
        assert missing_operation_check_values([row[0] for row in clause_rows]) == missing
        assert _schema_snapshot(engine) == (tuple(sorted(EXPECTED_TABLES)), (4,))
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE operation_records DROP CHECK ck_operation_records_operation")
            )
            connection.execute(text(
                "ALTER TABLE operation_records ADD CONSTRAINT ck_operation_records_operation "
                f"CHECK ({current})"
            ))

    # 恢复成功：结构检查重新通过，约束定义重新包含两个登记的操作名。
    check_schema(engine, required_version=4)
    with engine.connect() as connection:
        clause_rows = connection.execute(text(
            "SELECT check_clause FROM information_schema.check_constraints "
            "WHERE constraint_schema = DATABASE() "
            "AND constraint_name = 'ck_operation_records_operation'"
        )).all()
    assert missing_operation_check_values([row[0] for row in clause_rows]) == ()


@pytest.mark.parametrize(
    ("fail_on", "error", "completed", "failed_step", "message", "outcome_unknown"),
    [
        (
            "CREATE TABLE coaches (", None, ("schema_versions", "accounts", "members"), "coaches",
            "建表失败（已确认完成 3 张表）", "否",
        ),
        (
            "CREATE TABLE coaches (", _LostConnection("模拟连接失效"), ("schema_versions", "accounts", "members"), "coaches",
            "建表失败（已确认完成 3 张表）", "是",
        ),
        (
            "INSERT INTO schema_versions", None, EXPECTED_TABLES, "schema_versions.version",
            "写入结构版本记录失败（已确认完成 35 张表）", "否",
        ),
    ],
    ids=["midway-table", "midway-table-connection-lost", "version-record"],
)
def test_init_failure_reports_completed_steps_and_retry_hint(
    empty_mysql_database, test_settings, tmp_path, monkeypatch, capsys, run_module,
    fail_on, error, completed, failed_step, message, outcome_unknown,
):
    engine = empty_mysql_database
    config = _write_config(test_settings, tmp_path)
    env = _env_with_password(test_settings)
    real_init = db_command.init_database

    def failing_init(connection):
        return real_init(_FailOnStep(connection, fail_on, error))

    monkeypatch.setenv("DB_PASSWORD", test_settings.app.database.password)
    monkeypatch.setattr(db_command, "init_database", failing_init)
    exit_code = db_command.main(["init", "--config", str(config)])

    # 失败提示列出已确认完成的表与失败步骤；MySQL DDL 已隐式提交，这些表真实存在，版本行未写入。
    # 结果未知只取决于驱动是否报告连接失效；这里连接实际仍然有效，库中的表就是已确认完成的那几张。
    assert exit_code == 1
    captured = capsys.readouterr()
    assert f"初始化失败：{message}" in captured.err
    assert f"已确认完成：{'、'.join(completed)}" in captured.err
    assert f"失败步骤：{failed_step}" in captured.err
    assert f"结果未知：{outcome_unknown}" in captured.err
    assert "成功创建" not in captured.out
    assert _schema_snapshot(engine) == (tuple(sorted(completed)), ())

    # 再次 init 按实际状态拒绝（库不为空，改用全新数据库）；check 指出缺少的表或版本记录缺失。
    retried = run_module("src.cmd.db", ["init", "--config", str(config)], env=env)
    assert retried.returncode == 1
    assert "操作失败：数据库不为空，请使用全新数据库" in retried.stderr
    missing = sorted(set(EXPECTED_TABLES) - set(completed))
    expected = (
        f"操作失败：数据库结构不完整，缺少：{', '.join(missing)}；{FRESH_HINT}" if missing
        else f"操作失败：{VERSION_ROW_MISSING}"
    )
    checked = run_module("src.cmd.db", ["check", "--config", str(config)], env=env)
    assert checked.returncode == 1
    assert expected in checked.stderr


def test_seed_creates_demo_rows_once(initialized_mysql_database, test_settings, tmp_path, monkeypatch, capsys):
    engine = initialized_mysql_database
    config = _write_config(test_settings, tmp_path)
    monkeypatch.setenv("DB_PASSWORD", test_settings.app.database.password)
    monkeypatch.setattr("src.ui.cli.prompts.prompt_password", lambda label: "Demo_2026-pass")

    assert db_command.main(["seed", "--config", str(config), "--seed", "7"]) == 0
    output = capsys.readouterr().out
    assert "成功创建 4 个账号" in output
    assert "成功创建 1 个会员档案" in output
    assert "成功创建 1 个教练档案" in output

    with engine.connect() as connection:
        accounts = connection.execute(text(
            "SELECT username, role, password_hash, is_active FROM accounts ORDER BY id"
        )).all()
        members = connection.execute(text("SELECT id, name, phone FROM members")).all()
        coaches = connection.execute(text("SELECT id, name, phone FROM coaches")).all()
        member_links = connection.execute(text(
            "SELECT account_id, member_id, linked_by FROM member_account_links"
        )).all()
        coach_links = connection.execute(text(
            "SELECT account_id, coach_id, linked_by FROM coach_account_links"
        )).all()
    assert [(row[0], row[1], row[3]) for row in accounts] == [
        (username, role, 1) for username, role in DEMO_ACCOUNTS
    ]
    hashes = [row[2] for row in accounts]
    assert all(value.startswith("$argon2") for value in hashes)
    assert len(set(hashes)) == 4  # 每个账号独立随机盐
    phones = random.Random(7)
    expected_phones = ["1" + "".join(str(phones.randrange(10)) for _ in range(10)) for _ in range(2)]
    assert [tuple(row) for row in members] == [(1, "演示会员", expected_phones[0])]
    assert [tuple(row) for row in coaches] == [(1, "演示教练", expected_phones[1])]
    assert [tuple(row) for row in member_links] == [(1, 1, 4)]
    assert [tuple(row) for row in coach_links] == [(2, 1, 4)]
    snapshot = _demo_snapshot(engine)

    # 第二次生成被拒绝，已有账号、档案和关联行保持不变。
    assert db_command.main(["seed", "--config", str(config)]) == 1
    assert "操作失败：演示数据已存在，无需重复生成" in capsys.readouterr().err
    assert _demo_snapshot(engine) == snapshot


def test_seed_rejects_uninitialized_database_without_prompting(empty_mysql_database, test_settings, tmp_path, monkeypatch, capsys):
    engine = empty_mysql_database
    config = _write_config(test_settings, tmp_path)
    monkeypatch.setenv("DB_PASSWORD", test_settings.app.database.password)

    def unexpected_prompt(label):
        raise AssertionError("结构检查失败时不应读取密码")

    monkeypatch.setattr("src.ui.cli.prompts.prompt_password", unexpected_prompt)
    assert db_command.main(["seed", "--config", str(config)]) == 1
    assert f"操作失败：数据库未初始化，{INIT_HINT}" in capsys.readouterr().err
    assert _schema_snapshot(engine) == ((), ())
