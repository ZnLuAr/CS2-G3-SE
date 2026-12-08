"""HTTP 请求与响应类型。"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

from src.errors.base import ErrorAction
from src.models.contracts import (
    Actor,
    CoachView,
    CourseKind,
    CourseTagRemovalView,
    CourseTagView,
    CourseView,
    EquipmentStatus,
    EquipmentView,
    MaintenanceView,
    MeasurementComparison,
    MeasurementView,
    MemberStatus,
    MemberView,
    Page,
    Role,
    RoomView,
    SessionStatus,
    SessionView,
)


def _format_decimal(value: Decimal) -> str:
    """业务 Decimal 统一输出两位小数字符串（合同 17.3）。"""
    return format(value.quantize(Decimal("0.01")), "f")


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


MeasurementDecimal = Annotated[str, StringConstraints(strict=True, pattern=r"^(0|[1-9]\d{0,4})\.\d{2}$")]


class MeasurementRecordRequest(ApiModel):
    """录入体测请求；数值为两位小数字符串，体脂未测发 null。

    时刻必须带时区：无时区时在路由函数里显式抛 InvalidInputError，
    范围校验（身高 100.00～250.00 等）由 Service 完成，路由只做类型与格式。
    """

    member_id: BusinessId
    measured_at: datetime
    height_cm: MeasurementDecimal
    weight_kg: MeasurementDecimal
    body_fat_pct: MeasurementDecimal | None


class MeasurementResponse(ApiModel):
    """`MeasurementView` 的 HTTP 表示；数值为两位小数字符串，隐私值不进错误与日志。"""

    id: BusinessId
    member_id: BusinessId
    coach_id: BusinessId
    measured_at: datetime
    created_at: datetime
    height_cm: str
    weight_kg: str
    body_fat_pct: str | None

    @classmethod
    def from_view(cls, view: MeasurementView) -> MeasurementResponse:
        return cls(
            id=str(view.id),
            member_id=str(view.member_id),
            coach_id=str(view.coach_id),
            measured_at=to_utc(view.measured_at),
            created_at=to_utc(view.created_at),
            height_cm=_format_decimal(view.height_cm),
            weight_kg=_format_decimal(view.weight_kg),
            body_fat_pct=None if view.body_fat_pct is None else _format_decimal(view.body_fat_pct),
        )

    @classmethod
    def from_page(cls, page: Page[MeasurementView]) -> MeasurementPageResponse:
        return MeasurementPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


MeasurementPageResponse = PageResponse[MeasurementResponse]


class MeasurementComparisonResponse(ApiModel):
    """`MeasurementComparison` 的 HTTP 表示；差值可负，体脂任一未测为 null。"""

    before: MeasurementResponse
    after: MeasurementResponse
    height_delta_cm: str
    weight_delta_kg: str
    body_fat_delta_pct: str | None

    @classmethod
    def from_comparison(cls, comparison: MeasurementComparison) -> MeasurementComparisonResponse:
        return cls(
            before=MeasurementResponse.from_view(comparison.before),
            after=MeasurementResponse.from_view(comparison.after),
            height_delta_cm=_format_decimal(comparison.height_delta_cm),
            weight_delta_kg=_format_decimal(comparison.weight_delta_kg),
            body_fat_delta_pct=(
                None if comparison.body_fat_delta_pct is None else _format_decimal(comparison.body_fat_delta_pct)
            ),
        )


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


class ApiErrorResponse(ApiModel):
    """全部 HTTP 失败共用的安全字段和恢复动作。"""

    message: str
    action: ErrorAction
    error_type: str
    request_id: str | None = None
    record_id: BusinessId | None = None


class CourseInputRequest(ApiModel):
    """创建与编辑课程模板的请求；类型当前只有私教，默认时长是 1～150 的整数分钟。"""

    name: str
    description: str | None
    kind: CourseKind
    duration_minutes: int = Field(ge=1, le=150, strict=True)


class CourseActiveRequest(ApiModel):
    """归档或恢复课程模板的请求。"""

    is_active: bool


class CourseResponse(ApiModel):
    """`CourseView` 的公共字段。"""

    id: BusinessId
    name: str
    description: str | None
    kind: CourseKind
    duration_minutes: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: CourseView) -> CourseResponse:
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

    @classmethod
    def from_page(cls, page: Page[CourseView]) -> CoursePageResponse:
        return CoursePageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


CoursePageResponse = PageResponse[CourseResponse]


class RoomInputRequest(ApiModel):
    """场地建档与编辑共用的请求体：完整提交名称与位置，位置可空。"""

    name: str
    location: str | None


class RoomActiveRequest(ApiModel):
    """停用与恢复共用的请求体：目标状态。"""

    is_active: bool


class RoomResponse(ApiModel):
    """`RoomView` 的公共字段；编号输出为十进制字符串，时间输出为 UTC。"""

    id: BusinessId
    name: str
    location: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, view: RoomView) -> RoomResponse:
        return cls(
            id=str(view.id),
            name=view.name,
            location=view.location,
            is_active=view.is_active,
            created_at=to_utc(view.created_at),
            updated_at=to_utc(view.updated_at),
        )

    @classmethod
    def from_page(cls, page: Page[RoomView]) -> RoomPageResponse:
        return RoomPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
        )


RoomPageResponse = PageResponse[RoomResponse]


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
    """器械报修请求。"""

    description: str = Field(min_length=1, max_length=1000)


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
