"""Optional mother portal: sign in with a one-time code sent to her phone, then
see her own pregnancy, appointments and calls. Mothers who never use it still get
every CareLine service by ordinary phone calls."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..crypto import constant_time_equals, hash_token, new_otp, phone_index
from ..db import TenantContext, get_db, transaction
from ..models import Appointment, Assessment, Call, Hospital, MotherOtp, Patient, Pregnancy
from ..rules.pregnancy import gestational_weeks
from ..schemas import OtpRequestIn, OtpVerifyIn
from ..security import Principal, client_ip, create_session, limiter, mother
from ..services import audit
from ..services.clinical import patient_facing_summary

router = APIRouter(prefix="/api/v1/mother", tags=["mother"])
log = logging.getLogger("careline.mother")

EMERGENCY_GUIDANCE = [
    "Go to the hospital NOW, or call 112, if you have: bleeding, fits, fainting, severe headache with blurred vision, "
    "difficulty breathing, severe belly pain, fever, your water breaking, or your baby moving less or not at all.",
    "You can call the CareLine number at any time. It answers at once.",
    "Keep your clinic card and your clinic's phone number with you.",
]


@router.post("/otp/request", status_code=202)
async def request_otp(body: OtpRequestIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Always answers the same way, so it never reveals whether a number is registered."""
    idx = phone_index(body.phone)
    limiter.check(f"otp-ip:{client_ip(request)}", 10, 600)
    limiter.check(f"otp-phone:{idx}", 3, 600)
    out = {"message": "If this number is registered with a CareLine facility, a code has been sent."}
    if (await db.execute(text("SELECT mother_record_count(:i)"), {"i": idx})).scalar_one() == 0:
        return out
    await db.execute(update(MotherOtp).where(MotherOtp.phone_index == idx, MotherOtp.consumed_at.is_(None))
                     .values(consumed_at=datetime.now(timezone.utc)))
    code = new_otp()
    db.add(MotherOtp(phone_index=idx, code_hash=hash_token(code),
                     expires_at=datetime.now(timezone.utc) + timedelta(minutes=get_settings().otp_ttl_minutes)))
    # SMS delivery is Level 2. Until a provider is configured, dev/test show the code; prod never does.
    if get_settings().env in ("dev", "test"):
        log.warning("DEV ONLY: mother OTP for %s***: %s", body.phone[:7], code)
        out["dev_code"] = code
    return out


@router.post("/otp/verify")
async def verify_otp(body: OtpVerifyIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    idx = phone_index(body.phone)
    limiter.check(f"otp-verify-ip:{client_ip(request)}", 20, 600)
    # Count the attempt atomically in its own transaction, so it sticks even when we reject.
    async with transaction(TenantContext(scope="auth")) as tx:
        row = (await tx.execute(text("""
            UPDATE mother_otps SET attempts = attempts + 1
            WHERE id = (SELECT id FROM mother_otps WHERE phone_index = :i AND consumed_at IS NULL
                        AND expires_at > now() ORDER BY created_at DESC LIMIT 1)
              AND attempts < 5
            RETURNING id, code_hash"""), {"i": idx})).first()
    if row is None:
        raise HTTPException(400, "Code expired or too many attempts. Request a new one.")
    if not constant_time_equals(row.code_hash, hash_token(body.code)):
        raise HTTPException(400, "Wrong code")
    used = await db.execute(update(MotherOtp).where(MotherOtp.id == row.id, MotherOtp.consumed_at.is_(None))
                            .values(consumed_at=datetime.now(timezone.utc)))
    if used.rowcount != 1:
        raise HTTPException(400, "Code already used")
    await create_session(db, response, request, portal="mother", mother_index=idx, mfa_verified=True)
    await audit.record(db, "mother.login", actor_type="mother", actor_id="", ip=client_ip(request))
    return {"ok": True}


@router.get("/me")
async def me(p: Principal = Depends(mother), db: AsyncSession = Depends(get_db)):
    today = date.today()
    patients = (await db.execute(select(Patient))).scalars().all()  # RLS: only her own records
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
        call_rows = []
        for c in calls:
            if c.call_type == "family_alert":
                continue
            last = (await db.execute(select(Assessment.level).where(Assessment.call_id == c.id)
                                     .order_by(Assessment.created_at.desc()).limit(1))).scalar_one_or_none()
            call_rows.append({"date": c.created_at, "type": c.call_type, "status": c.status,
                              "summary": patient_facing_summary(last, h.name) if c.status == "completed" else
                              "Missed call. The clinic may try again." if c.status in ("no_answer", "failed") else
                              "Call in progress."})
        out.append({
            "first_name": pt.full_name.split()[0],
            "facility": {"name": h.name, "address": h.address, "phone": h.phone},
            "pregnancies": [{"edd": g.edd, "status": g.status, "delivery_date": g.delivery_date,
                             "weeks": gestational_weeks(g.lmp, today) if g.status == "active" else None,
                             "trimester": (1 if gestational_weeks(g.lmp, today) < 13 else 2
                                           if gestational_weeks(g.lmp, today) < 28 else 3) if g.status == "active" else None}
                            for g in pgs],
            "upcoming_appointments": [{"date": a.scheduled_for, "kind": a.kind, "contact_number": a.contact_number}
                                      for a in appts],
            "calls": call_rows,
        })
    return {"records": out, "emergency_guidance": EMERGENCY_GUIDANCE}
