#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""将英文段落组成有界批次，通过 DeepL 或离线样书词典取得译文。"""

import hashlib
import json
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from itertools import groupby
from pathlib import Path
from time import sleep

import deepl
from requests.exceptions import Timeout as RequestTimeout

from api.config import Settings

# 给语言参数、JSON 转义和 SDK 添加的字段留出空间。
MAX_BATCH_BYTES = 100 * 1024
MAX_BATCH_ITEMS = 50
MAX_PIECE_CHARS = 6000
MAX_TRANSLATION_RETRIES = 2
SAMPLE_TRANSLATIONS = Path(__file__).resolve().parents[1] / "tests/fixtures/harbor-zh.json"


class TranslationError(ValueError):
    """携带项目错误码与可展示原因的翻译异常。"""

    def __init__(self, code: str, message: str, *, auto_retry: bool = False):
        super().__init__(message)
        self.code = code
        self.auto_retry = auto_retry


def pieces(paragraph: str) -> Iterator[str]:
    """长段优先从句末或空格拆分，返回的片段仍归属同一原文段落。"""
    start = 0
    while len(paragraph) - start > MAX_PIECE_CHARS:
        limit = start + MAX_PIECE_CHARS
        end = paragraph.rfind(". ", start + MAX_PIECE_CHARS // 2, limit)
        if end < 0:
            end = paragraph.rfind(" ", start + MAX_PIECE_CHARS // 2, limit)
        cut = end + 1 if end >= 0 else limit
        yield paragraph[start:cut].strip()
        start = cut
        while start < len(paragraph) and paragraph[start].isspace():
            start += 1
    if start < len(paragraph):
        yield paragraph[start:]


def batches(texts: Iterable[str]) -> Iterator[list[str]]:
    """按条数和序列化字节预算分批，保持输入顺序。"""
    batch = []
    size = 0
    for text in texts:
        cost = len(json.dumps(text, ensure_ascii=True)) + 2
        if batch and (len(batch) >= MAX_BATCH_ITEMS or size + cost > MAX_BATCH_BYTES):
            yield batch
            batch, size = [], 0
        batch.append(text)
        size += cost
    if batch:
        yield batch


def _english_char(char: str) -> bool:
    """识别拉丁字母、组合重音和英文行文常用的标点与空白。"""
    return (
        (char.isascii() and char.isprintable())
        or char.isspace()
        or unicodedata.name(char, "").startswith("LATIN ")
        or unicodedata.combining(char) != 0
        or char in "‘’“”–—…"
    )


def _translate_batch(batch, translate):
    """只重试当前请求，每次回到调用方以便数据库 Worker 校验租约。"""
    for attempt in range(MAX_TRANSLATION_RETRIES + 1):
        try:
            return translate(batch)
        except TranslationError as exc:
            if not exc.auto_retry or attempt == MAX_TRANSLATION_RETRIES:
                raise
            sleep(2**attempt)


def translate_filtered(texts, translate):
    """仅提交含拉丁字母的片段，按原位置拼回跳过的字符。"""
    layouts = []
    translations = {}
    for text in texts:
        layout = []
        for eligible, chars in groupby(text, _english_char):
            span = "".join(chars)
            if eligible and any(c.isalpha() for c in span):
                core = span.strip()
                translations[core] = None
                layout.extend((span[:len(span) - len(span.lstrip())], core,
                               span[len(span.rstrip()):]))
            else:
                layout.append(span)
        layouts.append(layout)
    for batch in batches(translations):
        values = _translate_batch(batch, translate)
        if (
            not isinstance(values, list)
            or len(values) != len(batch)
            or not all(isinstance(v, str) and v.strip() for v in values)
        ):
            raise ValueError("翻译服务返回的条数不符或译文为空。")
        translations.update(zip(batch, values, strict=True))
    return ["".join(translations.get(span, span) for span in layout) for layout in layouts]


def deepl_translator(key: str):
    """创建单次 DeepL 调用，交给 Worker 控制重试前的租约检查。"""
    key = key.strip()
    if not key:
        raise ValueError(
            "DeepL 模式需要 DEEPL_AUTH_KEY，离线验收请设置 TRANSLATION_MODE=fixture。"
        )
    client = deepl.DeepLClient(key, max_retries=0, timeout_s=20)

    def translate(texts):
        try:
            results = client.translate_text(
                texts, source_lang="EN", target_lang="ZH-HANS"
            )
        except deepl.QuotaExceededException as exc:
            raise TranslationError(
                "TRANSLATION_QUOTA_EXCEEDED", "DeepL 字符额度已用尽，额度恢复后可续跑。"
            ) from exc
        except deepl.AuthorizationException as exc:
            raise TranslationError(
                "TRANSLATION_AUTH_FAILED", "DeepL 密钥无效或无权访问。"
            ) from exc
        except deepl.TooManyRequestsException as exc:
            raise TranslationError(
                "TRANSLATION_RATE_LIMITED",
                "DeepL 请求限流，稍后可续跑。",
                auto_retry=True,
            ) from exc
        except (TimeoutError, RequestTimeout) as exc:
            raise TranslationError(
                "TRANSLATION_TIMEOUT", "DeepL 翻译超时。", auto_retry=True
            ) from exc
        except deepl.DeepLException as exc:
            # SDK 将连接和读取超时包装为 ConnectionException。
            if exc.http_status_code in (408, 504) or isinstance(
                exc.__cause__, (TimeoutError, RequestTimeout)
            ):
                raise TranslationError(
                    "TRANSLATION_TIMEOUT", "DeepL 翻译超时。", auto_retry=True
                ) from exc
            raise TranslationError(
                "TRANSLATION_UNAVAILABLE",
                f"DeepL 翻译失败（{type(exc).__name__}），已完成批次可复用。",
                auto_retry=exc.should_retry or (exc.http_status_code or 0) >= 500,
            ) from exc
        return [item.text for item in results]

    return translate


def fixture_translator(raw: bytes):
    """从明确指定的英中对照文件读取译文，用于可重复的离线测试。"""
    entries = json.loads(raw)
    if not isinstance(entries, dict):
        raise TypeError("离线译文文件应为原文到译文的 JSON 对象。")

    def translate(texts):
        try:
            return [entries[text] for text in texts]
        except KeyError:
            # KeyError 包含原文，避免将正文写入异常日志。
            raise TranslationError(
                "FIXTURE_TRANSLATION_MISSING", "离线词典缺少当前段落的译文。"
            ) from None

    return translate


def create_translator(
    settings: Settings, translations: Path | None = None
) -> tuple[str, Callable[[list[str]], list[str]]]:
    """返回检查点使用的配置标识和翻译函数，命令行词典优先。"""
    if translations is None and settings.translation_mode == "deepl":
        return "deepl:EN:ZH-HANS:v1", deepl_translator(
            settings.deepl_auth_key.get_secret_value()
        )
    raw = (translations or SAMPLE_TRANSLATIONS).read_bytes()
    return "fixture-v1:" + hashlib.sha256(raw).hexdigest(), fixture_translator(raw)
