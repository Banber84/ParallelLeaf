#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""用自编样书验证三格式解析、离线双语导出和故障后续跑。"""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from zipfile import ZipFile

import deepl
import pymupdf
from defusedxml.ElementTree import fromstring
from ebooklib import epub
from filelock import FileLock
from pydantic import ValidationError
from requests.exceptions import ReadTimeout

from api.config import Settings
from worker.exporters import bilingual_body
from worker.parsers import parse_book
from worker.pipeline import run_book
from worker.translation import (
    TranslationError,
    batches,
    create_translator,
    deepl_translator,
    fixture_translator,
    pieces,
    translate_filtered,
)

FIXTURES = Path(__file__).parent / "fixtures"


def make_book_samples(chapters, directory):
    """从同一份英文章段生成 PDF 和 EPUB 输入样本。"""
    doc = pymupdf.open()
    book = epub.EpubBook()
    book.set_identifier("harbor-input")
    book.set_title("The Harbor Notebook")
    book.set_language("en")
    spine = []
    for i, chapter in enumerate(chapters):
        page = doc.new_page()
        page.insert_text((52, 30), "The Harbor Notebook")
        page.insert_font(fontname="Sample", fontbuffer=pymupdf.Font("tiro").buffer)
        page.insert_text((52, 100), chapter.title, fontname="Sample")
        for j, paragraph in enumerate(chapter.paragraphs):
            page.insert_text((52, 180 + j * 42), paragraph)
        page.insert_text((52, 800), str(i + 1))
        item = epub.EpubHtml(title=chapter.title, file_name=f"part-{3 - i}.xhtml")
        item.content = f"<h1>{chapter.title}</h1>" + "".join(
            f"<p>{p}</p>" for p in chapter.paragraphs
        )
        spine.append(item)
    for item in reversed(spine):
        book.add_item(item)
    book.spine = spine
    book.toc = spine
    book.add_item(epub.EpubNav())
    book.add_item(epub.EpubNcx())
    path = directory / "harbor.epub"
    epub.write_epub(str(path), book)
    pdf = doc.tobytes()
    doc.close()
    return pdf, path.read_bytes()


