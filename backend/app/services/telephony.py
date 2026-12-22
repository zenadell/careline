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

log = logging.getLogger("careline.telephony")


class Telephony(Protocol):
    name: str

    async def place_call(self, call_id: uuid.UUID, call_type: str) -> None: ...


class SimulatedTelephony:
    """No phone. The call waits in 'ringing' until the test console answers it."""

    name = "simulated"

    async def place_call(self, call_id: uuid.UUID, call_type: str) -> None:
        log.info("simulated call %s (%s) is ringing", call_id, call_type)


class LiveKitTelephony:
    name = "livekit"

    async def place_call(self, call_id: uuid.UUID, call_type: str) -> None:
        from livekit import api

        s = get_settings()
        async with api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret) as lk:
            await lk.agent_dispatch.create_dispatch(api.CreateAgentDispatchRequest(
                agent_name=s.voice_agent_name,
                room=f"careline-{call_type}-{call_id}",
                metadata=json.dumps({"call_id": str(call_id)}),
            ))


def get_telephony() -> Telephony:
    s = get_settings()
    if s.telephony == "livekit":
        if not (s.livekit_url and s.livekit_api_key and s.livekit_api_secret):
            raise RuntimeError("CARELINE_TELEPHONY=livekit needs CARELINE_LIVEKIT_URL, _API_KEY and _API_SECRET")
        return LiveKitTelephony()
    return SimulatedTelephony()
