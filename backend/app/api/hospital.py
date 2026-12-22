"""Hospital portal API. Every route runs with the hospital's tenant context set, so
row-level security confines every query to the signed-in user's facility."""

from __future__ import annotations

import json
import secrets
import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..crypto import hash_password, phone_index
from ..db import TenantContext, get_db, transaction
from ..models import (
    Alert,
    Appointment,
    Assessment,
    AuditLog,
    Call,
    Consent,
    EmergencyContact,
    FollowUp,
    Hospital,
    Membership,
    Notification,
    Patient,
    Pregnancy,
    SymptomObservation,
    User,
)
from ..rules import pregnancy as preg
from ..schemas import (
    AssignIn,
    ConsentChangeIn,
    DeliveryIn,
    FollowUpIn,
    PatientRegisterIn,
    PatientUpdateIn,
    ResolveIn,
    StaffIn,
    StaffUpdateIn,
)
from ..security import ROLE_PERMISSIONS, Principal, client_ip, hospital_user, require
from ..services import audit, scheduler
from ..services.scheduler import latest_consent

router = APIRouter(prefix="/api/v1/hospital", tags=["hospital"])

LAGOS = timezone(timedelta(hours=1))  # West Africa Time, no DST
CHECKIN_HOUR = time(10, 0, tzinfo=LAGOS)
PNC_DAYS = [1, 3, 10, 42]  # 24 h, day 3, days 7-14, week 6 (WHO postnatal contacts)


def _today() -> date:
    return datetime.now(LAGOS).date()


def mask_phone(phone: str | None) -> str:
    return f"{phone[:7]}***{phone[-3:]}" if phone and len(phone) > 10 else "***"


async def _audit(db, p: Principal, request: Request, action: str, entity_type: str, entity_id, **details):
    await audit.record(db, action, actor_type="user", actor_id=p.user_id, hospital_id=p.hospital_id,
                       entity_type=entity_type, entity_id=entity_id, ip=client_ip(request), details=details)


async def _patient_or_404(db: AsyncSession, patient_id: uuid.UUID) -> Patient:
    patient = await db.get(Patient, patient_id)  # RLS: another hospital's patient is simply not found
    if patient is None:
        raise HTTPException(404, "Patient not found")
    return patient


# --- dashboard --------------------------------------------------------------------------

@router.get("/dashboard")
async def dashboard(p: Principal = Depends(require("patients:read")), db: AsyncSession = Depends(get_db)):
    hospital = await db.get(Hospital, p.hospital_id)
    start = datetime.combine(_today(), time(0, tzinfo=LAGOS))

    async def count(stmt):
        return (await db.execute(stmt)).scalar_one()

    open_alerts = (await db.execute(select(Alert.severity, func.count()).where(Alert.status != "resolved")
                                    .group_by(Alert.severity))).all()
    recent = (await db.execute(select(Alert, Patient.full_name).outerjoin(Patient, Patient.id == Alert.patient_id)
                               .where(Alert.status != "resolved").order_by(Alert.created_at.desc()).limit(5))).all()
    return {
        "hospital": {"id": str(hospital.id), "name": hospital.name},
        "patients_active": await count(select(func.count()).select_from(Patient).where(Patient.status == "active")),
        "pregnancies_active": await count(select(func.count()).select_from(Pregnancy).where(Pregnancy.status == "active")),
        "open_alerts": {sev: n for sev, n in open_alerts},
        "follow_ups_due_today": await count(select(func.count()).select_from(FollowUp).where(
            FollowUp.status == "scheduled", FollowUp.scheduled_at < start + timedelta(days=1))),
        "calls_today": await count(select(func.count()).select_from(Call).where(Call.created_at >= start)),
        "recent_alerts": [_alert_row(a, name) for a, name in recent],
    }


# --- staff ---------------------------------------------------------------------------------

@router.get("/staff")
async def list_staff(p: Principal = Depends(hospital_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Membership, User).join(User, User.id == Membership.user_id)
                             .where(Membership.hospital_id == p.hospital_id).order_by(User.full_name))).all()
    return [{"user_id": str(u.id), "full_name": u.full_name, "email": u.email if p.can("staff:manage") else None,
             "role": m.role, "is_active": m.is_active and u.is_active, "mfa_enabled": u.mfa_enabled} for m, u in rows]


