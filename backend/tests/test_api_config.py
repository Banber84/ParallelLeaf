#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""验证后端配置与部署配置之间的隔离。"""

import io
import os
import unittest
from contextlib import chdir, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pydantic import ValidationError

from api.config import Settings
from run_tests import run_report


class ConfigurationTests(unittest.TestCase):
    """在临时目录中模拟从仓库根目录启动后端。"""

    def setUp(self):
        self.checks = []

    def check(self, label, actual, expected):
        """在表格中记录检查点，再验证结果。"""
        self.checks.append((label, expected, actual))
        self.assertEqual(actual, expected, label)

    def test_env_location(self):
        """后端配置路径固定，进程环境变量优先"""
        expected = Path(__file__).resolve().parents[1] / ".env"
        with TemporaryDirectory() as directory, chdir(directory):
            Path(".env").write_text("WEB_PORT=8080\n", encoding="utf-8")
            with patch.dict(os.environ, {"APP_NAME": "test-api"}):
                self.check(
                    "配置路径固定在后端目录",
                    Settings.model_config["env_file"] == expected,
                    True,
                )
                self.check("忽略启动目录的部署配置", Settings().app_name, "test-api")
                local = Path("backend.env")
                local.write_text("APP_NAME=file-api\n", encoding="utf-8")
                self.check("进程配置优先", Settings(_env_file=local).app_name, "test-api")

    def test_invalid_config(self):
        """配置错误保留字段名并隐藏输入值"""
        with TemporaryDirectory() as directory:
            local = Path(directory) / ".env"
            local.write_text(
                "MYSQL_ROOT_PASSWORD=example-sensitive-value\n", encoding="utf-8"
            )
            with self.assertRaises(ValidationError) as error:
                Settings(_env_file=local)
        message = str(error.exception)
        self.check("异常保留字段名", "mysql_root_password" in message.lower(), True)
        self.check("异常隐藏输入值", "example-sensitive-value" in message, False)

    def test_report_redaction(self):
        """失败报告和终端保留错误原因并隐藏凭据"""
        values = {
            "MYSQL_PASSWORD": "db|test-pwd",
            "DEEPL_AUTH_KEY": "test-api-key",
            "MONITOR_TOKEN": "test-monitor-value",
            "EMAIL_CODE_SECRET": "test-email-secret",
            "SMTP_USERNAME": "sender@163.com",
            "SMTP_PASSWORD": "test-authorization-code",
        }

        def failing_check():
            raise RuntimeError(
                f"模拟连接失败 {values['DEEPL_AUTH_KEY']} {values['MONITOR_TOKEN']}\n"
                f"邮件密钥 {values['EMAIL_CODE_SECRET']}\n"
                f"发信配置 {values['SMTP_USERNAME']} {values['SMTP_PASSWORD']}\n"
                "MYSQL_ROOT_PASSWORD=root-example\n"
                "配置无效 [input_value='input-example', input_type=str]"
            )

        case = unittest.FunctionTestCase(failing_check)
        case.checks = [("模拟连接", "成功", values["MYSQL_PASSWORD"])]
        output = io.StringIO()
        with TemporaryDirectory() as directory, patch.dict(os.environ, values):
            path = Path(directory) / "test.md"
            with redirect_stdout(output):
                code = run_report(unittest.TestSuite([case]), path)
            report = path.read_text(encoding="utf-8")
        self.check("保留非零退出码", code, 1)
        self.check("终端与报告内容相同", output.getvalue().startswith(report), True)
        for label, content in (("报告", report), ("终端", output.getvalue())):
            self.check(f"{label}保留失败原因", "模拟连接失败" in content, True)
            for value in (*values.values(), "test-pwd", "root-example", "input-example"):
                self.assertNotIn(value, content)
            self.check(f"{label}标记已隐藏的值", content.count("[已隐藏]") >= 5, True)
