"""The central workflow: structured symptoms -> rules engine -> assessment ->
alert -> notifications. Shared by the voice service API and the dev simulator."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import (
    Alert,
    Appointment,
    Assessment,
    Call,
    FollowUp,
    Hospital,
    Notification,
    Patient,
    SymptomObservation,
)
from ..rules.engine import SYMPTOM_CODES, Observation, evaluate
from ..schemas import SymptomIn
from . import audit, call_settings, sms
from . import help as getting_help
from .appointments import LAGOS

_LEVEL = {"green": 0, "amber": 1, "red": 2}
FINAL_FOLLOW_UP = {"completed": "completed", "no_answer": "no_answer", "failed": "failed"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


# So long she is asked more about a danger sign that can wait for it. Then it is decided with what is known, also if the line broke.
DECIDE_WITHIN = timedelta(minutes=3)


@dataclass
class Said:
    present: bool
    confidence: float
    words: str
    strong: bool | None
    still_there: bool | None
    since: str


def in_plain_words(said: dict[str, Said]) -> list[str]:
    """"strong headache (strong, since yesterday)": for her family, so without the name of any disease."""
    out = []
    for code, s in said.items():
        if s.present and code not in ("other", "missed_medicine"):
            since = (s.since or "").strip()
            since = since[0].lower() + since[1:] if since else ""
            if since and not since.startswith(("since", "for")):
                since = f"since {since}"
            out.append(SYMPTOM_CODES[code].lower() + (f" ({since})" if since else ""))
    return out


async def what_she_said(db: AsyncSession, call_id: uuid.UUID) -> dict[str, Said]:
    """The last word on each symptom. How strong it is and since when may have been said earlier."""
    rows = (await db.execute(select(SymptomObservation).where(SymptomObservation.call_id == call_id)
                             .order_by(SymptomObservation.created_at, SymptomObservation.id))).scalars()
    last: dict[str, Said] = {}
    for r in rows:
        now, before = Said(r.present, r.confidence, r.patient_words or "", r.strong, r.still_there, r.since or ""), last.get(r.code)
        if before and before.present and r.present:
            now.strong = before.strong if now.strong is None else now.strong
            now.still_there = before.still_there if now.still_there is None else now.still_there
            now.since, now.words = now.since or before.since, now.words or before.words
        last[r.code] = now
    return last


async def ingest_symptoms(db: AsyncSession, call: Call, symptoms: list[SymptomIn], *, actor: str, asking: bool = False) -> dict:
    """`asking`: she is on the line and can be asked more before a danger sign is decided. Then nobody is alerted yet."""
    if call.status in ("queued", "ringing"):
        call.status, call.started_at = "in_progress", call.started_at or _now()
    for s in symptoms:
        db.add(SymptomObservation(hospital_id=call.hospital_id, call_id=call.id, code=s.code, present=s.present,
                                  confidence=s.confidence, patient_words=s.patient_words or None, strong=s.strong,
                                  still_there=s.still_there, since=s.since or None))
        await db.flush()  # one by one: the order counts

    alert = (await db.execute(select(Alert).where(Alert.call_id == call.id))).scalar_one_or_none()
    asking = asking and not (call.decide_by and call.decide_by <= _now()) and not (alert and alert.severity == "red")
    said = await what_she_said(db, call.id)
    ev = evaluate([Observation(code, s.present, s.confidence, s.strong, s.still_there) for code, s in said.items()],
                  emergency_line=call.call_type == "emergency", asking=asking)
    if ev.ask_first:
        if call.decide_by is None:
            await audit.record(db, "assessment.asking_first", actor_type="service", actor_id=actor, hospital_id=call.hospital_id,
                               entity_type="call", entity_id=call.id, details={"rules": ev.matched_rules})
        call.decide_by = call.decide_by or _now() + DECIDE_WITHIN
        return {"level": "amber", "matched_rules": ev.matched_rules, "clarify": [], "ask_first": ev.ask_first, "alerts_sent": [],
                "advice": "", "why": "", "explanation": ev.explanation}
    call.decide_by = None

    assessment = Assessment(hospital_id=call.hospital_id, call_id=call.id, patient_id=call.patient_id,
                            level=ev.level, rules_version=ev.rules_version, matched_rules=ev.matched_rules,
                            explanation=ev.explanation, clarify=ev.clarify)
    db.add(assessment)
    await db.flush()
    await audit.record(db, "assessment.created", actor_type="service", actor_id=actor, hospital_id=call.hospital_id,
                       entity_type="call", entity_id=call.id,
                       details={"level": ev.level, "rules": ev.matched_rules, "rules_version": ev.rules_version})

    alerts_sent: list[str] = []
    if ev.level in ("amber", "red") and call.call_type != "family_alert":  # there is one already: that is why her family was rung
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
            "alerts_sent": sorted(set(alerts_sent)), "advice": ev.advice if level == "amber" else "", "why": ev.why,
            "ask_first": [], "explanation": ev.explanation}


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

    def add(channel: str, recipient: str, status: str) -> Notification | None:
        if (channel, recipient) in existing:
            return None
        existing.add((channel, recipient))
        n = Notification(hospital_id=alert.hospital_id, alert_id=alert.id, channel=channel, recipient=recipient, status=status)
        db.add(n)
        return n

    add("dashboard", "facility_staff", "sent")
    if newly_red:
        # The facility can turn the SMS off; the dashboard alert and the family call never stop.
        hospital = await db.get(Hospital, alert.hospital_id)
        if hospital.sms_escalation:
            real = sms.can_send_alerts(hospital.phone)
            n = add("sms", "on_duty_health_worker", "queued" if real else "simulated")
            if n and real:
                await db.flush()
                patient = await db.get(Patient, call.patient_id) if call.patient_id else None
                # Anyone may see the clinic's phone, so the SMS says who only by her hospital number.
                who = f"Patient {patient.hospital_number}" if patient else "An unregistered caller"
                sms.alert_soon(db, n, hospital.phone, f"CareLine RED ALERT. {who} has a danger sign and needs help now. "
                                                      "Open Alerts in CareLine.")
            sent.append("health_worker_sms")
        await getting_help.prepare(db, alert, call)
    await db.flush()
    return sent


async def record_location(db: AsyncSession, call: Call, description: str, matched: bool | None, *, actor: str) -> dict:
    """Returns where she should go from there."""
    call.location, call.location_matched = description, matched
    await audit.record(db, "call.location_recorded", actor_type="service", actor_id=actor,
                       hospital_id=call.hospital_id, entity_type="call", entity_id=call.id,
                       details={"matched_registered_address": matched})
    return await getting_help.arrange(db, call, None, actor=actor)


CALL_BACK = "She asked to be called back"


def _by_day(at: datetime) -> datetime:
    """Nobody is rung between 20:00 and 08:00, unless she named the time herself."""
    at = at.astimezone(LAGOS)
    if at.time() >= time(20):
        return datetime.combine(at.date() + timedelta(days=1), time(9), LAGOS)
    return datetime.combine(at.date(), time(9), LAGOS) if at.time() < time(8) else at


async def _retry_at(db: AsyncSession, fu: FollowUp) -> datetime | None:
    """When to ring her again after no answer: after the time in the call settings but only between 08:00 and 20:00. None once
    we have tried enough or the visit has come. Her family is rung by help.py."""
    if fu.call_type == "family_alert":
        return None
    s = await call_settings.load(db)
    if fu.attempts >= s.tries:
        return None
    at = _by_day(_now() + timedelta(minutes=s.retry_minutes))
    visit = await db.get(Appointment, fu.appointment_id) if fu.appointment_id else None
    if visit and visit.kind == "anc" and at.date() >= visit.scheduled_for:
        return None
    return at


async def complete_call(db: AsyncSession, call: Call, *, summary: str, transcript: list[dict], outcome: str,
                        actor: str, call_back_minutes: int | None = None, try_again: bool = True,
                        family_coming: bool | None = None) -> None:
    if call.status in ("completed", "no_answer", "failed"):
        return  # idempotent
    call.summary = summary or call.summary
    if transcript:
        call.transcript = json.dumps(transcript[:500])
    call.outcome = outcome
    call.status = outcome if outcome in FINAL_FOLLOW_UP else "completed"
    call.ended_at = _now()
    if call.decide_by:  # she hung up while she was being asked more about a danger sign
        await ingest_symptoms(db, call, [], actor=actor)
    back_at = None
    if call_back_minutes is not None and call.patient_id and call.call_type == "checkin":
        back_at = _now() + timedelta(minutes=call_back_minutes or 120)
        if not 0 < call_back_minutes <= 180:  # "later", "tomorrow": not a time she named to the minute
            back_at = _by_day(back_at)
    fu = await db.get(FollowUp, call.follow_up_id) if call.follow_up_id else None
    if fu:
        fu.status = FINAL_FOLLOW_UP.get(outcome, "completed")
        retry_at = await _retry_at(db, fu) if fu.status == "no_answer" and try_again else None
        if retry_at:
            fu.status, fu.scheduled_at, fu.last_error = "scheduled", back_at or retry_at, "no answer, will try again"
            back_at = None  # her husband said when she is back: one more call, not two
    if call.call_type == "checkin" and call.status == "completed":
        await _no_need_to_ring_again(db, call, anyway=back_at is not None)
    if back_at:
        db.add(FollowUp(hospital_id=call.hospital_id, patient_id=call.patient_id, call_type="checkin", scheduled_at=back_at,
                        reason=CALL_BACK))
    if call.call_type == "family_alert":
        await getting_help.family_answered(db, call, fu, family_coming, actor=actor)
    else:
        await getting_help.call_is_over(db, call, actor=actor)
        await getting_help.nobody_spoke_to_her(db, call, actor=actor)
    await _her_phone_rang(db, call)
    await audit.record(db, "call.completed", actor_type="service", actor_id=actor, hospital_id=call.hospital_id,
                       entity_type="call", entity_id=call.id, details={"outcome": call.status})


async def ai_has_left(db: AsyncSession, call: Call, *, summary: str, transcript: list[dict], outcome: str, actor: str) -> None:
    """A nurse has come on the call, so it goes on without the AI. What was said until then is kept."""
    if transcript and not call.transcript:
        call.transcript = json.dumps(transcript[:500])
    if outcome != "failed" and summary and not call.summary:
        call.summary = summary
    if call.decide_by:
        await ingest_symptoms(db, call, [], actor=actor)


async def _no_need_to_ring_again(db: AsyncSession, call: Call, *, anyway: bool) -> None:
    """She has had her check-in now, or said when to ring instead. A call back she asked for before it, or another try of a call she
    missed, would ask it all again."""
    if anyway or (await db.execute(select(SymptomObservation.id).where(SymptomObservation.call_id == call.id).limit(1))).first():
        await db.execute(update(FollowUp).where(
            FollowUp.patient_id == call.patient_id, FollowUp.call_type == "checkin", FollowUp.status == "scheduled",
            or_(FollowUp.reason == CALL_BACK, FollowUp.attempts > 0))
            .values(status="cancelled", last_error="she has had her check-in"))


async def _her_phone_rang(db: AsyncSession, call: Call) -> None:
    """She picked up a real call and answered as herself: the number is hers. A call in the app proves nothing about it."""
    if call.provider != "simulated" and call.call_type == "checkin" and call.outcome == "completed" and call.patient_id:
        (await db.get(Patient, call.patient_id)).phone_checked_at = _now()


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
        return (f"You reported danger signs on this call, so {clinic} was alerted. If you still have them, go to the hospital now. "
                "If you cannot go, tell CareLine: we call your family and your hospital for you.")
    if level == "amber":
        return "You reported something a nurse should check. A nurse will contact you. Go to the clinic if it gets worse."
    if level == "green":
        return "Thank you for your check-in. Keep attending your clinic visits."
    return "Call recorded."


def new_call_id() -> uuid.UUID:
    return uuid.uuid4()
