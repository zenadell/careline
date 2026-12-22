"""The central workflow: structured symptoms -> rules engine -> assessment ->
alert -> notifications. Shared by the voice service API and the dev simulator."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import (
    Alert,
    Appointment,
    Assessment,
    Call,
    EmergencyContact,
    FollowUp,
    Hospital,
    Notification,
    SymptomObservation,
)
from ..rules.engine import Observation, evaluate
from ..schemas import SymptomIn
from . import audit
from .appointments import LAGOS

_LEVEL = {"green": 0, "amber": 1, "red": 2}
FINAL_FOLLOW_UP = {"completed": "completed", "no_answer": "no_answer", "failed": "failed"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def ingest_symptoms(db: AsyncSession, call: Call, symptoms: list[SymptomIn], *, actor: str) -> dict:
    if call.status in ("queued", "ringing"):
        call.status, call.started_at = "in_progress", call.started_at or _now()
    for s in symptoms:
        db.add(SymptomObservation(hospital_id=call.hospital_id, call_id=call.id, code=s.code, present=s.present,
                                  confidence=s.confidence, patient_words=s.patient_words or None))
    await db.flush()

    rows = (await db.execute(select(SymptomObservation).where(SymptomObservation.call_id == call.id)
                             .order_by(SymptomObservation.created_at, SymptomObservation.id))).scalars().all()
    ev = evaluate([Observation(r.code, r.present, r.confidence) for r in rows],
                  emergency_line=call.call_type == "emergency")

    assessment = Assessment(hospital_id=call.hospital_id, call_id=call.id, patient_id=call.patient_id,
                            level=ev.level, rules_version=ev.rules_version, matched_rules=ev.matched_rules,
                            explanation=ev.explanation, clarify=ev.clarify)
    db.add(assessment)
    await db.flush()
    await audit.record(db, "assessment.created", actor_type="service", actor_id=actor, hospital_id=call.hospital_id,
                       entity_type="call", entity_id=call.id,
                       details={"level": ev.level, "rules": ev.matched_rules, "rules_version": ev.rules_version})

    alerts_sent: list[str] = []
    alert = (await db.execute(select(Alert).where(Alert.call_id == call.id))).scalar_one_or_none()
    if ev.level in ("amber", "red"):
        if alert is None:
            alert = Alert(hospital_id=call.hospital_id, patient_id=call.patient_id, call_id=call.id,
                          assessment_id=assessment.id, severity=ev.level, explanation=ev.explanation)
            db.add(alert)
            await db.flush()
            await audit.record(db, "alert.created", actor_type="service", actor_id=actor,
                               hospital_id=call.hospital_id, entity_type="alert", entity_id=alert.id,
                               details={"severity": ev.level})
            alerts_sent += await _notify(db, alert, call, newly_red=ev.level == "red")
        elif _LEVEL[ev.level] > _LEVEL[alert.severity]:
            # Escalate amber -> red. Never downgrade within a call.
            alert.severity, alert.assessment_id, alert.explanation = ev.level, assessment.id, ev.explanation
            if alert.status == "resolved":
                alert.status = "open"
            await audit.record(db, "alert.escalated", actor_type="service", actor_id=actor,
                               hospital_id=call.hospital_id, entity_type="alert", entity_id=alert.id,
                               details={"severity": ev.level})
            alerts_sent += await _notify(db, alert, call, newly_red=True)

    level = ev.level
    if alert is not None and _LEVEL[alert.severity] > _LEVEL[level]:
        level = alert.severity  # what was already raised on this call stands
    if alert is not None and not alerts_sent:
        alerts_sent = await _sent_for(db, alert)
    return {"level": level, "matched_rules": ev.matched_rules, "clarify": ev.clarify if level != "red" else [],
            "alerts_sent": sorted(set(alerts_sent)), "advice": "", "explanation": ev.explanation}


async def _sent_for(db: AsyncSession, alert: Alert) -> list[str]:
    rows = (await db.execute(select(Notification).where(Notification.alert_id == alert.id))).scalars().all()
    out = []
    for n in rows:
        out.append({"dashboard": "dashboard", "sms": "health_worker_sms"}.get(n.channel, f"family_call:{n.recipient}"))
    return out


async def _notify(db: AsyncSession, alert: Alert, call: Call, *, newly_red: bool) -> list[str]:
    sent = ["dashboard"]
    existing = {(n.channel, n.recipient) for n in (await db.execute(
        select(Notification).where(Notification.alert_id == alert.id))).scalars()}

    def add(channel: str, recipient: str, status: str) -> None:
        if (channel, recipient) not in existing:
            db.add(Notification(hospital_id=alert.hospital_id, alert_id=alert.id, channel=channel,
                                recipient=recipient, status=status))
            existing.add((channel, recipient))

    add("dashboard", "facility_staff", "sent")
    if newly_red:
        # SMS delivery is Level 2: recorded as simulated until an SMS provider is configured.
        # The facility can turn it off; the dashboard alert and the family call never stop.
        hospital = await db.get(Hospital, alert.hospital_id)
        if hospital.sms_escalation:
            add("sms", "on_duty_health_worker", "simulated")
            sent.append("health_worker_sms")
        if call.patient_id and call.call_type != "family_alert":
            contact = (await db.execute(select(EmergencyContact).where(
                EmergencyContact.patient_id == call.patient_id))).scalars().first()
            if contact:
                add("call", contact.name, "queued")
                db.add(FollowUp(hospital_id=call.hospital_id, patient_id=call.patient_id, call_type="family_alert",
                                scheduled_at=_now(), reason=",".join(alert.explanation)[:300]))
                sent.append(f"family_call:{contact.name}")
    await db.flush()
    return sent


async def record_location(db: AsyncSession, call: Call, description: str, matched: bool | None, *, actor: str) -> None:
    call.location, call.location_matched = description, matched
    await audit.record(db, "call.location_recorded", actor_type="service", actor_id=actor,
                       hospital_id=call.hospital_id, entity_type="call", entity_id=call.id,
                       details={"matched_registered_address": matched})


MAX_ATTEMPTS = 3


async def _retry_at(db: AsyncSession, fu: FollowUp) -> datetime | None:
    """When to ring again after no answer: family alerts in 5 minutes, check-ins in 2 hours
    but only between 08:00 and 20:00. None once we have tried enough or the visit has come."""
    if fu.attempts >= MAX_ATTEMPTS:
        return None
    if fu.call_type == "family_alert":
        return _now() + timedelta(minutes=5)
    at = (_now() + timedelta(hours=2)).astimezone(LAGOS)
    if at.time() >= time(20):
        at = datetime.combine(at.date() + timedelta(days=1), time(9), LAGOS)
    elif at.time() < time(8):
        at = datetime.combine(at.date(), time(9), LAGOS)
    visit = await db.get(Appointment, fu.appointment_id) if fu.appointment_id else None
    if visit and visit.kind == "anc" and at.date() >= visit.scheduled_for:
        return None
    return at


async def complete_call(db: AsyncSession, call: Call, *, summary: str, transcript: list[dict], outcome: str,
                        actor: str) -> None:
    if call.status in ("completed", "no_answer", "failed"):
        return  # idempotent
    call.summary = summary or call.summary
    if transcript:
        call.transcript = json.dumps(transcript[:500])
    call.outcome = outcome
    call.status = outcome if outcome in FINAL_FOLLOW_UP else "completed"
    call.ended_at = _now()
    if call.follow_up_id:
        fu = await db.get(FollowUp, call.follow_up_id)
        if fu:
            fu.status = FINAL_FOLLOW_UP.get(outcome, "completed")
            retry_at = await _retry_at(db, fu) if fu.status == "no_answer" else None
            if retry_at:
                fu.status, fu.scheduled_at, fu.last_error = "scheduled", retry_at, "no answer, will try again"
    await audit.record(db, "call.completed", actor_type="service", actor_id=actor, hospital_id=call.hospital_id,
                       entity_type="call", entity_id=call.id, details={"outcome": call.status})


async def set_call_status(db: AsyncSession, call: Call, status: str, detail: str, *, actor: str) -> None:
    if status in ("no_answer", "failed"):
        await complete_call(db, call, summary="", transcript=[], outcome=status, actor=actor)
        return
    call.status = status
    if status == "in_progress":
        call.started_at = call.started_at or _now()


def patient_facing_summary(level: str | None, clinic: str) -> str:
    """Code-written, plain-language summary for the mother portal (never AI-generated)."""
    if level == "red":
        return (f"You reported danger signs on this call, so {clinic} was alerted. "
                "If you still have them, go to the clinic now or call 112.")
    if level == "amber":
        return "You reported something a nurse should check. A nurse will contact you. Go to the clinic if it gets worse."
    if level == "green":
        return "Thank you for your check-in. Keep attending your clinic visits."
    return "Call recorded."


def new_call_id() -> uuid.UUID:
    return uuid.uuid4()
