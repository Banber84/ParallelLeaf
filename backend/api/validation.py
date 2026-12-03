#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""注册字段规则，供服务端在写入前执行与前端一致的校验。"""

import re

from api.errors import ApiError, ErrorCode

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{1,64}$")


def validate_username(username: str) -> None:
    """校验用户名，不符合规则时抛出 INVALID_USERNAME。"""
    if not USERNAME_PATTERN.fullmatch(username):
        raise ApiError(
            422,
            ErrorCode.INVALID_USERNAME,
            "用户名只能使用英文字母、数字和下划线，长度为 1–64 个字符。",
        )


def validate_password(password: str) -> None:
    """校验密码须含大写、小写和数字，不符合时抛出 INVALID_PASSWORD。"""
    has_upper = any("A" <= char <= "Z" for char in password)
    has_lower = any("a" <= char <= "z" for char in password)
    has_digit = any("0" <= char <= "9" for char in password)
    if not (has_upper and has_lower and has_digit):
        raise ApiError(
            422,
            ErrorCode.INVALID_PASSWORD,
            "密码需同时包含大写字母、小写字母和数字。",
        )
