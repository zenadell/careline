"""The mother's own pages. She makes her account herself, or her clinic registered her, and signs in with her phone number and the
code that comes to it by SMS. Then she sees her pregnancy, appointments and calls, and asks for help."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..crypto import mask_phone
from ..db import TenantContext, apply_context, at_hospital, get_db
from ..models import (
    Alert,
    Appointment,
    Assessment,
    Call,
    EmergencyContact,
    FollowUp,
    Hospital,
    Notification,
    Patient,
    Pregnancy,
    Session,
    User,
)
from ..rules.pregnancy import gestational_weeks
from ..schemas import CallbackRequestIn, MotherOtpRequestIn, MotherProfileIn, OtpVerifyIn, PhonePositionIn, PregnancyIn, RingIn, SignUpIn
from ..security import Principal, clear_session_cookies, client_ip, limiter, mother
from ..services import audit, call_settings, enrol, invite, nurse_calls, push, scheduler, sign_in, webcall
from ..services import help as getting_help
from ..services.appointments import LAGOS, hhmm
from ..services.clinical import patient_facing_summary
from ..services.telephony import on_her_screen

router = APIRouter(prefix="/api/v1/mother", tags=["mother"])

EMERGENCY_GUIDANCE = [
    "Go to the hospital NOW if you have: bleeding, fits, fainting, severe headache with blurred vision, difficulty breathing, "
    "severe belly pain, fever, your water breaking, or your baby moving less or not at all.",
    "If you cannot go, tell CareLine. We call your family and your hospital for you.",
    "Keep your clinic card and your clinic's phone number with you.",
]


@router.post("/otp/request", status_code=202)
async def request_otp(body: MotherOtpRequestIn, request: Request, db: AsyncSession = Depends(get_db, scope="function")):
    return await sign_in.ask(db, request, "mother", body.phone, new=body.new)


@router.post("/otp/verify")
async def verify_otp(body: OtpVerifyIn, request: Request, response: Response, db: AsyncSession = Depends(get_db, scope="function")):
    return await sign_in.check(db, request, response, "mother", body.phone, body.code)


@router.get("/clinics")
async def clinics(db: AsyncSession = Depends(get_db, scope="function")):
    """Open to everybody, for the sign-up form: the names of the clinics that work with CareLine."""
    return await enrol.clinics(db)


@router.post("/signup", status_code=201)
async def sign_up(body: SignUpIn, request: Request, response: Response, db: AsyncSession = Depends(get_db, scope="function")):
    limiter.check(f"signup-ip:{client_ip(request)}", 10, 3600)
    await sign_in.open_session(db, request, response, "mother", await enrol.sign_up(db, request, body))
    return {"ok": True}


@router.post("/logout")
async def logout(response: Response, p: Principal = Depends(mother), db: AsyncSession = Depends(get_db, scope="function")):
    (await db.get(Session, p.session_id)).revoked_at = datetime.now(timezone.utc)
    clear_session_cookies(response, portal="mother")
    return {"ok": True}


@router.get("/ring")
async def ring_key(p: Principal = Depends(mother)):
    """The key a browser needs before it lets us ring it while the page is closed."""
    return {"key": push.public_key()}


@router.put("/ring")
async def ring_this_phone(body: RingIn, p: Principal = Depends(mother), db: AsyncSession = Depends(get_db, scope="function")):
    limiter.check(f"ring:{p.session_id}", 60, 3600)
    await push.remember(db, p.session_id, body)
    return {"ok": True}


@router.delete("/ring")
async def do_not_ring(p: Principal = Depends(mother), db: AsyncSession = Depends(get_db, scope="function")):
    await push.forget(db, p.session_id)
    return {"ok": True}


# --- her call, answered in the app --------------------------------------------------------

@router.get("/call")
async def ringing_call(p: Principal = Depends(mother), db: AsyncSession = Depends(get_db, scope="function")):
    """Family alerts ring someone else's phone, so they never show here. `nurse`: she rings herself, it is not the AI."""
    if call := await nurse_calls.ringing_her(db):
        async with at_hospital(db, call.hospital_id):
            return {"ringing": True, "nurse": (await db.get(User, call.nurse_id)).full_name}
    return {"ringing": await webcall.may_ring_now(db, await webcall.ringing(db, "checkin")), "nurse": None}


async def _nurse_ringing(db: AsyncSession) -> Call | None:
    """Locked: the nurse may hang up in the same moment."""
    if (call := await nurse_calls.ringing_her(db)) is None:
        return None
    await apply_context(db, TenantContext(hospital_id=call.hospital_id, scope="service"))
    call = await db.get(Call, call.id, with_for_update=True, populate_existing=True)
    if call.status != "ringing":
        raise HTTPException(409, "This call is no longer ringing")
    return call


