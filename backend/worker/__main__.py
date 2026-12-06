#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""通过 python -m worker 运行一本本地电子书。"""

import argparse
import hashlib
import sys
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from api.config import get_settings
from worker.pipeline import run_book
from worker.translation import deepl_translator, fixture_translator


def main() -> int:
    """根据命令行选择翻译服务和任务目录，失败时返回非零退出码。"""
    parser = argparse.ArgumentParser(description="本地英译中电子书 Worker")
    parser.add_argument("source", type=Path, help="原书路径（TXT、EPUB 或 PDF）")
    parser.add_argument("--output", required=True, type=Path, help="本次任务专用目录")
    parser.add_argument(
        "--translations", type=Path, help="使用指定英中 JSON 词典离线测试"
    )
    args = parser.parse_args()
    try:
        if args.translations:
            raw = args.translations.read_bytes()
            profile = "fixture-v1:" + hashlib.sha256(raw).hexdigest()
            translate = fixture_translator(raw)
        else:
            profile = "deepl:EN:ZH-HANS:v1"
            translate = deepl_translator(
                get_settings().deepl_auth_key.get_secret_value()
            )
        job = run_book(args.source, args.output, profile, translate)
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        RuntimeError,
        ParseError,
        BadZipFile,
    ) as exc:
        print(f"Worker 失败：{exc}", file=sys.stderr)
        return 1
    count = sum(len(ch.paragraphs) for ch in job.chapters)
    print(
        f"已完成 {len(job.chapters)} 章、{count} 段。成品保存在 {args.output.resolve()}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
