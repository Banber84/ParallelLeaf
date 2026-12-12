#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""任务接口的请求与响应模型。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from api.schemas.common import (
    DownloadFormat,
    JobStage,
    JobStatus,
    Language,
    UtcDatetime,
)


class JobCreateRequest(BaseModel):
    """创建任务请求，语言方向暂只支持英译中。"""

    upload_id: str
    source_lang: str = "en"
    target_lang: str = "zh"


class JobCreateResponse(BaseModel):
    """创建任务响应，首次受理返回 202，重复提交同一上传返回 200。"""

    job_id: str
    status: JobStatus


class JobSummary(BaseModel):
    """个人历史列表项。"""

    job_id: str
    display_title: str
    source_lang: Language
    target_lang: Language
    created_at: UtcDatetime
    status: JobStatus


class JobListResponse(BaseModel):
    """个人历史分页响应，total 统计当前账号所有状态的任务。"""

    items: list[JobSummary]
    next_cursor: str | None
    total: int


class JobError(BaseModel):
    """任务详情中的失败信息，任务未失败时整项为 null。"""

    code: str
    message: str
    retryable: bool


class JobDetail(BaseModel):
    """任务详情。"""

    job_id: str
    display_title: str
    source_lang: Language
    target_lang: Language
    status: JobStatus
    stage: JobStage | None
    total_paragraphs: int | None
    completed_paragraphs: int
    error: JobError | None
    download_formats: list[DownloadFormat]
    created_at: UtcDatetime
    updated_at: UtcDatetime


class ChapterItem(BaseModel):
    """预览响应中的章节项。"""

    chapter_order: int
    title: str


class ParagraphItem(BaseModel):
    """预览响应中的段落项。"""

    paragraph_order: int
    source_text: str
    target_text: str | None


class PreviewResponse(BaseModel):
    """双语预览分页响应。"""

    chapters: list[ChapterItem]
    chapter_order: int
    page: int
    page_size: int
    total_paragraphs: int
    paragraphs: list[ParagraphItem]


class ReadingPosition(BaseModel):
    """使用章序和段序定位，版本 0 表示从未保存。"""

    model_config = ConfigDict(extra="forbid", strict=True)
    chapter_order: int = Field(ge=1, le=4294967295)
    paragraph_order: int = Field(ge=1, le=4294967295)
    language: Literal["both", "en", "zh"]
    version: int = Field(ge=0, le=4294967295)


class ReadingProgress(ReadingPosition):
    """服务端保存的阅读位置，时间由服务端产生。"""

    updated_at: UtcDatetime


class RetryResponse(BaseModel):
    """重试响应，沿用原任务 ID。"""

    job_id: str
    status: JobStatus
