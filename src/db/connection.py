"""数据库连接池、结构检查和事务边界。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from typing import TYPE_CHECKING

from src.config import AppSettings

if TYPE_CHECKING:
    from sqlalchemy.engine import Connection, Engine
    from sqlalchemy.orm import Session


CURRENT_SCHEMA_VERSION: int = 4
REQUIRED_SCHEMA_TABLES: tuple[str, ...] = (
    "schema_versions", "accounts", "members", "coaches",
    "member_account_links", "coach_account_links",
    "courses", "course_tags", "rooms", "course_sessions", "notifications",
    "equipment", "maintenance_records", "body_measurements", "operation_records",
    "gym_card_products", "duration_gym_card_products", "visit_gym_card_products",
    "lesson_package_products", "lesson_package_gift_rules",
    "sale_orders", "sale_items", "gym_card_sale_items", "lesson_package_sale_items",
    "payments", "gift_grants",
    "gym_cards", "duration_gym_cards", "visit_gym_cards", "lesson_packages",
    "bookings", "consumption_records", "waitlist_entries", "gym_entries", "reviews",
)

# 结构脚本就地修改 CHECK 取值后，在这里登记新增的取值：结构检查据此识别用旧脚本建成的库。
OPERATION_CHECK_CONSTRAINT = "ck_operation_records_operation"
REQUIRED_OPERATION_CHECK_VALUES: tuple[str, ...] = ("report_fault", "create_coach")


def create_engine(settings: AppSettings) -> Engine:
    """按配置创建 MySQL 引擎，新连接使用 UTC、严格 SQL 模式和 REPEATABLE READ。"""
    from sqlalchemy import create_engine as sa_create_engine, event
    from sqlalchemy.engine import URL
    from src.errors.storage import StorageError

    db = settings.database

    connection_url = URL.create(
        drivername="mysql+pymysql",
        username=db.username,
        password=db.password,
        host=db.host,
        port=db.port,
        database=db.database,
        query={"charset": db.charset},
    )

    try:
        engine = sa_create_engine(
            connection_url,
            pool_size=db.pool_size,
            max_overflow=0,
            pool_timeout=5,
            pool_pre_ping=True,  # 检查连接是否存活
            isolation_level="REPEATABLE READ",
            connect_args={"connect_timeout": 5, "read_timeout": 30, "write_timeout": 30},
            echo=False,  # 不打印 SQL（避免泄露敏感数据）
        )

        @event.listens_for(engine, "connect")
        def _configure_connection(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("SET time_zone = '+00:00'")
                cursor.execute("SET SESSION sql_mode = 'STRICT_TRANS_TABLES,NO_ZERO_DATE,NO_ZERO_IN_DATE'")
            finally:
                cursor.close()

        return engine
    except Exception as exc:
        raise StorageError("无法创建数据库引擎") from exc


def create_session_factory(engine: Engine) -> Callable[[], Session]:
    """返回会话工厂；后续每次业务调用使用一个独立会话。"""
    from sqlalchemy.orm import sessionmaker

    factory = sessionmaker(bind=engine, expire_on_commit=False)
    return factory


def check_connection(engine: Engine) -> None:
    """只检查连通性，不建表；失败抛 StorageError。"""
    from sqlalchemy import text
    from src.errors.storage import StorageError

    try:
        with engine.connect() as conn:
            # 执行简单查询检查连接
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        raise StorageError("数据库连接失败") from exc


# 结构核对各分支的提示。数据库维护命令（src.cmd.db）与普通启动共用，保证同一状态只有一种说法。
INIT_COMMAND = "python -m src.cmd.db init"
UNINITIALIZED_MESSAGE = f"数据库未初始化，请先运行：{INIT_COMMAND}"
FRESH_DATABASE_HINT = f"请使用全新数据库重新运行：{INIT_COMMAND}"
VERSION_ROW_MISSING_MESSAGE = f"数据库版本记录缺失；{FRESH_DATABASE_HINT}"
SCHEMA_CHECK_FAILED_MESSAGE = "数据库结构检查失败"


def incomplete_schema_message(missing: list[str]) -> str:
    """缺少必需表时的提示：列出缺少的表，并指向全新数据库重新初始化。"""
    return f"数据库结构不完整，缺少：{', '.join(missing)}；{FRESH_DATABASE_HINT}"


def version_mismatch_message(current_version: int, required_version: int) -> str:
    """结构版本不是要求版本时的提示；高于或低于要求版本用同一句话。"""
    return f"数据库结构版本为 {current_version}，要求版本为 {required_version}；请使用符合目标结构版本的数据库"


def outdated_operation_check_message(missing: list[str]) -> str:
    """操作记录表的操作约束缺少登记的操作名时的提示：列出缺少的操作名，并指向全新数据库重新初始化。"""
    return f"数据库结构过期，操作记录表的操作约束不含 {', '.join(missing)}；{FRESH_DATABASE_HINT}"


def missing_operation_check_values(check_clauses: Sequence[str]) -> tuple[str, ...]:
    """返回操作约束定义里没有列出的必需操作名，全部列出时返回空元组。

    输入是数据库报告的 CHECK 约束定义，没有取到定义时是空序列。数据库报告的定义里，
    列名带反引号，字符串带字符集前缀，而且每个单引号前多一个转义用的反斜杠（例如
    _utf8mb4 后面依次是反斜杠、单引号、report_fault、反斜杠、单引号）。这里先把
    「反斜杠加单引号」还原成单引号，再只认单引号里的字面量；操作名里不含引号和反斜杠。
    """
    import re

    listed: set[str] = set()
    for clause in check_clauses:
        listed.update(re.findall(r"'([^']*)'", clause.replace("\\'", "'")))
    return tuple(value for value in REQUIRED_OPERATION_CHECK_VALUES if value not in listed)


def read_schema_version(
    connection: Connection, required_version: int = CURRENT_SCHEMA_VERSION,
) -> int:
    """在给定连接上核对必需表、结构版本和操作记录表的操作约束，返回最新结构版本；不改数据库。

    失败抛 InvalidState：数据库未初始化、缺少必需表、版本记录缺失、版本不是要求版本
    或操作记录表的操作约束缺少登记的操作名。
    查询失败时原样抛出驱动异常，由调用方决定转换为哪种存储错误。
    """
    from sqlalchemy import text
    from sqlalchemy.exc import SQLAlchemyError
    from src.errors.business import InvalidState

    try:
        result = connection.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'"
            )
        )
        actual = {row[0] for row in result.fetchall()}
        if "schema_versions" not in actual:
            # 空库可以运行 init；已有表却没有版本表多半是 init 中途失败留下的，init 会拒绝非空库，只能换全新数据库。
            raise InvalidState(UNINITIALIZED_MESSAGE if not actual else VERSION_ROW_MISSING_MESSAGE)
        missing = sorted(set(REQUIRED_SCHEMA_TABLES) - actual)
        if missing:
            raise InvalidState(incomplete_schema_message(missing))
        current = connection.execute(
            text("SELECT version FROM schema_versions ORDER BY version DESC LIMIT 1")
        ).fetchone()
    except InvalidState:
        raise
    except SQLAlchemyError as exc:
        driver_error = getattr(exc, "orig", None)
        driver_args = getattr(driver_error, "args", ())
        # 1146 是 MySQL 的“表不存在”。必需表刚核对过仍报此错，按版本记录缺失处理。
        if driver_args and driver_args[0] == 1146:
            raise InvalidState(VERSION_ROW_MISSING_MESSAGE) from exc
        raise
    if current is None:
        raise InvalidState(VERSION_ROW_MISSING_MESSAGE)
    current_version = int(current[0])
    if current_version != required_version:
        raise InvalidState(version_mismatch_message(current_version, required_version))
    clauses = connection.execute(
        text(
            "SELECT check_clause FROM information_schema.check_constraints "
            f"WHERE constraint_schema = DATABASE() AND constraint_name = '{OPERATION_CHECK_CONSTRAINT}'"
        )
    ).fetchall()
    missing_values = missing_operation_check_values([row[0] for row in clauses])
    if missing_values:
        raise InvalidState(outdated_operation_check_message(list(missing_values)))
    return current_version


def check_schema(engine: Engine, required_version: int = CURRENT_SCHEMA_VERSION) -> None:
    """核对必需表、结构版本与操作记录表的操作约束；不符合时拒绝普通启动，不自动改表。"""
    from src.errors.business import InvalidState
    from src.errors.storage import StorageError

    try:
        with engine.connect() as conn:
            read_schema_version(conn, required_version)
    except InvalidState:
        raise
    except Exception as exc:
        raise StorageError(SCHEMA_CHECK_FAILED_MESSAGE) from exc


def transaction(
    session: Session,
    *,
    request_id: str | None = None,
    record_id: int | None = None,
) -> AbstractContextManager[Session]:
    """返回事务上下文；提交未知时保留调用方提供的核实编号。"""
    from contextlib import contextmanager

    @contextmanager
    def _transaction():
        try:
            yield session
            # flush 中的约束失败表示事务确定没有提交，应保留原异常供服务映射。
            session.flush()
        except BaseException:
            try:
                session.rollback()
            except BaseException:
                pass
            raise
        try:
            session.commit()
        except BaseException as exc:
            from src.errors.storage import OutcomeUnknownError

            try:
                session.rollback()
            except BaseException:
                pass
            raise OutcomeUnknownError(
                "事务提交结果未知",
                request_id=request_id,
                record_id=record_id,
            ) from exc

    return _transaction()


def close_engine(engine: Engine) -> None:
    """释放连接池；失败抛安全 StorageError，由调用方保留主流程故障。"""
    from src.errors.storage import StorageError

    try:
        engine.dispose()
    except (EOFError, KeyboardInterrupt):
        raise
    except Exception as exc:
        raise StorageError("关闭数据库资源失败") from exc
