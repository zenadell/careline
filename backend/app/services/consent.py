"""What a mother agreed to. The newest answer counts."""

from __future__ import annotations

from sqlalchemy import select

from ..models import Consent


async def latest_consent(db, patient_id, consent_type: str) -> bool:
    row = (await db.execute(select(Consent).where(Consent.patient_id == patient_id,
                                                   Consent.consent_type == consent_type)
                            .order_by(Consent.recorded_at.desc()).limit(1))).scalar_one_or_none()
    return bool(row and row.granted)
