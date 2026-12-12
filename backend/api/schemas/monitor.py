#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""管理员查看的 Worker 和全局队列快照。"""

from typing import Literal

from pydantic import BaseModel

from api.schemas.common import UtcDatetime


class WorkerState(BaseModel):
    """单个进程的心跳，离线状态在查询时判定。"""

    worker_id: str
    translation_mode: str
    state: Literal["idle", "busy", "error", "offline", "stopped"]
    started_at: UtcDatetime
    last_seen_at: UtcDatetime
    last_run_ms: int | None


class QueueStats(BaseModel):
    """全部账号的任务计数，不包含任何任务明细。"""

    pending: int
    running: int
    succeeded: int
    failed: int
    retryable: int
    expired_leases: int
    oldest_pending_seconds: int | None
    parsing: int
    translating: int
    exporting: int


class MonitorSnapshot(BaseModel):
    """同一读快照中的进程、队列、失败原因与已登记的存储量。"""

    sampled_at: UtcDatetime
    workers: list[WorkerState]
    queue: QueueStats
    failures: dict[str, int]
    upload_bytes: int
    artifact_bytes: int