@router.post("/call/answer")
async def answer_call(p: Principal = Depends(mother), db: AsyncSession = Depends(get_db, scope="function")):
    if call := await _nurse_ringing(db):
        nurse_calls.picked_up(call)
        return webcall.talk_pass(str(call.id), webcall.HER)
    return await webcall.answer(db, "checkin")


@router.post("/call/decline")
async def decline_call(p: Principal = Depends(mother), db: AsyncSession = Depends(get_db, scope="function")):
    """CareLine tries again later. A nurse sees at once that she cannot talk now."""
    if call := await _nurse_ringing(db):
        await nurse_calls.over(db, call, actor=p.actor_id)
        return {"ok": True}
    await webcall.decline(db, "checkin", p.actor_id)
    return {"ok": True}


# --- she needs help now -------------------------------------------------------------------

@router.post("/call/help")
async def call_for_help(p: Principal = Depends(mother), db: AsyncSession = Depends(get_db, scope="function")):
    """"I need help now" and "Call my clinic", from her own app: no number to dial. Her clinic or the AI picks up, as the clinic has chosen.
    However often she taps, it is one call."""
    limiter.check(f"help-taps:{p.mother_index}", 60, 60)
    pt = await _active_record(db)
    await apply_context(db, TenantContext(hospital_id=pt.hospital_id, scope="service"))
    await scheduler.one_at_a_time(db, pt.id)

    async def ai_pass(call: Call) -> dict:
        return webcall.join_pass((await call_settings.load(db)).agent_place, str(call.id),
                                 {"call_id": str(call.id), "call_type": "emergency", "web": True})
    if call := await nurse_calls.she_is_calling(db, pt.id):
        return nurse_calls.her_pass(call) if call.rings_clinic_until else await ai_pass(call)
    limiter.check(f"help:{p.mother_index}", 12, 600)
    call = Call(hospital_id=pt.hospital_id, patient_id=pt.id, direction="inbound", call_type="emergency", status="ringing",
                provider="simulated", caller_phone=pt.phone, language=pt.language)
    db.add(call)
    await db.flush()
    await audit.record(db, "call.inbound", actor_type="mother", actor_id=p.session_id, hospital_id=pt.hospital_id,
                       entity_type="call", entity_id=call.id, details={"from": "app"})
    if await nurse_calls.rings_at_clinic(await db.get(Hospital, pt.hospital_id)):
        return await nurse_calls.ring_clinic(db, call)
    return await ai_pass(call)


@router.post("/call/where")
async def phone_position(body: PhonePositionIn, p: Principal = Depends(mother), db: AsyncSession = Depends(get_db, scope="function")):
    """Where her phone is, for the call she is on, so that the nearest hospital can be found. Only if she allowed it."""
    call = (await db.execute(select(Call).where(
        Call.status.in_(("ringing", "in_progress")), Call.call_type != "family_alert",
        Call.created_at > datetime.now(timezone.utc) - timedelta(hours=1)).order_by(Call.created_at.desc()).limit(1))).scalar_one_or_none()
    if call is None:
        raise HTTPException(409, "You are not on a call")
    await apply_context(db, TenantContext(hospital_id=call.hospital_id, scope="service"))
    call.gps = json.dumps(body.model_dump())
    await db.flush()
    return {"ok": True}


@router.get("/help")
async def help_on_the_way(p: Principal = Depends(mother), db: AsyncSession = Depends(get_db, scope="function")):
    """What CareLine is doing for her after a danger sign, until her clinic has closed the case."""
    pt = next(iter(await _her_records(db)), None)
    if pt is None:
        return {"active": False}
    await apply_context(db, TenantContext(hospital_id=pt.hospital_id, scope="service"))
    a = (await db.execute(select(Alert).where(
        Alert.patient_id == pt.id, Alert.severity == "red", Alert.status != "resolved", Alert.source == "call",
        Alert.created_at > datetime.now(timezone.utc) - timedelta(hours=12)).order_by(Alert.created_at.desc()).limit(1))).scalar_one_or_none()
    if a is None:
        return {"active": False}
    to = await db.get(Hospital, a.go_to_id) if a.go_to_id else await db.get(Hospital, pt.hospital_id)
    contact = await getting_help.contact_of(db, pt.id)
    return {"active": True, "since": a.created_at, "can_go": a.can_go, "family": await getting_help.family_for_the_screens(db, a, contact),
            "also_asked": [x["name"] for x in a.also_asked], "nurse_seen": a.status == "acknowledged" or a.family == "hospital",
            "family_name": contact.name.split()[0] if contact else None, "staff_called": a.take_over_at is not None,
            "hospital": {"name": to.name, "address": to.address, "phone": to.phone}}