@router.post("/staff", status_code=201)
async def add_staff(body: StaffIn, request: Request, p: Principal = Depends(require("staff:manage")),
                    db: AsyncSession = Depends(get_db)):
    user = (await db.execute(select(User).where(func.lower(User.email) == body.email.lower()))).scalar_one_or_none()
    temp_password = None
    if user is None:
        temp_password = secrets.token_urlsafe(12) + "aA1!"
        user = User(email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(temp_password),
                    must_change_password=True)
        db.add(user)
        await db.flush()
    elif user.kind == "platform_admin":
        raise HTTPException(409, "Platform administrators cannot be facility staff")
    try:
        async with db.begin_nested():
            db.add(Membership(user_id=user.id, hospital_id=p.hospital_id, role=body.role))
    except IntegrityError:
        raise HTTPException(409, "This person is already on your staff") from None
    await _audit(db, p, request, "staff.added", "user", user.id, role=body.role)
    return {"user_id": str(user.id), "temporary_password": temp_password,
            "note": "Share the temporary password securely. It must be changed at first sign-in."
            if temp_password else "Existing CareLine user added to your facility."}


@router.patch("/staff/{user_id}")
async def update_staff(user_id: uuid.UUID, body: StaffUpdateIn, request: Request,
                       p: Principal = Depends(require("staff:manage")), db: AsyncSession = Depends(get_db)):
    if user_id == p.user_id:
        raise HTTPException(400, "You cannot change your own role or access")
    m = (await db.execute(select(Membership).where(Membership.user_id == user_id))).scalar_one_or_none()
    if m is None:
        raise HTTPException(404, "Staff member not found")
    if body.role:
        m.role = body.role
    if body.is_active is not None:
        m.is_active = body.is_active
    await _audit(db, p, request, "staff.updated", "user", user_id, role=m.role, is_active=m.is_active)
    return {"ok": True}


# --- patients --------------------------------------------------------------------------------

def _patient_row(pt: Patient, lmp: date | None, edd: date | None, pg_status: str | None) -> dict:
    row = {"id": str(pt.id), "hospital_number": pt.hospital_number, "full_name": pt.full_name,
           "phone": mask_phone(pt.phone), "language": pt.language, "status": pt.status}
    if lmp:
        row |= {"edd": edd.isoformat(), "pregnancy_status": pg_status,
                "gestational_weeks": preg.gestational_weeks(lmp, _today()) if pg_status == "active" else None}
    return row


@router.get("/patients")
async def list_patients(q: str = Query("", max_length=100), limit: int = Query(50, ge=1, le=200),
                        p: Principal = Depends(require("patients:read")), db: AsyncSession = Depends(get_db)):
    latest_pg = (select(Pregnancy).ext(distinct_on(Pregnancy.patient_id))
                 .order_by(Pregnancy.patient_id, Pregnancy.created_at.desc()).subquery())
    stmt = (select(Patient, latest_pg.c.lmp, latest_pg.c.edd, latest_pg.c.status.label("pg_status"))
            .outerjoin(latest_pg, latest_pg.c.patient_id == Patient.id))
    if q:
        conds = [Patient.full_name.ilike(f"%{q}%"), Patient.hospital_number.ilike(f"%{q}%")]
        try:
            conds.append(Patient.phone_index == phone_index(q))
        except ValueError:
            pass
        stmt = stmt.where(or_(*conds))
    rows = (await db.execute(stmt.order_by(Patient.created_at.desc()).limit(limit))).all()
    return [_patient_row(pt, lmp, edd, pg_status) for pt, lmp, edd, pg_status in rows]


def _followup_times(lmp: date, today: date) -> list[datetime]:
    """A check-in call 2 days before each upcoming ANC contact, plus one in 2 days' time."""
    times = [datetime.combine(today + timedelta(days=2), CHECKIN_HOUR)]
    for _, _, d in preg.anc_schedule(lmp, today):
        t = datetime.combine(d - timedelta(days=2), CHECKIN_HOUR)
        if t.date() > today + timedelta(days=2):
            times.append(t)
    return times


