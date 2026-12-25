"""API used by the voice agent (service token). Each call id resolves to exactly
one hospital, and every query then runs inside that hospital's tenant context."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import ROOT, get_settings
from ..crypto import phone_index
from ..db import TenantContext, apply_context, get_db
from ..models import Alert, Appointment, Call, EmergencyContact, FollowUp, Hospital, Patient, Pregnancy, SymptomObservation
from ..schemas import (
    VoiceCompleteIn,
    VoiceFamilyIn,
    VoiceHelpIn,
    VoiceInboundIn,
    VoiceLocationIn,
    VoiceLogIn,
    VoiceStatusIn,
    VoiceSymptomsIn,
)
from ..security import voice_service
from ..services import audit, call_settings, clinical
from ..services import help as getting_help
from ..services.appointments import LAGOS

router = APIRouter(prefix="/api/voice", tags=["voice"], dependencies=[Depends(voice_service)])
ACTOR = "voice-agent"


async def _call(db: AsyncSession, call_id: uuid.UUID) -> Call:
    hospital_id = (await db.execute(text("SELECT call_hospital(:c)"), {"c": call_id})).scalar_one_or_none()
    if hospital_id is None:
        raise HTTPException(404, "Unknown call")
    await apply_context(db, TenantContext(hospital_id=hospital_id, scope="service"))
    return await db.get(Call, call_id, with_for_update=True)


async def _patient_context(db: AsyncSession, pt: Patient) -> dict:
    """The patient as the voice agent's prompts need it (voice-agent schema.Patient)."""
    today = datetime.now(LAGOS).date()
    hospital = await db.get(Hospital, pt.hospital_id)
    pg = (await db.execute(select(Pregnancy).where(Pregnancy.patient_id == pt.id)
                           .order_by(Pregnancy.created_at.desc()))).scalars().first()
    nxt = (await db.execute(select(Appointment.scheduled_for).where(
        Appointment.patient_id == pt.id, Appointment.status == "scheduled", Appointment.scheduled_for >= today)
        .order_by(Appointment.scheduled_for).limit(1))).scalar_one_or_none()
    ec = (await db.execute(select(EmergencyContact).where(EmergencyContact.patient_id == pt.id))).scalars().first()
    return {
        "id": str(pt.id), "name": pt.full_name, "phone": pt.phone, "language": pt.language,
        "programme": "postnatal" if pg and pg.status == "delivered" else "antenatal",
        "address": pt.address or "", "landmark": pt.landmark or "",
        "last_period": pg.lmp.isoformat() if pg else None, "due_date": pg.edd.isoformat() if pg else None,
        "delivery_date": pg.delivery_date.isoformat() if pg and pg.delivery_date else None,
        "next_visit": nxt.isoformat() if nxt else None,
        "birthday": bool(pt.date_of_birth) and (pt.date_of_birth.month, pt.date_of_birth.day) == (today.month, today.day),
        "clinic": {"name": hospital.name, "address": hospital.address, "phone": hospital.phone},
        "emergency_contact": {"name": ec.name, "phone": ec.phone, "relationship": ec.relationship,
                              "language": ec.language} if ec else None,
    }


async def _told_earlier(db: AsyncSession, call: Call, booked: FollowUp) -> list[dict]:
    """What she said on the call she had to leave, if that was only a short while ago: she is not asked all of it again. Never from any
    other call: on 24 December, 18:42, the danger signs of a later one came along, and the nurses got the same red alert twice."""
    last = (await db.execute(select(Call.id).where(
        Call.patient_id == call.patient_id, Call.call_type == "checkin", Call.id != call.id,
        Call.ended_at >= datetime.now(timezone.utc) - timedelta(hours=3), Call.ended_at <= booked.created_at + timedelta(minutes=1))
        .order_by(Call.ended_at.desc()).limit(1))).scalar_one_or_none()
    rows = (await db.execute(select(SymptomObservation).where(SymptomObservation.call_id == last)
                             .order_by(SymptomObservation.created_at))).scalars() if last else []
    return list({(o.code, o.patient_words if o.code == "other" else ""): {
        "code": o.code, "present": o.present, "confidence": o.confidence, "patient_words": o.patient_words or ""}
        for o in rows}.values())