CALLBACK_MINUTES = 30
COULD_NOT_CALL = "She pressed the call button, but her phone could not start the call (its microphone may be blocked). Ring her now."


async def _her_records(db: AsyncSession) -> list[Patient]:
    """RLS returns only records registered to her own phone. Newest active record first."""
    return list((await db.execute(select(Patient).order_by((Patient.status == "active").desc(),
                                                           Patient.created_at.desc(), Patient.id))).scalars())


async def _active_record(db: AsyncSession) -> Patient:
    pt = next((x for x in await _her_records(db) if x.status == "active"), None)
    if pt is None:
        raise HTTPException(409, "You are not registered as an active patient. Please call your clinic.")
    return pt


@router.get("/me")
async def me(p: Principal = Depends(mother), db: AsyncSession = Depends(get_db, scope="function")):
    today = datetime.now(LAGOS).date()
    patients = await _her_records(db)
    out = []
    for pt in patients:
        h = await db.get(Hospital, pt.hospital_id)
        pgs = (await db.execute(select(Pregnancy).where(Pregnancy.patient_id == pt.id)
                                .order_by(Pregnancy.created_at.desc()))).scalars().all()
        appts = (await db.execute(select(Appointment).where(Appointment.patient_id == pt.id,
                                                            Appointment.scheduled_for >= today,
                                                            Appointment.status == "scheduled")
                                  .order_by(Appointment.scheduled_for))).scalars().all()
        calls = (await db.execute(select(Call).where(Call.patient_id == pt.id).order_by(Call.created_at.desc())
                                  .limit(20))).scalars().all()
        ec = (await db.execute(select(EmergencyContact).where(EmergencyContact.patient_id == pt.id))).scalars().first()
        next_call = (await db.execute(select(func.min(FollowUp.scheduled_at)).where(
            FollowUp.patient_id == pt.id, FollowUp.call_type == "checkin", FollowUp.status == "scheduled",
            FollowUp.scheduled_at >= func.now()))).scalar_one()
        call_rows = []
        for c in calls:
            if c.call_type == "family_alert":
                continue
            last = (await db.execute(select(Assessment.level).where(Assessment.call_id == c.id)
                                     .order_by(Assessment.created_at.desc()).limit(1))).scalar_one_or_none()
            call_rows.append({"date": c.created_at, "type": c.call_type, "status": c.status, "by_nurse": c.nurse_id is not None,
                              "summary": f"You spoke with a nurse from {h.name}." if c.nurse_id and c.started_at else
                              patient_facing_summary(last, h.name) if c.status == "completed" else
                              "Missed call. The clinic may try again." if c.status in ("no_answer", "failed") else
                              "Call in progress."})
        out.append({
            "first_name": pt.full_name.split()[0],
            "facility": {"name": h.name, "address": h.address, "phone": h.phone},
            "contact": {"first_name": ec.name.split()[0], "joined": ec.joined_at is not None} if ec else None,
            "next_call_at": next_call,
            "rings_here": on_her_screen(pt.phone),  # on her CareLine page, not as an ordinary phone call
            "pregnancies": [{"edd": g.edd, "days": (today - g.lmp).days if g.status == "active" else None, "status": g.status, "delivery_date": g.delivery_date,
                             "weeks": gestational_weeks(g.lmp, today) if g.status == "active" else None,
                             "trimester": (1 if gestational_weeks(g.lmp, today) < 13 else 2
                                           if gestational_weeks(g.lmp, today) < 28 else 3) if g.status == "active" else None}
                            for g in pgs],
            "upcoming_appointments": [{"date": a.scheduled_for, "time": hhmm(a.scheduled_time), "kind": a.kind, "contact_number": a.contact_number}
                                      for a in appts],
            "calls": call_rows,
        })
    return {"records": out, "emergency_guidance": EMERGENCY_GUIDANCE,
            "careline_phone": get_settings().phone_number or None}


@router.post("/pregnancy", status_code=201)
async def my_pregnancy(body: PregnancyIn, request: Request, p: Principal = Depends(mother),
                       db: AsyncSession = Depends(get_db, scope="function")):
    """Asked once, after she made her own account. A wrong date is put right by her clinic."""
    pt = await _active_record(db)
    await apply_context(db, TenantContext(hospital_id=pt.hospital_id, scope="service"))
    await db.execute(select(Patient.id).where(Patient.id == pt.id).with_for_update())  # two taps, one pregnancy
    pg = await enrol.tell(db, pt, body)
    await audit.record(db, "pregnancy.recorded", actor_type="mother", actor_id=p.session_id, hospital_id=pt.hospital_id,
                       entity_type="patient", entity_id=pt.id, ip=client_ip(request), details={"kind": body.kind})
    return {"edd": pg.edd, "status": pg.status}


