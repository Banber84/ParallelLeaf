#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor QiHao

"""在已创建的数据库中依序执行编号 SQL 并核对已登记迁移的摘要。"""

import hashlib
from pathlib import Path

from api.config import get_settings
from api.database import connect


def backfill_digests(connection):
    """从共享卷补录旧上传摘要，保留原上传、历史任务与成品。"""
    root = get_settings().storage_root
    with connection.cursor() as cur:
        cur.execute("""SELECT u.id,u.source_storage_key FROM job_uploads u
                       LEFT JOIN upload_digests d ON d.upload_id=u.id
                       WHERE d.upload_id IS NULL""")
        for row in cur.fetchall():
            try:
                with (root / row["source_storage_key"]).open("rb") as source:
                    digest = hashlib.file_digest(source, "sha256").digest()
            except FileNotFoundError:
                print(f"原书缺失，跳过摘要补录：{row['id']}")
                continue
            cur.execute("""INSERT INTO upload_digests(upload_id,sha256)
                           SELECT id,%s FROM job_uploads WHERE id=%s
                           ON DUPLICATE KEY UPDATE sha256=upload_digests.sha256""",
                        (digest, row["id"]))
            connection.commit()


def migrate():
    """串行执行迁移。连接关闭时释放迁移锁。"""
    with connect(migration=True) as connection, connection.cursor() as cur:
        cur.execute(
            "SELECT GET_LOCK(CONCAT('pl:', LEFT(SHA2(DATABASE(),256),60)), 30) AS acquired"
        )
        if cur.fetchone()["acquired"] != 1:
            raise RuntimeError("未取得数据库迁移锁。")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                name VARCHAR(128) PRIMARY KEY COMMENT '编号 SQL 文件名',
                checksum CHAR(64) NOT NULL COMMENT '已执行文件的 SHA-256',
                applied_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '执行时间（UTC）'
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='已执行的结构迁移'
        """)
        for path in sorted(Path(__file__).with_name("migrations").glob("[0-9]*.sql")):
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            cur.execute(
                "SELECT checksum FROM schema_migrations WHERE name=%s", (path.name,)
            )
            row = cur.fetchone()
            if row:
                if row["checksum"] != digest:
                    raise ValueError(f"已执行的迁移内容发生变化：{path.name}")
                print(f"已核对 {path.name}")
                continue
            # 交由 MySQL 解析 SQL 文件，逐个读取结果以捕获后续语句的错误。
            cur.execute(raw.decode("utf-8"))
            while cur.nextset():
                pass
            cur.execute(
                "INSERT INTO schema_migrations(name, checksum) VALUES (%s, %s)",
                (path.name, digest),
            )
            connection.commit()
            print(f"已应用 {path.name}")
        backfill_digests(connection)


if __name__ == "__main__":
    migrate()
