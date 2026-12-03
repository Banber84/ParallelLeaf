#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""FastAPI 应用工厂与入口。"""

from fastapi import FastAPI

from api.config import get_settings
from api.errors import register_error_handlers
from api.routers import auth, jobs, uploads


def create_app() -> FastAPI:
    """创建并配置 FastAPI 应用实例。"""
    settings = get_settings()
    app = FastAPI(title=settings.app_name)
    register_error_handlers(app)
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(uploads.router, prefix="/api/v1")
    app.include_router(jobs.router, prefix="/api/v1")
    return app


app = create_app()
