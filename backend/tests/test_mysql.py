#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor QiHao
# @contributor Banber84

"""使用临时 MySQL 库、独立 HTTP 服务进程与 Worker 验证持久化契约。"""

import json
import os
import socket
import subprocess
import sys
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from zipfile import ZipFile

import deepl
import httpx
import pymupdf
from defusedxml.ElementTree import fromstring
from pymysql import IntegrityError

from api.config import get_settings
from api.database import connect, transaction
from migrate import migrate
from tests.test_worker import FIXTURES, make_book_samples
from worker import queue
from worker.database_worker import run_claim
from worker.heartbeat import WorkerHeartbeat
from worker.maintenance import expire_uploads, orphans
from worker.parsers import Chapter, parse_book
from worker.translation import (
    TranslationError,
    deepl_translator,
    fixture_translator,
    pieces,
)

BACKEND = Path(__file__).resolve().parents[1]


@unittest.skipUnless(
    os.getenv("PL_TEST_MYSQL") == "1", "设置 PL_TEST_MYSQL=1 运行独立 MySQL 验收"
)
class DatabaseCase(unittest.TestCase):
    """每个用例创建专用数据库，结束时仅移除该库。"""

    def setUp(self):
        get_settings.cache_clear()
        db_name = "pl_test_" + uuid.uuid4().hex
        admin = self.enterContext(connect())
        with admin.cursor() as cur:
            cur.execute(f"CREATE DATABASE {db_name} CHARACTER SET utf8mb4")
        self.addCleanup(self.drop_database, admin, db_name)
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "MYSQL_DATABASE": db_name,
                    "STORAGE_ROOT": str(self.root),
                    "COOKIE_SECURE": "false",
                    "ALLOWED_ORIGIN": "",
                    "MONITOR_TOKEN": "",
                    "MAIL_MODE": "disabled",
                },
            )
        )
        get_settings.cache_clear()
        self.addCleanup(get_settings.cache_clear)

    @staticmethod
    def drop_database(admin, name):
        """清理本用例创建的随机数据库。"""
        with admin.cursor() as cur:
            cur.execute(f"DROP DATABASE {name}")


