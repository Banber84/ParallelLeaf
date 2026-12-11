#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""认证接口路由。"""

from fastapi import APIRouter, Depends, Request, Response

from api.config import get_settings
from api.deps import get_current_user, get_repositories
from api.repositories.interfaces import Repositories, UserRecord
from api.schemas.auth import (
    ChangePasswordRequest, DeleteAccountRequest, LoginRequest, ProfileRequest,
    RegisterRequest, ResetPasswordRequest, UserResponse,
)
from api.security import clear_session_cookie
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
    return UserResponse(user_id=str(user.id), username=user.username, nickname=user.nickname, bio=user.bio)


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


@router.put("/me/profile", response_model=UserResponse)
def update_profile(
    payload: ProfileRequest, user: UserRecord = Depends(get_current_user),
    repos: Repositories = Depends(get_repositories),
) -> UserResponse:
    """保存当前账号的昵称与简介。"""
    repos.users.update_profile(user.id, payload.nickname, payload.bio)
    return UserResponse(user_id=str(user.id), username=user.username, nickname=payload.nickname, bio=payload.bio)


@router.post("/me/password", status_code=204)
def change_password(
    payload: ChangePasswordRequest, user: UserRecord = Depends(get_current_user),
    repos: Repositories = Depends(get_repositories),
) -> Response:
    """按当前会话确定账号，验证安全问题后更新密码。"""
    credentials = ResetPasswordRequest(username=user.username, **payload.model_dump())
    auth_service.reset_password(credentials, repos, expected_user_id=user.id)
    response = Response(status_code=204)
    clear_session_cookie(response, get_settings())
    return response


@router.delete("/me", status_code=204)
def delete_account(
    payload: DeleteAccountRequest, user: UserRecord = Depends(get_current_user),
    repos: Repositories = Depends(get_repositories),
) -> Response:
    """核对当前密码后永久注销本人账号并清除会话 Cookie。"""
    settings = get_settings()
    auth_service.delete_account(user.id, payload.password, repos, settings)
    response = Response(status_code=204)
    clear_session_cookie(response, settings)
    return response
