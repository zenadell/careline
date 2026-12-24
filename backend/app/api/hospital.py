"""Hospital portal API. Every route runs with the hospital's tenant context set, so
row-level security confines every query to the signed-in user's facility."""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..crypto import hash_password, mask_phone, phone_index
from ..db import TenantContext, get_db, transaction
from ..models import (
    Alert,
    AlertNote,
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
    AlertNoteIn,
    AppointmentUpdateIn,
    AssignIn,
    ConsentChangeIn,
    DeliveryIn,
    FacilitySettingsIn,
    FollowUpIn,
    PatientRegisterIn,
    PatientUpdateIn,
    ResolveIn,
    SignInCodeIn,
    StaffIn,
    StaffUpdateIn,
)
from ..security import ROLE_PERMISSIONS, Principal, client_ip, hospital_user, new_password, require, reset_password
from ..services import appointments as visits
from ..services import audit, call_settings, case_report, clinical, reports, scheduler, sign_in, sms, voice_line
from ..services import help as getting_help
from ..services.consent import latest_consent
from ..services.telephony import on_her_screen

router = APIRouter(prefix="/api/v1/hospital", tags=["hospital"])

LAGOS = visits.LAGOS
PNC_DAYS = [1, 3, 10, 42]  # 24 h, day 3, days 7-14, week 6 (WHO postnatal contacts)


def _today() -> date:
    return datetime.now(LAGOS).date()


async def _audit(db, p: Principal, request: Request, action: str, entity_type: str, entity_id, **details):
    await audit.record(db, action, actor_type="user", actor_id=p.user_id, hospital_id=p.hospital_id,
                       entity_type=entity_type, entity_id=entity_id, ip=client_ip(request), details=details)


async def _patient_or_404(db: AsyncSession, patient_id: uuid.UUID) -> Patient:
    patient = await db.get(Patient, patient_id)  # RLS: another hospital's patient is simply not found
    if patient is None:
        raise HTTPException(404, "Patient not found")
    return patient


async def _check_assignee(db: AsyncSession, user_id: uuid.UUID, permission: str = "followups:write") -> None:
    """Work can only be assigned to an active colleague at this facility who is allowed to do it."""
    m = (await db.execute(select(Membership).join(User, User.id == Membership.user_id).where(
        Membership.user_id == user_id, Membership.is_active.is_(True), User.is_active.is_(True)))).scalar_one_or_none()
    if m is None or permission not in ROLE_PERMISSIONS.get(m.role, set()):
        raise HTTPException(422, "That person cannot be assigned patients or calls at this facility")


async def _check_language(db: AsyncSession, p: Principal, language: str) -> None:
    if language not in (await db.get(Hospital, p.hospital_id)).languages:
        raise HTTPException(422, "Your facility has turned this call language off. Choose another, or change it in Settings.")


async def _page(db: AsyncSession, response: Response, stmt, limit: int, offset: int) -> list:
    """One page of rows. The total goes in the X-Total-Count header, so the body stays a plain list."""
    total = (await db.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))).scalar_one()
    response.headers["X-Total-Count"] = str(total)
    return (await db.execute(stmt.limit(limit).offset(offset))).all()


# --- dashboard --------------------------------------------------------------------------

@router.get("/dashboard")
async def dashboard(p: Principal = Depends(require("patients:read")), db: AsyncSession = Depends(get_db, scope="function")):
    hospital = await db.get(Hospital, p.hospital_id)
    start = datetime.combine(_today(), time(0, tzinfo=LAGOS))

    async def count(stmt):
        return (await db.execute(stmt)).scalar_one()

    open_alerts = (await db.execute(select(Alert.severity, func.count()).where(Alert.status != "resolved")
                                    .group_by(Alert.severity))).all()
    recent = (await db.execute(_alert_select().where(Alert.status != "resolved")
                               .order_by(Alert.created_at.desc()).limit(5))).all()
    return {
        "hospital": {"id": str(hospital.id), "name": hospital.name},
        "patients_active": await count(select(func.count()).select_from(Patient).where(Patient.status == "active")),
        "pregnancies_active": await count(select(func.count()).select_from(Pregnancy).where(Pregnancy.status == "active")),
        "open_alerts": {sev: n for sev, n in open_alerts},
        "follow_ups_due_today": await count(select(func.count()).select_from(FollowUp).where(
            FollowUp.status == "scheduled", FollowUp.scheduled_at < start + timedelta(days=1))),
        "calls_today": await count(select(func.count()).select_from(Call).where(Call.created_at >= start)),
        "recent_alerts": [_alert_row(*r) for r in recent],
    }


# --- staff ---------------------------------------------------------------------------------

@router.get("/staff")
async def list_staff(p: Principal = Depends(hospital_user), db: AsyncSession = Depends(get_db, scope="function")):
    rows = (await db.execute(select(Membership, User).join(User, User.id == Membership.user_id)
                             .where(Membership.hospital_id == p.hospital_id).order_by(User.full_name))).all()
    return [{"user_id": str(u.id), "full_name": u.full_name, "email": u.email if p.can("staff:manage") else None,
             "role": m.role, "is_active": m.is_active and u.is_active, "mfa_enabled": u.mfa_enabled} for m, u in rows]


