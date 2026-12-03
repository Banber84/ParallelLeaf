#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""上传接口的响应模型。"""

from pydantic import BaseModel

from api.schemas.common import InputFormat, UtcDatetime


class UploadResponse(BaseModel):
    """上传预检通过后的响应。"""

    upload_id: str
    original_filename: str
    input_format: InputFormat
    expires_at: UtcDatetime
