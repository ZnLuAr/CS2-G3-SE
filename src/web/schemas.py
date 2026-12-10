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
    CoachView,
    CourseKind,
    CourseTagRemovalView,
    CourseTagView,
    CourseView,
    EquipmentStatus,
    EquipmentView,
    MaintenanceView,
    DurationGymCardProductView,
    GymCardProductView,
    LessonPackageProductView,
    MemberStatus,
    MemberView,
    NotificationKind,
    NotificationReadResultView,
    NotificationView,
    Page,
    Role,
    RoomView,
    SessionStatus,
    SessionView,
    VisitGymCardProductView,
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
ProductStartPolicy = Literal["immediate", "append"]


class GymCardProductRequest(ApiModel):
    """健身房卡产品的条款请求（创建与编辑共用）。按 kind 决定哪一组条款必填，组合约束在路由里判断。"""

    kind: Literal["duration", "visit"]
    name: str = Field(min_length=1, max_length=100)
    price: ProductPrice
    valid_days: ProductCount | None = None
    start_policy: ProductStartPolicy | None = None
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
    start_policy: ProductStartPolicy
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
