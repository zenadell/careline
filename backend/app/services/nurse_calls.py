"""A nurse and a patient talk to each other, without the AI.

- A patient asks for help. If her clinic wants to pick up itself and somebody is at a screen there, it rings at the clinic first.
  The first nurse who picks up talks to her. After RINGS_FOR seconds the AI takes the call. She stays on the line all the time and
  never has to call twice. There is no way to switch the AI off as the second choice: nobody who asks for help may stay unanswered.
- A nurse rings a patient, whenever she wants.

Both use the room that an AI call would use, and nothing is recorded. The nurse can write down afterwards what was said."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import TenantContext, after_commit, transaction
from ..models import Call, Hospital
from . import audit, call_settings, clinical, push, voice_line, webcall

log = logging.getLogger("careline.nurse_calls")

RINGS_FOR = 20  # seconds at her clinic. She may be in danger, so not longer
HER_PHONE_RINGS_FOR = 45
AT_A_SCREEN = 8.0  # a dashboard asks for calls every 2.5 seconds. Longer ago than this: it was closed
LOOKS = 1.5
GONE = 4  # looks without one of them. On bad internet somebody can be away for a moment
CONNECTS_WITHIN = 45
OVER = ("completed", "no_answer", "failed")
KIND = "nurse"
SECOND_TAP = timedelta(seconds=6)

_screens: dict[uuid.UUID, float] = {}


def at_a_screen(hospital_id: uuid.UUID) -> None:
    """Somebody who may pick up, and whose browser has a microphone, is looking at the dashboard of this facility."""
    _screens[hospital_id] = time.monotonic()


async def rings_at_clinic(h: Hospital) -> bool:
    """Somebody there can hear it: a dashboard is open, or a nurse's computer or phone rings while CareLine is closed."""
    if h.answers != "nurse":
        return False
    return time.monotonic() - _screens.get(h.id, -AT_A_SCREEN) < AT_A_SCREEN or await push.a_nurse_can_be_rung(h.id)


async def _ring_closed_pages(call_id: uuid.UUID, hospital_id: uuid.UUID) -> None:
    rang = await push.tell_nurses({hospital_id}, "calling")
    while rang:
        await asyncio.sleep(LOOKS)
        async with transaction(TenantContext(hospital_id=hospital_id, scope="system")) as db:
            call = await db.get(Call, call_id)
        if call is None or call.status != "ringing" or call.rings_clinic_until is None:
            await push.tell_nurses(rang, "over")
            return


async def ring_clinic(db: AsyncSession, call: Call) -> dict:
    """Her pass for the call. She hears it ring, and whoever picks up comes to her."""
    call.rings_clinic_until = datetime.now(timezone.utc) + timedelta(seconds=RINGS_FOR)
    await db.flush()
    if (await call_settings.load(db)).agent_place == "server":
        voice_line.in_background(voice_line.wake())  # if nobody picks up, she should not wait for the AI to wake up as well
    _follow(db, call)
    call_id, hospital_id = call.id, call.hospital_id

    async def also_closed_pages() -> None:
        voice_line.in_background(_ring_closed_pages(call_id, hospital_id))
    after_commit(db, also_closed_pages)
    return her_pass(call)


def her_pass(call: Call) -> dict:
    left = (call.rings_clinic_until - datetime.now(timezone.utc)).total_seconds()
    return webcall.talk_pass(str(call.id), webcall.HER) | {"rings_for": max(1, round(left))}


async def she_is_calling(db: AsyncSession, patient_id: uuid.UUID) -> Call | None:
    """Her own call, while it rings at the clinic. A second tap on the button, or her page loaded again, comes back to it. When the AI has it,
    only a second tap does: if she calls again later, something is wrong with the first call, and she gets a new one."""
    now = datetime.now(timezone.utc)
    return (await db.execute(select(Call).where(
        Call.patient_id == patient_id, Call.direction == "inbound", Call.provider == "simulated", Call.status == "ringing",
        or_(Call.rings_clinic_until > now, and_(Call.rings_clinic_until.is_(None), Call.created_at > now - SECOND_TAP)))
        .order_by(Call.created_at.desc()).limit(1).with_for_update())).scalar_one_or_none()


async def ring_her(db: AsyncSession, call: Call) -> dict:
    """The nurse's pass. She waits on the line until the patient picks up."""
    _follow(db, call)
    call_id, hospital_id = call.id, call.hospital_id

    async def also_a_closed_page() -> None:
        push.ring(call_id, hospital_id, HER_PHONE_RINGS_FOR)
    after_commit(db, also_a_closed_page)
    return webcall.talk_pass(str(call.id), webcall.NURSE) | {"rings_for": HER_PHONE_RINGS_FOR}


