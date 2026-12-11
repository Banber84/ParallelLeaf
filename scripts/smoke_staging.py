#!/usr/bin/env python3
# -*- coding:utf-8 -*-

# @contributor Banber84

"""经 Web 入口验证测试环境的登录、样书翻译和双格式下载。"""

import argparse
import json
import secrets
import time
from http.cookiejar import CookieJar
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener
from zipfile import BadZipFile, ZipFile


class TestSession:
    """为样书验收保留一次登录会话。"""

    def __init__(self, origin):
        self.origin = origin.rstrip("/")
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def request(self, path, status, *, body=None, content_type=None):
        """发送请求并返回响应正文，HTTP 状态不符时终止验收。"""
        headers = {}
        if body is not None:
            headers["Origin"] = self.origin
            headers["Content-Type"] = content_type
        request = Request(self.origin + path, data=body, headers=headers)
        try:
            with self.opener.open(request, timeout=20) as response:
                if response.status != status:
                    raise RuntimeError(f"{path} 返回 HTTP {response.status}，预期 {status}")
                return response.read()
        except HTTPError as error:
            raise RuntimeError(f"{path} 返回 HTTP {error.code}，预期 {status}") from error

    def post(self, path, status, payload):
        """发送 JSON 写请求并读取返回的对象。"""
        body = self.request(
            "/api/v1" + path,
            status,
            body=json.dumps(payload).encode(),
            content_type="application/json",
        )
        return json.loads(body)

    def upload(self, sample):
        """按上传预检接口的 multipart 契约提交内置 TXT 样书。"""
        boundary = secrets.token_hex(16)
        prefix = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="harbor.txt"\r\n'
            "Content-Type: text/plain\r\n\r\n"
        ).encode()
        body = prefix + sample.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        result = self.request(
            "/api/v1/job-uploads",
            201,
            body=body,
            content_type=f"multipart/form-data; boundary={boundary}",
        )
        return json.loads(result)["upload_id"]


def check_sample(origin, sample):
    """确认固定样书生成了可读取的双语预览、EPUB 和 PDF。"""
    session = TestSession(origin)
    if b'<div id="app">' not in session.request("/", 200):
        raise RuntimeError("Web 入口未提供 Vue 页面")

    credentials = {
        "username": "CI_" + secrets.token_hex(8),
        "password": "Smoke1_" + secrets.token_hex(12),
    }
    session.post("/auth/register", 201, {**credentials, "answers": [secrets.token_hex(12) for _ in range(3)]})
    session.post("/auth/login", 200, credentials)
    upload_id = session.upload(sample)
    job_id = session.post("/jobs", 202, {"upload_id": upload_id})["job_id"]
    job_path = f"/api/v1/jobs/{job_id}"
    print(f"已创建样书任务 {job_id}", flush=True)

    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        job = json.loads(session.request(job_path, 200))
        if job["status"] == "succeeded":
            break
        if job["status"] == "failed":
            raise RuntimeError(f"样书任务失败，错误码为 {job['error']['code']}")
        time.sleep(2)
    else:
        raise RuntimeError("样书任务在 120 秒内未完成")

    preview = json.loads(session.request(job_path + "/preview", 200))
    paragraphs = preview["paragraphs"]
    if not paragraphs or not all(
        item["source_text"] and item["target_text"] for item in paragraphs
    ):
        raise RuntimeError("双语预览缺少原文或译文")

    epub = session.request(job_path + "/download?format=epub", 200)
    with ZipFile(BytesIO(epub)) as book:
        if book.read("mimetype") != b"application/epub+zip" or book.testzip():
            raise RuntimeError("下载的 EPUB 损坏")
    pdf = session.request(job_path + "/download?format=pdf", 200)
    if not pdf.startswith(b"%PDF-") or not pdf.rstrip().endswith(b"%%EOF"):
        raise RuntimeError("下载的 PDF 不完整")
    print("样书验收通过：登录、上传、双语预览、EPUB 和 PDF。")


def main():
    """从部署命令读取站点地址和样书路径。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("sample", type=Path)
    args = parser.parse_args()
    try:
        check_sample(args.origin, args.sample)
    except (RuntimeError, URLError, OSError, ValueError, KeyError, BadZipFile) as error:
        parser.exit(1, f"样书验收失败：{error}\n")


if __name__ == "__main__":
    main()
