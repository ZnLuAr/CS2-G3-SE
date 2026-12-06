"""HTTP 请求与响应类型。"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

from src.errors.base import ErrorAction
from src.models.contracts import (
    Actor,
    MeasurementComparison,
    MeasurementView,
    MemberStatus,
    MemberView,
    Page,
    Role,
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
