#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""任务创建、历史、详情、预览、重试与下载的业务逻辑。"""

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi.responses import FileResponse

from api.config import get_settings

from api.errors import ApiError, ErrorCode
from api.repositories.interfaces import JobRecord, Repositories, UserRecord
from api.schemas.common import DownloadFormat, JobStage, JobStatus, Language
from api.schemas.jobs import (
    JobCreateRequest,
    JobCreateResponse,
    JobDetail,
    JobError,
    JobListResponse,
    JobSummary,
    PreviewResponse,
    ReadingPosition,
    ReadingProgress,
    RetryResponse,
)

from api.services.file_cleanup import cleanup_files

# 将 Worker 的失败码映射为用户可读的提示。
FAILURE_MESSAGES: dict[str, str] = {
    "EMPTY_BOOK": "正文为空，请更换包含正文的文件。",
    "INVALID_SOURCE_FILE": "文件结构无法读取，请更换文件。",
    "TRANSLATION_TIMEOUT": "翻译超时，可以重试。",
    "TRANSLATION_AUTH_FAILED": "翻译服务鉴权失败，请联系管理员检查密钥，修复后再重试。",
    "TRANSLATION_QUOTA_EXCEEDED": "翻译额度已用尽，请在额度恢复后重试。",
    "FIXTURE_TRANSLATION_MISSING": "离线词典缺少译文，请联系管理员补充词典或切换翻译模式后重试。",
    "TRANSLATION_RATE_LIMITED": "翻译服务正在限流，请稍后重试。",
    "TRANSLATION_UNAVAILABLE": "翻译服务暂不可用，可以重试。",
    "EXPORT_FAILED": "成品生成失败，可以重试。",
    "WORKER_INTERRUPTED": "处理中断，可以重试。",
}


def _now() -> datetime:
    """返回当前 UTC 时间。"""
    return datetime.now(timezone.utc)


def create_job(
    payload: JobCreateRequest,
    user: UserRecord,
    repos: Repositories,
) -> tuple[JobCreateResponse, int]:
    """使用已通过预检的上传创建任务。

    Returns:
        首次受理返回 (响应, 202)，重复提交同一上传返回 (响应, 200)。
    """
    if payload.source_lang != "en" or payload.target_lang != "zh":
        raise ApiError(
            422,
            ErrorCode.UNSUPPORTED_LANGUAGE_PAIR,
            "暂只支持英语译为中文。",
        )

    upload = repos.uploads.get(payload.upload_id, user.id)
    if upload is None:
        raise ApiError(
            404,
            ErrorCode.UPLOAD_NOT_FOUND,
            "上传不可用或已过期，请重新选择文件。",
        )

    job = JobRecord(
        id=str(uuid.uuid4()),
        user_id=user.id,
        upload_id=upload.id,
        display_title=upload.original_filename,
        source_lang=payload.source_lang,
        target_lang=payload.target_lang,
        status="pending",
        stage=None,
        failure_code=None,
        failure_retryable=False,
        total_paragraphs=None,
        completed_paragraphs=0,
        created_at=_now(),
        updated_at=_now(),
    )
    accepted, created = repos.jobs.create_once(job, upload)
    result = JobCreateResponse(job_id=accepted.id, status=JobStatus(accepted.status))
    return result, 202 if created else 200


def list_jobs(
    cursor: str | None,
    limit: int,
    user: UserRecord,
    repos: Repositories,
) -> JobListResponse:
    """按创建时间倒序返回当前账号的任务列表和分页前的总数。"""
    records, next_cursor, total = repos.jobs.list(user.id, cursor, limit)
    items = [
        JobSummary(
            job_id=job.id,
            display_title=job.display_title,
            source_lang=Language(job.source_lang),
            target_lang=Language(job.target_lang),
            created_at=job.created_at,
            status=JobStatus(job.status),
        )
        for job in records
    ]
    return JobListResponse(items=items, next_cursor=next_cursor, total=total)


