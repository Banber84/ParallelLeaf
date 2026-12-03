#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""FastAPI 依赖：仓库注入与会话解析。"""

from fastapi import Depends, Request

from api.config import get_settings
from api.errors import ApiError, ErrorCode
from api.repositories.interfaces import Repositories, UserRecord
from api.repositories.memory import build_memory_repositories
from api.security import hash_session_token

_repositories = build_memory_repositories()


def get_repositories() -> Repositories:
    """返回进程内复用的仓库集合，后续替换为 MySQL 实现时改这里。"""
    return _repositories


def get_current_user(
    request: Request,
    repos: Repositories = Depends(get_repositories),
) -> UserRecord:
    """解析会话 Cookie 并返回当前用户，无效会话返回 401。"""
    settings = get_settings()
    token = request.cookies.get(settings.cookie_name)
    if token is None:
        raise ApiError(401, ErrorCode.AUTH_REQUIRED, "请先登录。")
    user_id = repos.sessions.find_user_id(hash_session_token(token))
    if user_id is None:
        raise ApiError(401, ErrorCode.AUTH_REQUIRED, "请先登录。")
    user = repos.users.get_by_id(user_id)
    if user is None:
        raise ApiError(401, ErrorCode.AUTH_REQUIRED, "请先登录。")
    return user
