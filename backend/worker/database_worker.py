#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor QiHao
# @contributor Banber84

"""轮询 MySQL 队列，从同一份有序原译文生成两种受保护的成品。"""

import argparse
import logging
import time
from collections import defaultdict
from itertools import groupby
from pathlib import Path
from threading import Event, Thread
from zipfile import BadZipFile

from pymysql import MySQLError

from api.config import get_settings
from api.database import CommitUncertain
from worker import queue
from worker.exporters import export_epub, export_pdf, validate_artifact
from worker.heartbeat import WorkerHeartbeat
from worker.maintenance import expire_uploads
from worker.parsers import parse_book
from worker.translation import (
    TranslationError,
    batches,
    create_translator,
    translate_filtered,
    pieces,
)

logger = logging.getLogger(__name__)


def translate_pending(claim, rows, translate):
    """按章分批提交，长段全部片段齐全后写回一个段落。"""

    def submit(batch):
        # 过滤混排段落后可能产生多个请求，重试也要重新校验本次认领。
        queue.renew(claim)
        return translate(batch)

    cache = {
        row["source_text"]: row["target_text"]
        for row in rows
        if row["target_text"] is not None
    }
    for _, chapter in groupby(rows, key=lambda row: row["chapter_id"]):
        parts_by_id = {}
        waiting = defaultdict(list)
        remaining = {}
        ready = []
        for row in chapter:
            if row["target_text"] is not None:
                continue
            paragraph_id = row["id"]
            source = row["source_text"]
            if source in cache:
                ready.append((paragraph_id, cache[source]))
                continue
            parts = list(pieces(source))
            parts_by_id[paragraph_id] = parts
            missing = dict.fromkeys(part for part in parts if part not in cache)
            remaining[paragraph_id] = len(missing)
            for part in missing:
                waiting[part].append(paragraph_id)
            if not missing:
                ready.append((paragraph_id, "".join(cache[part] for part in parts)))
        if ready:
            queue.save_translations(claim, ready)
        for batch in batches(waiting):
            values = translate_filtered(batch, submit)
            cache.update(zip(batch, values, strict=True))
            ready = []
            for part in batch:
                for paragraph_id in waiting[part]:
                    remaining[paragraph_id] -= 1
                    if remaining[paragraph_id] == 0:
                        target = "".join(cache[p] for p in parts_by_id[paragraph_id])
                        ready.append((paragraph_id, target))
            if ready:
                queue.save_translations(claim, ready)


def publish(claim, rows, existing):
    """校验已登记文件，每个执行实例只发布到自己的独立目录。"""
    root = get_settings().storage_root
    bodies = []
    for _, group in groupby(rows, key=lambda row: row["chapter_id"]):
        chapter = list(group)
        title = chapter[0]["title"]
        bodies.append(
            (
                title,
                [(r["source_text"], r["target_text"]) for r in chapter],
            )
        )
    directory = root / "artifacts" / claim.id / claim.token.hex()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for fmt in ("epub", "pdf"):
        artifact = existing.get(fmt)
        if artifact:
            path = root / artifact["storage_key"]
            try:
                validate_artifact(path, fmt)
                valid = path.stat().st_size == artifact["size_bytes"]
            except (OSError, ValueError, RuntimeError, BadZipFile, KeyError):
                valid = False
            if valid:
                queue.register_artifact(
                    claim,
                    fmt,
                    artifact["storage_key"],
                    artifact["size_bytes"],
                    fmt == "pdf",
                )
                continue
        path = directory / f"book.{fmt}"
        staging = directory / f"staging.{fmt}"
        if fmt == "epub":
            export_epub(staging, Path(claim.title).stem, bodies, claim.id)
        else:
            export_pdf(staging, bodies)
        validate_artifact(staging, fmt)
        staging.replace(path)
        try:
            queue.register_artifact(
                claim,
                fmt,
                path.relative_to(root).as_posix(),
                path.stat().st_size,
                fmt == "pdf",
            )
        except queue.LeaseLost:
            # 任务可能在导出期间被删除，此文件尚未登记。
            path.unlink(missing_ok=True)
            raise


def run_claim(claim, translate):
    """执行一次认领，后台定期续租，失去租约后由新实例接手。"""
    stop = Event()

    def heartbeat():
        while not stop.wait(get_settings().worker_lease_seconds / 3):
            try:
                queue.renew(claim)
                queue.recover_expired()
            except queue.LeaseLost:
                return
            except Exception:
                logger.exception("续租异常（任务 %s）", claim.id)
                return

    thread = Thread(target=heartbeat, daemon=True)
    thread.start()
    stage = "parsing"
    try:
        rows = queue.paragraphs(claim)
        if not rows:
            settings = get_settings()
            source = settings.storage_root / claim.source_key
            chapters = parse_book(
                source.read_bytes(), source.suffix, settings.max_epub_expanded_bytes
            )
            queue.save_chapters(claim, chapters)
            rows = queue.paragraphs(claim)
        stage = "translating"
        translate_pending(claim, rows, translate)
        stage = "exporting"
        artifacts = queue.start_export(claim)
        publish(claim, queue.paragraphs(claim), artifacts)
    except queue.LeaseLost:
        logger.info("任务租约已结束 %s", claim.id)
    except (CommitUncertain, MySQLError):
        # 下次扫描依据数据库中的实际提交结果恢复。
        raise
    except Exception as exc:
        if isinstance(exc, TranslationError):
            # 只记录稳定错误码，服务商返回的原始异常可能包含请求内容。
            logger.error("任务 %s 在 %s 阶段失败，错误码 %s", claim.id, stage, exc.code)
        else:
            logger.exception("任务 %s 在 %s 阶段失败", claim.id, stage)
        if stage == "parsing" and isinstance(exc, OSError):
            code = "WORKER_INTERRUPTED"
        elif isinstance(exc, TranslationError):
            code = exc.code
        elif stage == "parsing":
            code = (
                "EMPTY_BOOK"
                if str(exc).startswith("EMPTY_BOOK")
                else "INVALID_SOURCE_FILE"
            )
        else:
            code = (
                "EXPORT_FAILED" if stage == "exporting" else "TRANSLATION_UNAVAILABLE"
            )
        try:
            queue.fail(claim, code, stage != "parsing" or code == "WORKER_INTERRUPTED")
        except queue.LeaseLost:
            logger.info("记录失败前任务租约已结束 %s", claim.id)
    finally:
        stop.set()
        thread.join()


def main():
    """持续处理数据库任务，单次模式最多认领一个任务。"""
    parser = argparse.ArgumentParser(description="处理 MySQL 中的双语书任务")
    parser.add_argument("--once", action="store_true", help="执行一次扫描后退出")
    parser.add_argument("--translations", type=Path, help="使用离线样书词典")
    args = parser.parse_args()
    try:
        settings = get_settings()
        _, translate = create_translator(settings, args.translations)
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    mode = "fixture" if args.translations else settings.translation_mode
    print(f"Worker 翻译模式为 {mode}。", flush=True)
    with WorkerHeartbeat(mode) as heartbeat:
        while True:
            try:
                queue.recover_expired()
                expire_uploads()
                claim = queue.claim_next()
                if claim:
                    heartbeat.update("busy")
                    run_claim(claim, translate)
                heartbeat.update("idle")
            except Exception:
                heartbeat.update("error")
                if args.once:
                    raise
                logger.exception("数据库任务轮询失败")
                claim = None
            if args.once:
                return
            if not claim:
                time.sleep(settings.worker_poll_seconds)


if __name__ == "__main__":
    main()