@router.post("/staff", status_code=201)
async def add_staff(body: StaffIn, request: Request, p: Principal = Depends(require("staff:manage")),
                    db: AsyncSession = Depends(get_db, scope="function")):
    user = (await db.execute(select(User).where(func.lower(User.email) == body.email.lower()))).scalar_one_or_none()
    temp_password = None
    if user is None:
        temp_password = new_password()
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
                       p: Principal = Depends(require("staff:manage")), db: AsyncSession = Depends(get_db, scope="function")):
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


@router.post("/staff/{user_id}/reset-password")
async def reset_staff_password(user_id: uuid.UUID, request: Request, p: Principal = Depends(require("staff:manage")),
                               db: AsyncSession = Depends(get_db, scope="function")):
    if user_id == p.user_id:
        raise HTTPException(400, "Change your own password from the sign-in page")
    if (await db.execute(select(Membership.id).where(Membership.user_id == user_id))).first() is None:
        raise HTTPException(404, "Staff member not found")
    # A new password opens every facility this person works at, so one facility may not hand it out alone.
    async with transaction(TenantContext(scope="auth")) as every:
        places = (await every.execute(select(func.count()).select_from(Membership)
                                      .where(Membership.user_id == user_id))).scalar_one()
    if places > 1:
        raise HTTPException(409, "This person also works at another facility. Ask the CareLine team to reset the password.")
    password = await reset_password(db, await db.get(User, user_id))
    await _audit(db, p, request, "staff.password_reset", "user", user_id)
    return {"temporary_password": password,
            "note": "Share the temporary password securely. It must be changed at the next sign-in."}


# --- patients --------------------------------------------------------------------------------

def _area(address: str | None) -> str | None:
    """Town only. Lists show many patients at once, so the full address stays on the (audited) profile."""
    parts = [x.strip() for x in (address or "").split(",") if x.strip()]
    return ", ".join(parts[1:][-2:]) or None


def _patient_row(pt: Patient, lmp: date | None, edd: date | None, pg_status: str | None) -> dict:
    row = {"id": str(pt.id), "hospital_number": pt.hospital_number, "full_name": pt.full_name,
           "phone": mask_phone(pt.phone), "language": pt.language, "status": pt.status,
           "age": preg.age_on(pt.date_of_birth, _today()), "area": _area(pt.address),
           "assigned_to": str(pt.assigned_to) if pt.assigned_to else None}
    if lmp:
        row |= {"edd": edd.isoformat(), "pregnancy_status": pg_status,
                "gestational_weeks": preg.gestational_weeks(lmp, _today()) if pg_status == "active" else None}
    return row


@router.get("/patients")
async def list_patients(q: str = Query("", max_length=100), limit: int = Query(50, ge=1, le=200),
                        p: Principal = Depends(require("patients:read")), db: AsyncSession = Depends(get_db, scope="function")):
    latest_pg = (select(Pregnancy).ext(distinct_on(Pregnancy.patient_id))
                 .order_by(Pregnancy.patient_id, Pregnancy.created_at.desc()).subquery())
    next_fu = (select(func.min(FollowUp.scheduled_at)).where(FollowUp.patient_id == Patient.id,
                                                             FollowUp.status == "scheduled").scalar_subquery())
    has_alert = exists().where(Alert.patient_id == Patient.id, Alert.status != "resolved")
    stmt = (select(Patient, latest_pg.c.lmp, latest_pg.c.edd, latest_pg.c.status.label("pg_status"),
                   next_fu.label("next_fu"), has_alert.label("has_alert"))
            .outerjoin(latest_pg, latest_pg.c.patient_id == Patient.id))
    if q:
        conds = [Patient.full_name.ilike(f"%{q}%"), Patient.hospital_number.ilike(f"%{q}%")]
        try:
            conds.append(Patient.phone_index == phone_index(q))
        except ValueError:
            pass
        stmt = stmt.where(or_(*conds))
    rows = (await db.execute(stmt.order_by(Patient.created_at.desc()).limit(limit))).all()
    return [_patient_row(pt, lmp, edd, pg_status) | {"next_follow_up_at": nxt, "open_alert": alert}
            for pt, lmp, edd, pg_status, nxt, alert in rows]


