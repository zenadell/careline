"""Telephony providers behind one interface, so the PBX can change (LiveKit SIP
now; Asterisk ARI later) without touching the workflow.

Only the call id leaves the backend: the voice agent fetches everything else
through the authenticated voice API, so no patient data sits in telephony metadata."""

from __future__ import annotations

import json
import logging
import uuid
from typing import Protocol

from ..config import get_settings
from ..db import TenantContext, transaction
from . import call_settings, voice_line, webcall
from .sms import is_demo_number

log = logging.getLogger("careline.telephony")


class Telephony(Protocol):
    name: str

    async def place_call(self, call_id: uuid.UUID, call_type: str) -> None: ...


class SimulatedTelephony:
    """No phone. The call waits in 'ringing' until she, or the family member who is rung, answers it on their own screen."""

    name = "simulated"

    async def place_call(self, call_id: uuid.UUID, call_type: str) -> None:
        log.info("simulated call %s (%s) is ringing", call_id, call_type)
        if await _agent_place() == "server":
            voice_line.open_line(str(call_id), str(call_id))  # from now on her phone waits for the agent to be ready
            voice_line.in_background(webcall.send_ahead(call_id))


class LiveKitTelephony:
    name = "livekit"

    async def place_call(self, call_id: uuid.UUID, call_type: str) -> None:
        from livekit import api

        s, metadata, name = get_settings(), {"call_id": str(call_id)}, get_settings().voice_agent_name
        if await _agent_place() == "server":
            metadata["line"], name = voice_line.open_line(str(call_id), str(call_id)).name, s.voice_server_agent_name
        async with api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret) as lk:
            await lk.agent_dispatch.create_dispatch(api.CreateAgentDispatchRequest(
                agent_name=name,
                room=f"careline-{call_type}-{call_id}",
                metadata=json.dumps(metadata),
            ))


async def _agent_place() -> str:
    async with transaction(TenantContext(scope="system")) as db:
        return (await call_settings.load(db)).agent_place


def on_her_screen(phone: str | None) -> bool:
    """Does this person answer on their own web page instead of a phone? Everybody does while there is no phone line. With one,
    only the demo patients still do: their numbers are made up, and ringing them could reach a stranger."""
    return get_settings().telephony != "livekit" or is_demo_number(phone)


def get_telephony(phone: str | None = None) -> Telephony:
    s = get_settings()
    if not on_her_screen(phone):
        if not (s.livekit_url and s.livekit_api_key and s.livekit_api_secret):
            raise RuntimeError("CARELINE_TELEPHONY=livekit needs CARELINE_LIVEKIT_URL, _API_KEY and _API_SECRET")
        return LiveKitTelephony()
    return SimulatedTelephony()
