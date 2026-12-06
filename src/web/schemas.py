"""HTTP 请求与响应类型。"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

from src.errors.base import ErrorAction
from src.models.contracts import (
    Actor,
    AttendanceChange,
    LogEntry,
    LogFrame,
    LogSnapshot,
    MemberStatus,
    MemberView,
    Page,
    Role,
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


class LogSnapshotResponse(ApiModel):
    """日志快照信息；`snapshotId` 是前端原样放回路径的句柄。"""

    snapshot_id: str
    captured_at: datetime
    total_count: int = Field(ge=0)
    skipped_lines: int = Field(ge=0)
    operations: list[str]

    @classmethod
    def from_snapshot(cls, snapshot: LogSnapshot, snapshot_id: str) -> LogSnapshotResponse:
        return cls(
            snapshot_id=snapshot_id,
            captured_at=to_utc(snapshot.captured_at),
            total_count=len(snapshot.entries),
            skipped_lines=snapshot.skipped_lines,
            operations=sorted({entry.operation for entry in snapshot.entries}),
        )


class LogFrameResponse(ApiModel):
    """日志堆栈帧的 HTTP 表示。"""

    filename: str
    line_number: int = Field(ge=1)
    function_name: str


class AttendanceChangeResponse(ApiModel):
    """签到状态更正的 HTTP 表示；时刻均为 UTC。"""

    before: Literal["reserved", "checked_in"]
    after: Literal["reserved", "checked_in"]
    before_checked_in_at: datetime | None
    after_checked_in_at: datetime | None
    corrected_at: datetime | None

    @classmethod
    def from_change(cls, change: AttendanceChange) -> AttendanceChangeResponse:
        return cls(
            before=change.before,
            after=change.after,
            before_checked_in_at=None if change.before_checked_in_at is None else to_utc(change.before_checked_in_at),
            after_checked_in_at=None if change.after_checked_in_at is None else to_utc(change.after_checked_in_at),
            corrected_at=None if change.corrected_at is None else to_utc(change.corrected_at),
        )


class LogEntryResponse(ApiModel):
    """`LogEntry` 的 HTTP 表示；可空字段输出 `null`，堆栈帧输出数组。"""

    timestamp: datetime
    level: str
    operation: str
    outcome: str
    actor_id: BusinessId | None
    request_id: str | None
    result_id: BusinessId | None
    error_type: str | None
    error_message: str | None
    attendance_change: AttendanceChangeResponse | None
    frames: list[LogFrameResponse]
    truncated: bool

    @classmethod
    def from_entry(cls, entry: LogEntry) -> LogEntryResponse:
        return cls(
            timestamp=to_utc(entry.timestamp),
            level=entry.level,
            operation=entry.operation,
            outcome=entry.outcome,
            actor_id=None if entry.actor_id is None else str(entry.actor_id),
            request_id=entry.request_id,
            result_id=None if entry.result_id is None else str(entry.result_id),
            error_type=entry.error_type,
            error_message=entry.error_message,
            attendance_change=None if entry.attendance_change is None else AttendanceChangeResponse.from_change(entry.attendance_change),
            frames=[
                LogFrameResponse(
                    filename=frame.filename,
                    line_number=frame.line_number,
                    function_name=frame.function_name,
                )
                for frame in entry.frames
            ],
            truncated=entry.truncated,
        )


LogEntryPageResponse = PageResponse[LogEntryResponse]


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