@router.post("/patients", status_code=201)
async def register_patient(body: PatientRegisterIn, request: Request,
                           p: Principal = Depends(require("patients:write")), db: AsyncSession = Depends(get_db, scope="function")):
    today = _today()
    try:
        preg.validate_lmp(body.lmp, today)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    if (await db.execute(select(Patient.id).where(Patient.hospital_number == body.hospital_number))).first():
        raise HTTPException(409, "A patient with this hospital number already exists")
    await _check_language(db, p, body.language)
    if body.assigned_to:
        await _check_assignee(db, body.assigned_to)

    pt = Patient(hospital_id=p.hospital_id, hospital_number=body.hospital_number, full_name=body.full_name,
                 phone=body.phone, phone_index=phone_index(body.phone), date_of_birth=body.date_of_birth,
                 language=body.language, address=body.address or None, landmark=body.landmark or None,
                 assigned_to=body.assigned_to, created_by=p.user_id)
    db.add(pt)
    await db.flush()
    pg = Pregnancy(hospital_id=p.hospital_id, patient_id=pt.id, lmp=body.lmp, edd=preg.edd_from_lmp(body.lmp),
                   gravida=body.gravida, parity=body.parity)
    db.add(pg)
    await db.flush()
    appts = [Appointment(hospital_id=p.hospital_id, patient_id=pt.id, pregnancy_id=pg.id, kind="anc",
                         contact_number=n, gestational_week=wk, scheduled_for=d)
             for n, wk, d in preg.anc_schedule(body.lmp, today)]
    db.add_all(appts)
    c = body.consent
    for ctype, granted in [("data_processing", c.data_processing), ("automated_calls", c.automated_calls),
                           ("sms", c.sms), ("call_recording", c.call_recording)]:
        db.add(Consent(hospital_id=p.hospital_id, patient_id=pt.id, consent_type=ctype, granted=granted,
                       method=c.method, recorded_by=p.user_id))
    if body.emergency_contact:
        ec = body.emergency_contact
        db.add(EmergencyContact(hospital_id=p.hospital_id, patient_id=pt.id, name=ec.name,
                                relationship=ec.relationship, phone=ec.phone, phone_index=phone_index(ec.phone),
                                language=ec.language))
    scheduled = 0
    if body.auto_schedule_checkins and c.automated_calls:
        # One check-in in 2 days' time, then one 2 days before each later visit.
        await db.flush()
        at = await visits.checkin_time(db, p.hospital_id)
        first = today + timedelta(days=2)
        plan = [(first, None)] + [(a.scheduled_for - timedelta(days=2), a.id) for a in appts
                                  if a.scheduled_for - timedelta(days=2) >= first]
        if len(plan) > 1 and plan[1][0] == first:
            plan.pop(0)  # that visit's own reminder already falls on the first day
        for day, appt_id in plan:
            db.add(FollowUp(hospital_id=p.hospital_id, patient_id=pt.id, call_type="checkin",
                            scheduled_at=datetime.combine(day, at, LAGOS), appointment_id=appt_id,
                            reason="Routine antenatal check-in", assigned_to=body.assigned_to, created_by=p.user_id))
            scheduled += 1
    await db.flush()
    await _audit(db, p, request, "patient.registered", "patient", pt.id, follow_ups=scheduled)
    return {"id": str(pt.id), "edd": pg.edd.isoformat(),
            "gestational_weeks": preg.gestational_weeks(body.lmp, today), "follow_ups_scheduled": scheduled}


@router.get("/patients/{patient_id}")
async def get_patient(patient_id: uuid.UUID, request: Request, p: Principal = Depends(require("patients:read")),
                      db: AsyncSession = Depends(get_db, scope="function")):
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
    nurses = dict((await db.execute(select(User.id, User.full_name).where(User.id.in_({c.nurse_id for c in calls if c.nurse_id})))).all())
    timeline += [{"at": c.created_at, "kind": "call", "call_id": str(c.id), "text": f"{c.call_type} call ({c.direction}): {c.status}" if not c.nurse_id else
                  f"{nurses[c.nurse_id].split(' (')[0]} {'spoke with her' if c.started_at else 'called her: ' + c.status}"} for c in calls]
    timeline += [{"at": a.created_at, "kind": "alert", "text": f"{a.severity.upper()} alert: {'; '.join(a.explanation)}", "alert_id": str(a.id)} for a in alerts]
    timeline += [{"at": a.resolved_at, "kind": "resolution", "text": f"Alert resolved: {a.resolution_action}", "alert_id": str(a.id)} for a in alerts if a.resolved_at]
    timeline.sort(key=lambda e: e["at"], reverse=True)

    return {
        "patient": {"id": str(pt.id), "hospital_number": pt.hospital_number, "full_name": pt.full_name,
                    "phone": pt.phone, "date_of_birth": pt.date_of_birth, "language": pt.language,
                    "address": pt.address, "landmark": pt.landmark, "status": pt.status,
                    "phone_checked_at": pt.phone_checked_at, "code_by_sms": sms.sends_code_to(pt.phone),
                    "assigned_to": str(pt.assigned_to) if pt.assigned_to else None},
        "pregnancies": [{"id": str(g.id), "lmp": g.lmp, "edd": g.edd, "status": g.status, "gravida": g.gravida,
                         "parity": g.parity, "delivery_date": g.delivery_date,
                         "gestational_weeks": preg.gestational_weeks(g.lmp, _today()) if g.status == "active" else None}
                        for g in pgs],
        "emergency_contacts": [{"name": c.name, "relationship": c.relationship, "phone": c.phone,
                                "language": c.language, "code_by_sms": sms.sends_code_to(c.phone)} for c in contacts],
        "no_phone_line": on_her_screen(pt.phone),  # their calls are answered on /mother and /family
        "consent": current_consent,
        "appointments": [{"id": str(a.id), "kind": a.kind, "contact_number": a.contact_number,
                          "gestational_week": a.gestational_week, "date": a.scheduled_for,
                          "time": visits.hhmm(a.scheduled_time), "status": a.status}
                         for a in appts],
        "follow_ups": [_followup_row(f, pt.full_name, pt.hospital_number) for f in fus],
        "calls": [_call_row(c, pt.full_name) for c in calls],
        "alerts": [_alert_row(a, pt.full_name, pt.hospital_number) for a in alerts],
        "timeline": timeline,
        "report": await case_report.latest(db, list(calls)),
    }


