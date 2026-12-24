"""Database engine and per-request transactions.

Every request runs in ONE transaction. Before any query, the tenant context
(hospital, scope, mother phone index) is set with set_config(..., is_local=true),
so PostgreSQL row-level security filters every table for the rest of that
transaction and the setting disappears at commit."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from .config import get_settings


@lru_cache
def engine() -> AsyncEngine:
    return create_async_engine(get_settings().database_url, pool_pre_ping=True, pool_size=10, max_overflow=10)


@lru_cache
def sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine(), expire_on_commit=False)


@dataclass(frozen=True)
class TenantContext:
    hospital_id: uuid.UUID | None = None
    scope: str = ""  # "" | hospital | platform | mother | family | auth | service | system
    mother_index: str | None = None


async def apply_context(db: AsyncSession, ctx: TenantContext) -> None:
    await db.execute(
        text("SELECT set_config('app.hospital_id', :h, true), set_config('app.scope', :s, true),"
             " set_config('app.mother_index', :m, true)"),
        {"h": str(ctx.hospital_id) if ctx.hospital_id else "", "s": ctx.scope, "m": ctx.mother_index or ""},
    )


@asynccontextmanager
async def transaction(ctx: TenantContext | None = None) -> AsyncIterator[AsyncSession]:
    """A transaction with a tenant context, for background jobs and services."""
    async with sessionmaker()() as db:
        async with db.begin():
            await apply_context(db, ctx or TenantContext())
            yield db


async def get_db() -> AsyncIterator[AsyncSession]:
    """One transaction per request, committed on success. Always as `Depends(get_db, scope="function")`: then it is committed BEFORE the
    answer goes out. Without that, FastAPI commits after it: on the live server a code was refused that the nurse had just been given,
    and a commit that fails would have been reported as done."""
    async with sessionmaker()() as db:
        async with db.begin():
            await apply_context(db, TenantContext())
            yield db


@asynccontextmanager
async def at_hospital(db: AsyncSession, hospital_id: uuid.UUID) -> AsyncIterator[None]:
    """A few steps at another facility, in the same transaction. Before and after, only the own one is visible."""
    await db.flush()
    before = (await db.execute(text("SELECT current_setting('app.hospital_id', true) h, current_setting('app.scope', true) s,"
                                    " current_setting('app.mother_index', true) m"))).one()
    await apply_context(db, TenantContext(hospital_id=hospital_id, scope="service"))
    try:
        yield
        await db.flush()
    finally:
        await apply_context(db, TenantContext(hospital_id=uuid.UUID(before.h) if before.h else None, scope=before.s or "",
                                              mother_index=before.m or None))


_jobs: set[asyncio.Task] = set()


def after_commit(db: AsyncSession, job: Callable[[], Awaitable[object]]) -> None:
    """Starts when what was just written is saved, and nobody waits for it."""
    def start(_session) -> None:
        task = asyncio.create_task(job())
        _jobs.add(task)
        task.add_done_callback(_jobs.discard)
    event.listen(db.sync_session, "after_commit", start, once=True)


async def jobs_done() -> None:
    """For the tests: wait until everything that was started is done."""
    while _jobs:
        await asyncio.gather(*_jobs)
