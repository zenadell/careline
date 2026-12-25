"""After a danger sign, CareLine gets help itself. It never sends anyone to another emergency number.

1. Her clinic is alerted at once, with what she said.
2. She can come by herself: she goes to her own clinic, or to the nearest CareLine hospital if she is somewhere else.
3. She cannot: her family is rung at once and asked to bring her.
4. The family cannot be reached, or cannot come: the staff are told to take charge, now.
   All that time the AI stays on the line with her, and a nurse is asked to come on that call (nurse_wanted.py).
5. The hospital she goes to is not her own: it gets what it needs to receive her, and nothing else of her file.

Nobody answers the question "can you come?" (the line broke, she fainted): her family is rung anyway, FAMILY_WAITS later or
when the call ends."""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import after_commit, at_hospital
from ..models import (
    Alert,
    AuditLog,
    Call,
    EmergencyContact,
    FollowUp,
    Hospital,
    Notification,
    Patient,
    Pregnancy,
    Session,
)
from ..rules.engine import SYMPTOM_CODES
from ..rules.pregnancy import gestational_weeks
from . import audit, nurse_wanted, places, sms

FAMILY_WAITS = timedelta(minutes=3)
PRESSES_AGAIN = timedelta(minutes=5)
FAMILY_AGAIN, FAMILY_TRIES = timedelta(minutes=2), 3
WHILE_SHE_WAITS, MORE_TRIES = timedelta(seconds=10), 8  # she is on the line and nobody has her: they are rung again at once
PAGE_IS_OPEN = timedelta(minutes=2)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def contact_of(db: AsyncSession, patient_id) -> EmergencyContact | None:
    return (await db.execute(select(EmergencyContact).where(EmergencyContact.patient_id == patient_id))).scalars().first() \
        if patient_id else None


async def _family_call(db: AsyncSession, alert: Alert) -> FollowUp | None:
    return (await db.execute(select(FollowUp).where(FollowUp.alert_id == alert.id, FollowUp.status == "scheduled")
                             .order_by(FollowUp.created_at.desc()))).scalars().first()


def _ring_soon(db: AsyncSession) -> None:
    """Not at the next tick of the scheduler: now."""
    if get_settings().scheduler_enabled:
        from . import scheduler

        after_commit(db, scheduler.run_once)


# --- when the rules engine says red ------------------------------------------------------------------------------------

async def prepare(db: AsyncSession, alert: Alert, call: Call) -> None:
    """A nurse is asked at once to come on the call. The family is not rung yet: first she is asked if somebody can bring her. If that
    never gets an answer, they are."""
    if call.call_type != "family_alert":
        nurse_wanted.start(db, alert, call)
    if call.call_type == "family_alert" or not await contact_of(db, call.patient_id):
        return
    alert.family = "waiting"
    db.add(FollowUp(hospital_id=call.hospital_id, patient_id=call.patient_id, call_type="family_alert", alert_id=alert.id,
                    scheduled_at=_now() + FAMILY_WAITS, reason=",".join(alert.explanation)[:300]))


# --- when she has answered -----------------------------------------------------------------------------------------------

async def where_to(db: AsyncSession, call: Call) -> places.Destination:
    home = await db.get(Hospital, call.hospital_id) if call.patient_id else None  # a caller nobody knows has no own clinic
    return await places.nearest(db, home, place=call.location or "", at_home=bool(call.location_matched), gps=call.gps)


