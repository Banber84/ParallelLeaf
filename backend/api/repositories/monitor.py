#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""只读查询进程心跳与任务队列，按数据库的 UTC 时钟计算等待时间。"""

from datetime import UTC

from api.database import transaction
from api.schemas.monitor import MonitorSnapshot, WorkerState


def read_snapshot() -> MonitorSnapshot:
    """聚合最近一天的 Worker 状态和当前数据库中保留的任务。"""
    with transaction(repeatable_read=True) as cur:
        cur.execute("SELECT UTC_TIMESTAMP(6) AS sampled_at")
        now = cur.fetchone()["sampled_at"]
        cur.execute(
            """SELECT worker_id,translation_mode,started_at,last_seen_at,last_run_ms,
                      CASE WHEN state='stopped' THEN 'stopped'
                           WHEN last_seen_at < %s - INTERVAL 30 SECOND THEN 'offline'
                           ELSE state END AS state
               FROM worker_heartbeats WHERE last_seen_at >= %s - INTERVAL 1 DAY
               ORDER BY last_seen_at DESC,worker_id""",
            (now, now),
        )
        workers = []
        for row in cur.fetchall():
            for key in ("started_at", "last_seen_at"):
                row[key] = row[key].replace(tzinfo=UTC)
            workers.append(WorkerState(**row))
        cur.execute(
            """SELECT COUNT(IF(status='pending',1,NULL)) AS pending,
                      COUNT(IF(status='running',1,NULL)) AS running,
                      COUNT(IF(status='succeeded',1,NULL)) AS succeeded,
                      COUNT(IF(status='failed',1,NULL)) AS failed,
                      COUNT(IF(status='failed' AND failure_retryable,1,NULL)) AS retryable,
                      COUNT(IF(status='running' AND lease_expires_at<=%s,1,NULL)) AS expired_leases,
                      TIMESTAMPDIFF(SECOND,MIN(IF(status='pending',updated_at,NULL)),%s)
                          AS oldest_pending_seconds,
                      COUNT(IF(status='running' AND stage='parsing',1,NULL)) AS parsing,
                      COUNT(IF(status='running' AND stage='translating',1,NULL)) AS translating,
                      COUNT(IF(status='running' AND stage='exporting',1,NULL)) AS exporting
               FROM translation_jobs""",
            (now, now),
        )
        queue = cur.fetchone()
        cur.execute(
            """SELECT failure_code,COUNT(*) AS n FROM translation_jobs WHERE status='failed'
               GROUP BY failure_code ORDER BY n DESC,failure_code"""
        )
        failures = {r["failure_code"]: r["n"] for r in cur.fetchall()}
        cur.execute(
            """SELECT (SELECT COALESCE(SUM(size_bytes),0) FROM job_uploads) AS upload_bytes,
                      (SELECT COALESCE(SUM(size_bytes),0) FROM job_artifacts) AS artifact_bytes"""
        )
        return MonitorSnapshot(
            sampled_at=now.replace(tzinfo=UTC), workers=workers, queue=queue,
            failures=failures, **cur.fetchone(),
        )
