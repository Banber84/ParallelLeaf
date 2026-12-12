#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""验证后端配置与部署配置之间的隔离。"""

import os
import unittest
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pydantic import ValidationError

from api.config import Settings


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
