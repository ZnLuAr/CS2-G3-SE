"""项目异常和请求校验错误的 HTTP 映射。"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from src.errors.base import ErrorAction, GymError
from src.errors.business import (
    AuthenticationError,
    BookingEntryNotEligible,
    CapacityExceeded,
    CardNotEligible,
    ConflictError,
    InsufficientCredits,
    InvalidInputError,
    InvalidState,
    LessonPackageNotEligible,
    NotFoundError,
    PermissionDenied,
    ResourceError,
    ScheduleConflict,
)
from src.errors.storage import OutcomeUnknownError, StorageError
from src.web.schemas import ApiErrorResponse

# 合同 17.5 的示例消息：提交结果未知的响应固定输出这一句，异常自带的消息只进服务端日志。
_OUTCOME_UNKNOWN_MESSAGE = "请求结果尚未确认，请查询原请求"


def register_error_handlers(application: FastAPI) -> None:
    application.add_exception_handler(GymError, gym_error_handler)
    application.add_exception_handler(RequestValidationError, validation_error_handler)
    application.add_exception_handler(HTTPException, http_error_handler)
    application.add_exception_handler(Exception, unexpected_error_handler)


async def gym_error_handler(_: Request, error: GymError) -> JSONResponse:
    """把项目异常映射成合同 17.5 的状态码、动作与消息。

    提交结果未知（OutcomeUnknownError）固定输出合同示例中的消息，异常自带的消息只写入服务端
    日志；其余状态码不低于 500 的响应统一输出服务不可用的固定消息，状态码低于 500 时输出
    异常自带的消息。
    """
    if isinstance(error, OutcomeUnknownError):
        status, action = 503, "verify"
    elif isinstance(error, AuthenticationError):
        status, action = 401, "login"
    elif isinstance(error, PermissionDenied):
        status, action = 403, "continue"
    elif isinstance(error, NotFoundError):
        status, action = 404, "continue"
    elif isinstance(error, InvalidInputError):
        status, action = 422, "continue"
    elif isinstance(error, StorageError | ResourceError):
        status, action = 503, "exit"
    elif isinstance(
        error,
        (BookingEntryNotEligible, ConflictError, InvalidState, CapacityExceeded,
         CardNotEligible, InsufficientCredits, ScheduleConflict, LessonPackageNotEligible)
    ):
        status, action = 409, "continue"
    else:
        status, action = 500, "exit"
    if isinstance(error, OutcomeUnknownError):
        # 结果未知的细节只进服务端日志，响应按合同输出固定消息，帮助客户端凭编号核实原请求。
        # 编号与原因写进消息本身：这个日志器没有配置处理器，默认的兜底输出只输出消息，不输出 extra。
        logging.getLogger("src.web.errors").error(
            "提交结果未知 request_id=%s record_id=%s detail=%s",
            error.request_id,
            error.record_id,
            error.message,
        )
        message = _OUTCOME_UNKNOWN_MESSAGE
    elif status < 500:
        message = error.message
    else:
        message = "服务暂时不可用，请联系维护人员检查。"
    return JSONResponse(
        status_code=status,
        content=_error_payload(
            message=message,
            action=action,
            error_type=type(error).__name__,
            request_id=error.request_id if isinstance(error, OutcomeUnknownError) else None,
            record_id=error.record_id if isinstance(error, OutcomeUnknownError) else None,
        ),
    )


async def validation_error_handler(_: Request, error: RequestValidationError) -> JSONResponse:
    fields = []
    for detail in error.errors():
        path = [str(part) for part in detail.get("loc", ()) if part not in {"body", "query", "path"}]
        fields.append(".".join(path))
    return JSONResponse(
        status_code=422,
        content={
            **_error_payload(
                message="请求字段格式不正确",
                action="continue",
                error_type="RequestValidationError",
            ),
            "fields": fields,
        },
    )


async def http_error_handler(_: Request, error: HTTPException) -> JSONResponse:
    """把路由缺失和方法不匹配等 HTTP 错误转为统一响应。"""
    message = {
        404: "请求地址不存在",
        405: "请求方法不支持",
    }.get(error.status_code, "请求无法完成")
    return JSONResponse(
        status_code=error.status_code,
        content=_error_payload(
            message=message,
            action="exit" if error.status_code >= 500 else "login" if error.status_code == 401 else "continue",
            error_type="HTTPException",
        ),
        headers=error.headers,
    )


async def unexpected_error_handler(_: Request, error: Exception) -> JSONResponse:
    logging.getLogger("src.web.errors").error(
        "Web API 请求失败",
        extra={"error_type": type(error).__name__},
    )
    return JSONResponse(
        status_code=500,
        content=_error_payload(
            message="服务暂时不可用，请联系维护人员检查。",
            action="exit",
            error_type=type(error).__name__,
        ),
    )


def _error_payload(
    *,
    message: str,
    action: ErrorAction,
    error_type: str,
    request_id: str | None = None,
    record_id: int | None = None,
) -> dict[str, object]:
    return ApiErrorResponse(
        message=message,
        action=action,
        error_type=error_type,
        request_id=request_id,
        record_id=str(record_id) if record_id is not None else None,
    ).model_dump(by_alias=True)
