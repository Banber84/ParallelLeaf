#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""通过本机的管理员接口查看 Worker 和任务队列。"""

import argparse
import sys
from time import sleep

import requests
from tabulate import tabulate

from api.config import get_settings
from api.schemas.monitor import MonitorSnapshot

STATES = {
    "idle": "空闲", "busy": "处理中", "error": "轮询异常",
    "stopped": "已停止", "offline": "心跳超时",
}


def fetch_snapshot(port: int, token: str) -> MonitorSnapshot:
    """只请求本机 API，避免经代理或重定向转发监控令牌。"""
    with requests.Session() as session:
        session.trust_env = False
        response = session.get(
            f"http://127.0.0.1:{port}/api/v1/admin/monitor",
            headers={"Authorization": f"Bearer {token}"},
            timeout=5,
            allow_redirects=False,
        )
        if response.status_code == 401:
            raise RuntimeError("管理员监控令牌无效。")
        if response.status_code == 404:
            raise RuntimeError("监控接口未启用，请检查 API 的 MONITOR_TOKEN。")
        if response.status_code != 200:
            raise RuntimeError(f"监控请求失败，HTTP 状态码为 {response.status_code}。")
        return MonitorSnapshot.model_validate_json(response.content)


def render(snapshot: MonitorSnapshot) -> str:
    """用表格展示队列、心跳、失败原因和文件登记量。"""
    q = snapshot.queue
    active = sum(w.state in ("busy", "idle") for w in snapshot.workers)
    pending = q.oldest_pending_seconds if q.oldest_pending_seconds is not None else "—"
    lines = [
        f"ParallelLeaf  ·  {snapshot.sampled_at:%Y-%m-%d %H:%M:%S} UTC",
        tabulate(
            [[q.pending, pending, q.running, q.succeeded, q.failed, q.retryable, q.expired_leases]],
            ["排队", "最久等待（秒）", "处理", "成功", "失败", "可重试", "租约过期"],
            tablefmt="simple",
        ),
        f"解析 {q.parsing}  ·  翻译 {q.translating}  ·  导出 {q.exporting}  ·  可用进程 {active}",
    ]
    if not active:
        lines.append("当前没有正常上报的空闲或处理中 Worker。")
    if snapshot.workers:
        rows = [
            [w.worker_id[:8], STATES[w.state], w.translation_mode,
             w.last_seen_at.strftime("%m-%d %H:%M:%S"),
             w.last_run_ms if w.last_run_ms is not None else "—"]
            for w in snapshot.workers
        ]
        lines.append(tabulate(rows, ["进程", "状态", "翻译模式", "最近心跳（UTC）", "上次处理（毫秒）"]))
    if snapshot.failures:
        lines.append(tabulate(snapshot.failures.items(), ["失败原因", "任务数"]))
    lines.append(f"已登记原书 {snapshot.upload_bytes:,} 字节  ·  成品 {snapshot.artifact_bytes:,} 字节")
    return "\n\n".join(lines)


def main() -> int:
    """默认读取一次，使用 --watch 可按指定秒数持续查看。"""
    parser = argparse.ArgumentParser(description="查看本机 Worker 与翻译任务队列")
    parser.add_argument("--port", type=int, default=8000, help="本机 API 端口")
    parser.add_argument("--watch", type=int, help="每次刷新间隔的秒数，最少 2 秒")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or (args.watch is not None and args.watch < 2):
        parser.error("端口应为 1 到 65535，刷新间隔至少为 2 秒。")
    token = get_settings().monitor_token.get_secret_value().strip()
    if not token:
        parser.error("请设置管理员监控令牌 MONITOR_TOKEN。")
    try:
        while True:
            output = render(fetch_snapshot(args.port, token))
            if args.watch and sys.stdout.isatty():
                print("\033[2J\033[H", end="")
            print(output, flush=True)
            if not args.watch:
                return 0
            sleep(args.watch)
    except KeyboardInterrupt:
        return 0
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
    except (requests.RequestException, ValueError):
        print("无法读取监控数据，请检查本机 API 和端口。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
