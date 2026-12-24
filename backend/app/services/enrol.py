"""How a mother joins CareLine: she makes her own account, or her clinic registers her. And what starts with her pregnancy: the
visits WHO recommends and CareLine's check-in calls."""

from __future__ import annotations

import secrets
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, Request
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..crypto import phone_index
from ..db import at_hospital
from ..models import Appointment, Consent, EmergencyContact, FollowUp, Hospital, Patient, Pregnancy
from ..rules import pregnancy as preg
from ..rules.pregnancy import PNC_DAYS
from ..schemas import PregnancyIn, SignUpIn
from ..security import client_ip
from . import appointments as visits
from . import audit, sign_in, sms
from .appointments import LAGOS
from .consent import latest_consent


def _today() -> date:
    return datetime.now(LAGOS).date()


# --- her own account --------------------------------------------------------------------------------------------------

async def clinics(db: AsyncSession) -> list[dict]:
    rows = (await db.execute(select(Hospital).where(Hospital.status == "approved").order_by(Hospital.name))).scalars()
    return [{"id": str(h.id), "name": h.name, "area": ", ".join(x for x in (h.lga, h.state) if x)} for h in rows]


async def sign_up(db: AsyncSession, request: Request, body: SignUpIn) -> str:
    """Her phone is already proven (services/sign_in.py). Returns her phone index, with which she is signed in."""
    if not sign_in.proves(body.proof, body.phone):
        raise HTTPException(400, "It took too long. Ask for a new code and try again.")
    idx = phone_index(body.phone)
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:i))"), {"i": idx})  # two taps on the button, one account
    if await sign_in.is_known(db, "mother", idx):
        return idx
    clinic = await db.get(Hospital, body.clinic_id)
    if clinic is None or clinic.status != "approved":
        raise HTTPException(422, "Please choose your clinic from the list.")
    async with at_hospital(db, clinic.id):
        language = "en" if "en" in clinic.languages else clinic.languages[0]
        pt = Patient(hospital_id=clinic.id, hospital_number=await _number(db), full_name=body.full_name, phone=body.phone,
                     phone_index=idx, language=language, self_registered=True,
                     phone_checked_at=None if sms.is_demo_number(body.phone) else datetime.now(timezone.utc))
        db.add(pt)
        await db.flush()
        db.add(EmergencyContact(hospital_id=clinic.id, patient_id=pt.id, name=body.contact.name, relationship=body.contact.relationship,
                                phone=body.contact.phone, phone_index=phone_index(body.contact.phone), language=language))
        for kind in ("data_processing", "automated_calls", "sms"):
            db.add(Consent(hospital_id=clinic.id, patient_id=pt.id, consent_type=kind, granted=True, method="portal"))
        await audit.record(db, "patient.signed_up", actor_type="mother", actor_id="", hospital_id=clinic.id, entity_type="patient",
                           entity_id=pt.id, ip=client_ip(request))
    return idx


async def _number(db: AsyncSession) -> str:
    """Until her clinic knows her, she has a number from CareLine."""
    while True:
        number = f"CL-{secrets.randbelow(1_000_000):06d}"
        if not (await db.execute(select(Patient.id).where(Patient.hospital_number == number))).first():
            return number


# --- her pregnancy ----------------------------------------------------------------------------------------------------

