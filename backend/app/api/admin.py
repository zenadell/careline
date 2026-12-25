"""Central admin portal. Admins see facilities, users and de-identified metrics.
They have NO route to identifiable patient records (break-glass access is a Level 2
feature that needs separate authorisation and auditing)."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, time, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import get_db
from ..models import CallSettings, Hospital, Membership, User
from ..rules.engine import RULES_VERSION
from ..schemas import CallSettingsIn, HospitalCallsIn
from ..security import Principal, client_ip, platform_admin, reset_password, sign_out_everywhere
from ..services import audit, call_settings, scheduler, sms, sms_phone, voice_line

log = logging.getLogger("careline.admin")
router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


async def _audit(db, p: Principal, request: Request, action: str, entity_type: str, entity_id, hospital_id=None, **d):
    await audit.record(db, action, actor_type="user", actor_id=p.user_id, hospital_id=hospital_id,
                       entity_type=entity_type, entity_id=entity_id, ip=client_ip(request), details=d)


@router.get("/stats")
async def stats(p: Principal = Depends(platform_admin), db: AsyncSession = Depends(get_db, scope="function")):
    return (await db.execute(text("SELECT platform_stats()"))).scalar_one()


@router.get("/hospitals")
async def hospitals(status: str = Query("", max_length=20), p: Principal = Depends(platform_admin),
                    db: AsyncSession = Depends(get_db, scope="function")):
    activity = {r.hospital_id: r for r in (await db.execute(text("SELECT * FROM hospital_activity()"))).all()}
    stmt = select(Hospital).order_by(Hospital.created_at.desc(), Hospital.name)
    if status:
        stmt = stmt.where(Hospital.status == status)
    out = []
    for h in (await db.execute(stmt)).scalars():
        a = activity.get(h.id)
        out.append({"id": str(h.id), "name": h.name, "slug": h.slug, "status": h.status,
                    "facility_type": h.facility_type, "state": h.state, "lga": h.lga, "address": h.address,
                    "phone": h.phone, "email": h.email, **_calls_row(h),
                    "created_at": h.created_at, "approved_at": h.approved_at,
                    "patients": a.patients if a else 0, "open_alerts": a.open_alerts if a else 0,
                    "calls": a.calls if a else 0})
    return out


@router.post("/hospitals/{hospital_id}/{action}")
async def hospital_action(hospital_id: uuid.UUID, action: str, request: Request,
                          p: Principal = Depends(platform_admin), db: AsyncSession = Depends(get_db, scope="function")):
    target = {"approve": "approved", "suspend": "suspended", "reject": "rejected", "reinstate": "approved"}.get(action)
    if target is None:
        raise HTTPException(404, "Unknown action")
    h = await db.get(Hospital, hospital_id, with_for_update=True)
    if h is None:
        raise HTTPException(404, "Hospital not found")
    allowed = {"approve": {"pending"}, "reject": {"pending"}, "suspend": {"approved"}, "reinstate": {"suspended"}}
    if h.status not in allowed[action]:
        raise HTTPException(409, f"Cannot {action} a hospital that is {h.status}")
    h.status = target
    if action == "approve":
        h.approved_at, h.approved_by = datetime.now(timezone.utc), p.user_id
    await _audit(db, p, request, f"hospital.{action}", "hospital", h.id, hospital_id=h.id)
    return {"id": str(h.id), "status": h.status}


def _calls_row(h: Hospital) -> dict:
    return {"voice": h.voice, "checkin_time": f"{h.checkin_time:%H:%M}", "languages": h.languages,
            "sms_escalation": h.sms_escalation}


@router.patch("/hospitals/{hospital_id}")
async def hospital_calls(hospital_id: uuid.UUID, body: HospitalCallsIn, request: Request,
                         p: Principal = Depends(platform_admin), db: AsyncSession = Depends(get_db, scope="function")):
    """How this facility calls: voice, time and languages. The facility can change them too, in its own settings."""
    h = await db.get(Hospital, hospital_id, with_for_update=True)
    if h is None:
        raise HTTPException(404, "Hospital not found")
    changes = body.model_dump(exclude_none=True)
    if "checkin_time" in changes:
        changes["checkin_time"] = time.fromisoformat(changes["checkin_time"])
    for k, v in changes.items():
        setattr(h, k, v)
    await _audit(db, p, request, "hospital.calls", "hospital", h.id, hospital_id=h.id,
                 **{k: v for k, v in _calls_row(h).items() if k in changes})
    return {"id": str(h.id)} | _calls_row(h)


def _call_settings_row(s: CallSettings) -> dict:
    return {k: getattr(s, k) for k in CallSettingsIn.model_fields} | {"updated_at": s.updated_at}


@router.get("/call-settings")
async def get_call_settings(p: Principal = Depends(platform_admin), db: AsyncSession = Depends(get_db, scope="function")):
    return _call_settings_row(await call_settings.load(db))


@router.patch("/call-settings")
async def change_call_settings(body: CallSettingsIn, request: Request, p: Principal = Depends(platform_admin),
                               db: AsyncSession = Depends(get_db, scope="function")):
    """Used from the next call on."""
    s = await db.get(CallSettings, 1, with_for_update=True)
    changes = {k: v for k, v in body.model_dump(exclude_none=True).items() if v != getattr(s, k)}
    if changes:
        for k, v in changes.items():
            setattr(s, k, v)
        s.updated_at = datetime.now(timezone.utc)
        await _audit(db, p, request, "call_settings.updated", "call_settings", 1, **changes)
    return _call_settings_row(s)


@router.post("/voice-agent/wake")
async def wake_voice_agent(p: Principal = Depends(platform_admin)):
    """The free LiveKit plan switches the agent off between calls. Before a demo it can be woken up."""
    try:
        seconds = await voice_line.wake()
    except Exception as e:
        log.warning("could not reach LiveKit: %s", e)
        raise HTTPException(503, "LiveKit cannot be reached. Check the internet connection.") from None
    if seconds is None:
        raise HTTPException(504, "She has not answered yet. Try again in half a minute. If she still does not, choose This computer.")
    return {"seconds": round(seconds, 1)}


@router.get("/users")
async def users(p: Principal = Depends(platform_admin), db: AsyncSession = Depends(get_db, scope="function")):
    mems: dict[uuid.UUID, list] = {}
    for m, name in (await db.execute(select(Membership, Hospital.name).join(Hospital, Hospital.id == Membership.hospital_id))).all():
        mems.setdefault(m.user_id, []).append({"hospital": name, "role": m.role, "active": m.is_active})
    rows = (await db.execute(select(User).order_by(User.created_at.desc()))).scalars().all()
    return [{"id": str(u.id), "email": u.email, "full_name": u.full_name, "kind": u.kind, "is_active": u.is_active,
             "mfa_enabled": u.mfa_enabled, "locked": bool(u.locked_until and u.locked_until > datetime.now(timezone.utc)),
             "last_login_at": u.last_login_at, "memberships": mems.get(u.id, [])} for u in rows]


@router.post("/users/{user_id}/{action}")
async def user_action(user_id: uuid.UUID, action: str, request: Request, p: Principal = Depends(platform_admin),
                      db: AsyncSession = Depends(get_db, scope="function")):
    if action not in {"disable", "enable", "unlock", "reset-password"}:
        raise HTTPException(404, "Unknown action")
    if user_id == p.user_id:
        raise HTTPException(400, "You cannot change your own account here")
    u = await db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "User not found")
    out = {"ok": True}
    if action == "disable":
        u.is_active = False
        await sign_out_everywhere(db, u.id)
    elif action == "reset-password":
        out["temporary_password"] = await reset_password(db, u)
    elif action == "enable":
        u.is_active = True
    else:
        u.locked_until, u.failed_logins = None, 0
    await _audit(db, p, request, f"user.{action.replace('-', '_')}", "user", u.id)
    return out


@router.get("/services")
async def services(p: Principal = Depends(platform_admin), db: AsyncSession = Depends(get_db, scope="function")):
    """Telephony and AI service monitoring."""
    s = get_settings()
    db_ok = (await db.execute(text("SELECT 1"))).scalar_one() == 1
    st = (await db.execute(text("SELECT platform_stats()"))).scalar_one()
    return {
        "database": {"ok": db_ok},
        "telephony": {"provider": s.telephony, "configured": s.telephony == "simulated" or bool(s.livekit_url),
                      "calls": st.get("calls") or {}, "calls_last_24h": st.get("calls_last_24h")},
        "sms": {"codes": sms.can_send_codes(), "our_phone": sms_phone.connected(), "alerts": sms.can_send_alerts(""), **sms.state},
        "scheduler": {"enabled": s.scheduler_enabled, **scheduler.state},
        "voice_agent": {"place": (await call_settings.load(db)).agent_place, "service_token_set": bool(s.voice_service_token)},
        "rules_engine": {"version": RULES_VERSION},
    }


@router.get("/audit")
async def audit_log(limit: int = Query(200, ge=1, le=1000), p: Principal = Depends(platform_admin),
                    db: AsyncSession = Depends(get_db, scope="function")):
    rows = (await db.execute(text("SELECT * FROM audit_all(:n)"), {"n": limit})).mappings().all()
    return [{"id": r["id"], "at": r["at"], "actor_type": r["actor_type"], "actor_id": r["actor_id"],
             "hospital_id": str(r["hospital_id"]) if r["hospital_id"] else None, "action": r["action"],
             "entity_type": r["entity_type"], "entity_id": r["entity_id"], "ip": r["ip"], "details": r["details"]}
            for r in rows]


@router.get("/audit/verify")
async def audit_verify(p: Principal = Depends(platform_admin), db: AsyncSession = Depends(get_db, scope="function")):
    return await audit.verify_chain(db)