async def arrange(db: AsyncSession, call: Call, can_go: bool | None, *, actor: str) -> dict:
    """What the voice agent may tell her. Everything in it has really happened."""
    alert = (await db.execute(select(Alert).where(Alert.call_id == call.id))).scalar_one_or_none()
    if alert and alert.taken_by_id:  # a nurse there has her, wherever that is
        to = places.Destination(await db.get(Hospital, alert.taken_by_id), own=alert.taken_by_id == alert.hospital_id)
    else:
        to = await where_to(db, call)
    out = {"hospital": {"name": to.hospital.name, "address": to.hospital.address, "phone": to.hospital.phone} if to.hospital else None,
           "own": to.own, "km": to.km, "family": "", "family_name": "", "family_state": "", "family_hears": False,
           "staff": False, "handed_over": False, "nurse": "", "nurse_name": "", "nurse_at": "", "also_asked": []}
    if alert is None or alert.severity != "red":
        return out
    was, alert.go_to_id = alert.go_to_id, to.hospital.id if to.hospital else None
    if can_go is not None and can_go != alert.can_go:
        alert.can_go = can_go
        await audit.record(db, "help.she_can_come" if can_go else "help.she_cannot_come", actor_type="service", actor_id=actor,
                           hospital_id=alert.hospital_id, entity_type="alert", entity_id=alert.id)
        fu = await _family_call(db, alert)
        if can_go and fu:
            fu.status, fu.last_error, alert.family = "cancelled", "she can come by herself", ""
        elif not can_go:
            nurse_wanted.start(db, alert, call)  # she may have said before that she could
            await _ring_family(db, alert, call, fu)
    contact = await contact_of(db, call.patient_id)
    if contact:
        out["family_name"] = f"{contact.name} ({contact.relationship})" if contact.relationship else contact.name
        out["family_state"], out["family_hears"] = await family_state(db, alert), await _hears_it_ring(db, contact)
        if out["family_state"] == "calling":
            out["family"] = out["family_name"]
    out["staff"] = alert.take_over_at is not None
    out["handed_over"] = await _tell_the_other_hospital(db, alert, call, was, actor=actor)
    return out | await nurse_wanted.nurse_now(db, alert, call)


async def family_calls(db: AsyncSession, alert: Alert) -> list[Call]:
    """Every time her family was rung for this case, the first one first."""
    return list((await db.execute(select(Call).join(FollowUp, FollowUp.id == Call.follow_up_id).where(FollowUp.alert_id == alert.id)
                                  .order_by(Call.created_at))).scalars())


async def family_state(db: AsyncSession, alert: Alert) -> str:
    """For her, who is waiting on the line: is the phone ringing, also for the second time, or are they being told right now?"""
    if alert.family not in ("calling", "not_reached"):
        return alert.family
    now = calls[-1].status if (calls := await family_calls(db, alert)) else ""
    return {"in_progress": "talking", "ringing": "calling"}.get(now, alert.family)


async def family_for_the_screens(db: AsyncSession, alert: Alert, contact: EmergencyContact | None) -> str:
    """The same, for people who read it. "silent": CareLine rings, and nothing can be heard there."""
    state = await family_state(db, alert)
    return "silent" if state in ("calling", "not_reached") and contact and not await _hears_it_ring(db, contact) else state


async def _hears_it_ring(db: AsyncSession, contact: EmergencyContact) -> bool:
    """Does anything ring where they are? Always on a real phone line. Without one only if their CareLine page is open, or may ring while it
    is closed. She must not be told to count on a phone that is silent."""
    from .telephony import on_her_screen

    if not on_her_screen(contact.phone):
        return True
    return (await db.execute(select(Session.id).where(
        Session.portal == "family", Session.mother_phone_index.in_([i for i in (contact.phone_index, contact.guest_index) if i]),
        Session.revoked_at.is_(None), Session.expires_at > _now(),
        or_(Session.push_to.is_not(None), Session.last_seen_at > _now() - PAGE_IS_OPEN)).limit(1))).first() is not None


async def _ring_family(db: AsyncSession, alert: Alert, call: Call, fu: FollowUp | None) -> None:
    contact = await contact_of(db, call.patient_id)
    if contact is None:
        return await staff_must_act(db, alert)
    if fu is None:
        fu = FollowUp(hospital_id=alert.hospital_id, patient_id=call.patient_id, call_type="family_alert", alert_id=alert.id,
                      scheduled_at=_now(), reason=",".join(alert.explanation)[:300])
        db.add(fu)
    fu.scheduled_at, alert.family = _now(), "calling"
    for older in await _other_cases(db, alert):
        await _stop_ringing(db, older)
        if older.family == "calling" or older.family == "waiting":
            older.family = "not_reached"
    db.add(Notification(hospital_id=alert.hospital_id, alert_id=alert.id, channel="call", recipient=contact.name, status="sent"))
    if not await _hears_it_ring(db, contact):  # the staff do not wait until that call has rung for a minute
        await audit.record(db, "help.family_hears_nothing", actor_type="system", hospital_id=alert.hospital_id, entity_type="alert", entity_id=alert.id)
        await staff_must_act(db, alert)
    _ring_soon(db)