@router.post("/patients/{patient_id}/phone-checked")
async def phone_checked(patient_id: uuid.UUID, request: Request, p: Principal = Depends(require("patients:write")),
                        db: AsyncSession = Depends(get_db, scope="function")):
    """The nurse rang the number while she was at the desk, and her phone rang."""
    pt = await _patient_or_404(db, patient_id)
    pt.phone_checked_at = datetime.now(timezone.utc)
    await _audit(db, p, request, "patient.phone_checked", "patient", pt.id)
    return {"phone_checked_at": pt.phone_checked_at}


@router.post("/patients/{patient_id}/sign-in-code")
async def sign_in_code(patient_id: uuid.UUID, body: SignInCodeIn, request: Request,
                       p: Principal = Depends(require("patients:write")), db: AsyncSession = Depends(get_db, scope="function")):
    """A code for her, or for her emergency contact, to sign in on their own phone. Shown to the nurse once."""
    pt = await _patient_or_404(db, patient_id)
    name, phone, page = pt.full_name, pt.phone, "/mother"
    if body.who == "contact":
        ec = (await db.execute(select(EmergencyContact).where(EmergencyContact.patient_id == pt.id))).scalars().first()
        if ec is None:
            raise HTTPException(409, "She has no emergency contact yet")
        name, phone, page = ec.name, ec.phone, "/family"
    code = await sign_in.give_code(db, phone)
    await _audit(db, p, request, "patient.sign_in_code_given", "patient", pt.id, who=body.who)
    return {"name": name, "phone": phone, "code": code, "page": page}


@router.patch("/patients/{patient_id}")
async def update_patient(patient_id: uuid.UUID, body: PatientUpdateIn, request: Request,
                         p: Principal = Depends(require("patients:write")), db: AsyncSession = Depends(get_db, scope="function")):
    pt = await _patient_or_404(db, patient_id)
    changed = []
    if body.language and body.language != pt.language:
        await _check_language(db, p, body.language)
    if "assigned_to" in body.model_fields_set:
        if body.assigned_to:
            await _check_assignee(db, body.assigned_to)
        pt.assigned_to = body.assigned_to
        changed.append("assigned_to")
    for field in ("full_name", "language", "address", "landmark", "status"):
        v = getattr(body, field)
        if v is not None:
            setattr(pt, field, v)
            changed.append(field)
    if body.phone:
        if phone_index(body.phone) != pt.phone_index:
            pt.phone_checked_at = None
        pt.phone, pt.phone_index = body.phone, phone_index(body.phone)
        changed.append("phone")
    await _audit(db, p, request, "patient.updated", "patient", pt.id, fields=changed)
    return {"ok": True, "changed": changed}


@router.post("/patients/{patient_id}/consents", status_code=201)
async def change_consent(patient_id: uuid.UUID, body: ConsentChangeIn, request: Request,
                         p: Principal = Depends(require("patients:write")), db: AsyncSession = Depends(get_db, scope="function")):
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
                          p: Principal = Depends(require("patients:write")), db: AsyncSession = Depends(get_db, scope="function")):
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
    at = await visits.checkin_time(db, p.hospital_id)
    for i, days in enumerate(PNC_DAYS, start=1):
        d = body.delivery_date + timedelta(days=days)
        if d >= _today():
            visit = Appointment(hospital_id=p.hospital_id, patient_id=pt.id, pregnancy_id=pg.id, kind="pnc",
                                contact_number=i, scheduled_for=d)
            db.add(visit)
            if calls_ok:
                await db.flush()
                db.add(FollowUp(hospital_id=p.hospital_id, patient_id=pt.id, call_type="checkin",
                                scheduled_at=datetime.combine(d, at, LAGOS), reason="Postnatal check-in",
                                appointment_id=visit.id, assigned_to=pt.assigned_to, created_by=p.user_id))
    await _audit(db, p, request, "pregnancy.delivered", "patient", pt.id)
    return {"ok": True}


# --- follow-ups and calls --------------------------------------------------------------------------

def _followup_row(f: FollowUp, name: str | None = None, number: str | None = None) -> dict:
    return {"id": str(f.id), "patient_id": str(f.patient_id), "patient_name": name, "call_type": f.call_type,
            "scheduled_at": f.scheduled_at, "status": f.status, "attempts": f.attempts, "reason": f.reason,
            "last_error": f.last_error, "hospital_number": number,
            "assigned_to": str(f.assigned_to) if f.assigned_to else None}


