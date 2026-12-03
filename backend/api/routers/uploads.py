#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor banber

"""上传接口路由。"""

from fastapi import APIRouter, Depends, File, UploadFile

from api.config import get_settings
from api.deps import get_current_user, get_repositories
from api.repositories.interfaces import Repositories, UserRecord
from api.schemas.uploads import UploadResponse
from api.services import upload_service

router = APIRouter(tags=["uploads"])


@router.post("/job-uploads", status_code=201, response_model=UploadResponse)
async def create_upload(
    file: UploadFile = File(...),
    user: UserRecord = Depends(get_current_user),
    repos: Repositories = Depends(get_repositories),
) -> UploadResponse:
    """上传原书并预检，检查通过后返回 upload_id。"""
    return await upload_service.create_upload(
        file, user, repos, get_settings().max_upload_bytes
    )
