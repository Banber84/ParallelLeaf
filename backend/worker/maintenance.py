#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor QiHao

"""清理未使用的到期上传，或在停写期间核对未被引用的已发布文件。"""

import argparse
from pathlib import Path

from api.config import get_settings
from api.database import transaction


def expire_uploads():
    """与建任务共用上传行锁，确认提交成功后才移除原书文件。"""
    with transaction() as cur:
        cur.execute("""SELECT u.id,u.source_storage_key FROM job_uploads u
                    WHERE u.expires_at <= UTC_TIMESTAMP(6) AND NOT EXISTS
                    (SELECT 1 FROM translation_jobs j WHERE j.upload_id=u.id)
                    ORDER BY u.expires_at LIMIT 100 FOR UPDATE OF u SKIP LOCKED""")
        expired = cur.fetchall()
        cur.executemany(
            "DELETE FROM job_uploads WHERE id=%s", [(row["id"],) for row in expired]
        )
    for row in expired:
        (get_settings().storage_root / row["source_storage_key"]).unlink(
            missing_ok=True
        )
    return len(expired)


def orphans(root: Path):
    """在所有 API 和 Worker 停写后找出未登记文件，包含中断的临时文件。"""
    with transaction() as cur:
        cur.execute("""SELECT source_storage_key AS storage_key FROM job_uploads
                       UNION ALL SELECT storage_key FROM job_artifacts""")
        registered = {row["storage_key"] for row in cur.fetchall()}
    for directory in ("uploads", "artifacts"):
        for path in (root / directory).rglob("*"):
            if path.is_file() and path.relative_to(root).as_posix() not in registered:
                yield path


def main():
    """默认显示孤立文件，显式指定清理选项时删除。"""
    parser = argparse.ArgumentParser(
        description="请先停止所有 API 和 Worker，再核对共享卷。"
    )
    parser.add_argument("--delete", action="store_true", help="删除列出的未引用文件")
    args = parser.parse_args()
    for path in orphans(get_settings().storage_root):
        print(path)
        if args.delete:
            path.unlink()


if __name__ == "__main__":
    main()
