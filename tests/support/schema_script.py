"""解析初始结构脚本，并按 MySQL 的规则推算外键自动建立的索引。

结构初始化集成用例把 information_schema 回读的表、列、主键、外键和索引与这里解析出的声明比对。
索引规则是纯函数，不连数据库也能验证。
"""
from __future__ import annotations

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "sql" / "001_initial_schema.sql"

# information_schema.statistics 中一个索引的回读结果：(是否唯一, 按列序号排列的列)。
IndexColumns = tuple[bool, list[str]]
# 脚本中的一个外键：(约束名，未命名时为 None；列；引用表；引用列)。
ForeignKey = tuple[str | None, tuple[str, ...], str, tuple[str, ...]]


def script_source() -> str:
    return SCHEMA_PATH.read_text(encoding="utf-8")


def script_tables(source: str) -> dict[str, str]:
    """返回脚本中每张表的 CREATE TABLE 主体，顺序即脚本建表顺序。"""
    return dict(re.findall(r"CREATE TABLE (\w+) \((.*?)\) ENGINE=InnoDB", source, re.S))


def without_comments(body: str) -> str:
    return re.sub(r"--[^\n]*", "", body)


def script_columns(body: str) -> tuple[str, ...]:
    """按脚本的固定缩进取列声明：以列类型开头的行是列，约束、索引和 CHECK 续行都不是。"""
    return tuple(re.findall(
        r"^[ \t]+(\w+)\s+(?:BIGINT|INT|BOOLEAN|VARCHAR|CHAR|DECIMAL|DATETIME|DATE)\b",
        without_comments(body), re.M,
    ))


def script_primary_key(body: str) -> str | None:
    """脚本只在列声明上使用行内 PRIMARY KEY；返回该列名，没有时返回 None。"""
    match = re.search(
        r"^[ \t]+(\w+)\s+\w+(?:\(\d+(?:,\d+)?\))?\b[^\n]*\bPRIMARY KEY\b",
        without_comments(body), re.M,
    )
    return match[1] if match else None


def script_foreign_keys(body: str) -> list[ForeignKey]:
    """脚本中按定义顺序排列的外键。

    未命名外键的约束名由 MySQL 生成，所以比对外键时不比较名称；推算自动索引时需要定义顺序。
    """
    return [
        (name or None, tuple(re.findall(r"\w+", columns)), target, tuple(re.findall(r"\w+", target_columns)))
        for name, columns, target, target_columns in re.findall(
            r"(?:CONSTRAINT\s+(\w+)\s+)?FOREIGN KEY\s*\(([^)]+)\)\s*REFERENCES\s*(\w+)\s*\(([^)]+)\)",
            without_comments(body), re.S,
        )
    ]


def script_indexes(body: str) -> dict[str, IndexColumns]:
    """脚本声明的索引：名称 → (是否唯一, 列)。列内联 UNIQUE 和无名 UNIQUE 的索引名按 MySQL 规则取列名。"""
    body = without_comments(body)
    indexes: dict[str, IndexColumns] = {}
    for keyword, name, columns in re.findall(r"\b(UNIQUE\s+KEY|KEY)\s+(\w+)\s*\(([^)]*)\)", body):
        indexes[name] = (keyword.startswith("UNIQUE"), [c.strip() for c in columns.split(",")])
    # CONSTRAINT 名 UNIQUE (…) 有名称；无名 UNIQUE (…) 的索引名是首列。
    for name, columns in re.findall(r"(?:(\w+)\s+)?UNIQUE\s*\(([^)]*)\)", body):
        columns = columns.split(",")
        indexes[name or columns[0].strip()] = (True, [c.strip() for c in columns])
    for name in re.findall(r"^[ \t]+(\w+)\s+[^\n,]*\bUNIQUE\b\s*,?\s*$", body, re.M):
        indexes[name] = (True, [name])
    return indexes


def script_modified_unique_indexes(source: str) -> dict[tuple[str, str], str]:
    """脚本中重新声明列内联 UNIQUE 的 MODIFY COLUMN 语句 → (表, 列) 对应的另一个索引名。

    CREATE TABLE 已为该列建了同名的唯一索引，MODIFY COLUMN 再次写 UNIQUE 时 MySQL 会另建一个
    名称加 _2 后缀的唯一索引，而不是复用已有索引。
    """
    source = without_comments(source)
    return {
        (table, column): f"{column}_2"
        for table, column in re.findall(
            r"ALTER\s+TABLE\s+(\w+)\s+MODIFY\s+COLUMN\s+(\w+)\s[^\n]*\bUNIQUE\b", source,
        )
    }


def expected_implicit_indexes(
    declared: dict[str, IndexColumns], primary_key: str | None, foreign_keys: list[ForeignKey],
) -> list[tuple[str | None, tuple[str, ...]]]:
    """推算 MySQL 会为哪些外键自动建立索引，返回 (约束名或 None, 外键列)，顺序即外键定义顺序。

    外键列已经是某个索引（脚本声明的索引、主键或更早外键的自动索引）的最左前缀时不再另建；
    否则另建一个只含该外键列的非唯一索引，名称取约束名，未命名时取首列。
    """
    covering: list[tuple[str, ...]] = [tuple(columns) for _, columns in declared.values()]
    if primary_key:
        covering.append((primary_key,))
    implicit: list[tuple[str | None, tuple[str, ...]]] = []
    for name, columns, _, _ in foreign_keys:
        if not any(index[:len(columns)] == columns for index in covering):
            implicit.append((name, columns))
            covering.append(columns)
    return implicit


def index_mismatches(
    table: str, body: str, live: dict[str, IndexColumns], duplicated_unique: dict[str, str],
) -> list[str]:
    """返回一张表的索引回读结果与脚本不符之处，空列表表示一致。

    live 是 information_schema.statistics 中该表的索引：名称 → (是否唯一, 列)。
    duplicated_unique 是本表中 MODIFY COLUMN 再次声明 UNIQUE 另建的唯一索引：索引名 → 列，出现时核对它只含该列。
    脚本没有声明、也不是 PRIMARY 的索引必须与「没有声明前缀索引的外键」一一对应：列与该外键完全相同且非唯一。
    """
    declared = script_indexes(body)
    problems: list[str] = []
    for name, (unique, columns) in declared.items():
        actual = live.get(name)
        if actual is None:
            problems.append(f"{table}.{name}：脚本声明的索引不存在")
        elif actual != (unique, columns):
            problems.append(f"{table}.{name}：脚本声明 {unique, columns}，实际 {actual}")
    for name, column in duplicated_unique.items():
        actual = live.get(name)
        if actual is not None and actual != (True, [column]):
            problems.append(f"{table}.{name}：应为只含 {column} 的唯一索引，实际 {actual}")
    implicit = expected_implicit_indexes(declared, script_primary_key(body), script_foreign_keys(body))
    actual_implicit = sorted(
        (unique, tuple(columns))
        for name, (unique, columns) in live.items()
        if name not in declared and name not in duplicated_unique and name != "PRIMARY"
    )
    expected_implicit = sorted((False, columns) for _, columns in implicit)
    if actual_implicit != expected_implicit:
        problems.append(f"{table}：外键自动索引应为 {expected_implicit}，实际 {actual_implicit}")
    for name, columns in implicit:
        if name is not None and live.get(name) != (False, list(columns)):
            problems.append(f"{table}.{name}：外键自动索引应为 {(False, list(columns))}，实际 {live.get(name)}")
    return problems
