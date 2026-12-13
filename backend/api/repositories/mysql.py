#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor QiHao
# @contributor Banber84

"""实现账号隔离、事务受理、游标历史和双语内容读取。"""

from dataclasses import asdict
from datetime import UTC

from pymysql.err import IntegrityError

from api.database import transaction
from api.recovery import RecoveryRecord
from api.security import hash_password, verify_password
from api.errors import ApiError, ErrorCode
from api.repositories.cursor import make_cursor, parse_cursor
from api.repositories.interfaces import (
    DeletedFiles,
    JobRecord,
    Repositories,
    UploadRecord,
    UserRecord,
)
from api.schemas.jobs import PreviewResponse, ReadingPosition, ReadingProgress


_USER_SELECT = """
    SELECT u.id,u.username,u.password_hash,COALESCE(p.nickname,'') AS nickname,
           COALESCE(p.bio,'') AS bio FROM users u LEFT JOIN account_profiles p ON p.user_id=u.id
"""


def replace_password(cur, user_id: int, new_password: str) -> None:
    """在已锁定账号的事务内更新密码，并撤销旧会话和待验证的邮件。"""
    cur.execute("UPDATE users SET password_hash=%s WHERE id=%s",
                (hash_password(new_password), user_id))
    cur.execute("""UPDATE user_sessions SET revoked_at=UTC_TIMESTAMP(6)
                   WHERE user_id=%s AND revoked_at IS NULL""", (user_id,))
    cur.execute("DELETE FROM email_verifications WHERE user_id=%s", (user_id,))


class MySQLUsers:
    """按原始大小写查找账号，由唯一约束仲裁并发注册。"""

    def create(self, username, password_hash, answers_hash=None):
        """登记账号，将用户名冲突转换为注册错误。"""
        try:
            with transaction() as cur:
                cur.execute(
                    "INSERT INTO users(username,password_hash) VALUES (%s,%s)",
                    (username, password_hash),
                )
                user = UserRecord(cur.lastrowid, username, password_hash)
                if answers_hash is not None:
                    cur.execute("INSERT INTO account_recovery(user_id,answers_hash) VALUES (%s,%s)",
                                (user.id, answers_hash))
                return user
        except IntegrityError as exc:
            if exc.args[0] != 1062:
                raise
            raise ApiError(409, ErrorCode.USERNAME_TAKEN, "用户名已被注册。") from exc

    def reset_password(self, username, answers, new_password, expected_user_id=None):
        """锁定账号以串行验证，原子提交新密码、冷却状态和会话撤销。"""
        with transaction() as cur:
            cur.execute("SELECT id FROM users WHERE username=BINARY %s FOR UPDATE", (username,))
            user = cur.fetchone()
            if not user or (expected_user_id is not None and user["id"] != expected_user_id):
                return False
            user_id = user["id"]
            cur.execute("""SELECT answers_hash,failures,blocked_until,UTC_TIMESTAMP(6) AS now
                           FROM account_recovery WHERE user_id=%s AND NOT EXISTS
                           (SELECT 1 FROM user_emails WHERE user_id=%s) FOR UPDATE""",
                        (user_id, user_id))
            row = cur.fetchone()
            if not row:
                return False
            now = row.pop("now")
            record = RecoveryRecord(**row)
            matched = record.check(answers, now)
            cur.execute("UPDATE account_recovery SET failures=%s,blocked_until=%s WHERE user_id=%s",
                        (record.failures, record.blocked_until, user_id))
            if matched:
                replace_password(cur, user_id, new_password)
            return matched

    def update_profile(self, user_id, nickname, bio):
        """锁定当前账号，首次保存时建立资料记录。"""
        with transaction() as cur:
            cur.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (user_id,))
            if not cur.fetchone():
                raise ApiError(401, ErrorCode.AUTH_REQUIRED, "请先登录。")
            cur.execute("""INSERT INTO account_profiles(user_id,nickname,bio) VALUES (%s,%s,%s)
                           ON DUPLICATE KEY UPDATE nickname=%s,bio=%s""",
                        (user_id, nickname, bio, nickname, bio))

    def delete_account(self, user_id, password):
        """校验当前密码，在事务内删除本人的记录并返回待清理的文件键。"""
        with transaction() as cur:
            cur.execute("SELECT password_hash FROM users WHERE id=%s FOR UPDATE", (user_id,))
            row = cur.fetchone()
            if not row or not verify_password(password, row["password_hash"]):
                raise ApiError(400, ErrorCode.INVALID_CURRENT_PASSWORD, "当前密码不正确。")
            cur.execute("SELECT source_storage_key FROM job_uploads WHERE user_id=%s FOR UPDATE", (user_id,))
            keys = [row["source_storage_key"] for row in cur.fetchall()]
            cur.execute("SELECT id FROM translation_jobs WHERE user_id=%s FOR UPDATE", (user_id,))
            job_ids = [row["id"] for row in cur.fetchall()]
            cur.execute("""DELETE p FROM job_paragraphs p JOIN job_chapters c ON p.chapter_id=c.id
                           JOIN translation_jobs j ON c.job_id=j.id WHERE j.user_id=%s""", (user_id,))
            for table in ("job_chapters", "job_artifacts"):
                cur.execute(f"DELETE c FROM {table} c JOIN translation_jobs j ON c.job_id=j.id WHERE j.user_id=%s",
                            (user_id,))
            for table in ("translation_jobs", "job_uploads", "user_sessions", "account_recovery"):
                cur.execute(f"DELETE FROM {table} WHERE user_id=%s", (user_id,))
            cur.execute("DELETE FROM users WHERE id=%s", (user_id,))
        return DeletedFiles(keys, job_ids)

    def get_by_username(self, username):
        """精确匹配原始用户名，包括尾部空白。"""
        with transaction() as cur:
            cur.execute(
                _USER_SELECT + "WHERE u.username=BINARY %s",
                (username,),
            )
            row = cur.fetchone()
            return UserRecord(**row) if row else None

    def get_by_id(self, user_id):
        """按内部账号编号读取登录身份。"""
        with transaction() as cur:
            cur.execute(
                _USER_SELECT + "WHERE u.id=%s", (user_id,)
            )
            row = cur.fetchone()
            return UserRecord(**row) if row else None


