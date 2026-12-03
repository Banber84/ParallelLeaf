#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""在独立进程中检查原书内容，返回可由上传接口展示的错误码。"""

import posixpath
import re
import struct
import sys
import zipfile
import zlib
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from api.errors import ErrorCode

CHUNK_SIZE = 64 * 1024
_CONTAINER = "{urn:oasis:names:tc:opendocument:xmlns:container}"
_OPF = "{http://www.idpf.org/2007/opf}"
_PAGE_NUMBER = re.compile(r"(?:page\s+)?\d+(?:\s*(?:of|/)\s*\d+)?", re.IGNORECASE)


def _check_txt(path: Path) -> ErrorCode | None:
    with path.open("rb") as source:
        if source.read(5) == b"%PDF-" or zipfile.is_zipfile(source):
            return ErrorCode.INVALID_SOURCE_FILE
    has_text = False
    try:
        with path.open(encoding="utf-8-sig") as source:
            while chunk := source.read(CHUNK_SIZE):
                if "\x00" in chunk:
                    return ErrorCode.TXT_INVALID_ENCODING
                has_text = has_text or bool(chunk.strip())
    except UnicodeDecodeError:
        return ErrorCode.TXT_INVALID_ENCODING
    return None if has_text else ErrorCode.EMPTY_BOOK


def _check_pdf(path: Path) -> ErrorCode | None:
    with path.open("rb") as source:
        if source.read(5) != b"%PDF-":
            return ErrorCode.INVALID_SOURCE_FILE
        source.seek(0)
        reader = PdfReader(source)
        if reader.is_encrypted and not reader.decrypt(""):
            return ErrorCode.PDF_PASSWORD_REQUIRED
        for page in reader.pages:
            for line in (page.extract_text() or "").splitlines():
                line = line.strip()
                if any(char.isalnum() for char in line) and not _PAGE_NUMBER.fullmatch(
                    line
                ):
                    return None
    return ErrorCode.PDF_NO_TEXT_LAYER


def resolve_epub_member(directory: str, href: str) -> str:
    """将包内引用解析为相对于 ZIP 根目录的成员名。"""
    url = urlsplit(href)
    path = unquote(url.path)
    member = posixpath.normpath(posixpath.join(directory, path))
    if (
        url.scheme
        or url.netloc
        or not path
        or (member in {".", ".."} or member.startswith(("/", "../")))
    ):
        raise ValueError("引用未指向包内文件")
    return member


def _check_epub(path: Path, max_expanded_bytes: int) -> ErrorCode | None:
    with zipfile.ZipFile(path) as archive:
        if sum(item.file_size for item in archive.infolist()) > max_expanded_bytes:
            return ErrorCode.FILE_CHECK_TIMEOUT
        if archive.read("mimetype") != b"application/epub+zip":
            return ErrorCode.INVALID_SOURCE_FILE
        container = fromstring(archive.read("META-INF/container.xml"))
        if container.tag != f"{_CONTAINER}container":
            return ErrorCode.INVALID_SOURCE_FILE
        rootfile = container.find(f"{_CONTAINER}rootfiles/{_CONTAINER}rootfile")
        if rootfile is None:
            return ErrorCode.INVALID_SOURCE_FILE
        package_path = resolve_epub_member("", rootfile.attrib["full-path"])
        package = fromstring(archive.read(package_path))
        if package.tag != f"{_OPF}package":
            return ErrorCode.INVALID_SOURCE_FILE
        manifest = {
            item.attrib["id"]: item.attrib["href"]
            for item in package.findall(f"{_OPF}manifest/{_OPF}item")
        }
        spine = package.findall(f"{_OPF}spine/{_OPF}itemref")
        if not spine:
            return ErrorCode.INVALID_SOURCE_FILE
        checked = set()
        for item in spine:
            href = manifest[item.attrib["idref"]]
            member = resolve_epub_member(posixpath.dirname(package_path), href)
            if member in checked:
                continue
            with archive.open(member) as chapter:
                if not chapter.read(CHUNK_SIZE):
                    return ErrorCode.INVALID_SOURCE_FILE
                while chapter.read(CHUNK_SIZE):
                    pass  # 读至末尾，以校验压缩成员的 CRC。
            checked.add(member)
    return None


def check_file(
    path: Path, input_format: str, max_expanded_bytes: int
) -> ErrorCode | None:
    """检查所选格式，第三方解析器拒绝的文件统一按结构损坏处理。"""
    if input_format == "txt":
        return _check_txt(path)
    try:
        if input_format == "pdf":
            return _check_pdf(path)
        return _check_epub(path, max_expanded_bytes)
    except (
        PyPdfError,
        ParseError,
        DefusedXmlException,
        zipfile.BadZipFile,
        zlib.error,
        struct.error,
        ValueError,
        LookupError,
        TypeError,
        EOFError,
        RuntimeError,
    ):
        # PDF、ZIP 和 XML 解析器对损坏输入使用不同的异常类型。
        return ErrorCode.INVALID_SOURCE_FILE


if __name__ == "__main__":
    error = check_file(Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]))
    if error is not None:
        print(error.value)
