#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""从同一份有序的双语内容生成 EPUB 目录、章节和可分页的 PDF。"""

from collections.abc import Iterable
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from zipfile import ZipFile

import pymupdf
from ebooklib import epub

type BilingualChapters = list[tuple[str, list[tuple[str, str]]]]


EPUB_STYLES = """
.pair { margin: 0 0 1em; }
.pair p { margin: 0; overflow-wrap: break-word; }
.pair .translation { margin-top: 0.35em; }
.short { page-break-inside: avoid; break-inside: avoid; }
@supports (grid-template-columns: repeat(auto-fit, minmax(min(100%, 18em), 1fr))) {
    .pair {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(min(100%, 18em), 1fr));
        gap: 0.35em 1.5em;
        align-items: start;
    }
    .pair .translation { margin-top: 0; }
}
"""


def bilingual_body(title: str, pairs: Iterable[tuple[str, str]]) -> str:
    """将有序原译文对渲染为 EPUB 章节正文。"""
    blocks = [f"<h1>{escape(title)}</h1>"]
    for source, target in pairs:
        # 只为短对话请求整对分页，长段留给阅读器随字号和页高拆分。
        group = "pair short" if len(source) <= 180 and len(target) <= 90 else "pair"
        blocks.extend(
            [
                f'<div class="{group}">',
                f'<p lang="en" xml:lang="en">{escape(source)}</p>',
                f'<p lang="zh-Hans" xml:lang="zh-Hans" class="translation">{escape(target)}</p>',
                "</div>",
            ]
        )
    return "\n".join(blocks)


def export_epub(path: Path, title: str, bodies: BilingualChapters, identifier: str):
    """写出带章节导航和阅读顺序的 EPUB。"""
    book = epub.EpubBook()
    book.set_identifier(identifier)
    book.set_title(title)
    book.set_language("en")
    book.add_metadata("DC", "language", "zh-Hans")
    stylesheet = epub.EpubItem(
        uid="parallel-text-css",
        file_name="styles/parallel.css",
        media_type="text/css",
        content=EPUB_STYLES.encode("utf-8"),
    )
    book.add_item(stylesheet)
    chapters = []
    for index, (name, pairs) in enumerate(bodies, 1):
        chapter = epub.EpubHtml(
            title=name, file_name=f"chapter-{index}.xhtml", lang="en"
        )
        chapter.content = bilingual_body(name, pairs)
        chapter.add_item(stylesheet)
        book.add_item(chapter)
        chapters.append(chapter)
    book.toc = chapters
    book.spine = chapters
    book.add_item(epub.EpubNav())
    book.add_item(epub.EpubNcx())
    epub.write_epub(
        str(path), book, {"raise_exceptions": True, "mtime": datetime.now(UTC)}
    )


def _pair_fits(stories, columns, top, bottom):
    return all(
        not story.place((left, top, right, bottom))[0]
        for story, (left, right) in zip(stories, columns, strict=True)
    )


def export_pdf(path: Path, bodies: BilingualChapters):
    """按段落对排入横向 A4 的左右栏，两侧都结束后再开始下一对。"""
    page = pymupdf.paper_rect("a4-l")
    top, bottom = 42, page.height - 42
    columns = [(46, 438), (466, page.width - 46)]
    css = """
        body, p { margin: 0; overflow-wrap: break-word; }
        body { font-family: serif; font-size: 12pt; line-height: 1.5; }
        .translation { color: #29483f; }
        h1 { margin: 0; font-size: 19pt; line-height: 1.3; }
    """
    writer = pymupdf.DocumentWriter(str(path))
    try:
        for title, pairs in bodies:
            device = writer.begin_page(page)
            heading = pymupdf.Story(f"<h1>{escape(title)}</h1>", user_css=css)
            while True:
                more, bounds = heading.place((46, top, page.width - 46, bottom))
                heading.draw(device)
                if not more:
                    break
                writer.end_page()
                device = writer.begin_page(page)
            y = bounds[3] + 20
            for index, (source, target) in enumerate(pairs):
                stories = [
                    pymupdf.Story(f"<p>{escape(source)}</p>", user_css=css),
                    pymupdf.Story(
                        f'<p class="translation">{escape(target)}</p>', user_css=css
                    ),
                ]
                # place 可试排，draw 才推进正文。普通段落优先整对换页。
                if y + 18 > bottom or (
                    index > 0
                    and not _pair_fits(stories, columns, y, bottom)
                    and _pair_fits(stories, columns, top, bottom)
                ):
                    writer.end_page()
                    device = writer.begin_page(page)
                    y = top
                while True:
                    ends = []
                    for side, story in enumerate(stories):
                        if story is None:
                            continue
                        left, right = columns[side]
                        more, bounds = story.place((left, y, right, bottom))
                        story.draw(device)
                        ends.append(bounds[3])
                        if not more:
                            stories[side] = None
                    if not any(stories):
                        y = max(ends) + 12
                        break
                    writer.end_page()
                    device = writer.begin_page(page)
                    y = top
            writer.end_page()
    finally:
        writer.close()


def validate_artifact(path: Path, fmt: str) -> None:
    """完整读取生成的 EPUB 或 PDF，确认可作为成品登记。"""
    if fmt == "epub":
        with ZipFile(path) as book:
            if book.testzip() or book.read("mimetype") != b"application/epub+zip":
                raise ValueError("EPUB 校验失败。")
    else:
        with pymupdf.open(path) as book:
            if not len(book) or not all(page.get_text().strip() for page in book):
                raise ValueError("PDF 校验失败。")
