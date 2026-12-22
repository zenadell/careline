"""Follow-up scheduler: finds due follow-ups, checks eligibility and consent,
creates the call record, and asks the telephony provider to ring."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select, text

from ..db import TenantContext, transaction
from ..models import Call, Consent, EmergencyContact, FollowUp, Patient
from . import audit
from .telephony import get_telephony

log = logging.getLogger("careline.scheduler")
state = {"last_run": None, "last_error": None, "dispatched": 0}


async def latest_consent(db, patient_id, consent_type: str) -> bool:
    row = (await db.execute(select(Consent).where(Consent.patient_id == patient_id,
                                                   Consent.consent_type == consent_type)
                            .order_by(Consent.recorded_at.desc()).limit(1))).scalar_one_or_none()
    return bool(row and row.granted)


async def _eligibility(db, fu: FollowUp, patient: Patient | None) -> str:
    if patient is None or patient.status != "active":
        return "patient is not active"
    if fu.call_type == "checkin" and not await latest_consent(db, patient.id, "automated_calls"):
        return "no consent for automated calls"
    if fu.call_type == "family_alert":
        contact = (await db.execute(select(EmergencyContact).where(
            EmergencyContact.patient_id == patient.id))).scalars().first()
        if contact is None:
            return "no emergency contact"
    return ""


async def run_once(limit: int = 20) -> int:
    async with transaction(TenantContext(scope="system")) as db:
        claimed = (await db.execute(text("SELECT id, hospital_id FROM claim_due_follow_ups(:n)"),
                                    {"n": limit})).all()
    telephony = get_telephony()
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
            call = Call(hospital_id=hospital_id, patient_id=fu.patient_id, follow_up_id=fu.id, direction="outbound",
                        call_type=fu.call_type, status="ringing", provider=telephony.name, language=patient.language)
            db.add(call)
            fu.status = "in_progress"
            await db.flush()
            call_id, call_type = call.id, call.call_type
            await audit.record(db, "call.dispatched", actor_type="system", actor_id="scheduler",
                               hospital_id=hospital_id, entity_type="call", entity_id=call.id,
                               details={"call_type": call_type, "provider": telephony.name})
        try:
            await telephony.place_call(call_id, call_type)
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
            await run_once()
            state["last_run"], state["last_error"] = datetime.now(timezone.utc).isoformat(), None
        except Exception as e:
            log.exception("scheduler tick failed")
            state["last_error"] = type(e).__name__
        await asyncio.sleep(interval)
