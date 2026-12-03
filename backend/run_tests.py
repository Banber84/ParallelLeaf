#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""运行后端 unittest 用例，在终端和 Markdown 文件中输出同一份测试报告。"""

import argparse
import io
import platform
import sys
import unittest
from datetime import datetime
from pathlib import Path
from time import perf_counter

from tabulate import tabulate

BACKEND_DIR = Path(__file__).resolve().parent
REPORT_PATH = BACKEND_DIR.parent / "_extra" / "test-reports" / "api-contract.md"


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


def run_report(
    suite: unittest.TestSuite, path: Path, title: str = "后端接口回归测试报告"
) -> int:
    """运行一次测试并发布报告。测试失败或没有发现用例时返回非零退出码。"""
    log = io.StringIO()
    started = datetime.now().astimezone()
    timer = perf_counter()
    result = unittest.TextTestRunner(
        stream=log, verbosity=2, resultclass=ReportResult
    ).run(suite)
    elapsed = perf_counter() - timer
    passed = result.testsRun > 0 and result.wasSuccessful()
    check_count = sum(len(checks) for _, checks in result.groups)
    outcome = "通过" if passed else "失败"
    if not result.testsRun and result.wasSuccessful():
        outcome = "未发现用例"
    lines = [
        f"# {title}",
        "",
        f"运行时间 {started:%Y-%m-%d %H:%M:%S %z}，Python {platform.python_version()}。",
        "",
        (
            f"**总体结果：{outcome}**　用例 {result.testsRun} 项，实际记录 {check_count} 个检查点，"
            f"跳过 {len(result.skipped)} 项，耗时 {elapsed:.2f} 秒。"
        ),
    ]
    for group_title, checks in result.groups:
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
        not passed
        or result.skipped
        or result.expectedFailures
        or any(not checks for _, checks in result.groups)
    ):
        lines.extend(["", "## unittest 运行日志", ""])
        lines.extend(
            "    " + line if line else "" for line in log.getvalue().splitlines()
        )

    report = "\n".join(lines) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")
    print(report, end="")
    print(f"\n报告已保存到 {path}")
    return 0 if passed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成后端回归测试报告")
    parser.add_argument(
        "--worker", action="store_true", help="生成独立 Worker 的回归报告"
    )
    args = parser.parse_args()
    pattern = "test_worker*.py" if args.worker else "test_api*.py"
    tests = unittest.defaultTestLoader.discover(
        str(BACKEND_DIR / "tests"), pattern=pattern
    )
    if args.worker:
        sys.exit(
            run_report(tests, REPORT_PATH.with_name("worker.md"), "Worker 回归测试报告")
        )
    sys.exit(run_report(tests, REPORT_PATH))
