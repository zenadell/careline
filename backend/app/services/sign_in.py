"""Signing in with a phone number, for a mother and for the person CareLine rings when she needs help.

They type their number, a code comes to that phone by SMS, and they type the code. Nobody else ever sees a code: not the clinic, and no
page shows it. The code only proves whose phone it is.

Signing in is for numbers that have an account. Any other number is told so before a code is sent, and she makes her account first
(services/enrol.py): the form, then the code, whose proof makes the account and signs her in. So anybody who types a number can learn that
it is registered, though never whose it is or why. The limits below keep people from trying many.

No SMS can reach the made-up demo numbers (+234 800 000 0xxx). On a server they open with CARELINE_DEMO_CODE, which only the people who
show CareLine know. Outside production without that setting, the answer carries a new code, for the tests and the test console."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..crypto import blind_index, constant_time_equals, hash_token, new_otp, phone_index
from ..db import TenantContext, at_hospital, transaction
from ..models import MotherOtp, Patient
from ..security import client_ip, create_session, limiter
from . import audit, sms

log = logging.getLogger("careline.sign_in")
KNOWN = {"mother": "SELECT mother_record_count(:i)", "family": "SELECT family_contact_count(:i)"}
TRIES = 5  # wrong ones for one code
PROOF_LASTS = 20 * 60  # seconds to fill in the rest of the sign-up form


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def is_known(db: AsyncSession, portal: str, idx: str) -> bool:
    return (await db.execute(text(KNOWN[portal]), {"i": idx})).scalar_one() > 0


def _proof(idx: str, until: int) -> str:
    return f"{until}.{blind_index(f'{idx}:{until}', 'phone-proof')}"


def proves(proof: str, phone: str) -> bool:
    """This person typed the code that came to this phone, a few minutes ago."""
    until = proof.partition(".")[0]
    return until.isdigit() and int(until) > time.time() and constant_time_equals(proof, _proof(phone_index(phone), int(until)))


MANY = 60  # tries at a made-up number: the judges and the stage share them
NOT_REGISTERED = {
    "mother": "This number is not registered on CareLine. Create your account first.",
    "family": "This number is not registered on CareLine. The mother has to name it as her contact first. Or ask her to send you her link."}


async def ask(db: AsyncSession, request: Request, portal: str, phone: str, *, new: bool = False) -> dict:
    """`new`: she is making her account."""
    s, idx = get_settings(), phone_index(phone)
    limiter.check(f"otp-ip:{client_ip(request)}", 10, 600)
    known = await is_known(db, portal, idx)
    if not known and not new:
        raise HTTPException(404, NOT_REGISTERED[portal])
    if known and new:
        raise HTTPException(409, "This number already has an account. Sign in with it.")
    demo = sms.is_demo_number(phone)
    limiter.check(f"otp-phone:{idx}", MANY if demo else 3, 600)
    if demo and s.is_prod and not s.demo_code:
        raise HTTPException(422, "No SMS can reach this number. Please use your own phone number.")
    if not demo:
        if not sms.can_send_codes():
            log.error("somebody wants to sign in, but no SMS service is set (CARELINE_VERIFYNOW_TOKEN)")
            raise HTTPException(503, "We cannot send codes by SMS just now. Please try again later.")
        today = (await db.execute(select(func.count()).select_from(MotherOtp).where(
            MotherOtp.created_at > _now() - timedelta(days=1)))).scalar_one()
        if today >= s.sms_codes_per_day:
            log.error("the limit of %s sign-in codes a day is reached (CARELINE_SMS_CODES_PER_DAY)", s.sms_codes_per_day)
            raise HTTPException(503, "We cannot send more codes today. Please try again tomorrow.")
        lost = (await db.execute(select(MotherOtp.code_hash, MotherOtp.attempts).where(
            MotherOtp.phone_index == idx, MotherOtp.created_at > _now() - timedelta(minutes=15))
            .order_by(MotherOtp.created_at.desc()).limit(1))).first()
        try:
            kept = await sms.send_code(phone, lost.code_hash if lost and not lost.attempts else None)  # she never typed the last one
        except sms.SmsError as e:
            if e.code == sms.STILL_GOOD:
                raise HTTPException(429, "We sent a code to this phone a moment ago. Wait a minute, then ask for a new one.") from None
            if e.code in sms.TOO_MANY:
                raise HTTPException(429, "This phone was sent too many codes. Wait ten minutes, then try again.") from None
            if e.code in sms.NOT_THIS_NUMBER:
                raise HTTPException(503, "Your number is fine, but we cannot send an SMS to it yet. That is our fault, not yours.") from None
            raise HTTPException(502, "We could not send an SMS to this number. Check the number and try again.") from None
    if not demo:  # several people may try the same demo number at once, all with the same code
        await db.execute(update(MotherOtp).where(MotherOtp.phone_index == idx, MotherOtp.consumed_at.is_(None))
                         .values(consumed_at=_now()))
    else:
        code = s.demo_code or new_otp()
        kept = hash_token(code)
    db.add(MotherOtp(phone_index=idx, code_hash=kept,
                     expires_at=_now() + timedelta(minutes=s.otp_ttl_minutes)))
    out = {"by_sms": not demo, "message": "This is a demo number, so no SMS is sent. Type the demo code." if demo else
           "We sent a 6-digit code to your phone by SMS."}
    return out | ({"dev_code": code} if demo and not s.is_prod and not s.demo_code else {})


async def check(db: AsyncSession, request: Request, response: Response, portal: str, phone: str, code: str) -> dict:
    """Signs in, or says that this number has no account yet and gives the proof to make one."""
    idx = phone_index(phone)
    limiter.check(f"otp-verify-ip:{client_ip(request)}", 20, 600)
    limiter.check(f"otp-verify-phone:{idx}", MANY if sms.is_demo_number(phone) else 6, 900)
    # Count the attempt atomically in its own transaction, so it sticks even when we reject.
    async with transaction(TenantContext(scope="auth")) as tx:
        row = (await tx.execute(text("""
            UPDATE mother_otps SET attempts = attempts + 1
            WHERE phone_index = :i AND consumed_at IS NULL AND expires_at > now() AND attempts < :tries
            RETURNING id, code_hash"""), {"i": idx, "tries": TRIES})).first()
    if row is None:
        raise HTTPException(400, "This code has expired or was tried too often. Ask for a new one.")
    if sms.by_service(row.code_hash):
        try:
            ok = await sms.code_is_right(row.code_hash, phone, code)
        except sms.SmsError as e:
            log.error("a sign-in code could not be checked: %s", e)
            raise HTTPException(503, "We could not check the code just now. Try again in a minute.") from None
    else:
        ok = constant_time_equals(row.code_hash, hash_token(code))
    if not ok:
        raise HTTPException(400, "This code is not right. Look at the SMS again.")
    if (await db.execute(update(MotherOtp).where(MotherOtp.id == row.id, MotherOtp.consumed_at.is_(None))
                         .values(consumed_at=_now()))).rowcount != 1:
        raise HTTPException(400, "This code was already used. Ask for a new one.")
    if not await is_known(db, portal, idx):
        if portal == "family":
            raise HTTPException(404, "No mother has given this number as her contact yet. Ask her to add you, then sign in again.")
        return {"ok": True, "account": False, "proof": _proof(idx, int(time.time()) + PROOF_LASTS)}
    if portal == "mother" and not sms.is_demo_number(phone):
        await _it_is_her_phone(db, idx)
    if portal == "family":
        await db.execute(text("SELECT family_joined(:i)"), {"i": idx})
    await open_session(db, request, response, portal, idx)
    return {"ok": True, "account": True}


async def open_session(db: AsyncSession, request: Request, response: Response, portal: str, idx: str) -> None:
    await create_session(db, response, request, portal=portal, mother_index=idx, mfa_verified=True)
    await audit.record(db, f"{portal}.login", actor_type=portal, actor_id="", ip=client_ip(request))


async def _it_is_her_phone(db: AsyncSession, idx: str) -> None:
    """She typed the code that came to it, so no nurse has to ring the number any more to check it."""
    for patient_id, hospital_id in (await db.execute(text("SELECT patient_id, hospital_id FROM voice_find_patients(:i)"), {"i": idx})).all():
        async with at_hospital(db, hospital_id):
            await db.execute(update(Patient).where(Patient.id == patient_id, Patient.phone_checked_at.is_(None))
                             .values(phone_checked_at=_now()))
