#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""认证接口的请求与响应模型。"""

from pydantic import BaseModel


class RegisterRequest(BaseModel):
    """注册请求，用户名与密码规则由服务层校验。"""

    username: str
    password: str


class LoginRequest(BaseModel):
    """登录请求。"""

    username: str
    password: str


class UserResponse(BaseModel):
    """当前用户或登录成功响应，账号 ID 用十进制字符串表示。"""

    user_id: str
    username: str
