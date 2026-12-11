#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""认证接口的请求与响应模型。"""

from typing import Annotated

from pydantic import BaseModel, StringConstraints

Answer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class RecoveryCredentials(BaseModel):
    """按固定题序接收三个非空答案。"""

    username: str
    answers: tuple[Answer, Answer, Answer]


class ResetPasswordRequest(RecoveryCredentials):
    """答案验证和新密码写入在同一次请求中完成。"""

    new_password: str


class RegisterRequest(RecoveryCredentials):
    """注册请求，用户名与密码规则由服务层校验。"""

    password: str


class LoginRequest(BaseModel):
    """登录请求。"""

    username: str
    password: str


class ProfileRequest(BaseModel):
    """个人资料允许留空，保存前去除首尾空白。"""

    nickname: Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)]
    bio: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class ChangePasswordRequest(BaseModel):
    """当前账号使用注册时的三个答案更改密码。"""

    answers: tuple[Answer, Answer, Answer]
    new_password: str


class DeleteAccountRequest(BaseModel):
    """注销前再次验证当前密码。"""

    password: str


class UserResponse(BaseModel):
    """当前用户或登录成功响应，账号 ID 用十进制字符串表示。"""

    user_id: str
    username: str
    nickname: str = ""
    bio: str = ""