async def _signs(db: AsyncSession, call: Call) -> list[str]:
    """What she complained of, in plain words and without the name of any disease: her family may hear it."""
    said = await clinical.what_she_said(db, call.id)
    return clinical.in_plain_words(said)


@router.get("/calls/{call_id}/context")
async def call_context(call_id: uuid.UUID, db: AsyncSession = Depends(get_db, scope="function")):
    """Everything the agent needs to run the call. Dial target is decided here, not by the agent."""
    call = await _call(db, call_id)
    if call.status in ("completed", "no_answer", "failed"):
        raise HTTPException(409, "Call already finished")
    patient = await db.get(Patient, call.patient_id) if call.patient_id else None
    ctx = await _patient_context(db, patient) if patient else None
    dial_to = None
    if call.direction == "outbound" and ctx:
        dial_to = ctx["emergency_contact"]["phone"] if call.call_type == "family_alert" and ctx["emergency_contact"] \
            else ctx["phone"]
    hospital = await db.get(Hospital, call.hospital_id)
    s = await call_settings.load(db)
    fu = await db.get(FollowUp, call.follow_up_id) if call.follow_up_id else None
    called_back = fu is not None and fu.reason == clinical.CALL_BACK
    reason = fu.reason if fu and (called_back or call.call_type == "family_alert") else ""
    alert = await db.get(Alert, fu.alert_id) if fu and fu.alert_id else None
    hers = await db.get(Call, alert.call_id) if alert and alert.call_id else None
    to = await db.get(Hospital, alert.go_to_id) if alert and alert.go_to_id else None
    await audit.record(db, "voice.context_read", actor_type="service", actor_id=ACTOR, hospital_id=call.hospital_id,
                       entity_type="call", entity_id=call.id)
    return {"call_id": str(call.id), "call_type": call.call_type, "direction": call.direction,
            "dial_to": dial_to, "reason": reason, "voice": hospital.voice, "patient": ctx,
            "danger_signs": await _signs(db, hers) if hers else [],
            "she_is_at": (hers.location or "") if hers and not hers.location_matched else "",
            "go_to": {"name": to.name, "address": to.address, "phone": to.phone} if to else None,
            "clinic_sounds": s.clinic_sounds, "small_sounds": s.small_sounds, "jokes": s.jokes,
            "told_earlier": await _told_earlier(db, call, fu) if called_back else []}


@router.post("/calls/inbound", status_code=201)
async def inbound(body: VoiceInboundIn, db: AsyncSession = Depends(get_db, scope="function")):
    """A call to the CareLine number: identify the caller if registered, else route to the default facility."""
    try:
        idx = phone_index(body.caller_phone)
    except ValueError:
        idx = None
    match = (await db.execute(text("SELECT patient_id, hospital_id FROM voice_find_patients(:i) LIMIT 1"),
                              {"i": idx})).first() if idx else None
    if match:
        patient_id, hospital_id = match
    else:
        slug = get_settings().inbound_default_hospital
        hospital_id = (await db.execute(select(Hospital.id).where(Hospital.slug == slug,
                                                                  Hospital.status == "approved"))).scalar_one_or_none()
        patient_id = None
        if hospital_id is None:
            raise HTTPException(503, "No facility configured for unregistered emergency callers")
    await apply_context(db, TenantContext(hospital_id=hospital_id, scope="service"))
    patient = await db.get(Patient, patient_id) if patient_id else None
    hospital = await db.get(Hospital, hospital_id)
    call = Call(hospital_id=hospital_id, patient_id=patient_id, direction="inbound", call_type="emergency",
                status="in_progress", provider="livekit", caller_phone=body.caller_phone,
                language=patient.language if patient else "pcm")
    db.add(call)
    await db.flush()
    await audit.record(db, "call.inbound", actor_type="service", actor_id=ACTOR, hospital_id=hospital_id,
                       entity_type="call", entity_id=call.id, details={"registered_caller": bool(patient)})
    s = await call_settings.load(db)
    return {"call_id": str(call.id), "call_type": "emergency", "direction": "inbound", "dial_to": None,
            "reason": "", "voice": hospital.voice, "clinic_sounds": s.clinic_sounds, "small_sounds": s.small_sounds,
            "patient": await _patient_context(db, patient) if patient else None}


