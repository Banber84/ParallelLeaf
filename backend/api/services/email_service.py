#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""处理绑定与找回流程，邮件仅在数据库事务成功后交给发送器。"""

import hmac
import logging
import secrets
from typing import Protocol

from fastapi import BackgroundTasks

from api.config import get_settings
from api.database import transaction
from api.errors import ApiError, ErrorCode, MailDeliveryError
from api.repositories import email as store
from api.repositories.email import Challenge
from api.repositories.mysql import replace_password
from api.schemas.email import BindingRequest, ConfirmBinding, EmailReset, EmailStatus
from api.validation import validate_password

logger = logging.getLogger(__name__)


class Mailer(Protocol):
    """发送纯文本邮件，发送器不接触账号凭据或数据库。"""

    def send(self, recipient: str, subject: str, body: str) -> None: ...


def _digest(*fields: str) -> bytes:
    key = get_settings().email_code_secret.get_secret_value().encode()
    return hmac.digest(key, "\0".join(fields).encode(), "sha256")


def _code_digest(challenge: Challenge, code: str) -> bytes:
    return _digest("code", str(challenge.user_id), challenge.purpose, challenge.email, code)


def _reserve(cur, ip: str, addresses: list[str]) -> None:
    # 先锁来源，再按地址排序，避免同时换绑产生相反的锁顺序。
    for _ in addresses:
        store.reserve_delivery(cur, _digest("ip", ip), by_ip=True)
    for email in sorted(address.lower() for address in addresses):
        store.reserve_delivery(cur, _digest("email", email), by_ip=False)


def _issue(cur, challenge: Challenge) -> str:
    code = f"{secrets.randbelow(1_000_000):06d}"
    challenge.issue(cur, _code_digest(challenge, code))
    return code


def _send_code(mailer: Mailer, challenge: Challenge, code: str) -> None:
    label = {
        "bind": "绑定邮箱",
        "change_old": "更换邮箱（原邮箱）",
        "change_new": "更换邮箱（新邮箱）",
        "unbind": "解绑邮箱",
        "reset_password": "重置密码",
    }[challenge.purpose]
    mailer.send(challenge.email, f"ParallelLeaf {label}",
                f"用于{label}的验证码为 {code}，10 分钟内有效。请勿转发。如非本人操作，请忽略。")


def _deliver_codes(mailer: Mailer, deliveries: list[tuple[Challenge, str]]) -> bool:
    try:
        for challenge, code in deliveries:
            _send_code(mailer, challenge, code)
    except MailDeliveryError as exc:
        logger.warning("验证码投递失败。%s", exc)
        # 换绑时任一投递失败，两份凭据都要撤销，发送限额仍保留。
        with transaction() as cur:
            for challenge, code in deliveries:
                challenge.discard(cur, _code_digest(challenge, code))
        return False
    return True


def _send_notice(mailer: Mailer, recipient: str, subject: str, body: str) -> None:
    try:
        mailer.send(recipient, subject, body)
    except MailDeliveryError as exc:
        logger.warning("账号提醒投递失败。%s", exc)


def _verification_failed() -> ApiError:
    return ApiError(400, ErrorCode.EMAIL_VERIFICATION_FAILED, "验证码错误或已失效。")


def status(user_id: int) -> EmailStatus:
    """仅返回当前用户的脱敏地址，不扩充既有登录响应。"""
    with transaction() as cur:
        email = store.bound_address(cur, user_id)
    masked = email[0] + "***@" + email.split("@")[1] if email else None
    return EmailStatus(enabled=get_settings().mail_mode != "disabled", masked_email=masked)


def _binding_checks(user_id: int, request: BindingRequest, current: str | None) -> list[Challenge]:
    if request.action == "change":
        return [Challenge(user_id, "change_new", request.email),
                Challenge(user_id, "change_old", current)]
    return [Challenge(user_id, request.action, request.email or current)]


def request_binding(user_id: int, payload: BindingRequest, ip: str, mailer: Mailer) -> None:
    """重新验证密码，换绑时在同一事务内为新旧邮箱签发两份凭据。"""
    store.purge_expired()
    with store.binding_transaction(user_id, payload.password, payload.action, payload.email) as (cur, current):
        checks = _binding_checks(user_id, payload, current)
        _reserve(cur, ip, [item.email for item in checks])
        deliveries = [(item, _issue(cur, item)) for item in checks]
    if not _deliver_codes(mailer, deliveries):
        raise ApiError(503, ErrorCode.MAIL_DELIVERY_FAILED, "验证码发送失败，请稍后重新申请。")


def confirm_binding(
    user_id: int, payload: ConfirmBinding, mailer: Mailer, tasks: BackgroundTasks
) -> None:
    """确认所有验证码后更新绑定关系，换绑或解绑后通知原邮箱。"""
    with store.binding_transaction(user_id, payload.password, payload.action, payload.email) as (cur, current):
        checks = _binding_checks(user_id, payload, current)
        codes = [payload.code]
        if payload.old_code is not None:
            codes.append(payload.old_code)
        results = [
            item.verify(cur, _code_digest(item, code))
            for item, code in zip(checks, codes, strict=True)
        ]
        valid = all(results)
        if valid:
            store.set_binding(cur, user_id, payload.action, payload.email)
    # 在事务提交后才返回错误，保证失败次数不会回滚。
    if not valid:
        raise _verification_failed()
    if current:
        tasks.add_task(_send_notice, mailer, current, "ParallelLeaf 邮箱变更通知",
                       "该邮箱已解除绑定。如非本人操作，请及时检查账号。")


def request_recovery(email: str, ip: str, mailer: Mailer, *, username: bool) -> None:
    """公开入口在响应后执行查询，未知地址和超限请求均不发信。"""
    store.purge_expired()
    try:
        with transaction() as cur:
            owner = store.lock_owner(cur, email)
            _reserve(cur, ip, [email])
            if not owner:
                return
            if not username:
                challenge = Challenge(owner["id"], "reset_password", owner["email"])
                code = _issue(cur, challenge)
    except ApiError as exc:
        if exc.code == ErrorCode.EMAIL_RATE_LIMITED:
            return
        raise
    if username:
        _send_notice(mailer, owner["email"], "ParallelLeaf 用户名提醒",
                     f"您的用户名为 {owner['username']}，登录时请保留大小写。")
    else:
        _deliver_codes(mailer, [(challenge, code)])


def reset_password(payload: EmailReset, mailer: Mailer, tasks: BackgroundTasks) -> None:
    """在同一事务内消费验证码、修改密码并撤销所有设备的会话。"""
    validate_password(payload.new_password)
    with transaction() as cur:
        owner = store.lock_owner(cur, payload.email)
        if not owner:
            raise _verification_failed()
        challenge = Challenge(owner["id"], "reset_password", owner["email"])
        valid = challenge.verify(cur, _code_digest(challenge, payload.code))
        if valid:
            replace_password(cur, owner["id"], payload.new_password)
    if not valid:
        raise _verification_failed()
    tasks.add_task(_send_notice, mailer, owner["email"], "ParallelLeaf 密码已重置",
                   "您的密码已重置，所有设备需要重新登录。")
