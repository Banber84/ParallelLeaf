#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""管理员专用的只读监控接口，独立于普通读者会话。"""

from secrets import compare_digest

from fastapi import APIRouter, Depends, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from api.config import get_settings
from api.errors import ApiError, ErrorCode
from api.repositories.monitor import read_snapshot
from api.schemas.monitor import MonitorSnapshot

router = APIRouter(tags=["monitor"])
bearer = HTTPBearer(auto_error=False)


def require_monitor_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> None:
    """未设置令牌时关闭入口，不接受 Cookie 或 URL 中的令牌。"""
    expected = get_settings().monitor_token.get_secret_value().strip()
    if not expected:
        raise ApiError(404, ErrorCode.MONITOR_DISABLED, "监控接口未启用。")
    if not credentials or not compare_digest(credentials.credentials.encode(), expected.encode()):
        raise ApiError(401, ErrorCode.MONITOR_UNAUTHORIZED, "需要有效的管理员监控令牌。")


@router.get("/admin/monitor", dependencies=[Depends(require_monitor_token)])
def monitor(response: Response) -> MonitorSnapshot:
    """返回 Worker 状态与队列统计，不提供书名、原译文或账号明细。"""
    response.headers["Cache-Control"] = "no-store"
    return read_snapshot()
