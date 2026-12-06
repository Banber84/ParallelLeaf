#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor QiHao

"""为数据库回归创建独立的本机 MySQL 实例，运行后清理服务和数据。"""

import os
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pymysql


def _find_mysqld():
    """从 PATH 或 Homebrew 的 MySQL 8.4 安装中查找服务端。"""
    binary = shutil.which("mysqld")
    if binary:
        return binary
    brew = shutil.which("brew")
    if brew:
        prefix = subprocess.run(
            [brew, "--prefix", "mysql@8.4"], capture_output=True, text=True
        )
        candidate = Path(prefix.stdout.strip()) / "bin/mysqld"
        if prefix.returncode == 0 and candidate.is_file():
            return str(candidate)
    raise RuntimeError("未找到 mysqld。请安装 MySQL 8.4，并将其 bin 目录加入 PATH。")


def _wait_for_mysql(server, socket, log):
    """通过实际数据库查询确认服务已就绪，并取得报告所用的版本。"""
    deadline = time.monotonic() + 30
    while server.poll() is None and time.monotonic() < deadline:
        try:
            with (
                pymysql.connect(
                    unix_socket=str(socket),
                    user="root",
                    connect_timeout=1,
                    read_timeout=2,
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute("SELECT VERSION()")
                return cur.fetchone()[0]
        except pymysql.OperationalError:
            time.sleep(0.1)
    raise RuntimeError("临时 MySQL 未就绪。\n\n" + _log_tail(log))


def _log_tail(path):
    """保留临时实例的末尾诊断信息。"""
    if not path.is_file():
        return "MySQL 未生成日志。"
    return "\n".join(
        "    " + line for line in path.read_text(errors="replace").splitlines()[-10:]
    )


@contextmanager
def temporary_mysql():
    """在私有目录初始化仅监听 Unix 套接字的测试实例。"""
    binary = _find_mysqld()
    with TemporaryDirectory(prefix="pl-db-") as tmp:
        root = Path(tmp)
        socket = root / "db.sock"
        log = root / "mysql.log"
        base = [
            binary,
            "--no-defaults",
            f"--datadir={root / 'data'}",
            f"--log-error={log}",
        ]
        init = subprocess.run([*base, "--initialize-insecure"])
        if init.returncode:
            raise RuntimeError("临时 MySQL 初始化失败。\n\n" + _log_tail(log))
        server = subprocess.Popen(
            [
                *base,
                "--skip-networking",
                "--mysqlx=0",
                f"--socket={socket}",
                f"--pid-file={root / 'db.pid'}",
            ]
        )
        try:
            version = _wait_for_mysql(server, socket, log)
            with patch.dict(
                os.environ,
                {
                    "MYSQL_UNIX_SOCKET": str(socket),
                    "MYSQL_HOST": "localhost",
                    "MYSQL_PORT": "3306",
                    "MYSQL_DATABASE": "mysql",
                    "MYSQL_USER": "root",
                    "MYSQL_PASSWORD": "",
                    "PL_TEST_MYSQL": "1",
                },
            ):
                yield version
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
