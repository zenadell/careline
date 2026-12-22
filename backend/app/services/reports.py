"""Facility report numbers, counted in the database so they stay right past 200 rows."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Alert, Call, FollowUp


def _rate(n: int, total: int) -> float | None:
    """Percentage with one decimal. None when there is nothing to measure (never a misleading 0%)."""
    return round(100 * n / total, 1) if total else None


async def _by_status(db: AsyncSession, model, *where) -> Counter:
    rows = await db.execute(select(model.status, func.count()).where(*where).group_by(model.status))
    return Counter(dict(rows.all()))


async def facility_report(db: AsyncSession, days: int) -> dict:
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    calls = await _by_status(db, Call, Call.created_at >= since, Call.call_type != "family_alert")
    fus = await _by_status(db, FollowUp, FollowUp.scheduled_at.between(since, now),
                           FollowUp.call_type != "family_alert")
    answered, missed_calls = calls["completed"], calls["no_answer"] + calls["failed"]
    done, missed = fus["completed"], fus["no_answer"] + fus["failed"] + fus["blocked"]

    minutes = func.extract("epoch", Alert.resolved_at - Alert.created_at) / 60
    median, resolved = (await db.execute(select(func.percentile_cont(0.5).within_group(minutes), func.count()).where(
        Alert.created_at >= since, Alert.resolved_at.is_not(None)))).one()
    # The first explanation reads "Severe headache: ..."; the part before the colon is the category.
    first = func.split_part(Alert.explanation[0].astext, ":", 1)
    categories = (await db.execute(select(first, func.count()).where(Alert.created_at >= since)
                                   .group_by(first).order_by(func.count().desc(), first))).all()
    return {
        "days": days,
        "completion_rate": _rate(done, done + missed), "missed_rate": _rate(missed, done + missed),
        "response_rate": _rate(answered, answered + missed_calls),
        "median_resolution_minutes": round(float(median), 1) if median is not None else None,
        "alert_categories": [{"label": label or "Other", "count": n} for label, n in categories],
        "counts": {"follow_ups_due": done + missed, "follow_ups_completed": done, "follow_ups_missed": missed,
                   "calls": sum(calls.values()), "calls_answered": answered, "calls_missed": missed_calls,
                   "alerts": sum(n for _, n in categories), "alerts_resolved": resolved},
    }
