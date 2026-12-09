# @contributor QiHao

"""统一编码三个答案，并管理账号找回的验证次数。"""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta

from api.security import verify_password


def encode_answers(answers: tuple[str, str, str]) -> str:
    """保留顺序和大小写，以 JSON 数组编码避免答案拼接歧义。"""
    return json.dumps(answers, ensure_ascii=False, separators=(",", ":"))


@dataclass
class RecoveryRecord:
    """一次事务内读取和更新的找回凭据及冷却状态，时间为 UTC。"""

    answers_hash: str
    failures: int = 0
    blocked_until: datetime | None = None

    def check(self, answers: str, now: datetime) -> bool:
        """核对整组答案，连续五次失败后暂停十五分钟。"""
        if self.blocked_until is not None:
            if now < self.blocked_until:
                return False
            self.failures = 0
            self.blocked_until = None
        if verify_password(answers, self.answers_hash):
            self.failures = 0
            return True
        self.failures += 1
        if self.failures == 5:
            self.blocked_until = now + timedelta(minutes=15)
        return False