def _to_detail(job: JobRecord) -> JobDetail:
    """把任务记录转换为详情响应。"""
    if job.status == "failed":
        code = job.failure_code or "UNKNOWN"
        error = JobError(
            code=code,
            message=FAILURE_MESSAGES.get(code, "任务失败。"),
            retryable=job.failure_retryable,
        )
    else:
        error = None

    download_formats = (
        [DownloadFormat.EPUB, DownloadFormat.PDF] if job.status == "succeeded" else []
    )

    return JobDetail(
        job_id=job.id,
        display_title=job.display_title,
        source_lang=Language(job.source_lang),
        target_lang=Language(job.target_lang),
        status=JobStatus(job.status),
        stage=JobStage(job.stage) if job.stage else None,
        total_paragraphs=job.total_paragraphs,
        completed_paragraphs=job.completed_paragraphs,
        error=error,
        download_formats=download_formats,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def get_detail(job_id: str, user: UserRecord, repos: Repositories) -> JobDetail:
    """返回任务详情，其他账号的任务与不存在的任务同样返回 404。"""
    job = repos.jobs.get(job_id, user.id)
    if job is None:
        raise ApiError(404, ErrorCode.JOB_NOT_FOUND, "任务不存在。")
    return _to_detail(job)


def get_preview(
    job_id: str,
    chapter_order: int,
    page: int,
    page_size: int,
    user: UserRecord,
    repos: Repositories,
) -> PreviewResponse:
    """返回双语预览，任务成功前返回 409。"""
    job = repos.jobs.get(job_id, user.id)
    if job is None:
        raise ApiError(404, ErrorCode.JOB_NOT_FOUND, "任务不存在。")
    if job.status != "succeeded":
        raise ApiError(409, ErrorCode.JOB_NOT_READY, "任务尚未完成，暂无法预览。")

    return repos.jobs.preview(job_id, user.id, chapter_order, page, page_size)


def reading_progress(
    job_id: str, user: UserRecord, repos: Repositories
) -> ReadingProgress | None:
    """仅返回当前账号已完成任务的阅读位置。"""
    return repos.jobs.reading_progress(job_id, user.id)


def save_progress(
    job_id: str, position: ReadingPosition, user: UserRecord, repos: Repositories
) -> ReadingProgress:
    """在同一事务中检查任务、段落和版本，避免设备间相互覆盖。"""
    return repos.jobs.save_progress(job_id, user.id, position)


def delete_job(job_id: str, user: UserRecord, repos: Repositories) -> None:
    """永久删除当前账号的指定任务，事务提交后清理文件。"""
    files = repos.jobs.delete(job_id, user.id)
    cleanup_files(get_settings().storage_root, user.id, files)


def retry_job(job_id: str, user: UserRecord, repos: Repositories) -> RetryResponse:
    """把可重试的失败任务重新排队，沿用原任务 ID。"""
    job = repos.jobs.set_pending(job_id, user.id)
    return RetryResponse(job_id=job.id, status=JobStatus.PENDING)


def download_artifact(
    job_id: str,
    fmt: str,
    user: UserRecord,
    repos: Repositories,
) -> FileResponse:
    """检查归属和文件可用性后返回私有卷中的指定成品。"""
    job = repos.jobs.get(job_id, user.id)
    if job is None:
        raise ApiError(404, ErrorCode.JOB_NOT_FOUND, "任务不存在。")
    if job.status != "succeeded":
        raise ApiError(409, ErrorCode.JOB_NOT_READY, "任务尚未完成，暂无法下载。")
    artifact = repos.jobs.artifact(job_id, user.id, fmt)
    if artifact:
        key, size = artifact
        path = get_settings().storage_root / key
        try:
            with path.open("rb") as source:
                if path.stat().st_size == size and source.read(1):
                    media = (
                        "application/pdf" if fmt == "pdf" else "application/epub+zip"
                    )
                    return FileResponse(
                        path,
                        media_type=media,
                        filename=f"{Path(job.display_title).stem}.{fmt}",
                    )
        except OSError:
            pass
    logging.getLogger(__name__).warning(
        "已登记成品暂不可读：任务 %s，格式 %s", job_id, fmt
    )
    raise ApiError(503, ErrorCode.ARTIFACT_UNAVAILABLE, "成品暂不可读，请稍后再试。")