def _call_row(c: Call, name: str | None = None, nurse: str | None = None) -> dict:
    return {"id": str(c.id), "patient_id": str(c.patient_id) if c.patient_id else None, "patient_name": name,
            "direction": c.direction, "call_type": c.call_type, "status": c.status, "provider": c.provider,
            "outcome": c.outcome, "nurse": nurse, "rings_clinic": c.status == "ringing" and c.rings_clinic_until is not None,
            "created_at": c.created_at, "started_at": c.started_at, "ended_at": c.ended_at,
            "language": c.language, "duration_seconds": max(0, round((c.ended_at - c.started_at).total_seconds()))
            if c.started_at and c.ended_at else None}


FOLLOW_UP_STATUSES = {"scheduled", "dispatching", "in_progress", "completed", "no_answer", "failed", "cancelled", "blocked"}


@router.get("/follow-ups")
async def list_follow_ups(response: Response, status: str = Query("", max_length=120),
                          limit: int = Query(200, ge=1, le=200), offset: int = Query(0, ge=0),
                          p: Principal = Depends(require("patients:read")), db: AsyncSession = Depends(get_db, scope="function")):
    stmt = select(FollowUp, Patient.full_name, Patient.hospital_number).join(Patient, Patient.id == FollowUp.patient_id)
    if status:  # one status, or several separated by commas
        wanted = {s.strip() for s in status.split(",")}
        if not wanted <= FOLLOW_UP_STATUSES:
            raise HTTPException(422, "Unknown follow-up status")
        stmt = stmt.where(FollowUp.status.in_(wanted))
    # Waiting calls first (soonest at the top), then finished ones, newest first.
    waiting = FollowUp.status.in_(("scheduled", "dispatching", "in_progress"))
    order = (waiting.desc(), case((waiting, FollowUp.scheduled_at)).asc(), FollowUp.scheduled_at.desc(), FollowUp.id)
    return [_followup_row(*r) for r in await _page(db, response, stmt.order_by(*order), limit, offset)]


async def _schedule(db, p, request, patient_id, at: datetime, reason: str,
                    assigned_to: uuid.UUID | None = None) -> tuple[FollowUp, Patient]:
    pt = await _patient_or_404(db, patient_id)
    if pt.status != "active":
        raise HTTPException(409, "Patient is not active")
    if not await latest_consent(db, pt.id, "automated_calls"):
        raise HTTPException(409, "The patient has not consented to automated calls")
    if assigned_to:
        await _check_assignee(db, assigned_to)
    fu = FollowUp(hospital_id=p.hospital_id, patient_id=pt.id, call_type="checkin", scheduled_at=at,
                  reason=reason or "Scheduled by staff", assigned_to=assigned_to or pt.assigned_to,
                  created_by=p.user_id)
    db.add(fu)
    await db.flush()
    await _audit(db, p, request, "follow_up.scheduled", "follow_up", fu.id, patient_id=str(pt.id))
    return fu, pt


@router.post("/patients/{patient_id}/follow-ups", status_code=201)
async def schedule_follow_up(patient_id: uuid.UUID, body: FollowUpIn, request: Request,
                             p: Principal = Depends(require("followups:write")), db: AsyncSession = Depends(get_db, scope="function")):
    at = body.scheduled_at if body.scheduled_at.tzinfo else body.scheduled_at.replace(tzinfo=LAGOS)
    if at < datetime.now(timezone.utc) - timedelta(minutes=5):
        raise HTTPException(422, "Choose a time in the future")
    fu, pt = await _schedule(db, p, request, patient_id, at, body.reason, body.assigned_to)
    return _followup_row(fu, pt.full_name, pt.hospital_number)


@router.post("/patients/{patient_id}/call-now", status_code=201)
async def call_now(patient_id: uuid.UUID, request: Request, p: Principal = Depends(require("followups:write"))):
    # The follow-up is committed in its own transaction first, so the scheduler (which takes the
    # audit lock in its own transactions) can claim it right away. Doing this from the request's
    # transaction, or from a background task that runs before that transaction ends, deadlocks.
    async with transaction(TenantContext(hospital_id=p.hospital_id)) as db:
        busy = (await db.execute(select(Call.id).where(
            Call.patient_id == patient_id, Call.call_type.in_(("checkin", "nurse")), Call.status.in_(("ringing", "in_progress")),
            Call.created_at > datetime.now(timezone.utc) - timedelta(minutes=5)).limit(1))).first()
        if busy:
            raise HTTPException(409, "This patient is being called already. See the Calls page.")
        fu, pt = await _schedule(db, p, request, patient_id, datetime.now(timezone.utc), "Call now (staff request)")
        row = _followup_row(fu, pt.full_name, pt.hospital_number)
    await scheduler.run_once()
    async with transaction(TenantContext(hospital_id=p.hospital_id)) as db:
        call_id = (await db.execute(select(Call.id).where(Call.follow_up_id == uuid.UUID(row["id"])))).scalar()
    return row | {"call_id": str(call_id) if call_id else None}  # null when blocked, e.g. no consent


