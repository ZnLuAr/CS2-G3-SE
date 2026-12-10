"""权益查询服务。

复核当前身份后提供健身房卡、私教课包、普通会员资格的查询与作废。
作废写数据但不提交：数据变更由调用方 EntitlementLogic 在本次事务中提交或回滚。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from src.db.booking_repo import BookingRepository
from src.db.gym_card_repo import GymCardRepository
from src.db.lesson_package_repo import LessonPackageRepository
from src.db.member_repo import MemberRepository
from src.db.sale_item_repo import SaleItemRepository
from src.errors import (
    InvalidInputError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
    StorageError,
)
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
    VisitGymCardView,
)
from src.services.auth_service import AuthService
from src.services.validation import MAX_ID, require_positive_id

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.models.gym_card import (
        DurationGymCard,
        GymCard,
        GymCardAggregate,
        VisitGymCard,
    )
    from src.models.lesson_package import LessonPackage
    from src.models.sale_item import SaleItem

_CARD_KINDS = ("duration", "visit")
_CARD_STATUSES = ("active", "void")
_ORIGIN_KINDS = ("purchase", "gift")


def _require_date(value: date | None, message: str) -> None:
    """要求日期筛选是 date；datetime 会同时命中 isinstance(date) 检查，须先排除。"""
    if value is not None and (not isinstance(value, date) or isinstance(value, datetime)):
        raise InvalidInputError(message)


def _require_paging(paging: PageRequest, message: str) -> None:
    """先校验分页对象的类型，再校验页码与每页条数；都按同一条消息拒绝。

    调用方显式传入 None 或其他类型时，直接取 paging.page 会抛
    AttributeError，按合同 12.3.4 归为输入不合法。
    """
    if not isinstance(paging, PageRequest):
        raise InvalidInputError(message)
    if (
        type(paging.page) is not int or not 1 <= paging.page <= MAX_ID
        or type(paging.page_size) is not int or not 1 <= paging.page_size <= 100
        or (paging.page - 1) * paging.page_size > MAX_ID
    ):
        raise InvalidInputError(message)


def _card_view(aggregate: GymCardAggregate) -> GymCardView:
    """把卡聚合转换为 DurationGymCardView 或 VisitGymCardView。

    期限卡与次卡按 kind 组装；来源由聚合自带（合同 12.9.2），本服务不反查。
    """
    root = aggregate.card
    if aggregate.duration is not None:
        return DurationGymCardView(
            kind="duration", id=root.id, member_id=root.member_id,
            product_id=root.product_id, name=root.name,
            valid_days=aggregate.duration.valid_days,
            start_policy=aggregate.duration.start_policy,
            valid_from=aggregate.duration.valid_from,
            valid_until=aggregate.duration.valid_until,
            status=root.status, origin=aggregate.origin,
            created_at=root.created_at, updated_at=root.updated_at,
        )
    return VisitGymCardView(
        kind="visit", id=root.id, member_id=root.member_id,
        product_id=root.product_id, name=root.name,
        total_entries=aggregate.visit.total_entries,
        remaining_entries=aggregate.visit.remaining_entries,
        status=root.status, origin=aggregate.origin,
        created_at=root.created_at, updated_at=root.updated_at,
    )


def _package_view_from(package: LessonPackage, sale_item: SaleItem) -> LessonPackageView:
    """把课包存储模型与它的销售项目行组装成 LessonPackageView。

    订单编号取自销售项目行；可用课节是 View 上的计算属性，
    由剩余课节减预约占用得出。
    """
    return LessonPackageView(
        id=package.id, member_id=package.member_id, product_id=package.product_id,
        sale_order_id=sale_item.sale_order_id,
        sale_item_id=package.purchase_sale_item_id, name=package.name,
        total_lessons=package.total_lessons,
        remaining_lessons=package.remaining_lessons,
        reserved_lessons=package.reserved_lessons,
        valid_from=package.valid_from, valid_until=package.valid_until,
        status=package.status, created_at=package.created_at,
        updated_at=package.updated_at,
    )


def _package_view(package: LessonPackage, session: Session) -> LessonPackageView:
    """单条课包转 View：按销售项目编号反查订单；缺失抛 StorageError。"""
    items = SaleItemRepository(session).list_by_ids([package.purchase_sale_item_id])
    if not items:
        raise StorageError("课包缺少销售项目")
    return _package_view_from(package, items[0])


class EntitlementQueryService:
    """权益查询与作废服务；actor 先经 AuthService.verify_actor 在当前事务内复核。

    查询不修改数据；作废写入但由 Logic 提交。
    """

    def __init__(self, auth: AuthService, *, timezone_name: str) -> None:
        """接收共用身份校验服务与门店时区名称。

        门店时区用于把 UTC 当前时刻换算成门店业务日期：资格查询未指定
        业务日期时按门店当天计算。
        """
        self._auth = auth
        self._timezone = ZoneInfo(timezone_name)

    def get_gym_card(
        self, session: Session, actor: Actor, gym_card_id: int
    ) -> GymCardView:
        """输入健身房卡编号，返回带 kind、来源和条款快照的 GymCardView。

        会员仅查本人，前台与管理员可查全部；不存在或越权统一抛
        NotFoundError，不泄露存在性；教练抛 PermissionDenied。
        查询保持业务数据，不加锁、不写数据。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role == "coach":
            raise PermissionDenied("当前角色不能查询健身房卡")
        require_positive_id(gym_card_id, "健身房卡编号")
        aggregate = GymCardRepository(session).get(gym_card_id)
        if aggregate is None:
            raise NotFoundError("健身房卡不存在")
        if current.role == "member" and aggregate.card.member_id != current.member_id:
            raise NotFoundError("健身房卡不存在")
        return _card_view(aggregate)

    def list_gym_cards(
        self, session: Session, actor: Actor, query: GymCardQuery
    ) -> Page[GymCardView]:
        """输入会员、种类、状态、来源、日期和分页筛选，返回 Page[GymCardView]。

        会员未传 member_id 时按本人查询；显式传他人编号抛 NotFoundError
        （与记录不存在同一消息，不做静默改写）；前台和管理员可查全部。
        条件非法抛 InvalidInputError；查询保持业务数据。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role == "coach":
            raise PermissionDenied("当前角色不能查询健身房卡")
        if not isinstance(query, GymCardQuery):
            raise InvalidInputError("卡查询格式不正确")
        scoped = _validated_card_query(query)
        if current.role == "member":
            if current.member_id is None:
                raise PermissionDenied("当前登录身份缺少会员档案")
            if query.member_id is not None and query.member_id != current.member_id:
                raise NotFoundError("健身房卡不存在")
            scoped = replace(scoped, member_id=current.member_id)
        aggregates, total = GymCardRepository(session).list(scoped)
        return Page(
            items=[_card_view(aggregate) for aggregate in aggregates],
            total=total, page=scoped.paging.page,
            page_size=scoped.paging.page_size,
        )

    def get_lesson_package(
        self, session: Session, actor: Actor, lesson_package_id: int
    ) -> LessonPackageView:
        """输入课包编号，返回含销售来源与余额的 LessonPackageView。

        会员仅查本人，前台与管理员可查全部；不存在或越权统一抛
        NotFoundError；教练抛 PermissionDenied。查询保持业务数据。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role == "coach":
            raise PermissionDenied("当前角色不能查询课包")
        require_positive_id(lesson_package_id, "课包编号")
        package = LessonPackageRepository(session).get(lesson_package_id)
        if package is None:
            raise NotFoundError("课包不存在")
        if current.role == "member" and package.member_id != current.member_id:
            raise NotFoundError("课包不存在")
        return _package_view(package, session)

    def list_lesson_packages(
        self, session: Session, actor: Actor, query: LessonPackageQuery
    ) -> Page[LessonPackageView]:
        """输入会员、状态、日期、余额和分页条件，返回 Page[LessonPackageView]。

        会员未传 member_id 时按本人查询；显式传他人编号抛 NotFoundError；
        前台和管理员可查全部；条件非法抛 InvalidInputError。
        当页课包的销售项目按编号去重后一次批量读取，不在循环中逐行查询。
        查询保持业务数据。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role == "coach":
            raise PermissionDenied("当前角色不能查询课包")
        if not isinstance(query, LessonPackageQuery):
            raise InvalidInputError("课包查询格式不正确")
        scoped = _validated_package_query(query)
        if current.role == "member":
            if current.member_id is None:
                raise PermissionDenied("当前登录身份缺少会员档案")
            if query.member_id is not None and query.member_id != current.member_id:
                raise NotFoundError("课包不存在")
            scoped = replace(scoped, member_id=current.member_id)
        packages, total = LessonPackageRepository(session).list(scoped)
        sale_items = {
            item.id: item
            for item in SaleItemRepository(session).list_by_ids(
                sorted({package.purchase_sale_item_id for package in packages})
            )
        }
        views = []
        for package in packages:
            item = sale_items.get(package.purchase_sale_item_id)
            if item is None:
                raise StorageError("课包缺少销售项目")
            views.append(_package_view_from(package, item))
        return Page(
            items=views, total=total, page=scoped.paging.page,
            page_size=scoped.paging.page_size,
        )

    def get_gym_membership(
        self, session: Session,
        actor: Actor,
        member_id: int,
        business_date: date | None = None,
    ) -> GymMembershipView:
        """输入会员编号与可空业务日期，返回 GymMembershipView。

        日期为空时由服务取门店当天（构造时注入的时区），不接受界面自行
        计算；有效期限卡与有余额次卡的资格按卡编号升序去重。
        会员仅查本人，前台与管理员可查；越权与目标档案不存在抛
        NotFoundError；教练抛 PermissionDenied。查询不扣次、不读预约。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role == "coach":
            raise PermissionDenied("当前角色不能查询会员资格")
        require_positive_id(member_id, "会员编号")
        _require_date(business_date, "业务日期格式不合法")
        if current.role == "member":
            if current.member_id is None:
                raise PermissionDenied("当前登录身份缺少会员档案")
            if member_id != current.member_id:
                raise NotFoundError("会员不存在")
        # 目标档案在服务层校验：档案不存在与会员越权用同一条消息，不区分存在性。
        if MemberRepository(session).get(member_id) is None:
            raise NotFoundError("会员不存在")
        resolved = (
            business_date if business_date is not None
            else datetime.now(timezone.utc).astimezone(self._timezone).date()
        )
        eligible = GymCardRepository(session).list_eligible_ids(member_id, resolved)
        return GymMembershipView(
            member_id=member_id, business_date=resolved,
            is_member=bool(eligible), eligible_card_ids=eligible,
        )

    def void_gym_card(
        self, session: Session, actor: Actor, gym_card_id: int
    ) -> GymCardView:
        """管理员输入卡编号，锁定卡并永久设置 void，返回最新 GymCardView。

        重复作废返回当前结果，不再写入；历史订单、付款、赠送与入场记录
        不动。不存在抛 NotFoundError，非管理员抛 PermissionDenied。
        锁序：卡根行、kind 对应的子表行；返回视图的根记录与子表行取锁定
        读返回的行，只有来源沿用聚合读（来源行建卡后不再变化），等锁之后
        不用锁前快照拼视图。写入由 Logic 统一提交。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("仅管理员可以作废健身房卡")
        require_positive_id(gym_card_id, "健身房卡编号")
        repository = GymCardRepository(session)
        card = repository.lock(gym_card_id)
        if card is None:
            raise NotFoundError("健身房卡不存在")
        if card.kind == "duration":
            duration = repository.lock_duration(gym_card_id)
            visit = None
        else:
            duration = None
            visit = repository.lock_visit(gym_card_id)
        if duration is None and visit is None:
            raise StorageError("健身房卡详情缺失")
        if card.status == "void":
            return self._view_from_locked_rows(repository, card, duration, visit)
        updated = repository.set_status(gym_card_id, "void")
        return self._view_from_locked_rows(repository, updated, duration, visit)

    def void_lesson_package(
        self, session: Session, actor: Actor, lesson_package_id: int
    ) -> LessonPackageView:
        """管理员输入课包编号，按会员、课包、预约取锁，返回最新 LessonPackageView。

        要求占用为零且没有 reserved/checked_in 预约，否则抛 InvalidState；
        重复作废返回当前结果，历史订单、付款与消课保持可查。
        开放预约用锁定当前读检查，不沿用等锁前的一致性读快照；
        不存在抛 NotFoundError，非管理员抛 PermissionDenied。
        写入由 Logic 统一提交。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("仅管理员可以作废课包")
        require_positive_id(lesson_package_id, "课包编号")
        repository = LessonPackageRepository(session)
        package = repository.get(lesson_package_id)
        if package is None:
            raise NotFoundError("课包不存在")
        member = MemberRepository(session).lock(package.member_id)
        if member is None:
            raise StorageError("课包归属的会员档案缺失")
        locked = repository.lock(lesson_package_id)
        if locked is None:
            raise NotFoundError("课包不存在")
        if locked.status == "void":
            return _package_view(locked, session)
        if locked.reserved_lessons != 0:
            raise InvalidState("课包尚有预约占用的课节，不能作废")
        if BookingRepository(session).has_open_for_package(lesson_package_id, locked.member_id):
            raise InvalidState("课包存在未结束的预约，不能作废")
        return _package_view(repository.set_status(lesson_package_id, "void"), session)

    def _view_from_locked_rows(
        self,
        repository: GymCardRepository,
        card: GymCard,
        duration: DurationGymCard | None,
        visit: VisitGymCard | None,
    ) -> GymCardView:
        """用锁定读返回的根记录与子表行拼视图，来源取聚合读。

        一致性读快照在身份复核阶段建立，聚合里的根记录与子表行可能是等锁
        之前的旧值，这里只用聚合携带的来源；聚合缺失视为持久化完整性错误。
        """
        aggregate = repository.get(card.id)
        if aggregate is None:
            raise StorageError("健身房卡详情缺失")
        return _card_view(replace(aggregate, card=card, duration=duration, visit=visit))


