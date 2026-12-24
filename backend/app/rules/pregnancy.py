"""Pregnancy dates. Plain code: the AI never does date maths."""

from __future__ import annotations

from datetime import date, timedelta

# WHO 2016 ANC model: 8 contacts.
ANC_CONTACT_WEEKS = [12, 20, 26, 30, 34, 36, 38, 40]
PNC_DAYS = [1, 3, 10, 42]  # 24 h, day 3, days 7-14, week 6 (WHO postnatal contacts)


def edd_from_lmp(lmp: date) -> date:
    """Naegele's rule: LMP + 280 days."""
    return lmp + timedelta(days=280)


def gestational_weeks(lmp: date, on: date) -> int:
    return max(0, (on - lmp).days // 7)


def age_on(born: date | None, on: date) -> int | None:
    if born is None:
        return None
    return on.year - born.year - ((on.month, on.day) < (born.month, born.day))


def anc_schedule(lmp: date, today: date) -> list[tuple[int, int, date]]:
    """(contact number, week, date) for contacts that are still in the future."""
    out = []
    for n, wk in enumerate(ANC_CONTACT_WEEKS, start=1):
        d = lmp + timedelta(weeks=wk)
        if d >= today:
            out.append((n, wk, d))
    return out


def validate_lmp(lmp: date, today: date) -> None:
    if lmp > today:
        raise ValueError("last menstrual period cannot be in the future")
    if (today - lmp).days > 44 * 7:
        raise ValueError("last menstrual period is more than 44 weeks ago")
