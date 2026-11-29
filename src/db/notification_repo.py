"""通知数据访问：所有查询和更新都在 SQL 中带会员范围。"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, bindparam, column, func, select, table, text

from src.models.contracts import NotificationQuery, NotificationView, Page

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from src.models.contracts import NotificationKind


_NOTIFICATIONS = table(
    "notifications",
    column("id"), column("member_id"), column("session_id"), column("kind"),
    column("title"), column("body"), column("created_at", DateTime()), column("read_at", DateTime()),
)
_UNREAD = _NOTIFICATIONS.c.read_at.is_(None)
# 单条已读实际写入时在 session.info 里置 True；用例层提交成功后据此记录一次成功日志，重复标记不记。
NOTIFICATION_READ_KEY = "notification.read.applied"


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _stored(value: datetime) -> datetime:
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _view(row) -> NotificationView:
    session_id = row["session_id"]
    read_at = row["read_at"]
    return NotificationView(
        id=int(row["id"]), member_id=int(row["member_id"]),
        session_id=None if session_id is None else int(session_id),
        kind=row["kind"], title=row["title"], body=row["body"],
        created_at=_utc(row["created_at"]),
        read_at=None if read_at is None else _utc(read_at),
    )


class NotificationRepository:
    """使用传入会话读写通知；查询未命中返回 None，事务由 Logic 管理。

    会员范围由服务根据可信身份生成并随每次调用传入；本类不再判断权限。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def get(self, notification_id: int, member_id: int) -> NotificationView | None:
        """读取范围内的通知详情；不存在或不可见返回 None，不修改数据。"""
        row = self._session.execute(
            select(_NOTIFICATIONS).where(
                _NOTIFICATIONS.c.id == notification_id, _NOTIFICATIONS.c.member_id == member_id,
            ),
        ).mappings().first()
        return None if row is None else _view(row)

    def list(self, member_id: int, query: NotificationQuery) -> Page[NotificationView]:
        """按 created_at、id 倒序分页，总数和当页使用同一组筛选条件。

        unread_only 为真时两处都附加 read_at IS NULL，此时 total 就是未读数。
        调用方在同一事务内执行 COUNT 和分页查询，REPEATABLE READ 保证二者取自同一快照。

        返回：Page[NotificationView]。"""
        conditions = [_NOTIFICATIONS.c.member_id == member_id]
        if query.unread_only:
            conditions.append(_UNREAD)
        total = self._session.execute(
            select(func.count()).select_from(_NOTIFICATIONS).where(*conditions),
        ).scalar_one()
        paging = query.paging
        rows = self._session.execute(
            select(_NOTIFICATIONS).where(*conditions)
            .order_by(_NOTIFICATIONS.c.created_at.desc(), _NOTIFICATIONS.c.id.desc())
            .limit(paging.page_size).offset((paging.page - 1) * paging.page_size),
        ).mappings().all()
        return Page(
            items=[_view(row) for row in rows], total=int(total),
            page=paging.page, page_size=paging.page_size,
        )

    def create(
        self, member_id: int, session_id: int, kind: NotificationKind,
        title: str, body: str, created_at: datetime,
    ) -> NotificationView:
        """插入服务生成的固定正文，read_at 为空；与候补状态变更共用事务，不自行提交。

        返回：NotificationView，编号取自数据库生成的自增主键。"""
        result = self._session.execute(
            text(
                "INSERT INTO notifications (member_id, session_id, kind, title, body, created_at, read_at) "
                "VALUES (:member_id, :session_id, :kind, :title, :body, :created_at, NULL)"
            ).bindparams(bindparam("created_at", type_=DateTime())),
            {
                "member_id": member_id, "session_id": session_id, "kind": kind,
                "title": title, "body": body, "created_at": _stored(created_at),
            },
        )
        return NotificationView(
            id=int(result.lastrowid), member_id=member_id, session_id=session_id, kind=kind,
            title=title, body=body, created_at=_utc(created_at), read_at=None,
        )

    def mark_read(
        self, notification_id: int, member_id: int, read_at: datetime,
    ) -> NotificationView | None:
        """会员已加锁后以锁定当前读取得目标行，只更新仍为未读的行。

        重复标记返回带原 read_at 的当前 View，不再次写入；不存在或不在范围内返回 None，由 Service 转换为业务异常。
        写入的已读时刻不早于该行的创建时刻：通知由另一台机器上的事务写入，对方时钟超前时传入的当前时刻可能早于
        created_at，直接写入会被 ck_notifications_read_time 拒绝，此时改取 created_at。
        实际写入时在 session.info 标记 NOTIFICATION_READ_KEY。

        返回：NotificationView | None。"""
        row = self._session.execute(
            select(_NOTIFICATIONS).where(
                _NOTIFICATIONS.c.id == notification_id, _NOTIFICATIONS.c.member_id == member_id,
            ).with_for_update(),
        ).mappings().first()
        if row is None:
            return None
        view = _view(row)
        if view.read_at is not None:
            return view
        read_at = max(_utc(read_at), view.created_at)
        self._session.execute(
            text(
                "UPDATE notifications SET read_at = :read_at "
                "WHERE id = :notification_id AND member_id = :member_id AND read_at IS NULL"
            ).bindparams(bindparam("read_at", type_=DateTime())),
            {
                "notification_id": notification_id, "member_id": member_id,
                "read_at": _stored(read_at),
            },
        )
        self._session.info[NOTIFICATION_READ_KEY] = True
        return replace(view, read_at=read_at)

    def mark_all_read(self, member_id: int, read_at: datetime) -> int:
        """会员已加锁后按通知 id 升序锁定范围内未读行，再用一条 UPDATE 写入已读时刻。

        写入的已读时刻不早于各行的创建时刻：创建时刻晚于传入时刻的行改取创建时刻，理由同 mark_read；
        各行创建时刻不同，所以在 UPDATE 里逐行比较，同一次操作里各行的已读时刻可能不同。

        返回：实际更新数；没有未读记录时为 0。"""
        self._session.execute(
            select(_NOTIFICATIONS.c.id)
            .where(_NOTIFICATIONS.c.member_id == member_id, _UNREAD)
            .order_by(_NOTIFICATIONS.c.id)
            .with_for_update()
        ).all()
        result = self._session.execute(
            text(
                "UPDATE notifications SET read_at = CASE WHEN created_at > :read_at THEN created_at ELSE :read_at END "
                "WHERE member_id = :member_id AND read_at IS NULL"
            ).bindparams(bindparam("read_at", type_=DateTime())),
            {"member_id": member_id, "read_at": _stored(read_at)},
        )
        return int(result.rowcount)