def _validated_card_query(query: GymCardQuery) -> GymCardQuery:
    """校验卡查询的枚举、日期与分页字段；member_id 由调用方按角色处理。"""
    if query.member_id is not None:
        require_positive_id(query.member_id, "会员编号")
    if query.kind is not None and query.kind not in _CARD_KINDS:
        raise InvalidInputError("卡类型不合法")
    if query.status is not None and query.status not in _CARD_STATUSES:
        raise InvalidInputError("卡状态不合法")
    if query.origin_kind is not None and query.origin_kind not in _ORIGIN_KINDS:
        raise InvalidInputError("来源类型不合法")
    _require_date(query.valid_on, "有效日期格式不合法")
    _require_date(query.expires_before, "有效日期格式不合法")
    if (
        query.valid_on is not None and query.expires_before is not None
        and query.valid_on >= query.expires_before
    ):
        raise InvalidInputError("有效日期区间不合法")
    _require_paging(query.paging, "分页参数不合法，每页为 1 至 100 条")
    return query


def _validated_package_query(query: LessonPackageQuery) -> LessonPackageQuery:
    """校验课包查询的枚举、日期、余额上限与分页字段。"""
    if query.member_id is not None:
        require_positive_id(query.member_id, "会员编号")
    if query.status is not None and query.status not in _CARD_STATUSES:
        raise InvalidInputError("课包状态不合法")
    _require_date(query.valid_on, "有效日期格式不合法")
    _require_date(query.expires_before, "有效日期格式不合法")
    if (
        query.valid_on is not None and query.expires_before is not None
        and query.valid_on >= query.expires_before
    ):
        raise InvalidInputError("有效日期区间不合法")
    if query.available_lessons_at_most is not None and (
        type(query.available_lessons_at_most) is not int
        or query.available_lessons_at_most < 0
    ):
        raise InvalidInputError("余额上限必须是不小于 0 的整数")
    _require_paging(query.paging, "分页参数不合法，每页为 1 至 100 条")
    return query
