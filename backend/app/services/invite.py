"""How a mother's husband (or whoever CareLine rings for her) gets onto CareLine: she sends him a link from her own phone.

She has proven who she is, and she chooses whom to send it to, so he needs no code. That works for every phone, also where no SMS
arrives. The link works once and for three days, and it opens only her case: never that of somebody else who gave the same number."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..crypto import hash_token, new_token
from ..db import at_hospital
from ..models import EmergencyContact, Patient
from ..security import client_ip, limiter
from . import audit, sign_in

LASTS = timedelta(days=3)


async def make(db: AsyncSession, request: Request, pt: Patient, session_id: object) -> dict:
    """A new link. The one she made before stops working."""
    limiter.check(f"invite:{pt.id}", 10, 3600)
    async with at_hospital(db, pt.hospital_id):
        contact = (await db.execute(select(EmergencyContact).where(EmergencyContact.patient_id == pt.id).with_for_update())).scalars().first()
        if contact is None:
            raise HTTPException(409, "Your clinic has not written down whom to call for you. Please tell them.")
        token = new_token()
        contact.invite_hash, contact.invite_until = hash_token(token), datetime.now(timezone.utc) + LASTS
        await audit.record(db, "family.invited", actor_type="mother", actor_id=session_id, hospital_id=pt.hospital_id,
                           entity_type="patient", entity_id=pt.id, ip=client_ip(request))
        return {"token": token, "name": contact.name.split()[0], "phone": contact.phone}


async def accept(db: AsyncSession, request: Request, response: Response, token: str) -> None:
    limiter.check(f"invite-ip:{client_ip(request)}", 20, 600)
    guest = (await db.execute(text("SELECT open_family_invite(:h, :g)"),
                              {"h": hash_token(token), "g": "guest:" + hash_token(new_token())[:57]})).scalar_one_or_none()
    if guest is None:
        raise HTTPException(410, "This link was used already, or it is too old. Ask her to send you a new one.")
    await sign_in.open_session(db, request, response, "family", guest)
