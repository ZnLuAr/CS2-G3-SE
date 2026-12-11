"""HTTP 请求与响应类型。"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, StrictBool, StringConstraints, field_validator

from src.errors.base import ErrorAction
from src.models.contracts import (
    AccountView,
    Actor,
    BookingEntryAuthorization,
    CoachView,
    CourseKind,
    CourseTagRemovalView,
    CourseTagView,
    CourseView,
    DurationGymCardEntryAuthorization,
    DurationGymCardProductView,
    DurationGymCardView,
    EntryView,
    EquipmentStatus,
    EquipmentView,
    GiftedGymCardOriginView,
    GymCardOriginView,
    GymCardProductView,
    GymCardStartPolicy,
    GymCardStatus,
    GymCardView,
    GymMembershipView,
    LessonPackageProductView,
    LessonPackageStatus,
    LessonPackageView,
    MaintenanceView,
    MemberStatus,
    MemberView,
    NotificationKind,
    NotificationReadResultView,
    NotificationView,
    Page,
    PurchasedGymCardOriginView,
    Role,
    RoomView,
    SessionStatus,
    SessionView,
    VisitGymCardEntryAuthorization,
    VisitGymCardProductView,
    VisitGymCardView,
)


def _validate_business_id(value: str) -> str:
    """业务编号保留 BIGINT 精度，范围为 1～2^63-1。"""
    if int(value) > 2**63 - 1:
        raise ValueError("业务编号超出范围")
    return value


BusinessId = Annotated[
    str,
    StringConstraints(strict=True, pattern=r"^[1-9][0-9]{0,18}$"),
    AfterValidator(_validate_business_id),
]


def to_camel(value: str) -> str:
    head, *tail = value.split("_")
    return head + "".join(part.capitalize() for part in tail)


def to_utc(value: datetime) -> datetime:
    """输出 UTC（合同 17.3）：数据库读出的无时区值按 UTC 解释。"""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


T = TypeVar("T")


class PageResponse(ApiModel, Generic[T]):
    """`Page[T]` 的 HTTP 表示。"""

    items: list[T]
    total: int
    page: int
    page_size: int


class MemberCreateRequest(ApiModel):
    """建档请求；`requestId` 转为 Python `request_id`（合同 17.5）。"""

    name: str
    phone: str | None
    request_id: str


class MemberUpdateRequest(ApiModel):
    """改资料请求；完整提交姓名与联系方式。"""

    name: str
    phone: str | None


class MemberStatusRequest(ApiModel):
    """归档或恢复会员请求；status 只接受 active 与 archived。"""

    status: MemberStatus


class MemberResponse(ApiModel):
    """`MemberView` 的公共字段。"""

    id: BusinessId
    name: str
    phone: str | None
    status: MemberStatus
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: MemberView) -> MemberResponse:
        return cls(
            id=str(view.id),
            name=view.name,
            phone=view.phone,
            status=view.status,
            archived_at=None if view.archived_at is None else to_utc(view.archived_at),
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )

    @classmethod
    def from_page(cls, page: Page[MemberView]) -> MemberPageResponse:
        return MemberPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


MemberPageResponse = PageResponse[MemberResponse]


class CourseTagAddRequest(ApiModel):
    """添加标签请求；课程编号来自路径参数，标签格式与重复由 Service 校验。"""

    tag: str


class CourseTagRemoveRequest(ApiModel):
    """移除标签请求；课程编号来自路径参数，重复移除由 Service 返回 removed=False。"""

    tag: str


class CourseTagResponse(ApiModel):
    """`CourseTagView` 的公共字段。"""

    course_id: BusinessId
    tag: str
    created_at: datetime

    @classmethod
    def from_view(cls, view: CourseTagView) -> CourseTagResponse:
        return cls(course_id=str(view.course_id), tag=view.tag, created_at=to_utc(view.created_at))

    @classmethod
    def from_page(cls, page: Page[CourseTagView]) -> CourseTagPageResponse:
        return CourseTagPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


CourseTagPageResponse = PageResponse[CourseTagResponse]


class CourseTagRemovalResponse(ApiModel):
    """`CourseTagRemovalView` 的公共字段。"""

    course_id: BusinessId
    tag: str
    removed: bool

    @classmethod
    def from_view(cls, view: CourseTagRemovalView) -> CourseTagRemovalResponse:
        return cls(course_id=str(view.course_id), tag=view.tag, removed=view.removed)
class NotificationResponse(ApiModel):
    """`NotificationView` 的公共字段；关联课次编号与已读时刻可为 null。"""

    id: BusinessId
    member_id: BusinessId
    session_id: BusinessId | None
    kind: NotificationKind
    title: str
    body: str
    created_at: datetime
    read_at: datetime | None

    @classmethod
    def from_view(cls, view: NotificationView) -> NotificationResponse:
        return cls(
            id=str(view.id),
            member_id=str(view.member_id),
            session_id=None if view.session_id is None else str(view.session_id),
            kind=view.kind,
            title=view.title,
            body=view.body,
            created_at=to_utc(view.created_at),
            read_at=None if view.read_at is None else to_utc(view.read_at),
        )

    @classmethod
    def from_page(cls, page: Page[NotificationView]) -> NotificationPageResponse:
        return NotificationPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


NotificationPageResponse = PageResponse[NotificationResponse]


class NotificationReadResultResponse(ApiModel):
    """`NotificationReadResultView`：全部已读的实际更新数与本次操作的已读时刻。"""

    member_id: BusinessId
    updated_count: int
    read_at: datetime

    @classmethod
    def from_view(cls, view: NotificationReadResultView) -> NotificationReadResultResponse:
        return cls(
            member_id=str(view.member_id),
            updated_count=view.updated_count,
            read_at=to_utc(view.read_at),
        )


class LoginRequest(ApiModel):
    username: str = Field(min_length=3, max_length=50)
    password: SecretStr = Field(min_length=6, max_length=32, repr=False)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        normalized = value.strip().lower()
        if re.fullmatch(r"[a-z0-9_]{3,50}", normalized) is None:
            raise ValueError("用户名格式不正确")
        return normalized

    @field_validator("password")
    @classmethod
    def validate_password_format(cls, value: SecretStr) -> SecretStr:
        if re.fullmatch(r"[A-Za-z0-9_-]{6,32}", value.get_secret_value()) is None:
            raise ValueError("密码格式不正确")
        return value


class ActorResponse(ApiModel):
    account_id: BusinessId
    role: Role
    member_id: BusinessId | None
    coach_id: BusinessId | None

    @classmethod
    def from_actor(cls, actor: Actor) -> ActorResponse:
        return cls(
            account_id=str(actor.account_id),
            role=actor.role,
            member_id=str(actor.member_id) if actor.member_id is not None else None,
            coach_id=str(actor.coach_id) if actor.coach_id is not None else None,
        )


class LoginResponse(ApiModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime
    actor: ActorResponse


class LogoutResponse(ApiModel):
    logged_out: Literal[True] = True


class AccountResponse(ApiModel):
    """`AccountView` 的公共字段；编号为字符串，未关联的档案编号为 null。"""

    id: BusinessId
    username: str
    role: Role
    is_active: bool
    member_id: BusinessId | None
    coach_id: BusinessId | None

    @classmethod
    def from_view(cls, view: AccountView) -> AccountResponse:
        return cls(
            id=str(view.id),
            username=view.username,
            role=view.role,
            is_active=view.is_active,
            member_id=None if view.member_id is None else str(view.member_id),
            coach_id=None if view.coach_id is None else str(view.coach_id),
        )

    @classmethod
    def from_page(cls, page: Page[AccountView]) -> AccountPageResponse:
        return AccountPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


AccountPageResponse = PageResponse[AccountResponse]


class AccountCreateRequest(ApiModel):
    """创建账号请求；用户名与密码规则与登录一致（合同 9.3）。"""

    username: str
    password: SecretStr = Field(min_length=6, max_length=32, repr=False)
    role: Role

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        normalized = value.strip().lower()
        if re.fullmatch(r"[a-z0-9_]{3,50}", normalized) is None:
            raise ValueError("用户名格式不正确")
        return normalized

    @field_validator("password")
    @classmethod
    def validate_password_format(cls, value: SecretStr) -> SecretStr:
        if re.fullmatch(r"[A-Za-z0-9_-]{6,32}", value.get_secret_value()) is None:
            raise ValueError("密码格式不正确")
        return value


class AccountActiveRequest(ApiModel):
    """停用或恢复账号请求；`is_active` 只接受布尔值，字符串与数字按 422 报在该字段上。"""

    is_active: StrictBool


class AccountLinkRequest(ApiModel):
    """档案关联请求；`memberId` 与 `coachId` 必须恰好提供一个，由路由函数判断。"""

    member_id: BusinessId | None = None
    coach_id: BusinessId | None = None


class ApiErrorResponse(ApiModel):
    """全部 HTTP 失败共用的安全字段和恢复动作。"""

    message: str
    action: ErrorAction
    error_type: str
    request_id: str | None = None
    record_id: BusinessId | None = None


class CoachInputRequest(ApiModel):
    """教练编辑的请求体：完整提交姓名与电话，电话可空。"""

    name: str
    phone: str | None


class CoachCreateRequest(ApiModel):
    """教练建档的请求体：在编辑字段之外带 `requestId`，与会员建档同一结构（合同 17.5）。"""

    name: str
    phone: str | None
    request_id: str


class CoachActiveRequest(ApiModel):
    """停用与恢复共用的请求体：目标状态。"""

    is_active: bool


class CoachResponse(ApiModel):
    """`CoachView` 的公共字段；编号输出为十进制字符串，时间输出为 UTC。"""

    id: BusinessId
    name: str
    phone: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: CoachView) -> CoachResponse:
        return cls(
            id=str(view.id),
            name=view.name,
            phone=view.phone,
            is_active=view.is_active,
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )

    @classmethod
    def from_page(cls, page: Page[CoachView]) -> CoachPageResponse:
        return CoachPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


CoachPageResponse = PageResponse[CoachResponse]


class EquipmentCreateRequest(ApiModel):
    """器械建档请求；去空白后的 1～N 字规则由 Service 判断，这里只拦长度。"""

    asset_code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=100)
    location: str = Field(min_length=1, max_length=100)


class EquipmentUpdateRequest(ApiModel):
    """器械资料修改请求；完整提交名称与位置，资产编号不可改。"""

    name: str = Field(min_length=1, max_length=100)
    location: str = Field(min_length=1, max_length=100)


class EquipmentFaultRequest(ApiModel):
    """器械报修请求；`requestId` 转为 Python `request_id`（合同 17.5）。"""

    description: str = Field(min_length=1, max_length=1000)
    request_id: str


class EquipmentResponse(ApiModel):
    """`EquipmentView` 的公共字段。"""

    id: BusinessId
    asset_code: str
    name: str
    location: str
    status: EquipmentStatus
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: EquipmentView) -> EquipmentResponse:
        return cls(
            id=str(view.id),
            asset_code=view.asset_code,
            name=view.name,
            location=view.location,
            status=view.status,
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )

    @classmethod
    def from_page(cls, page: Page[EquipmentView]) -> EquipmentPageResponse:
        return EquipmentPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )

EquipmentPageResponse = PageResponse[EquipmentResponse]


class MaintenanceResponse(ApiModel):
    """`MaintenanceView` 的公共字段。"""

    id: BusinessId
    equipment_id: BusinessId
    description: str
    reported_at: datetime
    resolved_at: datetime | None
    operator_id: BusinessId
    resolved_by: BusinessId | None

    @classmethod
    def from_view(cls, view: MaintenanceView) -> MaintenanceResponse:
        return cls(
            id=str(view.id),
            equipment_id=str(view.equipment_id),
            description=view.description,
            reported_at=to_utc(view.reported_at),
            resolved_at=None if view.resolved_at is None else to_utc(view.resolved_at),
            operator_id=str(view.operator_id),
            resolved_by=None if view.resolved_by is None else str(view.resolved_by),
        )

    @classmethod
    def from_page(cls, page: Page[MaintenanceView]) -> MaintenancePageResponse:
        return MaintenancePageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


MaintenancePageResponse = PageResponse[MaintenanceResponse]


def _parse_course_session_date(value: str) -> date:
    """把 YYYY-MM-DD 解析成公历日期；正则先挡住 date.fromisoformat 还接受的其他写法。"""
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("日期格式不正确") from exc


CourseSessionDate = Annotated[
    str,
    StringConstraints(strict=True, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    AfterValidator(_parse_course_session_date),
]


class CourseSessionCoachResponse(ApiModel):
    """课次里内嵌的教练。课次列表与详情都不展示联系方式，所以不带 phone。"""

    id: BusinessId
    name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: CoachView) -> "CourseSessionCoachResponse":
        return cls(
            id=str(view.id),
            name=view.name,
            is_active=view.is_active,
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )


class CourseSessionCourseResponse(ApiModel):
    """课次里内嵌的课程模板；description 可为空。"""

    id: BusinessId
    name: str
    description: str | None
    kind: CourseKind
    duration_minutes: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: CourseView) -> "CourseSessionCourseResponse":
        return cls(
            id=str(view.id),
            name=view.name,
            description=view.description,
            kind=view.kind,
            duration_minutes=view.duration_minutes,
            is_active=view.is_active,
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )


class CourseSessionRoomResponse(ApiModel):
    """课次里内嵌的场地；location 可为空。"""

    id: BusinessId
    name: str
    location: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: RoomView) -> "CourseSessionRoomResponse":
        return cls(
            id=str(view.id),
            name=view.name,
            location=view.location,
            is_active=view.is_active,
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )


class CourseSessionResponse(ApiModel):
    """SessionView 的 HTTP 表示：编号转字符串，时间转 UTC，内嵌对象不带联系方式。"""

    id: BusinessId
    course: CourseSessionCourseResponse
    coach: CourseSessionCoachResponse
    room: CourseSessionRoomResponse
    course_name: str
    kind: CourseKind
    duration_minutes: int
    starts_at: datetime
    ends_at: datetime
    capacity: int
    occupied_count: int
    available_count: int
    status: SessionStatus
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: SessionView) -> "CourseSessionResponse":
        return cls(
            id=str(view.id),
            course=CourseSessionCourseResponse.from_view(view.course),
            coach=CourseSessionCoachResponse.from_view(view.coach),
            room=CourseSessionRoomResponse.from_view(view.room),
            course_name=view.course_name,
            kind=view.kind,
            duration_minutes=view.duration_minutes,
            starts_at=to_utc(view.starts_at),
            ends_at=to_utc(view.ends_at),
            capacity=view.capacity,
            occupied_count=view.occupied_count,
            available_count=view.available_count,
            status=view.status,
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )

    @classmethod
    def from_page(cls, page: Page[SessionView]) -> "CourseSessionPageResponse":
        return CourseSessionPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


CourseSessionPageResponse = PageResponse[CourseSessionResponse]


class EntitlementPurchasedOriginResponse(ApiModel):
    """购买来源的健身卡；`kind` 是 HTTP 层补的判别键（View 联合没有它）。"""

    kind: Literal["purchase"]
    sale_order_id: BusinessId
    sale_item_id: BusinessId


class EntitlementGiftedOriginResponse(ApiModel):
    """赠送来源的健身卡；赠卡编号、触发订单明细与命中的规则版本。"""

    kind: Literal["gift"]
    gift_grant_id: BusinessId
    trigger_sale_order_id: BusinessId
    trigger_sale_item_id: BusinessId
    gift_rule_id: BusinessId


EntitlementGymCardOrigin = Annotated[
    EntitlementPurchasedOriginResponse | EntitlementGiftedOriginResponse, Field(discriminator="kind")
]


def _gym_card_origin_from_view(origin: GymCardOriginView) -> EntitlementGymCardOrigin:
    """购买与赠送两个来源形按 View 类型分派，并补上判别键 `kind`。"""
    if isinstance(origin, GiftedGymCardOriginView):
        return EntitlementGiftedOriginResponse(
            kind="gift",
            gift_grant_id=str(origin.gift_grant_id),
            trigger_sale_order_id=str(origin.trigger_sale_order_id),
            trigger_sale_item_id=str(origin.trigger_sale_item_id),
            gift_rule_id=str(origin.gift_rule_id),
        )
    return EntitlementPurchasedOriginResponse(
        kind="purchase",
        sale_order_id=str(origin.sale_order_id),
        sale_item_id=str(origin.sale_item_id),
    )


class EntitlementDurationGymCardResponse(ApiModel):
    """期限卡形：按 `validFrom`～`validUntil` 的日历窗口生效。"""

    kind: Literal["duration"]
    id: BusinessId
    member_id: BusinessId
    product_id: BusinessId
    name: str
    valid_days: int
    start_policy: GymCardStartPolicy
    valid_from: date
    valid_until: date
    status: GymCardStatus
    origin: EntitlementGymCardOrigin
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: DurationGymCardView) -> EntitlementDurationGymCardResponse:
        return cls(
            kind="duration",
            id=str(view.id),
            member_id=str(view.member_id),
            product_id=str(view.product_id),
            name=view.name,
            valid_days=view.valid_days,
            start_policy=view.start_policy,
            valid_from=view.valid_from,
            valid_until=view.valid_until,
            status=view.status,
            origin=_gym_card_origin_from_view(view.origin),
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )


class EntitlementVisitGymCardResponse(ApiModel):
    """次卡形：按剩余入场次数消费；来源只有购买（没有赠送次卡）。"""

    kind: Literal["visit"]
    id: BusinessId
    member_id: BusinessId
    product_id: BusinessId
    name: str
    total_entries: int
    remaining_entries: int
    status: GymCardStatus
    origin: EntitlementPurchasedOriginResponse
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: VisitGymCardView) -> EntitlementVisitGymCardResponse:
        return cls(
            kind="visit",
            id=str(view.id),
            member_id=str(view.member_id),
            product_id=str(view.product_id),
            name=view.name,
            total_entries=view.total_entries,
            remaining_entries=view.remaining_entries,
            status=view.status,
            origin=_gym_card_origin_from_view(view.origin),
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )


EntitlementGymCardResponse = Annotated[EntitlementDurationGymCardResponse | EntitlementVisitGymCardResponse, Field(discriminator="kind")]


def gym_card_from_view(view: GymCardView) -> EntitlementGymCardResponse:
    """期限卡与次卡两个卡形按 View 类型分派到各自的响应模型。"""
    if isinstance(view, DurationGymCardView):
        return EntitlementDurationGymCardResponse.from_view(view)
    return EntitlementVisitGymCardResponse.from_view(view)


class GymCardPageResponse(PageResponse[EntitlementGymCardResponse]):
    """健身卡分页；元素是带 `kind` 判别键的卡形联合。"""

    @classmethod
    def from_page(cls, page: Page[GymCardView]) -> GymCardPageResponse:
        return cls(
            items=[gym_card_from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


class EntitlementLessonPackageResponse(ApiModel):
    """课包：`availableLessons` 由服务端算好（剩余减占用），前端不重复算术。"""

    id: BusinessId
    member_id: BusinessId
    product_id: BusinessId
    sale_order_id: BusinessId
    sale_item_id: BusinessId
    name: str
    total_lessons: int
    remaining_lessons: int
    reserved_lessons: int
    available_lessons: int
    valid_from: date
    valid_until: date | None
    status: LessonPackageStatus
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: LessonPackageView) -> EntitlementLessonPackageResponse:
        return cls(
            id=str(view.id),
            member_id=str(view.member_id),
            product_id=str(view.product_id),
            sale_order_id=str(view.sale_order_id),
            sale_item_id=str(view.sale_item_id),
            name=view.name,
            total_lessons=view.total_lessons,
            remaining_lessons=view.remaining_lessons,
            reserved_lessons=view.reserved_lessons,
            available_lessons=view.available_lessons,
            valid_from=view.valid_from,
            valid_until=view.valid_until,
            status=view.status,
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )

    @classmethod
    def from_page(cls, page: Page[LessonPackageView]) -> LessonPackagePageResponse:
        return LessonPackagePageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


LessonPackagePageResponse = PageResponse[EntitlementLessonPackageResponse]


class GymMembershipResponse(ApiModel):
    """会员健身资格：业务日期、是否普通会员与可作为入场来源的卡编号。"""

    member_id: BusinessId
    business_date: date
    is_member: bool
    eligible_card_ids: tuple[BusinessId, ...]

    @classmethod
    def from_view(cls, view: GymMembershipView) -> GymMembershipResponse:
        return cls(
            member_id=str(view.member_id),
            business_date=view.business_date,
            is_member=view.is_member,
            eligible_card_ids=tuple(str(card_id) for card_id in view.eligible_card_ids),
        )


# ---- 产品路由族（健身房卡产品与私教课包产品，合同 17.4）----

_PRICE_PATTERN = r"^(0|[1-9][0-9]{0,7})\.[0-9]{2}$"


def _validate_price(value: str) -> str:
    """金额字符串：两位小数、不带符号；下限 0.01 由这里判断，上限由位数保证（合同 12.3.2）。"""
    if Decimal(value) < Decimal("0.01"):
        raise ValueError("金额低于下限")
    return value


ProductPrice = Annotated[
    str, StringConstraints(strict=True, pattern=_PRICE_PATTERN), AfterValidator(_validate_price)
]

ProductCount = Annotated[int, Field(strict=True, ge=1, le=2147483647)]


class GymCardProductRequest(ApiModel):
    """健身房卡产品的条款请求（创建与编辑共用）。按 kind 决定哪一组条款必填，组合约束在路由里判断。"""

    kind: Literal["duration", "visit"]
    name: str = Field(min_length=1, max_length=100)
    price: ProductPrice
    valid_days: ProductCount | None = None
    start_policy: GymCardStartPolicy | None = None
    total_entries: ProductCount | None = None


class LessonPackageProductRequest(ApiModel):
    """私教课包产品的条款请求；validDays 是必填键，null 表示长期有效。"""

    name: str = Field(min_length=1, max_length=100)
    price: ProductPrice
    lesson_credits: ProductCount
    valid_days: ProductCount | None


class ProductEnabledRequest(ApiModel):
    """销售与赠送启停的请求体。"""

    enabled: StrictBool


class DurationGymCardProductResponse(ApiModel):
    """期限卡产品的公共字段：条款平铺，带赠送状态。"""

    kind: Literal["duration"]
    id: BusinessId
    name: str
    price: str
    valid_days: int
    start_policy: GymCardStartPolicy
    is_sale_enabled: bool
    is_gift_enabled: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: DurationGymCardProductView) -> "DurationGymCardProductResponse":
        return cls(
            kind="duration", id=str(view.id), name=view.terms.name,
            price=format(view.terms.price, ".2f"), valid_days=view.terms.valid_days,
            start_policy=view.terms.start_policy, is_sale_enabled=view.is_sale_enabled,
            is_gift_enabled=view.is_gift_enabled,
            created_at=to_utc(view.created_at), updated_at=to_utc(view.updated_at),
        )


class VisitGymCardProductResponse(ApiModel):
    """次卡产品的公共字段：条款平铺，没有赠送状态。"""

    kind: Literal["visit"]
    id: BusinessId
    name: str
    price: str
    total_entries: int
    is_sale_enabled: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: VisitGymCardProductView) -> "VisitGymCardProductResponse":
        return cls(
            kind="visit", id=str(view.id), name=view.terms.name,
            price=format(view.terms.price, ".2f"), total_entries=view.terms.total_entries,
            is_sale_enabled=view.is_sale_enabled,
            created_at=to_utc(view.created_at), updated_at=to_utc(view.updated_at),
        )


GymCardProductResponse = Annotated[
    DurationGymCardProductResponse | VisitGymCardProductResponse, Field(discriminator="kind")
]


def gym_card_product_response(view: GymCardProductView) -> DurationGymCardProductResponse | VisitGymCardProductResponse:
    """按视图的种类选择响应类型。"""
    if isinstance(view, DurationGymCardProductView):
        return DurationGymCardProductResponse.from_view(view)
    return VisitGymCardProductResponse.from_view(view)


def gym_card_product_page(page: Page[GymCardProductView]) -> "GymCardProductPageResponse":
    return GymCardProductPageResponse(
        items=[gym_card_product_response(item) for item in page.items],
        total=page.total, page=page.page, page_size=page.page_size,
    )


GymCardProductPageResponse = PageResponse[GymCardProductResponse]


class LessonPackageProductResponse(ApiModel):
    """私教课包产品的公共字段：条款平铺，validDays 为 null 表示长期有效。"""

    id: BusinessId
    name: str
    price: str
    lesson_credits: int
    valid_days: int | None
    is_sale_enabled: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: LessonPackageProductView) -> "LessonPackageProductResponse":
        return cls(
            id=str(view.id), name=view.terms.name,
            price=format(view.terms.price, ".2f"), lesson_credits=view.terms.lesson_credits,
            valid_days=view.terms.valid_days, is_sale_enabled=view.is_sale_enabled,
            created_at=to_utc(view.created_at), updated_at=to_utc(view.updated_at),
        )

    @classmethod
    def from_page(cls, page: Page[LessonPackageProductView]) -> "LessonPackageProductPageResponse":
        return LessonPackageProductPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total, page=page.page, page_size=page.page_size,
        )


LessonPackageProductPageResponse = PageResponse[LessonPackageProductResponse]
# ---- 销售办理与订单查询（销售路由）追加的请求与响应类型 ----

from decimal import Decimal

from src.models.contracts import (
    DurationGymCardView,
    GiftGrantView,
    GiftedGymCardOriginView,
    GymCardSaleResultView,
    GymCardStartPolicy,
    GymCardStatus,
    LessonPackageSaleResultView,
    LessonPackageStatus,
    LessonPackageView,
    PaymentMethod,
    PaymentView,
    PurchasedGymCardOriginView,
    SaleItemKind,
    SaleItemView,
    SaleKind,
    SaleOrderDetailView,
    SaleOrderView,
    VisitGymCardView,
)


def _money(value: Decimal) -> str:
    """金额固定两位小数的字符串（合同 17.3）。"""
    return f"{value:.2f}"


class GymCardSaleRequest(ApiModel):
    """售卡请求；`requestId` 是幂等键，格式校验在 Logic 开启会话前完成。"""

    member_id: BusinessId
    gym_card_product_id: BusinessId
    method: PaymentMethod
    request_id: str = Field(min_length=1)


class LessonPackageSaleRequest(ApiModel):
    """售课包请求；`requestId` 的口径与售卡相同。"""

    member_id: BusinessId
    lesson_package_product_id: BusinessId
    method: PaymentMethod
    request_id: str = Field(min_length=1)


class SaleOrderResponse(ApiModel):
    """`SaleOrderView` 的 HTTP 表示：编号转字符串，金额两位小数，时间转 UTC。"""

    id: BusinessId
    member_id: BusinessId
    kind: SaleKind
    total_amount: str
    sold_at: datetime
    operator_id: BusinessId

    @classmethod
    def from_view(cls, view: SaleOrderView) -> SaleOrderResponse:
        return cls(
            id=str(view.id),
            member_id=str(view.member_id),
            kind=view.kind,
            total_amount=_money(view.total_amount),
            sold_at=to_utc(view.sold_at),
            operator_id=str(view.operator_id),
        )

    @classmethod
    def from_page(cls, page: Page[SaleOrderView]) -> SaleOrderPageResponse:
        return SaleOrderPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


SaleOrderPageResponse = PageResponse[SaleOrderResponse]


class SaleItemResponse(ApiModel):
    """`SaleItemView` 的 HTTP 表示：订单内一条销售项目。"""

    id: BusinessId
    sale_order_id: BusinessId
    kind: SaleItemKind
    product_id: BusinessId
    product_name: str
    quantity: int
    unit_price: str
    line_amount: str

    @classmethod
    def from_view(cls, view: SaleItemView) -> SaleItemResponse:
        return cls(
            id=str(view.id),
            sale_order_id=str(view.sale_order_id),
            kind=view.kind,
            product_id=str(view.product_id),
            product_name=view.product_name,
            quantity=view.quantity,
            unit_price=_money(view.unit_price),
            line_amount=_money(view.line_amount),
        )


class SalePaymentResponse(ApiModel):
    """`PaymentView` 的 HTTP 表示：订单那一笔收款（销售域内嵌形态）。"""

    id: BusinessId
    sale_order_id: BusinessId
    member_id: BusinessId
    amount: str
    method: PaymentMethod
    paid_at: datetime
    operator_id: BusinessId

    @classmethod
    def from_view(cls, view: PaymentView) -> SalePaymentResponse:
        return cls(
            id=str(view.id),
            sale_order_id=str(view.sale_order_id),
            member_id=str(view.member_id),
            amount=_money(view.amount),
            method=view.method,
            paid_at=to_utc(view.paid_at),
            operator_id=str(view.operator_id),
        )


class PurchasedGymCardOriginResponse(ApiModel):
    """卡的购买来源；`originKind` 是 HTTP 层新增的判别字段。"""

    origin_kind: Literal["purchase"]
    sale_order_id: BusinessId
    sale_item_id: BusinessId

    @classmethod
    def from_view(cls, view: PurchasedGymCardOriginView) -> PurchasedGymCardOriginResponse:
        return cls(
            origin_kind="purchase",
            sale_order_id=str(view.sale_order_id),
            sale_item_id=str(view.sale_item_id),
        )


class GiftedGymCardOriginResponse(ApiModel):
    """卡的赠送来源；判别字段与购买形同键。"""

    origin_kind: Literal["gift"]
    gift_grant_id: BusinessId
    trigger_sale_order_id: BusinessId
    trigger_sale_item_id: BusinessId
    gift_rule_id: BusinessId

    @classmethod
    def from_view(cls, view: GiftedGymCardOriginView) -> GiftedGymCardOriginResponse:
        return cls(
            origin_kind="gift",
            gift_grant_id=str(view.gift_grant_id),
            trigger_sale_order_id=str(view.trigger_sale_order_id),
            trigger_sale_item_id=str(view.trigger_sale_item_id),
            gift_rule_id=str(view.gift_rule_id),
        )


GymCardOriginResponse = Annotated[
    PurchasedGymCardOriginResponse | GiftedGymCardOriginResponse,
    Field(discriminator="origin_kind"),
]


def _origin_from_view(
    origin: PurchasedGymCardOriginView | GiftedGymCardOriginView,
) -> PurchasedGymCardOriginResponse | GiftedGymCardOriginResponse:
    if isinstance(origin, GiftedGymCardOriginView):
        return GiftedGymCardOriginResponse.from_view(origin)
    return PurchasedGymCardOriginResponse.from_view(origin)


class DurationGymCardResponse(ApiModel):
    """`DurationGymCardView` 的 HTTP 表示；`kind` 判别期限卡与次卡。"""

    kind: Literal["duration"]
    id: BusinessId
    member_id: BusinessId
    product_id: BusinessId
    name: str
    valid_days: int
    start_policy: GymCardStartPolicy
    valid_from: date
    valid_until: date
    status: GymCardStatus
    origin: GymCardOriginResponse
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: DurationGymCardView) -> DurationGymCardResponse:
        return cls(
            kind="duration",
            id=str(view.id),
            member_id=str(view.member_id),
            product_id=str(view.product_id),
            name=view.name,
            valid_days=view.valid_days,
            start_policy=view.start_policy,
            valid_from=view.valid_from,
            valid_until=view.valid_until,
            status=view.status,
            origin=_origin_from_view(view.origin),
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )


class VisitGymCardResponse(ApiModel):
    """`VisitGymCardView` 的 HTTP 表示；次卡只有购买来源。"""

    kind: Literal["visit"]
    id: BusinessId
    member_id: BusinessId
    product_id: BusinessId
    name: str
    total_entries: int
    remaining_entries: int
    status: GymCardStatus
    origin: PurchasedGymCardOriginResponse
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: VisitGymCardView) -> VisitGymCardResponse:
        return cls(
            kind="visit",
            id=str(view.id),
            member_id=str(view.member_id),
            product_id=str(view.product_id),
            name=view.name,
            total_entries=view.total_entries,
            remaining_entries=view.remaining_entries,
            status=view.status,
            origin=PurchasedGymCardOriginResponse.from_view(view.origin),
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )


GymCardResponse = Annotated[
    DurationGymCardResponse | VisitGymCardResponse,
    Field(discriminator="kind"),
]


def _card_from_view(
    card: DurationGymCardView | VisitGymCardView,
) -> DurationGymCardResponse | VisitGymCardResponse:
    if isinstance(card, VisitGymCardView):
        return VisitGymCardResponse.from_view(card)
    return DurationGymCardResponse.from_view(card)


class LessonPackageResponse(ApiModel):
    """`LessonPackageView` 的 HTTP 表示；长期课包的 `validUntil` 为空。"""

    id: BusinessId
    member_id: BusinessId
    product_id: BusinessId
    sale_order_id: BusinessId
    sale_item_id: BusinessId
    name: str
    total_lessons: int
    remaining_lessons: int
    reserved_lessons: int
    valid_from: date
    valid_until: date | None
    status: LessonPackageStatus
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: LessonPackageView) -> LessonPackageResponse:
        return cls(
            id=str(view.id),
            member_id=str(view.member_id),
            product_id=str(view.product_id),
            sale_order_id=str(view.sale_order_id),
            sale_item_id=str(view.sale_item_id),
            name=view.name,
            total_lessons=view.total_lessons,
            remaining_lessons=view.remaining_lessons,
            reserved_lessons=view.reserved_lessons,
            valid_from=view.valid_from,
            valid_until=view.valid_until,
            status=view.status,
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )

# 小写、带短横线的标准 UUID：入场命令的请求编号格式（合同 12.7.1，与前端 requests.ts 同一口径）。
REQUEST_ID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"

RequestId = Annotated[str, StringConstraints(strict=True, pattern=REQUEST_ID_PATTERN)]


class DurationGymCardSourceRequest(ApiModel):
    """入场来源的期限卡形：按 `kind` 判别，带健身卡编号。"""

    kind: Literal["duration_gym_card"]
    gym_card_id: BusinessId


class VisitGymCardSourceRequest(ApiModel):
    """入场来源的次卡形：按 `kind` 判别，带健身卡编号。"""

    kind: Literal["visit_gym_card"]
    gym_card_id: BusinessId


class BookingSourceRequest(ApiModel):
    """入场来源的当日预约形：按 `kind` 判别，带预约编号。"""

    kind: Literal["booking"]
    booking_id: BusinessId


EntrySourceRequest = Annotated[
    DurationGymCardSourceRequest | VisitGymCardSourceRequest | BookingSourceRequest,
    Field(discriminator="kind"),
]


class EntryRegisterRequest(ApiModel):
    """入场登记请求；来源三形按 `kind` 判别，字段顺序 `memberId, source`（合同 12.7.1）。"""

    request_id: RequestId
    member_id: BusinessId
    source: EntrySourceRequest


class DurationGymCardAuthorizationResponse(ApiModel):
    """期限卡来源的入场授权：首次入场时刻与授权业务日期。"""

    kind: Literal["duration_gym_card"]
    entry_id: BusinessId
    member_id: BusinessId
    business_date: date
    gym_card_id: BusinessId
    authorized_at: datetime


class VisitGymCardAuthorizationResponse(ApiModel):
    """次卡来源的入场授权：另带扣减 1 次后的剩余入场次数。"""

    kind: Literal["visit_gym_card"]
    entry_id: BusinessId
    member_id: BusinessId
    business_date: date
    gym_card_id: BusinessId
    remaining_entries: int
    authorized_at: datetime


class BookingAuthorizationResponse(ApiModel):
    """当日预约来源的入场授权：不扣课节，只记预约编号。"""

    kind: Literal["booking"]
    entry_id: BusinessId
    member_id: BusinessId
    business_date: date
    booking_id: BusinessId
    authorized_at: datetime


EntryAuthorizationResponse = Annotated[
    DurationGymCardAuthorizationResponse
    | VisitGymCardAuthorizationResponse
    | BookingAuthorizationResponse,
    Field(discriminator="kind"),
]


class EntryResponse(ApiModel):
    """入场记录：会员、授权来源、业务日期、入场时刻与操作者。"""

    id: BusinessId
    member_id: BusinessId
    authorization: EntryAuthorizationResponse
    business_date: date
    entered_at: datetime
    operator_id: BusinessId

    @classmethod
    def from_view(cls, view: EntryView) -> EntryResponse:
        """authorization 三形按 View 类型分派；共有的授权字段在下面统一转换。"""
        authorization = view.authorization
        common = {
            "entry_id": str(authorization.entry_id),
            "member_id": str(authorization.member_id),
            "business_date": authorization.business_date,
            "authorized_at": to_utc(authorization.authorized_at),
        }
        if isinstance(authorization, BookingEntryAuthorization):
            authorization_model = BookingAuthorizationResponse(
                kind="booking", booking_id=str(authorization.booking_id), **common,
            )
        elif isinstance(authorization, VisitGymCardEntryAuthorization):
            authorization_model = VisitGymCardAuthorizationResponse(
                kind="visit_gym_card", gym_card_id=str(authorization.gym_card_id),
                remaining_entries=authorization.remaining_entries, **common,
            )
        else:
            authorization_model = DurationGymCardAuthorizationResponse(
                kind="duration_gym_card", gym_card_id=str(authorization.gym_card_id), **common,
            )
        return cls(
            id=str(view.id),
            member_id=str(view.member_id),
            authorization=authorization_model,
            business_date=view.business_date,
            entered_at=to_utc(view.entered_at),
            operator_id=str(view.operator_id),
        )


class GiftGrantResponse(ApiModel):
    """`GiftGrantView` 的 HTTP 表示：一条赠送记录与其发出的卡。"""

    id: BusinessId
    member_id: BusinessId
    trigger_sale_order_id: BusinessId
    trigger_sale_item_id: BusinessId
    gift_rule_id: BusinessId
    sequence: int
    gym_card_id: BusinessId
    granted_at: datetime

    @classmethod
    def from_view(cls, view: GiftGrantView) -> GiftGrantResponse:
        return cls(
            id=str(view.id),
            member_id=str(view.member_id),
            trigger_sale_order_id=str(view.trigger_sale_order_id),
            trigger_sale_item_id=str(view.trigger_sale_item_id),
            gift_rule_id=str(view.gift_rule_id),
            sequence=view.sequence,
            gym_card_id=str(view.gym_card_id),
            granted_at=to_utc(view.granted_at),
        )


class SaleOrderDetailResponse(ApiModel):
    """`SaleOrderDetailView` 的 HTTP 表示：订单、项目、付款、卡、课包与赠送记录。"""

    order: SaleOrderResponse
    items: list[SaleItemResponse]
    payment: SalePaymentResponse
    gym_cards: list[GymCardResponse]
    lesson_packages: list[LessonPackageResponse]
    gift_grants: list[GiftGrantResponse]

    @classmethod
    def from_view(cls, view: SaleOrderDetailView) -> SaleOrderDetailResponse:
        return cls(
            order=SaleOrderResponse.from_view(view.order),
            items=[SaleItemResponse.from_view(item) for item in view.items],
            payment=SalePaymentResponse.from_view(view.payment),
            gym_cards=[_card_from_view(card) for card in view.gym_cards],
            lesson_packages=[
                LessonPackageResponse.from_view(package)
                for package in view.lesson_packages
            ],
            gift_grants=[GiftGrantResponse.from_view(grant) for grant in view.gift_grants],
        )


class GymCardSaleResultResponse(ApiModel):
    """`GymCardSaleResultView` 的 HTTP 表示：订单、项目、付款与所办的卡。"""

    order: SaleOrderResponse
    item: SaleItemResponse
    payment: SalePaymentResponse
    card: GymCardResponse

    @classmethod
    def from_view(cls, view: GymCardSaleResultView) -> GymCardSaleResultResponse:
        return cls(
            order=SaleOrderResponse.from_view(view.order),
            item=SaleItemResponse.from_view(view.item),
            payment=SalePaymentResponse.from_view(view.payment),
            card=_card_from_view(view.card),
        )


class LessonPackageSaleResultResponse(ApiModel):
    """`LessonPackageSaleResultView` 的 HTTP 表示：课包结果附赠送记录与赠卡。"""

    order: SaleOrderResponse
    item: SaleItemResponse
    payment: SalePaymentResponse
    package: LessonPackageResponse
    gift_grants: list[GiftGrantResponse]
    gifted_cards: list[GymCardResponse]

    @classmethod
    def from_view(cls, view: LessonPackageSaleResultView) -> LessonPackageSaleResultResponse:
        return cls(
            order=SaleOrderResponse.from_view(view.order),
            item=SaleItemResponse.from_view(view.item),
            payment=SalePaymentResponse.from_view(view.payment),
            package=LessonPackageResponse.from_view(view.package),
            gift_grants=[GiftGrantResponse.from_view(grant) for grant in view.gift_grants],
            gifted_cards=[_card_from_view(card) for card in view.gifted_cards],
        )
