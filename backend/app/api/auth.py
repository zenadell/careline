"""Sign-in for hospital staff and platform admins, MFA, password change, and
hospital self-registration."""

from __future__ import annotations

import re
import uuid
from datetime import timedelta

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..crypto import hash_password, password_needs_rehash, verify_password
from ..db import TenantContext, apply_context, get_db, transaction
from ..models import Hospital, Membership, Session, User
from ..schemas import CodeIn, HospitalRegisterIn, LoginIn, PasswordChangeIn
from ..security import (
    Principal,
    clear_session_cookies,
    client_ip,
    create_session,
    limiter,
    now,
    session_principal,
)
from ..services import audit

router = APIRouter(prefix="/api/v1", tags=["auth"])
INVALID = "Invalid email or password"


async def _memberships(db: AsyncSession, user_id: uuid.UUID) -> list[tuple[Membership, Hospital]]:
    await apply_context(db, TenantContext(scope="auth"))
    rows = (await db.execute(
        select(Membership, Hospital).join(Hospital, Hospital.id == Membership.hospital_id)
        .where(Membership.user_id == user_id, Membership.is_active.is_(True), Hospital.status == "approved")
        .order_by(Hospital.name))).all()
    return [(m, h) for m, h in rows]


async def _record_failure(email: str, user_id: uuid.UUID | None, ip: str, reason: str) -> None:
    """Separate transaction: survives the 401 that rolls back the request."""
    s = get_settings()
    async with transaction(TenantContext(scope="auth")) as db:
        if user_id:
            user = await db.get(User, user_id, with_for_update=True)
            user.failed_logins += 1
            if user.failed_logins >= s.login_max_failures:
                user.locked_until = now() + timedelta(minutes=s.login_lockout_minutes)
                user.failed_logins = 0
                reason += ";locked"
        await audit.record(db, "auth.login_failed", actor_type="user", actor_id=user_id or "", ip=ip,
                           details={"reason": reason, "email_domain": email.split("@")[-1]})


@router.post("/auth/login")
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db, scope="function")):
    ip = client_ip(request)
    limiter.check(f"login-ip:{ip}", 10, 60)
    limiter.check(f"login-email:{body.email.lower()}", 10, 900)

    user = (await db.execute(select(User).where(func.lower(User.email) == body.email.lower()))).scalar_one_or_none()
    ok = verify_password(user.password_hash if user else None, body.password)
    if user and user.locked_until and user.locked_until > now():
        await _record_failure(body.email, user.id, ip, "locked")
        raise HTTPException(429, "Too many failed attempts. Try again later.")
    if not ok or not user or not user.is_active:
        await _record_failure(body.email, user.id if user else None, ip, "bad_credentials")
        raise HTTPException(401, INVALID)

    hospital_id = None
    if body.portal == "admin":
        if user.kind != "platform_admin":
            await _record_failure(body.email, user.id, ip, "wrong_portal")
            raise HTTPException(401, INVALID)
    else:
        mems = await _memberships(db, user.id)
        if not mems:
            raise HTTPException(403, "Your account has no active facility, or the facility is awaiting approval.")
        chosen = [m for m in mems if m[1].id == body.hospital_id] if body.hospital_id else mems[:1]
        if not chosen:
            raise HTTPException(403, "No access to that facility")
        hospital_id = chosen[0][1].id

    user.failed_logins, user.locked_until, user.last_login_at = 0, None, now()
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    mfa_needed = user.mfa_enabled or body.portal == "admin"
    await create_session(db, response, request, portal=body.portal, user_id=user.id, hospital_id=hospital_id,
                         mfa_verified=not mfa_needed)
    await audit.record(db, "auth.login", actor_type="user", actor_id=user.id, hospital_id=hospital_id, ip=ip,
                       details={"portal": body.portal, "mfa_pending": mfa_needed})
    return {
        "mfa_required": user.mfa_enabled,
        "mfa_setup_required": body.portal == "admin" and not user.mfa_enabled,
        "must_change_password": user.must_change_password,
    }


@router.post("/auth/mfa/setup")
async def mfa_setup(p: Principal = Depends(session_principal), db: AsyncSession = Depends(get_db, scope="function")):
    """Start MFA enrolment: returns a TOTP secret to add to an authenticator app."""
    user = await db.get(User, p.user_id)
    if user is None or user.mfa_enabled:
        raise HTTPException(409, "MFA is already enabled")
    secret = pyotp.random_base32()
    user.mfa_secret = secret
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="CareLine")
    return {"secret": secret, "otpauth_uri": uri}


