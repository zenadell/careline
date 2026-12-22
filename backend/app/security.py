"""Sessions, permissions, CSRF, MFA checks and rate limiting.

Browser sessions: opaque random token in an httpOnly, Secure, SameSite=Strict
cookie; only its SHA-256 is stored, so a database leak does not leak sessions.
Unsafe requests (POST/PATCH/PUT/DELETE) also need the X-CSRF-Token header,
derived from the session token."""

from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .crypto import constant_time_equals, hash_token, new_token
from .db import TenantContext, apply_context, get_db
from .models import Hospital, Membership, Session, User

SESSION_COOKIE = "careline_session"
CSRF_COOKIE = "careline_csrf"
CSRF_HEADER = "x-csrf-token"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}

ALL_HOSPITAL = {"patients:read", "patients:write", "followups:write", "calls:read", "alerts:read",
                "alerts:act", "staff:manage", "hospital:manage", "audit:read"}
ROLE_PERMISSIONS: dict[str, set[str]] = {
    "hospital_admin": ALL_HOSPITAL,
    "clinician": {"patients:read", "patients:write", "followups:write", "calls:read", "alerts:read", "alerts:act"},
    "nurse": {"patients:read", "patients:write", "followups:write", "calls:read", "alerts:read", "alerts:act"},
    "viewer": {"patients:read", "calls:read", "alerts:read"},
}
HOSPITAL_ROLES = set(ROLE_PERMISSIONS)


def now() -> datetime:
    return datetime.now(timezone.utc)


def client_ip(request: Request) -> str:
    # Behind a reverse proxy, configure the proxy (e.g. uvicorn --proxy-headers with
    # --forwarded-allow-ips) so request.client is the real client. Never trust raw headers here.
    return request.client.host if request.client else ""


@dataclass
class Principal:
    session_id: uuid.UUID
    portal: str  # hospital | admin | mother
    user_id: uuid.UUID | None = None
    email: str = ""
    full_name: str = ""
    hospital_id: uuid.UUID | None = None
    role: str = ""
    mother_index: str | None = None
    mfa_verified: bool = False
    must_change_password: bool = False

    @property
    def actor_id(self) -> str:
        return str(self.user_id) if self.user_id else f"mother:{self.session_id}"

    def can(self, permission: str) -> bool:
        return permission in ROLE_PERMISSIONS.get(self.role, set())


# --- sessions ---------------------------------------------------------------------

def csrf_for(token: str) -> str:
    return hash_token("csrf:" + token)[:43]


async def create_session(
    db: AsyncSession, response: Response, request: Request, *, portal: str,
    user_id: uuid.UUID | None = None, hospital_id: uuid.UUID | None = None,
    mother_index: str | None = None, mfa_verified: bool = False,
) -> Session:
    s = get_settings()
    token = new_token()
    hours = s.mother_session_hours if portal == "mother" else s.session_absolute_hours
    sess = Session(
        token_hash=hash_token(token), portal=portal, user_id=user_id, hospital_id=hospital_id,
        mother_phone_index=mother_index, mfa_verified=mfa_verified, expires_at=now() + timedelta(hours=hours),
        ip=client_ip(request), user_agent=(request.headers.get("user-agent") or "")[:300],
    )
    db.add(sess)
    await db.flush()
    max_age = hours * 3600
    response.set_cookie(SESSION_COOKIE, token, max_age=max_age, httponly=True, secure=s.cookie_secure,
                        samesite="strict", path="/")
    # Readable by the page's own JavaScript (to echo in the header), useless to other sites.
    response.set_cookie(CSRF_COOKIE, csrf_for(token), max_age=max_age, httponly=False, secure=s.cookie_secure,
                        samesite="strict", path="/")
    return sess


def clear_session_cookies(response: Response) -> None:
    for c in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(c, path="/")


