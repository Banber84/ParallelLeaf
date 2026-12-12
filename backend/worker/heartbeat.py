#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""独立上报数据库 Worker 的运行状态，不参与任务租约和认领。"""

import logging
from threading import Event, Thread
from time import monotonic
from typing import Literal
from uuid import uuid4

from api.database import transaction

logger = logging.getLogger(__name__)
State = Literal["idle", "busy", "error", "stopped"]


class WorkerHeartbeat:
    """每个数据库 Worker 进程使用独立标识，状态变化时唤醒上报线程。"""

    def __init__(self, mode: str):
        self.worker_id = str(uuid4())
        self.mode = mode
        self._snapshot: tuple[State, int | None] = ("idle", None)
        self._busy_since = 0.0
        self._changed = Event()
        self._thread = Thread(target=self._run, name="worker-heartbeat", daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_):
        self.update("stopped")
        self._thread.join(timeout=2)

    def update(self, state: State) -> None:
        """主循环只更新内存快照，数据库故障不会阻塞任务处理。"""
        previous, elapsed = self._snapshot
        if state == previous:
            return
        if state == "busy":
            self._busy_since = monotonic()
        elif previous == "busy":
            elapsed = round((monotonic() - self._busy_since) * 1000)
        self._snapshot = (state, elapsed)
        self._changed.set()

    def _run(self) -> None:
        next_cleanup = 0.0
        while True:
            self._changed.clear()
            state, elapsed = self._snapshot
            try:
                with transaction() as cur:
                    cur.execute(
                        """INSERT INTO worker_heartbeats
                               (worker_id,translation_mode,state,last_run_ms)
                           VALUES (%s,%s,%s,%s) AS incoming
                           ON DUPLICATE KEY UPDATE state=incoming.state,
                               last_run_ms=incoming.last_run_ms,last_seen_at=UTC_TIMESTAMP(6)""",
                        (self.worker_id, self.mode, state, elapsed),
                    )
                if monotonic() >= next_cleanup:
                    with transaction() as cur:
                        cur.execute(
                            """DELETE FROM worker_heartbeats
                               WHERE last_seen_at < UTC_TIMESTAMP(6) - INTERVAL 1 DAY
                               ORDER BY last_seen_at LIMIT 1000"""
                        )
                    next_cleanup = monotonic() + 3600
            except Exception:
                logger.exception("Worker 心跳上报失败")
            if state == "stopped":
                return
            self._changed.wait(10)
