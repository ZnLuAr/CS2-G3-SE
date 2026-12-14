"""TEST-08：空库初始化后用 information_schema 核对合同索引与单列唯一索引。"""

from sqlalchemy import text


# 13.10 第 6 条与 15.2.7「预约授权索引契约」。
BOOKING_AUTHORIZATION_INDEX = ("member_id", "status", "session_id")
# 合同要求唯一的单列：9.2 用户名重复、13.7.1 重复评价、14.2 重复资产编号都抛 ConflictError。
UNIQUE_COLUMNS = {"accounts": "username", "equipment": "asset_code", "reviews": "booking_id"}


def _indexes(connection, table: str) -> list[tuple[str, int, tuple[str, ...]]]:
    """返回表的全部索引，每项为（索引名, 是否非唯一, 按序号排列的列）。"""
    rows = connection.execute(text(
        "SELECT index_name, non_unique, "
        "GROUP_CONCAT(column_name ORDER BY seq_in_index) AS columns_in_order "
        "FROM information_schema.statistics "
        "WHERE table_schema = DATABASE() AND table_name = :table "
        "GROUP BY index_name, non_unique"
    ), {"table": table})
    return [(name, non_unique, tuple(columns.split(","))) for name, non_unique, columns in rows]


def test_initialized_schema_has_booking_authorization_index(initialized_mysql_database):
    """体测授权截止按 (member_id, status, session_id) 连接预约，初始化后该索引须存在且列顺序一致。"""
    with initialized_mysql_database.connect() as connection:
        indexes = _indexes(connection, "bookings")

    assert BOOKING_AUTHORIZATION_INDEX in [columns for _, _, columns in indexes]


def test_unique_columns_have_exactly_one_single_column_unique_index(initialized_mysql_database):
    """MODIFY COLUMN … UNIQUE 曾让 MySQL 另建 <列名>_2；现在每列只有一个唯一索引且只含该列。"""
    with initialized_mysql_database.connect() as connection:
        unique_indexes = {
            table: [
                columns
                for _, non_unique, columns in _indexes(connection, table)
                if non_unique == 0 and column in columns
            ]
            for table, column in UNIQUE_COLUMNS.items()
        }

    assert unique_indexes == {table: [(column,)] for table, column in UNIQUE_COLUMNS.items()}
