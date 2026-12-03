#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""会话令牌与密码哈希。"""

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Response

from api.config import Settings

_PASSWORD_HASHER = PasswordHasher()


def generate_session_token() -> str:
    """生成随机会话令牌，写入 Cookie 前不落库。"""
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> bytes:
    """返回会话令牌的 SHA-256 摘要，与 user_sessions.token_hash 对应。"""
    return hashlib.sha256(token.encode("utf-8")).digest()


def hash_password(password: str) -> str:
    """使用独立随机盐生成 Argon2id 密码哈希。"""
    return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """验证用户输入的原始密码。"""
    try:
        return _PASSWORD_HASHER.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    """按架构约定设置会话 Cookie。"""
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        max_age=settings.cookie_max_age_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        domain=settings.cookie_domain,
        path=settings.cookie_path,
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    """清除会话 Cookie。"""
    response.delete_cookie(
        key=settings.cookie_name,
        domain=settings.cookie_domain,
        path=settings.cookie_path,
    )
