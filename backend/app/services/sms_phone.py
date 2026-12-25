"""Our own phone sends the sign-in codes: no SMS company, no fee but the SMS itself, and every number can be reached.

scripts/sms_phone.py runs on a Mac whose Messages app sends SMS through its owner's iPhone. It asks here what to send and says whether
Messages took it. Everything lives in this one process and only for seconds: no code is ever written down."""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field

ASKS_FOR = 20.0  # seconds one question of the Mac stays open
PATIENCE = 20.0  # seconds the mother's page waits until Messages has taken her code
LOOKS = 0.2
GONE_AFTER = 12.0  # seconds without a question: the Mac is asleep or offline


@dataclass
class Message:
    to: str
    text: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    answer: str | None = None  # "" when Messages took it, otherwise why not


_waiting: list[Message] = []
_handed: dict[str, Message] = {}
_state = {"seen": float("-inf"), "turn": 0}


def connected() -> bool:
    return time.monotonic() - _state["seen"] < GONE_AFTER


async def next_message() -> Message | None:
    """Only the newest question gets an answer: an older one belongs to a connection that broke."""
    _state["turn"] += 1
    turn, until = _state["turn"], time.monotonic() + ASKS_FOR
    while turn == _state["turn"]:
        _state["seen"] = time.monotonic()
        if _waiting:
            message = _waiting.pop(0)
            _handed[message.id] = message
            return message
        if time.monotonic() >= until:
            break
        await asyncio.sleep(LOOKS)
    return None


def done(message_id: str, why: str) -> bool:
    if (message := _handed.pop(message_id, None)) is None:
        return False
    message.answer = why
    return True


async def send(to: str, text: str) -> str:
    """Returns "" when the phone took it, otherwise why not."""
    message, until = Message(to, text), time.monotonic() + PATIENCE
    _waiting.append(message)
    try:
        while message.answer is None:
            if time.monotonic() >= until:
                return "no answer"
            await asyncio.sleep(LOOKS)
        return message.answer
    finally:
        _handed.pop(message.id, None)
        if message in _waiting:
            _waiting.remove(message)
