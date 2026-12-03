#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""文件上传与预检的业务逻辑。"""

import os
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import UploadFile

from api.errors import ApiError, ErrorCode
from api.repositories.interfaces import Repositories, UploadRecord, UserRecord
from api.schemas.uploads import UploadResponse

# 上传保留期限，用于限制首次创建任务的时间。上限待确认，见 PRD 待确定事项。
UPLOAD_TTL_SECONDS = 24 * 60 * 60

_SUPPORTED_EXTENSIONS = {
    ".txt": "txt",
    ".pdf": "pdf",
    ".epub": "epub",
}


def _detect_format(filename: str | None) -> str | None:
    """按扩展名识别输入格式，未知格式返回 None。"""
    if not filename:
        return None
    suffix = os.path.splitext(filename)[1].lower()
    return _SUPPORTED_EXTENSIONS.get(suffix)


async def create_upload(
    file: UploadFile,
    user: UserRecord,
    repos: Repositories,
    max_upload_bytes: int,
) -> UploadResponse:
    """读取上传文件，校验大小与格式后创建上传记录。

    TODO: 接入真实内容预检（TXT 编码、PDF 文字层、EPUB 包结构），并把原书
    写入私有持久卷。当前仅按扩展名识别格式并校验大小，用于契约演示。
    """
    input_format = _detect_format(file.filename)
    if input_format is None:
        raise ApiError(
            415,
            ErrorCode.UNSUPPORTED_FILE_FORMAT,
            "不支持的文件格式，请选择 TXT、EPUB 或 PDF。",
        )

    content = await file.read()
    if len(content) > max_upload_bytes:
        raise ApiError(413, ErrorCode.FILE_TOO_LARGE, "文件过大，请选择较小的文件。")

    upload_id = str(uuid.uuid4())
    storage_key = f"uploads/{user.id}/{upload_id}.{input_format}"
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=UPLOAD_TTL_SECONDS)
    upload = UploadRecord(
        id=upload_id,
        user_id=user.id,
        original_filename=file.filename or "未命名文件",
        source_storage_key=storage_key,
        input_format=input_format,
        size_bytes=len(content),
        expires_at=expires_at,
    )
    repos.uploads.create(upload)
    return UploadResponse(
        upload_id=upload.id,
        original_filename=upload.original_filename,
        input_format=upload.input_format,
        expires_at=upload.expires_at,
    )
