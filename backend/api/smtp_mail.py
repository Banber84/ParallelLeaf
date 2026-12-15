#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""使用个人 163 邮箱投递账号邮件，并提供独立的配置检查命令。"""

import argparse
import smtplib
import ssl
import sys
from contextlib import closing, suppress
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, localtime, make_msgid

from api.config import Settings, get_settings
from api.errors import MailDeliveryError

SMTP_HOST = "smtp.163.com"
SMTP_PORT = 465


class SMTPMailer:
    """每次发送建立独立的 TLS 连接，发件地址与认证账号保持一致。"""

    def __init__(self, settings: Settings) -> None:
        self.sender = settings.smtp_username
        self._password = settings.smtp_password
        self._timeout = settings.smtp_timeout_seconds

    def send(self, recipient: str, subject: str, body: str) -> None:
        """发送一封 UTF-8 纯文本邮件，失败时只向调用方提供脱敏原因。"""
        message = EmailMessage()
        message["From"] = formataddr(("ParallelLeaf", self.sender))
        message["To"] = recipient
        message["Subject"] = subject
        message["Date"] = format_datetime(localtime())
        message["Message-ID"] = make_msgid(domain="163.com")
        message.set_content(body, charset="utf-8", cte="base64")
        self._submit(message)

    def check_login(self) -> None:
        """连接并完成认证，不提交邮件。"""
        self._submit(None)

    def _submit(self, message: EmailMessage | None) -> None:
        try:
            with closing(smtplib.SMTP_SSL(
                SMTP_HOST, SMTP_PORT, timeout=self._timeout, context=ssl.create_default_context()
            )) as smtp:
                smtp.login(self.sender, self._password.get_secret_value())
                if message is not None:
                    smtp.send_message(message, from_addr=self.sender, to_addrs=[str(message["To"])])
                # 部分服务器在接受邮件后直接断开，退出异常不应导致重复投递。
                with suppress(OSError):
                    smtp.quit()
        except smtplib.SMTPAuthenticationError:
            raise MailDeliveryError("163 认证失败，请检查 SMTP 服务和客户端授权码。") from None
        except ssl.SSLError:
            raise MailDeliveryError("163 SMTP 安全连接失败，请检查证书和系统时间。") from None
        except TimeoutError:
            raise MailDeliveryError("163 SMTP 连接或投递超时。") from None
        except smtplib.SMTPException:
            raise MailDeliveryError("163 SMTP 未确认投递，请检查服务状态和发送限制。") from None
        except OSError:
            raise MailDeliveryError("无法连接 163 SMTP 服务，请检查网络和出站端口。") from None


def main() -> int:
    """默认仅检查登录，显式指定参数时向发件账号自身发送测试邮件。"""
    parser = argparse.ArgumentParser(description="检查 ParallelLeaf 的 163 SMTP 配置")
    parser.add_argument("--send-to-self", action="store_true", help="向发件账号自身发送一封测试邮件")
    args = parser.parse_args()
    settings = get_settings()
    if settings.mail_mode != "smtp":
        parser.error("请先设置 MAIL_MODE=smtp 并配置发件邮箱。")
    mailer = SMTPMailer(settings)
    try:
        if args.send_to_self:
            mailer.send(mailer.sender, "ParallelLeaf 邮件投递测试", "这是一封用于检查邮件配置的测试邮件。")
            print("163 SMTP 已接受测试邮件，请检查发件账号的收件箱和垃圾邮件。")
        else:
            mailer.check_login()
            print("163 SMTP 安全连接与认证成功，未发送邮件。")
    except MailDeliveryError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