@router.post("/auth/mfa/enable")
async def mfa_enable(body: CodeIn, request: Request, p: Principal = Depends(session_principal),
                     db: AsyncSession = Depends(get_db, scope="function")):
    limiter.check(f"mfa:{p.session_id}", 5, 300)
    user = await db.get(User, p.user_id)
    if user is None or user.mfa_enabled or not user.mfa_secret:
        raise HTTPException(409, "Start MFA setup first")
    if not pyotp.TOTP(user.mfa_secret).verify(body.code, valid_window=1):
        raise HTTPException(400, "Wrong code")
    user.mfa_enabled = True
    sess = await db.get(Session, p.session_id)
    sess.mfa_verified = True
    await audit.record(db, "auth.mfa_enabled", actor_type="user", actor_id=user.id, ip=client_ip(request))
    return {"ok": True}


@router.post("/auth/mfa/verify")
async def mfa_verify(body: CodeIn, request: Request, p: Principal = Depends(session_principal),
                     db: AsyncSession = Depends(get_db, scope="function")):
    limiter.check(f"mfa:{p.session_id}", 5, 300)
    user = await db.get(User, p.user_id)
    if user is None or not user.mfa_enabled or not pyotp.TOTP(user.mfa_secret).verify(body.code, valid_window=1):
        raise HTTPException(400, "Wrong code")
    sess = await db.get(Session, p.session_id)
    sess.mfa_verified = True
    await audit.record(db, "auth.mfa_verified", actor_type="user", actor_id=user.id, ip=client_ip(request))
    return {"ok": True}


@router.post("/auth/logout")
async def logout(response: Response, p: Principal = Depends(session_principal), db: AsyncSession = Depends(get_db, scope="function")):
    sess = await db.get(Session, p.session_id)
    sess.revoked_at = now()
    clear_session_cookies(response)
    return {"ok": True}


@router.get("/auth/me")
async def me(p: Principal = Depends(session_principal), db: AsyncSession = Depends(get_db, scope="function")):
    out = {"portal": p.portal, "mfa_verified": p.mfa_verified}
    if p.user_id:
        user = await db.get(User, p.user_id)
        mems = await _memberships(db, p.user_id)
        out |= {
            "user": {"id": str(user.id), "email": user.email, "full_name": user.full_name, "kind": user.kind,
                     "mfa_enabled": user.mfa_enabled, "must_change_password": user.must_change_password},
            "hospital_id": str(p.hospital_id) if p.hospital_id else None,
            "role": p.role,
            "facilities": [{"id": str(h.id), "name": h.name, "role": m.role} for m, h in mems],
        }
    return out


@router.post("/auth/password")
async def change_password(body: PasswordChangeIn, request: Request, p: Principal = Depends(session_principal),
                          db: AsyncSession = Depends(get_db, scope="function")):
    if not p.mfa_verified:
        raise HTTPException(401, "MFA verification required")
    user = await db.get(User, p.user_id)
    if not verify_password(user.password_hash, body.current_password):
        raise HTTPException(400, "Current password is wrong")
    user.password_hash, user.must_change_password = hash_password(body.new_password), False
    # Sign out every other session of this user.
    for other in (await db.execute(select(Session).where(Session.user_id == user.id, Session.id != p.session_id,
                                                         Session.revoked_at.is_(None)))).scalars():
        other.revoked_at = now()
    await audit.record(db, "auth.password_changed", actor_type="user", actor_id=user.id, ip=client_ip(request))
    return {"ok": True}


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "facility"


@router.post("/hospitals/register", status_code=201)
async def register_hospital(body: HospitalRegisterIn, request: Request, db: AsyncSession = Depends(get_db, scope="function")):
    """A facility applies to join. It stays 'pending' until a platform admin approves it."""
    ip = client_ip(request)
    limiter.check(f"register:{ip}", 5, 3600)
    exists = (await db.execute(select(User.id).where(func.lower(User.email) == body.admin_email.lower()))).first()
    if exists:
        raise HTTPException(409, "An account with this email already exists")
    slug = _slugify(body.name)
    if (await db.execute(select(Hospital.id).where(Hospital.slug == slug))).first():
        slug = f"{slug}-{uuid.uuid4().hex[:6]}"
    hospital = Hospital(name=body.name, slug=slug, facility_type=body.facility_type, address=body.address,
                        state=body.state, lga=body.lga, phone=body.phone, email=body.email, status="pending")
    user = User(email=body.admin_email.lower(), full_name=body.admin_full_name,
                password_hash=hash_password(body.admin_password), kind="hospital_staff")
    db.add_all([hospital, user])
    await db.flush()
    await apply_context(db, TenantContext(hospital_id=hospital.id, scope="hospital"))
    db.add(Membership(user_id=user.id, hospital_id=hospital.id, role="hospital_admin"))
    await audit.record(db, "hospital.registered", actor_type="user", actor_id=user.id, hospital_id=hospital.id, ip=ip)
    return {"hospital_id": str(hospital.id), "status": "pending",
            "message": "Registration received. A CareLine administrator will verify your facility."}
