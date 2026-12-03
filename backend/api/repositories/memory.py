#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""内存占位仓库，用于契约骨架演示，进程重启后数据重置。

后续用 MySQL 实现替换：新增 repositories/mysql.py 并实现同名接口，
服务层与路由无需改动。
"""

import base64
import json
from datetime import datetime, timezone
from threading import Lock
from uuid import UUID

from api.errors import ApiError, ErrorCode
from api.repositories.interfaces import (
    JobRecord,
    Repositories,
    UploadRecord,
    UserRecord,
)


def _make_cursor(created_at: datetime, job_id: str) -> str:
    """把上一页末项的排序信息编码为不透明游标。"""
    payload = json.dumps({"c": created_at.isoformat(), "id": job_id})
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")


def _parse_cursor(cursor: str) -> tuple[datetime, str]:
    """解码游标，返回上一页末项的创建时间与任务 ID。"""
    try:
        if len(cursor) > 512:
            raise ValueError
        payload = base64.b64decode(cursor, altchars=b"-_", validate=True)
        data = json.loads(payload)
        created_at = datetime.fromisoformat(data["c"])
        job_id = data["id"]
        if created_at.tzinfo is None or not isinstance(job_id, str):
            raise ValueError
        return created_at, str(UUID(job_id))
    except (ValueError, KeyError, TypeError) as exc:
        raise ApiError(422, ErrorCode.INVALID_REQUEST, "历史分页参数无效。") from exc


def _now() -> datetime:
    """返回当前 UTC 时间。"""
    return datetime.now(timezone.utc)


class MemoryUserRepository:
    """按用户名区分大小写存放账号的内存实现。"""

    def __init__(self) -> None:
        self._by_username: dict[str, UserRecord] = {}
        self._by_id: dict[int, UserRecord] = {}
        self._next_id = 1
        self._lock = Lock()

    def create(self, username: str, password_hash: str) -> UserRecord:
        with self._lock:
            if username in self._by_username:
                raise ApiError(409, ErrorCode.USERNAME_TAKEN, "用户名已被注册。")
            user = UserRecord(
                id=self._next_id,
                username=username,
                password_hash=password_hash,
            )
            self._next_id += 1
            self._by_username[username] = user
            self._by_id[user.id] = user
            return user

    def get_by_username(self, username: str) -> UserRecord | None:
        return self._by_username.get(username)

    def get_by_id(self, user_id: int) -> UserRecord | None:
        return self._by_id.get(user_id)


class MemorySessionRepository:
    """按令牌摘要存放会话的内存实现。"""

    def __init__(self) -> None:
        # token_hash -> (user_id, expires_at, revoked_at)
        self._sessions: dict[bytes, tuple[int, datetime, datetime | None]] = {}
        self._lock = Lock()

    def create(self, token_hash: bytes, user_id: int, expires_at: datetime) -> None:
        with self._lock:
            self._sessions[token_hash] = (user_id, expires_at, None)

    def find_user_id(self, token_hash: bytes) -> int | None:
        session = self._sessions.get(token_hash)
        if session is None:
            return None
        user_id, expires_at, revoked_at = session
        if revoked_at is not None or expires_at <= _now():
            return None
        return user_id

    def revoke(self, token_hash: bytes) -> None:
        session = self._sessions.get(token_hash)
        if session is None:
            return
        with self._lock:
            user_id, expires_at, _ = session
            self._sessions[token_hash] = (user_id, expires_at, _now())


class MemoryUploadRepository:
    """按上传 ID 存放上传记录的内存实现。"""

    def __init__(self) -> None:
        self._uploads: dict[str, UploadRecord] = {}
        self._lock = Lock()

    def create(self, upload: UploadRecord) -> None:
        with self._lock:
            self._uploads[upload.id] = upload

    def get(self, upload_id: str, user_id: int) -> UploadRecord | None:
        upload = self._uploads.get(upload_id)
        if upload is None or upload.user_id != user_id:
            return None
        return upload


class MemoryJobRepository:
    """按任务 ID 存放任务的内存实现。"""

    def __init__(self) -> None:
        self._jobs: dict[str, JobRecord] = {}
        self._by_upload: dict[tuple[int, str], JobRecord] = {}
        self._lock = Lock()

    def create_once(
        self, candidate: JobRecord, expires_at: datetime
    ) -> tuple[JobRecord, bool]:
        """同一账号和上传只建立一条任务，过期仅限制首次受理。"""
        key = (candidate.user_id, candidate.upload_id)
        with self._lock:
            existing = self._by_upload.get(key)
            if existing is not None:
                return existing, False
            if expires_at <= _now():
                raise ApiError(
                    404, ErrorCode.UPLOAD_NOT_FOUND, "上传已过期，请重新选择文件。"
                )
            self._jobs[candidate.id] = candidate
            self._by_upload[key] = candidate
            return candidate, True

    def get(self, job_id: str, user_id: int) -> JobRecord | None:
        job = self._jobs.get(job_id)
        if job is None or job.user_id != user_id:
            return None
        return job

    def list(
        self, user_id: int, cursor: str | None, limit: int
    ) -> tuple[list[JobRecord], str | None]:
        with self._lock:
            jobs = [job for job in self._jobs.values() if job.user_id == user_id]
        jobs.sort(key=lambda job: (job.created_at, job.id), reverse=True)

        start = 0
        if cursor is not None:
            cursor_created, cursor_id = _parse_cursor(cursor)
            # 跳过已返回的项，从严格早于游标末项的位置继续。
            for index, job in enumerate(jobs):
                if (job.created_at, job.id) < (cursor_created, cursor_id):
                    start = index
                    break
            else:
                start = len(jobs)

        page = jobs[start : start + limit]
        next_cursor = None
        if start + limit < len(jobs):
            last = page[-1]
            next_cursor = _make_cursor(last.created_at, last.id)
        return page, next_cursor

    def set_pending(self, job_id: str, user_id: int) -> JobRecord:
        job = self.get(job_id, user_id)
        if job is None:
            raise ApiError(404, ErrorCode.JOB_NOT_FOUND, "任务不存在。")
        with self._lock:
            if job.status != "failed" or not job.failure_retryable:
                raise ApiError(409, ErrorCode.JOB_NOT_RETRYABLE, "当前任务无法重试。")
            job.status = "pending"
            job.failure_code = None
            job.failure_retryable = False
            job.updated_at = _now()
        return job


def build_memory_repositories() -> Repositories:
    """构造进程内复用的内存仓库集合。"""
    return Repositories(
        users=MemoryUserRepository(),
        sessions=MemorySessionRepository(),
        uploads=MemoryUploadRepository(),
        jobs=MemoryJobRepository(),
    )
