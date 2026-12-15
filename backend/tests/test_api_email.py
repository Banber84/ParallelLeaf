#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""邮件功能关闭、模拟收件箱隔离与验证码密钥检查。"""

import os
import secrets
import unittest
from unittest.mock import patch

import httpx
from pydantic import ValidationError

from api.config import Settings, get_settings
from api.fixture_mail import FixtureMailbox
from api.main import create_app


class EmailContractTests(unittest.IsolatedAsyncioTestCase):
    """无需数据库或外部 SMTP 服务的邮件契约检查。"""

    def setUp(self):
        self.checks = []
        self.enterContext(patch.dict(os.environ, {"MAIL_MODE": "disabled", "EMAIL_CODE_SECRET": ""}))
        get_settings.cache_clear()
        self.addCleanup(get_settings.cache_clear)

    def check(self, label, actual, expected):
        """仅记录脱敏后的检查结果。"""
        self.checks.append((label, expected, actual))
        self.assertEqual(actual, expected, label)

    async def test_disabled(self):
        """默认关闭邮件写入口，现有部署无需提供邮箱凭据"""
        app = create_app()
        self.check("未创建收件箱", app.state.mailer is None, True)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/auth/"
        ) as client:
            reply = await client.post("email/username", json={"email": "reader@example.com"})
            self.check("关闭时明确拒绝", reply.status_code, 503)
            self.check("错误码", reply.json()["error"]["code"], "MAIL_DISABLED")
            self.check("未公开收件箱", (await client.get("email/inbox")).status_code, 404)

    def test_fixture(self):
        """模拟邮件仅在本进程当前实例可读，取走或过期后不可再次读取"""
        address = "reader@example.com"
        inbox = FixtureMailbox()
        inbox.send(address, "测试主题", "测试正文")
        self.check("其他收件人不可读", inbox.receive("other@example.com") is None, True)
        self.check("实例间隔离", FixtureMailbox().receive(address) is None, True)
        mail = inbox.receive(address)
        self.check("正文可读取", mail.body == "测试正文", True)
        self.check("调试信息隐藏正文", "测试正文" in repr(mail), False)
        self.check("不可重复取出", inbox.receive(address) is None, True)
        with patch("api.fixture_mail.monotonic", side_effect=[0, 600]):
            inbox.send(address, "测试主题", "测试正文")
            self.check("过期清理", inbox.receive(address) is None, True)

    def test_secret(self):
        """模拟环境也需要独立密钥，配置输出不显示密钥"""
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, mail_mode="fixture")
        secret = secrets.token_hex(32)
        config = Settings(_env_file=None, mail_mode="fixture", email_code_secret=secret)
        self.check("开启模拟模式", config.mail_mode, "fixture")
        self.check("隐藏密钥", secret in repr(config), False)
