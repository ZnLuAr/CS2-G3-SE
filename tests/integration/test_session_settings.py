"""连接池卫生：用例在连接上改过的会话级设置不随连接回到池里。"""

from __future__ import annotations

from sqlalchemy import text


def test_short_lock_timeout_set_on_one_connection_does_not_leak_to_next_checkout(
    initialized_mysql_database,
):
    engine = initialized_mysql_database
    with engine.connect() as connection:
        server_default = connection.execute(
            text("SELECT @@global.innodb_lock_wait_timeout")
        ).scalar_one()
        connection.execute(text("SET SESSION innodb_lock_wait_timeout = 1"))
        assert connection.execute(
            text("SELECT @@session.innodb_lock_wait_timeout")
        ).scalar_one() == 1

    # 池按先进先出分发连接，刚还回去的那条排在队尾；把空闲连接全部取出逐条核对。
    checked_out = [engine.connect() for _ in range(engine.pool.size())]
    try:
        for connection in checked_out:
            value = connection.execute(
                text("SELECT @@session.innodb_lock_wait_timeout")
            ).scalar_one()
            assert value == server_default
    finally:
        for connection in checked_out:
            connection.close()