class MySQLSessions:
    """按会话摘要查找有效账号，在数据库时间下验证有效期。"""

    def create(self, token_hash, user_id, expires_at, expected_hash):
        """为本次登录登记独立会话。"""
        with transaction() as cur:
            cur.execute("SELECT password_hash FROM users WHERE id=%s FOR UPDATE", (user_id,))
            row = cur.fetchone()
            if not row or row["password_hash"] != expected_hash:
                return False
            cur.execute(
                "INSERT INTO user_sessions(token_hash,user_id,expires_at) VALUES (%s,%s,%s)",
                (token_hash, user_id, expires_at),
            )
            return True

    def find_user_id(self, token_hash):
        """只返回仍有效且未撤销的会话账号。"""
        with transaction() as cur:
            cur.execute(
                """SELECT user_id FROM user_sessions WHERE token_hash=%s
                           AND revoked_at IS NULL AND expires_at > UTC_TIMESTAMP(6)""",
                (token_hash,),
            )
            row = cur.fetchone()
            return row["user_id"] if row else None

    def revoke(self, token_hash):
        """幂等地撤销指定令牌对应的会话。"""
        with transaction() as cur:
            cur.execute(
                """UPDATE user_sessions SET revoked_at=UTC_TIMESTAMP(6)
                           WHERE token_hash=%s AND revoked_at IS NULL""",
                (token_hash,),
            )