async def _other_cases(db: AsyncSession, alert: Alert) -> list[Alert]:
    """She has called more than once today: it is one mother, so her family gets one call, about the newest."""
    return list((await db.execute(select(Alert).where(
        Alert.patient_id == alert.patient_id, Alert.id != alert.id, Alert.severity == "red", Alert.status != "resolved",
        Alert.family.in_(("waiting", "calling", "not_reached")), Alert.created_at < alert.created_at))).scalars())


async def _stop_ringing(db: AsyncSession, alert: Alert) -> None:
    if fu := await _family_call(db, alert):
        fu.status, fu.last_error = "cancelled", "they are called about a newer call of hers"
    for c in await family_calls(db, alert):
        if c.status == "ringing":  # nobody has picked it up. A call that is going on is not touched
            c.status, c.ended_at, c.outcome = "no_answer", _now(), "replaced"
            if fu := await db.get(FollowUp, c.follow_up_id):
                fu.status, fu.last_error = "cancelled", "they are called about a newer call of hers"


async def call_is_over(db: AsyncSession, call: Call, *, actor: str) -> None:
    """Her own call ended. Whoever did not get an answer to "can you come?" gets her family, and the other hospital the summary."""
    alert = (await db.execute(select(Alert).where(Alert.call_id == call.id))).scalar_one_or_none()
    if alert is None or alert.severity != "red" or alert.status == "resolved" or alert.taken_by_id:  # that nurse decides what is next
        return
    if alert.can_go is None and not alert.take_over_at and (alert.family == "waiting" or not alert.family):
        await _ring_family(db, alert, call, await _family_call(db, alert))
    await _tell_the_other_hospital(db, alert, call, alert.go_to_id, actor=actor)


async def nobody_spoke_to_her(db: AsyncSession, call: Call, *, actor: str) -> None:
    """She asked for help, and hung up before anybody picked up, or the call broke off. A nurse has to ring her."""
    if call.call_type != "emergency" or call.status not in ("no_answer", "failed") or not call.patient_id:
        return
    if (await db.execute(select(Alert.id).where(Alert.status != "resolved", or_(Alert.call_id == call.id, and_(
            Alert.patient_id == call.patient_id, Alert.source == "callback_request", Alert.call_id.is_not(None),
            Alert.created_at > _now() - PRESSES_AGAIN))).limit(1))).first():
        return  # she pressed twice: the nurses have her on their list already. An older request must never hide a new call for help.
    alert = Alert(hospital_id=call.hospital_id, patient_id=call.patient_id, call_id=call.id, source="callback_request", severity="amber",
                  explanation=["She called for help, but the call broke off. Ring her now." if call.started_at else
                               "She called for help and hung up before anybody picked up. Ring her now."])
    db.add(alert)
    await db.flush()
    db.add(Notification(hospital_id=call.hospital_id, alert_id=alert.id, channel="dashboard", recipient="facility_staff", status="sent"))
    await audit.record(db, "alert.missed_call", actor_type="service", actor_id=actor, hospital_id=call.hospital_id,
                       entity_type="alert", entity_id=alert.id)


# --- when her family has answered, or not -------------------------------------------------------------------------------

