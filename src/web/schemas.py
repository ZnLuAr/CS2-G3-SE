"""HTTP 请求与响应类型。"""

from __future__ import annotations

import re
from dataclasses import fields
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

from src.errors.base import ErrorAction
from src.models.contracts import (
    Actor, CoachStatsView, MemberStatus, MemberView, MembershipStats, Page, Role,
    RevenueBreakdownView, RevenueView, SaleKind, SessionStatsView,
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


class ApiErrorResponse(ApiModel):
    """全部 HTTP 失败共用的安全字段和恢复动作。"""

    message: str
    action: ErrorAction
    error_type: str
    request_id: str | None = None
    record_id: BusinessId | None = None


# ================== 报表与导出 ==================


def _parse_report_date(value: str) -> date:
    """日期窗口参数：形状先由正则固定，再解析成日期；不存在的日历日期在这里失败。"""
    return date.fromisoformat(value)


ReportDate = Annotated[
    str,
    StringConstraints(strict=True, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    AfterValidator(_parse_report_date),
]


def _report_money(value: Decimal) -> str:
    """金额固定两位小数（合同 17.3），不经过浮点。"""
    return format(value, ".2f")


def _report_rate(value: Decimal | None) -> str | None:
    """到课率：比率字符串，固定 4 位小数，四舍五入到偶数；不能计算时为 None。"""
    return None if value is None else format(value.quantize(Decimal("0.0001")), "f")


class RevenueWindowResponse(ApiModel):
    start: datetime
    end: datetime


class RevenueBreakdownResponse(ApiModel):
    sale_kind: SaleKind
    payment_count: int
    total_amount: str


class RevenueResponse(ApiModel):
    """实收汇总：窗口回显（UTC）、总额与固定两类的分类小计。"""

    window: RevenueWindowResponse
    total_payment_count: int
    total_amount: str
    breakdowns: list[RevenueBreakdownResponse]

    @classmethod
    def from_view(cls, view: RevenueView) -> RevenueResponse:
        return cls(
            window=RevenueWindowResponse(start=to_utc(view.window.start), end=to_utc(view.window.end)),
            total_payment_count=view.total_payment_count,
            total_amount=_report_money(view.total_amount),
            breakdowns=[
                RevenueBreakdownResponse(sale_kind=item.sale_kind, payment_count=item.payment_count,
                                         total_amount=_report_money(item.total_amount))
                for item in view.breakdowns
            ],
        )


class MembershipStatsResponse(ApiModel):
    """`MembershipStats` 的 HTTP 表示；字段顺序与合同 13.8.1 一致。"""

    as_of: datetime
    business_date: date
    active_member_profiles: int
    archived_member_profiles: int
    valid_duration_gym_card_count: int
    usable_visit_gym_card_count: int
    members_with_gym_access: int
    future_duration_gym_cards: int
    expired_duration_gym_cards: int
    exhausted_visit_gym_cards: int
    void_gym_cards: int
    remaining_visit_entries: int
    active_lesson_package_count: int
    future_lesson_packages: int
    expired_lesson_packages: int
    void_lesson_packages: int
    exhausted_lesson_packages: int
    remaining_lessons: int
    available_lessons: int
    reserved_lessons: int

    @classmethod
    def from_view(cls, view: MembershipStats) -> MembershipStatsResponse:
        return cls(as_of=to_utc(view.as_of), business_date=view.business_date, **{
            field.name: getattr(view, field.name)
            for field in fields(MembershipStats)
            if field.name not in ("as_of", "business_date")
        })


class SessionStatsResponse(ApiModel):
    """单节私教课的预约与到课统计；`attendance_rate` 不能计算时为 None。"""

    session_id: BusinessId
    starts_at: datetime
    reserved_count: int
    checked_in_count: int
    completed_count: int
    no_show_count: int
    cancelled_count: int
    attendance_rate: str | None

    @classmethod
    def from_view(cls, view: SessionStatsView) -> SessionStatsResponse:
        return cls(
            session_id=str(view.session_id), starts_at=to_utc(view.starts_at),
            reserved_count=view.reserved_count, checked_in_count=view.checked_in_count,
            completed_count=view.completed_count, no_show_count=view.no_show_count,
            cancelled_count=view.cancelled_count, attendance_rate=_report_rate(view.attendance_rate),
        )

    @classmethod
    def from_page(cls, page: Page[SessionStatsView]) -> SessionStatsPageResponse:
        return SessionStatsPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total, page=page.page, page_size=page.page_size,
        )


class CoachStatsResponse(ApiModel):
    """单个教练在窗口内的完成课次与到课人次；包含零业绩教练。"""

    coach_id: BusinessId
    coach_name: str
    completed_sessions: int
    attended_members: int

    @classmethod
    def from_view(cls, view: CoachStatsView) -> CoachStatsResponse:
        return cls(
            coach_id=str(view.coach_id), coach_name=view.coach_name,
            completed_sessions=view.completed_sessions, attended_members=view.attended_members,
        )

    @classmethod
    def from_page(cls, page: Page[CoachStatsView]) -> CoachStatsPageResponse:
        return CoachStatsPageResponse(
            items=[cls.from_view(item) for item in page.items],
            total=page.total, page=page.page, page_size=page.page_size,
        )


SessionStatsPageResponse = PageResponse[SessionStatsResponse]
CoachStatsPageResponse = PageResponse[CoachStatsResponse]
