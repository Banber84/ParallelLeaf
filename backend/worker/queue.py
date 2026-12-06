#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor QiHao

"""管理任务短事务、执行租约、已完成段落和成品登记。"""

import uuid
from contextlib import contextmanager
from dataclasses import dataclass

from api.config import get_settings
from api.database import transaction


class LeaseLost(Exception):
    """当前执行实例已失去写入权。"""


@dataclass(frozen=True)
class Claim:
    """仅供本次执行使用的令牌与原书元数据。"""

    id: str
    token: bytes
    source_key: str
    title: str


def claim_next():
    """锁定最早的可用任务，并在读取原书前提交认领。"""
    with transaction() as cur:
        cur.execute("""SELECT id,upload_id FROM translation_jobs WHERE status='pending'
                       ORDER BY created_at,id LIMIT 1 FOR UPDATE SKIP LOCKED""")
        row = cur.fetchone()
        if not row:
            return None
        token = uuid.uuid4().bytes
        cur.execute(
            """UPDATE translation_jobs SET status='running', stage=COALESCE(stage,'parsing'),
                    claim_token=%s,lease_expires_at=TIMESTAMPADD(SECOND,%s,UTC_TIMESTAMP(6)) WHERE id=%s""",
            (token, get_settings().worker_lease_seconds, row["id"]),
        )
        cur.execute(
            "SELECT source_storage_key,original_filename FROM job_uploads WHERE id=%s",
            (row["upload_id"],),
        )
        upload = cur.fetchone()
        return Claim(
            row["id"], token, upload["source_storage_key"], upload["original_filename"]
        )


@contextmanager
def owned(claim):
    """取行锁后按数据库当前时间验证令牌和租约，写入与检查同事务。"""
    with transaction() as cur:
        cur.execute(
            "SELECT status,claim_token,lease_expires_at FROM translation_jobs WHERE id=%s FOR UPDATE",
            (claim.id,),
        )
        row = cur.fetchone()
        cur.execute("SELECT UTC_TIMESTAMP(6) AS now")
        if (
            not row
            or row["status"] != "running"
            or row["claim_token"] != claim.token
            or row["lease_expires_at"] <= cur.fetchone()["now"]
        ):
            raise LeaseLost()
        yield cur


def renew(claim):
    """有效实例延长当前租约。"""
    with owned(claim) as cur:
        cur.execute(
            """UPDATE translation_jobs SET lease_expires_at=TIMESTAMPADD(SECOND,%s,UTC_TIMESTAMP(6))
                       WHERE id=%s""",
            (get_settings().worker_lease_seconds, claim.id),
        )


def recover_expired():
    """将已过期的执行标为可从原任务重试。"""
    with transaction() as cur:
        cur.execute("""UPDATE translation_jobs SET status='failed',failure_code='WORKER_INTERRUPTED',
                       failure_retryable=TRUE, claim_token=NULL,lease_expires_at=NULL
                       WHERE status='running' AND lease_expires_at <= UTC_TIMESTAMP(6)""")


def fail(claim, code, retryable):
    """记录失败并释放租约，保留已提交的阶段和数据。"""
    with owned(claim) as cur:
        cur.execute(
            """UPDATE translation_jobs SET status='failed',failure_code=%s,failure_retryable=%s,
                       claim_token=NULL,lease_expires_at=NULL WHERE id=%s""",
            (code, retryable, claim.id),
        )


def save_chapters(claim, chapters):
    """一次写入整书章段，阶段变更与解析结果同时可见。"""
    with owned(claim) as cur:
        for index, chapter in enumerate(chapters, 1):
            cur.execute(
                "INSERT INTO job_chapters(job_id,chapter_order,title) VALUES (%s,%s,%s)",
                (claim.id, index, chapter.title[:255]),
            )
            chapter_id = cur.lastrowid
            cur.executemany(
                """INSERT INTO job_paragraphs(chapter_id,paragraph_order,source_text)
                            VALUES (%s,%s,%s)""",
                [(chapter_id, n, text) for n, text in enumerate(chapter.paragraphs, 1)],
            )
        cur.execute(
            "UPDATE translation_jobs SET stage='translating' WHERE id=%s", (claim.id,)
        )


def paragraphs(claim):
    """读取有序章段，供翻译恢复、预览和双格式导出对齐。"""
    with transaction() as cur:
        cur.execute(
            """SELECT c.id AS chapter_id,c.title,p.id,p.source_text,p.target_text
                    FROM job_chapters c JOIN job_paragraphs p ON p.chapter_id=c.id
                    WHERE c.job_id=%s ORDER BY c.chapter_order,p.paragraph_order""",
            (claim.id,),
        )
        return list(cur.fetchall())


def save_translations(claim, results):
    """按稳定的段落编号写回完整译文，保留已完成的段落。"""
    with owned(claim) as cur:
        cur.executemany(
            """UPDATE job_paragraphs p JOIN job_chapters c ON c.id=p.chapter_id
                        SET p.target_text=%s WHERE p.id=%s AND c.job_id=%s AND p.target_text IS NULL""",
            [(text, paragraph_id, claim.id) for paragraph_id, text in results],
        )
        cur.execute(
            "UPDATE translation_jobs SET updated_at=UTC_TIMESTAMP(6) WHERE id=%s",
            (claim.id,),
        )


def start_export(claim):
    """确认译文完整，进入导出阶段并读取可复用成品。"""
    with owned(claim) as cur:
        cur.execute(
            """SELECT COUNT(*) AS total,COUNT(p.target_text) AS done FROM job_chapters c
                    JOIN job_paragraphs p ON p.chapter_id=c.id WHERE c.job_id=%s""",
            (claim.id,),
        )
        row = cur.fetchone()
        if not row["total"] or row["done"] != row["total"]:
            raise ValueError("任务仍有未完成的段落。")
        cur.execute(
            "UPDATE translation_jobs SET stage='exporting' WHERE id=%s", (claim.id,)
        )
        cur.execute(
            "SELECT format,storage_key,size_bytes FROM job_artifacts WHERE job_id=%s",
            (claim.id,),
        )
        return {item["format"]: item for item in cur.fetchall()}


def register_artifact(claim, fmt, key, size, final):
    """登记已校验文件。最后一个格式与任务成功状态在同一事务提交。"""
    with owned(claim) as cur:
        cur.execute(
            """INSERT INTO job_artifacts(job_id,format,storage_key,size_bytes)
                       VALUES (%s,%s,%s,%s) AS new ON DUPLICATE KEY UPDATE
                       created_at=IF(job_artifacts.storage_key=new.storage_key,job_artifacts.created_at,UTC_TIMESTAMP(6)),
                       storage_key=new.storage_key,size_bytes=new.size_bytes""",
            (claim.id, fmt, key, size),
        )
        if final:
            cur.execute(
                """UPDATE translation_jobs SET status='succeeded',claim_token=NULL,lease_expires_at=NULL
                           WHERE id=%s AND (SELECT COUNT(*) FROM job_artifacts WHERE job_id=%s)=2""",
                (claim.id, claim.id),
            )
            if cur.rowcount != 1:
                raise ValueError("成功任务必须具备两种已登记成品。")