async def family_answered(db: AsyncSession, call: Call, fu: FollowUp | None, coming: bool | None, *, actor: str) -> None:
    """`coming`: None if nobody knows, because they did not pick up or the call broke off."""
    alert = await db.get(Alert, fu.alert_id, with_for_update=True) if fu and fu.alert_id else None
    if alert is None:
        return
    if coming is not False and alert.family == "coming":  # they said it during the call, and now it has ended, or broken off
        return
    hers = await db.get(Call, alert.call_id) if alert.call_id else None
    alert.family = "coming" if coming else "cannot" if coming is False else "not_reached"
    await audit.record(db, f"help.family_{alert.family}", actor_type="service", actor_id=actor, hospital_id=alert.hospital_id,
                       entity_type="alert", entity_id=alert.id)
    if coming:
        alert.take_over_at = None
        if again := await _family_call(db, alert):
            again.status = "cancelled"
        for older in await _other_cases(db, alert):  # whoever brings her has answered those too
            await _stop_ringing(db, older)
            older.family, older.take_over_at = "coming", None
    elif alert.status != "resolved":
        if not alert.taken_by_id:
            await staff_must_act(db, alert)
        she_waits = hers is not None and hers.status == "in_progress"
        if coming is None and fu.attempts < (MORE_TRIES if she_waits else FAMILY_TRIES):  # the staff know, and CareLine keeps trying
            fu.status, fu.scheduled_at = "scheduled", _now() + (WHILE_SHE_WAITS if she_waits else FAMILY_AGAIN)
            fu.last_error = "no answer, will try again"
    if hers:
        await _tell_the_other_hospital(db, alert, hers, alert.go_to_id, actor=actor)


async def staff_must_act(db: AsyncSession, alert: Alert) -> None:
    if alert.take_over_at:
        return
    alert.take_over_at = _now()
    if alert.call_id and not alert.parent_id:
        nurse_wanted.start(db, alert, await db.get(Call, alert.call_id))
    db.add(Notification(hospital_id=alert.hospital_id, alert_id=alert.id, channel="dashboard", recipient="staff must take charge",
                        status="sent"))
    hospital = await db.get(Hospital, alert.hospital_id)
    if hospital.sms_escalation and sms.can_send_alerts(hospital.phone):
        n = Notification(hospital_id=alert.hospital_id, alert_id=alert.id, channel="sms", recipient="staff must take charge", status="queued")
        db.add(n)
        await db.flush()
        patient = await db.get(Patient, alert.patient_id) if alert.patient_id else None
        who = f"Patient {patient.hospital_number}" if patient else "An unregistered caller"
        sms.alert_soon(db, n, hospital.phone, f"CareLine: {who} has a danger sign, cannot come, and nobody is bringing her. "
                                              "Please take charge now. Open Alerts in CareLine.")


async def staff_have_it(db: AsyncSession, alert: Alert, *, closed: bool, actor: str) -> None:
    """A nurse has taken the case or closed it, here or at the nearer hospital: CareLine does not ring the family again, and her
    own clinic knows who has her."""
    home, case_id = alert.hospital_id, alert.id
    if alert.parent_id:
        home, case_id = uuid.UUID(json.loads(alert.handover)["from"]["id"]), alert.parent_id
    async with at_hospital(db, home):
        case = await db.get(Alert, case_id)
        nobody_yet = case is not None and (case.take_over_at or alert.parent_id and case.can_go is False and case.family != "coming")
        if case is None or not (closed or nobody_yet):  # else somebody is on the way: nothing changes
            return
        if fu := await _family_call(db, case):
            fu.status, fu.last_error = "cancelled", "the nurses have taken charge"
        if alert.parent_id and nobody_yet:
            case.family, case.take_over_at, case.taken_by_id = "hospital", None, alert.hospital_id
            await audit.record(db, "help.nearest_hospital_took_charge", actor_type="user", actor_id=actor, hospital_id=home,
                               entity_type="alert", entity_id=case.id)


async def no_other_hospital(db: AsyncSession, case: Alert, *, but: uuid.UUID) -> None:
    """A nurse has her. Whoever else was asked can stop, and reads why."""
    for asked in case.also_asked:
        if (at := uuid.UUID(asked["id"])) != but:
            async with at_hospital(db, at):
                theirs = (await db.execute(select(Alert).where(Alert.parent_id == case.id, Alert.status == "open"))).scalars().first()
                if theirs:
                    theirs.status, theirs.resolved_at, theirs.resolution_action = "resolved", _now(), "referred_to_hospital"
                    theirs.resolution_note = "A nurse of another CareLine hospital is talking to her now."


