#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""为 API 契约测试提供隔离的进程内记录。"""

from dataclasses import replace
from datetime import datetime, timezone
from threading import Lock, RLock

from api.recovery import RecoveryRecord
from api.security import hash_password, verify_password
from api.errors import ApiError, ErrorCode
from api.schemas.jobs import ReadingProgress
from api.repositories.cursor import make_cursor, parse_cursor
from api.repositories.interfaces import (
    DeletedFiles,
    JobRecord,
    Repositories,
    UploadRecord,
    UserRecord,
)


def _now() -> datetime:
    """返回当前 UTC 时间。"""
    return datetime.now(timezone.utc)


class MemoryUserRepository:
    """按用户名区分大小写存放账号的内存实现。"""

    def __init__(self, lock, sessions, users_by_id, uploads, jobs) -> None:
        self._lock = lock
        self._sessions = sessions
        self._uploads = uploads
        self._jobs = jobs
        self._recovery: dict[int, RecoveryRecord] = {}
        self._by_username: dict[str, UserRecord] = {}
        self._by_id = users_by_id
        self._next_id = 1

    def create(self, username: str, password_hash: str, answers_hash: str | None = None) -> UserRecord:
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
            if answers_hash is not None:
                self._recovery[user.id] = RecoveryRecord(answers_hash)
            return user

    def reset_password(self, username, answers, new_password, expected_user_id=None):
        """在同一锁内验证答案、替换密码并撤销已有会话。"""
        with self._lock:
            user = self.get_by_username(username)
            record = self._recovery.get(user.id) if user else None
            if not record or (expected_user_id is not None and user.id != expected_user_id) or not record.check(answers, _now()):
                return False
            updated = replace(user, password_hash=hash_password(new_password))
            self._by_id[user.id] = self._by_username[username] = updated
            self._sessions.revoke_user(user.id)
            return True

    def update_profile(self, user_id, nickname, bio):
        """替换当前账号的个人资料。"""
        with self._lock:
            user = self.get_by_id(user_id)
            if not user:
                raise ApiError(401, ErrorCode.AUTH_REQUIRED, "请先登录。")
            self._by_id[user_id] = self._by_username[user.username] = replace(user, nickname=nickname, bio=bio)

    def delete_account(self, user_id, password):
        """验证当前密码，再移除账号及关联记录。"""
        with self._lock:
            user = self.get_by_id(user_id)
            if not user or not verify_password(password, user.password_hash):
                raise ApiError(400, ErrorCode.INVALID_CURRENT_PASSWORD, "当前密码不正确。")
            job_ids = self._jobs.remove_user(user_id)
            keys = self._uploads.remove_user(user_id)
            self._sessions.remove_user(user_id)
            self._recovery.pop(user_id, None)
            del self._by_id[user_id], self._by_username[user.username]
            return DeletedFiles(keys, job_ids)

    def get_by_username(self, username: str) -> UserRecord | None:
        return self._by_username.get(username)

    def get_by_id(self, user_id: int) -> UserRecord | None:
        return self._by_id.get(user_id)


