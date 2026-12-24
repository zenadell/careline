"""Somebody rings the CareLine number, and the voice agent runs on LiveKit's server.

LiveKit makes a room for that call and sends the agent there. This backend has no public address, so nobody can tell it. It looks
for new rooms itself, every LOOKS seconds, and dials into the private line of that call (voice_line.py). On that line the agent can
only do one thing at first: say who is calling, which creates the call. After that the line is for this call alone.

`careline-phone setup` in voice-agent/ makes the phone line and the rule that names these rooms."""

from __future__ import annotations

import asyncio
import logging

from ..config import get_settings
from ..db import TenantContext, transaction
from . import call_settings, voice_line

log = logging.getLogger("careline.reception")
ROOMS = "careline-emergency-"
LOOKS = 1.5  # seconds
OTHERWISE = 15.0  # no phone line, or the agent runs beside us: then it asks over HTTP


async def look(lk, seen: set[str]) -> None:
    from livekit import api

    rooms = {r.name for r in (await lk.room.list_rooms(api.ListRoomsRequest())).rooms if r.name.startswith(ROOMS)}
    for name in rooms - seen:
        log.info("somebody rings the CareLine number")
        voice_line.open_line(name)
    seen.clear()
    seen.update(rooms)


async def _on_duty() -> bool:
    s = get_settings()
    if s.telephony not in ("incoming", "livekit") or not (s.livekit_url and s.livekit_api_key and s.livekit_api_secret):
        return False
    async with transaction(TenantContext(scope="system")) as db:
        return (await call_settings.load(db)).agent_place == "server"


async def loop() -> None:
    from livekit import api

    seen: set[str] = set()
    while True:
        try:
            if not await _on_duty():
                await asyncio.sleep(OTHERWISE)
                continue
            s = get_settings()
            async with api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret) as lk:
                for _ in range(40):  # about a minute, then the settings are read again
                    await look(lk, seen)
                    await asyncio.sleep(LOOKS)
        except Exception as e:
            log.warning("could not look for incoming calls: %s", e)
            await asyncio.sleep(LOOKS)
