#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""会话令牌与密码哈希的占位实现。"""

import hashlib
import secrets

from fastapi import Response

from api.config import Settings


def generate_session_token() -> str:
    """生成随机会话令牌，写入 Cookie 前不落库。"""
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> bytes:
    """返回会话令牌的 SHA-256 摘要，与 user_sessions.token_hash 对应。"""
    return hashlib.sha256(token.encode("utf-8")).digest()


def hash_password(password: str) -> str:
    """生成密码哈希的占位实现。

    TODO: 替换为 Argon2id（argon2-cffi）。当前仅用 SHA-256 支撑契约骨架演示，
    不能用于生产环境。
    """
    return "sha256$" + hashlib.sha256(password.encode("utf-8")).hexdigest()


def verify_password(password: str, password_hash: str) -> bool:
    """校验密码是否与存储的哈希一致。"""
    return hash_password(password) == password_hash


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
