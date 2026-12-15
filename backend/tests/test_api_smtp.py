#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""用替身验证 163 SMTP 客户端，测试不会对外连接或投递。"""

import io
import os
import secrets
import smtplib
import ssl
import unittest
from contextlib import redirect_stdout
from email import policy
from email.parser import BytesParser
from unittest.mock import patch

from pydantic import ValidationError

from api.config import Settings, get_settings
from api.errors import MailDeliveryError
from api.main import create_app
from api.smtp_mail import SMTPMailer, main


class SMTPTests(unittest.TestCase):
    """所有 SMTP 连接都替换为当前用例的内存对象。"""

    def setUp(self):
        self.checks = []
        self.sender = "test-sender@163.com"
        self.secret = secrets.token_hex(16)
        self.enterContext(patch.dict(os.environ, {
            "MAIL_MODE": "smtp", "EMAIL_CODE_SECRET": secrets.token_hex(32),
            "SMTP_USERNAME": self.sender, "SMTP_PASSWORD": self.secret, "SMTP_TIMEOUT_SECONDS": "8",
        }))
        get_settings.cache_clear()
        self.addCleanup(get_settings.cache_clear)
        self.connect = self.enterContext(patch("api.smtp_mail.smtplib.SMTP_SSL"))
        self.smtp = self.connect.return_value
        self.mailer = create_app().state.mailer

    def check(self, label, result):
        """仅记录条件是否满足，避免将收件人、授权码和正文写入报告。"""
        self.checks.append((label, True, result))
        self.assertTrue(result, label)

    def test_configuration(self):
        """配置不完整时拒绝启动，其他模式不依赖 SMTP 凭据"""
        self.check("启用真实投递", isinstance(self.mailer, SMTPMailer))
        self.check("启动不连接", not self.connect.called)
        self.check("配置隐藏授权码及发件地址", all(
            value not in repr(get_settings()) for value in (self.sender, self.secret)
        ))
        for invalid in (
            {"smtp_username": ""}, {"smtp_username": "example@example.com"},
            {"smtp_username": "reader@163.com\r\nBcc: other@example.com"},
            {"smtp_password": ""}, {"smtp_password": "  "}, {"email_code_secret": self.secret},
            {"smtp_timeout_seconds": 0}, {"smtp_timeout_seconds": 31},
        ):
            with self.assertRaises(ValidationError) as exc:
                Settings(_env_file=None, **invalid)
            self.assertNotIn(self.secret, str(exc.exception))
        self.check("关闭及模拟模式不要求 SMTP 授权码", all(
            Settings(_env_file=None, mail_mode=mode, smtp_password="").mail_mode == mode
            for mode in ("disabled", "fixture")
        ))

    def test_delivery(self):
        """加密连接、认证地址与中文邮件内容"""
        recipient = "reader@example.com"
        self.mailer.send(recipient, "验证邮箱", "这是测试正文。")
        args, kwargs = self.connect.call_args
        self.check("连接个人 163 服务", args == ("smtp.163.com", 465))
        self.check("指定超时", kwargs["timeout"] == 8)
        context = kwargs["context"]
        self.check("校验证书与主机名", context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname)
        self.check("以专用地址和授权码登录", self.smtp.login.call_args.args == (self.sender, self.secret))
        args, kwargs = self.smtp.send_message.call_args
        self.check("信封地址正确", kwargs == {"from_addr": self.sender, "to_addrs": [recipient]})
        raw = args[0].as_bytes(policy=policy.SMTP)
        message = BytesParser(policy=policy.default).parsebytes(raw)
        self.check("发件人与登录一致", message["From"].addresses[0].addr_spec == self.sender)
        self.check("中文标题和正文可解码", message["Subject"] == "验证邮箱"
                   and message.get_content().strip() == "这是测试正文。")
        self.check("邮件中无授权码", self.secret.encode() not in raw)
        self.check("连接已关闭", self.smtp.close.called)

    def test_failure(self):
        """认证、证书、超时和收件人拒收均不暴露上游原文"""
        for label, error in (
            ("授权码错误", smtplib.SMTPAuthenticationError(535, self.secret.encode())),
            ("证书错误", ssl.SSLCertVerificationError(self.secret)),
            ("网络超时", TimeoutError(self.secret)),
            ("收件人拒收", smtplib.SMTPRecipientsRefused({self.sender: (550, self.secret.encode())})),
            ("网络不可用", OSError(self.secret)),
        ):
            self.smtp.send_message.side_effect = error
            with self.assertRaises(MailDeliveryError) as caught:
                self.mailer.send("reader@example.com", "测试标题", "测试正文")
            self.check(label, self.secret not in str(caught.exception) and self.sender not in str(caught.exception))
        self.smtp.send_message.side_effect = None
        self.smtp.quit.side_effect = smtplib.SMTPServerDisconnected("断开连接")
        self.mailer.send("reader@example.com", "已投递", "测试正文")
        self.check("退出时断开不重复发送", self.smtp.send_message.call_count == 6)

    def test_command(self):
        """命令行默认只认证，显式请求时仅向自身发送测试邮件"""
        output = io.StringIO()
        with redirect_stdout(output), patch("sys.argv", ["smtp_mail"]):
            self.assertEqual(main(), 0)
        self.check("默认仅认证", self.smtp.login.called and not self.smtp.send_message.called)
        with redirect_stdout(output), patch("sys.argv", ["smtp_mail", "--send-to-self"]):
            self.assertEqual(main(), 0)
        self.check("仅发送到自身", self.smtp.send_message.call_args.kwargs["to_addrs"] == [self.sender])
        self.check("命令行输出脱敏", all(value not in output.getvalue() for value in (self.sender, self.secret)))