@router.post("/patients", status_code=201)
async def register_patient(body: PatientRegisterIn, request: Request,
                           p: Principal = Depends(require("patients:write")), db: AsyncSession = Depends(get_db)):
    today = _today()
    try:
        preg.validate_lmp(body.lmp, today)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    if (await db.execute(select(Patient.id).where(Patient.hospital_number == body.hospital_number))).first():
        raise HTTPException(409, "A patient with this hospital number already exists")

    pt = Patient(hospital_id=p.hospital_id, hospital_number=body.hospital_number, full_name=body.full_name,
                 phone=body.phone, phone_index=phone_index(body.phone), date_of_birth=body.date_of_birth,
                 language=body.language, address=body.address or None, landmark=body.landmark or None,
                 created_by=p.user_id)
    db.add(pt)
    await db.flush()
    pg = Pregnancy(hospital_id=p.hospital_id, patient_id=pt.id, lmp=body.lmp, edd=preg.edd_from_lmp(body.lmp),
                   gravida=body.gravida, parity=body.parity)
    db.add(pg)
    await db.flush()
    for n, wk, d in preg.anc_schedule(body.lmp, today):
        db.add(Appointment(hospital_id=p.hospital_id, patient_id=pt.id, pregnancy_id=pg.id, kind="anc",
                           contact_number=n, gestational_week=wk, scheduled_for=d))
    c = body.consent
    for ctype, granted in [("data_processing", c.data_processing), ("automated_calls", c.automated_calls),
                           ("sms", c.sms), ("call_recording", c.call_recording)]:
        db.add(Consent(hospital_id=p.hospital_id, patient_id=pt.id, consent_type=ctype, granted=granted,
                       method=c.method, recorded_by=p.user_id))
    if body.emergency_contact:
        ec = body.emergency_contact
        db.add(EmergencyContact(hospital_id=p.hospital_id, patient_id=pt.id, name=ec.name,
                                relationship=ec.relationship, phone=ec.phone, language=ec.language))
    scheduled = 0
    if body.auto_schedule_checkins and c.automated_calls:
        for t in _followup_times(body.lmp, today):
            db.add(FollowUp(hospital_id=p.hospital_id, patient_id=pt.id, call_type="checkin", scheduled_at=t,
                            reason="Routine antenatal check-in", created_by=p.user_id))
            scheduled += 1
    await db.flush()
    await _audit(db, p, request, "patient.registered", "patient", pt.id, follow_ups=scheduled)
    return {"id": str(pt.id), "edd": pg.edd.isoformat(),
            "gestational_weeks": preg.gestational_weeks(body.lmp, today), "follow_ups_scheduled": scheduled}


@router.get("/patients/{patient_id}")
async def get_patient(patient_id: uuid.UUID, request: Request, p: Principal = Depends(require("patients:read")),
                      db: AsyncSession = Depends(get_db)):
    pt = await _patient_or_404(db, patient_id)
    pgs = (await db.execute(select(Pregnancy).where(Pregnancy.patient_id == pt.id)
                            .order_by(Pregnancy.created_at.desc()))).scalars().all()
    contacts = (await db.execute(select(EmergencyContact).where(EmergencyContact.patient_id == pt.id))).scalars().all()
    consents = (await db.execute(select(Consent).where(Consent.patient_id == pt.id)
                                 .order_by(Consent.recorded_at))).scalars().all()
    appts = (await db.execute(select(Appointment).where(Appointment.patient_id == pt.id)
                              .order_by(Appointment.scheduled_for))).scalars().all()
    fus = (await db.execute(select(FollowUp).where(FollowUp.patient_id == pt.id)
                            .order_by(FollowUp.scheduled_at))).scalars().all()
    calls = (await db.execute(select(Call).where(Call.patient_id == pt.id).order_by(Call.created_at.desc()))).scalars().all()
    alerts = (await db.execute(select(Alert).where(Alert.patient_id == pt.id).order_by(Alert.created_at.desc()))).scalars().all()
    current_consent: dict[str, bool] = {}
    for c in consents:
        current_consent[c.consent_type] = c.granted
    await _audit(db, p, request, "patient.viewed", "patient", pt.id)

    timeline = [{"at": pt.created_at, "kind": "registered", "text": "Registered at the facility"}]
    timeline += [{"at": c.recorded_at, "kind": "consent", "text": f"Consent {c.consent_type}: {'granted' if c.granted else 'withdrawn/declined'} ({c.method})"} for c in consents]
    timeline += [{"at": c.created_at, "kind": "call", "text": f"{c.call_type} call ({c.direction}): {c.status}", "call_id": str(c.id)} for c in calls]
    timeline += [{"at": a.created_at, "kind": "alert", "text": f"{a.severity.upper()} alert: {'; '.join(a.explanation)}", "alert_id": str(a.id)} for a in alerts]
    timeline += [{"at": a.resolved_at, "kind": "resolution", "text": f"Alert resolved: {a.resolution_action}", "alert_id": str(a.id)} for a in alerts if a.resolved_at]
    timeline.sort(key=lambda e: e["at"], reverse=True)

    return {
        "patient": {"id": str(pt.id), "hospital_number": pt.hospital_number, "full_name": pt.full_name,
                    "phone": pt.phone, "date_of_birth": pt.date_of_birth, "language": pt.language,
                    "address": pt.address, "landmark": pt.landmark, "status": pt.status},
        "pregnancies": [{"id": str(g.id), "lmp": g.lmp, "edd": g.edd, "status": g.status, "gravida": g.gravida,
                         "parity": g.parity, "delivery_date": g.delivery_date,
                         "gestational_weeks": preg.gestational_weeks(g.lmp, _today()) if g.status == "active" else None}
                        for g in pgs],
        "emergency_contacts": [{"name": c.name, "relationship": c.relationship, "phone": c.phone,
                                "language": c.language} for c in contacts],
        "consent": current_consent,
        "appointments": [{"id": str(a.id), "kind": a.kind, "contact_number": a.contact_number,
                          "gestational_week": a.gestational_week, "date": a.scheduled_for, "status": a.status}
                         for a in appts],
        "follow_ups": [_followup_row(f) for f in fus],
        "calls": [_call_row(c) for c in calls],
        "alerts": [_alert_row(a) for a in alerts],
        "timeline": timeline,
    }


