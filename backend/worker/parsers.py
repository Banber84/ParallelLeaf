#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""将本地原书解析成按阅读顺序排列的章节和段落。"""

import io
import posixpath
import re
from collections import Counter
from zipfile import ZipFile

import pymupdf
from defusedxml.ElementTree import fromstring
from pydantic import BaseModel, Field

from api.services.file_check import resolve_epub_member


class Chapter(BaseModel):
    """列表位置决定一章内的段落序号，序号从 1 开始。"""

    title: str
    paragraphs: list[str] = Field(default_factory=list)


HEADING = re.compile(
    r"^chapter\s+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)\b(?:\s*[:.：—–-]\s*.*)?$",
    re.IGNORECASE,
)


def _chapters(blocks):
    chapters = []
    current = Chapter(title="第 1 章")
    for is_heading, text in blocks:
        text = " ".join(text.split())
        if not text:
            continue
        if is_heading:
            if current.paragraphs:
                chapters.append(current)
            current = Chapter(title=text)
        else:
            current.paragraphs.append(text)
    if current.paragraphs:
        chapters.append(current)
    if not chapters:
        raise ValueError("EMPTY_BOOK：未解析到正文段落。")
    return chapters


def _txt(data):
    text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    if "\x00" in text:
        raise ValueError("TXT_INVALID_ENCODING：TXT 中含有空字符。")
    for block in re.split(r"\n[^\S\n]*\n", text):
        lines = block.strip().splitlines()
        if lines and HEADING.fullmatch(lines[0].strip()):
            yield True, lines.pop(0)
        yield False, " ".join(lines)


def _html_blocks(node):
    tag = node.tag.rsplit("}", 1)[-1]
    if tag in {"nav", "script", "style", "svg", "head"}:
        return
    blocks = {
        "section",
        "article",
        "div",
        "p",
        "blockquote",
        "ul",
        "ol",
        "li",
        "h1",
        "h2",
        "h3",
        "h4",
        "body",
        "nav",
        "table",
        "tr",
        "td",
    }
    parts = [node.text or ""]
    for child in node:
        name = child.tag.rsplit("}", 1)[-1]
        if name in blocks:
            yield False, "".join(parts)
            yield from _html_blocks(child)
            parts = []
        elif name == "br":
            parts.append(" ")
        elif name not in {"script", "style", "svg"}:
            parts.extend(child.itertext())
        parts.append(child.tail or "")
    yield tag in {"h1", "h2", "h3", "h4"}, "".join(parts)


def _epub(data, expanded_limit):
    with ZipFile(io.BytesIO(data)) as archive:
        if sum(entry.file_size for entry in archive.infolist()) > expanded_limit:
            raise ValueError("EPUB 展开大小超出预检预算。")
        container = fromstring(archive.read("META-INF/container.xml"))
        root = container.find(".//{*}rootfile")
        if root is None:
            raise ValueError("EPUB 缺少包文档。")
        package_path = resolve_epub_member("", root.attrib["full-path"])
        package = fromstring(archive.read(package_path))
        manifest = {
            item.attrib["id"]: item for item in package.findall("./{*}manifest/{*}item")
        }
        for ref in package.findall("./{*}spine/{*}itemref"):
            item = manifest[ref.attrib["idref"]]
            if ref.get("linear") == "no" or "nav" in item.get("properties", "").split():
                continue
            path = resolve_epub_member(
                posixpath.dirname(package_path), item.attrib["href"]
            )
            body = fromstring(archive.read(path)).find(".//{*}body")
            if body is not None:
                yield from _html_blocks(body)


def _pdf(data):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ValueError("PDF_PASSWORD_REQUIRED：PDF 需要密码。")
        pages = []
        edges = Counter()
        for page in doc:
            blocks = []
            for block in page.get_text("blocks", sort=True):
                if block[6] != 0:
                    continue
                lines = block[4].strip().splitlines()
                if lines:
                    blocks.append(
                        (
                            lines,
                            block[1] < 0.12 * page.rect.height,
                            block[3] > 0.88 * page.rect.height,
                        )
                    )
            pages.append(blocks)
            if blocks:
                margin_lines = set()
                if blocks[0][1]:
                    margin_lines.add(blocks[0][0][0].strip())
                if blocks[-1][2]:
                    margin_lines.add(blocks[-1][0][-1].strip())
                edges.update(margin_lines)
        previous = ""
        for blocks in pages:
            page_text = []
            for idx, (lines, near_top, near_bottom) in enumerate(blocks):
                for at_top in (True, False):
                    if not lines or idx != (0 if at_top else len(blocks) - 1):
                        continue
                    line = lines[0 if at_top else -1].strip()
                    if re.fullmatch(
                        r"(?:page\s+)?\d+(?:\s*/\s*\d+)?", line, re.IGNORECASE
                    ) or (
                        (near_top if at_top else near_bottom)
                        and len(line) < 90
                        and edges[line] >= max(2, len(pages) * 0.5)
                    ):
                        lines.pop(0 if at_top else -1)
                if lines:
                    if HEADING.fullmatch(lines[0].strip()):
                        page_text.append(lines.pop(0).strip())
                    if lines:
                        page_text.append(" ".join(lines))
            if not page_text:
                continue
            if previous:
                if (
                    not HEADING.fullmatch(page_text[0])
                    and not HEADING.fullmatch(previous)
                    and previous[-1].isalpha()
                    and page_text[0][0].islower()
                ):
                    page_text[0] = previous + " " + page_text[0]
                else:
                    yield bool(HEADING.fullmatch(previous)), previous
            for text in page_text[:-1]:
                yield bool(HEADING.fullmatch(text)), text
            previous = page_text[-1]
        if previous:
            yield bool(HEADING.fullmatch(previous)), previous


def parse_book(data: bytes, suffix: str, expanded_limit: int) -> list[Chapter]:
    """解析 UTF-8 TXT、EPUB 或简单单栏文本型 PDF。"""
    match suffix.lower():
        case ".txt":
            return _chapters(_txt(data))
        case ".epub":
            return _chapters(_epub(data, expanded_limit))
        case ".pdf":
            return _chapters(_pdf(data))
        case _:
            raise ValueError("仅支持 TXT、EPUB 和 PDF。")
