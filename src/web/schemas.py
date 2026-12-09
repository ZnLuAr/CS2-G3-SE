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
    BookingStatus,
    BookingView,
    CoachView,
    CourseKind,
    CourseView,
    MemberStatus,
    MemberView,
    Page,
    Role,
    RoomView,
    SessionStatus,
    SessionView,
    WaitlistStatus,
    WaitlistSummaryView,
    WaitlistView,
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


def _parse_session_timestamp(value: str) -> datetime:
    """把 ISO 8601 字符串解析成时间；带不带时区由 Logic 在进入事务前校验。"""
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("时间格式不正确") from exc


SessionTimestamp = Annotated[
    str,
    StringConstraints(strict=True, max_length=35),
    AfterValidator(_parse_session_timestamp),
]


class SessionCreateRequest(ApiModel):
    """排课请求；编号为业务编号字符串，起止时间是 ISO 8601 字符串，时长一致性由 Service 校验。"""

    course_id: BusinessId
    coach_id: BusinessId
    room_id: BusinessId
    starts_at: SessionTimestamp
    ends_at: SessionTimestamp
    request_id: str


class SessionCancelRequest(ApiModel):
    """取消课次请求；`requestId` 转为 Python `request_id`（合同 17.5）。"""

    request_id: str


class BookingCreateRequest(ApiModel):
    """创建预约或代预约请求；三个编号都必填，`requestId` 转为 Python `request_id`。"""

    member_id: BusinessId
    session_id: BusinessId
    lesson_package_id: BusinessId
    request_id: str


class BookingCancelRequest(ApiModel):
    """取消预约请求；`requestId` 转为 Python `request_id`（合同 17.5）。"""

    request_id: str


class BookingResponse(ApiModel):
    """BookingView 的 HTTP 表示；内嵌课次沿用课表路由的脱敏形态（教练不带联系方式）。"""

    id: BusinessId
    member_id: BusinessId
    member_name: str
    lesson_package_id: BusinessId
    session: CourseSessionResponse
    status: BookingStatus
    booked_at: datetime
    checked_in_at: datetime | None
    closed_at: datetime | None

    @classmethod
    def from_view(cls, view: BookingView) -> BookingResponse:
        return cls(
            id=str(view.id),
            member_id=str(view.member_id),
            member_name=view.member_name,
            lesson_package_id=str(view.lesson_package_id),
            session=CourseSessionResponse.from_view(view.session),
            status=view.status,
            booked_at=to_utc(view.booked_at),
            checked_in_at=None if view.checked_in_at is None else to_utc(view.checked_in_at),
            closed_at=None if view.closed_at is None else to_utc(view.closed_at),
        )

    @classmethod
    def from_page(cls, page: Page[BookingView]) -> BookingPageResponse:
        return BookingPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


BookingPageResponse = PageResponse[BookingResponse]


class WaitlistJoinRequest(ApiModel):
    """加入候补或代候补请求；三个编号都必填，`requestId` 转为 Python `request_id`。"""

    member_id: BusinessId
    session_id: BusinessId
    lesson_package_id: BusinessId
    request_id: str


class WaitlistLeaveRequest(ApiModel):
    """退出候补没有请求体；任何字段都不接受，空对象也不需要发送。"""


class WaitlistResponse(ApiModel):
    """WaitlistView 的 HTTP 表示；关联预约、关闭时刻与队列位置可空，输出 null。"""

    id: BusinessId
    member_id: BusinessId
    session_id: BusinessId
    lesson_package_id: BusinessId
    status: WaitlistStatus
    booking_id: BusinessId | None
    joined_at: datetime
    closed_at: datetime | None
    queue_position: int | None

    @classmethod
    def from_view(cls, view: WaitlistView) -> WaitlistResponse:
        return cls(
            id=str(view.id),
            member_id=str(view.member_id),
            session_id=str(view.session_id),
            lesson_package_id=str(view.lesson_package_id),
            status=view.status,
            booking_id=None if view.booking_id is None else str(view.booking_id),
            joined_at=to_utc(view.joined_at),
            closed_at=None if view.closed_at is None else to_utc(view.closed_at),
            queue_position=view.queue_position,
        )

    @classmethod
    def from_page(cls, page: Page[WaitlistView]) -> WaitlistPageResponse:
        return WaitlistPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


WaitlistPageResponse = PageResponse[WaitlistResponse]


class WaitlistSummaryResponse(ApiModel):
    """WaitlistSummaryView 的 HTTP 表示：只含课次编号与当前等待人数。"""

    session_id: BusinessId
    waiting_count: int

    @classmethod
    def from_view(cls, view: WaitlistSummaryView) -> WaitlistSummaryResponse:
        return cls(session_id=str(view.session_id), waiting_count=view.waiting_count)
