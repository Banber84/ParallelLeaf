#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""流式保存原书，通过预检后发布文件并登记上传记录。"""

import hashlib
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import BinaryIO

from anyio import CapacityLimiter, fail_after, run_process, to_thread
from fastapi import UploadFile

from api.config import Settings
from api.database import CommitUncertain
from api.errors import ApiError, ErrorCode
from api.repositories.interfaces import Repositories, UploadRecord, UserRecord
from api.schemas.uploads import UploadResponse
from api.services.file_check import CHUNK_SIZE

_CHECK_SLOTS = CapacityLimiter(4)

_MESSAGES = {
    ErrorCode.TXT_INVALID_ENCODING: "TXT 编码不受支持，请另存为 UTF-8 后重新选择。",
    ErrorCode.EMPTY_BOOK: "TXT 没有正文，请选择包含正文的文件。",
    ErrorCode.PDF_NO_TEXT_LAYER: "PDF 未检测到可提取文字，请选择可复制正文的 PDF。",
    ErrorCode.PDF_PASSWORD_REQUIRED: "PDF 需要密码，请选择可直接打开的版本。",
    ErrorCode.INVALID_SOURCE_FILE: "文件损坏或缺少必要结构，请重新导出后选择。",
    ErrorCode.FILE_CHECK_TIMEOUT: "文件超过预检预算，请重试或选择较小的文件。",
}


def _copy_source(source: BinaryIO, target: BinaryIO, limit: int) -> tuple[int, bytes]:
    digest = hashlib.sha256()
    size = 0
    while chunk := source.read(CHUNK_SIZE):
        size += len(chunk)
        if size > limit:
            raise ApiError(
                413, ErrorCode.FILE_TOO_LARGE, "文件过大，请选择较小的文件。"
            )
        digest.update(chunk)
        target.write(chunk)
    return size, digest.digest()


async def create_upload(
    file: UploadFile,
    user: UserRecord,
    repos: Repositories,
    settings: Settings,
) -> UploadResponse:
    """通过预检后发布并登记原书，仅在明确登记失败时回收。"""
    filename = file.filename or ""
    if len(filename) > 255:
        raise ApiError(422, ErrorCode.INVALID_REQUEST, "文件名最长为 255 个字符。")
    input_format = Path(filename).suffix.lower()[1:]
    if input_format not in {"txt", "pdf", "epub"}:
        raise ApiError(
            415,
            ErrorCode.UNSUPPORTED_FILE_FORMAT,
            "不支持的文件格式，请选择 TXT、EPUB 或 PDF。",
        )
    upload_id = str(uuid.uuid4())
    storage_key = f"uploads/{user.id}/{upload_id}.{input_format}"
    target = settings.storage_root / storage_key
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as staging:
        path = Path(staging) / "source.part"
        with path.open("xb") as temp:
            size, digest = await to_thread.run_sync(
                _copy_source, file.file, temp, settings.max_upload_bytes
            )
        try:
            with fail_after(settings.check_timeout_seconds):
                async with _CHECK_SLOTS:
                    result = await run_process(
                        [
                            sys.executable,
                            "-m",
                            "api.services.file_check",
                            str(path.resolve()),
                            input_format,
                            str(settings.max_epub_expanded_bytes),
                        ],
                        cwd=Path(__file__).resolve().parents[2],
                    )
                error = result.stdout.decode("ascii").strip()
                code = ErrorCode(error) if error else None
        except TimeoutError:
            code = ErrorCode.FILE_CHECK_TIMEOUT
        if code is not None:
            status = 503 if code == ErrorCode.FILE_CHECK_TIMEOUT else 422
            raise ApiError(status, code, _MESSAGES[code])

        expires_at = datetime.now(UTC) + timedelta(
            seconds=settings.upload_ttl_seconds
        )
        upload = UploadRecord(
            id=upload_id,
            user_id=user.id,
            original_filename=filename,
            source_storage_key=storage_key,
            input_format=input_format,
            size_bytes=size,
            sha256=digest,
            expires_at=expires_at,
        )
        path.replace(target)
        try:
            await to_thread.run_sync(repos.uploads.create, upload)
        except CommitUncertain:
            raise
        except Exception:
            target.unlink()
            raise
    return UploadResponse(
        upload_id=upload.id,
        original_filename=filename,
        input_format=input_format,
        expires_at=expires_at,
    )
