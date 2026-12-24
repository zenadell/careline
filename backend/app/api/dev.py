"""Developer test console helpers. Only mounted outside production.

Lets a signed-in hospital user play the patient's side of a 'simulated' call, so
the whole workflow (symptoms -> rules -> alert -> review) can be tested without a
phone. It goes through exactly the same services as the real voice agent."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..models import Call, Patient
from ..schemas import SimulateCallIn, VoiceInboundIn
from ..security import Principal, require
from ..services import call_settings, clinical, scheduler, webcall

router = APIRouter(prefix="/api/v1/dev", tags=["dev"])


@router.post("/calls/{call_id}/simulate")
async def simulate(call_id: uuid.UUID, body: SimulateCallIn, p: Principal = Depends(require("followups:write")),
                   db: AsyncSession = Depends(get_db, scope="function")):
    call = await db.get(Call, call_id)  # RLS: own facility only
    if call is None:
        raise HTTPException(404, "Call not found")
    if call.provider != "simulated":
        raise HTTPException(409, "Only simulated calls can be answered here")
    if call.status not in ("ringing", "in_progress", "queued"):
        raise HTTPException(409, f"Call is already {call.status}")
    actor = f"simulator:{p.user_id}"
    result = None
    if body.outcome != "completed":
        await clinical.complete_call(db, call, summary="", transcript=[], outcome=body.outcome, actor=actor)
        return {"result": None}
    if body.symptoms:
        result = await clinical.ingest_symptoms(db, call, body.symptoms, actor=actor)
    if body.location:
        patient = await db.get(Patient, call.patient_id) if call.patient_id else None
        matched = None
        if patient:
            words = set(body.location.lower().split())
            matched = bool(words & set(((patient.landmark or "") + " " + (patient.address or "")).lower().split()))
        await clinical.record_location(db, call, body.location, matched, actor=actor)
    await clinical.complete_call(db, call, summary=body.summary or "Simulated call from the test console.",
                                 transcript=[{"role": "system", "text": "Simulated call (test console)"}],
                                 outcome="completed", actor=actor)
    return {"result": result}


@router.post("/calls/{call_id}/answer")
async def answer(call_id: uuid.UUID, p: Principal = Depends(require("followups:write")),
                 db: AsyncSession = Depends(get_db, scope="function")):
    """Answer a ringing simulated call by voice: the browser talks to the real AI agent over the internet."""
    call = await db.get(Call, call_id)  # RLS: own facility only
    if call is None:
        raise HTTPException(404, "Call not found")
    return await webcall.answer_pass(db, call)


@router.post("/calls/emergency")
async def call_emergency_line(body: VoiceInboundIn, p: Principal = Depends(require("followups:write")),
                              db: AsyncSession = Depends(get_db, scope="function")):
    """Ring the emergency line from the browser, as if from the given phone number."""
    return webcall.join_pass((await call_settings.load(db)).agent_place, str(uuid.uuid4()),
                             {"call_type": "emergency", "caller_phone": body.caller_phone, "web": True})


@router.post("/scheduler/run")
async def run_scheduler(p: Principal = Depends(require("followups:write"))):
    """Dispatch due follow-ups now instead of waiting for the next tick."""
    return {"dispatched": await scheduler.run_once()}