class MySQLUploads:
    """登记通过预检的文件，按账号取回原书元数据。"""

    def create(self, upload):
        """在原书发布后登记存储键和预检结果。"""
        with transaction() as cur:
            cur.execute(
                """INSERT INTO job_uploads
                (id,user_id,original_filename,source_storage_key,input_format,size_bytes,expires_at)
                VALUES (%(id)s,%(user_id)s,%(original_filename)s,%(source_storage_key)s,
                        %(input_format)s,%(size_bytes)s,%(expires_at)s)""",
                asdict(upload),
            )
            cur.execute(
                "INSERT INTO upload_digests(upload_id,sha256) VALUES (%s,%s)",
                (upload.id, upload.sha256),
            )

    def get(self, upload_id, user_id):
        """读取当前账号的上传记录。"""
        with transaction() as cur:
            cur.execute(
                """SELECT id,user_id,original_filename,source_storage_key,input_format,
                           size_bytes,expires_at,d.sha256 FROM job_uploads u
                    LEFT JOIN upload_digests d ON d.upload_id=u.id WHERE u.id=%s AND u.user_id=%s""",
                (upload_id, user_id),
            )
            row = cur.fetchone()
            if row:
                row["expires_at"] = row["expires_at"].replace(tzinfo=UTC)
                return UploadRecord(**row)
            return None


_JOB_DETAIL = """
    SELECT j.id, j.user_id, j.upload_id, COALESCE(j.book_title,u.original_filename) AS display_title,
           j.source_lang, j.target_lang, j.status, j.stage, j.failure_code, j.failure_retryable,
           j.created_at, j.updated_at,
           (SELECT NULLIF(COUNT(*),0) FROM job_chapters c JOIN job_paragraphs p ON p.chapter_id=c.id
             WHERE c.job_id=j.id) AS total_paragraphs,
           (SELECT COUNT(p.target_text) FROM job_chapters c JOIN job_paragraphs p ON p.chapter_id=c.id
             WHERE c.job_id=j.id) AS completed_paragraphs
      FROM translation_jobs j JOIN job_uploads u ON u.id=j.upload_id
"""


def _job(row):
    row["created_at"] = row["created_at"].replace(tzinfo=UTC)
    row["updated_at"] = row["updated_at"].replace(tzinfo=UTC)
    return JobRecord(**row)


