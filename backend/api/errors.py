#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""统一错误响应与业务异常。"""

from enum import StrEnum

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ErrorCode(StrEnum):
    """接口错误码，取值与架构详细设计的错误约定保持一致。"""

    RECOVERY_FAILED = "RECOVERY_FAILED"
    MAIL_DISABLED = "MAIL_DISABLED"
    MAIL_DELIVERY_FAILED = "MAIL_DELIVERY_FAILED"
    EMAIL_VERIFICATION_FAILED = "EMAIL_VERIFICATION_FAILED"
    EMAIL_BINDING_CONFLICT = "EMAIL_BINDING_CONFLICT"
    EMAIL_RATE_LIMITED = "EMAIL_RATE_LIMITED"
    INVALID_CURRENT_PASSWORD = "INVALID_CURRENT_PASSWORD"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    ORIGIN_NOT_ALLOWED = "ORIGIN_NOT_ALLOWED"
    JOB_NOT_FOUND = "JOB_NOT_FOUND"
    UPLOAD_NOT_FOUND = "UPLOAD_NOT_FOUND"
    CHAPTER_NOT_FOUND = "CHAPTER_NOT_FOUND"
    READING_POSITION_INVALID = "READING_POSITION_INVALID"
    READING_PROGRESS_CONFLICT = "READING_PROGRESS_CONFLICT"
    MONITOR_DISABLED = "MONITOR_DISABLED"
    MONITOR_UNAUTHORIZED = "MONITOR_UNAUTHORIZED"
    USERNAME_TAKEN = "USERNAME_TAKEN"
    INVALID_USERNAME = "INVALID_USERNAME"
    INVALID_PASSWORD = "INVALID_PASSWORD"
    JOB_NOT_READY = "JOB_NOT_READY"
    JOB_NOT_RETRYABLE = "JOB_NOT_RETRYABLE"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    UNSUPPORTED_FILE_FORMAT = "UNSUPPORTED_FILE_FORMAT"
    TXT_INVALID_ENCODING = "TXT_INVALID_ENCODING"
    EMPTY_BOOK = "EMPTY_BOOK"
    PDF_NO_TEXT_LAYER = "PDF_NO_TEXT_LAYER"
    PDF_PASSWORD_REQUIRED = "PDF_PASSWORD_REQUIRED"
    INVALID_SOURCE_FILE = "INVALID_SOURCE_FILE"
    FILE_CHECK_TIMEOUT = "FILE_CHECK_TIMEOUT"
    INVALID_REQUEST = "INVALID_REQUEST"
    UNSUPPORTED_LANGUAGE_PAIR = "UNSUPPORTED_LANGUAGE_PAIR"
    ARTIFACT_UNAVAILABLE = "ARTIFACT_UNAVAILABLE"
    TRANSLATION_TIMEOUT = "TRANSLATION_TIMEOUT"
    TRANSLATION_AUTH_FAILED = "TRANSLATION_AUTH_FAILED"
    TRANSLATION_QUOTA_EXCEEDED = "TRANSLATION_QUOTA_EXCEEDED"
    FIXTURE_TRANSLATION_MISSING = "FIXTURE_TRANSLATION_MISSING"
    TRANSLATION_RATE_LIMITED = "TRANSLATION_RATE_LIMITED"
    TRANSLATION_UNAVAILABLE = "TRANSLATION_UNAVAILABLE"
    EXPORT_FAILED = "EXPORT_FAILED"
    WORKER_INTERRUPTED = "WORKER_INTERRUPTED"


class MailDeliveryError(Exception):
    """仅携带可安全记录的发信失败原因。"""


class ApiError(Exception):
    """携带稳定错误码与 HTTP 状态码的业务异常。

    Args:
        status_code: 对应的 HTTP 状态码。
        code: 稳定错误码，供前端识别处理。
        message: 面向用户的中文说明。
    """

    def __init__(self, status_code: int, code: ErrorCode | str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = str(code)
        self.message = message


def error_body(code: ErrorCode | str, message: str) -> dict[str, dict[str, str]]:
    """构造统一的错误响应体。"""
    return {"error": {"code": str(code), "message": message}}


def register_error_handlers(app: FastAPI) -> None:
    """注册统一异常处理器，保证业务错误与校验错误响应格式一致。"""

    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(exc.code, exc.message),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # 字段级规则（用户名、密码、语言方向）由服务层用具体错误码返回，
        # 其余由 Pydantic 拦截的请求问题统一归为 INVALID_REQUEST。
        return JSONResponse(
            status_code=422,
            content=error_body(ErrorCode.INVALID_REQUEST, "请求字段不符合要求。"),
        )