async def _load_session(request: Request, db: AsyncSession) -> tuple[Session, str]:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(401, "Not signed in")
    sess = (await db.execute(select(Session).where(Session.token_hash == hash_token(token)))).scalar_one_or_none()
    s = get_settings()
    t = now()
    if (sess is None or sess.revoked_at is not None or sess.expires_at <= t
            or (sess.portal != "mother" and sess.last_seen_at <= t - timedelta(minutes=s.session_idle_minutes))):
        raise HTTPException(401, "Session expired, please sign in again")
    if request.method in UNSAFE:
        sent = request.headers.get(CSRF_HEADER, "")
        if not sent or not constant_time_equals(sent, csrf_for(token)):
            raise HTTPException(403, "Missing or invalid CSRF token")
    sess.last_seen_at = t
    return sess, token


async def session_principal(request: Request, db: AsyncSession = Depends(get_db)) -> Principal:
    """Any valid session, including one still waiting for its MFA code."""
    sess, _ = await _load_session(request, db)
    p = Principal(session_id=sess.id, portal=sess.portal, hospital_id=sess.hospital_id,
                  mother_index=sess.mother_phone_index, mfa_verified=sess.mfa_verified)
    if sess.user_id:
        await apply_context(db, TenantContext(hospital_id=sess.hospital_id, scope="auth"))
        user = await db.get(User, sess.user_id)
        if user is None or not user.is_active:
            raise HTTPException(401, "Account disabled")
        p.user_id, p.email, p.full_name = user.id, user.email, user.full_name
        p.must_change_password = user.must_change_password
        if sess.portal == "hospital":
            m = (await db.execute(select(Membership).where(
                Membership.user_id == user.id, Membership.hospital_id == sess.hospital_id,
                Membership.is_active.is_(True)))).scalar_one_or_none()
            hospital = await db.get(Hospital, sess.hospital_id) if sess.hospital_id else None
            if m is None or hospital is None or hospital.status != "approved":
                raise HTTPException(403, "No active access to this facility")
            p.role = m.role
        elif sess.portal == "admin" and user.kind != "platform_admin":
            raise HTTPException(403, "Not a platform administrator")
    await apply_context(db, TenantContext())  # cleared until a portal dependency sets it
    request.state.principal = p
    return p


def _require_mfa(p: Principal) -> None:
    if not p.mfa_verified:
        raise HTTPException(401, "MFA verification required")
    if p.must_change_password:
        raise HTTPException(403, "Password change required before continuing")


async def hospital_user(request: Request, p: Principal = Depends(session_principal),
                        db: AsyncSession = Depends(get_db)) -> Principal:
    if p.portal != "hospital":
        raise HTTPException(403, "Hospital portal only")
    _require_mfa(p)
    await apply_context(db, TenantContext(hospital_id=p.hospital_id, scope="hospital"))
    return p


def require(permission: str):
    async def dep(p: Principal = Depends(hospital_user)) -> Principal:
        if not p.can(permission):
            raise HTTPException(403, f"Your role cannot do this ({permission})")
        return p
    return dep


async def platform_admin(p: Principal = Depends(session_principal),
                         db: AsyncSession = Depends(get_db)) -> Principal:
    if p.portal != "admin":
        raise HTTPException(403, "Admin portal only")
    _require_mfa(p)  # always: admins must use MFA
    await apply_context(db, TenantContext(scope="platform"))
    return p


async def mother(p: Principal = Depends(session_principal), db: AsyncSession = Depends(get_db)) -> Principal:
    if p.portal != "mother" or not p.mother_index:
        raise HTTPException(403, "Mother portal only")
    await apply_context(db, TenantContext(scope="mother", mother_index=p.mother_index))
    return p


async def voice_service(request: Request) -> None:
    """The voice agent authenticates with a service token (Authorization: Bearer)."""
    auth = request.headers.get("authorization", "")
    token = auth.removeprefix("Bearer ").strip()
    if not token or not constant_time_equals(hash_token(token), hash_token(get_settings().voice_service_token)):
        raise HTTPException(401, "Invalid service token")


# --- rate limiting ------------------------------------------------------------------

class RateLimiter:
    """In-process sliding window. Production with several workers: move to Redis."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, per_seconds: int) -> None:
        t = time.monotonic()
        q = self._hits[key]
        while q and q[0] <= t - per_seconds:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Too many attempts. Please wait and try again.")
        q.append(t)

    def reset(self) -> None:
        self._hits.clear()


limiter = RateLimiter()
