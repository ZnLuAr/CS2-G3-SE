"""HTTP 请求与响应类型。"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, StrictBool, StringConstraints, field_validator

from src.errors.base import ErrorAction
from src.models.contracts import (
    AccountView,
    Actor,
    BookingEntryAuthorization,
    CoachView,
    CourseKind,
    CourseView,
    DurationGymCardEntryAuthorization,
    DurationGymCardView,
    EntryView,
    GiftedGymCardOriginView,
    GymCardOriginView,
    GymCardStartPolicy,
    GymCardStatus,
    GymCardView,
    GymMembershipView,
    LessonPackageStatus,
    LessonPackageView,
    MemberStatus,
    MemberView,
    Page,
    PurchasedGymCardOriginView,
    Role,
    RoomView,
    SessionStatus,
    SessionView,
    VisitGymCardEntryAuthorization,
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


class PurchasedGymCardOriginResponse(ApiModel):
    """购买来源的健身卡；`kind` 是 HTTP 层补的判别键（View 联合没有它）。"""

    kind: Literal["purchase"]
    sale_order_id: BusinessId
    sale_item_id: BusinessId


class GiftedGymCardOriginResponse(ApiModel):
    """赠送来源的健身卡；赠卡编号、触发订单明细与命中的规则版本。"""

    kind: Literal["gift"]
    gift_grant_id: BusinessId
    trigger_sale_order_id: BusinessId
    trigger_sale_item_id: BusinessId
    gift_rule_id: BusinessId


GymCardOriginResponse = Annotated[
    PurchasedGymCardOriginResponse | GiftedGymCardOriginResponse, Field(discriminator="kind")
]


def _gym_card_origin_from_view(origin: GymCardOriginView) -> GymCardOriginResponse:
    """购买与赠送两个来源形按 View 类型分派，并补上判别键 `kind`。"""
    if isinstance(origin, GiftedGymCardOriginView):
        return GiftedGymCardOriginResponse(
            kind="gift",
            gift_grant_id=str(origin.gift_grant_id),
            trigger_sale_order_id=str(origin.trigger_sale_order_id),
            trigger_sale_item_id=str(origin.trigger_sale_item_id),
            gift_rule_id=str(origin.gift_rule_id),
        )
    return PurchasedGymCardOriginResponse(
        kind="purchase",
        sale_order_id=str(origin.sale_order_id),
        sale_item_id=str(origin.sale_item_id),
    )


class DurationGymCardResponse(ApiModel):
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
            origin=_gym_card_origin_from_view(view.origin),
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )


class VisitGymCardResponse(ApiModel):
    """次卡形：按剩余入场次数消费；来源只有购买（没有赠送次卡）。"""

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
            origin=_gym_card_origin_from_view(view.origin),
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )


GymCardResponse = Annotated[DurationGymCardResponse | VisitGymCardResponse, Field(discriminator="kind")]


def gym_card_from_view(view: GymCardView) -> GymCardResponse:
    """期限卡与次卡两个卡形按 View 类型分派到各自的响应模型。"""
    if isinstance(view, DurationGymCardView):
        return DurationGymCardResponse.from_view(view)
    return VisitGymCardResponse.from_view(view)


class GymCardPageResponse(PageResponse[GymCardResponse]):
    """健身卡分页；元素是带 `kind` 判别键的卡形联合。"""

    @classmethod
    def from_page(cls, page: Page[GymCardView]) -> GymCardPageResponse:
        return cls(
            items=[gym_card_from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


class LessonPackageResponse(ApiModel):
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


LessonPackagePageResponse = PageResponse[LessonPackageResponse]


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
