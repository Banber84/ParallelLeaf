#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""执行单个本地任务，以原子替换的检查点保存已完成的翻译批次和成品。"""

import hashlib
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pymupdf
from filelock import FileLock, Timeout
from pydantic import BaseModel, Field, computed_field

from api.config import get_settings
from worker.exporters import chapter_body, export_epub, export_pdf
from worker.parsers import Chapter, parse_book
from worker.translation import TranslationError, batches, pieces


class BookJob(BaseModel):
    """本地检查点。持久化原文、已取得的译文和完成校验的成品摘要。"""

    source_hash: str
    source_format: str
    translation_profile: str
    title: str
    chapters: list[Chapter]
    translations: dict[str, str] = Field(default_factory=dict)
    artifacts: dict[str, str] = Field(default_factory=dict)
    failure_code: str | None = None
    failure_message: str | None = None
    status: str = "running"
    stage: str = "translating"

    @computed_field
    @property
    def total_paragraphs(self) -> int:
        """返回已解析的总段落数。"""
        return sum(len(ch.paragraphs) for ch in self.chapters)

    @computed_field
    @property
    def completed_paragraphs(self) -> int:
        """只有所有片段均有译文时才计入已完成段落。"""
        return sum(
            all(text in self.translations for text in pieces(paragraph))
            for chapter in self.chapters
            for paragraph in chapter.paragraphs
        )


def _save(job, path):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(job.model_dump_json(indent=2), encoding="utf-8")
    temporary.replace(path)


def _digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _export(job, directory, checkpoint):
    bodies = [(ch.title, chapter_body(ch, job.translations)) for ch in job.chapters]
    for fmt in ("epub", "pdf"):
        target = directory / f"book.{fmt}"
        if target.is_file() and job.artifacts.get(fmt) == _digest(target):
            continue
        with TemporaryDirectory(dir=directory) as staging:
            temp = Path(staging) / target.name
            if fmt == "epub":
                export_epub(temp, job.title, bodies, job.source_hash)
                with ZipFile(temp) as book:
                    if (
                        book.testzip()
                        or book.read("mimetype") != b"application/epub+zip"
                    ):
                        raise ValueError("生成的 EPUB 无法读取。")
            else:
                export_pdf(temp, bodies)
                with pymupdf.open(temp) as doc:
                    if not len(doc) or not all(page.get_text().strip() for page in doc):
                        raise ValueError("生成的 PDF 缺少可读文字。")
            digest = _digest(temp)
            temp.replace(target)
            job.artifacts[fmt] = digest
            _save(job, checkpoint)


def run_book(
    source: Path,
    directory: Path,
    profile: str,
    translate: Callable[[list[str]], list[str]],
) -> BookJob:
    """运行或恢复指定目录的任务，同一任务同时只允许一个本地进程写入。"""
    settings = get_settings()
    with source.open("rb") as stream:
        data = stream.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise ValueError("原书超过上传大小上限。")
    source_hash = hashlib.sha256(data).hexdigest()
    suffix = source.suffix.lower()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    checkpoint = directory / "job.json"
    lock = FileLock(directory / ".worker.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout as exc:
        raise ValueError("该任务目录正在被其他 Worker 使用。") from exc
    try:
        if checkpoint.exists():
            job = BookJob.model_validate_json(checkpoint.read_bytes())
            if (job.source_hash, job.source_format, job.translation_profile) != (
                source_hash,
                suffix,
                profile,
            ):
                raise ValueError("任务目录已关联不同的原书或翻译配置，请指定新目录。")
        else:
            if any(
                p.name not in {".worker.lock", "job.tmp"} for p in directory.iterdir()
            ):
                raise ValueError("新任务需要空目录。")
            job = BookJob(
                source_hash=source_hash,
                source_format=suffix,
                translation_profile=profile,
                title=source.stem,
                chapters=parse_book(data, suffix, settings.max_epub_expanded_bytes),
            )
        job.status = "running"
        job.failure_code = None
        job.failure_message = None
        job.stage = "translating"
        _save(job, checkpoint)
        try:
            for chapter in job.chapters:
                pending = dict.fromkeys(
                    text
                    for paragraph in chapter.paragraphs
                    for text in pieces(paragraph)
                    if text not in job.translations
                )
                for batch in batches(pending):
                    values = translate(batch)
                    if (
                        not isinstance(values, list)
                        or len(values) != len(batch)
                        or not all(isinstance(v, str) and v.strip() for v in values)
                    ):
                        raise ValueError("翻译服务返回的条数不符或译文为空。")
                    job.translations.update(zip(batch, values, strict=True))
                    _save(job, checkpoint)
            job.stage = "exporting"
            _save(job, checkpoint)
            _export(job, directory, checkpoint)
        except Exception as exc:
            if isinstance(exc, TranslationError):
                job.failure_code = exc.code
            elif job.stage == "exporting":
                job.failure_code = "EXPORT_FAILED"
            else:
                job.failure_code = "TRANSLATION_UNAVAILABLE"
            job.failure_message = str(exc)
            job.status = "failed"
            _save(job, checkpoint)
            raise
        job.status = "succeeded"
        _save(job, checkpoint)
        return job
    finally:
        lock.release()
