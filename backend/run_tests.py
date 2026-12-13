#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84
# @contributor QiHao

"""运行后端 unittest 用例，在终端和 Markdown 文件中输出同一份测试报告。"""

import argparse
import io
import os
import platform
import re
import sys
import unittest
from datetime import datetime
from pathlib import Path
from time import perf_counter

from pydantic_settings import SettingsError
from tabulate import tabulate

from api.config import Settings

BACKEND_DIR = Path(__file__).resolve().parent
REPORT_PATH = BACKEND_DIR.parent / "_extra" / "test-reports" / "api-contract.md"
SECRET_FIELDS = (
    "MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD", "DEEPL_AUTH_KEY", "MONITOR_TOKEN",
    "EMAIL_CODE_SECRET", "SMTP_USERNAME", "SMTP_PASSWORD",
)
SENSITIVE_LINE = re.compile(
    rf"""(\b(?:{'|'.join(SECRET_FIELDS)}|input_value)\b['"]?[ \t]*[:=][ \t]*).+""",
    re.IGNORECASE,
)


class ReportResult(unittest.TextTestResult):
    """收集用例实际执行的检查点，保留 unittest 对失败和异常的判定。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.groups = []

    def stopTest(self, test):
        """用例及清理结束后，保留已执行的检查点。"""
        self.groups.append(
            (test.shortDescription() or test.id(), getattr(test, "checks", []))
        )
        super().stopTest(test)


def _cell(value):
    if isinstance(value, bool):
        return "是" if value else "否"
    if value is None:
        return "null"
    if isinstance(value, tuple):
        return " · ".join(map(_cell, value))
    if isinstance(value, list) and value:
        return "、".join(map(_cell, value))
    return str(value).replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def _redact_report(report: str) -> str:
    """清除配置异常、检查点和日志中的数据库密码与服务密钥。"""
    report = SENSITIVE_LINE.sub(r"\1[已隐藏]", report)
    secrets = {os.environ.get(name) for name in SECRET_FIELDS}
    try:
        settings = Settings()
    except (OSError, SettingsError, ValueError):
        # 配置无效时仍需输出原始失败原因，避免再次触发同一个异常。
        pass
    else:
        secrets.add(settings.mysql_password.get_secret_value())
        secrets.add(settings.deepl_auth_key.get_secret_value())
        secrets.add(settings.monitor_token.get_secret_value())
        secrets.add(settings.email_code_secret.get_secret_value())
        secrets.add(settings.smtp_username)
        secrets.add(settings.smtp_password.get_secret_value())
    for secret in sorted(filter(None, secrets), key=len, reverse=True):
        for value in (secret, _cell(secret), repr(secret)[1:-1]):
            report = report.replace(value, "[已隐藏]")
    return report


def publish_report(path: Path, report: str) -> None:
    """将脱敏后的同一份报告写入 Markdown 并输出到终端。"""
    report = _redact_report(report)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")
    print(report, end="")
    print(f"\n报告已保存到 {path}")


def run_report(
    suite: unittest.TestSuite,
    path: Path,
    title: str = "后端接口回归测试报告",
    *,
    mysql_version: str | None = None,
) -> int:
    """运行一次测试并发布报告。测试失败或没有发现用例时返回非零退出码。"""
    log = io.StringIO()
    started = datetime.now().astimezone()
    timer = perf_counter()
    result = unittest.TextTestRunner(
        stream=log,
        verbosity=2,
        resultclass=ReportResult,
        durations=0 if mysql_version else None,
    ).run(suite)
    elapsed = perf_counter() - timer
    passed = result.testsRun > 0 and result.wasSuccessful()
    if mysql_version and (result.skipped or result.expectedFailures):
        passed = False
    check_count = sum(len(checks) for _, checks in result.groups)
    outcome = "通过" if passed else "失败"
    if not result.testsRun and result.wasSuccessful():
        outcome = "未发现用例"
    environment = (
        f"运行时间 {started:%Y-%m-%d %H:%M:%S %z}，Python {platform.python_version()}。"
    )
    if mysql_version:
        environment += f" 数据库版本为 MySQL {mysql_version}。"
        summary = (
            f"**总体结果为{outcome}**。执行 {result.testsRun} 项，断言失败 {len(result.failures)} 项，"
            f"错误 {len(result.errors)} 项，跳过 {len(result.skipped)} 项，总耗时 {elapsed:.3f} 秒。"
        )
    else:
        summary = (
            f"**总体结果：{outcome}**　用例 {result.testsRun} 项，实际记录 {check_count} 个检查点，"
            f"跳过 {len(result.skipped)} 项，耗时 {elapsed:.2f} 秒。"
        )
    lines = [f"# {title}", "", environment, "", summary]
    for group_title, checks in result.groups:
        if mysql_version and not checks:
            continue
        lines.extend(["", f"## {group_title}", ""])
        rows = [
            [
                scene,
                _cell(expected),
                _cell(actual),
                "通过" if actual == expected else "失败",
            ]
            for scene, expected, actual in checks
        ]
        if rows:
            lines.append(
                tabulate(
                    rows,
                    headers=["检查点", "预期", "实测", "结果"],
                    tablefmt="github",
                    disable_numparse=True,
                )
            )
        else:
            lines.append("该用例没有记录业务检查点，执行结果见下方运行日志。")

    if (
        mysql_version
        or not passed
        or result.skipped
        or result.expectedFailures
        or any(not checks for _, checks in result.groups)
    ):
        lines.extend(["", "## unittest 运行日志", ""])
        lines.extend(
            "    " + line if line else "" for line in log.getvalue().splitlines()
        )

    publish_report(path, "\n".join(lines) + "\n")
    return 0 if passed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成后端回归测试报告")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--worker", action="store_true", help="生成独立 Worker 的回归报告"
    )
    mode.add_argument(
        "--mysql", action="store_true", help="在临时 MySQL 实例运行数据库回归"
    )
    args = parser.parse_args()
    if args.mysql:
        from mysql_test_server import temporary_mysql

        path = REPORT_PATH.with_name("mysql.md")
        title = "ParallelLeaf 数据库集成测试报告"
        try:
            with temporary_mysql() as version:
                suite = unittest.defaultTestLoader.discover(
                    str(BACKEND_DIR / "tests"), pattern="test_mysql*.py"
                )
                exit_code = run_report(suite, path, title, mysql_version=version)
        except (OSError, RuntimeError) as exc:
            publish_report(path, f"# {title}\n\n**回归运行异常**\n\n{exc}\n")
            sys.exit(1)
        sys.exit(exit_code)
    pattern = "test_worker*.py" if args.worker else "test_api*.py"
    tests = unittest.defaultTestLoader.discover(
        str(BACKEND_DIR / "tests"), pattern=pattern
    )
    if args.worker:
        sys.exit(
            run_report(tests, REPORT_PATH.with_name("worker.md"), "Worker 回归测试报告")
        )
    sys.exit(run_report(tests, REPORT_PATH))