class WorkerTests(unittest.TestCase):
    """每个测试使用独立的本地任务目录。"""

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.source = FIXTURES / "harbor.txt"
        self.mapping = json.loads((FIXTURES / "harbor-zh.json").read_text())
        self.chapters = parse_book(self.source.read_bytes(), ".txt", 65536)
        self.output = self.root / "job"
        self.checks = []

    def check(self, label, actual, expected):
        """将实测值同时用于断言和表格报告。"""
        self.checks.append((label, expected, actual))
        self.assertEqual(actual, expected, label)

    def translate(self, texts):
        return [self.mapping[t] for t in texts]

    def run_job(self, translate=None):
        return run_book(
            self.source, self.output, "fixture", translate or self.translate
        )

    def test_parsers(self):
        """三种输入的章节、段落和阅读顺序"""
        pdf, epub_source = make_book_samples(self.chapters, self.root)
        expected = list(self.mapping)
        for fmt, data in [
            (".txt", b"\xef\xbb\xbf" + self.source.read_bytes()),
            (".pdf", pdf),
            (".epub", epub_source),
        ]:
            chapters = parse_book(data, fmt, 65536)
            self.check(f"{fmt} 章数", len(chapters), 3)
            self.check(
                f"{fmt} 每章段数", [len(c.paragraphs) for c in chapters], [3, 3, 3]
            )
            self.check(
                f"{fmt} 原文逐段相符",
                [p for c in chapters for p in c.paragraphs] == expected,
                True,
            )
            self.assertEqual(
                [c.title for c in chapters], [c.title for c in self.chapters]
            )

    def test_outputs_and_repair(self):
        """双语成品、目录和损坏文件重建"""
        job = self.run_job()
        self.check("终态", job.status, "succeeded")
        self.check("已完成段数", job.completed_paragraphs, 9)
        with ZipFile(self.output / "book.epub") as z:
            nav = fromstring(z.read("EPUB/nav.xhtml"))
            targets = [link.attrib["href"] for link in nav.findall(".//{*}a")]
            self.check("目录章节数", len(targets), 3)
            for chapter, href in zip(self.chapters, targets, strict=True):
                body = fromstring(z.read("EPUB/" + href))
                actual = [p.text for p in body.findall(".//{*}p")]
                self.assertEqual(
                    actual,
                    [s for p in chapter.paragraphs for s in (p, self.mapping[p])],
                )
        with pymupdf.open(self.output / "book.pdf") as doc:
            content = "".join("".join(page.get_text().split()) for page in doc)
        expected = "".join(
            "".join(
                [ch.title] + [s for p in ch.paragraphs for s in (p, self.mapping[p])]
            )
            for ch in self.chapters
        )
        self.check("PDF 全文按原译文配对", content == "".join(expected.split()), True)
        (self.output / "book.pdf").write_bytes(b"incomplete")
        with patch(
            "worker.pipeline.export_epub", side_effect=AssertionError("重复生成 EPUB")
        ):
            self.run_job(Mock(side_effect=AssertionError("重复翻译")))
        self.check(
            "损坏的 PDF 已修复", (self.output / "book.pdf").read_bytes()[:5], b"%PDF-"
        )

    def test_epub_pairs(self):
        """章节引用同一样式表，原译文顺序、语言和分页提示随成品保存。"""
        self.run_job()
        with ZipFile(self.output / "book.epub") as book:
            package = fromstring(book.read("EPUB/content.opf"))
            styles = [
                item for item in package.findall(".//{*}item")
                if item.get("media-type") == "text/css"
            ]
            self.assertEqual(len(styles), 1)
            href = styles[0].attrib["href"]
            self.assertTrue(book.read("EPUB/" + href))
            for index, chapter in enumerate(self.chapters, 1):
                page = fromstring(book.read(f"EPUB/chapter-{index}.xhtml"))
                link = page.find(".//{*}link[@rel='stylesheet']")
                self.assertEqual(link.get("href"), href)
                groups = page.findall(".//{*}div[@class='pair short']")
                for group, source in zip(groups, chapter.paragraphs, strict=True):
                    self.assertEqual(
                        [(p.get("lang"), p.text) for p in group],
                        [("en", source), ("zh-Hans", self.mapping[source])],
                    )
        source = "Salt & spray <at sea>. " * 40
        target = "风浪中的航程。" * 30
        content = bilingual_body("A & B", [(source, target)])
        body = fromstring(f"<body>{content}</body>")
        group = body.find("div")
        self.check("长段允许跨页", group.get("class"), "pair")
        self.assertEqual([p.text for p in group], [source, target])

    def test_resume_translation(self):
        """翻译响应缺项时保留已提交批次"""
        calls = Mock(side_effect=[self.translate(self.chapters[0].paragraphs), []])
        with self.assertRaisesRegex(ValueError, "条数"):
            self.run_job(calls)
        checkpoint = json.loads((self.output / "job.json").read_text())
        self.check("失败后的已完成段数", checkpoint["completed_paragraphs"], 3)
        self.check("失败状态", checkpoint["status"], "failed")
        translator = Mock(side_effect=self.translate)
        self.run_job(translator)
        self.check(
            "重试实际提交段数",
            sum(len(c.args[0]) for c in translator.call_args_list),
            6,
        )

    def test_resume_export(self):
        """单格式失败、并发写入和输入归属"""
        with (
            patch("worker.pipeline.export_pdf", side_effect=OSError("磁盘不可用")),
            self.assertRaises(OSError),
        ):
            self.run_job()
        before = (self.output / "book.epub").stat().st_mtime_ns
        self.run_job(Mock(side_effect=AssertionError("重复翻译")))
        self.check(
            "重试复用已登记 EPUB",
            before == (self.output / "book.epub").stat().st_mtime_ns,
            True,
        )
        with (
            FileLock(self.output / ".worker.lock"),
            self.assertRaisesRegex(ValueError, "正在被"),
        ):
            self.run_job()
        with self.assertRaisesRegex(ValueError, "不同的原书"):
            run_book(self.source, self.output, "another-profile", self.translate)

    def test_translation_mode(self):
        """离线词典、显式模式和 DeepL 启动检查"""
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, translation_mode="unknown")
        with patch("worker.translation.deepl.DeepLClient") as client:
            for key in ("", "  "):
                settings = Settings(
                    _env_file=None, translation_mode="deepl", deepl_auth_key=key
                )
                with self.assertRaisesRegex(ValueError, "DEEPL_AUTH_KEY"):
                    create_translator(settings)
            offline = Settings(
                _env_file=None, translation_mode="fixture", deepl_auth_key="unused"
            )
            profile, translate = create_translator(offline)
            source = next(iter(self.mapping))
            self.check("样书模式使用内置词典", translate([source]), [self.mapping[source]])
            self.assertTrue(profile.startswith("fixture-v1:"))
            custom = self.root / "custom.json"
            custom.write_text('{"Hello": "你好"}', encoding="utf-8")
            online = Settings(
                _env_file=None, translation_mode="deepl", deepl_auth_key="mock"
            )
            custom_profile, translate = create_translator(online, custom)
            self.check("显式词典优先", translate(["Hello"]), ["你好"])
            self.assertNotEqual(profile, custom_profile)
            self.check("离线或缺少密钥时不创建客户端", client.call_count, 0)
            profile, _ = create_translator(online)
            self.check("保留已有 DeepL 检查点标识", profile, "deepl:EN:ZH-HANS:v1")
            client.assert_called_once_with("mock", max_retries=0, timeout_s=20)

    def test_translation_errors(self):
        """服务错误与离线词典缺词分别映射，检查点不保存原始异常"""
        timeout = deepl.ConnectionException("connection")
        timeout.__cause__ = ReadTimeout("timeout")
        cases = [
            (deepl.AuthorizationException("auth"), "TRANSLATION_AUTH_FAILED"),
            (deepl.QuotaExceededException("quota"), "TRANSLATION_QUOTA_EXCEEDED"),
            (deepl.TooManyRequestsException("rate"), "TRANSLATION_RATE_LIMITED"),
            (timeout, "TRANSLATION_TIMEOUT"),
            (deepl.DeepLException("gateway", http_status_code=504), "TRANSLATION_TIMEOUT"),
            (deepl.ConnectionException("connection"), "TRANSLATION_UNAVAILABLE"),
        ]
        with patch("worker.translation.deepl.DeepLClient") as client:
            translate = deepl_translator("mock")
            for exc, code in cases:
                with self.subTest(code=code):
                    client.return_value.translate_text.side_effect = exc
                    with self.assertRaises(TranslationError) as error:
                        translate(["Hello"])
                    self.check(f"模拟 {exc}", error.exception.code, code)
        with self.assertRaises(TranslationError):
            self.run_job(fixture_translator(b"{}"))
        job = json.loads((self.output / "job.json").read_text(encoding="utf-8"))
        self.check("离线词典缺词", job["failure_code"], "FIXTURE_TRANSLATION_MISSING")
        self.assertNotIn(next(iter(self.mapping)), job["failure_message"])

    def test_translation_retries(self):
        """只重试失败的送译批次，限制请求次数并保留原文顺序"""
        with (
            patch("worker.translation.deepl.DeepLClient") as client,
            patch("worker.translation.sleep") as wait,
            patch("worker.translation.MAX_BATCH_ITEMS", 1),
        ):
            translate = deepl_translator("mock")
            send = client.return_value.translate_text
            send.side_effect = [
                [Mock(text="甲")],
                deepl.TooManyRequestsException("rate"),
                deepl.DeepLException("server", http_status_code=503),
                [Mock(text="乙")],
            ]
            result = translate_filtered(["First中Second"], translate)
            self.check("重试后按顺序回填译文", result, ["甲中乙"])
            self.check(
                "仅重试第二批",
                [item.args[0][0] for item in send.call_args_list],
                ["First", "Second", "Second", "Second"],
            )
            self.check("等待秒数", [item.args[0] for item in wait.call_args_list], [1, 2])
            for exc, code, attempts in [
                (ReadTimeout("timeout"), "TRANSLATION_TIMEOUT", 3),
                (deepl.AuthorizationException("auth"), "TRANSLATION_AUTH_FAILED", 1),
                (deepl.QuotaExceededException("quota"), "TRANSLATION_QUOTA_EXCEEDED", 1),
                (deepl.DeepLException("bad request"), "TRANSLATION_UNAVAILABLE", 1),
            ]:
                with self.subTest(code=code):
                    send.reset_mock()
                    wait.reset_mock()
                    send.side_effect = exc
                    with self.assertRaises(TranslationError) as error:
                        translate_filtered(["First"], translate)
                    self.assertEqual(error.exception.code, code)
                    self.check(f"{code} 请求次数", send.call_count, attempts)
                    self.assertEqual(wait.call_count, attempts - 1)

    def test_long_paragraph_and_deepl(self):
        """超长原段拆分、字节预算和 DeepL 语言映射"""
        text = ("Sentence one. " * 8000).strip()
        split = list(pieces(text))
        self.check(
            "长段分片保留全部单词", " ".join(split).split() == text.split(), True
        )
        groups = list(batches(["标点。" * 2000] * 60))
        self.check(
            "批次均在请求体预算内",
            all(
                len(
                    json.dumps(
                        {"text": g, "source_lang": "EN", "target_lang": "ZH-HANS"}
                    ).encode()
                )
                < 128 * 1024
                and len(g) <= 50
                for g in groups
            ),
            True,
        )
        with patch("worker.translation.deepl.DeepLClient") as client:
            client.return_value.translate_text.return_value = [Mock(text="你好")]
            self.check("DeepL 响应映射", deepl_translator("mock")(["Hello"]), ["你好"])
            client.return_value.translate_text.assert_called_once_with(
                ["Hello"], source_lang="EN", target_lang="ZH-HANS"
            )

    def test_filtered_translation(self):
        """混排保留外文、符号与原顺序，纯非英文段落不发请求。"""
        translate = Mock(return_value=["咖啡馆", "第 12 步"])
        result = translate_filtered(["Café 中文🙂 Step 12", "中文 42", "—"], translate)
        self.assertEqual(result, ["咖啡馆 中文🙂 第 12 步", "中文 42", "—"])
        translate.assert_called_once_with(["Café", "Step 12"])
        translate.reset_mock()
        self.assertEqual(translate_filtered(["雨。", "123"], translate), ["雨。", "123"])
        translate.assert_not_called()

    def test_long_pdf(self):
        """长段跨页与连续英文字符换行"""
        source = ("A sentence about the sea. " * 320) + "a" * 200 + "END"
        self.source = self.root / "long.txt"
        self.source.write_text(source, encoding="utf-8")
        target = "漫长的旅程。" * 160
        self.run_job(lambda texts: [target for _ in texts])
        with pymupdf.open(self.output / "book.pdf") as doc:
            left, right = [], []
            for page in doc:
                self.assertGreater(page.rect.width, page.rect.height)
                for x0, _, _, _, word, *_ in page.get_text("words"):
                    (left if x0 < 452 else right).append(word)
            self.check("长段跨页", len(doc) > 1, True)
            self.check(
                "左栏完整保留长段正文",
                "".join(left) == "第1章" + "".join(source.split()),
                True,
            )
            self.check(
                "右栏完整保留译文",
                "".join(right) == target * len(list(pieces(source))),
                True,
            )
