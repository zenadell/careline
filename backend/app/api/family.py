"""The screen of the person CareLine rings when a patient needs help: her husband, sister or neighbour.

While there is no phone line, the call to the family is answered here. The mother sends them
a link that signs them in, or they use their own number and the code that comes to it by SMS. They see who they are the contact of, and nothing of her file."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import at_hospital, get_db
from ..models import Alert, Call, EmergencyContact, FollowUp, Hospital, Patient, Session
from ..schemas import FamilyJoinIn, OtpRequestIn, OtpVerifyIn, RingIn
from ..security import Principal, clear_session_cookies, family, limiter
from ..services import invite, push, sign_in, webcall
from ..services.clinical import in_plain_words, what_she_said

router = APIRouter(prefix="/api/v1/family", tags=["family"])
KIND = "family_alert"


@router.post("/otp/request", status_code=202)
async def request_code(body: OtpRequestIn, request: Request, db: AsyncSession = Depends(get_db, scope="function")):
    return await sign_in.ask(db, request, "family", body.phone)


@router.post("/otp/verify")
async def verify_code(body: OtpVerifyIn, request: Request, response: Response, db: AsyncSession = Depends(get_db, scope="function")):
    return await sign_in.check(db, request, response, "family", body.phone, body.code)


@router.post("/join", status_code=201)
async def join(body: FamilyJoinIn, request: Request, response: Response, db: AsyncSession = Depends(get_db, scope="function")):
    """They opened the link she sent them."""
    await invite.accept(db, request, response, body.token)
    return {"ok": True}


@router.post("/logout")
async def logout(response: Response, p: Principal = Depends(family), db: AsyncSession = Depends(get_db, scope="function")):
    (await db.get(Session, p.session_id)).revoked_at = datetime.now(timezone.utc)
    clear_session_cookies(response, portal="family")
    return {"ok": True}


@router.get("/ring")
async def ring_key(p: Principal = Depends(family)):
    """The key a browser needs before it lets us ring it while the page is closed."""
    return {"key": push.public_key()}


@router.put("/ring")
async def ring_this_phone(body: RingIn, p: Principal = Depends(family), db: AsyncSession = Depends(get_db, scope="function")):
    limiter.check(f"ring:{p.session_id}", 60, 3600)
    await push.remember(db, p.session_id, body)
    return {"ok": True}


@router.delete("/ring")
async def do_not_ring(p: Principal = Depends(family), db: AsyncSession = Depends(get_db, scope="function")):
    await push.forget(db, p.session_id)
    return {"ok": True}


async def _first_name(db: AsyncSession, contact: EmergencyContact) -> str:
    async with at_hospital(db, contact.hospital_id):
        return (await db.get(Patient, contact.patient_id)).full_name.split()[0]


@router.get("/me")
async def me(p: Principal = Depends(family), db: AsyncSession = Depends(get_db, scope="function")):
    contacts = (await db.execute(select(EmergencyContact))).scalars().all()  # RLS: only the ones with this number
    if not contacts:
        raise HTTPException(404, "You are not the emergency contact of anybody")
    return {"name": contacts[0].name, "for": [
        {"first_name": await _first_name(db, c), "relationship": c.relationship,
         "clinic": (await db.get(Hospital, c.hospital_id)).name} for c in contacts]}


async def _last_call(db: AsyncSession) -> dict | None:
    """After the call, or when they missed it: who needs them and where she must be taken, until her clinic closes the case."""
    call = (await db.execute(select(Call).where(Call.call_type == KIND, Call.ended_at > datetime.now(timezone.utc) - timedelta(hours=6))
                             .order_by(Call.created_at.desc()).limit(1))).scalar_one_or_none()  # RLS: only calls that rang them
    if call is None:
        return None
    async with at_hospital(db, call.hospital_id):
        fu = await db.get(FollowUp, call.follow_up_id)
        alert = await db.get(Alert, fu.alert_id) if fu and fu.alert_id else None
        if alert is None or alert.status == "resolved" or alert.family not in ("coming", "cannot", "not_reached", "calling"):
            return None
        name = (await db.get(Patient, call.patient_id)).full_name.split()[0]
        to = await db.get(Hospital, alert.go_to_id or alert.hospital_id)
        # What they were told on that call, and only then: they need it at the hospital. Nothing else of her file.
        told = in_plain_words(await what_she_said(db, alert.call_id)) if call.started_at and alert.call_id else []
        return {"at": call.created_at, "about": name, "picked_up": call.started_at is not None, "coming": alert.family == "coming", "told": told,
                "rings_again": fu.status == "scheduled", "go_to": {"name": to.name, "address": to.address, "phone": to.phone}}


@router.get("/call")
async def ringing_call(p: Principal = Depends(family), db: AsyncSession = Depends(get_db, scope="function")):
    call = await webcall.ringing(db, KIND)
    if not await webcall.may_ring_now(db, call):
        return {"ringing": False, "about": None, "last": await _last_call(db)}
    contact = (await db.execute(select(EmergencyContact).where(EmergencyContact.patient_id == call.patient_id))).scalars().first()
    return {"ringing": True, "about": await _first_name(db, contact)}


@router.post("/call/answer")
async def answer_call(p: Principal = Depends(family), db: AsyncSession = Depends(get_db, scope="function")):
    return await webcall.answer(db, KIND)


@router.post("/call/decline")
async def decline_call(p: Principal = Depends(family), db: AsyncSession = Depends(get_db, scope="function")):
    """They cannot talk now. Her clinic is told at once that nobody has been reached."""
    await webcall.decline(db, KIND, p.actor_id)
    return {"ok": True}
