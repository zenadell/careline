"""Signing in with a phone number, for a mother and for the person CareLine rings when she needs help.

The code comes from her clinic. She stands at the desk, the nurse sees that the number really rings her phone, and gives her a
sign-in code. She needs no account anywhere, and CareLine needs no SMS company. It works until the clinic gives her a new one.

With an SMS sender (CARELINE_TWILIO_*) she gets a one-time code by SMS, and the clinic's code is only for when none arrives. No page
shows her the code. Outside production the answer to a made-up demo number carries it, for the tests and the test console."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..crypto import blind_index, constant_time_equals, hash_token, new_otp, phone_index
from ..db import TenantContext, transaction
from ..models import MotherOtp
from ..security import client_ip, create_session, limiter
from . import audit, sms

log = logging.getLogger("careline.sign_in")
KNOWN = {"mother": "SELECT mother_record_count(:i)", "family": "SELECT family_contact_count(:i)"}
CLINIC_CODE_LASTS = timedelta(days=365)
SMS_TRIES, CLINIC_TRIES = 5, 25  # wrong ones in all. For the clinic's code there are also only 6 tries in 15 minutes


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clinic_hash(idx: str, code: str) -> str:
    """Six digits that last are easy to guess from a plain hash, so this one needs our key."""
    return blind_index(f"{idx}:{code}", "sign-in-code")


async def give_code(db: AsyncSession, phone: str) -> str:
    """For the nurse to read out or write on her card. Shown once; an older one stops working."""
    idx, code = phone_index(phone), new_otp()
    await db.execute(update(MotherOtp).where(MotherOtp.phone_index == idx, MotherOtp.given_by == "clinic",
                                             MotherOtp.consumed_at.is_(None)).values(consumed_at=_now()))
    db.add(MotherOtp(phone_index=idx, given_by="clinic", code_hash=_clinic_hash(idx, code), expires_at=_now() + CLINIC_CODE_LASTS))
    return code


async def ask(db: AsyncSession, request: Request, portal: str, phone: str) -> dict:
    """The answer never says whether the number is registered."""
    s, idx = get_settings(), phone_index(phone)
    limiter.check(f"otp-ip:{client_ip(request)}", 10, 600)
    limiter.check(f"otp-phone:{idx}", 3, 600)
    by_sms = sms.sends_code_to(phone)
    out = {"by_sms": by_sms, "message": "If your clinic registered this number, a code is on its way to it by SMS." if by_sms else
           "Enter the sign-in code your clinic gave you."}
    if (await db.execute(text(KNOWN[portal]), {"i": idx})).scalar_one() == 0:
        return out
    demo = not s.is_prod and sms.is_demo_number(phone)
    if not by_sms and not demo:
        return out
    await db.execute(update(MotherOtp).where(MotherOtp.phone_index == idx, MotherOtp.given_by == "sms",
                                             MotherOtp.consumed_at.is_(None)).values(consumed_at=_now()))
    code = new_otp()
    db.add(MotherOtp(phone_index=idx, code_hash=hash_token(code) if demo else sms.BY_TWILIO,
                     expires_at=_now() + timedelta(minutes=s.otp_ttl_minutes)))
    if demo:
        log.warning("DEV ONLY: sign-in code for %s***: %s", phone[:7], code)
        out["dev_code"] = code
    else:
        sms.code_soon(db, phone)
    return out


async def check(db: AsyncSession, request: Request, response: Response, portal: str, phone: str, code: str) -> None:
    idx = phone_index(phone)
    limiter.check(f"otp-verify-ip:{client_ip(request)}", 20, 600)
    limiter.check(f"otp-verify-phone:{idx}", 6, 900)
    # Count the attempt atomically in its own transaction, so it sticks even when we reject.
    async with transaction(TenantContext(scope="auth")) as tx:
        rows = (await tx.execute(text("""
            UPDATE mother_otps SET attempts = attempts + 1
            WHERE phone_index = :i AND consumed_at IS NULL AND expires_at > now()
              AND attempts < CASE given_by WHEN 'clinic' THEN CAST(:clinic AS int) ELSE CAST(:sms AS int) END
            RETURNING id, given_by, code_hash"""), {"i": idx, "clinic": CLINIC_TRIES, "sms": SMS_TRIES})).all()
    if not rows:
        raise HTTPException(400, "Wrong code. Ask your clinic for your sign-in code." if not sms.can_send_codes() else
                            "Code expired or too many attempts. Request a new one.")
    right = None
    for row in rows:
        if row.given_by == "clinic":
            ok = constant_time_equals(row.code_hash, _clinic_hash(idx, code))
        elif row.code_hash == sms.BY_TWILIO:
            try:
                ok = await sms.code_is_right(phone, code)
            except sms.SmsError as e:
                log.error("a sign-in code could not be checked: %s", e)
                raise HTTPException(503, "We could not check the code just now. Try again in a minute.") from None
        else:
            ok = constant_time_equals(row.code_hash, hash_token(code))
        right = row if ok else right
    if right is None:
        raise HTTPException(400, "Wrong code")
    if (await db.execute(text(KNOWN[portal]), {"i": idx})).scalar_one() == 0:  # a husband on her page, or the other way round
        raise HTTPException(400, "This number is not registered here. Please ask the clinic.")
    if right.given_by == "clinic":
        await db.execute(update(MotherOtp).where(MotherOtp.id == right.id).values(attempts=0))
    elif (await db.execute(update(MotherOtp).where(MotherOtp.id == right.id, MotherOtp.consumed_at.is_(None))
                           .values(consumed_at=_now()))).rowcount != 1:
        raise HTTPException(400, "Code already used")
    await create_session(db, response, request, portal=portal, mother_index=idx, mfa_verified=True)
    await audit.record(db, f"{portal}.login", actor_type=portal, actor_id="", ip=client_ip(request))
