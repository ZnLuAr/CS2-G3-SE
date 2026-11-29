"""通知查询范围、已读标记和候补事务内的固定通知生成。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from src.db.course_repo import SessionRepository
from src.db.member_repo import MemberRepository
from src.db.notification_repo import NotificationRepository
from src.errors import InvalidInputError, NotFoundError, PermissionDenied
from src.models.contracts import (
    Actor,
    NotificationQuery,
    NotificationReadResultView,
    Page,
    PageRequest,
)
from src.services.auth_service import AuthService

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from src.models.contracts import NotificationKind, NotificationView
    from src.models.course import CourseSession


_MAX_ID = 2**63 - 1
_WAITLIST_KINDS = ("waitlist_promoted", "waitlist_closed")
# 标题列最多 100 字，前缀之外的余量留给排课时保存的课程名称快照。
_TITLE_MAX_CHARS = 100
_BODY_MAX_CHARS = 500


def _positive_id(value: int) -> None:
    if type(value) is not int or not 1 <= value <= _MAX_ID:
        raise InvalidInputError("编号必须是数据库范围内的正整数")


def _validate_paging(paging: PageRequest) -> None:
    if (
        type(paging.page) is not int or not 1 <= paging.page <= _MAX_ID
        or type(paging.page_size) is not int or not 1 <= paging.page_size <= 100
        or (paging.page - 1) * paging.page_size > _MAX_ID
    ):
        raise InvalidInputError("页码须为有效正整数，每页条数须为 1 至 100")


def _timestamp(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise InvalidInputError("时刻必须包含时区信息")
    try:
        utc = value.astimezone(timezone.utc)
    except (OverflowError, ValueError) as exc:
        raise InvalidInputError("时刻超出数据库可用范围") from exc
    if utc.year < 1000:
        raise InvalidInputError("时刻超出数据库可用范围")
    return utc


def _waitlist_text(kind: NotificationKind, course_session: CourseSession, zone: ZoneInfo) -> tuple[str, str]:
    """按通知种类和课次快照生成标题与正文；正文只含课程名称、编号、开始时刻和操作结果。

    开始时刻由库内 UTC 时刻换算为门店时区并展示到分钟，不带时区后缀；换算使用 zoneinfo，门店时区有夏令时也正确。"""
    name = course_session.course_name
    starts_at = course_session.starts_at.astimezone(zone).strftime("%Y-%m-%d %H:%M")
    lesson = f"您候补的课次「{name}」（课次编号 {course_session.id}，开始时刻 {starts_at}）"
    if kind == "waitlist_promoted":
        return (
            f"候补递补成功：{name}"[:_TITLE_MAX_CHARS],
            f"{lesson}已递补成功，系统已为您创建正式预约。"[:_BODY_MAX_CHARS],
        )
    return (
        f"候补已关闭：{name}"[:_TITLE_MAX_CHARS],
        f"{lesson}已关闭候补，本次未能递补。"[:_BODY_MAX_CHARS],
    )


class NotificationService:
    """通知服务。

    会员只能查询和标记本人通知，其他角色不能读取通知正文；数据范围取自复核后的可信身份，
    并在仓储的每条 SQL 中带会员编号。已读写入先锁当前会员再锁通知行，顺序见架构「站内通知」。
    create_waitlist_notification 只由候补业务事务调用，不提供面向界面的创建入口；正文中的开始时刻按门店时区生成。
    业务方法共用传入 Session，由调用方 Logic 提交或回滚。
    """

    def __init__(self, auth: AuthService, *, timezone_name: str) -> None:
        """接收共用身份校验服务和门店时区名（配置项 timezone_name）；时区名无效时在装配阶段即抛 ZoneInfoNotFoundError。"""
        self._auth = auth
        self._zone = ZoneInfo(timezone_name)

    def list_notifications(
        self, session: Session, actor: Actor, query: NotificationQuery,
    ) -> Page[NotificationView]:
        """会员本人按时间倒序分页查询通知。

        unread_only 为真时 total 就是未读数，列表和总数使用同一筛选；没有记录返回空 Page。
        非会员抛 PermissionDenied，非法查询抛 InvalidInputError，不修改数据。

        返回：Page[NotificationView]。"""
        if not isinstance(query, NotificationQuery) or not isinstance(query.paging, PageRequest):
            raise InvalidInputError("通知查询格式不正确")
        if type(query.unread_only) is not bool:
            raise InvalidInputError("未读筛选必须是布尔值")
        _validate_paging(query.paging)
        actor = self._auth.verify_actor(session, actor)
        member_id = self._member_id(actor)
        return NotificationRepository(session).list(member_id, query)

    def mark_read(
        self, session: Session, actor: Actor, notification_id: int,
    ) -> NotificationView:
        """把本人一条通知标记已读。

        先锁定当前会员，再以锁定当前读只锁目标通知；已读记录返回当前 View，不再次写入。
        已读时刻取当前 UTC 时刻，且不早于通知的创建时刻（写入方机器时钟超前时改取创建时刻）。
        通知不存在或属于他人（仓储返回 None）抛 NotFoundError；非会员抛 PermissionDenied。

        返回：NotificationView。数据变更由调用方 Logic 在本次事务中提交。"""
        _positive_id(notification_id)
        actor = self._auth.verify_actor(session, actor)
        member_id = self._member_id(actor)
        self._lock_member(session, member_id)
        view = NotificationRepository(session).mark_read(
            notification_id, member_id, datetime.now(timezone.utc),
        )
        if view is None:
            raise NotFoundError("通知不存在或不可见")
        return view

    def mark_all_read(
        self, session: Session, actor: Actor,
    ) -> NotificationReadResultView:
        """把本人全部未读通知一次性标记为已读，各行的已读时刻取当前时刻与该行创建时刻的较晚者。

        先锁定当前会员，再按通知编号升序锁定未读行后原子更新；没有未读记录时 updated_count 为 0。
        通知由另一台机器上的事务写入、对方时钟超前时，当前时刻会早于这些行的创建时刻，它们改取创建时刻，
        所以同一次操作里各行的已读时刻可能不同。非会员抛 PermissionDenied。

        返回：NotificationReadResultView，含会员编号、实际更新数和本次操作使用的 UTC 已读时刻。"""
        actor = self._auth.verify_actor(session, actor)
        member_id = self._member_id(actor)
        self._lock_member(session, member_id)
        read_at = datetime.now(timezone.utc)
        updated_count = NotificationRepository(session).mark_all_read(member_id, read_at)
        return NotificationReadResultView(
            member_id=member_id, updated_count=updated_count, read_at=read_at,
        )

    def create_waitlist_notification(
        self, session: Session, member_id: int, session_id: int,
        kind: NotificationKind, created_at: datetime,
    ) -> NotificationView:
        """在候补业务事务内生成固定标题正文并写通知，返回 NotificationView。

        输入为会员编号、课次编号、固定种类及带时区的时刻（内部转换为 UTC）；通知插入排在候补、预约和操作记录之后，
        由调用方 Logic 与业务状态一起提交或回滚。本方法不校验操作者，调用权来自应用内部装配。
        正文中的课次开始时刻按门店时区展示到分钟，不带时区后缀。
        会员或课次不存在抛 NotFoundError；编号、种类或时刻非法抛 InvalidInputError；
        SQL 失败原样传播，由调用方 Logic 映射为 StorageError。
        """
        _positive_id(member_id)
        _positive_id(session_id)
        if not isinstance(kind, str) or kind not in _WAITLIST_KINDS:
            raise InvalidInputError("通知种类不在固定集合内")
        created_at = _timestamp(created_at)
        if MemberRepository(session).lock(member_id) is None:
            raise NotFoundError("会员档案不存在")
        course_session = SessionRepository(session).lock(session_id)
        if course_session is None:
            raise NotFoundError("课次不存在")
        title, body = _waitlist_text(kind, course_session, self._zone)
        return NotificationRepository(session).create(
            member_id, session_id, kind, title, body, created_at,
        )

    @staticmethod
    def _member_id(actor: Actor) -> int:
        if actor.role != "member" or actor.member_id is None:
            raise PermissionDenied("只有会员可以查看和标记本人的通知")
        return actor.member_id

    @staticmethod
    def _lock_member(session: Session, member_id: int) -> None:
        """按合同先取得会员行锁，再由仓储锁通知行。

        verify_actor 锁定账号关联档案时已持有该行，这里显式重申锁序，同一事务重复锁定不会等待。"""
        MemberRepository(session).lock(member_id)
