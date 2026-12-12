"""进程内日志快照保存处与请求级依赖。

合同 17.6：快照是管理员专属数据，进程内保存所有者、固定条目和创建时刻；
每个账号至多一份，刷新（再次保存）整条替换，有效期 10 分钟。
同步路由在线程池里执行，save 与 get 全程持锁，锁内只有字典操作与时间比较。
"""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Request

from src.errors.business import ConflictError, InvalidState, NotFoundError
from src.models.contracts import LogSnapshot

SNAPSHOT_LIFETIME = timedelta(minutes=10)


class LogSnapshotStore:
    """按所有者账号保存日志快照；字典以账号编号为键，天然满足每账号一份。"""

    def __init__(self, lifetime: timedelta = SNAPSHOT_LIFETIME) -> None:
        self.lifetime = lifetime
        self._records: dict[int, tuple[str, LogSnapshot]] = {}
        self._lock = threading.Lock()

    def save(self, owner_account_id: int, snapshot: LogSnapshot) -> str:
        """保存快照并返回新标识；同账号旧标识立即失效（此后访问返回 404）。"""
        snapshot_id = uuid.uuid4().hex
        with self._lock:
            self._records[owner_account_id] = (snapshot_id, snapshot)
        return snapshot_id

    def get(self, owner_account_id: int, snapshot_id: str) -> LogSnapshot:
        """取回本人仍在有效期内的快照。

        他人快照、已替换或从未存在的标识抛 NotFoundError（404）；
        本人快照超过有效期时先删除该过期条目再抛 ConflictError（409）。
        过期清理只发生在访问时且只删本人记录，其余账号的过期条目
        留到他们自己访问时处理，避免超时快照落到 404 而不是合同要求的 409。
        """
        with self._lock:
            record = self._records.get(owner_account_id)
            if record is None or record[0] != snapshot_id:
                raise NotFoundError("日志快照不存在，请重新创建")
            captured_at = record[1].captured_at
            if captured_at.tzinfo is None:
                captured_at = captured_at.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - captured_at > self.lifetime:
                del self._records[owner_account_id]
                raise ConflictError("日志快照已过期，请重新创建")
            return record[1]


def get_log_snapshot_store(request: Request) -> LogSnapshotStore:
    """从应用状态取请求级快照保存处；随 create_app 的 lifespan 创建。"""
    store = getattr(request.app.state, "log_snapshot_store", None)
    if store is None:
        raise InvalidState("日志快照保存处尚未启动")
    return store
