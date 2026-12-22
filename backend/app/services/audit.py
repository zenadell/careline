"""Tamper-evident audit log. Each row's hash covers its content and the previous
row's hash; changing or deleting any row breaks the chain (verify_chain)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


_CHAIN_LOCK = 4_242_001  # advisory lock id: one writer at a time keeps the chain linear


def _digest(prev_hash: str, at: datetime, actor_type: str, actor_id: str, hospital_id: str,
            action: str, entity_type: str, entity_id: str, details: dict) -> str:
    body = json.dumps(
        [prev_hash, at.astimezone(timezone.utc).isoformat(), actor_type, actor_id, hospital_id,
         action, entity_type, entity_id, details],
        sort_keys=True, separators=(",", ":"), default=str,
    )
    return hashlib.sha256(body.encode()).hexdigest()


async def record(
    db: AsyncSession,
    action: str,
    *,
    actor_type: str,
    actor_id: str | uuid.UUID | None = "",
    hospital_id: uuid.UUID | None = None,
    entity_type: str = "",
    entity_id: str | uuid.UUID | None = "",
    ip: str = "",
    details: dict | None = None,
) -> None:
    """Never put patient-identifying values (names, phones, words) in details."""
    details = details or {}
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _CHAIN_LOCK})
    prev = (await db.execute(text("SELECT audit_last_hash()"))).scalar_one()
    at = datetime.now(timezone.utc)
    h = _digest(prev, at, actor_type, str(actor_id or ""), str(hospital_id or ""), action,
                entity_type, str(entity_id or ""), details)
    await db.execute(
        text("SELECT audit_append(:at, :at_, :aid, :hid, :act, :et, :eid, :ip, CAST(:d AS jsonb), :prev, :h)"),
        {"at": at, "at_": actor_type, "aid": str(actor_id or ""), "hid": hospital_id, "act": action,
         "et": entity_type, "eid": str(entity_id or ""), "ip": ip, "d": json.dumps(details, default=str),
         "prev": prev, "h": h})


async def verify_chain(db: AsyncSession) -> dict:
    rows = (await db.execute(text("SELECT * FROM audit_chain()"))).mappings().all()
    prev = "0" * 64
    for r in rows:
        expected = _digest(prev, r["at"], r["actor_type"], r["actor_id"], str(r["hospital_id"] or ""),
                           r["action"], r["entity_type"], r["entity_id"], r["details"])
        if r["prev_hash"] != prev or r["hash"] != expected:
            return {"ok": False, "entries": len(rows), "broken_at_id": r["id"]}
        prev = r["hash"]
    return {"ok": True, "entries": len(rows), "broken_at_id": None}
