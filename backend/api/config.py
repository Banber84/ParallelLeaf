#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""应用运行配置，统一从环境变量读取。"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """ParallelLeaf 后端运行配置。

    所有字段都可用同名环境变量覆盖，生产环境通过部署环境注入真实密钥。
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    app_name: str = "ParallelLeaf API"
    # 会话 Cookie 参数。生产环境应将 cookie_secure 设为 True。
    cookie_name: str = "pl_session"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    cookie_domain: str | None = None
    cookie_path: str = "/"
    cookie_max_age_seconds: int = 60 * 60 * 24 * 30  # 30 天。
    # 单文件上传大小上限，单位字节。上限待确认，暂定 20 MB。
    max_upload_bytes: int = 20 * 1024 * 1024
    # 部署站点 Origin，写请求校验同源时使用。骨架阶段仅保留配置项。
    allowed_origin: str | None = None
    # 列表与预览分页默认值。
    default_page_size: int = 20
    max_page_size: int = 100


@lru_cache
def get_settings() -> Settings:
    """返回进程内复用的配置实例。"""
    return Settings()
