#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber
# @contributor QiHao

"""在持久化仓库间共享历史游标格式。"""

import base64
import json
from datetime import UTC, datetime
from uuid import UUID

from api.errors import ApiError, ErrorCode


def make_cursor(created_at: datetime, job_id: str) -> str:
    """把上一页末项的排序信息编码为不透明游标。"""
    payload = json.dumps({"c": created_at.isoformat(), "id": job_id})
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")


def parse_cursor(cursor: str) -> tuple[datetime, str]:
    """解码游标，返回上一页末项的创建时间与任务 ID。"""
    try:
        if len(cursor) > 512:
            raise ValueError
        payload = base64.b64decode(cursor, altchars=b"-_", validate=True)
        data = json.loads(payload)
        created_at = datetime.fromisoformat(data["c"])
        job_id = data["id"]
        if created_at.tzinfo is None or not isinstance(job_id, str):
            raise ValueError
        return created_at.astimezone(UTC), str(UUID(job_id))
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        raise ApiError(422, ErrorCode.INVALID_REQUEST, "历史分页参数无效。") from exc
