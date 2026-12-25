"""The clinic's own phone, in the dashboard: patients' calls ring there, and a nurse can ring a patient herself."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import exists, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import TenantContext, apply_context, get_db
from ..models import Alert, Call, Hospital, Patient, Pregnancy
from ..rules.pregnancy import gestational_weeks
from ..schemas import CallHerIn, CallNoteIn, RingIn, WhoAnswersIn
from ..security import Principal, client_ip, limiter, require
from ..services import audit, call_settings, nurse_calls, nurse_wanted, push, scheduler, voice_line
from ..services.appointments import LAGOS
from ..services.telephony import on_her_screen

router = APIRouter(prefix="/api/v1/hospital/phone", tags=["clinic phone"])
MAY_TALK = "alerts:act"


async def _audit(db: AsyncSession, p: Principal, request: Request, action: str, entity: str, entity_id, **details) -> None:
    await audit.record(db, action, actor_type="user", actor_id=p.user_id, hospital_id=p.hospital_id, entity_type=entity,
                       entity_id=entity_id, ip=client_ip(request), details=details)


@router.get("")
async def phone(can_talk: bool = True, p: Principal = Depends(require("calls:read")), db: AsyncSession = Depends(get_db, scope="function")):
    """Asked every few seconds by every open dashboard. `can_talk`: this browser may use a microphone. `wanted`: women in danger who need
    a nurse now, most of them on the line with the AI. `with_ai`: patients who called, and are talking to the AI."""
    if not p.can(MAY_TALK):
        return {"ringing": [], "wanted": [], "with_ai": []}
    if can_talk:
        nurse_calls.at_a_screen(p.hospital_id)
    now = datetime.now(timezone.utc)
    danger = exists().where(Alert.patient_id == Patient.id, Alert.severity == "red", Alert.status != "resolved")
    rows = (await db.execute(select(Call, Patient.full_name, danger).join(Patient, Patient.id == Call.patient_id).where(
        Call.status == "ringing", Call.rings_clinic_until > now).order_by(Call.created_at))).all()
    out = []
    for call, name, in_danger in rows:
        lmp = (await db.execute(select(Pregnancy.lmp).where(Pregnancy.patient_id == call.patient_id, Pregnancy.status == "active")
                                .order_by(Pregnancy.created_at.desc()).limit(1))).scalar_one_or_none()
        out.append({"call_id": str(call.id), "patient_id": str(call.patient_id), "name": name, "danger": in_danger,
                    "weeks": gestational_weeks(lmp, datetime.now(LAGOS).date()) if lmp else None,
                    "seconds_left": max(0, round((call.rings_clinic_until - now).total_seconds()))})
    with_ai = (await db.execute(select(Call.id, Call.patient_id, Patient.full_name).join(Patient, Patient.id == Call.patient_id).where(
        Call.direction == "inbound", Call.status.in_(("ringing", "in_progress")), Call.nurse_id.is_(None), Call.rings_clinic_until.is_(None),
        Call.created_at > now - timedelta(hours=1)).order_by(Call.created_at.desc()).limit(5))).all()
    return {"ringing": out, "wanted": await nurse_wanted.at_this_facility(db),
            "with_ai": [{"call_id": str(i), "patient_id": str(who), "name": name} for i, who, name in with_ai]}


@router.get("/ring")
async def ring_key(p: Principal = Depends(require(MAY_TALK))):
    """The key a browser needs before it lets us ring it while CareLine is closed."""
    return {"key": push.public_key()}


@router.put("/ring")
async def ring_this_computer(body: RingIn, p: Principal = Depends(require(MAY_TALK)), db: AsyncSession = Depends(get_db, scope="function")):
    """It rings when a patient is in danger and needs a nurse, also while nobody looks at CareLine."""
    limiter.check(f"ring:{p.session_id}", 60, 3600)
    await push.remember(db, p.session_id, body)
    return {"ok": True}


@router.post("/join/{alert_id}")
async def join(alert_id: uuid.UUID, p: Principal = Depends(require(MAY_TALK)), db: AsyncSession = Depends(get_db, scope="function")):
    """She is on the line with the AI and in danger: this nurse comes on the same call, and the AI leaves."""
    return await nurse_wanted.join(db, alert_id, user_id=p.user_id, hospital_id=p.hospital_id)


@router.post("/who-answers")
async def who_answers(body: WhoAnswersIn, request: Request, p: Principal = Depends(require(MAY_TALK)), db: AsyncSession = Depends(get_db, scope="function")):
    """For the next call on. A nurse decides it on the day, so this needs no manager."""
    h = await db.get(Hospital, p.hospital_id, with_for_update=True)
    h.answers = body.answers
    await _audit(db, p, request, "settings.updated", "hospital", h.id, fields=["answers"], answers=body.answers)
    return {"answers": h.answers}


@router.post("/ready")
async def ready(p: Principal = Depends(require("followups:write")), db: AsyncSession = Depends(get_db, scope="function")):
    """Asked when a nurse opens a patient: the AI wakes up in the background, so that a call she lets it make finds it awake."""
    if (await call_settings.load(db)).agent_place == "server":
        voice_line.expect_a_call()
    return {"ok": True}


async def _call(db: AsyncSession, call_id: uuid.UUID) -> Call:
    call = await db.get(Call, call_id, with_for_update=True)  # RLS: only this facility's
    if call is None:
        raise HTTPException(404, "Call not found")
    return call


@router.post("/{call_id}/answer")
async def answer(call_id: uuid.UUID, request: Request, p: Principal = Depends(require(MAY_TALK)), db: AsyncSession = Depends(get_db, scope="function")):
    """The first nurse gets the call."""
    call = await _call(db, call_id)
    if call.status != "ringing" or call.rings_clinic_until is None:
        raise HTTPException(409, "A colleague has picked up already." if call.nurse_id else
                            "She has hung up." if call.status in nurse_calls.OVER else "CareLine's AI has just taken this call.")
    call.nurse_id = p.user_id
    nurse_calls.picked_up(call)
    await _audit(db, p, request, "call.answered_by_nurse", "call", call.id)
    return nurse_calls.webcall.talk_pass(str(call.id), nurse_calls.webcall.NURSE)


@router.post("/{call_id}/let-ai")
async def let_ai(call_id: uuid.UUID, p: Principal = Depends(require(MAY_TALK))):
    """Nobody here can talk now, so she does not have to wait any longer."""
    return {"ok": await nurse_calls.give_to_ai(call_id, p.hospital_id)}


@router.post("/call")
async def call_her(body: CallHerIn, request: Request, p: Principal = Depends(require(MAY_TALK)), db: AsyncSession = Depends(get_db, scope="function")):
    """A nurse rings a patient herself. Consent for automated calls is about the AI, not about her own nurse."""
    limiter.check(f"nurse-call:{p.user_id}", 20, 600)
    await scheduler.one_at_a_time(db, body.patient_id)  # two nurses, or a nurse and the AI: one call
    pt = await db.get(Patient, body.patient_id)
    if pt is None:
        raise HTTPException(404, "Patient not found")
    first = pt.full_name.split()[0]
    if pt.status != "active":
        raise HTTPException(409, "Patient is not active")
    if not on_her_screen(pt.phone):
        raise HTTPException(409, f"{first} has an ordinary phone. Please ring {pt.phone}.")
    busy = (await db.execute(select(Call).where(
        Call.patient_id == pt.id, Call.call_type != "family_alert", Call.status.in_(("ringing", "in_progress")),
        Call.created_at > datetime.now(timezone.utc) - timedelta(minutes=5)).limit(1))).scalar_one_or_none()
    if busy and busy.status == "in_progress" and busy.nurse_id is None and (alert := (await db.execute(select(Alert.id).where(
            Alert.call_id == busy.id, Alert.severity == "red", Alert.status != "resolved"))).scalar_one_or_none()):
        return await nurse_wanted.join(db, alert, user_id=p.user_id, hospital_id=p.hospital_id)  # she is in danger, and the AI is with her
    if busy:
        raise HTTPException(409, f"{first} is on a call already." if busy.status == "in_progress" else
                            f"{first}'s phone is ringing already. Try again in a moment.")
    call = Call(hospital_id=p.hospital_id, patient_id=pt.id, direction="outbound", call_type=nurse_calls.KIND, status="ringing",
                provider="simulated", language=pt.language, nurse_id=p.user_id)
    db.add(call)
    await db.flush()
    await _audit(db, p, request, "call.by_nurse", "call", call.id, patient_id=str(pt.id))
    return {"call_id": str(call.id)} | await nurse_calls.ring_her(db, call)


async def _own(db: AsyncSession, call_id: uuid.UUID, p: Principal) -> Call:
    """The nurse's own call. It may be a patient of another facility, whose nurses did not react (nurse_wanted.py)."""
    home = (await db.execute(text("SELECT call_hospital(:c)"), {"c": call_id})).scalar_one_or_none()
    if home and home != p.hospital_id:
        await apply_context(db, TenantContext(hospital_id=home, scope="service"))
    call = await _call(db, call_id)
    if call.nurse_id != p.user_id:
        raise HTTPException(403, "This is not your call") if home == p.hospital_id else HTTPException(404, "Call not found")
    return call


@router.post("/{call_id}/hang-up")
async def hang_up(call_id: uuid.UUID, p: Principal = Depends(require(MAY_TALK)), db: AsyncSession = Depends(get_db, scope="function")):
    """Also asked when she has hung up, to hear how it ended."""
    call = await _own(db, call_id, p)
    await nurse_calls.over(db, call, actor=str(p.user_id))
    return {"talked": call.started_at is not None}


@router.post("/{call_id}/note")
async def note(call_id: uuid.UUID, body: CallNoteIn, request: Request, p: Principal = Depends(require(MAY_TALK)), db: AsyncSession = Depends(get_db, scope="function")):
    """What was said. Nothing is recorded, so this is all that stays of the call."""
    call = await _own(db, call_id, p)
    call.summary = f"{call.summary}\n\nThe nurse who took over: {body.text}" if call.joined_at and call.summary else body.text
    await audit.record(db, "call.note", actor_type="user", actor_id=p.user_id, hospital_id=call.hospital_id, entity_type="call",
                       entity_id=call.id, ip=client_ip(request))
    return {"ok": True}