class DatabaseTests(DatabaseCase):
    """通过独立 HTTP 服务验收现有账号、任务及 Worker。"""

    def setUp(self):
        super().setUp()
        migrate()
        self.socket = self.enterContext(socket.socket())
        self.socket.bind(("127.0.0.1", 0))
        self.socket.listen()
        self.start_api()
        self.client = self.client_device()
        self.credentials = {"username": "Reader_01", "password": "Sample123"}
        self.answers = ["Book", "Place", "Hero"]
        self.auth(self.client, self.credentials)
        self.txt = (FIXTURES / "harbor.txt").read_bytes()
        self.mapping = json.loads((FIXTURES / "harbor-zh.json").read_bytes())

    def client_device(self):
        """建立独立 Cookie 容器。"""
        port = self.socket.getsockname()[1]
        return self.enterContext(
            httpx.Client(base_url=f"http://127.0.0.1:{port}/api/v1/", trust_env=False)
        )

    def start_api(self):
        """用已有监听套接字启动新 API 进程，以便在原地址验证重启。"""
        fd = self.socket.fileno()
        self.api = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "api.main:app",
                "--fd",
                str(fd),
                "--log-level",
                "error",
            ],
            cwd=BACKEND,
            pass_fds=(fd,),
        )
        self.addCleanup(self.stop_process, self.api)

    @staticmethod
    def stop_process(process):
        """等待本用例启动的子进程退出。"""
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)

    def auth(self, client, credentials):
        """注册并在指定设备登录。"""
        self.assertEqual(
            client.post("auth/register", json={**credentials, "answers": self.answers}).status_code, 201
        )
        self.assertEqual(client.post("auth/login", json=credentials).status_code, 200)

    def upload(self, name, data):
        """通过真实 HTTP 上传原书。"""
        reply = self.client.post("job-uploads", files={"file": (name, data)})
        self.assertEqual(reply.status_code, 201, reply.text)
        return reply.json()["upload_id"]

    def create(self, upload_id):
        """请求创建任务。"""
        return self.client.post("jobs", json={"upload_id": upload_id})

    def process_once(self):
        """在另一个进程中认领任务并使用离线译文处理。"""
        subprocess.run(
            [
                sys.executable,
                "-m",
                "worker.database_worker",
                "--once",
                "--translations",
                str(FIXTURES / "harbor-zh.json"),
            ],
            cwd=BACKEND,
            check=True,
            timeout=40,
        )

    def test_end_to_end(self):
        """三格式任务、并发受理、实际内容、双设备会话与服务重启。"""
        other = self.client_device()
        self.auth(other, {**self.credentials, "username": "reader_01"})
        self.assertEqual(
            self.client.post("auth/register", json={**self.credentials, "answers": self.answers}).status_code, 409
        )
        self.assertEqual(
            other.post(
                "auth/login", json={**self.credentials, "username": "Reader_01 "}
            ).status_code,
            401,
        )
        for name, data in (("bad.txt", b"\xff"), ("bad.epub", b"invalid")):
            self.assertEqual(
                self.client.post(
                    "job-uploads", files={"file": (name, data)}
                ).status_code,
                422,
            )
        with pymupdf.open() as blank:
            blank.new_page()
            self.assertEqual(
                self.client.post(
                    "job-uploads", files={"file": ("blank.pdf", blank.tobytes())}
                ).status_code,
                422,
            )
        self.assertEqual(self.client.get("jobs").json()["items"], [])
        chapters = parse_book(self.txt, ".txt", 65536)
        pdf, epub = make_book_samples(chapters, self.root)
        ids = []
        for fmt, data in (("txt", self.txt), ("epub", epub), ("pdf", pdf)):
            upload_id = self.upload(f"harbor.{fmt}", data)
            renamed = self.upload(f"renamed.{fmt}", data)
            with ThreadPoolExecutor(12) as pool:
                replies = list(pool.map(self.create, [upload_id, renamed] * 6))
            self.assertCountEqual([r.status_code for r in replies], [202] + [200] * 11)
            self.assertEqual(len({r.json()["job_id"] for r in replies}), 1)
            job_id = replies[0].json()["job_id"]
            ids.append(job_id)
            path = "jobs/" + job_id
            self.assertIsNone(self.client.get(path).json()["total_paragraphs"])
            self.assertEqual(self.client.get(path + "/preview").status_code, 409)
            self.process_once()
            detail = self.client.get(path).json()
            self.assertEqual(
                (
                    detail["status"],
                    detail["completed_paragraphs"],
                    detail["total_paragraphs"],
                ),
                ("succeeded", 9, 9),
                detail,
            )
            self.assertEqual(detail["download_formats"], ["epub", "pdf"])
            for n, chapter in enumerate(chapters, 1):
                preview = self.client.get(
                    path + "/preview", params={"chapter_order": n}
                ).json()
                pairs = [
                    (p["source_text"], p["target_text"]) for p in preview["paragraphs"]
                ]
                self.assertEqual(
                    pairs, [(s, self.mapping[s]) for s in chapter.paragraphs]
                )
                self.assertEqual(preview["total_paragraphs"], 3)
            self.assertEqual(
                self.client.get(path + "/preview?chapter_order=4").status_code, 404
            )
            self.assertEqual(
                self.client.get(path + "/preview?page=2&page_size=2").json()[
                    "paragraphs"
                ][0]["paragraph_order"],
                3,
            )
            book = self.client.get(path + "/download?format=epub")
            self.assertEqual(book.headers["content-type"], "application/epub+zip")
            with ZipFile(BytesIO(book.content)) as z:
                nav = fromstring(z.read("EPUB/nav.xhtml"))
                targets = [a.attrib["href"] for a in nav.findall(".//{*}a")]
                self.assertEqual(len(targets), 3)
                for ch, target in zip(chapters, targets, strict=True):
                    actual = [
                        p.text
                        for p in fromstring(z.read("EPUB/" + target)).findall(".//{*}p")
                    ]
                    self.assertEqual(
                        actual, [t for s in ch.paragraphs for t in (s, self.mapping[s])]
                    )
            book = self.client.get(path + "/download?format=pdf")
            with pymupdf.open(stream=book.content, filetype="pdf") as doc:
                text = "".join("".join(page.get_text().split()) for page in doc)
            expected = "".join(
                ch.title + "".join(s + self.mapping[s] for s in ch.paragraphs)
                for ch in chapters
            )
            self.assertEqual(text, "".join(expected.split()))
            for suffix in ("", "/preview", "/download?format=pdf"):
                self.assertEqual(other.get(path + suffix).status_code, 404)
            self.assertEqual(other.post(path + "/retry").status_code, 404)
        self.assertEqual(other.get("jobs").json()["items"], [])
        self.stop_process(self.api)
        migrate()
        self.start_api()
        self.assertEqual(self.client.get("auth/me").json()["username"], "Reader_01")
        device = self.client_device()
        self.assertEqual(
            device.post("auth/login", json=self.credentials).status_code, 200
        )
        self.assertEqual(self.client.post("auth/logout").status_code, 204)
        self.assertEqual(self.client.get("auth/me").status_code, 401)
        first = device.get("jobs?limit=1").json()
        rest = device.get("jobs", params={"cursor": first["next_cursor"]}).json()
        self.assertEqual((first["total"], rest["total"]), (len(ids), len(ids)))
        self.assertEqual(
            [r["job_id"] for r in first["items"] + rest["items"]], ids[::-1]
        )
        for fmt in ("epub", "pdf"):
            self.assertEqual(
                device.get(f"jobs/{ids[0]}/download?format={fmt}").status_code, 200
            )
        with transaction() as cur:
            cur.execute(
                "SELECT storage_key FROM job_artifacts WHERE job_id=%s AND format='pdf'",
                (ids[0],),
            )
            (self.root / cur.fetchone()["storage_key"]).unlink()
        self.assertEqual(
            device.get(f"jobs/{ids[0]}/download?format=pdf").status_code, 503
        )

    def test_recovery(self):
        """旧令牌被拒、同一任务续跑、翻译超时和单格式恢复。"""
        job_id = self.create(self.upload("harbor.txt", self.txt)).json()["job_id"]
        path = "jobs/" + job_id
        with ThreadPoolExecutor(2) as pool:
            claims = list(pool.map(lambda _: queue.claim_next(), range(2)))
        self.assertEqual(claims.count(None), 1)
        old = next(c for c in claims if c)
        chapters = parse_book(self.txt, ".txt", 65536)
        queue.save_chapters(old, chapters)
        with transaction() as cur:
            cur.execute(
                "UPDATE translation_jobs SET lease_expires_at=UTC_TIMESTAMP(6) WHERE id=%s",
                (job_id,),
            )
        queue.recover_expired()
        self.assertEqual(
            self.client.get(path).json()["error"]["code"], "WORKER_INTERRUPTED"
        )
        with ThreadPoolExecutor(2) as pool:
            replies = list(
                pool.map(lambda _: self.client.post(path + "/retry"), range(2))
            )
        self.assertCountEqual([r.status_code for r in replies], [202, 409])
        current = queue.claim_next()
        for action in (
            lambda: queue.renew(old),
            lambda: queue.save_translations(old, []),
            lambda: queue.register_artifact(old, "pdf", "old.pdf", 1, True),
        ):
            with self.assertRaises(queue.LeaseLost):
                action()
        translate = Mock(
            side_effect=[
                [self.mapping[s] for s in chapters[0].paragraphs],
                TranslationError("TRANSLATION_TIMEOUT", "模拟超时"),
            ]
        )
        with self.assertLogs("worker.database_worker", "ERROR"):
            run_claim(current, translate)
        detail = self.client.get(path).json()
        self.assertEqual(
            (detail["completed_paragraphs"], detail["error"]["code"]),
            (3, "TRANSLATION_TIMEOUT"),
        )
        self.client.post(path + "/retry").raise_for_status()
        remaining = Mock(side_effect=lambda parts: [self.mapping[s] for s in parts])
        with (
            patch(
                "worker.database_worker.export_pdf", side_effect=OSError("磁盘写入失败")
            ),
            self.assertLogs("worker.database_worker", "ERROR"),
        ):
            run_claim(queue.claim_next(), remaining)
        self.assertEqual(sum(len(call.args[0]) for call in remaining.call_args_list), 6)
        detail = self.client.get(path).json()
        self.assertEqual(
            (detail["error"]["code"], detail["download_formats"]), ("EXPORT_FAILED", [])
        )
        with transaction() as cur:
            cur.execute(
                "SELECT storage_key FROM job_artifacts WHERE job_id=%s", (job_id,)
            )
            key = cur.fetchone()["storage_key"]
        epub = self.root / key
        initial = epub.stat().st_mtime_ns
        self.client.post(path + "/retry").raise_for_status()
        self.process_once()
        self.assertEqual(self.client.get(path).json()["status"], "succeeded")
        self.assertEqual(epub.stat().st_mtime_ns, initial)
        self.assertEqual(
            self.client.get(path + "/download?format=epub").content, epub.read_bytes()
        )

    def test_translation_failure_recovery(self):
        """鉴权、额度及离线词典错误可区分，修复后手动续跑原任务。"""
        job_id = self.create(self.upload("harbor.txt", self.txt)).json()["job_id"]
        path = f"jobs/{job_id}"
        with patch("worker.translation.deepl.DeepLClient") as client:
            online = deepl_translator("mock")
            client.return_value.translate_text.side_effect = [
                deepl.AuthorizationException("sensitive-detail"),
                deepl.QuotaExceededException("sensitive-detail"),
            ]
            for translate, code, hint in [
                (online, "TRANSLATION_AUTH_FAILED", "密钥"),
                (online, "TRANSLATION_QUOTA_EXCEEDED", "额度"),
                (fixture_translator(b"{}"), "FIXTURE_TRANSLATION_MISSING", "离线词典"),
            ]:
                with self.assertLogs("worker.database_worker", "ERROR") as log:
                    run_claim(queue.claim_next(), translate)
                self.assertIn(code, log.output[0])
                self.assertNotIn("sensitive-detail", "".join(log.output))
                detail = self.client.get(path).json()
                self.assertEqual(detail["status"], "failed")
                error = detail["error"]
                self.assertEqual(error["code"], code)
                self.assertIn(hint, error["message"])
                self.assertNotIn("sensitive-detail", error["message"])
                self.assertTrue(error["retryable"])
                self.assertIsNone(queue.claim_next())
                retry = self.client.post(path + "/retry")
                self.assertEqual(retry.status_code, 202)
                self.assertEqual(retry.json()["job_id"], job_id)
            self.assertEqual(client.return_value.translate_text.call_count, 2)
        self.process_once()
        self.assertEqual(self.client.get(path).json()["status"], "succeeded")

    def test_split_paragraph_and_renewal(self):
        """慢批次运行期间续租，跨批失败的长段仅在重组完整后计入进度。"""
        short = "Harbor."
        long = " ".join(f"Sentence {n}." for n in range(15))
        job_id = self.create(
            self.upload("split.txt", f"{short}\n\n{long}".encode())
        ).json()["job_id"]
        path = "jobs/" + job_id
        with (
            patch("worker.translation.MAX_PIECE_CHARS", 24),
            patch("worker.translation.MAX_BATCH_ITEMS", 1),
            patch.object(get_settings(), "worker_lease_seconds", 3),
        ):

            def translate_slowly(batch):
                if batch == [short]:
                    time.sleep(3.3)
                    queue.recover_expired()
                return ["译" + part for part in batch]

            count = 0

            def interrupt(batch):
                nonlocal count
                count += 1
                if count == 3:
                    raise TranslationError("TRANSLATION_TIMEOUT", "模拟中断")
                return translate_slowly(batch)

            with self.assertLogs("worker.database_worker", "ERROR"):
                run_claim(queue.claim_next(), interrupt)
            detail = self.client.get(path).json()
            self.assertEqual(
                (detail["completed_paragraphs"], detail["total_paragraphs"]), (1, 2)
            )
            self.assertEqual(detail["error"]["code"], "TRANSLATION_TIMEOUT")
            self.client.post(path + "/retry").raise_for_status()
            retry = Mock(side_effect=lambda batch: ["译" + text for text in batch])
            run_claim(queue.claim_next(), retry)
            self.assertNotIn(
                short, [part for call in retry.call_args_list for part in call.args[0]]
            )
            pairs = self.client.get(path + "/preview").json()["paragraphs"]
            self.assertEqual(
                [p["target_text"] for p in pairs],
                ["译" + short, "".join(("译" if any(c.isalpha() for c in part) else "") + part
                                     for part in pieces(long))],
            )

    def test_large_paragraph(self):
        """单段超过 16 MiB 的原书仍在 20 MiB 上传预算内，可完整存储。"""
        source = "a" * (16 * 1024 * 1024 + 1)
        upload_id = self.upload("long.txt", source.encode())
        job_id = self.create(upload_id).json()["job_id"]
        claim = queue.claim_next()
        self.assertEqual(claim.id, job_id)
        queue.save_chapters(claim, [Chapter(title="长段测试", paragraphs=[source])])
        with transaction() as cur:
            cur.execute(
                "SELECT id, OCTET_LENGTH(source_text) AS size FROM job_paragraphs"
            )
            row = cur.fetchone()
        self.assertEqual(row["size"], len(source))
        queue.save_translations(claim, [(row["id"], source)])
        self.assertEqual(
            self.client.get("jobs/" + job_id).json()["completed_paragraphs"], 1
        )

    def test_password_recovery(self):
        """持久化冷却能挡住并发重试，成功修改仅撤销本账号会话。"""
        name = self.credentials["username"]
        second = self.client_device()
        self.assertEqual(second.post("auth/login", json=self.credentials).status_code, 200)
        other = self.client_device()
        self.auth(other, {**self.credentials, "username": "OtherUser"})
        body = {"username": name, "new_password": "Recovered123", "answers": self.answers}
        wrong = {**body, "answers": ["Wrong", "Place", "Hero"]}
        with ThreadPoolExecutor(max_workers=6) as pool:
            replies = list(pool.map(lambda _: self.client.post("auth/reset-password", json=wrong), range(6)))
        self.assertTrue(all(reply.status_code == 400 for reply in replies))
        self.assertEqual(self.client.post("auth/reset-password", json=body).status_code, 400)
        with transaction() as cur:
            cur.execute("""SELECT user_id,answers_hash,failures,blocked_until FROM account_recovery r
                           JOIN users u ON u.id=r.user_id WHERE u.username=%s""", (name,))
            row = cur.fetchone()
            self.assertEqual(row["failures"], 5)
            self.assertIsNotNone(row["blocked_until"])
            self.assertTrue(row["answers_hash"].startswith("$argon2id$"))
            cur.execute("UPDATE account_recovery SET blocked_until=UTC_TIMESTAMP(6) WHERE user_id=%s",
                        (row["user_id"],))
        self.assertEqual(self.client.post("auth/reset-password", json=body).status_code, 204)
        for device in (self.client, second):
            self.assertEqual(device.get("auth/me").status_code, 401)
        self.assertEqual(other.get("auth/me").status_code, 200)
        self.assertEqual(self.client.post("auth/login", json=self.credentials).status_code, 401)
        self.assertEqual(self.client.post("auth/login", json={
            "username": name, "password": body["new_password"],
        }).status_code, 200)

    def test_account_management(self):
        """跨设备验证资料、改密、密码确认注销和文件归属。"""
        guest = self.client_device()
        peer = self.client_device()
        other = self.client_device()
        other_credentials = {**self.credentials, "username": "OtherReader"}
        self.auth(other, other_credentials)
        peer.post("auth/login", json=self.credentials).raise_for_status()
        profile = {"nickname": "  北叶  ", "bio": "喜欢双语阅读。"}
        self.assertEqual(guest.put("auth/me/profile", json=profile).status_code, 401)
        self.assertEqual(self.client.put("auth/me/profile", json={**profile, "bio": "x" * 301}).status_code, 422)
        self.client.put("auth/me/profile", json=profile).raise_for_status()
        self.assertEqual(peer.get("auth/me").json()["nickname"], "北叶")
        self.assertEqual(other.get("auth/me").json()["bio"], "")
        account_id = peer.get("auth/me").json()["user_id"]
        body = {"answers": self.answers, "new_password": "Page123", "username": other_credentials["username"]}
        self.assertEqual(self.client.post("auth/me/password", json={**body, "answers": ["X"] * 3}).status_code, 400)
        self.assertEqual(peer.get("auth/me").status_code, 200)
        self.assertEqual(self.client.post("auth/me/password", json=body).status_code, 204)
        self.assertEqual(peer.get("auth/me").status_code, 401)
        self.assertEqual(self.client.post("auth/login", json=self.credentials).status_code, 401)
        credentials = {**self.credentials, "password": body["new_password"]}
        self.assertEqual(self.client.post("auth/login", json=credentials).json()["bio"], profile["bio"])
        peer.post("auth/login", json=credentials).raise_for_status()
        job_id = self.create(self.upload("book.txt", self.txt)).json()["job_id"]
        self.process_once()
        self.upload("unused.txt", self.txt)
        other_upload = other.post("job-uploads", files={"file": ("other.txt", self.txt)}).json()["upload_id"]
        other_job = other.post("jobs", json={"upload_id": other_upload}).json()["job_id"]
        upload_dir = self.root / "uploads" / account_id
        artifact_dir = self.root / "artifacts" / job_id
        self.assertTrue(list(artifact_dir.rglob("*.epub")))
        self.assertTrue(list(artifact_dir.rglob("*.pdf")))
        self.assertEqual(self.client.request("DELETE", "auth/me", json={"password": "wrong"}).json()
                         ["error"]["code"], "INVALID_CURRENT_PASSWORD")
        self.assertEqual(peer.get("jobs/" + job_id).status_code, 200)
        self.assertTrue(list(upload_dir.glob("*.txt")))
        self.assertEqual(self.client.request("DELETE", "auth/me", json={"password": credentials["password"]}).status_code, 204)
        self.assertFalse(artifact_dir.exists())
        self.assertFalse(list(upload_dir.glob("*.txt")))
        self.assertEqual(peer.get("auth/me").status_code, 401)
        self.assertEqual(self.client.post("auth/login", json=credentials).status_code, 401)
        self.assertEqual(other.get("jobs/" + other_job).status_code, 200)
        self.assertTrue(list(self.root.rglob(other_upload + ".txt")))
        self.auth(self.client, self.credentials)
        self.assertNotEqual(self.client.get("auth/me").json()["user_id"], account_id)
        self.assertEqual(self.client.get("auth/me").json()["nickname"], "")
        self.assertEqual(self.client.get("jobs").json()["items"], [])

    def test_reading_progress(self):
        """两台设备续读同一本书，拒绝跨账号、越界与过期写入。"""
        job_id = self.create(self.upload("book.txt", self.txt)).json()["job_id"]
        path = f"jobs/{job_id}/reading-progress"
        position = dict(chapter_order=2, paragraph_order=3, language="zh", version=0)
        device = self.client_device()
        self.assertEqual(device.get(path).status_code, 401)
        self.assertEqual(device.put(path, json=position).status_code, 401)
        device.post("auth/login", json=self.credentials).raise_for_status()
        self.assertEqual(device.get(path).status_code, 409)
        self.assertEqual(device.put(path, json=position).status_code, 409)
        self.process_once()
        migrate()
        self.assertIsNone(device.get(path).json())
        for invalid in [
            {"chapter_order": 4}, {"paragraph_order": 4}, {"language": "fr"},
            {"version": -1}, {"paragraph_order": True}, {"user_id": 2},
        ]:
            self.assertEqual(device.put(path, json=position | invalid).status_code, 422)
        saved = self.client.put(path, json=position).raise_for_status().json()
        self.assertEqual(saved["version"], 1)
        self.assertTrue(saved["updated_at"].endswith("Z"))
        self.assertEqual(device.get(path).json(), saved)
        other = self.client_device()
        self.auth(other, {**self.credentials, "username": "OtherReader"})
        self.assertEqual(other.get(path).status_code, 404)
        self.assertEqual(other.put(path, json=position).status_code, 404)
        stale = device.put(path, json=position)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["error"]["code"], "READING_PROGRESS_CONFLICT")

        def update(client, chapter):
            return client.put(path, json=position | {"chapter_order": chapter, "version": 1})

        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(update, [self.client, device], [1, 3]))
        self.assertCountEqual([r.status_code for r in replies], [200, 409])
        latest = next(r.json() for r in replies if r.status_code == 200)
        self.assertEqual(latest["version"], 2)
        self.stop_process(self.api)
        self.start_api()
        self.assertEqual(self.client.get(path).json(), latest)
        self.assertEqual(self.client.delete(f"jobs/{job_id}").status_code, 204)
        self.assertEqual(device.get(path).status_code, 404)
        with transaction() as cur:
            cur.execute("SELECT job_id FROM reading_progress")
            self.assertFalse(cur.fetchall())

    def test_admin_monitor(self):
        """验证关闭监控、独立鉴权、队列统计、过期租约与本机命令行。"""
        path = "admin/monitor"
        self.assertEqual(self.client.get(path).status_code, 404)
        self.stop_process(self.api)
        token = uuid.uuid4().hex
        self.enterContext(patch.dict(os.environ, {"MONITOR_TOKEN": token}))
        self.start_api()
        headers = {"Authorization": f"Bearer {token}"}
        for options in [{}, {"headers": {"Authorization": "Bearer wrong"}}, {"params": {"token": token}}]:
            self.assertEqual(self.client.get(path, **options).status_code, 401)
        admin = self.client_device()
        empty = admin.get(path, headers=headers).raise_for_status()
        self.assertEqual(empty.headers["cache-control"], "no-store")
        self.assertEqual(empty.json()["workers"], [])
        self.assertIsNone(empty.json()["queue"]["oldest_pending_seconds"])

        completed = self.create(self.upload("private-title.txt", self.txt)).json()["job_id"]
        self.process_once()
        self.create(self.upload("failed.txt", b"Failure.")).raise_for_status()
        queue.fail(queue.claim_next(), "TRANSLATION_AUTH_FAILED", True)
        self.create(self.upload("running.txt", b"Running.")).raise_for_status()
        claim = queue.claim_next()
        self.create(self.upload("pending.txt", b"Pending.")).raise_for_status()
        with transaction() as cur:
            cur.execute(
                "UPDATE translation_jobs SET lease_expires_at=UTC_TIMESTAMP(6) WHERE id=%s",
                (claim.id,),
            )
            cur.execute(
                """INSERT INTO worker_heartbeats
                   (worker_id,translation_mode,state,last_seen_at) VALUES
                   (UUID(),'deepl','busy',UTC_TIMESTAMP(6)-INTERVAL 31 SECOND),
                   (UUID(),'deepl','idle',UTC_TIMESTAMP(6)-INTERVAL 2 DAY)"""
            )
        result = admin.get(path, headers=headers).raise_for_status()
        for private in (token, self.credentials["username"], completed, claim.id, "private-title", "Running."):
            self.assertNotIn(private, result.text)
        data = result.json()
        self.assertCountEqual([r["state"] for r in data["workers"]], ["stopped", "offline"])
        self.assertGreater(data["artifact_bytes"], 0)
        self.assertGreater(data["upload_bytes"], len(self.txt))
        self.assertEqual(data["failures"], {"TRANSLATION_AUTH_FAILED": 1})
        for field in ("pending", "running", "succeeded", "failed", "parsing", "expired_leases", "retryable"):
            self.assertEqual(data["queue"][field], 1, field)
        self.assertGreaterEqual(data["queue"]["oldest_pending_seconds"], 0)
        command = [sys.executable, "-m", "api.monitor", "--port", str(self.socket.getsockname()[1])]
        for value, code in [(token, 0), ("wrong", 1)]:
            cli = subprocess.run(
                command, cwd=BACKEND, env={**os.environ, "MONITOR_TOKEN": value},
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(cli.returncode, code, cli.stderr)
            self.assertNotIn(token, cli.stdout + cli.stderr)
            if code == 0:
                for label in ("心跳超时", "TRANSLATION_AUTH_FAILED", "租约过期", "已停止"):
                    self.assertIn(label, cli.stdout)

    def test_worker_heartbeat(self):
        """空闲、处理、恢复空闲与正常停止时上报状态，清理旧进程心跳。"""
        with transaction() as cur:
            cur.execute(
                """INSERT INTO worker_heartbeats
                   (worker_id,translation_mode,state,last_seen_at)
                   VALUES (UUID(),'fixture','busy',UTC_TIMESTAMP(6)-INTERVAL 2 DAY)"""
            )

        def wait_for(state):
            for _ in range(100):
                with transaction() as cur:
                    cur.execute("SELECT state,last_run_ms FROM worker_heartbeats")
                    rows = cur.fetchall()
                if len(rows) == 1 and rows[0]["state"] == state:
                    return rows[0]
                time.sleep(0.02)
            self.fail(f"未等到状态 {state}")

        with WorkerHeartbeat("fixture") as worker:
            self.assertIsNone(wait_for("idle")["last_run_ms"])
            worker.update("busy")
            wait_for("busy")
            worker.update("idle")
            self.assertIsNotNone(wait_for("idle")["last_run_ms"])
        wait_for("stopped")

    def test_schema(self):
        """核对业务表、注释、章段唯一键和任务扫描所需的复合索引。"""
        with transaction() as cur:
            cur.execute("""SELECT table_name AS name,table_comment AS note FROM information_schema.tables
                           WHERE table_schema=DATABASE()""")
            tables = {row["name"]: row["note"] for row in cur.fetchall()}
            self.assertEqual(
                set(tables),
                {
                    "users",
                    "user_sessions",
                    "account_recovery",
                    "account_profiles",
                    "user_emails",
                    "email_verifications",
                    "email_send_limits",
                    "job_uploads",
                    "upload_digests",
                    "translation_jobs",
                    "job_chapters",
                    "job_paragraphs",
                    "job_artifacts",
                    "reading_progress",
                    "worker_heartbeats",
                    "schema_migrations",
                },
            )
            self.assertTrue(all(tables.values()))
            cur.execute("""SELECT column_name FROM information_schema.columns
                           WHERE table_schema=DATABASE() AND column_comment=''""")
            self.assertFalse(cur.fetchall())
            cur.execute("""SELECT table_name AS tbl,non_unique AS non_unique_key,
                                  GROUP_CONCAT(column_name ORDER BY seq_in_index) AS cols
                           FROM information_schema.statistics WHERE table_schema=DATABASE()
                           GROUP BY table_name,index_name,non_unique""")
            indexes = {
                (r["tbl"], r["non_unique_key"], r["cols"]) for r in cur.fetchall()
            }
            self.assertTrue(
                {
                    ("job_chapters", 0, "job_id,chapter_order"),
                    ("user_emails", 0, "normalized_email"),
                    ("email_verifications", 0, "user_id,purpose"),
                    ("job_paragraphs", 0, "chapter_id,paragraph_order"),
                    ("job_artifacts", 0, "job_id,format"),
                    ("job_uploads", 0, "id,user_id"),
                    ("translation_jobs", 0, "upload_id"),
                    ("translation_jobs", 1, "user_id,created_at,id"),
                    ("translation_jobs", 1, "status,created_at,id"),
                    ("translation_jobs", 1, "status,lease_expires_at"),
                }.issubset(indexes)
            )

    def test_delete_job(self):
        """删除单个任务并清理文件，隔离其他账号，禁止旧租约继续写入。"""
        upload = self.upload("original.txt", self.txt)
        job_id = self.create(upload).json()["job_id"]
        path = "jobs/" + job_id
        self.process_once()
        other = self.client_device()
        self.assertEqual(other.delete(path).status_code, 401)
        self.auth(other, {**self.credentials, "username": "OtherReader"})
        self.assertEqual(other.delete(path).json()["error"]["code"], "JOB_NOT_FOUND")
        self.assertEqual(self.client.get(path + "/download?format=pdf").status_code, 200)
        keep = self.create(self.upload("keep.txt", b"A different story.")).json()["job_id"]
        first = self.client.get("jobs?limit=1").json()
        self.assertEqual(first["total"], 2)
        cursor = {"cursor": first["next_cursor"]}
        self.assertEqual(other.get("jobs", params=cursor).json()["total"], 0)
        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(self.client.delete, [path, path]))
        self.assertCountEqual([r.status_code for r in replies], [204, 404])
        self.assertEqual([j["job_id"] for j in self.client.get("jobs").json()["items"]], [keep])
        rest = self.client.get("jobs", params=cursor).json()
        self.assertEqual((rest["items"], rest["total"]), ([], 1))
        for endpoint in (path, path + "/preview", path + "/download?format=pdf"):
            self.assertEqual(self.client.get(endpoint).status_code, 404)
        self.assertEqual(self.client.post(path + "/retry").status_code, 404)
        self.assertFalse((self.root / "artifacts" / job_id).exists())
        self.assertFalse(list(self.root.rglob(upload + ".txt")))
        self.assertEqual(self.create(upload).status_code, 404)
        fresh = self.create(self.upload("renamed.txt", self.txt))
        self.assertEqual(fresh.status_code, 202)
        self.assertNotEqual(fresh.json()["job_id"], job_id)

        claim = queue.claim_next()
        self.assertEqual(claim.id, keep)
        self.assertEqual(self.client.delete("jobs/" + keep).status_code, 204)
        with self.assertRaises(queue.LeaseLost):
            queue.save_translations(claim, [])
        with self.assertLogs("worker.database_worker", "INFO"):
            run_claim(claim, Mock(side_effect=AssertionError("不应重新翻译")))
        self.assertEqual(self.client.get("jobs/" + keep).status_code, 404)

    def test_delete_between_translation_batches(self):
        """同一段过滤出 51 个片段，第一批送译时删除任务，阻止第二批。"""
        parts = [f"English{i}" for i in range(51)]
        upload = self.upload("mixed.txt", "中".join(parts).encode())
        job_id = self.create(upload).json()["job_id"]
        path = f"jobs/{job_id}"
        requests = []
        deleted = []

        def translate(batch):
            requests.append(batch)
            if len(requests) == 1:
                deleted.append(self.client.delete(path).status_code)
            return ["译文"] * len(batch)

        with self.assertLogs("worker.database_worker", "INFO"):
            run_claim(queue.claim_next(), translate)
        self.assertEqual(deleted, [204])
        self.assertEqual([len(batch) for batch in requests], [50])
        self.assertEqual(requests[0], parts[:50])
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertFalse((self.root / "artifacts" / job_id).exists())

    def test_delete_during_translation_backoff(self):
        """限流等待期间删除任务，重试前校验租约并停止请求。"""
        job_id = self.create(self.upload("harbor.txt", self.txt)).json()["job_id"]
        path = f"jobs/{job_id}"
        with (
            patch("worker.translation.deepl.DeepLClient") as client,
            patch("worker.translation.sleep") as wait,
            self.assertLogs("worker.database_worker", "INFO"),
        ):
            send = client.return_value.translate_text
            send.side_effect = deepl.TooManyRequestsException("模拟限流")
            wait.side_effect = lambda _: self.client.delete(path).raise_for_status()
            run_claim(queue.claim_next(), deepl_translator("mock"))
        wait.assert_called_once()
        send.assert_called_once()
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertIsNone(queue.claim_next())

    def test_legacy_digest(self):
        """补录升级前原书，改名重传后复用已有任务。"""
        upload = self.upload("original.txt", self.txt)
        job = self.create(upload).json()["job_id"]
        with transaction() as cur:
            cur.execute("DELETE FROM upload_digests WHERE upload_id=%s", (upload,))
        migrate()
        duplicate = self.create(self.upload("copy.txt", self.txt))
        self.assertEqual((duplicate.status_code, duplicate.json()["job_id"]), (200, job))

    def test_constraints_and_cleanup(self):
        """到期清理与确认并发、外键归属和提交不明后的孤立文件核对。"""
        used, unused = [self.upload("book.txt", self.txt) for _ in range(2)]
        job_id = self.create(used).json()["job_id"]
        with transaction() as cur:
            cur.execute("UPDATE job_uploads SET expires_at=UTC_TIMESTAMP(6)")
            cur.execute("SELECT id,source_storage_key FROM job_uploads")
            keys = {
                r["id"]: self.root / r["source_storage_key"] for r in cur.fetchall()
            }
        with ThreadPoolExecutor(2) as pool:
            cleanup = pool.submit(expire_uploads)
            duplicate = pool.submit(self.create, used)
            self.assertEqual(cleanup.result(), 1)
            self.assertEqual(duplicate.result().json()["job_id"], job_id)
        self.assertEqual(self.create(unused).status_code, 404)
        self.assertTrue(keys[used].exists())
        self.assertFalse(keys[unused].exists())
        fake = keys[used].with_name("orphan.txt")
        fake.touch()
        self.assertEqual(list(orphans(self.root)), [fake])
        other = self.client_device()
        self.auth(other, {**self.credentials, "username": "Other"})
        foreign_upload = self.upload("other.txt", self.txt)
        self.assertEqual(
            other.post("jobs", json={"upload_id": foreign_upload}).status_code, 404
        )
        with self.assertRaises(IntegrityError), transaction() as cur:
            cur.execute(
                """INSERT INTO translation_jobs (id,user_id,upload_id,source_lang,target_lang)
                           SELECT %s,id,%s,'en','zh' FROM users WHERE username='Other'""",
                (str(uuid.uuid4()), foreign_upload),
            )
