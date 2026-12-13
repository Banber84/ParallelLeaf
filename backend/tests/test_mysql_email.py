#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""在临时 MySQL 和应用内模拟邮箱上验证新旧账号契约。"""

import asyncio
import os
import re
import secrets
import shutil
import unittest
from unittest.mock import patch

import httpx

from api.config import get_settings
from api.database import transaction
from api.errors import MailDeliveryError
from api.main import create_app
from migrate import migrate
from tests.test_mysql import BACKEND, DatabaseCase


class EmailTests(DatabaseCase, unittest.IsolatedAsyncioTestCase):
    """通过真实 ASGI 请求验证邮箱事务，邮件仅在本用例的应用实例中读取。"""

    async def asyncSetUp(self):
        self.checks = []
        self.enterContext(patch.dict(os.environ, {
            "MAIL_MODE": "fixture", "EMAIL_CODE_SECRET": secrets.token_hex(32),
        }))
        get_settings.cache_clear()
        self.app = create_app()
        self.inbox = self.app.state.mailer
        self.client = await self.device()
        self.password = "Sample123"
        self.credentials = {"username": "Reader_01", "password": self.password}
        self.answers = ["Book", "Place", "Hero"]
        self.email = "Reader@example.com"
        self.binding = {"action": "bind", "email": self.email, "password": self.password}
        # 在 006 创建账号和会话，验证只增加表的迁移可重复运行。
        old = self.root / "migrations"
        old.mkdir()
        for path in (BACKEND / "migrations").glob("00[1-6]_*.sql"):
            shutil.copy(path, old)
        with patch("migrate.__file__", str(self.root / "migrate.py")):
            migrate()
        await self.register(self.client, self.credentials)
        migrate()
        migrate()

    async def device(self):
        """创建独立的会话容器。"""
        return await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),
            base_url="http://test/api/v1/auth/",
        ))

    async def register(self, client, credentials):
        """注册并登录一个测试账号。"""
        reply = await client.post("register", json={**credentials, "answers": self.answers})
        self.assertEqual(reply.status_code, 201)
        self.assertEqual((await client.post("login", json=credentials)).status_code, 200)

    def check(self, label, response, expected):
        """报告仅记录状态码，避免记录验证码。"""
        self.checks.append((label, expected, response.status_code))
        self.assertEqual(response.status_code, expected, label)

    def code(self, address):
        """从模拟收件箱提取六位验证码。"""
        message = self.inbox.receive(address)
        self.assertIsNotNone(message)
        match = re.search(r"\b[0-9]{6}\b", message.body)
        self.assertIsNotNone(match)
        return match.group()

    @staticmethod
    def cooldown():
        """在专用测试库中略过重复发送的等待。"""
        with transaction() as cur:
            cur.execute("DELETE FROM email_send_limits")

    async def bind(self):
        """按正常流程申请并确认绑定。"""
        self.check("申请绑定", await self.client.post("me/email/code", json=self.binding), 202)
        confirm = {**self.binding, "code": self.code(self.email)}
        self.check("验证绑定", await self.client.put("me/email", json=confirm), 204)
        self.cooldown()

    async def test_upgrade_and_recovery(self):
        """旧账号升级、用户名提醒、邮件找回和跨设备会话撤销"""
        other = await self.device()
        self.check("旧会话仍有效", await self.client.get("me"), 200)
        self.assertEqual((await self.client.get("me/email")).json(), {"enabled": True, "masked_email": None})
        self.check("匿名禁止查看邮箱", await other.get("me/email"), 401)
        self.check("另一设备登录", await other.post("login", json=self.credentials), 200)
        await self.bind()
        self.assertEqual((await other.get("me/email")).json()["masked_email"], "R***@example.com")
        self.assertEqual(set((await other.get("me")).json()), {"user_id", "username", "nickname", "bio"})
        data = {"answers": self.answers, "new_password": "NewSample123"}
        self.check("禁止仅凭答案改密", await other.post("me/password", json=data), 400)
        public = await self.device()
        data["username"] = self.credentials["username"]
        self.check("禁止旧找回方式绕过验证", await public.post("reset-password", json=data), 400)
        address = {"email": self.email.lower()}
        for path in ("email/username", "email/reset-password/code"):
            unknown = await public.post(path, json={"email": "unknown@example.com"})
            self.check("未知邮箱统一受理", unknown, 202)
            self.assertIsNone(self.inbox.receive("unknown@example.com"))
            reply = await public.post(path, json=address)
            self.check("已绑定邮箱统一受理", reply, 202)
            self.assertEqual(reply.content, unknown.content)
            self.assertFalse(reply.content)
            if path == "email/username":
                self.assertIn("Reader_01", self.inbox.receive(self.email).body)
            self.cooldown()
        reset = {**address, "code": self.code(self.email), "new_password": data["new_password"]}
        results = await asyncio.gather(*(public.post("email/reset-password", json=reset) for _ in range(2)))
        self.assertEqual(sorted(item.status_code for item in results), [204, 400])
        self.check("旧设备失效", await self.client.get("me"), 401)
        self.check("另一设备失效", await other.get("me"), 401)
        self.check("旧密码失效", await other.post("login", json=self.credentials), 401)
        updated = {**self.credentials, "password": data["new_password"]}
        self.check("新密码可用", await other.post("login", json=updated), 200)
        self.assertIn("密码已重置", self.inbox.receive(self.email).subject)

    async def test_change_and_unbind(self):
        """换绑核对两个地址，旧凭据失效，解绑后恢复安全问题"""
        await self.bind()
        address = {"email": self.email}
        await self.client.post("email/reset-password/code", json=address)
        reset = {**address, "code": self.code(self.email), "new_password": "Another123"}
        self.cooldown()
        new_email = "Other@example.com"
        change = {**self.binding, "action": "change", "email": new_email}
        self.check("换绑发送两封邮件", await self.client.post("me/email/code", json=change), 202)
        change["code"] = self.code(new_email)
        self.check("缺少旧邮箱验证码", await self.client.put("me/email", json=change), 422)
        change["old_code"] = self.code(self.email)
        results = await asyncio.gather(*(self.client.put("me/email", json=change) for _ in range(2)))
        self.assertEqual(sorted(reply.status_code for reply in results), [204, 409])
        self.assertIn("变更通知", self.inbox.receive(self.email).subject)
        self.check("换绑前的凭据失效", await self.client.post("email/reset-password", json=reset), 400)
        self.cooldown()
        unbind = {"password": self.password, "action": "unbind"}
        self.check("解绑发送至现有地址", await self.client.post("me/email/code", json=unbind), 202)
        unbind["code"] = self.code(new_email)
        self.check("确认解绑", await self.client.put("me/email", json=unbind), 204)
        self.assertIsNone((await self.client.get("me/email")).json()["masked_email"])
        recovery = {"username": "Reader_01", "answers": self.answers, "new_password": "Recover123"}
        self.check("未绑定账号可用原流程", await self.client.post("reset-password", json=recovery), 204)

    async def test_limits_and_verification(self):
        """密码、频率、地址、次数、重发与有效期校验"""
        post = self.client.post
        put = self.client.put
        wrong = {**self.binding, "password": "Incorrect1"}
        self.check("密码错误", await post("me/email/code", json=wrong), 400)
        invalid = {**self.binding, "email": "Name <test@example.com>"}
        self.check("拒绝显示名与多余字符", await post("me/email/code", json=invalid), 422)
        with patch("api.services.email_service.secrets.randbelow", side_effect=[1, 2]):
            self.check("发送成功", await post("me/email/code", json=self.binding), 202)
            self.check("重发冷却", await post("me/email/code", json=self.binding), 429)
            old = self.code(self.email)
            self.cooldown()
            self.check("重新签发", await post("me/email/code", json=self.binding), 202)
        latest = self.code(self.email)
        check = {**self.binding, "code": latest}
        wrong_address = {**check, "email": "Other@example.com"}
        self.check("拒绝替换目标地址", await put("me/email", json=wrong_address), 400)
        for _ in range(5):
            reply = await put("me/email", json={**check, "code": old})
            self.assertEqual(reply.status_code, 400)
        self.check("错误五次后失效", await put("me/email", json=check), 400)
        self.cooldown()
        await post("me/email/code", json=self.binding)
        check["code"] = self.code(self.email)
        with transaction() as cur:
            cur.execute("UPDATE email_verifications SET expires_at=UTC_TIMESTAMP(6)")
        self.check("过期验证码不可用", await put("me/email", json=check), 400)
        self.assertIsNone((await self.client.get("me/email")).json()["masked_email"])

    async def test_send_limits(self):
        """公开请求超限仍按相同格式受理，切换客户端也不能绕过来源限额"""
        await self.bind()
        other = await self.device()
        for i in range(20):
            response = await other.post("email/username", json={"email": f"unknown{i}@example.com"})
            self.assertEqual(response.status_code, 202)
        hidden = await self.client.post("email/username", json={"email": self.email})
        self.check("同来源超过每小时额度", hidden, 202)
        self.assertIsNone(self.inbox.receive(self.email))
        unbind = {"action": "unbind", "password": self.password}
        self.check("登录请求返回限流状态", await self.client.post("me/email/code", json=unbind), 429)
        self.cooldown()
        for _ in range(2):
            reply = await self.client.post("email/username", json={"email": self.email})
            self.assertEqual(reply.status_code, 202)
        self.assertIsNotNone(self.inbox.receive(self.email))
        self.assertIsNone(self.inbox.receive(self.email))

    async def test_mail_delivery_failure(self):
        """换绑投递部分失败时撤销两份凭据，公开找回仍统一受理"""
        await self.bind()
        change = {**self.binding, "action": "change", "email": "other@example.com"}
        error = MailDeliveryError("模拟投递失败")
        with (patch.object(self.inbox, "send", side_effect=[None, error]),
              self.assertLogs("api.services.email_service", level="WARNING") as logs):
            reply = await self.client.post("me/email/code", json=change)
        self.check("第二封投递失败", reply, 503)
        self.assertEqual(reply.json()["error"]["code"], "MAIL_DELIVERY_FAILED")
        self.assertNotIn(self.email, str(logs.output))
        with transaction() as cur:
            cur.execute("SELECT purpose FROM email_verifications")
            self.assertFalse(cur.fetchall())
        self.check("失败后仍限制重发频率", await self.client.post("me/email/code", json=change), 429)
        for path in ("email/reset-password/code", "email/username"):
            self.cooldown()
            with (patch.object(self.inbox, "send", side_effect=error),
                  self.assertLogs("api.services.email_service", level="WARNING")):
                reply = await self.client.post(path, json={"email": self.email})
            self.check("公开请求不泄露投递结果", reply, 202)
            self.assertFalse(reply.content)
        with transaction() as cur:
            cur.execute("SELECT purpose FROM email_verifications")
            self.assertFalse(cur.fetchall())

    async def test_notification_failure(self):
        """密码重置已提交，通知失败不改变结果"""
        await self.bind()
        await self.client.post("email/reset-password/code", json={"email": self.email})
        reset = {"email": self.email, "code": self.code(self.email), "new_password": "Another123"}
        with (patch.object(self.inbox, "send", side_effect=MailDeliveryError("模拟超时")),
              self.assertLogs("api.services.email_service", level="WARNING")):
            reply = await self.client.post("email/reset-password", json=reset)
        self.check("重置成功", reply, 204)
        self.check("会话仍已撤销", await self.client.get("me"), 401)
        updated = {**self.credentials, "password": reset["new_password"]}
        self.check("新密码可登录", await self.client.post("login", json=updated), 200)

    async def test_ownership_and_cleanup(self):
        """验证码隔离、邮箱唯一性与注销级联清理"""
        other = await self.device()
        await self.register(other, {**self.credentials, "username": "reader_01"})
        await self.client.post("me/email/code", json=self.binding)
        confirm = {**self.binding, "code": self.code(self.email)}
        self.check("其他账号不可消费", await other.put("me/email", json=confirm), 400)
        self.check("原账号验证", await self.client.put("me/email", json=confirm), 204)
        self.cooldown()
        lower = {**self.binding, "email": self.email.lower()}
        self.check("再次申请", await other.post("me/email/code", json=lower), 202)
        lower["code"] = self.code(lower["email"])
        self.check("小写地址不可重复绑定", await other.put("me/email", json=lower), 409)
        self.cooldown()
        await self.client.post("email/reset-password/code", json={"email": self.email})
        reply = await self.client.request("DELETE", "me", json={"password": self.password})
        self.check("账号注销", reply, 204)
        with transaction() as cur:
            cur.execute("SELECT user_id FROM user_emails")
            self.assertIsNone(cur.fetchone())
            cur.execute("SELECT purpose FROM email_verifications")
            self.assertEqual(cur.fetchall(), [{"purpose": "bind"}])