def picked_up(call: Call) -> None:
    call.status, call.rings_clinic_until = "in_progress", None
    call.started_at = call.started_at or datetime.now(timezone.utc)


async def over(db: AsyncSession, call: Call, *, actor: str) -> None:
    """One of them hung up, or nobody picked up."""
    if call.status in OVER:
        return
    call.rings_clinic_until = None
    await clinical.complete_call(db, call, summary="", transcript=[], outcome="completed" if call.started_at else "no_answer", actor=actor)
    after_commit(db, lambda: voice_line.end_room(webcall.room_of(call.id)))


async def give_to_ai(call_id: uuid.UUID, hospital_id: uuid.UUID) -> bool:
    """False: a nurse was faster, or it is over."""
    async with transaction(TenantContext(hospital_id=hospital_id, scope="system")) as db:
        call = await db.get(Call, call_id, with_for_update=True)
        if call is None or call.status != "ringing" or call.rings_clinic_until is None:
            return False
        call.rings_clinic_until = None
        place = (await call_settings.load(db)).agent_place
        await audit.record(db, "call.given_to_ai", actor_type="system", actor_id="nurse_calls", hospital_id=hospital_id,
                           entity_type="call", entity_id=call_id)
    for wait in (1, 3, 0):
        try:
            await webcall.send_agent(place, str(call_id), {"call_id": str(call_id), "call_type": "emergency", "web": True})
            return True
        except Exception as e:
            log.warning("could not send the voice agent to call %s: %s", call_id, e)
            await asyncio.sleep(wait)
    async with transaction(TenantContext(hospital_id=hospital_id, scope="system")) as db:  # her clinic is told to call her back
        call = await db.get(Call, call_id, with_for_update=True)
        await over(db, call, actor="nurse_calls")
    return False


async def give_forgotten_to_ai() -> None:
    async with transaction(TenantContext(scope="system")) as db:
        rows = (await db.execute(text("SELECT * FROM calls_nobody_took()"))).all()
    for call_id, hospital_id in rows:
        await give_to_ai(call_id, hospital_id)


# --- one call, from the first ring until it is over ----------------------------------------------------------------------
# The pages can be closed and the internet can fail, so it is not left to them to say that a call has ended.

def _follow(db: AsyncSession, call: Call) -> None:
    call_id, hospital_id = call.id, call.hospital_id

    async def start() -> None:
        voice_line.in_background(follow(call_id, hospital_id))
    after_commit(db, start)


async def follow(call_id: uuid.UUID, hospital_id: uuid.UUID) -> None:
    caller, seen, away = "", set(), 0
    while True:
        await asyncio.sleep(LOOKS)
        async with transaction(TenantContext(hospital_id=hospital_id, scope="system")) as db:
            call = await db.get(Call, call_id)
        if call is None or call.status in OVER:
            return
        now, here = datetime.now(timezone.utc), await webcall.who_is_in(str(call_id))
        caller = webcall.HER if call.direction == "inbound" else webcall.NURSE
        seen |= here or set()
        if call.status == "ringing":
            if call.direction == "inbound" and call.rings_clinic_until is None:
                return  # the AI has it
            away = away + 1 if here is not None and caller in seen and caller not in here else 0
            if away >= 2:  # whoever called has hung up
                return await _close(call_id, hospital_id)
            if call.direction == "inbound" and now >= call.rings_clinic_until:
                await give_to_ai(call_id, hospital_id)
                return
            if now - call.created_at > timedelta(seconds=HER_PHONE_RINGS_FOR) and call.direction == "outbound":
                return await _close(call_id, hospital_id)
            continue
        both = {webcall.HER, webcall.NURSE}
        if not both <= seen:  # still connecting
            if now - call.started_at > timedelta(seconds=CONNECTS_WITHIN):
                return await _close(call_id, hospital_id)
            continue
        away = away + 1 if here is not None and not both <= here else 0
        if away >= GONE:
            return await _close(call_id, hospital_id)


async def _close(call_id: uuid.UUID, hospital_id: uuid.UUID) -> None:
    async with transaction(TenantContext(hospital_id=hospital_id, scope="system")) as db:
        await over(db, await db.get(Call, call_id, with_for_update=True), actor="nurse_calls")


async def ringing_her(db: AsyncSession) -> Call | None:
    """A nurse who rings the patient who is signed in. RLS returns only her own calls."""
    return (await db.execute(select(Call).where(
        Call.call_type == KIND, Call.status == "ringing",
        Call.created_at > datetime.now(timezone.utc) - timedelta(seconds=HER_PHONE_RINGS_FOR + 5))
        .order_by(Call.created_at.desc()).limit(1))).scalar_one_or_none()
