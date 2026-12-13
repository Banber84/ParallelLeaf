#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""FastAPI 应用工厂与入口。"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from api.config import get_settings
from api.errors import ErrorCode, error_body, register_error_handlers
from api.fixture_mail import FixtureMailbox
from api.routers import auth, email, jobs, monitor, uploads
from api.smtp_mail import SMTPMailer


def create_app() -> FastAPI:
    """创建并配置 FastAPI 应用实例。"""
    settings = get_settings()
    app = FastAPI(title=settings.app_name)
    app.state.mailer = None
    if settings.mail_mode == "fixture":
        app.state.mailer = FixtureMailbox()
    elif settings.mail_mode == "smtp":
        app.state.mailer = SMTPMailer(settings)

    @app.middleware("http")
    async def check_origin(request: Request, call_next):
        """在读取请求体前校验浏览器写请求的来源。"""
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origins = request.headers.getlist("origin")
            expected = (
                settings.allowed_origin
                or f"{request.url.scheme}://{request.url.netloc}"
            )
            browser_request = bool(origins) or "sec-fetch-site" in request.headers
            if browser_request and origins != [expected]:
                return JSONResponse(
                    error_body(ErrorCode.ORIGIN_NOT_ALLOWED, "请求来源与站点不一致。"),
                    status_code=403,
                )
        return await call_next(request)

    register_error_handlers(app)
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(email.router, prefix="/api/v1")
    app.include_router(uploads.router, prefix="/api/v1")
    app.include_router(jobs.router, prefix="/api/v1")
    app.include_router(monitor.router, prefix="/api/v1")
    return app


app = create_app()
