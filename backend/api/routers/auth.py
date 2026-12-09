#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""认证接口路由。"""

from fastapi import APIRouter, Depends, Request, Response

from api.config import get_settings
from api.deps import get_current_user, get_repositories
from api.repositories.interfaces import Repositories, UserRecord
from api.schemas.auth import LoginRequest, RegisterRequest, ResetPasswordRequest, UserResponse
from api.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=201, response_model=UserResponse)
def register(
    payload: RegisterRequest,
    repos: Repositories = Depends(get_repositories),
) -> UserResponse:
    """注册账号。"""
    return auth_service.register(payload, repos)


@router.post("/reset-password", status_code=204)
def reset_password(
    payload: ResetPasswordRequest, repos: Repositories = Depends(get_repositories),
) -> Response:
    """按用户名和三个答案重设密码。"""
    auth_service.reset_password(payload, repos)
    return Response(status_code=204)


@router.post("/login", response_model=UserResponse)
def login(
    payload: LoginRequest,
    response: Response,
    repos: Repositories = Depends(get_repositories),
) -> UserResponse:
    """登录并设置会话 Cookie。"""
    return auth_service.login(payload, repos, response, get_settings())


@router.get("/me", response_model=UserResponse)
def me(user: UserRecord = Depends(get_current_user)) -> UserResponse:
    """返回当前登录用户信息，用于页面恢复登录状态。"""
    return UserResponse(user_id=str(user.id), username=user.username)


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    repos: Repositories = Depends(get_repositories),
) -> Response:
    """撤销当前会话并清除 Cookie。"""
    settings = get_settings()
    token = request.cookies.get(settings.cookie_name)
    response = Response(status_code=204)
    auth_service.logout(token, repos, response, settings)
    return response
