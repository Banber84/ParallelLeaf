#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""任务创建、历史、详情、预览、重试与下载的业务逻辑。"""

import uuid
from datetime import datetime, timezone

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
    RetryResponse,
)

# 失败错误码到用户可读消息的映射。TODO: 与 Worker 写入的失败码对齐后定稿。
FAILURE_MESSAGES: dict[str, str] = {
    "EMPTY_BOOK": "正文为空，请更换包含正文的文件。",
    "INVALID_SOURCE_FILE": "文件结构无法读取，请更换文件。",
    "TRANSLATION_TIMEOUT": "翻译超时，可以重试。",
    "TRANSLATION_RATE_LIMITED": "翻译服务限流，可以重试。",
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
    if upload is None or upload.expires_at <= _now():
        raise ApiError(
            404,
            ErrorCode.UPLOAD_NOT_FOUND,
            "上传不可用或已过期，请重新选择文件。",
        )

    existing = repos.jobs.get_by_upload(upload.id, user.id)
    if existing is not None:
        return (
            JobCreateResponse(job_id=existing.id, status=JobStatus(existing.status)),
            200,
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
    repos.jobs.create(job)
    return JobCreateResponse(job_id=job.id, status=JobStatus.PENDING), 202


def list_jobs(
    cursor: str | None,
    limit: int,
    user: UserRecord,
    repos: Repositories,
) -> JobListResponse:
    """按创建时间倒序返回当前账号的任务列表。"""
    records, next_cursor = repos.jobs.list(user.id, cursor, limit)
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
    return JobListResponse(items=items, next_cursor=next_cursor)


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

    # TODO: 从 job_chapters / job_paragraphs 读取并按章节分页。骨架阶段 Worker
    # 尚未写入章段，成功任务暂返回空结构。
    return PreviewResponse(
        chapters=[],
        chapter_order=chapter_order,
        page=page,
        page_size=page_size,
        total_paragraphs=0,
        paragraphs=[],
    )


def retry_job(job_id: str, user: UserRecord, repos: Repositories) -> RetryResponse:
    """把可重试的失败任务重新排队，沿用原任务 ID。"""
    job = repos.jobs.set_pending(job_id, user.id)
    return RetryResponse(job_id=job.id, status=JobStatus.PENDING)


def require_artifact(
    job_id: str,
    fmt: str,
    user: UserRecord,
    repos: Repositories,
) -> None:
    """校验任务可下载指定成品，否则抛出对应错误。

    TODO: 成功后从持久卷读取已登记成品并返回文件流。骨架阶段尚无真实成品，
    成功任务暂返回不可用。
    """
    job = repos.jobs.get(job_id, user.id)
    if job is None:
        raise ApiError(404, ErrorCode.JOB_NOT_FOUND, "任务不存在。")
    if job.status != "succeeded":
        raise ApiError(409, ErrorCode.JOB_NOT_READY, "任务尚未完成，暂无法下载。")
    raise ApiError(503, ErrorCode.ARTIFACT_UNAVAILABLE, "成品暂不可读，请稍后再试。")