@router.patch("/patients/{patient_id}")
async def update_patient(patient_id: uuid.UUID, body: PatientUpdateIn, request: Request,
                         p: Principal = Depends(require("patients:write")), db: AsyncSession = Depends(get_db)):
    pt = await _patient_or_404(db, patient_id)
    changed = []
    for field in ("full_name", "language", "address", "landmark", "status"):
        v = getattr(body, field)
        if v is not None:
            setattr(pt, field, v)
            changed.append(field)
    if body.phone:
        pt.phone, pt.phone_index = body.phone, phone_index(body.phone)
        changed.append("phone")
    await _audit(db, p, request, "patient.updated", "patient", pt.id, fields=changed)
    return {"ok": True, "changed": changed}


@router.post("/patients/{patient_id}/consents", status_code=201)
async def change_consent(patient_id: uuid.UUID, body: ConsentChangeIn, request: Request,
                         p: Principal = Depends(require("patients:write")), db: AsyncSession = Depends(get_db)):
    pt = await _patient_or_404(db, patient_id)
    db.add(Consent(hospital_id=p.hospital_id, patient_id=pt.id, consent_type=body.consent_type,
                   granted=body.granted, method=body.method, recorded_by=p.user_id))
    cancelled = 0
    if body.consent_type == "automated_calls" and not body.granted:
        for fu in (await db.execute(select(FollowUp).where(FollowUp.patient_id == pt.id, FollowUp.call_type == "checkin",
                                                           FollowUp.status == "scheduled"))).scalars():
            fu.status, fu.last_error = "cancelled", "consent withdrawn"
            cancelled += 1
    await _audit(db, p, request, "consent.changed", "patient", pt.id, consent_type=body.consent_type,
                 granted=body.granted, follow_ups_cancelled=cancelled)
    return {"ok": True, "follow_ups_cancelled": cancelled}


@router.post("/patients/{patient_id}/delivery")
async def record_delivery(patient_id: uuid.UUID, body: DeliveryIn, request: Request,
                          p: Principal = Depends(require("patients:write")), db: AsyncSession = Depends(get_db)):
    """Switch to postnatal care: close ANC, schedule WHO postnatal contacts and check-in calls."""
    pt = await _patient_or_404(db, patient_id)
    if body.delivery_date > _today():
        raise HTTPException(422, "Delivery date cannot be in the future")
    pg = (await db.execute(select(Pregnancy).where(Pregnancy.patient_id == pt.id, Pregnancy.status == "active")
                           .order_by(Pregnancy.created_at.desc()))).scalars().first()
    if pg is None:
        raise HTTPException(409, "No active pregnancy")
    pg.status, pg.delivery_date = "delivered", body.delivery_date
    for a in (await db.execute(select(Appointment).where(Appointment.pregnancy_id == pg.id, Appointment.kind == "anc",
                                                         Appointment.status == "scheduled"))).scalars():
        a.status = "cancelled"
    for fu in (await db.execute(select(FollowUp).where(FollowUp.patient_id == pt.id, FollowUp.status == "scheduled",
                                                       FollowUp.call_type == "checkin"))).scalars():
        fu.status, fu.last_error = "cancelled", "delivered"
    calls_ok = await latest_consent(db, pt.id, "automated_calls")
    for i, days in enumerate(PNC_DAYS, start=1):
        d = body.delivery_date + timedelta(days=days)
        if d >= _today():
            db.add(Appointment(hospital_id=p.hospital_id, patient_id=pt.id, pregnancy_id=pg.id, kind="pnc",
                               contact_number=i, scheduled_for=d))
            if calls_ok:
                db.add(FollowUp(hospital_id=p.hospital_id, patient_id=pt.id, call_type="checkin",
                                scheduled_at=datetime.combine(d, CHECKIN_HOUR), reason="Postnatal check-in",
                                created_by=p.user_id))
    await _audit(db, p, request, "pregnancy.delivered", "patient", pt.id)
    return {"ok": True}


