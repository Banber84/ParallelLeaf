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
        self.credentials = {"username": "Reader_01", "password": "Sample123"}
        for action, status in [("register", 201), ("login", 200)]:
            response = await self.client.post(
                f"{PREFIX}/auth/{action}", json=self.credentials
            )
            self.assertEqual(response.status_code, status)

    async def upload(self, name, data):
        """通过 multipart 接口提交样本。"""
        return await self.client.post(
            f"{PREFIX}/job-uploads", files={"file": (name, data)}
        )

    async def new_upload(self):
        """创建可用于任务接口的有效 TXT 上传。"""
        result = await self.upload("sample.txt", b"Chapter one")
        self.assertEqual(result.status_code, 201, result.text)
        return result.json()["upload_id"]

    async def test_concurrent_jobs_and_expiry(self):
        upload_id = await self.new_upload()
        body = {"upload_id": upload_id}
        replies = await asyncio.gather(
            *(self.client.post(f"{PREFIX}/jobs", json=body) for _ in range(12))
        )
        self.assertCountEqual([r.status_code for r in replies], [202] + [200] * 11)
        self.assertEqual(len({r.json()["job_id"] for r in replies}), 1)
        expired = datetime.now(UTC) - timedelta(seconds=1)
        self.repos.uploads.get(upload_id, 1).expires_at = expired
        repeated = await self.client.post(f"{PREFIX}/jobs", json=body)
        self.assertEqual(
            (repeated.status_code, repeated.json()), (200, replies[0].json())
        )
        unused = await self.new_upload()
        self.repos.uploads.get(unused, 1).expires_at = expired
        refused = await self.client.post(f"{PREFIX}/jobs", json={"upload_id": unused})
        self.assertEqual(refused.status_code, 404)
        self.assertEqual(refused.json()["error"]["code"], "UPLOAD_NOT_FOUND")

    async def test_pagination_and_accounts(self):
        ids = []
        for _ in range(2):
            result = await self.client.post(
                f"{PREFIX}/jobs", json={"upload_id": await self.new_upload()}
            )
            ids.append(result.json()["job_id"])
        first = (await self.client.get(f"{PREFIX}/jobs", params={"limit": 1})).json()
        second = (
            await self.client.get(
                f"{PREFIX}/jobs", params={"cursor": first["next_cursor"]}
            )
        ).json()
        self.assertEqual(
            [first["items"][0]["job_id"], second["items"][0]["job_id"]], ids[::-1]
        )
        self.assertIsNone(second["next_cursor"])
        naive = json.dumps({"c": "2026-01-01", "id": ids[0]}).encode()
        for cursor in ["truncated", base64.urlsafe_b64encode(naive).decode()]:
            bad = await self.client.get(f"{PREFIX}/jobs", params={"cursor": cursor})
            self.assertEqual(
                (bad.status_code, bad.json()["error"]["code"]), (422, "INVALID_REQUEST")
            )

        other = {**self.credentials, "username": "reader_01"}
        self.assertEqual(
            (await self.client.post(f"{PREFIX}/auth/register", json=other)).status_code,
            201,
        )
        await self.client.post(f"{PREFIX}/auth/login", json=other)
        self.assertEqual((await self.client.get(f"{PREFIX}/jobs")).json()["items"], [])
        for suffix in ["", "/preview", "/download?format=epub"]:
            response = await self.client.get(f"{PREFIX}/jobs/{ids[0]}{suffix}")
            self.assertEqual(response.status_code, 404)

    async def test_origin_and_password(self):
        hashed = self.repos.users.get_by_username("Reader_01").password_hash
        self.assertTrue(hashed.startswith("$argon2id$"))
        bad = await self.client.post(
            f"{PREFIX}/auth/login", json={**self.credentials, "password": "wrong"}
        )
        self.assertEqual(bad.status_code, 401)
        refused = await self.client.post(
            f"{PREFIX}/auth/logout", headers={"Origin": "http://other.test"}
        )
        self.assertEqual(
            (refused.status_code, refused.json()["error"]["code"]),
            (403, "ORIGIN_NOT_ALLOWED"),
        )
        self.assertEqual((await self.client.get(f"{PREFIX}/auth/me")).status_code, 200)
        self.assertEqual(
            (await self.client.post(f"{PREFIX}/auth/logout")).status_code, 204
        )

    async def test_valid_files_are_published_intact(self):
        pdf = PdfWriter()
        pdf.add_blank_page(100, 100)
        pdf.append(str(SAMPLES / "harbor.pdf"))
        buffer = BytesIO()
        pdf.write(buffer)
        for name, data in [
            ("sample.TXT", "第一章".encode("utf-8-sig")),
            ("sample.pdf", buffer.getvalue()),
            ("sample.epub", (SAMPLES / "harbor.epub").read_bytes()),
        ]:
            with self.subTest(name=name):
                result = await self.upload(name, data)
                self.assertEqual(result.status_code, 201, result.text)
                record = self.repos.uploads.get(result.json()["upload_id"], 1)
                self.assertEqual(
                    (self.root / record.source_storage_key).read_bytes(), data
                )
                self.assertEqual(record.size_bytes, len(data))

    async def test_rejected_files_are_cleaned_up(self):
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
        for name, data, code in [
            ("sample.txt", b"A" * 65536 + b"\xff", "TXT_INVALID_ENCODING"),
            ("sample.txt", b"hello\x00", "TXT_INVALID_ENCODING"),
            ("sample.txt", b" \n", "EMPTY_BOOK"),
            ("sample.epub", b"invalid", "INVALID_SOURCE_FILE"),
            ("sample.epub", broken_spine.getvalue(), "INVALID_SOURCE_FILE"),
            ("sample.pdf", blank.getvalue(), "PDF_NO_TEXT_LAYER"),
            ("sample.txt", blank.getvalue(), "INVALID_SOURCE_FILE"),
            ("sample.pdf", encrypted.getvalue(), "PDF_PASSWORD_REQUIRED"),
        ]:
            with self.subTest(name=name, code=code):
                result = await self.upload(name, data)
                self.assertEqual(
                    (result.status_code, result.json()["error"]["code"]), (422, code)
                )
        with patch.object(get_settings(), "max_epub_expanded_bytes", 10):
            over = await self.upload(
                "book.epub", (SAMPLES / "harbor.epub").read_bytes()
            )
            self.assertEqual(
                (over.status_code, over.json()["error"]["code"]),
                (503, "FILE_CHECK_TIMEOUT"),
            )
        with patch.object(get_settings(), "max_upload_bytes", 4):
            over = await self.upload("book.txt", b"first chapter")
            self.assertEqual(
                (over.status_code, over.json()["error"]["code"]),
                (413, "FILE_TOO_LARGE"),
            )
        self.assertFalse(any(item.is_file() for item in self.root.rglob("*")))
        self.assertEqual((await self.client.get(f"{PREFIX}/jobs")).json()["items"], [])

    async def test_timeout_and_registration_failure_release_files(self):
        async def slow_check(*args, **kwargs):
            await asyncio.sleep(10)

        with (
            patch("api.services.upload_service.run_process", side_effect=slow_check),
            patch.object(get_settings(), "check_timeout_seconds", 0.05),
        ):
            expired = await self.upload("book.txt", b"first chapter")
            self.assertEqual(
                (expired.status_code, expired.json()["error"]["code"]),
                (503, "FILE_CHECK_TIMEOUT"),
            )

        with (
            patch.object(
                self.repos.uploads, "create", side_effect=RuntimeError("登记失败")
            ),
            self.assertRaisesRegex(RuntimeError, "登记失败"),
        ):
            await self.upload("book.txt", b"first chapter")
        self.assertFalse(any(item.is_file() for item in self.root.rglob("*")))
