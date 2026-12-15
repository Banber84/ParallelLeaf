#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""仓库接口与内部记录，定义服务层对持久化的依赖契约。"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from api.schemas.jobs import PreviewResponse, ReadingPosition, ReadingProgress


@dataclass
class UserRecord:
    """账号记录，对应 users 表。"""

    id: int
    username: str
    password_hash: str
    nickname: str = ""
    bio: str = ""


@dataclass
class DeletedFiles:
    """数据库删除事务提交后可移除的原书和任务成品目录。"""

    upload_keys: list[str]
    job_ids: list[str]


@dataclass
class UploadRecord:
    """已通过预检的上传记录，对应 job_uploads 表。"""

    id: str
    user_id: int
    original_filename: str
    source_storage_key: str
    input_format: str
    size_bytes: int
    expires_at: datetime
    sha256: bytes | None = None


@dataclass
class JobRecord:
    """翻译任务记录，对应 translation_jobs 表。"""

    id: str
    user_id: int
    upload_id: str
    display_title: str
    source_lang: str
    target_lang: str
    status: str
    stage: str | None
    failure_code: str | None
    failure_retryable: bool
    total_paragraphs: int | None
    completed_paragraphs: int
    created_at: datetime
    updated_at: datetime


class UserRepository(Protocol):
    """账号持久化接口。"""

    def create(self, username: str, password_hash: str, answers_hash: str | None = None) -> UserRecord: ...

    def reset_password(self, username: str, answers: str, new_password: str, expected_user_id: int | None = None) -> bool: ...

    def update_profile(self, user_id: int, nickname: str, bio: str) -> None: ...

    def delete_account(self, user_id: int, password: str) -> DeletedFiles: ...

    def get_by_username(self, username: str) -> UserRecord | None: ...

    def get_by_id(self, user_id: int) -> UserRecord | None: ...


class SessionRepository(Protocol):
    """会话持久化接口，只保存令牌摘要。"""

    def create(self, token_hash: bytes, user_id: int, expires_at: datetime, expected_hash: str) -> bool: ...

    def find_user_id(self, token_hash: bytes) -> int | None: ...

    def revoke(self, token_hash: bytes) -> None: ...


class UploadRepository(Protocol):
    """上传记录持久化接口。"""

    def create(self, upload: UploadRecord) -> None: ...

    def get(self, upload_id: str, user_id: int) -> UploadRecord | None: ...


class JobRepository(Protocol):
    """任务持久化接口。"""

    def create_once(
        self, candidate: JobRecord, upload: UploadRecord
    ) -> tuple[JobRecord, bool]:
        """原子地返回原任务，或为仍有效的上传创建任务。"""
        ...

    def get(self, job_id: str, user_id: int) -> JobRecord | None: ...

    def list(
        self, user_id: int, cursor: str | None, limit: int
    ) -> tuple[list[JobRecord], str | None, int]:
        """返回当前页、下一页游标和该账号的全部任务数。"""
        ...

    def delete(self, job_id: str, user_id: int) -> DeletedFiles:
        """删除本人的任务及其上传，返回已解除引用的文件。"""
        ...

    def set_pending(self, job_id: str, user_id: int) -> JobRecord: ...

    def preview(
        self, job_id: str, user_id: int, chapter_order: int, page: int, page_size: int
    ) -> PreviewResponse: ...

    def reading_progress(self, job_id: str, user_id: int) -> ReadingProgress | None: ...

    def save_progress(
        self, job_id: str, user_id: int, position: ReadingPosition
    ) -> ReadingProgress: ...

    def artifact(
        self, job_id: str, user_id: int, fmt: str
    ) -> tuple[str, int] | None: ...


@dataclass
class Repositories:
    """服务层依赖的仓库集合。"""

    users: UserRepository
    sessions: SessionRepository
    uploads: UploadRepository
    jobs: JobRepository
