#!/usr/bin/env python
# -*- coding:utf-8 -*-

# @contributor Banber84

"""隔离的模拟邮箱，只能在创建应用的 Python 进程中读取。"""

from collections import deque
from dataclasses import dataclass
from threading import Lock
from time import monotonic


@dataclass(frozen=True, repr=False)
class Message:
    """纯文本邮件，避免在调试输出中隐式显示验证码。"""

    recipient: str
    subject: str
    body: str


class FixtureMailbox:
    """最多保留 100 封近期邮件，按收件地址取出后立即移除。"""

    def __init__(self) -> None:
        self._messages: deque[tuple[float, Message]] = deque(maxlen=100)
        self._lock = Lock()

    def _purge(self) -> None:
        while self._messages and self._messages[0][0] <= monotonic():
            self._messages.popleft()

    def send(self, recipient: str, subject: str, body: str) -> None:
        """在内存中投递，十分钟后不可读取。"""
        with self._lock:
            self._purge()
            self._messages.append((monotonic() + 600, Message(recipient, subject, body)))

    def receive(self, recipient: str) -> Message | None:
        """按投递顺序读取一封邮件，没有匹配邮件时返回空值。"""
        with self._lock:
            self._purge()
            for index, (_, message) in enumerate(self._messages):
                if message.recipient == recipient:
                    del self._messages[index]
                    return message
        return None
