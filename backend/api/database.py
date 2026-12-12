#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor QiHao

"""为 API 和独立 Worker 提供相互隔离的短事务。"""

from contextlib import contextmanager

import pymysql
from pymysql.constants import CLIENT
from pymysql.cursors import DictCursor

from api.config import get_settings


class CommitUncertain(RuntimeError):
    """提交期间连接异常，调用方须保留已发布的文件以便核对。"""


def connect(*, migration=False):
    """打开使用 UTC 和字典行的连接。"""
    settings = get_settings()
    return pymysql.connect(
        host=settings.mysql_host,
        port=settings.mysql_port,
        user=settings.mysql_user,
        password=settings.mysql_password.get_secret_value(),
        database=settings.mysql_database,
        unix_socket=settings.mysql_unix_socket,
        client_flag=CLIENT.MULTI_STATEMENTS if migration else 0,
        charset="utf8mb4",
        cursorclass=DictCursor,
        connect_timeout=5,
        init_command="SET time_zone = '+00:00'",
    )


@contextmanager
def transaction(*, repeatable_read: bool = False):
    """默认使用读已提交，需在多次查询间共用快照时启用可重复读。"""
    with connect() as connection, connection.cursor() as cursor:
        isolation = "REPEATABLE READ" if repeatable_read else "READ COMMITTED"
        cursor.execute("SET TRANSACTION ISOLATION LEVEL " + isolation)
        yield cursor
        try:
            connection.commit()
        except pymysql.MySQLError as exc:
            raise CommitUncertain("数据库提交结果待核对。") from exc
