#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""任务接口路由。"""

from fastapi import APIRouter, Depends, Query, Response

from api.deps import get_current_user, get_repositories
from api.repositories.interfaces import Repositories, UserRecord
from api.schemas.common import DownloadFormat
from api.schemas.jobs import (
    JobCreateRequest,
    JobCreateResponse,
    JobDetail,
    JobListResponse,
    PreviewResponse,
    ReadingPosition,
    ReadingProgress,
    RetryResponse,
)
from api.services import job_service

router = APIRouter(tags=["jobs"])


@router.post(
    "/jobs",
    status_code=202,
    response_model=JobCreateResponse,
    responses={200: {"description": "同一上传或同账号相同原书及语言方向已受理，返回原任务当前状态。"}},
)
def create_job(
    payload: JobCreateRequest,
    response: Response,
    user: UserRecord = Depends(get_current_user),
    repos: Repositories = Depends(get_repositories),
) -> JobCreateResponse:
    """使用已预检的上传创建翻译任务。"""
    result, status = job_service.create_job(payload, user, repos)
    response.status_code = status
    return result


@router.get("/jobs", response_model=JobListResponse)
def list_jobs(
    cursor: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    user: UserRecord = Depends(get_current_user),
    repos: Repositories = Depends(get_repositories),
) -> JobListResponse:
    """按创建时间倒序返回当前账号的任务列表。"""
    return job_service.list_jobs(cursor, limit, user, repos)


@router.get("/jobs/{job_id}", response_model=JobDetail)
def get_detail(
    job_id: str,
    user: UserRecord = Depends(get_current_user),
    repos: Repositories = Depends(get_repositories),
) -> JobDetail:
    """返回任务详情。"""
    return job_service.get_detail(job_id, user, repos)


@router.delete("/jobs/{job_id}", status_code=204, response_class=Response)
def delete_job(
    job_id: str,
    user: UserRecord = Depends(get_current_user),
    repos: Repositories = Depends(get_repositories),
) -> Response:
    """永久删除本人的单条任务、原书和成品。"""
    job_service.delete_job(job_id, user, repos)
    return Response(status_code=204)


@router.get("/jobs/{job_id}/preview", response_model=PreviewResponse)
def preview(
    job_id: str,
    chapter_order: int = Query(1, ge=1),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    user: UserRecord = Depends(get_current_user),
    repos: Repositories = Depends(get_repositories),
) -> PreviewResponse:
    """返回双语预览。"""
    return job_service.get_preview(
        job_id, chapter_order, page, page_size, user, repos
    )


@router.get("/jobs/{job_id}/reading-progress")
def reading_progress(
    job_id: str,
    user: UserRecord = Depends(get_current_user),
    repos: Repositories = Depends(get_repositories),
) -> ReadingProgress | None:
    """读取本人的阅读位置，首次阅读返回 null。"""
    return job_service.reading_progress(job_id, user, repos)


@router.put("/jobs/{job_id}/reading-progress")
def save_progress(
    job_id: str,
    position: ReadingPosition,
    user: UserRecord = Depends(get_current_user),
    repos: Repositories = Depends(get_repositories),
) -> ReadingProgress:
    """按版本更新阅读位置，拒绝其他设备基于旧版本提交的覆盖。"""
    return job_service.save_progress(job_id, position, user, repos)


@router.post("/jobs/{job_id}/retry", status_code=202, response_model=RetryResponse)
def retry(
    job_id: str,
    user: UserRecord = Depends(get_current_user),
    repos: Repositories = Depends(get_repositories),
) -> RetryResponse:
    """重试可恢复的失败任务。"""
    return job_service.retry_job(job_id, user, repos)


@router.get("/jobs/{job_id}/download", response_class=Response)
def download(
    job_id: str,
    format: DownloadFormat = Query(...),
    user: UserRecord = Depends(get_current_user),
    repos: Repositories = Depends(get_repositories),
) -> Response:
    """下载指定格式的成品，成功后返回文件流。"""
    return job_service.download_artifact(job_id, format.value, user, repos)