class MemorySessionRepository:
    """按令牌摘要存放会话的内存实现。"""

    def __init__(self, lock, users_by_id) -> None:
        self._users = users_by_id
        # token_hash -> (user_id, expires_at, revoked_at)
        self._sessions: dict[bytes, tuple[int, datetime, datetime | None]] = {}
        self._lock = lock

    def create(self, token_hash: bytes, user_id: int, expires_at: datetime, expected_hash: str) -> bool:
        with self._lock:
            if user_id not in self._users or self._users[user_id].password_hash != expected_hash:
                return False
            self._sessions[token_hash] = (user_id, expires_at, None)
            return True

    def remove_user(self, user_id):
        """清除该账号的全部会话。"""
        with self._lock:
            self._sessions = {k: v for k, v in self._sessions.items() if v[0] != user_id}

    def revoke_user(self, user_id: int) -> None:
        """撤销指定账号在所有设备上的会话。"""
        with self._lock:
            for token, (owner, expiry, revoked) in self._sessions.items():
                if owner == user_id and revoked is None:
                    self._sessions[token] = (owner, expiry, _now())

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

    def remove_user(self, user_id):
        """移除本人的上传并返回原书存储键。"""
        with self._lock:
            uploads = [u for u in self._uploads.values() if u.user_id == user_id]
            for upload in uploads:
                del self._uploads[upload.id]
            return [u.source_storage_key for u in uploads]

    def remove(self, upload_id: str) -> UploadRecord:
        """移除已核对归属的任务所引用的上传。"""
        with self._lock:
            return self._uploads.pop(upload_id)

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

    def __init__(self, uploads, lock) -> None:
        self._uploads = uploads
        self._jobs: dict[str, JobRecord] = {}
        self._progress: dict[str, ReadingProgress] = {}
        self._by_content: dict[tuple, JobRecord] = {}
        self._by_upload: dict[tuple[int, str], JobRecord] = {}
        self._lock = lock

    def remove_user(self, user_id):
        """移除本人的任务和上传索引。"""
        with self._lock:
            jobs = [job for job in self._jobs.values() if job.user_id == user_id]
            for job in jobs:
                self._progress.pop(job.id, None)
                del self._jobs[job.id], self._by_upload[(user_id, job.upload_id)]
            self._by_content = {k: j for k, j in self._by_content.items() if j.user_id != user_id}
            return [job.id for job in jobs]

    def create_once(
        self, candidate: JobRecord, upload: UploadRecord
    ) -> tuple[JobRecord, bool]:
        """同一账号和上传只建立一条任务，过期仅限制首次受理。"""
        key = (candidate.user_id, candidate.upload_id)
        with self._lock:
            existing = self._by_upload.get(key)
            if existing is not None:
                return existing, False
            if self._uploads.get(upload.id, candidate.user_id) is None or upload.expires_at <= _now():
                raise ApiError(
                    404, ErrorCode.UPLOAD_NOT_FOUND, "上传已过期，请重新选择文件。"
                )
            content = (candidate.user_id, upload.input_format, upload.sha256,
                       candidate.source_lang, candidate.target_lang)
            if upload.sha256 is not None:
                if content in self._by_content:
                    return self._by_content[content], False
                self._by_content[content] = candidate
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
    ) -> tuple[list[JobRecord], str | None, int]:
        """从当前账号的同一份任务列表中读取分页数据和总数。"""
        with self._lock:
            jobs = [job for job in self._jobs.values() if job.user_id == user_id]
        jobs.sort(key=lambda job: (job.created_at, job.id), reverse=True)

        start = 0
        if cursor is not None:
            cursor_created, cursor_id = parse_cursor(cursor)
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
            next_cursor = make_cursor(last.created_at, last.id)
        return page, next_cursor, len(jobs)

    def delete(self, job_id, user_id):
        """在同一锁内移除任务、本人的原书和查重索引。"""
        with self._lock:
            job = self.get(job_id, user_id)
            if job is None:
                raise ApiError(404, ErrorCode.JOB_NOT_FOUND, "任务不存在。")
            upload = self._uploads.remove(job.upload_id)
            self._progress.pop(job_id, None)
            del self._jobs[job_id], self._by_upload[(user_id, job.upload_id)]
            self._by_content = {k: j for k, j in self._by_content.items() if j.id != job_id}
            return DeletedFiles([upload.source_storage_key], [job.id])

    def set_pending(self, job_id: str, user_id: int) -> JobRecord:
        with self._lock:
            job = self.get(job_id, user_id)
            if job is None:
                raise ApiError(404, ErrorCode.JOB_NOT_FOUND, "任务不存在。")
            if job.status != "failed" or not job.failure_retryable:
                raise ApiError(409, ErrorCode.JOB_NOT_RETRYABLE, "当前任务无法重试。")
            job.status = "pending"
            job.failure_code = None
            job.failure_retryable = False
            job.updated_at = _now()
        return job

    def preview(self, job_id, user_id, chapter_order, page, page_size):
        """测试仓库没有已导出的章节。"""
        raise ApiError(404, ErrorCode.CHAPTER_NOT_FOUND, "章节不存在。")

    def reading_progress(self, job_id, user_id):
        """仅允许读取本人已完成任务的阅读位置。"""
        with self._lock:
            job = self.get(job_id, user_id)
            if job is None:
                raise ApiError(404, ErrorCode.JOB_NOT_FOUND, "任务不存在。")
            if job.status != "succeeded":
                raise ApiError(409, ErrorCode.JOB_NOT_READY, "任务尚未完成，暂无法阅读。")
            return self._progress.get(job_id)

    def save_progress(self, job_id, user_id, position):
        """测试仓库通过单段预览验证位置。"""
        with self._lock:
            saved = self.reading_progress(job_id, user_id)
            if position.version != (saved.version if saved else 0):
                raise ApiError(409, ErrorCode.READING_PROGRESS_CONFLICT, "阅读进度已在其他设备更新。")
            try:
                result = self.preview(job_id, user_id, position.chapter_order, position.paragraph_order, 1)
            except ApiError as exc:
                if exc.code != ErrorCode.CHAPTER_NOT_FOUND:
                    raise
                result = None
            if not result or not result.paragraphs:
                raise ApiError(422, ErrorCode.READING_POSITION_INVALID, "阅读位置不存在。")
            progress = ReadingProgress(
                **position.model_dump(exclude={"version"}),
                version=position.version + 1,
                updated_at=_now(),
            )
            self._progress[job_id] = progress
            return progress

    def artifact(self, job_id, user_id, fmt):
        """测试仓库没有已登记的成品。"""
        return None


def build_memory_repositories() -> Repositories:
    """构造进程内复用的内存仓库集合。"""
    lock = RLock()
    users_by_id: dict[int, UserRecord] = {}
    sessions = MemorySessionRepository(lock, users_by_id)
    uploads = MemoryUploadRepository()
    jobs = MemoryJobRepository(uploads, lock)
    users = MemoryUserRepository(lock, sessions, users_by_id, uploads, jobs)
    return Repositories(
        users=users,
        sessions=sessions,
        uploads=uploads,
        jobs=jobs,
    )