class MySQLJobs:
    """受理及查询当前账号的任务。"""

    def create_once(self, candidate, upload):
        """锁定本人上传并重新读取到期时间，重复确认返回已有任务。"""
        with transaction() as cur:
            cur.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (candidate.user_id,))
            if not cur.fetchone():
                raise ApiError(401, ErrorCode.AUTH_REQUIRED, "请先登录。")
            cur.execute(
                """SELECT expires_at FROM job_uploads WHERE id=%s AND user_id=%s FOR UPDATE""",
                (candidate.upload_id, candidate.user_id),
            )
            locked = cur.fetchone()
            if locked:
                cur.execute(
                    _JOB_DETAIL + "WHERE j.upload_id=%s AND j.user_id=%s",
                    (candidate.upload_id, candidate.user_id),
                )
                existing = cur.fetchone()
                if existing:
                    return _job(existing), False
                cur.execute("SELECT UTC_TIMESTAMP(6) AS now")
                if locked["expires_at"] > cur.fetchone()["now"]:
                    cur.execute(
                        _JOB_DETAIL + """JOIN upload_digests d ON d.upload_id=u.id
                        WHERE j.user_id=%s AND u.input_format=%s AND d.sha256=%s
                          AND j.source_lang=%s AND j.target_lang=%s
                        ORDER BY (j.status='succeeded') DESC, j.created_at,j.id LIMIT 1""",
                        (candidate.user_id, upload.input_format, upload.sha256,
                         candidate.source_lang, candidate.target_lang),
                    )
                    match = cur.fetchone()
                    if match:
                        return _job(match), False
                    cur.execute(
                        """INSERT INTO translation_jobs(id,user_id,upload_id,source_lang,target_lang)
                                   VALUES (%s,%s,%s,%s,%s)""",
                        (
                            candidate.id,
                            candidate.user_id,
                            candidate.upload_id,
                            candidate.source_lang,
                            candidate.target_lang,
                        ),
                    )
                    return candidate, True
            raise ApiError(
                404, ErrorCode.UPLOAD_NOT_FOUND, "上传不可用或已过期，请重新选择文件。"
            )

    def get(self, job_id, user_id):
        """在同一条查询中取得任务状态与已提交段落的进度。"""
        with transaction() as cur:
            cur.execute(
                _JOB_DETAIL + "WHERE j.id=%s AND j.user_id=%s", (job_id, user_id)
            )
            row = cur.fetchone()
            return _job(row) if row else None

    def list(self, user_id, cursor, limit):
        """在同一快照内读取个人历史和总数，避免并发增删造成两者不一致。"""
        query = _JOB_DETAIL + "WHERE j.user_id=%s"
        args = [user_id]
        if cursor is not None:
            timestamp, job_id = parse_cursor(cursor)
            query += " AND (j.created_at,j.id) < (%s,%s)"
            args.extend((timestamp.astimezone(UTC), job_id))
        with transaction(repeatable_read=True) as cur:
            cur.execute(
                query + " ORDER BY j.created_at DESC,j.id DESC LIMIT %s",
                (*args, limit + 1),
            )
            rows = cur.fetchall()
            if cursor is None and len(rows) <= limit:
                total = len(rows)
            else:
                cur.execute(
                    "SELECT COUNT(*) AS total FROM translation_jobs WHERE user_id=%s",
                    (user_id,),
                )
                total = cur.fetchone()["total"]
        page = [_job(row) for row in rows[:limit]]
        next_cursor = (
            make_cursor(page[-1].created_at, page[-1].id) if len(rows) > limit else None
        )
        return page, next_cursor, total

    def delete(self, job_id, user_id):
        """与同账号建任务串行，锁定目标任务后解除章段、成品和原书引用。"""
        with transaction() as cur:
            cur.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (user_id,))
            cur.execute(
                """SELECT j.id,j.upload_id,u.source_storage_key
                   FROM translation_jobs j JOIN job_uploads u ON u.id=j.upload_id
                   WHERE j.id=%s AND j.user_id=%s FOR UPDATE""",
                (job_id, user_id),
            )
            job = cur.fetchone()
            if job is None:
                raise ApiError(404, ErrorCode.JOB_NOT_FOUND, "任务不存在。")
            cur.execute(
                """DELETE p FROM job_paragraphs p JOIN job_chapters c ON c.id=p.chapter_id
                   WHERE c.job_id=%s""", (job_id,),
            )
            cur.execute("DELETE FROM job_chapters WHERE job_id=%s", (job_id,))
            cur.execute("DELETE FROM job_artifacts WHERE job_id=%s", (job_id,))
            cur.execute("DELETE FROM translation_jobs WHERE id=%s AND user_id=%s", (job_id, user_id))
            cur.execute("DELETE FROM job_uploads WHERE id=%s AND user_id=%s", (job["upload_id"], user_id))
        return DeletedFiles([job["source_storage_key"]], [job["id"]])

    def set_pending(self, job_id, user_id):
        """将可重试的失败任务重新排队，并发重复请求返回冲突。"""
        with transaction() as cur:
            cur.execute(
                """UPDATE translation_jobs SET status='pending',failure_code=NULL,failure_retryable=FALSE
                        WHERE id=%s AND user_id=%s AND status='failed' AND failure_retryable=TRUE""",
                (job_id, user_id),
            )
            changed = cur.rowcount
            cur.execute(
                _JOB_DETAIL + "WHERE j.id=%s AND j.user_id=%s", (job_id, user_id)
            )
            row = cur.fetchone()
            if not row:
                raise ApiError(404, ErrorCode.JOB_NOT_FOUND, "任务不存在。")
            if not changed:
                raise ApiError(409, ErrorCode.JOB_NOT_RETRYABLE, "当前任务无法重试。")
            return _job(row)

    def preview(self, job_id, user_id, chapter_order, page, page_size):
        """按章返回当前账号已完成任务的原译文分页。"""
        with transaction() as cur:
            cur.execute(
                """SELECT c.id,c.chapter_order,c.title FROM job_chapters c
                JOIN translation_jobs j ON j.id=c.job_id WHERE j.id=%s AND j.user_id=%s AND j.status='succeeded'
                ORDER BY c.chapter_order""",
                (job_id, user_id),
            )
            chapters = cur.fetchall()
            chapter = next(
                (c for c in chapters if c["chapter_order"] == chapter_order), None
            )
            if chapter is None:
                raise ApiError(404, ErrorCode.CHAPTER_NOT_FOUND, "章节不存在。")
            cur.execute(
                "SELECT COUNT(*) AS n FROM job_paragraphs WHERE chapter_id=%s",
                (chapter["id"],),
            )
            count = cur.fetchone()["n"]
            offset = min((page - 1) * page_size, count)
            cur.execute(
                """SELECT paragraph_order,source_text,target_text FROM job_paragraphs
                        WHERE chapter_id=%s ORDER BY paragraph_order LIMIT %s OFFSET %s""",
                (chapter["id"], page_size, offset),
            )
            return PreviewResponse(
                chapters=chapters,
                chapter_order=chapter_order,
                page=page,
                page_size=page_size,
                total_paragraphs=count,
                paragraphs=list(cur.fetchall()),
            )

    @staticmethod
    def _reader_job(cur, job_id, user_id, *, lock=False):
        cur.execute(
            "SELECT status FROM translation_jobs WHERE id=%s AND user_id=%s"
            + (" FOR UPDATE" if lock else ""),
            (job_id, user_id),
        )
        row = cur.fetchone()
        if not row:
            raise ApiError(404, ErrorCode.JOB_NOT_FOUND, "任务不存在。")
        if row["status"] != "succeeded":
            raise ApiError(409, ErrorCode.JOB_NOT_READY, "任务尚未完成，暂无法阅读。")

    @staticmethod
    def _position(cur, job_id):
        cur.execute(
            """SELECT chapter_order,paragraph_order,language,version,updated_at
               FROM reading_progress WHERE job_id=%s""",
            (job_id,),
        )
        row = cur.fetchone()
        if not row:
            return None
        row["updated_at"] = row["updated_at"].replace(tzinfo=UTC)
        return ReadingProgress(**row)

    def reading_progress(self, job_id, user_id):
        """在同一快照中校验任务归属并读取跨设备位置。"""
        with transaction(repeatable_read=True) as cur:
            self._reader_job(cur, job_id, user_id)
            return self._position(cur, job_id)

    def save_progress(self, job_id, user_id, position: ReadingPosition):
        """通过任务行锁串行化首次保存、版本更新和删除操作。"""
        with transaction() as cur:
            self._reader_job(cur, job_id, user_id, lock=True)
            saved = self._position(cur, job_id)
            if position.version != (saved.version if saved else 0):
                raise ApiError(409, ErrorCode.READING_PROGRESS_CONFLICT, "阅读进度已在其他设备更新。")
            cur.execute(
                """SELECT 1 FROM job_chapters c JOIN job_paragraphs p ON p.chapter_id=c.id
                   WHERE c.job_id=%s AND c.chapter_order=%s AND p.paragraph_order=%s""",
                (job_id, position.chapter_order, position.paragraph_order),
            )
            if not cur.fetchone():
                raise ApiError(422, ErrorCode.READING_POSITION_INVALID, "阅读位置不存在。")
            cur.execute(
                """INSERT INTO reading_progress(job_id, chapter_order, paragraph_order, language)
                   VALUES (%s,%s,%s,%s) AS incoming
                   ON DUPLICATE KEY UPDATE chapter_order=incoming.chapter_order,
                   paragraph_order=incoming.paragraph_order, language=incoming.language,
                   version=reading_progress.version+1""",
                (job_id, position.chapter_order, position.paragraph_order, position.language),
            )
            return self._position(cur, job_id)

    def artifact(self, job_id, user_id, fmt):
        """取得已完成任务中指定成品的相对存储键和字节数。"""
        with transaction() as cur:
            cur.execute(
                """SELECT a.storage_key,a.size_bytes FROM job_artifacts a JOIN translation_jobs j ON j.id=a.job_id
                           WHERE j.id=%s AND j.user_id=%s AND j.status='succeeded' AND a.format=%s""",
                (job_id, user_id, fmt),
            )
            row = cur.fetchone()
            return (row["storage_key"], row["size_bytes"]) if row else None


def build_mysql_repositories():
    """装配无连接状态的服务仓库，每次操作独立提交。"""
    return Repositories(MySQLUsers(), MySQLSessions(), MySQLUploads(), MySQLJobs())
