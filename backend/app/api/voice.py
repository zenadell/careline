"""API used by the voice agent (service token). Each call id resolves to exactly
one hospital, and every query then runs inside that hospital's tenant context."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..crypto import phone_index
from ..db import TenantContext, apply_context, get_db
from ..models import Appointment, Call, EmergencyContact, FollowUp, Hospital, Patient, Pregnancy
from ..schemas import VoiceCompleteIn, VoiceInboundIn, VoiceLocationIn, VoiceStatusIn, VoiceSymptomsIn
from ..security import voice_service
from ..services import audit, clinical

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
    hospital = await db.get(Hospital, pt.hospital_id)
    pg = (await db.execute(select(Pregnancy).where(Pregnancy.patient_id == pt.id)
                           .order_by(Pregnancy.created_at.desc()))).scalars().first()
    nxt = (await db.execute(select(Appointment.scheduled_for).where(
        Appointment.patient_id == pt.id, Appointment.status == "scheduled", Appointment.scheduled_for >= date.today())
        .order_by(Appointment.scheduled_for).limit(1))).scalar_one_or_none()
    ec = (await db.execute(select(EmergencyContact).where(EmergencyContact.patient_id == pt.id))).scalars().first()
    return {
        "id": str(pt.id), "name": pt.full_name, "phone": pt.phone, "language": pt.language,
        "programme": "postnatal" if pg and pg.status == "delivered" else "antenatal",
        "address": pt.address or "", "landmark": pt.landmark or "",
        "last_period": pg.lmp.isoformat() if pg else None, "due_date": pg.edd.isoformat() if pg else None,
        "delivery_date": pg.delivery_date.isoformat() if pg and pg.delivery_date else None,
        "next_visit": nxt.isoformat() if nxt else None,
        "clinic": {"name": hospital.name, "address": hospital.address, "phone": hospital.phone},
        "emergency_contact": {"name": ec.name, "phone": ec.phone, "relationship": ec.relationship,
                              "language": ec.language} if ec else None,
    }


@router.get("/calls/{call_id}/context")
async def call_context(call_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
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
    reason = ""
    if call.call_type == "family_alert" and call.follow_up_id:
        fu = await db.get(FollowUp, call.follow_up_id)
        reason = fu.reason if fu else ""
    await audit.record(db, "voice.context_read", actor_type="service", actor_id=ACTOR, hospital_id=call.hospital_id,
                       entity_type="call", entity_id=call.id)
    return {"call_id": str(call.id), "call_type": call.call_type, "direction": call.direction,
            "dial_to": dial_to, "reason": reason, "patient": ctx}


@router.post("/calls/inbound", status_code=201)
async def inbound(body: VoiceInboundIn, db: AsyncSession = Depends(get_db)):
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
    call = Call(hospital_id=hospital_id, patient_id=patient_id, direction="inbound", call_type="emergency",
                status="in_progress", provider="livekit", caller_phone=body.caller_phone,
                language=patient.language if patient else "pcm")
    db.add(call)
    await db.flush()
    await audit.record(db, "call.inbound", actor_type="service", actor_id=ACTOR, hospital_id=hospital_id,
                       entity_type="call", entity_id=call.id, details={"registered_caller": bool(patient)})
    return {"call_id": str(call.id), "call_type": "emergency", "direction": "inbound", "dial_to": None,
            "reason": "", "patient": await _patient_context(db, patient) if patient else None}


@router.post("/calls/{call_id}/status")
async def call_status(call_id: uuid.UUID, body: VoiceStatusIn, db: AsyncSession = Depends(get_db)):
    call = await _call(db, call_id)
    await clinical.set_call_status(db, call, body.status, body.detail, actor=ACTOR)
    return {"ok": True}


@router.post("/calls/{call_id}/symptoms")
async def symptoms(call_id: uuid.UUID, body: VoiceSymptomsIn, db: AsyncSession = Depends(get_db)):
    call = await _call(db, call_id)
    result = await clinical.ingest_symptoms(db, call, body.symptoms, actor=ACTOR)
    result.pop("explanation", None)
    return result


@router.post("/calls/{call_id}/location")
async def location(call_id: uuid.UUID, body: VoiceLocationIn, db: AsyncSession = Depends(get_db)):
    call = await _call(db, call_id)
    await clinical.record_location(db, call, body.description, body.matched_registered_address, actor=ACTOR)
    return {"ok": True}


@router.post("/calls/{call_id}/complete")
async def complete(call_id: uuid.UUID, body: VoiceCompleteIn, db: AsyncSession = Depends(get_db)):
    call = await _call(db, call_id)
    await clinical.complete_call(db, call, summary=body.summary, transcript=body.transcript, outcome=body.outcome,
                                 actor=ACTOR)
    return {"ok": True}