@router.post("/follow-ups/{follow_up_id}/cancel")
async def cancel_follow_up(follow_up_id: uuid.UUID, request: Request,
                           p: Principal = Depends(require("followups:write")), db: AsyncSession = Depends(get_db, scope="function")):
    fu = await db.get(FollowUp, follow_up_id)
    if fu is None:
        raise HTTPException(404, "Follow-up not found")
    if fu.status != "scheduled":
        raise HTTPException(409, f"Cannot cancel a follow-up that is {fu.status}")
    fu.status = "cancelled"
    await _audit(db, p, request, "follow_up.cancelled", "follow_up", fu.id)
    return {"ok": True}


@router.get("/calls")
async def list_calls(response: Response, limit: int = Query(200, ge=1, le=200), offset: int = Query(0, ge=0),
                     p: Principal = Depends(require("calls:read")), db: AsyncSession = Depends(get_db, scope="function")):
    stmt = (select(Call, Patient.full_name, User.full_name).outerjoin(Patient, Patient.id == Call.patient_id)
            .outerjoin(User, User.id == Call.nurse_id)
            .order_by(Call.created_at.desc(), Call.id))
    return [_call_row(*r) for r in await _page(db, response, stmt, limit, offset)]


@router.get("/calls/{call_id}")
async def get_call(call_id: uuid.UUID, request: Request, p: Principal = Depends(require("calls:read")),
                   db: AsyncSession = Depends(get_db, scope="function")):
    call = await db.get(Call, call_id)
    if call is None:
        raise HTTPException(404, "Call not found")
    symptoms = (await db.execute(select(SymptomObservation).where(SymptomObservation.call_id == call.id)
                                 .order_by(SymptomObservation.created_at))).scalars().all()
    assessments = (await db.execute(select(Assessment).where(Assessment.call_id == call.id)
                                    .order_by(Assessment.created_at))).scalars().all()
    patient = await db.get(Patient, call.patient_id) if call.patient_id else None
    nurse = await db.get(User, call.nurse_id) if call.nurse_id else None
    await _audit(db, p, request, "call.viewed", "call", call.id)
    waking_up = call.status == "ringing" and not nurse and call.direction == "outbound" and call.provider == "simulated" and \
        not voice_line.may_ring(call, (await call_settings.load(db)).agent_place)
    return {
        **_call_row(call, patient.full_name if patient else None, nurse.full_name if nurse else None), "getting_ready": waking_up,
        "caller_phone": call.caller_phone, "language": call.language, "summary": call.summary,
        "transcript": json.loads(call.transcript) if call.transcript else [],
        "location": call.location, "location_matched": call.location_matched,
        "symptoms": [{"code": s.code, "present": s.present, "confidence": s.confidence,
                      "patient_words": s.patient_words, "at": s.created_at} for s in symptoms],
        "assessments": [{"level": a.level, "rules_version": a.rules_version, "matched_rules": a.matched_rules,
                         "explanation": a.explanation, "clarify": a.clarify, "at": a.created_at} for a in assessments],
        "report": await case_report.of_call(db, call),
    }


# --- alerts ----------------------------------------------------------------------------------------

def _alert_select():
    return (select(Alert, Patient.full_name, Patient.hospital_number, Assessment.matched_rules)
            .outerjoin(Patient, Patient.id == Alert.patient_id)
            .outerjoin(Assessment, Assessment.id == Alert.assessment_id))


def _alert_row(a: Alert, name: str | None = None, number: str | None = None, rules: list | None = None) -> dict:
    sent = json.loads(a.handover) if a.handover else None  # another facility sent her here
    return {"id": str(a.id), "patient_id": str(a.patient_id) if a.patient_id else None,
            "patient_name": sent["name"] if sent else name, "from_facility": sent["from"]["name"] if sent else None,
            "can_go": a.can_go, "family": a.family, "take_over_at": a.take_over_at,
            "hospital_number": number, "source": a.source, "matched_rules": rules or [],
            "call_id": str(a.call_id) if a.call_id else None, "severity": a.severity, "status": a.status, "explanation": a.explanation,
            "assigned_to": str(a.assigned_to) if a.assigned_to else None, "created_at": a.created_at,
            "acknowledged_at": a.acknowledged_at, "resolved_at": a.resolved_at,
            "resolution_action": a.resolution_action}


@router.get("/alerts")
async def list_alerts(response: Response,
                      status: str = Query("active", pattern="^(active|open|acknowledged|resolved|all)$"),
                      limit: int = Query(200, ge=1, le=200), offset: int = Query(0, ge=0),
                      p: Principal = Depends(require("alerts:read")), db: AsyncSession = Depends(get_db, scope="function")):
    stmt = _alert_select()
    if status == "active":
        stmt = stmt.where(Alert.status != "resolved")
    elif status != "all":
        stmt = stmt.where(Alert.status == status)
    # Unresolved first, then those nobody is bringing, then red, then oldest: the longest-waiting danger case is at the top.
    stmt = stmt.order_by(Alert.status == "resolved", and_(Alert.status == "open", Alert.take_over_at.is_not(None)).desc(),
                         (Alert.severity == "red").desc(), Alert.created_at, Alert.id)
    return [_alert_row(*r) for r in await _page(db, response, stmt, limit, offset)]


async def _alert_or_404(db, alert_id) -> Alert:
    a = await db.get(Alert, alert_id, with_for_update=True)
    if a is None:
        raise HTTPException(404, "Alert not found")
    return a


