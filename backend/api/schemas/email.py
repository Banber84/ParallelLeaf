#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""邮箱验证请求与脱敏后的绑定状态。"""

from typing import Annotated, Literal, Self

from email_validator import EmailNotValidError, validate_email
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


def _address(value: str) -> str:
    try:
        address = validate_email(value.strip(), check_deliverability=False, allow_smtputf8=False)
    except EmailNotValidError as exc:
        raise ValueError("邮箱格式不正确。") from exc
    return address.ascii_email


Address = Annotated[str, Field(max_length=254), AfterValidator(_address)]
Code = Annotated[str, Field(pattern=r"^[0-9]{6}$")]


class EmailStatus(BaseModel):
    """只展示当前账号的绑定状态和脱敏地址。"""

    enabled: bool
    masked_email: str | None


class BindingRequest(BaseModel):
    """发送前验证密码，旧邮箱地址仅由服务端读取。"""

    model_config = ConfigDict(extra="forbid")
    action: Literal["bind", "change", "unbind"]
    password: str = Field(repr=False)
    email: Address | None = None

    @model_validator(mode="after")
    def check_address(self) -> Self:
        """绑定与换绑必须提供目标地址，解绑无需传入地址。"""
        if (self.action == "unbind") != (self.email is None):
            raise ValueError("邮箱地址与操作不匹配。")
        return self


class ConfirmBinding(BindingRequest):
    """换绑时同时提交新旧邮箱收到的验证码。"""

    code: Code = Field(repr=False)
    old_code: Code | None = Field(default=None, repr=False)

    @model_validator(mode="after")
    def check_old_code(self) -> Self:
        """仅换绑要求额外提供原邮箱验证码。"""
        if (self.action == "change") != (self.old_code is not None):
            raise ValueError("原邮箱验证码与操作不匹配。")
        return self


class RecoveryEmail(BaseModel):
    """仅依据已验证邮箱找回账号。"""

    model_config = ConfigDict(extra="forbid")
    email: Address


class EmailReset(RecoveryEmail):
    """使用一次性验证码重置密码。"""

    code: Code = Field(repr=False)
    new_password: str = Field(repr=False)
