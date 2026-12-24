"""How CareLine calls, for every facility. Changed in the admin portal (Call settings), used from the next call on."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ..models import CallSettings


async def load(db: AsyncSession) -> CallSettings:
    return await db.get(CallSettings, 1) or CallSettings(
        id=1, automatic_calls=True, ring_minutes=5, tries=3, retry_minutes=120, clinic_sounds=True, small_sounds=True,
        jokes=True, agent_place="computer")
