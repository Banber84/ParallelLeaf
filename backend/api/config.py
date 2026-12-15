#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""应用运行配置，统一从环境变量读取。"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from email_validator import EmailNotValidError, validate_email
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """ParallelLeaf 后端运行配置。

    所有字段都可用同名环境变量覆盖，生产环境通过部署环境注入真实密钥。
    """

    # 根目录的 .env 仅供 Compose 使用，后端配置不随启动目录变化。
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8",
        hide_input_in_errors=True,
    )

    app_name: str = "ParallelLeaf API"
    # 会话 Cookie 参数。生产环境应将 cookie_secure 设为 True。
    cookie_name: str = "pl_session"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    cookie_domain: str | None = None
    cookie_path: str = "/"
    cookie_max_age_seconds: int = 60 * 60 * 24 * 30  # 30 天。
    # 单文件上传大小上限，单位字节。上限待确认，暂定 20 MiB。
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, gt=0)
    storage_root: Path = Path("runtime")
    mysql_host: str = "127.0.0.1"
    mysql_port: int = Field(default=3306, gt=0, le=65535)
    mysql_database: str = "parallel_leaf"
    mysql_user: str = "parallel_leaf"
    mysql_password: SecretStr = SecretStr("")
    # 本机通过 Unix 套接字连接时填写。
    mysql_unix_socket: str | None = None
    worker_lease_seconds: int = Field(default=90, ge=3)
    worker_poll_seconds: float = Field(default=2, gt=0)
    translation_mode: Literal["deepl", "fixture"] = "deepl"
    deepl_auth_key: SecretStr = SecretStr("")
    monitor_token: SecretStr = SecretStr("")
    mail_mode: Literal["disabled", "fixture", "smtp"] = "disabled"
    smtp_username: str = Field(default="", repr=False)
    smtp_password: SecretStr = SecretStr("")
    smtp_timeout_seconds: int = Field(default=10, ge=1, le=30)
    email_code_secret: SecretStr = SecretStr("")
    upload_ttl_seconds: int = Field(default=86400, gt=0)
    check_timeout_seconds: int = Field(default=15, gt=0)
    max_epub_expanded_bytes: int = Field(default=64 * 1024 * 1024, gt=0)
    # 反向代理部署时填写浏览器可见的站点来源。
    allowed_origin: str | None = None
    # 兼容早期本地配置，分页接口使用架构约定的固定范围。
    default_page_size: int = 20
    max_page_size: int = 100

    @model_validator(mode="after")
    def validate_mail_settings(self) -> "Settings":
        """启用邮件时校验独立密钥，真实投递还需个人 163 邮箱及授权码。"""
        secret = self.email_code_secret.get_secret_value().strip()
        if self.mail_mode != "disabled" and len(secret) < 32:
            raise ValueError("启用邮件验证时 EMAIL_CODE_SECRET 至少需要 32 个字符。")
        if self.mail_mode == "smtp":
            try:
                sender = validate_email(self.smtp_username.strip(), check_deliverability=False,
                                        allow_smtputf8=False)
            except EmailNotValidError:
                raise ValueError("SMTP_USERNAME 必须为完整的 163 邮箱地址。") from None
            if sender.domain != "163.com":
                raise ValueError("SMTP_USERNAME 仅支持个人 @163.com 邮箱。")
            self.smtp_username = sender.ascii_email
            password = self.smtp_password.get_secret_value()
            if not password.isascii() or not password.isprintable() or not password.strip():
                raise ValueError("请在 SMTP_PASSWORD 中设置有效的 163 客户端授权码。")
            if password == secret:
                raise ValueError("EMAIL_CODE_SECRET 必须与 SMTP_PASSWORD 分开设置。")
        return self


@lru_cache
def get_settings() -> Settings:
    """返回进程内复用的配置实例。"""
    return Settings()
