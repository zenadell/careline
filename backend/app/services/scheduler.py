"""Follow-up scheduler: finds due follow-ups, checks eligibility and consent,
creates the call record, and asks the telephony provider to ring."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text

from ..db import TenantContext, transaction
from ..models import Call, EmergencyContact, FollowUp, Patient
from . import audit, call_settings, clinical, nurse_calls, push, voice_line
from .consent import latest_consent
from .telephony import get_telephony

log = logging.getLogger("careline.scheduler")
CALL_NOW = "Call now (staff request)"
THEN_LATER = timedelta(minutes=30)
state = {"last_run": None, "last_error": None, "dispatched": 0}


async def _whose_phone(db, fu: FollowUp, patient: Patient) -> str | None:
    if fu.call_type != "family_alert":
        return patient.phone
    contact = (await db.execute(select(EmergencyContact).where(EmergencyContact.patient_id == patient.id))).scalars().first()
    return contact.phone if contact else None


async def _eligibility(db, fu: FollowUp, patient: Patient | None) -> str:
    if patient is None or patient.status != "active":
        return "patient is not active"
    if fu.call_type == "checkin" and not await latest_consent(db, patient.id, "automated_calls"):
        return "no consent for automated calls"
    if fu.call_type == "family_alert" and not await _whose_phone(db, fu, patient):
        return "no emergency contact"
    return ""


async def on_a_call(db, patient_id) -> bool:
    """Her phone rings already, or she is talking. On 25 December three check-ins of one mother rang in the same second."""
    return (await db.execute(select(Call.id).where(
        Call.patient_id == patient_id, Call.call_type != "family_alert", Call.status.in_(("ringing", "in_progress")),
        Call.created_at > datetime.now(timezone.utc) - timedelta(hours=1)).limit(1))).first() is not None


async def close_unfinished(ring_minutes: int) -> None:
    """Nobody picked up in time, or the voice agent broke down and never told us how the call ended."""
    async with transaction(TenantContext(scope="system")) as db:
        rows = (await db.execute(text("SELECT * FROM unfinished_calls(:m)"), {"m": ring_minutes})).all()
    for call_id, hospital_id, outcome, old in rows:
        async with transaction(TenantContext(hospital_id=hospital_id, scope="system")) as db:
            call = await db.get(Call, call_id, with_for_update=True)
            await clinical.complete_call(
                db, call, summary="" if outcome == "no_answer" else "The call broke off. Please call back.", transcript=[],
                outcome=outcome, actor="scheduler", try_again=not old)
        voice_line.close(call)


async def decide_overdue() -> None:
    """She was being asked more about a danger sign, and nothing came any more: it is decided with what is known."""
    async with transaction(TenantContext(scope="system")) as db:
        rows = (await db.execute(text("SELECT * FROM undecided_calls()"))).all()
    for call_id, hospital_id in rows:
        async with transaction(TenantContext(hospital_id=hospital_id, scope="system")) as db:
            call = await db.get(Call, call_id, with_for_update=True)
            if call.decide_by:
                await clinical.ingest_symptoms(db, call, [], actor="scheduler")


async def run_once(limit: int = 20) -> int:
    async with transaction(TenantContext(scope="system")) as db:
        s = await call_settings.load(db)
        claimed = (await db.execute(text("SELECT id, hospital_id FROM claim_due_follow_ups(:n, :automatic)"),
                                    {"n": limit, "automatic": s.automatic_calls})).all()
    placed = 0
    for fu_id, hospital_id in claimed:
        async with transaction(TenantContext(hospital_id=hospital_id, scope="system")) as db:
            fu = await db.get(FollowUp, fu_id)
            patient = await db.get(Patient, fu.patient_id)
            problem = await _eligibility(db, fu, patient)
            if problem:
                fu.status, fu.last_error = "blocked", problem
                await audit.record(db, "follow_up.blocked", actor_type="system", actor_id="scheduler",
                                   hospital_id=hospital_id, entity_type="follow_up", entity_id=fu.id,
                                   details={"reason": problem})
                continue
            if fu.call_type == "checkin" and await on_a_call(db, patient.id):  # after that call it may not be needed any more
                fu.status, fu.scheduled_at, fu.last_error = "scheduled", datetime.now(timezone.utc) + THEN_LATER, "she was on another call"
                continue
            telephony = get_telephony(await _whose_phone(db, fu, patient))
            call = Call(hospital_id=hospital_id, patient_id=fu.patient_id, follow_up_id=fu.id, direction="outbound",
                        call_type=fu.call_type, status="ringing", provider=telephony.name, language=patient.language)
            db.add(call)
            fu.status = "in_progress"
            await db.flush()
            call_id, call_type = call.id, call.call_type
            if fu.reason == CALL_NOW or call_type == "family_alert":
                voice_line.ring_at_once(call_id)
            await audit.record(db, "call.dispatched", actor_type="system", actor_id="scheduler",
                               hospital_id=hospital_id, entity_type="call", entity_id=call.id,
                               details={"call_type": call_type, "provider": telephony.name})
        try:
            await telephony.place_call(call_id, call_type)
            if telephony.name == "simulated":  # it rings on a page, which may be closed
                push.ring(call_id, hospital_id)
            placed += 1
        except Exception as e:  # mark failed, never crash the loop
            log.exception("placing call %s failed", call_id)
            async with transaction(TenantContext(hospital_id=hospital_id, scope="system")) as db:
                call = await db.get(Call, call_id)
                call.status, call.outcome = "failed", "dispatch_error"
                fu = await db.get(FollowUp, fu_id)
                fu.status, fu.last_error = "failed", type(e).__name__
    state["dispatched"] += placed
    return placed


async def loop(interval: int) -> None:
    while True:
        try:
            async with transaction(TenantContext(scope="system")) as db:
                ring_minutes = (await call_settings.load(db)).ring_minutes
            await nurse_calls.give_forgotten_to_ai()
            await decide_overdue()
            await close_unfinished(ring_minutes)
            await run_once()
            state["last_run"], state["last_error"] = datetime.now(timezone.utc).isoformat(), None
        except Exception as e:
            log.exception("scheduler tick failed")
            state["last_error"] = type(e).__name__
        await asyncio.sleep(interval)
