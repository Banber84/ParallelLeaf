#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""从同一份有序的双语内容生成 EPUB 目录、章节和可分页的 PDF。"""

from datetime import UTC, datetime
from html import escape
from pathlib import Path

import pymupdf
from ebooklib import epub

from worker.parsers import Chapter
from worker.translation import pieces


def chapter_body(chapter: Chapter, translations: dict[str, str]) -> str:
    """按原文在上、译文在下的顺序生成转义后的章段。"""
    blocks = [f"<h1>{escape(chapter.title)}</h1>"]
    for source in chapter.paragraphs:
        target = "".join(translations[text] for text in pieces(source))
        blocks.extend(
            [
                f'<p lang="en">{escape(source)}</p>',
                f'<p lang="zh-Hans" class="translation">{escape(target)}</p>',
            ]
        )
    return "\n".join(blocks)


def export_epub(path: Path, title: str, bodies: list[tuple[str, str]], identifier: str):
    """写出带章节导航和阅读顺序的 EPUB。"""
    book = epub.EpubBook()
    book.set_identifier(identifier)
    book.set_title(title)
    book.set_language("en")
    book.add_metadata("DC", "language", "zh-Hans")
    chapters = []
    for index, (name, body) in enumerate(bodies, 1):
        chapter = epub.EpubHtml(
            title=name, file_name=f"chapter-{index}.xhtml", lang="en"
        )
        chapter.content = body
        book.add_item(chapter)
        chapters.append(chapter)
    book.toc = chapters
    book.spine = chapters
    book.add_item(epub.EpubNav())
    book.add_item(epub.EpubNcx())
    epub.write_epub(
        str(path), book, {"raise_exceptions": True, "mtime": datetime.now(UTC)}
    )


def export_pdf(path: Path, bodies: list[tuple[str, str]]):
    """用 MuPDF 的字体回退和文本排版生成含中英文字层的 PDF。"""
    page = pymupdf.paper_rect("a5")
    frame = page + (42, 42, -42, -42)
    css = """
        body, h1, p { overflow-wrap: break-word; }
        body { font-family: serif; font-size: 11pt; line-height: 1.45; }
        h1 { font-size: 17pt; margin-bottom: 16pt; }
        p { margin: 0 0 4pt; }
        p.translation { color: #29483f; margin: 0 0 11pt; }
    """
    writer = pymupdf.DocumentWriter(str(path))
    try:
        for _, body in bodies:
            story = pymupdf.Story(html=body, user_css=css)
            story.write(writer, lambda *_: (page, frame, None))
    finally:
        writer.close()
