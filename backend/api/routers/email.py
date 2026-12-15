#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""邮箱绑定与账号找回，保持原有注册、登录和资料接口的协议。"""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response

from api.deps import get_current_user
from api.errors import ApiError, ErrorCode
from api.repositories.interfaces import UserRecord
from api.schemas.email import BindingRequest, ConfirmBinding, EmailReset, EmailStatus, RecoveryEmail
from api.services import email_service

router = APIRouter(prefix="/auth", tags=["email"])
CurrentUser = Annotated[UserRecord, Depends(get_current_user)]


def _mailer(request: Request) -> email_service.Mailer:
    mailer = request.app.state.mailer
    if mailer is None:
        raise ApiError(503, ErrorCode.MAIL_DISABLED, "邮件服务尚未启用。")
    return mailer


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


Sender = Annotated[email_service.Mailer, Depends(_mailer)]
ClientIP = Annotated[str, Depends(_client_ip)]


@router.get("/me/email")
def status(user: CurrentUser, response: Response) -> EmailStatus:
    """查询当前账号的邮箱绑定状态。"""
    response.headers["Cache-Control"] = "no-store"
    return email_service.status(user.id)


@router.post("/me/email/code", status_code=202, response_class=Response)
def request_code(payload: BindingRequest, user: CurrentUser, ip: ClientIP, mailer: Sender) -> None:
    """申请绑定、换绑或解绑验证码。"""
    email_service.request_binding(user.id, payload, ip, mailer)


@router.put("/me/email", status_code=204)
def confirm(
    payload: ConfirmBinding, user: CurrentUser, mailer: Sender, tasks: BackgroundTasks
) -> Response:
    """验证当前密码和验证码后提交绑定变更。"""
    email_service.confirm_binding(user.id, payload, mailer, tasks)
    return Response(status_code=204)


@router.post("/email/reset-password/code", status_code=202, response_class=Response)
def reset_code(payload: RecoveryEmail, tasks: BackgroundTasks, ip: ClientIP, mailer: Sender) -> None:
    """向已绑定的邮箱发送重置验证码。"""
    tasks.add_task(email_service.request_recovery, payload.email, ip, mailer, username=False)


@router.post("/email/reset-password", status_code=204)
def reset_password(payload: EmailReset, mailer: Sender, tasks: BackgroundTasks) -> Response:
    """验证邮箱并重置密码，成功后要求重新登录。"""
    email_service.reset_password(payload, mailer, tasks)
    return Response(status_code=204)


@router.post("/email/username", status_code=202, response_class=Response)
def remind_username(payload: RecoveryEmail, tasks: BackgroundTasks, ip: ClientIP, mailer: Sender) -> None:
    """仅在邮件正文中告知区分大小写的用户名。"""
    tasks.add_task(email_service.request_recovery, payload.email, ip, mailer, username=True)