async def start(db: AsyncSession, pt: Patient, lmp: date, *, by: uuid.UUID | None = None, gravida: int | None = None,
                parity: int | None = None, checkins: bool = True) -> tuple[Pregnancy, int]:
    """The visits before the birth and, if she agreed to calls, a check-in in 2 days and one 2 days before each later visit."""
    today = _today()
    pg = Pregnancy(hospital_id=pt.hospital_id, patient_id=pt.id, lmp=lmp, edd=preg.edd_from_lmp(lmp), gravida=gravida, parity=parity)
    db.add(pg)
    await db.flush()
    appts = [Appointment(hospital_id=pt.hospital_id, patient_id=pt.id, pregnancy_id=pg.id, kind="anc", contact_number=n,
                         gestational_week=wk, scheduled_for=d) for n, wk, d in preg.anc_schedule(lmp, today)]
    db.add_all(appts)
    await db.flush()
    if not checkins:
        return pg, 0
    at = await visits.checkin_time(db, pt.hospital_id)
    first = today + timedelta(days=2)
    plan = [(first, None)] + [(a.scheduled_for - timedelta(days=2), a.id) for a in appts if a.scheduled_for - timedelta(days=2) >= first]
    if len(plan) > 1 and plan[1][0] == first:
        plan.pop(0)  # that visit's own reminder already falls on the first day
    for day, appt_id in plan:
        db.add(FollowUp(hospital_id=pt.hospital_id, patient_id=pt.id, call_type="checkin",
                        scheduled_at=datetime.combine(day, at, LAGOS), appointment_id=appt_id,
                        reason="Routine antenatal check-in", assigned_to=pt.assigned_to, created_by=by))
    await db.flush()
    return pg, len(plan)


async def born(db: AsyncSession, pt: Patient, pg: Pregnancy, day: date, *, by: uuid.UUID | None = None) -> None:
    """Postnatal care from here: the visits and calls before the birth end, those after it start."""
    pg.status, pg.delivery_date = "delivered", day
    for a in (await db.execute(select(Appointment).where(Appointment.pregnancy_id == pg.id, Appointment.kind == "anc",
                                                         Appointment.status == "scheduled"))).scalars():
        a.status = "cancelled"
    for fu in (await db.execute(select(FollowUp).where(FollowUp.patient_id == pt.id, FollowUp.status == "scheduled",
                                                       FollowUp.call_type == "checkin"))).scalars():
        fu.status, fu.last_error = "cancelled", "delivered"
    calls_ok = await latest_consent(db, pt.id, "automated_calls")
    at = await visits.checkin_time(db, pt.hospital_id)
    for i, days in enumerate(PNC_DAYS, start=1):
        d = day + timedelta(days=days)
        if d >= _today():
            visit = Appointment(hospital_id=pt.hospital_id, patient_id=pt.id, pregnancy_id=pg.id, kind="pnc", contact_number=i, scheduled_for=d)
            db.add(visit)
            if calls_ok:
                await db.flush()
                db.add(FollowUp(hospital_id=pt.hospital_id, patient_id=pt.id, call_type="checkin",
                                scheduled_at=datetime.combine(d, at, LAGOS), reason="Postnatal check-in",
                                appointment_id=visit.id, assigned_to=pt.assigned_to, created_by=by))


async def tell(db: AsyncSession, pt: Patient, body: PregnancyIn, *, by: uuid.UUID | None = None) -> Pregnancy:
    """For a mother who signed up herself: the one date that everything else follows from, from her or from her nurse."""
    if (await db.execute(select(Pregnancy.id).where(Pregnancy.patient_id == pt.id))).first():
        raise HTTPException(409, "Her pregnancy is already recorded")
    today = _today()
    if body.kind == "born":
        if not today - timedelta(days=365) <= body.day <= today:
            raise HTTPException(422, "Choose the day your baby was born, within the last year.")
        pg = Pregnancy(hospital_id=pt.hospital_id, patient_id=pt.id, lmp=body.day - timedelta(days=280), edd=body.day)
        db.add(pg)
        await db.flush()
        await born(db, pt, pg, body.day, by=by)
        return pg
    lmp = body.day if body.kind == "period" else body.day - timedelta(days=280)
    try:
        preg.validate_lmp(lmp, today)
    except ValueError:
        raise HTTPException(422, "This date cannot be right. Please check it.") from None
    return (await start(db, pt, lmp, by=by, checkins=await latest_consent(db, pt.id, "automated_calls")))[0]