@router.post("/calls/{call_id}/status")
async def call_status(call_id: uuid.UUID, body: VoiceStatusIn, db: AsyncSession = Depends(get_db, scope="function")):
    call = await _call(db, call_id)
    await clinical.set_call_status(db, call, body.status, body.detail, actor=ACTOR)
    return {"ok": True}


@router.post("/calls/{call_id}/symptoms")
async def symptoms(call_id: uuid.UUID, body: VoiceSymptomsIn, db: AsyncSession = Depends(get_db, scope="function")):
    call = await _call(db, call_id)
    result = await clinical.ingest_symptoms(db, call, body.symptoms, actor=ACTOR, asking=body.asking)
    result.pop("explanation", None)
    if result["level"] == "red" and call.call_type != "family_alert":
        result["help"] = await getting_help.arrange(db, call, None, actor=ACTOR)  # where she must go, for now
    return result


@router.post("/calls/{call_id}/location")
async def location(call_id: uuid.UUID, body: VoiceLocationIn, db: AsyncSession = Depends(get_db, scope="function")):
    call = await _call(db, call_id)
    return await clinical.record_location(db, call, body.description, body.matched_registered_address, actor=ACTOR)


@router.post("/calls/{call_id}/help")
async def get_help(call_id: uuid.UUID, body: VoiceHelpIn, db: AsyncSession = Depends(get_db, scope="function")):
    """After a danger sign: can she come by herself? If not, her family is rung now, or the staff take charge."""
    call = await _call(db, call_id)
    return await getting_help.arrange(db, call, body.can_go, actor=ACTOR)


@router.post("/calls/{call_id}/family")
async def family_says(call_id: uuid.UUID, body: VoiceFamilyIn, db: AsyncSession = Depends(get_db, scope="function")):
    """A call to her family: they have said if they bring her. She may still be on the line and waiting to hear it."""
    call = await _call(db, call_id)
    if call.call_type != "family_alert":
        raise HTTPException(409, "This is not a call to her family")
    fu = await db.get(FollowUp, call.follow_up_id) if call.follow_up_id else None
    await getting_help.family_answered(db, call, fu, body.coming, actor=ACTOR)
    return {"ok": True}


@router.post("/calls/{call_id}/complete")
async def complete(call_id: uuid.UUID, body: VoiceCompleteIn, db: AsyncSession = Depends(get_db, scope="function")):
    call = await _call(db, call_id)
    if call.joined_at:
        await clinical.ai_has_left(db, call, summary=body.summary, transcript=body.transcript, outcome=body.outcome, actor=ACTOR)
        return {"ok": True}
    await clinical.complete_call(db, call, summary=body.summary, transcript=body.transcript, outcome=body.outcome,
                                 actor=ACTOR, call_back_minutes=body.call_back_minutes, family_coming=body.family_coming)
    return {"ok": True}


@router.post("/calls/{call_id}/log", include_in_schema=False)
async def save_log(call_id: uuid.UUID, body: VoiceLogIn, db: AsyncSession = Depends(get_db, scope="function")):
    """Testing only (CARELINE_CALL_LOG_DIR): LiveKit's server forgets everything after a call, so the readable log comes here."""
    folder = get_settings().call_log_dir
    if not folder:
        raise HTTPException(404, "Call logs are off")
    await _call(db, call_id)
    path = ROOT / folder
    path.mkdir(parents=True, exist_ok=True)
    for name, content in body.files.items():
        (path / name).write_text(content)
    return {"ok": True}
