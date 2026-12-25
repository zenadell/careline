"""Internet calls: a browser stands in for the phone and talks to the same voice agent.

Used while telephony is 'simulated' (no phone line). With a real line, the patient's phone rings instead."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import TenantContext, apply_context
from ..models import Call
from . import call_settings, clinical, voice_line

log = logging.getLogger("careline.webcall")
HER, NURSE = "web-caller", "clinic-nurse"  # who is who in the room. HER is also her family, on their own call


def room_of(key: object) -> str:
    """Somebody who rang the CareLine number is in a room that LiveKit has made (reception.py)."""
    return voice_line.room_of_a_phone_call(str(key)) or f"careline-web-{key}"


def _room_config(place: str, key: str, metadata: dict):
    """The room of one call, and which voice agent is sent to it. Only the call id leaves the backend: no name, phone number
    or health data. On LiveKit's server the agent reaches us over a private line."""
    from livekit import api

    s = get_settings()
    if not (s.livekit_url and s.livekit_api_key and s.livekit_api_secret):
        raise HTTPException(503, "Internet calls need the CARELINE_LIVEKIT_* values in backend/.env")
    name = s.voice_agent_name
    if place == "server":
        line = voice_line.open_line(key, metadata.get("call_id", ""))
        name, metadata = s.voice_server_agent_name, metadata | {"line": line.name}
    return dict(empty_timeout=200 if place == "server" else 30, departure_timeout=5, max_participants=4,
                agents=[api.RoomAgentDispatch(agent_name=name, metadata=json.dumps(metadata))])


def join_pass(place: str, key: str, metadata: dict) -> dict:
    """A short-lived pass for one call. If the voice agent is not in the room yet, it is sent there when the browser joins."""
    return _pass(key, HER, _room_config(place, key, metadata))


def talk_pass(key: str, who: str) -> dict:
    """The same, for a call between a nurse and a patient: no voice agent is sent."""
    return _pass(key, who, dict(empty_timeout=60, departure_timeout=20, max_participants=4))


def _pass(key: str, who: str, config: dict) -> dict:
    from livekit import api

    s = get_settings()
    if not (s.livekit_url and s.livekit_api_key and s.livekit_api_secret):
        raise HTTPException(503, "Internet calls need the CARELINE_LIVEKIT_* values in backend/.env")
    token = (api.AccessToken(s.livekit_api_key, s.livekit_api_secret)
             .with_identity(who).with_ttl(timedelta(minutes=15))
             .with_grants(api.VideoGrants(room_join=True, room=room_of(key), can_subscribe=True, can_publish_data=False,
                                          can_publish=True, can_publish_sources=["microphone"]))
             .with_room_config(api.RoomConfiguration(**config))
             .to_jwt())
    return {"url": s.livekit_url, "token": token}


async def send_agent(place: str, key: str, metadata: dict) -> None:
    """She is in the room already, and no nurse picked up."""
    from livekit import api

    [agent] = _room_config(place, key, metadata)["agents"]
    s = get_settings()
    async with api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret) as lk:
        await lk.agent_dispatch.create_dispatch(api.CreateAgentDispatchRequest(
            agent_name=agent.agent_name, room=room_of(key), metadata=agent.metadata))


async def who_is_in(key: str) -> set[str] | None:
    """None: LiveKit could not be asked just now."""
    from livekit import api

    s = get_settings()
    try:
        async with asyncio.timeout(8), api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret) as lk:
            here = (await lk.room.list_participants(api.ListParticipantsRequest(room=room_of(key)))).participants
            # Whoever is neither a nurse nor the AI is her, also on an ordinary phone, where LiveKit gives her another name.
            return {p.identity if p.identity == NURSE else HER for p in here if p.kind != api.ParticipantInfo.Kind.AGENT}
    except api.TwirpError as e:
        return set() if e.code == "not_found" else None  # nobody has come yet, or everybody has left
    except Exception as e:
        log.info("could not look into call %s: %s", key, e)
        return None


async def answer_pass(db: AsyncSession, call: Call) -> dict:
    if call.provider != "simulated" or call.status != "ringing":
        raise HTTPException(409, "This call is no longer ringing")
    place = (await call_settings.load(db)).agent_place
    return join_pass(place, str(call.id), {"call_id": str(call.id), "web": True})


async def send_ahead(call_id: uuid.UUID) -> None:
    """Her phone rings: the voice agent on LiveKit's server wakes up and gets ready while it does."""
    from livekit import api

    s, key = get_settings(), str(call_id)
    try:
        config = _room_config("server", key, {"call_id": key, "web": True})
        async with api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret) as lk:
            await lk.room.create_room(api.CreateRoomRequest(name=room_of(key), **config))
    except Exception as e:  # she can still answer: the agent is then sent when she does
        log.warning("could not send the voice agent ahead for call %s: %s", call_id, e)


# --- the phone of whoever is signed in: the mother's, or her family's ----------------------------------------------------
# Only while there is no phone line: with a real line their own phone rings and nothing shows on a screen.

async def ringing(db: AsyncSession, call_type: str) -> Call | None:
    """RLS returns only calls that ring this person."""
    ring_minutes = (await call_settings.load(db)).ring_minutes
    return (await db.execute(select(Call).where(
        Call.call_type == call_type, Call.status == "ringing", Call.provider == "simulated",
        Call.created_at > datetime.now(timezone.utc) - timedelta(minutes=ring_minutes))
        .order_by(Call.created_at.desc()).limit(1))).scalar_one_or_none()


async def may_ring_now(db: AsyncSession, call: Call | None) -> bool:
    return call is not None and voice_line.may_ring(call, (await call_settings.load(db)).agent_place)


async def answer(db: AsyncSession, call_type: str) -> dict:
    return await answer_pass(db, await _answerable(db, call_type))


async def decline(db: AsyncSession, call_type: str, actor: str) -> None:
    """Same as not picking up the phone."""
    call_id, hospital_id = (c := await _answerable(db, call_type)).id, c.hospital_id
    await apply_context(db, TenantContext(hospital_id=hospital_id, scope="service"))
    call = await db.get(Call, call_id)
    await clinical.complete_call(db, call, summary="", transcript=[], outcome="no_answer", actor=actor)
    voice_line.close(call)


async def _answerable(db: AsyncSession, call_type: str) -> Call:
    call = await ringing(db, call_type)
    if call is None:
        raise HTTPException(409, "This call is no longer ringing")
    return call