@router.get("/alerts/{alert_id}")
async def get_alert(alert_id: uuid.UUID, request: Request, p: Principal = Depends(require("alerts:read")),
                    db: AsyncSession = Depends(get_db, scope="function")):
    a = await db.get(Alert, alert_id)
    if a is None:
        raise HTTPException(404, "Alert not found")
    pt = await db.get(Patient, a.patient_id) if a.patient_id else None
    call = await db.get(Call, a.call_id) if a.call_id else None  # a callback request has no call
    assessment = await db.get(Assessment, a.assessment_id) if a.assessment_id else None
    contact = None
    if pt:
        c = (await db.execute(select(EmergencyContact).where(EmergencyContact.patient_id == pt.id))).scalars().first()
        contact = {"name": c.name, "relationship": c.relationship, "phone": c.phone} if c else None
    to = await db.get(Hospital, a.go_to_id) if a.go_to_id else None
    sent = (await db.execute(select(Notification).where(Notification.alert_id == a.id))).scalars().all()
    notes = (await db.execute(select(AlertNote, User.full_name).join(User, User.id == AlertNote.author_id)
                              .where(AlertNote.alert_id == a.id).order_by(AlertNote.created_at))).all()
    said = await clinical.what_she_said(db, call.id) if call else {}
    family = await getting_help.family_calls(db, a)
    done = await getting_help.what_was_done(db, a, call)
    report = await case_report.of_call(db, call) if call else None
    await _audit(db, p, request, "alert.viewed", "alert", a.id)
    return {
        **_alert_row(a, pt.full_name if pt else None, pt.hospital_number if pt else None,
                     assessment.matched_rules if assessment else None),
        "resolution_note": a.resolution_note, "request_reason": a.request_reason,
        "notes": [_note_row(n, author) for n, author in notes],
        "patient": {"id": str(pt.id), "full_name": pt.full_name, "phone": pt.phone, "address": pt.address,
                    "landmark": pt.landmark, "hospital_number": pt.hospital_number} if pt else None,
        "go_to": {"name": to.name, "address": to.address, "phone": to.phone, "here": to.id == a.hospital_id} if to else None,
        "handover": json.loads(a.handover) if a.handover else None,
        "emergency_contact": contact,
        "call": {"id": str(call.id), "call_type": call.call_type, "summary": call.summary, "location": call.location,
                 "caller_phone": call.caller_phone, "location_matched": call.location_matched} if call else None,
        "assessment": {"level": assessment.level, "rules_version": assessment.rules_version,
                       "matched_rules": assessment.matched_rules, "explanation": assessment.explanation}
        if assessment else None,
        "said": case_report.said_rows(said),
        "to_do": report["to_do"] if report else [], "not_asked": report["not_asked"] if report else [], "why": report["why"] if report else [],
        "done": done,
        "family_calls": [{"id": str(c.id), "at": c.created_at, "answered_at": c.started_at, "ended_at": c.ended_at, "status": c.status,
                          "summary": c.summary, "transcript": json.loads(c.transcript) if c.transcript else []} for c in family],
        "no_phone_line": on_her_screen(contact["phone"] if contact else ""),
        "notifications": [{"channel": n.channel, "recipient": n.recipient, "status": n.status} for n in sent],
    }


def _note_row(n: AlertNote, author: str) -> dict:
    return {"id": str(n.id), "text": n.text, "author": author, "at": n.created_at}


@router.post("/alerts/{alert_id}/notes", status_code=201)
async def add_alert_note(alert_id: uuid.UUID, body: AlertNoteIn, request: Request,
                         p: Principal = Depends(require("alerts:act")), db: AsyncSession = Depends(get_db, scope="function")):
    """Progress so far ("called twice, no answer"). Notes cannot be edited or deleted."""
    a = await _alert_or_404(db, alert_id)
    note = AlertNote(hospital_id=p.hospital_id, alert_id=a.id, author_id=p.user_id, text=body.text)
    db.add(note)
    await db.flush()
    await db.refresh(note, ["created_at"])
    await _audit(db, p, request, "alert.note_added", "alert", a.id)
    return _note_row(note, p.full_name)


@router.post("/alerts/{alert_id}/acknowledge")
async def acknowledge(alert_id: uuid.UUID, request: Request, p: Principal = Depends(require("alerts:act")),
                      db: AsyncSession = Depends(get_db, scope="function")):
    a = await _alert_or_404(db, alert_id)
    if a.status != "open":
        raise HTTPException(409, f"Alert is already {a.status}")
    a.status, a.acknowledged_by, a.acknowledged_at = "acknowledged", p.user_id, datetime.now(timezone.utc)
    a.assigned_to = a.assigned_to or p.user_id
    await _audit(db, p, request, "alert.acknowledged", "alert", a.id)
    await getting_help.staff_have_it(db, a, closed=False, actor=str(p.user_id))
    return _alert_row(a)