# --- follow-ups and calls --------------------------------------------------------------------------

def _followup_row(f: FollowUp, name: str | None = None) -> dict:
    return {"id": str(f.id), "patient_id": str(f.patient_id), "patient_name": name, "call_type": f.call_type,
            "scheduled_at": f.scheduled_at, "status": f.status, "attempts": f.attempts, "reason": f.reason,
            "last_error": f.last_error}


def _call_row(c: Call, name: str | None = None) -> dict:
    return {"id": str(c.id), "patient_id": str(c.patient_id) if c.patient_id else None, "patient_name": name,
            "direction": c.direction, "call_type": c.call_type, "status": c.status, "provider": c.provider,
            "outcome": c.outcome, "created_at": c.created_at, "started_at": c.started_at, "ended_at": c.ended_at}


@router.get("/follow-ups")
async def list_follow_ups(status: str = Query("", max_length=20), p: Principal = Depends(require("patients:read")),
                          db: AsyncSession = Depends(get_db)):
    stmt = select(FollowUp, Patient.full_name).join(Patient, Patient.id == FollowUp.patient_id)
    if status:
        stmt = stmt.where(FollowUp.status == status)
    rows = (await db.execute(stmt.order_by(FollowUp.scheduled_at).limit(200))).all()
    return [_followup_row(f, n) for f, n in rows]


async def _schedule(db, p, request, patient_id, at: datetime, reason: str) -> FollowUp:
    pt = await _patient_or_404(db, patient_id)
    if pt.status != "active":
        raise HTTPException(409, "Patient is not active")
    if not await latest_consent(db, pt.id, "automated_calls"):
        raise HTTPException(409, "The patient has not consented to automated calls")
    fu = FollowUp(hospital_id=p.hospital_id, patient_id=pt.id, call_type="checkin", scheduled_at=at,
                  reason=reason or "Scheduled by staff", created_by=p.user_id)
    db.add(fu)
    await db.flush()
    await _audit(db, p, request, "follow_up.scheduled", "follow_up", fu.id, patient_id=str(pt.id))
    return fu


@router.post("/patients/{patient_id}/follow-ups", status_code=201)
async def schedule_follow_up(patient_id: uuid.UUID, body: FollowUpIn, request: Request,
                             p: Principal = Depends(require("followups:write")), db: AsyncSession = Depends(get_db)):
    at = body.scheduled_at if body.scheduled_at.tzinfo else body.scheduled_at.replace(tzinfo=LAGOS)
    if at < datetime.now(timezone.utc) - timedelta(minutes=5):
        raise HTTPException(422, "Choose a time in the future")
    fu = await _schedule(db, p, request, patient_id, at, body.reason)
    return _followup_row(fu)


@router.post("/patients/{patient_id}/call-now", status_code=201)
async def call_now(patient_id: uuid.UUID, request: Request, p: Principal = Depends(require("followups:write"))):
    # The follow-up is committed in its own transaction first, so the scheduler (which takes the
    # audit lock in its own transactions) can claim it right away. Doing this from the request's
    # transaction, or from a background task that runs before that transaction ends, deadlocks.
    async with transaction(TenantContext(hospital_id=p.hospital_id)) as db:
        fu = await _schedule(db, p, request, patient_id, datetime.now(timezone.utc), "Call now (staff request)")
        row = _followup_row(fu)
    await scheduler.run_once()
    return row