async def ask_the_next_hospital(db: AsyncSession, alert: Alert, call: Call) -> Hospital | None:
    """Nobody at her clinic has reacted, and she cannot come by herself. None: there is no other one near her."""
    home = await db.get(Hospital, alert.hospital_id)
    asked = {alert.hospital_id, alert.go_to_id, *(uuid.UUID(a["id"]) for a in alert.also_asked)}
    to = await places.next_nearest(db, home, asked, place="" if call.location_matched else call.location or "", gps=call.gps)
    if to is None:
        return None
    alert.also_asked = [*alert.also_asked, {"id": str(to.id), "name": to.name}]
    await _hand_over(db, alert, call, to.id, actor="nurse_wanted",
                     why=f"Nobody at {home.name} has reacted yet, and she cannot come by herself. Please talk to her now.")
    await audit.record(db, "help.next_hospital_asked", actor_type="system", actor_id="nurse_wanted", hospital_id=alert.hospital_id,
                       entity_type="alert", entity_id=alert.id, details={"hospital": str(to.id), "name": to.name})
    return to


# --- what the clinic sees of all this -----------------------------------------------------------------------------------

async def what_was_done(db: AsyncSession, alert: Alert, call: Call | None) -> list[dict]:
    """Every step CareLine took, with its time, from what was written down when it happened. Nothing here is planned or guessed."""
    contact = await contact_of(db, alert.patient_id)
    who = contact.name if contact else "Her family"
    to = await db.get(Hospital, alert.go_to_id) if alert.go_to_id else None
    there = to.name if to else "the hospital"
    words = {"assessment.asking_first": "CareLine asked her more before anything was decided",
             "alert.referral_received": "CareLine sent her to you, the hospital nearest to her",
             "alert.escalated": "It got more serious: a danger sign",
             "help.she_can_come": "She said that she can come by herself", "help.she_cannot_come": "She said that she cannot come by herself",
             "help.family_coming": f"{who} said yes: they bring her to {there}", "help.family_cannot": f"{who} cannot bring her",
             "help.family_not_reached": f"{who} could not be reached",
             "help.family_hears_nothing": f"Nothing rings at {who}: their CareLine page is closed. Please ring them yourself",
             "help.nearest_hospital_took_charge": f"{there} has taken charge of her",
             "alert.handed_over": f"{there} got everything she said, because it is the nearest to her",
             "call.nurse_joins": "A nurse pressed the button to talk to her", "call.joined_by_nurse": "The nurse came on her call and took over from the AI",
             "help.next_hospital_asked": "Nobody here had reacted, so CareLine also asked {name}",
             "alert.acknowledged": "A nurse here took the case", "alert.resolved": "The case was closed"}
    ids = [str(alert.id)] + ([str(call.id)] if call else [])
    out = [{"at": a.at, "text": words[a.action].replace("{name}", str((a.details or {}).get("name", "another hospital"))), "call_id": None} for a in (await db.execute(
        select(AuditLog).where(AuditLog.entity_id.in_(ids), AuditLog.action.in_(words)))).scalars()]
    for n in (await db.execute(select(Notification).where(Notification.alert_id == alert.id))).scalars():
        if n.recipient == "staff must take charge":
            text = "Your staff were told to take charge now" + (" (SMS)" if n.channel == "sms" else "")
        elif n.channel == "sms":
            text = {"simulated": "SMS to the nurse on duty: not sent, no SMS service is connected", "failed": "The SMS to the nurse on duty failed"
                    }.get(n.status, "SMS sent to the nurse on duty")
        elif n.channel == "dashboard":
            text = "This alert came up on your screens"
        else:
            continue  # her family: every ring is listed below
        out.append({"at": n.created_at, "text": text, "call_id": None})
    for c in await family_calls(db, alert):
        out.append({"at": c.created_at, "text": f"CareLine rang {who}", "call_id": str(c.id)})
        if c.started_at:
            out.append({"at": c.started_at, "text": f"{who} picked up", "call_id": str(c.id)})
    return sorted(out, key=lambda e: e["at"])


# --- another hospital is nearer -------------------------------------------------------------------------------------------