@router.post("/alerts/{alert_id}/assign")
async def assign(alert_id: uuid.UUID, body: AssignIn, request: Request, p: Principal = Depends(require("alerts:act")),
                 db: AsyncSession = Depends(get_db, scope="function")):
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
                  db: AsyncSession = Depends(get_db, scope="function")):
    a = await _alert_or_404(db, alert_id)
    if a.status == "resolved":
        raise HTTPException(409, "Alert is already resolved")
    t = datetime.now(timezone.utc)
    if a.status == "open":
        a.acknowledged_by, a.acknowledged_at = p.user_id, t
    a.status, a.resolved_by, a.resolved_at = "resolved", p.user_id, t
    a.resolution_action, a.resolution_note = body.action, body.note
    await _audit(db, p, request, "alert.resolved", "alert", a.id, resolution=body.action)
    await getting_help.staff_have_it(db, a, closed=True, actor=str(p.user_id))
    return _alert_row(a)


# --- appointments ------------------------------------------------------------------------------------

@router.get("/appointments")
async def list_appointments(from_: date | None = Query(None, alias="from"), to: date | None = Query(None),
                            status: str = Query("", pattern="^(|scheduled|attended|missed|cancelled)$"),
                            p: Principal = Depends(require("patients:read")), db: AsyncSession = Depends(get_db, scope="function")):
    start = from_ or _today() - timedelta(days=30)
    end = to or start + timedelta(days=120)
    if end < start or (end - start).days > 400:
        raise HTTPException(422, "Choose an end date after the start date, at most 400 days later")
    return await visits.list_between(db, start, end, status)


@router.patch("/appointments/{appointment_id}")
async def update_appointment(appointment_id: uuid.UUID, body: AppointmentUpdateIn, request: Request,
                             p: Principal = Depends(require("patients:write")), db: AsyncSession = Depends(get_db, scope="function")):
    a = await db.get(Appointment, appointment_id, with_for_update=True)
    if a is None:
        raise HTTPException(404, "Appointment not found")
    if a.status == "cancelled":
        raise HTTPException(409, "This appointment was cancelled")
    today = _today()
    if body.status in ("attended", "missed"):
        if a.scheduled_for > today:
            raise HTTPException(409, "This visit is in the future. Move it to an earlier date first.")
        a.status = body.status
        await visits.cancel_reminder(db, a, f"visit {body.status}")
    else:
        new_date = body.date or a.scheduled_for
        if body.date or body.time:
            if new_date < today:
                raise HTTPException(422, "Choose today or a later date")
            if (new_date - today).days > 365:
                raise HTTPException(422, "Choose a date within the next year")
        moved = new_date != a.scheduled_for or a.status != "scheduled"
        a.scheduled_for, a.status = new_date, "scheduled"
        if body.time:
            a.scheduled_time = time.fromisoformat(body.time)
        if a.kind == "anc" and a.pregnancy_id:
            a.gestational_week = preg.gestational_weeks((await db.get(Pregnancy, a.pregnancy_id)).lmp, new_date)
        if moved:
            await visits.move_reminder(db, a, created_by=p.user_id)
    await _audit(db, p, request, "appointment.updated", "appointment", a.id, status=a.status,
                 date=a.scheduled_for.isoformat())
    await db.flush()
    return await visits.one(db, a.id)


# --- reports -------------------------------------------------------------------------------------------

@router.get("/reports")
async def facility_reports(days: int = Query(30, ge=1, le=366), p: Principal = Depends(require("patients:read")),
                           db: AsyncSession = Depends(get_db, scope="function")):
    return await reports.facility_report(db, days)


# --- facility settings -----------------------------------------------------------------------------------

def _settings_row(h: Hospital) -> dict:
    return {"name": h.name, "checkin_time": visits.hhmm(h.checkin_time), "languages": h.languages,
            "sms_escalation": h.sms_escalation, "voice": h.voice, "answers": h.answers, "phone": h.phone, "address": h.address,
            "latitude": h.latitude, "longitude": h.longitude}


@router.get("/settings")
async def get_facility_settings(p: Principal = Depends(hospital_user), db: AsyncSession = Depends(get_db, scope="function")):
    return _settings_row(await db.get(Hospital, p.hospital_id))


@router.patch("/settings")
async def update_facility_settings(body: FacilitySettingsIn, request: Request,
                                   p: Principal = Depends(require("hospital:manage")), db: AsyncSession = Depends(get_db, scope="function")):
    """A new check-in time applies to calls scheduled from now on; calls already booked keep theirs."""
    h = await db.get(Hospital, p.hospital_id, with_for_update=True)
    changes = body.model_dump(exclude_none=True)
    if "checkin_time" in changes:
        changes["checkin_time"] = time.fromisoformat(changes["checkin_time"])
    if "languages" in changes:
        changes["languages"] = list(dict.fromkeys(changes["languages"]))
    for k, v in changes.items():
        setattr(h, k, v)
    await _audit(db, p, request, "settings.updated", "hospital", h.id, fields=sorted(changes))
    return _settings_row(h)


# --- facility audit trail --------------------------------------------------------------------------

@router.get("/audit")
async def facility_audit(limit: int = Query(100, ge=1, le=500), p: Principal = Depends(require("audit:read")),
                         db: AsyncSession = Depends(get_db, scope="function")):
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