@router.post("/follow-ups/{follow_up_id}/cancel")
async def cancel_follow_up(follow_up_id: uuid.UUID, request: Request,
                           p: Principal = Depends(require("followups:write")), db: AsyncSession = Depends(get_db)):
    fu = await db.get(FollowUp, follow_up_id)
    if fu is None:
        raise HTTPException(404, "Follow-up not found")
    if fu.status != "scheduled":
        raise HTTPException(409, f"Cannot cancel a follow-up that is {fu.status}")
    fu.status = "cancelled"
    await _audit(db, p, request, "follow_up.cancelled", "follow_up", fu.id)
    return {"ok": True}


@router.get("/calls")
async def list_calls(p: Principal = Depends(require("calls:read")), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Call, Patient.full_name).outerjoin(Patient, Patient.id == Call.patient_id)
                             .order_by(Call.created_at.desc()).limit(200))).all()
    return [_call_row(c, n) for c, n in rows]


@router.get("/calls/{call_id}")
async def get_call(call_id: uuid.UUID, request: Request, p: Principal = Depends(require("calls:read")),
                   db: AsyncSession = Depends(get_db)):
    call = await db.get(Call, call_id)
    if call is None:
        raise HTTPException(404, "Call not found")
    symptoms = (await db.execute(select(SymptomObservation).where(SymptomObservation.call_id == call.id)
                                 .order_by(SymptomObservation.created_at))).scalars().all()
    assessments = (await db.execute(select(Assessment).where(Assessment.call_id == call.id)
                                    .order_by(Assessment.created_at))).scalars().all()
    patient = await db.get(Patient, call.patient_id) if call.patient_id else None
    await _audit(db, p, request, "call.viewed", "call", call.id)
    return {
        **_call_row(call, patient.full_name if patient else None),
        "caller_phone": call.caller_phone, "language": call.language, "summary": call.summary,
        "transcript": json.loads(call.transcript) if call.transcript else [],
        "location": call.location, "location_matched": call.location_matched,
        "symptoms": [{"code": s.code, "present": s.present, "confidence": s.confidence,
                      "patient_words": s.patient_words, "at": s.created_at} for s in symptoms],
        "assessments": [{"level": a.level, "rules_version": a.rules_version, "matched_rules": a.matched_rules,
                         "explanation": a.explanation, "clarify": a.clarify, "at": a.created_at} for a in assessments],
    }


# --- alerts ----------------------------------------------------------------------------------------

def _alert_row(a: Alert, name: str | None = None) -> dict:
    return {"id": str(a.id), "patient_id": str(a.patient_id) if a.patient_id else None, "patient_name": name,
            "call_id": str(a.call_id), "severity": a.severity, "status": a.status, "explanation": a.explanation,
            "assigned_to": str(a.assigned_to) if a.assigned_to else None, "created_at": a.created_at,
            "acknowledged_at": a.acknowledged_at, "resolved_at": a.resolved_at,
            "resolution_action": a.resolution_action}


@router.get("/alerts")
async def list_alerts(status: str = Query("active", pattern="^(active|open|acknowledged|resolved|all)$"),
                      p: Principal = Depends(require("alerts:read")), db: AsyncSession = Depends(get_db)):
    stmt = select(Alert, Patient.full_name).outerjoin(Patient, Patient.id == Alert.patient_id)
    if status == "active":
        stmt = stmt.where(Alert.status != "resolved")
    elif status != "all":
        stmt = stmt.where(Alert.status == status)
    # Red first, then oldest first: the longest-waiting danger case is at the top.
    rows = (await db.execute(stmt.order_by((Alert.severity == "red").desc(), Alert.created_at).limit(200))).all()
    return [_alert_row(a, n) for a, n in rows]


async def _alert_or_404(db, alert_id) -> Alert:
    a = await db.get(Alert, alert_id, with_for_update=True)
    if a is None:
        raise HTTPException(404, "Alert not found")
    return a


