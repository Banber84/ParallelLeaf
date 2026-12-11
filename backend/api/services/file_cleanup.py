#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""清理已删除的任务或账号在私有存储中的文件。"""

import logging
import shutil
from pathlib import Path
from uuid import UUID

from api.repositories.interfaces import DeletedFiles


def cleanup_files(root: Path, user_id: int, files: DeletedFiles) -> None:
    """仅在数据库提交后清理，遗留文件由停写巡检处理。"""
    root = root.resolve()
    logger = logging.getLogger(__name__)
    upload_dir = root / "uploads" / str(user_id)
    for key in files.upload_keys:
        path = root / key
        try:
            if Path(key).is_absolute() or path.parent.resolve() != upload_dir:
                raise ValueError("原书位于账号目录之外")
            path.unlink(missing_ok=True)
        except (ValueError, OSError):
            logger.exception("删除记录后未能清理原书 %s", key)
    for job_id in files.job_ids:
        try:
            path = root / "artifacts" / str(UUID(job_id))
            if path.parent.resolve() != root / "artifacts":
                raise ValueError("成品目录超出存储范围")
            shutil.rmtree(path)
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            logger.exception("删除记录后未能清理任务成品 %s", job_id)
