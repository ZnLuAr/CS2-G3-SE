"""后端容器的启动引导：等待数据库就绪，空库时初始化结构，按需生成演示数据。

用法（容器内，由 deploy/entrypoint.sh 调用）：

    python -m deploy.bootstrap

行为：
- 等待数据库可连接（compose 已用健康检查保证 MySQL 就绪，这里重试兜底，
  覆盖容器重启时 depends_on 条件不再生效的场景）。
- 目标库没有任何表或视图时执行 ``python -m src.cmd.db init`` 初始化；
  结构版本记录只有 init 这一份逻辑，本脚本不重复实现。
- 库中已有表时不执行 init（init 本身也拒绝非空库），改为执行
  ``python -m src.cmd.db check`` 核对结构版本，不符合时以非零退出码结束，
  由人工处理。
- 环境变量 SEED_DEMO_DATA 为 1 时生成演示数据。CLI 的 seed 命令需要交互
  式终端输入密码，容器内改为直接调用 seed 命令所用的函数（`seed_demo_data`），四个演示账号使用环境变量
  DEMO_PASSWORD 指定的同一个密码；演示账号已存在时跳过，保证重启幂等。

输出只包含状态说明，不打印密码与连接串。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time


# 与 CLI 交互式 seed 约定一致的密码规则：6-32 位字母、数字、下划线或短横线。
_DEMO_PASSWORD_PATTERN = re.compile(r"[A-Za-z0-9_-]{6,32}")

# 等待数据库就绪的重试参数：最多 60 次、每次间隔 2 秒。
_WAIT_ATTEMPTS = 60
_WAIT_INTERVAL_SECONDS = 2.0


def wait_for_database(engine) -> None:
    """反复执行 SELECT 1 直到数据库可连接；超时以退出码 1 结束。"""
    from sqlalchemy import text

    for attempt in range(1, _WAIT_ATTEMPTS + 1):
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return
        except Exception:
            if attempt == _WAIT_ATTEMPTS:
                print(f"等待数据库就绪超时（共尝试 {attempt} 次）", file=sys.stderr)
                raise SystemExit(1)
            time.sleep(_WAIT_INTERVAL_SECONDS)


def count_tables(engine) -> int:
    """统计目标库中的表和视图数量；口径与 db init 的空库判断一致。"""
    from sqlalchemy import text

    with engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema = DATABASE() "
                "AND table_type IN ('BASE TABLE', 'VIEW')"
            )
        ).scalar_one()


def run_db_command(*arguments: str) -> None:
    """以子进程运行数据库子命令；失败时沿用其退出码结束。"""
    result = subprocess.run([sys.executable, "-m", "src.cmd.db", *arguments])
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def demo_member_exists(engine) -> bool:
    """判断演示账号是否已存在；只查账号名，不读取密码哈希。"""
    from sqlalchemy import text

    with engine.connect() as connection:
        count = connection.execute(
            text("SELECT COUNT(*) FROM accounts WHERE username = 'demo_member'")
        ).scalar_one()
    return count > 0


def read_demo_password() -> str:
    """读取并校验演示密码环境变量；缺失或非法时以退出码 1 结束。"""
    password = os.environ.get("DEMO_PASSWORD", "")
    if _DEMO_PASSWORD_PATTERN.fullmatch(password) is None:
        print(
            "SEED_DEMO_DATA=1 时需要设置 DEMO_PASSWORD，"
            "取值为 6-32 位字母、数字、下划线或短横线",
            file=sys.stderr,
        )
        raise SystemExit(1)
    return password


def ensure_demo_data(engine) -> None:
    """演示数据不存在时用同一密码生成四个演示账号；已存在时跳过。"""
    from src.cmd.db import DemoPasswordInput, seed_demo_data
    from src.db.connection import create_session_factory, transaction

    if demo_member_exists(engine):
        print("演示数据已存在，跳过生成")
        return
    password = read_demo_password()
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        with transaction(session):
            result = seed_demo_data(
                session,
                DemoPasswordInput(
                    member_password=password,
                    coach_password=password,
                    receptionist_password=password,
                    admin_password=password,
                ),
            )
    print(
        f"已生成演示数据：{result.accounts_created} 个账号、"
        f"{result.members_created} 个会员档案、{result.coaches_created} 个教练档案"
    )


def main() -> None:
    """按数据库当前状态完成初始化与演示数据，随后由入口脚本启动 Web API。"""
    from src.config import load_config
    from src.db.connection import close_engine, create_engine

    settings = load_config()
    engine = create_engine(settings)
    try:
        wait_for_database(engine)
        table_count = count_tables(engine)
        if table_count == 0:
            print("目标数据库为空，开始初始化结构")
            run_db_command("init")
        else:
            print(f"目标数据库已有 {table_count} 个表或视图，核对结构版本")
            run_db_command("check")
        if os.environ.get("SEED_DEMO_DATA") == "1":
            ensure_demo_data(engine)
    finally:
        close_engine(engine)


if __name__ == "__main__":
    main()
