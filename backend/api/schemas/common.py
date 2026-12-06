#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""接口共用的枚举与字段类型。"""

from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated

from pydantic import PlainSerializer


class JobStatus(StrEnum):
    """任务状态。"""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class JobStage(StrEnum):
    """任务运行阶段，仅 running 状态携带。"""

    PARSING = "parsing"
    TRANSLATING = "translating"
    EXPORTING = "exporting"


class InputFormat(StrEnum):
    """支持的输入格式。"""

    TXT = "txt"
    PDF = "pdf"
    EPUB = "epub"


class DownloadFormat(StrEnum):
    """可下载的成品格式。"""

    EPUB = "epub"
    PDF = "pdf"


class Language(StrEnum):
    """翻译方向使用的语言代码。"""

    EN = "en"
    ZH = "zh"


def _serialize_utc(value: datetime) -> str:
    """把时间序列化为带 Z 的 UTC 字符串，与数据库保存 UTC 的约定一致。"""
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


UtcDatetime = Annotated[datetime, PlainSerializer(_serialize_utc, return_type=str)]
