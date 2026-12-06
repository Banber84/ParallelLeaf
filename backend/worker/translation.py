#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""将英文段落组成有界批次，通过 DeepL 或离线样书词典取得译文。"""

import json
from collections.abc import Iterable, Iterator

import deepl

# 给语言参数、JSON 转义和 SDK 添加的字段留出空间。
MAX_BATCH_BYTES = 100 * 1024
MAX_BATCH_ITEMS = 50
MAX_PIECE_CHARS = 6000


class TranslationError(ValueError):
    """携带项目错误码与可展示原因的翻译异常。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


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


def deepl_translator(key: str):
    """创建服务端 DeepL 调用，网络重试和超时由 SDK 统一控制。"""
    if not key:
        raise ValueError("请设置 DEEPL_AUTH_KEY，或使用 --translations 运行离线样书。")
    client = deepl.DeepLClient(key, max_retries=2, timeout_s=20)

    def translate(texts):
        try:
            results = client.translate_text(
                texts, source_lang="EN", target_lang="ZH-HANS"
            )
        except deepl.QuotaExceededException as exc:
            raise TranslationError(
                "TRANSLATION_UNAVAILABLE", "DeepL 字符额度已用尽，可在额度可用后续跑。"
            ) from exc
        except deepl.AuthorizationException as exc:
            raise TranslationError(
                "TRANSLATION_UNAVAILABLE", "DeepL 密钥无效或无权访问。"
            ) from exc
        except deepl.TooManyRequestsException as exc:
            raise TranslationError(
                "TRANSLATION_RATE_LIMITED", "DeepL 请求限流，稍后可续跑。"
            ) from exc
        except deepl.DeepLException as exc:
            raise TranslationError(
                "TRANSLATION_UNAVAILABLE",
                f"DeepL 翻译失败（{type(exc).__name__}），已完成批次可复用。",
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
        except KeyError as exc:
            raise ValueError("离线词典缺少当前段落的译文。") from exc

    return translate