async def _what_they_need(db: AsyncSession, alert: Alert, call: Call) -> str:
    pt = await db.get(Patient, call.patient_id) if call.patient_id else None
    contact = await contact_of(db, call.patient_id)
    pg = (await db.execute(select(Pregnancy).where(Pregnancy.patient_id == pt.id).order_by(Pregnancy.created_at.desc()))
          ).scalars().first() if pt else None
    from .clinical import what_she_said  # it uses this module too

    said = await what_she_said(db, call.id)
    home = await db.get(Hospital, alert.hospital_id)
    return json.dumps({
        "name": pt.full_name if pt else "Unregistered caller", "phone": pt.phone if pt else call.caller_phone or "",
        "age": (date.today() - pt.date_of_birth).days // 365 if pt and pt.date_of_birth else None,
        "weeks": gestational_weeks(pg.lmp, date.today()) if pg and pg.status == "active" else None,
        "delivered_on": pg.delivery_date.isoformat() if pg and pg.delivery_date else None,
        "language": pt.language if pt else call.language, "location": call.location or "", "summary": call.summary or "",
        "said": [{"sign": SYMPTOM_CODES.get(code, code), "words": s.words, "strong": s.strong, "still_there": s.still_there,
                  "since": s.since} for code, s in said.items() if s.present],
        "contact": {"name": contact.name, "relationship": contact.relationship, "phone": contact.phone} if contact else None,
        "from": {"id": str(home.id), "name": home.name, "phone": home.phone},
    })


async def _tell_the_other_hospital(db: AsyncSession, alert: Alert, call: Call, was, *, actor: str) -> bool:
    """True if another hospital than her own has her details now."""
    home, to = alert.hospital_id, alert.go_to_id
    if was and was not in (home, to):  # she turned out to be somewhere else
        async with at_hospital(db, was):
            old = (await db.execute(select(Alert).where(Alert.parent_id == alert.id, Alert.status != "resolved"))).scalars().first()
            if old:
                old.status, old.resolved_at, old.resolution_note = "resolved", _now(), "She is going to another hospital instead."
                old.resolution_action = "referred_to_hospital"
    if not to or to == home:
        return False
    await _hand_over(db, alert, call, to, actor=actor, again=was != to)
    if was != to:
        await audit.record(db, "alert.handed_over", actor_type="service", actor_id=actor, hospital_id=home,
                           entity_type="alert", entity_id=alert.id, details={"to_hospital": str(to)})
    return True


async def _hand_over(db: AsyncSession, alert: Alert, call: Call, to: uuid.UUID, *, actor: str, why: str = "", again: bool = False) -> None:
    """`again`: she is sent there now, and may have been sent there before. `why`: the first thing they read."""
    await db.flush()
    handover, state = await _what_they_need(db, alert, call), (alert.can_go, alert.family, alert.take_over_at)
    severity, explanation, parent = alert.severity, [why] * bool(why) + list(alert.explanation), alert.id
    async with at_hospital(db, to):
        theirs = (await db.execute(select(Alert).where(Alert.parent_id == parent).order_by(Alert.created_at.desc()))).scalars().first()
        if theirs is None:
            theirs = Alert(hospital_id=to, source="referral", parent_id=parent, severity=severity, explanation=explanation, go_to_id=to)
            db.add(theirs)
            await db.flush()
            db.add(Notification(hospital_id=to, alert_id=theirs.id, channel="dashboard", recipient="facility_staff", status="sent"))
            await audit.record(db, "alert.referral_received", actor_type="service", actor_id=actor, hospital_id=to,
                               entity_type="alert", entity_id=theirs.id)
            hospital = await db.get(Hospital, to)
            if hospital.sms_escalation and sms.can_send_alerts(hospital.phone):
                n = Notification(hospital_id=to, alert_id=theirs.id, channel="sms", recipient="on_duty_health_worker", status="queued")
                db.add(n)
                await db.flush()
                sms.alert_soon(db, n, hospital.phone, "CareLine RED ALERT. A woman with a danger sign is being sent to you, the "
                                                      "nearest hospital. Open Alerts in CareLine.")
        elif theirs.status == "resolved" and again:
            theirs.status = "open"
        theirs.handover, (theirs.can_go, theirs.family, theirs.take_over_at) = handover, state
