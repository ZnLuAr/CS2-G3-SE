"""核对架构承诺的组合索引与单列唯一声明。"""

from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[2]

# 13.10 第 6 条与 15.2.7「预约授权索引契约」：体测授权截止按会员、状态、课节连接预约。
BOOKING_AUTHORIZATION_INDEX = ("member_id", "status", "session_id")
# 合同要求唯一的单列：9.2 用户名重复抛 ConflictError，13.7.1 重复评价由 UNIQUE(booking_id) 拒绝，
# 14.2 重复资产编号抛 ConflictError。
UNIQUE_COLUMNS = {"accounts": "username", "equipment": "asset_code", "reviews": "booking_id"}
# 表级约束与索引行以这些关键字开头，其余行视为列定义。
TABLE_CONSTRAINT_KEYWORDS = frozenset({"PRIMARY", "UNIQUE", "KEY", "INDEX", "CONSTRAINT", "FOREIGN", "CHECK"})
# 表级索引的两种写法：CONSTRAINT 名 UNIQUE (列…) 与 [UNIQUE] KEY|INDEX 名 (列…)。
_INDEX = re.compile(
    r"CONSTRAINT\s+\w+\s+UNIQUE\s+(?:KEY\s+|INDEX\s+)?(?:\w+\s+)?\(([^)]+)\)"
    r"|(UNIQUE\s+)?(?:KEY|INDEX)\s+\w+\s*\(([^)]+)\)"
)


def _tables(source: str) -> dict[str, str]:
    return dict(re.findall(r"CREATE TABLE (\w+) \((.*?)\) ENGINE=InnoDB", source, re.S))


def _indexes(body: str) -> list[tuple[bool, tuple[str, ...]]]:
    """取出表级索引，忽略索引名；每项为（是否唯一, 列顺序）。"""
    return [
        (bool(constraint or unique), tuple(re.findall(r"\w+", constraint or named)))
        for constraint, unique, named in _INDEX.findall(body)
    ]


def _inline_unique_columns(body: str) -> set[str]:
    """列定义行内联 UNIQUE 的列，不含表级 UNIQUE KEY 与 CONSTRAINT。"""
    columns = set()
    for line in body.splitlines():
        words = line.strip().rstrip(",").split()
        if words and words[0].upper() not in TABLE_CONSTRAINT_KEYWORDS and "UNIQUE" in words:
            columns.add(words[0])
    return columns


def _unique_single_columns(body: str) -> set[str]:
    """CREATE TABLE 中声明为单列唯一的列：列定义内联 UNIQUE，或只含一列的表级唯一索引。"""
    table_level = {columns[0] for unique, columns in _indexes(body) if unique and len(columns) == 1}
    return _inline_unique_columns(body) | table_level


def _modify_unique_columns(source: str) -> set[tuple[str, str]]:
    """ALTER TABLE … MODIFY COLUMN … 带 UNIQUE 的（表, 列）；COMMENT 文本不参与匹配。"""
    return set(re.findall(
        r"ALTER\s+TABLE\s+(\w+)\s+MODIFY\s+COLUMN\s+(\w+)[^;'\n]*?\bUNIQUE\b", source,
    ))


def test_initial_schema_declares_booking_authorization_index():
    """体测授权截止按 (member_id, status, session_id) 连接预约，索引列顺序须与合同一致。"""
    actual = _tables((ROOT / "sql/001_initial_schema.sql").read_text(encoding="utf-8"))

    assert BOOKING_AUTHORIZATION_INDEX in [columns for _, columns in _indexes(actual["bookings"])]


def test_single_column_uniqueness_is_declared_in_create_table():
    """合同要求唯一的单列须在 CREATE TABLE 声明唯一，MODIFY COLUMN 不再重复该声明。"""
    source = (ROOT / "sql/001_initial_schema.sql").read_text(encoding="utf-8")
    actual = _tables(source)

    for table, column in _modify_unique_columns(source):
        assert column not in _unique_single_columns(actual[table]), (
            f"{table}.{column} 的唯一性在 CREATE TABLE 与 MODIFY COLUMN 各声明一次，"
            "MySQL 会为后者另建一个同列唯一索引"
        )
    for table, column in UNIQUE_COLUMNS.items():
        assert column in _unique_single_columns(actual[table]), f"{table}.{column} 须在 CREATE TABLE 声明唯一"
