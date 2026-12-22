"""Clinic visits and the check-in call that reminds about each one. Every function
runs inside the caller's tenant context, so it only sees that facility's rows."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Appointment, FollowUp, Hospital, Patient
from .scheduler import latest_consent

LAGOS = timezone(timedelta(hours=1))  # West Africa Time, no DST

_REMINDER = {"scheduled": "queued", "dispatching": "queued", "in_progress": "queued", "completed": "sent",
             "no_answer": "failed", "failed": "failed", "blocked": "failed"}


def hhmm(t: time | None) -> str | None:
    return t.strftime("%H:%M") if t else None


async def checkin_time(db: AsyncSession, hospital_id: uuid.UUID) -> time:
    return (await db.get(Hospital, hospital_id)).checkin_time


def reminder_day(visit: date, now: datetime, at: time) -> date | None:
    """Two days before the visit, or the next day that still falls before it. None if it is too late."""
    earliest = now.date() if now.time() < at else now.date() + timedelta(days=1)
    day = max(visit - timedelta(days=2), earliest)
    return day if day < visit else None


def _select():
    latest = (select(FollowUp.appointment_id, FollowUp.status).ext(distinct_on(FollowUp.appointment_id))
              .where(FollowUp.appointment_id.is_not(None))
              .order_by(FollowUp.appointment_id, FollowUp.created_at.desc(), FollowUp.scheduled_at.desc()).subquery())
    return (select(Appointment, Patient.full_name, Patient.hospital_number, latest.c.status)
            .join(Patient, Patient.id == Appointment.patient_id)
            .outerjoin(latest, latest.c.appointment_id == Appointment.id))


def _row(a: Appointment, name: str, number: str, reminder: str | None) -> dict:
    return {"id": str(a.id), "patient_id": str(a.patient_id), "patient_name": name, "hospital_number": number,
            "kind": a.kind, "contact_number": a.contact_number, "gestational_week": a.gestational_week,
            "date": a.scheduled_for, "time": hhmm(a.scheduled_time), "status": a.status,
            "reminder_status": _REMINDER.get(reminder or "", "none")}


async def list_between(db: AsyncSession, start: date, end: date, status: str = "") -> list[dict]:
    stmt = _select().where(Appointment.scheduled_for.between(start, end))
    if status:
        stmt = stmt.where(Appointment.status == status)
    stmt = stmt.order_by(Appointment.scheduled_for, Appointment.scheduled_time.nulls_last(), Patient.full_name)
    return [_row(*r) for r in (await db.execute(stmt.limit(2000))).all()]


async def one(db: AsyncSession, appointment_id: uuid.UUID) -> dict:
    return _row(*(await db.execute(_select().where(Appointment.id == appointment_id))).one())


async def _waiting_reminders(db: AsyncSession, a: Appointment) -> list[FollowUp]:
    return list((await db.execute(select(FollowUp).where(FollowUp.appointment_id == a.id, FollowUp.status == "scheduled")
                                  .order_by(FollowUp.scheduled_at).with_for_update())).scalars())


async def cancel_reminder(db: AsyncSession, a: Appointment, why: str) -> None:
    for fu in await _waiting_reminders(db, a):
        fu.status, fu.last_error = "cancelled", why


async def move_reminder(db: AsyncSession, a: Appointment, *, created_by: uuid.UUID | None) -> None:
    """Move the visit's reminder call with it. If that call was already made, book a new one."""
    at = await checkin_time(db, a.hospital_id)
    day = reminder_day(a.scheduled_for, datetime.now(LAGOS), at)
    if day is None:
        await cancel_reminder(db, a, "visit is too soon for a reminder")
        return
    when = datetime.combine(day, at, LAGOS)
    waiting = await _waiting_reminders(db, a)
    if waiting:
        waiting[0].scheduled_at = when
        for extra in waiting[1:]:
            extra.status, extra.last_error = "cancelled", "duplicate reminder"
        return
    patient = await db.get(Patient, a.patient_id)
    if patient.status == "active" and await latest_consent(db, patient.id, "automated_calls"):
        db.add(FollowUp(hospital_id=a.hospital_id, patient_id=a.patient_id, call_type="checkin", scheduled_at=when,
                        appointment_id=a.id, assigned_to=patient.assigned_to, created_by=created_by,
                        reason="Routine antenatal check-in" if a.kind == "anc" else "Postnatal check-in"))
