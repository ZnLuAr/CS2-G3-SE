"""权益查询服务：健身房卡查询、会员资格查询与作废。

权限在服务层校验：会员只能查询本人权益，前台与管理员可查全部，教练不能批量查看。
查询不改数据；作废由用例层在事务内提交。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from src.db.gym_card_repo import GymCardRepository
from src.errors.business import InvalidInputError, NotFoundError, PermissionDenied
from src.errors.storage import StorageError
from src.models.contracts import (
    Actor,
    DurationGymCardView,
    GymCardQuery,
    GymCardView,
    GymMembershipView,
    LessonPackageQuery,
    LessonPackageView,
    Page,
    PageRequest,
    PurchasedGymCardOriginView,
    VisitGymCardView,
)
from src.models.gym_card import GymCardAggregate

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.services.auth_service import AuthService


class EntitlementQueryService:
    """权益查询服务。"""

    def __init__(self, auth: AuthService, *, timezone_name: str = "Asia/Shanghai") -> None:
        """接收共用身份校验服务和门店时区名（配置项 timezone_name）。"""
        self._auth = auth
        self._zone = ZoneInfo(timezone_name)

    def get_gym_card(
        self, session: Session, actor: Actor, gym_card_id: int
    ) -> GymCardView:
        """输入健身房卡编号，返回带 kind、来源和条款快照的 GymCardView。

        会员仅查本人，前台与管理员可查全部；不存在或不可见抛 NotFoundError。
        """
        current = self._auth.verify_actor(session, actor)
        card_id = _normalize_positive(gym_card_id, "健身房卡编号")
        cards = GymCardRepository(session)
        aggregate = cards.get(card_id)
        if aggregate is None:
            raise NotFoundError("健身房卡不存在")
        _ensure_card_visible(current, aggregate)
        return _to_card_view(aggregate, cards.origins((card_id,)).get(card_id))

    def list_gym_cards(
        self, session: Session, actor: Actor, query: GymCardQuery
    ) -> Page[GymCardView]:
        """按会员、种类、状态、来源、日期与分页筛选，返回 Page[GymCardView]。

        会员范围在 SQL 计数与分页前应用；条件非法抛 InvalidInputError。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role == "coach":
            raise PermissionDenied("教练不能查看会员权益")
        normalized = _normalize_gym_card_query(query)
        if current.role == "member":
            scoped = Actor(
                account_id=current.account_id,
                role=current.role,
                member_id=current.member_id,
                coach_id=None,
            )
            normalized = _with_member(normalized, current.member_id)
        else:
            scoped = current
        cards = GymCardRepository(session)
        aggregates, total = cards.list(normalized)
        origins = cards.origins(tuple(item.card.id for item in aggregates))
        items = [
            _to_card_view(item, origins.get(item.card.id)) for item in aggregates
        ]
        return Page(
            items=items,
            total=total,
            page=normalized.paging.page,
            page_size=normalized.paging.page_size,
        )

    def get_gym_membership(
        self, session: Session,
        actor: Actor,
        member_id: int,
        business_date: date | None = None,
    ) -> GymMembershipView:
        """输入会员编号与可空业务日期，返回 GymMembershipView。

        日期为空时取门店当天；有效期限卡与有余额次卡按会员去重。
        会员仅查本人，前台与管理员可查；不可见抛 NotFoundError。
        """
        current = self._auth.verify_actor(session, actor)
        target_id = _normalize_positive(member_id, "会员编号")
        if current.role == "coach":
            raise PermissionDenied("教练不能查看会员资格")
        if current.role == "member" and current.member_id != target_id:
            raise NotFoundError("会员不存在")
        target_date = (
            datetime.now(self._zone).date()
            if business_date is None
            else _normalize_date(business_date, "业务日期")
        )
        eligible = GymCardRepository(session).list_eligible_ids(target_id, target_date)
        return GymMembershipView(
            member_id=target_id,
            business_date=target_date,
            is_member=bool(eligible),
            eligible_card_ids=eligible,
        )

    def void_gym_card(
        self, session: Session, actor: Actor, gym_card_id: int
    ) -> GymCardView:
        """管理员作废健身卡：锁定后设置 void，返回最新 GymCardView。

        重复作废返回当前结果；不存在抛 NotFoundError，越权抛 PermissionDenied。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("当前角色不能作废健身卡")
        card_id = _normalize_positive(gym_card_id, "健身房卡编号")
        cards = GymCardRepository(session)
        locked = cards.lock(card_id)
        if locked is None:
            raise NotFoundError("健身房卡不存在")
        if locked.status != "void":
            cards.set_status(card_id, "void")
        aggregate = cards.get(card_id)
        if aggregate is None:
            raise StorageError("读取作废后的健身房卡失败")
        return _to_card_view(aggregate, cards.origins((card_id,)).get(card_id))

    def get_lesson_package(
        self, session: Session, actor: Actor, lesson_package_id: int
    ) -> LessonPackageView:
        """输入课包编号，返回含销售来源与余额的 LessonPackageView。会员仅查本人，前台与管理员可查全部；不存在或不可见抛 NotFoundError，查询保持业务数据。

        当前业务方法为占位，调用抛 NotImplementedError。
        """
        raise NotImplementedError("EntitlementQueryService.get_lesson_package 尚未实现")

    def list_lesson_packages(
        self, session: Session, actor: Actor, query: LessonPackageQuery
    ) -> Page[LessonPackageView]:
        """输入会员、状态、日期、余额和分页条件，返回 Page[LessonPackageView]。会员仅查本人，前台与管理员可查全部；条件非法抛 InvalidInputError，查询保持业务数据。

        当前业务方法为占位，调用抛 NotImplementedError。
        """
        raise NotImplementedError("EntitlementQueryService.list_lesson_packages 尚未实现")



    def void_lesson_package(
        self, session: Session, actor: Actor, lesson_package_id: int
    ) -> LessonPackageView:
        """管理员输入课包编号，按会员、课包、预约取锁，返回最新 LessonPackageView。要求占用为零且没有 reserved/checked_in 预约，否则抛 InvalidState；重复作废返回当前结果，历史保持可查，写入由 Logic 统一提交。

        当前业务方法为占位，调用抛 NotImplementedError。
        """
        raise NotImplementedError("EntitlementQueryService.void_lesson_package 尚未实现")


def _normalize_positive(value: int, label: str) -> int:
    """编号必须是正整数。"""
    if type(value) is not int or value < 1:
        raise InvalidInputError(f"{label}必须是从 1 开始的整数")
    return value


def _normalize_date(value: date, label: str) -> date:
    """日期筛选只接受 date，不接受 datetime。"""
    if type(value) is not date:
        raise InvalidInputError(f"{label}格式不合法")
    return value


def _normalize_gym_card_query(query: GymCardQuery) -> GymCardQuery:
    """校验卡查询条件；分页沿用 PageRequest 的 1..100 约束。"""
    if not isinstance(query, GymCardQuery):
        raise InvalidInputError("查询条件格式不合法")
    if query.member_id is not None:
        _normalize_positive(query.member_id, "会员编号")
    if query.kind is not None and query.kind not in ("duration", "visit"):
        raise InvalidInputError("卡种类不合法")
    if query.status is not None and query.status not in ("active", "void"):
        raise InvalidInputError("卡状态不合法")
    if query.origin_kind is not None and query.origin_kind not in ("purchase", "gift"):
        raise InvalidInputError("权益来源不合法")
    if query.valid_on is not None:
        _normalize_date(query.valid_on, "有效日期")
    if query.expires_before is not None:
        _normalize_date(query.expires_before, "到期日期")
    paging = query.paging
    if not isinstance(paging, PageRequest):
        raise InvalidInputError("分页条件格式不合法")
    if type(paging.page) is not int or paging.page < 1:
        raise InvalidInputError("页码必须是从 1 开始的整数")
    if type(paging.page_size) is not int or not 1 <= paging.page_size <= 100:
        raise InvalidInputError("每页条数必须是 1 至 100 的整数")
    return query


def _with_member(query: GymCardQuery, member_id: int | None) -> GymCardQuery:
    """把查询范围限定到指定会员（会员只能看本人）。"""
    if query.member_id == member_id:
        return query
    return GymCardQuery(
        member_id=member_id,
        kind=query.kind,
        status=query.status,
        origin_kind=query.origin_kind,
        valid_on=query.valid_on,
        expires_before=query.expires_before,
        paging=query.paging,
    )


def _ensure_card_visible(actor: Actor, aggregate: GymCardAggregate) -> None:
    """会员只能看本人卡；教练不能看；越权按不存在处理。"""
    if actor.role == "coach":
        raise PermissionDenied("教练不能查看会员权益")
    if actor.role == "member" and actor.member_id != aggregate.card.member_id:
        raise NotFoundError("健身房卡不存在")


def _to_card_view(
    aggregate: GymCardAggregate, origin
) -> GymCardView:
    """把卡聚合与来源转换为固定的 GymCardView。"""
    card = aggregate.card
    if origin is None:
        raise StorageError("健身房卡缺少来源记录")
    if card.kind == "duration":
        duration = aggregate.duration
        if duration is None:
            raise StorageError("期限卡缺少类型详情")
        return DurationGymCardView(
            kind="duration",
            id=card.id,
            member_id=card.member_id,
            product_id=card.product_id,
            name=card.name,
            valid_days=duration.valid_days,
            start_policy=duration.start_policy,
            valid_from=duration.valid_from,
            valid_until=duration.valid_until,
            status=card.status,
            origin=origin,
            created_at=card.created_at,
            updated_at=card.updated_at,
        )
    visit = aggregate.visit
    if visit is None:
        raise StorageError("次卡缺少类型详情")
    if not isinstance(origin, PurchasedGymCardOriginView):
        raise StorageError("次卡的来源不合法")
    return VisitGymCardView(
        kind="visit",
        id=card.id,
        member_id=card.member_id,
        product_id=card.product_id,
        name=card.name,
        total_entries=visit.total_entries,
        remaining_entries=visit.remaining_entries,
        status=card.status,
        origin=origin,
        created_at=card.created_at,
        updated_at=card.updated_at,
    )
