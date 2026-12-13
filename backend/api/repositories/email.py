#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""邮箱验证使用与账号管理相同的用户行锁和数据库时钟。"""

import json
from contextlib import contextmanager
from dataclasses import dataclass
from hmac import compare_digest

from pymysql.err import IntegrityError

from api.database import transaction
from api.errors import ApiError, ErrorCode
from api.security import verify_password


def _binding_conflict() -> ApiError:
    """返回统一的绑定状态冲突，不暴露其他账号。"""
    return ApiError(409, ErrorCode.EMAIL_BINDING_CONFLICT, "请核对绑定状态或更换邮箱。")


def bound_address(cur, user_id: int) -> str | None:
    """读取已验证地址。"""
    cur.execute("SELECT email FROM user_emails WHERE user_id=%s", (user_id,))
    row = cur.fetchone()
    return row["email"] if row else None


def lock_owner(cur, email: str):
    """按邮箱定位账号，再按注销流程的锁顺序确认绑定没有变化。"""
    cur.execute("SELECT user_id FROM user_emails WHERE normalized_email=%s", (email.lower(),))
    binding = cur.fetchone()
    if not binding:
        return None
    cur.execute("SELECT id,username FROM users WHERE id=%s FOR UPDATE", (binding["user_id"],))
    user = cur.fetchone()
    if user:
        address = bound_address(cur, user["id"])
        if address and address.lower() == email.lower():
            return {**user, "email": address}
    return None


@contextmanager
def binding_transaction(user_id: int, password: str, action: str, target: str | None):
    """串行校验账号、密码和当前绑定关系，唯一约束仲裁并发占用。"""
    try:
        with transaction() as cur:
            cur.execute("SELECT password_hash FROM users WHERE id=%s FOR UPDATE", (user_id,))
            user = cur.fetchone()
            if not user or not verify_password(password, user["password_hash"]):
                raise ApiError(400, ErrorCode.INVALID_CURRENT_PASSWORD, "当前密码不正确。")
            current = bound_address(cur, user_id)
            if (action == "bind") != (current is None):
                raise _binding_conflict()
            if target and current and target.lower() == current.lower():
                raise _binding_conflict()
            yield cur, current
    except IntegrityError as exc:
        if exc.args[0] != 1062:
            raise
        raise _binding_conflict() from None


def set_binding(cur, user_id: int, action: str, target: str | None) -> None:
    """变更已验证地址，清除账号下全部未消费的验证码。"""
    if action == "bind":
        cur.execute("INSERT INTO user_emails(user_id,email) VALUES (%s,%s)", (user_id, target))
    elif action == "change":
        cur.execute("""UPDATE user_emails SET email=%s,verified_at=UTC_TIMESTAMP(6)
                       WHERE user_id=%s""", (target, user_id))
    else:
        cur.execute("DELETE FROM user_emails WHERE user_id=%s", (user_id,))
    cur.execute("DELETE FROM email_verifications WHERE user_id=%s", (user_id,))


@dataclass(frozen=True)
class Challenge:
    """同一用户、用途仅保留最后一次发送的凭据。"""

    user_id: int
    purpose: str
    email: str

    def issue(self, cur, digest: bytes) -> None:
        """按数据库时间签发十分钟有效的摘要。"""
        cur.execute(
            """INSERT INTO email_verifications(user_id,purpose,email,code_hash,expires_at)
               VALUES (%s,%s,%s,%s,UTC_TIMESTAMP(6)+INTERVAL 10 MINUTE)
               ON DUPLICATE KEY UPDATE email=%s,code_hash=%s,attempts=0,
                   expires_at=UTC_TIMESTAMP(6)+INTERVAL 10 MINUTE""",
            (self.user_id, self.purpose, self.email, digest, self.email, digest),
        )

    def discard(self, cur, digest: bytes) -> None:
        """发信失败时只撤销本次凭据，保留并发重发产生的新凭据。"""
        cur.execute("""DELETE FROM email_verifications
                       WHERE user_id=%s AND purpose=%s AND email=%s AND code_hash=%s""",
                    (self.user_id, self.purpose, self.email, digest))

    def verify(self, cur, digest: bytes) -> bool:
        """调用方须持有用户行锁。校验失败也应提交错误次数。"""
        cur.execute(
            """SELECT code_hash FROM email_verifications WHERE user_id=%s AND purpose=%s
               AND email=%s AND attempts<5 AND expires_at>UTC_TIMESTAMP(6) FOR UPDATE""",
            (self.user_id, self.purpose, self.email),
        )
        row = cur.fetchone()
        if not row:
            return False
        if compare_digest(row["code_hash"], digest):
            return True
        cur.execute("""UPDATE email_verifications SET attempts=attempts+1
                       WHERE user_id=%s AND purpose=%s""", (self.user_id, self.purpose))
        return False


def reserve_delivery(cur, key: bytes, *, by_ip: bool) -> None:
    """锁定单个限流范围，以滑动窗口检查发送额度。超限时回滚整批预约。"""
    window = 3600 if by_ip else 86400
    cur.execute(
        """INSERT INTO email_send_limits(scope_hash,sent_at,expires_at)
           VALUES (%s,JSON_ARRAY(),UTC_TIMESTAMP(6)+INTERVAL %s SECOND)
           ON DUPLICATE KEY UPDATE scope_hash=scope_hash""", (key, window),
    )
    cur.execute("""SELECT sent_at,UNIX_TIMESTAMP() AS ts FROM email_send_limits
                   WHERE scope_hash=%s FOR UPDATE""", (key,))
    row = cur.fetchone()
    now = row["ts"]
    history = [ts for ts in json.loads(row["sent_at"]) if ts > now - window]
    if by_ip:
        limited = len(history) >= 20
    else:
        limited = (len(history) >= 15 or sum(ts > now - 3600 for ts in history) >= 5
                   or bool(history and history[-1] > now - 60))
    if limited:
        raise ApiError(429, ErrorCode.EMAIL_RATE_LIMITED, "请求过于频繁，请稍后重试。")
    cur.execute("""UPDATE email_send_limits SET sent_at=%s,
                   expires_at=UTC_TIMESTAMP(6)+INTERVAL %s SECOND WHERE scope_hash=%s""",
                (json.dumps([*history, now]), window, key))


def purge_expired() -> None:
    """分批清理过期记录，避免清理操作持有账号事务的锁。"""
    with transaction() as cur:
        cur.execute("DELETE FROM email_verifications WHERE expires_at<=UTC_TIMESTAMP(6) LIMIT 100")
        cur.execute("DELETE FROM email_send_limits WHERE expires_at<=UTC_TIMESTAMP(6) LIMIT 100")
