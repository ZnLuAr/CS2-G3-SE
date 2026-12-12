"""日志快照路由：创建固定快照与在快照内筛选分页。

按合同 17.6 的 `/log-snapshots` 路由族，把 HTTP 请求映射为 `AuthLogic`
合同；权限与业务校验由 Service 完成，快照保存在进程内的
`LogSnapshotStore`（随应用生命周期创建）。
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import AwareDatetime

from src.errors.business import InvalidInputError
from src.logic import LogicBundle
from src.models.contracts import Actor, DateWindow, LogQuery, PageRequest
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.log_snapshots import LogSnapshotStore, get_log_snapshot_store
from src.web.schemas import (
    BusinessId,
    LogEntryPageResponse,
    LogEntryResponse,
    LogSnapshotResponse,
)

router = APIRouter(prefix="/api/log-snapshots", tags=["logs"])


@router.post("", response_model=LogSnapshotResponse)
def create_snapshot(
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
    store: LogSnapshotStore = Depends(get_log_snapshot_store),
) -> LogSnapshotResponse:
    """创建日志快照（允许角色 admin，由 Service 复核）。"""
    snapshot = logic.auth.open_log_snapshot(actor)
    snapshot_id = store.save(actor.account_id, snapshot)
    return LogSnapshotResponse.from_snapshot(snapshot, snapshot_id)


@router.get("/{snapshot_id}/entries", response_model=LogEntryPageResponse)
def list_entries(
    snapshot_id: str = Path(..., pattern=r"^[0-9a-f]{32}$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    start: AwareDatetime | None = Query(None),
    end: AwareDatetime | None = Query(None),
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] | None = Query(None),
    operation: str | None = Query(None, min_length=1, max_length=64),
    actor_id: BusinessId | None = Query(None, alias="actorId"),
    request_id: str | None = Query(None, alias="requestId", min_length=1, max_length=64),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
    store: LogSnapshotStore = Depends(get_log_snapshot_store),
) -> LogEntryPageResponse:
    """在本人固定快照内筛选分页（允许角色 admin，由 Service 复核）。"""
    if (start is None) != (end is None):
        raise InvalidInputError("时间范围必须同时提供开始和结束")
    snapshot = store.get(actor.account_id, snapshot_id)
    window = None if start is None else DateWindow(start=start, end=end)
    result = logic.auth.query_logs(
        actor,
        LogQuery(
            window=window,
            level=level,
            operation=operation,
            actor_id=None if actor_id is None else int(actor_id),
            request_id=request_id,
            paging=PageRequest(page=page, page_size=page_size),
        ),
        snapshot=snapshot,
    )
    return LogEntryPageResponse(
        items=[LogEntryResponse.from_entry(item) for item in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
    )
