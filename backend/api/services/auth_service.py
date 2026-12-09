#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""注册、登录与退出的业务逻辑。"""

import logging
import shutil
from pathlib import Path
from uuid import UUID
from datetime import datetime, timedelta, timezone

from fastapi import Response

from api.config import Settings
from api.errors import ApiError, ErrorCode
from api.repositories.interfaces import Repositories
from api.recovery import encode_answers
from api.schemas.auth import LoginRequest, RegisterRequest, ResetPasswordRequest, UserResponse
from api.security import (
    clear_session_cookie,
    generate_session_token,
    hash_password,
    hash_session_token,
    set_session_cookie,
    verify_password,
)
from api.validation import validate_password, validate_username


def register(payload: RegisterRequest, repos: Repositories) -> UserResponse:
    """注册账号并返回用户信息，规则校验在写入前执行。"""
    validate_username(payload.username)
    validate_password(payload.password)
    user = repos.users.create(payload.username, hash_password(payload.password),
                              hash_password(encode_answers(payload.answers)))
    return UserResponse(user_id=str(user.id), username=user.username, nickname=user.nickname, bio=user.bio)


def login(
    payload: LoginRequest,
    repos: Repositories,
    response: Response,
    settings: Settings,
) -> UserResponse:
    """校验凭据并创建会话，成功后在响应中设置会话 Cookie。"""
    user = repos.users.get_by_username(payload.username)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise ApiError(401, ErrorCode.INVALID_CREDENTIALS, "用户名或密码错误。")
    token = generate_session_token()
    expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=settings.cookie_max_age_seconds
    )
    if not repos.sessions.create(hash_session_token(token), user.id, expires_at, user.password_hash):
        raise ApiError(401, ErrorCode.INVALID_CREDENTIALS, "用户名或密码错误。")
    set_session_cookie(response, token, settings)
    return UserResponse(user_id=str(user.id), username=user.username, nickname=user.nickname, bio=user.bio)


def reset_password(payload: ResetPasswordRequest, repos: Repositories, expected_user_id: int | None = None) -> None:
    """核对答题结果，成功时重设密码并撤销账号的已有会话。"""
    validate_password(payload.new_password)
    if not repos.users.reset_password(payload.username, encode_answers(payload.answers), payload.new_password, expected_user_id):
        raise ApiError(400, ErrorCode.RECOVERY_FAILED, "无法重置密码。请核对用户名和三个答案，或稍后再试。")


def logout(
    token: str | None,
    repos: Repositories,
    response: Response,
    settings: Settings,
) -> None:
    """撤销当前会话并清除 Cookie，未携带 Cookie 时保持幂等。"""
    if token is not None:
        repos.sessions.revoke(hash_session_token(token))
    clear_session_cookie(response, settings)


def delete_account(user_id: int, password: str, repos: Repositories, settings: Settings) -> None:
    """账号事务提交后移除已登记的原书和成品，磁盘清理失败时留给孤立文件巡检。"""
    files = repos.users.delete_account(user_id, password)
    root = settings.storage_root.resolve()
    logger = logging.getLogger(__name__)
    upload_dir = root / "uploads" / str(user_id)
    for key in files.upload_keys:
        path = root / key
        try:
            if Path(key).is_absolute() or path.parent.resolve() != upload_dir:
                raise ValueError("原书位于账号目录之外")
            path.unlink(missing_ok=True)
        except (ValueError, OSError):
            logger.exception("注销后未能清理原书 %s", key)
    for job_id in files.job_ids:
        try:
            path = root / "artifacts" / str(UUID(job_id))
            if path.parent.resolve() != root / "artifacts":
                raise ValueError("成品目录超出存储范围")
            shutil.rmtree(path)
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            logger.exception("注销后未能清理任务成品 %s", job_id)
