#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""通过 ASGI 接口验证任务幂等、账号隔离和上传预检。"""

import asyncio
import base64
import json
import os
import unittest
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from string import punctuation
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from httpx import ASGITransport, AsyncClient
from pypdf import PdfWriter

from api.config import get_settings
from api.deps import get_repositories
from api.main import create_app
from api.repositories.memory import build_memory_repositories

SAMPLES = Path(__file__).resolve().parents[2] / "docs/prototype/samples"
PREFIX = "/api/v1"


class ApiContractTests(unittest.IsolatedAsyncioTestCase):
    """各用例使用独立账号仓库、Cookie 和私有存储目录。"""

    async def asyncSetUp(self):
        self.checks = []
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "STORAGE_ROOT": str(self.root),
                    "ALLOWED_ORIGIN": "http://reader.test",
                    "COOKIE_SECURE": "false",
                },
            )
        )
        get_settings.cache_clear()
        self.addCleanup(get_settings.cache_clear)
        self.repos = build_memory_repositories()
        app = create_app()
        app.dependency_overrides[get_repositories] = lambda: self.repos
        self.client = await self.enterAsyncContext(
            AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://reader.test",
                headers={"Origin": "http://reader.test"},
            )
        )
        self.credentials = {"username": "Reader01", "password": "Sample123"}
        self.answers = ["Book", "Place", "Hero"]
        for action, status in [("register", 201), ("login", 200)]:
            response = await self.client.post(
                f"{PREFIX}/auth/{action}", json={**self.credentials, "answers": self.answers} if action == "register" else self.credentials
            )
            self.assertEqual(response.status_code, status)

    def check_equal(self, scene, actual, expected):
        """记录业务检查点，并使用相同的实测值和预期值执行断言。"""
        self.checks.append((scene, expected, actual))
        self.assertEqual(actual, expected, scene)

    async def upload(self, name, data):
        """通过 multipart 接口提交样本。"""
        return await self.client.post(
            f"{PREFIX}/job-uploads", files={"file": (name, data)}
        )

    async def new_upload(self, data=b"Chapter one"):
        """创建可用于任务接口的有效 TXT 上传。"""
        result = await self.upload("sample.txt", data)
        self.assertEqual(result.status_code, 201, result.text)
        return result.json()["upload_id"]

    async def test_concurrent_jobs_and_expiry(self):
        """并发创建与上传有效期"""
        upload_id = await self.new_upload()
        body = {"upload_id": upload_id}
        replies = await asyncio.gather(
            *(self.client.post(f"{PREFIX}/jobs", json=body) for _ in range(12))
        )
        statuses = [r.status_code for r in replies]
        self.check_equal("首次受理（HTTP 202）", statuses.count(202), 1)
        self.check_equal("重复确认（HTTP 200）", statuses.count(200), 11)
        self.check_equal(
            "12 个请求返回的不同任务 ID 数",
            len({r.json()["job_id"] for r in replies}),
            1,
        )
        duplicate = await self.upload("renamed.txt", b"Chapter one")
        hit = await self.client.post(f"{PREFIX}/jobs", json={"upload_id": duplicate.json()["upload_id"]})
        self.check_equal("相同字节的另一次上传命中原任务", (hit.status_code, hit.json()), (200, replies[0].json()))
        expired = datetime.now(UTC) - timedelta(seconds=1)
        self.repos.uploads.get(upload_id, 1).expires_at = expired
        repeated = await self.client.post(f"{PREFIX}/jobs", json=body)
        self.check_equal("已使用的上传到期后再次确认", repeated.status_code, 200)
        self.check_equal(
            "再次确认返回原任务和状态", repeated.json() == replies[0].json(), True
        )
        unused = await self.new_upload()
        self.repos.uploads.get(unused, 1).expires_at = expired
        refused = await self.client.post(f"{PREFIX}/jobs", json={"upload_id": unused})
        self.check_equal(
            "未使用的上传到期后创建任务",
            (refused.status_code, refused.json()["error"]["code"]),
            (404, "UPLOAD_NOT_FOUND"),
        )

    async def test_delete_job(self):
        """删除任务后原上传失效，重新上传相同内容可创建新任务。"""
        upload = await self.new_upload()
        created = await self.client.post(f"{PREFIX}/jobs", json={"upload_id": upload})
        job_id = created.json()["job_id"]
        path = f"{PREFIX}/jobs/{job_id}"
        forbidden = await self.client.delete(path, headers={"Origin": "https://other.test"})
        self.check_equal("跨来源删除被拒绝", forbidden.status_code, 403)
        deleted = await self.client.delete(path)
        self.check_equal("删除排队任务", (deleted.status_code, deleted.content), (204, b""))
        history = (await self.client.get(f"{PREFIX}/jobs")).json()
        self.check_equal("删除最后一条任务后的总数", history["total"], 0)
        self.check_equal("已删除任务再次删除", (await self.client.delete(path)).status_code, 404)
        self.check_equal("原书已清理", list(self.root.rglob(f"{upload}.txt")), [])
        old = await self.client.post(f"{PREFIX}/jobs", json={"upload_id": upload})
        self.assertEqual(old.status_code, 404)
        fresh = await self.client.post(f"{PREFIX}/jobs", json={"upload_id": await self.new_upload()})
        self.assertEqual(fresh.status_code, 202)
        self.assertNotEqual(fresh.json()["job_id"], job_id)

    async def test_pagination_and_accounts(self):
        """历史分页与账号隔离"""
        ids = []
        for data in (b"First book", b"Second book"):
            result = await self.client.post(
                f"{PREFIX}/jobs", json={"upload_id": await self.new_upload(data)}
            )
            ids.append(result.json()["job_id"])
        first = (await self.client.get(f"{PREFIX}/jobs", params={"limit": 1})).json()
        second = (
            await self.client.get(
                f"{PREFIX}/jobs", params={"cursor": first["next_cursor"]}
            )
        ).json()
        names = dict(zip(ids, ["旧任务", "新任务"], strict=True))
        order = [
            names.get(item["job_id"], "未知任务")
            for item in [first["items"][0], second["items"][0]]
        ]
        self.check_equal("跨页读取顺序", order, ["新任务", "旧任务"])
        self.check_equal("两页均返回全部任务数", (first["total"], second["total"]), (2, 2))
        self.check_equal("末页游标", second["next_cursor"], None)
        naive = json.dumps({"c": "2026-01-01", "id": ids[0]}).encode()
        for label, cursor in [
            ("截断游标", "truncated"),
            ("缺少时区的游标", base64.urlsafe_b64encode(naive).decode()),
        ]:
            bad = await self.client.get(f"{PREFIX}/jobs", params={"cursor": cursor})
            self.check_equal(
                label,
                (bad.status_code, bad.json()["error"]["code"]),
                (422, "INVALID_REQUEST"),
            )

        other = {**self.credentials, "username": "reader01"}
        self.check_equal(
            "注册仅大小写不同的用户名",
            (await self.client.post(f"{PREFIX}/auth/register", json={**other, "answers": self.answers})).status_code,
            201,
        )
        await self.client.post(f"{PREFIX}/auth/login", json=other)
        history = (await self.client.get(f"{PREFIX}/jobs")).json()
        self.check_equal("新账号的历史任务列表", history["items"], [])
        self.check_equal("新账号的任务总数", history["total"], 0)
        for label, suffix in [
            ("详情", ""),
            ("预览", "/preview"),
            ("下载", "/download?format=epub"),
        ]:
            response = await self.client.get(f"{PREFIX}/jobs/{ids[0]}{suffix}")
            self.check_equal(f"跨账号访问{label}", response.status_code, 404)

    async def test_registration_username_rules(self):
        """注册允许单个字母、纯字母及首字母后可选的数字和 ASCII 符号。"""
        allowed = (
            "a", "reader", "READER", "r9", "Old_Name", "a-b", "r@home",
            "a" + punctuation, "Z" + "~" * 63,
        )
        for username in allowed:
            with self.subTest(username=username):
                response = await self.client.post(
                    f"{PREFIX}/auth/register", json={**self.credentials, "username": username, "answers": self.answers}
                )
                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.json()["username"], username)
        credentials = {**self.credentials, "username": "a" + punctuation}
        login = await self.client.post(f"{PREFIX}/auth/login", json=credentials)
        self.assertEqual(login.status_code, 200)
        self.assertEqual(login.json()["username"], credentials["username"])
        for username in ("", "9reader", "123", "_r", "r！", "r\x7f", "a b",
                         " a", "a ", "a\n", "汉字", "a" * 65):
            with self.subTest(username=username):
                response = await self.client.post(
                    f"{PREFIX}/auth/register", json={**self.credentials, "username": username, "answers": self.answers}
                )
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["error"]["code"], "INVALID_USERNAME")

    async def test_recovery_requires_three_answers(self):
        """注册必须设置三个非空答案，找回仅接受整组答案。"""
        for answers in ([], ["a", "b"], ["a", " ", "c"], ["a", "b", "c", "d"]):
            response = await self.client.post(f"{PREFIX}/auth/register", json={
                "username": "NoAnswers", "password": "Valid123", "answers": answers,
            })
            self.assertEqual(response.status_code, 422)
        endpoint = f"{PREFIX}/auth/reset-password"
        body = {"username": self.credentials["username"], "new_password": "NewBook123",
                "answers": self.answers}
        failed = await self.client.post(endpoint, json={**body, "answers": ["Book", "Place", "hero"]})
        unknown = await self.client.post(endpoint, json={**body, "username": "Nobody"})
        self.assertEqual(failed.status_code, 400)
        self.assertEqual(failed.json(), unknown.json())
        self.assertEqual((await self.client.get(f"{PREFIX}/auth/me")).status_code, 200)
        self.assertEqual((await self.client.post(endpoint, json={**body, "new_password": "weak"})).status_code, 422)
        success = await self.client.post(endpoint, json={**body, "answers": ["  Book", "Place  ", "Hero"]})
        self.assertEqual(success.status_code, 204)
        self.assertEqual((await self.client.get(f"{PREFIX}/auth/me")).status_code, 401)
        self.assertEqual((await self.client.post(f"{PREFIX}/auth/login", json=self.credentials)).status_code, 401)
        self.assertEqual((await self.client.post(f"{PREFIX}/auth/login", json={
            **self.credentials, "password": body["new_password"],
        })).status_code, 200)

    async def test_legacy_username_login(self):
        """旧规则下注册的账号仍可按原用户名登录。"""
        hashed = self.repos.users.get_by_username(self.credentials["username"]).password_hash
        self.repos.users.create("9Old_Name", hashed)
        response = await self.client.post(
            f"{PREFIX}/auth/login", json={**self.credentials, "username": "9Old_Name"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["username"], "9Old_Name")

    async def test_origin_and_password(self):
        """密码和会话来源校验"""
        hashed = self.repos.users.get_by_username("Reader01").password_hash
        self.check_equal("密码哈希使用 Argon2id", hashed.startswith("$argon2id$"), True)
        bad = await self.client.post(
            f"{PREFIX}/auth/login", json={**self.credentials, "password": "wrong"}
        )
        self.check_equal("密码错误时登录", bad.status_code, 401)
        refused = await self.client.post(
            f"{PREFIX}/auth/logout", headers={"Origin": "http://other.test"}
        )
        self.check_equal(
            "跨来源退出登录",
            (refused.status_code, refused.json()["error"]["code"]),
            (403, "ORIGIN_NOT_ALLOWED"),
        )
        self.check_equal(
            "拒绝退出后查询当前账号",
            (await self.client.get(f"{PREFIX}/auth/me")).status_code,
            200,
        )
        self.check_equal(
            "同来源退出登录",
            (await self.client.post(f"{PREFIX}/auth/logout")).status_code,
            204,
        )

    async def test_valid_files_are_published_intact(self):
        """有效原书的预检与保存"""
        pdf = PdfWriter()
        pdf.add_blank_page(100, 100)
        pdf.append(str(SAMPLES / "harbor.pdf"))
        buffer = BytesIO()
        pdf.write(buffer)
        for label, name, data in [
            ("带 BOM 的 TXT", "sample.TXT", "第一章".encode("utf-8-sig")),
            ("空白封面后有正文的 PDF", "sample.pdf", buffer.getvalue()),
            ("样书 EPUB", "sample.epub", (SAMPLES / "harbor.epub").read_bytes()),
        ]:
            with self.subTest(name=name):
                result = await self.upload(name, data)
                self.check_equal(f"{label} 上传", result.status_code, 201)
                record = self.repos.uploads.get(result.json()["upload_id"], 1)
                self.check_equal(
                    f"{label} 保存字节与输入相同",
                    (self.root / record.source_storage_key).read_bytes() == data,
                    True,
                )
                self.check_equal(
                    f"{label} 登记大小（字节）", record.size_bytes, len(data)
                )

    async def test_rejected_files_are_cleaned_up(self):
        """无效文件、上传限额与清理"""
        pdf = PdfWriter()
        pdf.add_blank_page(100, 100)
        blank, encrypted = BytesIO(), BytesIO()
        pdf.write(blank)
        pdf.encrypt("sample")
        pdf.write(encrypted)
        broken_spine = BytesIO()
        with (
            ZipFile(SAMPLES / "harbor.epub") as source,
            ZipFile(broken_spine, "w") as target,
        ):
            for name in source.namelist():
                if name != "ch1.xhtml":
                    target.writestr(name, source.read(name))
        for label, name, data, code in [
            (
                "跨块的非法 UTF-8",
                "sample.txt",
                b"A" * 65536 + b"\xff",
                "TXT_INVALID_ENCODING",
            ),
            ("含空字符的 TXT", "sample.txt", b"hello\x00", "TXT_INVALID_ENCODING"),
            ("纯空白 TXT", "sample.txt", b" \n", "EMPTY_BOOK"),
            ("损坏的 EPUB", "sample.epub", b"invalid", "INVALID_SOURCE_FILE"),
            (
                "阅读顺序引用缺失的 EPUB",
                "sample.epub",
                broken_spine.getvalue(),
                "INVALID_SOURCE_FILE",
            ),
            ("无文字层 PDF", "sample.pdf", blank.getvalue(), "PDF_NO_TEXT_LAYER"),
            (
                "扩展名为 TXT 的 PDF",
                "sample.txt",
                blank.getvalue(),
                "INVALID_SOURCE_FILE",
            ),
            (
                "需要密码的 PDF",
                "sample.pdf",
                encrypted.getvalue(),
                "PDF_PASSWORD_REQUIRED",
            ),
        ]:
            with self.subTest(scene=label):
                result = await self.upload(name, data)
                self.check_equal(
                    label,
                    (result.status_code, result.json()["error"]["code"]),
                    (422, code),
                )
        with patch.object(get_settings(), "max_epub_expanded_bytes", 10):
            over = await self.upload(
                "book.epub", (SAMPLES / "harbor.epub").read_bytes()
            )
            self.check_equal(
                "EPUB 超出展开预算",
                (over.status_code, over.json()["error"]["code"]),
                (503, "FILE_CHECK_TIMEOUT"),
            )
        with patch.object(get_settings(), "max_upload_bytes", 4):
            over = await self.upload("book.txt", b"first chapter")
            self.check_equal(
                "上传超过大小上限",
                (over.status_code, over.json()["error"]["code"]),
                (413, "FILE_TOO_LARGE"),
            )
        self.check_equal(
            "存储目录残留文件数",
            sum(item.is_file() for item in self.root.rglob("*")),
            0,
        )
        self.check_equal(
            "预检失败后的历史任务列表",
            (await self.client.get(f"{PREFIX}/jobs")).json()["items"],
            [],
        )

    async def test_timeout_and_registration_failure_release_files(self):
        """预检超时与登记失败回收"""

        async def slow_check(*args, **kwargs):
            await asyncio.sleep(10)

        with (
            patch("api.services.upload_service.run_process", side_effect=slow_check),
            patch.object(get_settings(), "check_timeout_seconds", 0.05),
        ):
            expired = await self.upload("book.txt", b"first chapter")
            self.check_equal(
                "预检超时",
                (expired.status_code, expired.json()["error"]["code"]),
                (503, "FILE_CHECK_TIMEOUT"),
            )

        with (
            patch.object(
                self.repos.uploads, "create", side_effect=RuntimeError("登记失败")
            ),
            self.assertRaises(RuntimeError) as raised,
        ):
            await self.upload("book.txt", b"first chapter")
        self.check_equal("上传登记失败时的异常消息", str(raised.exception), "登记失败")
        self.check_equal(
            "存储目录残留文件数",
            sum(item.is_file() for item in self.root.rglob("*")),
            0,
        )