@router.post("/family/invite", status_code=201)
async def invite_family(request: Request, p: Principal = Depends(mother), db: AsyncSession = Depends(get_db, scope="function")):
    """The secret of a link that signs in the person CareLine rings for her. She sends it from her own phone (services/invite.py)."""
    return await invite.make(db, request, await _active_record(db), p.session_id)


@router.post("/callback-request", status_code=201)
async def callback_request(request: Request, body: CallbackRequestIn | None = None, p: Principal = Depends(mother),
                           db: AsyncSession = Depends(get_db, scope="function")):
    """Raises an amber alert, so the request sits in the same queue staff already watch."""
    reason, could_not_call = (body.reason, body.could_not_call) if body else ("", False)
    limiter.check(f"callback:{could_not_call}:{p.mother_index}", 30 if could_not_call else 5, 3600)
    pt = await _active_record(db)
    # Her row (found through RLS) decides the facility; the request is then written inside it.
    await apply_context(db, TenantContext(hospital_id=pt.hospital_id, scope="service"))
    await db.execute(select(Patient.id).where(Patient.id == pt.id).with_for_update())  # two taps, one request
    alert = (await db.execute(select(Alert).where(Alert.patient_id == pt.id, Alert.source == "callback_request",
                                                  Alert.status != "resolved"))).scalars().first()
    if alert is None:
        alert = Alert(hospital_id=pt.hospital_id, patient_id=pt.id, source="callback_request", severity="amber",
                      explanation=[COULD_NOT_CALL if could_not_call else
                                   "Nurse callback requested: the patient asked for a call back from her phone portal."],
                      request_reason=reason or None)
        db.add(alert)
        await db.flush()
        db.add(Notification(hospital_id=pt.hospital_id, alert_id=alert.id, channel="dashboard",
                            recipient="facility_staff", status="sent"))
        await audit.record(db, "alert.callback_requested", actor_type="mother", actor_id=p.session_id,
                           hospital_id=pt.hospital_id, entity_type="alert", entity_id=alert.id, ip=client_ip(request))
    else:
        if reason:
            alert.request_reason = "\n".join(x for x in (alert.request_reason, reason) if x)[-2000:]
        if could_not_call:  # more urgent than what she asked before, also if a nurse has seen that already
            alert.explanation, alert.status = [COULD_NOT_CALL, *(x for x in alert.explanation if x != COULD_NOT_CALL)], "open"
    return {"ok": True, "expected_within_minutes": CALLBACK_MINUTES,
            "message": "If you have a danger sign, do not wait for this call. Press \"I need help now\": your clinic or CareLine picks up."}


@router.get("/profile")
async def profile(p: Principal = Depends(mother), db: AsyncSession = Depends(get_db, scope="function")):
    pt = next(iter(await _her_records(db)), None)
    if pt is None:
        raise HTTPException(404, "No record found for this phone number")
    ec = (await db.execute(select(EmergencyContact).where(EmergencyContact.patient_id == pt.id))).scalars().first()
    h = await db.get(Hospital, pt.hospital_id)
    return {"full_name": pt.full_name, "phone": mask_phone(pt.phone), "language": pt.language,
            "address": pt.address, "landmark": pt.landmark, "languages": h.languages, "can_change": ["language"],
            "emergency_contact": {"name": ec.name, "relationship": ec.relationship, "phone": mask_phone(ec.phone)}
            if ec else None}


@router.patch("/profile")
async def update_profile(body: MotherProfileIn, request: Request, p: Principal = Depends(mother),
                         db: AsyncSession = Depends(get_db, scope="function")):
    records = await _her_records(db)
    changed = 0
    for pt in records:
        h = await db.get(Hospital, pt.hospital_id)
        if body.language not in h.languages:
            continue
        await apply_context(db, TenantContext(hospital_id=pt.hospital_id, scope="service"))
        await db.execute(update(Patient).where(Patient.id == pt.id).values(language=body.language))
        await audit.record(db, "patient.updated", actor_type="mother", actor_id=p.session_id,
                           hospital_id=pt.hospital_id, entity_type="patient", entity_id=pt.id,
                           ip=client_ip(request), details={"fields": ["language"]})
        changed += 1
    if not changed:
        raise HTTPException(422, "Your clinic does not offer CareLine calls in that language yet")
    return {"ok": True, "language": body.language, "pending_review": False}