@router.get("/alerts/{alert_id}")
async def get_alert(alert_id: uuid.UUID, request: Request, p: Principal = Depends(require("alerts:read")),
                    db: AsyncSession = Depends(get_db)):
    a = await db.get(Alert, alert_id)
    if a is None:
        raise HTTPException(404, "Alert not found")
    pt = await db.get(Patient, a.patient_id) if a.patient_id else None
    call = await db.get(Call, a.call_id)
    assessment = await db.get(Assessment, a.assessment_id)
    contact = None
    if pt:
        c = (await db.execute(select(EmergencyContact).where(EmergencyContact.patient_id == pt.id))).scalars().first()
        contact = {"name": c.name, "relationship": c.relationship, "phone": c.phone} if c else None
    notes = (await db.execute(select(Notification).where(Notification.alert_id == a.id))).scalars().all()
    await _audit(db, p, request, "alert.viewed", "alert", a.id)
    return {
        **_alert_row(a, pt.full_name if pt else None),
        "resolution_note": a.resolution_note,
        "patient": {"id": str(pt.id), "full_name": pt.full_name, "phone": pt.phone, "address": pt.address,
                    "landmark": pt.landmark, "hospital_number": pt.hospital_number} if pt else None,
        "emergency_contact": contact,
        "call": {"id": str(call.id), "call_type": call.call_type, "summary": call.summary, "location": call.location,
                 "caller_phone": call.caller_phone, "location_matched": call.location_matched},
        "assessment": {"level": assessment.level, "rules_version": assessment.rules_version,
                       "matched_rules": assessment.matched_rules, "explanation": assessment.explanation},
        "notifications": [{"channel": n.channel, "recipient": n.recipient, "status": n.status} for n in notes],
    }


@router.post("/alerts/{alert_id}/acknowledge")
async def acknowledge(alert_id: uuid.UUID, request: Request, p: Principal = Depends(require("alerts:act")),
                      db: AsyncSession = Depends(get_db)):
    a = await _alert_or_404(db, alert_id)
    if a.status != "open":
        raise HTTPException(409, f"Alert is already {a.status}")
    a.status, a.acknowledged_by, a.acknowledged_at = "acknowledged", p.user_id, datetime.now(timezone.utc)
    a.assigned_to = a.assigned_to or p.user_id
    await _audit(db, p, request, "alert.acknowledged", "alert", a.id)
    return _alert_row(a)


@router.post("/alerts/{alert_id}/assign")
async def assign(alert_id: uuid.UUID, body: AssignIn, request: Request, p: Principal = Depends(require("alerts:act")),
                 db: AsyncSession = Depends(get_db)):
    a = await _alert_or_404(db, alert_id)
    member = (await db.execute(select(Membership).where(Membership.user_id == body.user_id,
                                                        Membership.is_active.is_(True)))).scalar_one_or_none()
    if member is None or "alerts:act" not in ROLE_PERMISSIONS.get(member.role, set()):
        raise HTTPException(422, "That person cannot act on alerts at this facility")
    a.assigned_to = body.user_id
    await _audit(db, p, request, "alert.assigned", "alert", a.id, assigned_to=str(body.user_id))
    return _alert_row(a)


@router.post("/alerts/{alert_id}/resolve")
async def resolve(alert_id: uuid.UUID, body: ResolveIn, request: Request, p: Principal = Depends(require("alerts:act")),
                  db: AsyncSession = Depends(get_db)):
    a = await _alert_or_404(db, alert_id)
    if a.status == "resolved":
        raise HTTPException(409, "Alert is already resolved")
    t = datetime.now(timezone.utc)
    if a.status == "open":
        a.acknowledged_by, a.acknowledged_at = p.user_id, t
    a.status, a.resolved_by, a.resolved_at = "resolved", p.user_id, t
    a.resolution_action, a.resolution_note = body.action, body.note
    await _audit(db, p, request, "alert.resolved", "alert", a.id, resolution=body.action)
    return _alert_row(a)


# --- facility audit trail --------------------------------------------------------------------------

@router.get("/audit")
async def facility_audit(limit: int = Query(100, ge=1, le=500), p: Principal = Depends(require("audit:read")),
                         db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit))).scalars().all()
    return [{"at": r.at, "actor_type": r.actor_type, "actor_id": r.actor_id, "action": r.action,
             "entity_type": r.entity_type, "entity_id": r.entity_id, "details": r.details} for r in rows]


# --- reference data ---------------------------------------------------------------------------------

@router.get("/reference")
async def reference(p: Principal = Depends(hospital_user)):
    from typing import get_args

    from ..rules.engine import RULES_VERSION, SYMPTOM_CODES
    from ..schemas import ResolutionAction
    return {"symptom_codes": SYMPTOM_CODES, "resolution_actions": list(get_args(ResolutionAction)),
            "rules_version": RULES_VERSION, "permissions": sorted(ROLE_PERMISSIONS.get(p.role, set()))}
