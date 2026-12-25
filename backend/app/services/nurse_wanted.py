"""A woman in danger is on the line with the AI, and a nurse must come on that very call.

On 25 December her water had broken, she was alone, and her brother did not pick up. She was told that "the nurses will call you", to
go "with any driver or neighbour", and the call was over. All that had really happened was one more line on a screen that nobody saw.

So from the moment the rules engine says red:
1. The screens of her clinic ring, and so does every phone or computer of its nurses that has said yes, also while CareLine is closed.
2. The first nurse who presses the button comes on the call. The AI says who is there and leaves. She never has to call again.
3. Nobody at her clinic reacts and she cannot come by herself: the next nearest CareLine hospitals get her case, and ring too.
4. Her call is over and still nobody has her: it goes on ringing, and now the button calls her.

The AI does not say goodbye before that (voice-agent: controller.py). It stops when somebody has her, or her family has said yes."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import TenantContext, after_commit, at_hospital, transaction
from ..models import Alert, Call, Hospital, Patient, Pregnancy, User
from ..rules.engine import SYMPTOM_CODES
from ..rules.pregnancy import gestational_weeks
from . import audit, push, voice_line, webcall

log = logging.getLogger("careline.nurse_wanted")

OVER = ("completed", "no_answer", "failed")
LOOKS = 2.0  # seconds
PHONES_AGAIN = 10.0  # seconds between two rings of the nurses' phones while she is on the line
AND_AFTER_THE_CALL = 30.0
NEXT_HOSPITAL_AFTER, MORE_HOSPITALS = 35.0, 2  # seconds without a nurse, and how many others are asked, one after the other
RINGS_FOR = timedelta(minutes=30)
CONNECTS_WITHIN = 45.0
GONE = 4  # looks without one of them. On bad internet somebody can be away for a moment


def _now() -> datetime:
    return datetime.now(timezone.utc)


def what_is_wanted(alert: Alert, call: Call | None) -> str:
    """"join": she is on the line with the AI, also if a nurse here has the case and has not talked to her yet. "call": she is not on the
    line any more, and nobody has her. "": a nurse talks to her, or she is on her way, or her family is."""
    if call is None or alert.severity != "red" or alert.status == "resolved" or alert.can_go or alert.family in ("coming", "hospital"):
        return ""
    if call.status == "in_progress":
        return "" if call.nurse_id else "join"
    stuck = alert.status == "open" and (alert.can_go is False or alert.take_over_at)
    return "call" if call.status in OVER and stuck and _now() - (call.ended_at or call.created_at) < RINGS_FOR else ""


# --- what rings on the screens of a facility -----------------------------------------------------------------------------------

async def _signs(db: AsyncSession, call: Call) -> list[str]:
    from .clinical import what_she_said  # it uses this module too

    return [SYMPTOM_CODES.get(code, code) if code != "other" else s.words for code, s in (await what_she_said(db, call.id)).items() if s.present]


async def _family_now(db: AsyncSession, alert: Alert) -> str:
    from . import help as getting_help

    contact = await getting_help.contact_of(db, alert.patient_id)
    if contact is None:
        return "Nobody of her family is on file."
    who = f"{contact.name} ({contact.relationship})" if contact.relationship else contact.name
    return {"calling": f"CareLine is ringing {who}.", "talking": f"CareLine is talking to {who}.", "cannot": f"{who} cannot bring her.",
            "not_reached": f"{who} does not answer.", "silent": f"{who} cannot be reached by CareLine. Please ring them: {contact.phone}."
            }.get(await getting_help.family_for_the_screens(db, alert, contact), "CareLine is asking her if somebody can bring her.")


async def _row(db: AsyncSession, alert: Alert, need: str, call: Call) -> dict:
    pt = await db.get(Patient, call.patient_id) if call.patient_id else None
    lmp = (await db.execute(select(Pregnancy.lmp).where(Pregnancy.patient_id == pt.id, Pregnancy.status == "active")
                            .order_by(Pregnancy.created_at.desc()).limit(1))).scalar_one_or_none() if pt else None
    return {"alert_id": str(alert.id), "need": need, "rings": alert.status == "open", "name": pt.full_name if pt else "Unregistered caller",
            "patient_id": str(pt.id) if pt else None, "weeks": gestational_weeks(lmp, date.today()) if lmp else None,
            "signs": await _signs(db, call), "family": await _family_now(db, alert), "from_facility": None,
            "waiting_seconds": max(0, round((_now() - alert.created_at).total_seconds()))}


async def at_this_facility(db: AsyncSession) -> list[dict]:
    """Who needs a nurse right now. Asked by every open dashboard, so there must be nothing to do on a normal day. RLS: only its own."""
    alerts = (await db.execute(select(Alert).where(
        Alert.severity == "red", Alert.status != "resolved", Alert.source.in_(("call", "referral")), Alert.created_at > _now() - timedelta(hours=2))
        .order_by(Alert.created_at.desc()).limit(10))).scalars().all()
    out, seen = [], set()
    for a in alerts:
        if a.source == "call":
            call = await db.get(Call, a.call_id) if a.call_id else None
            if (need := what_is_wanted(a, call)) and (call.patient_id is None or call.patient_id not in seen):  # she has called twice
                seen.add(call.patient_id)
                out.append(await _row(db, a, need, call))
        elif a.handover:
            sent = json.loads(a.handover)
            async with at_hospital(db, uuid.UUID(sent["from"]["id"])):
                hers = await db.get(Alert, a.parent_id)
                call = await db.get(Call, hers.call_id) if hers and hers.call_id else None
                need = what_is_wanted(hers, call) if hers else ""
                row = await _row(db, hers, need, call) if need == "join" else None  # afterwards: her number is in the alert
            if row:
                out.append(row | {"alert_id": str(a.id), "patient_id": None, "from_facility": sent["from"]["name"], "rings": a.status == "open"})
    return sorted(out, key=lambda r: not r["rings"])


# --- a nurse comes on the call -----------------------------------------------------------------------------------------------

_joining: dict[uuid.UUID, uuid.UUID] = {}  # call -> the facility of the nurse who has pressed the button


async def join(db: AsyncSession, alert_id: uuid.UUID, *, user_id: uuid.UUID, hospital_id: uuid.UUID) -> dict:
    """The first nurse gets it, at her own clinic or at another hospital that was asked."""
    mine = await db.get(Alert, alert_id)
    if mine is None or not (mine.call_id or mine.handover):
        raise HTTPException(404, "Alert not found")
    home = uuid.UUID(json.loads(mine.handover)["from"]["id"]) if mine.handover else mine.hospital_id
    async with at_hospital(db, home):
        case = await db.get(Alert, mine.parent_id) if mine.parent_id else mine
        call = await db.get(Call, case.call_id, with_for_update=True, populate_existing=True) if case and case.call_id else None
        if call is None or call.status != "in_progress":
            raise HTTPException(409, "She is not on the line any more. Please call her.")
        if call.nurse_id:
            raise HTTPException(409, "A colleague is talking to her already.")
        call.nurse_id, call.joined_at = user_id, _now()
        call.started_at = call.started_at or call.created_at  # on an ordinary phone nobody has pressed "answer"
        call_id = call.id
        _joining[call_id] = hospital_id
        await audit.record(db, "call.nurse_joins", actor_type="user", actor_id=user_id, hospital_id=home, entity_type="call", entity_id=call_id,
                           details={"from_hospital": str(hospital_id)})

    async def until_the_end() -> None:
        voice_line.in_background(follow(call_id, home, alert_id, hospital_id))
    after_commit(db, until_the_end)
    return {"call_id": str(call_id), "joins": True} | webcall.talk_pass(str(call_id), webcall.NURSE)


async def _took(call_id: uuid.UUID, home: uuid.UUID, alert_id: uuid.UUID, at: uuid.UUID) -> None:
    """The nurse is on the line. Only now is it true that somebody has her."""
    from . import help as getting_help

    async with transaction(TenantContext(hospital_id=home, scope="system")) as db:
        call = await db.get(Call, call_id)
        case = (await db.execute(select(Alert).where(Alert.call_id == call_id).with_for_update())).scalar_one()
        async with at_hospital(db, at):
            mine = await db.get(Alert, alert_id, with_for_update=True)
            if mine.status == "open":
                mine.status, mine.acknowledged_by, mine.acknowledged_at = "acknowledged", call.nurse_id, _now()
                mine.assigned_to = mine.assigned_to or call.nurse_id
        case.taken_by_id = at
        if at != home:
            case.family, case.take_over_at, case.go_to_id = "hospital", None, at
        await audit.record(db, "call.joined_by_nurse", actor_type="user", actor_id=call.nurse_id, hospital_id=home, entity_type="call",
                           entity_id=call_id)
        await getting_help.no_other_hospital(db, case, but=at)


async def _nobody_came(call_id: uuid.UUID, home: uuid.UUID) -> None:
    """The button was pressed, and that nurse's page never reached the call: it rings again, for everybody."""
    async with transaction(TenantContext(hospital_id=home, scope="system")) as db:
        call = await db.get(Call, call_id, with_for_update=True)
        if call.status not in OVER:
            call.nurse_id = call.joined_at = None
        alert = (await db.execute(select(Alert).where(Alert.call_id == call_id))).scalar_one()
        start(db, alert, call)


async def follow(call_id: uuid.UUID, home: uuid.UUID, alert_id: uuid.UUID, at: uuid.UUID) -> None:
    """From the button until one of them hangs up. The AI leaves by itself as soon as it sees the nurse."""
    from . import nurse_calls

    began, came, away = time.monotonic(), False, 0
    while True:
        await asyncio.sleep(nurse_calls.LOOKS)
        here = await webcall.who_is_in(str(call_id))
        if here is None:
            continue
        if not came:
            if webcall.NURSE in here:
                came = True
                await _took(call_id, home, alert_id, at)
            elif time.monotonic() - began > CONNECTS_WITHIN:
                if webcall.HER in here:
                    return await _nobody_came(call_id, home)
                came = True  # she is gone too, so it is closed below
            continue
        away = away + 1 if not {webcall.HER, webcall.NURSE} <= here else 0
        async with transaction(TenantContext(hospital_id=home, scope="system")) as db:
            call = await db.get(Call, call_id)
            if call.status in OVER:
                return
        if away >= GONE:
            async with transaction(TenantContext(hospital_id=home, scope="system")) as db:
                return await nurse_calls.over(db, await db.get(Call, call_id, with_for_update=True), actor="nurse_wanted")


# --- until somebody comes ------------------------------------------------------------------------------------------------------

_looking: set[uuid.UUID] = set()


def start(db: AsyncSession, alert: Alert, call: Call) -> None:
    """Called when it becomes red. It ends by itself."""
    if not get_settings().scheduler_enabled:
        return
    alert_id, home = alert.id, alert.hospital_id

    async def begin() -> None:
        if alert_id not in _looking:
            _looking.add(alert_id)
            voice_line.in_background(_look(alert_id, home))
    after_commit(db, begin)


async def _look(alert_id: uuid.UUID, home: uuid.UUID) -> None:
    began, last_ring, rang = time.monotonic(), -PHONES_AGAIN, set()
    last_asked = began
    try:
        while time.monotonic() - began < RINGS_FOR.total_seconds():
            async with transaction(TenantContext(hospital_id=home, scope="system")) as db:
                alert = await db.get(Alert, alert_id)
                call = await db.get(Call, alert.call_id)
                need = what_is_wanted(alert, call) if alert.status == "open" else ""
                sent_to = [alert.go_to_id] if alert.go_to_id else []  # she is in another town: the hospital there has her case already
                places = [home, *sent_to, *(uuid.UUID(a["id"]) for a in alert.also_asked)]
                if need and alert.can_go is False and len(alert.also_asked) < MORE_HOSPITALS \
                        and time.monotonic() - last_asked >= NEXT_HOSPITAL_AFTER:
                    from . import help as getting_help

                    last_asked = time.monotonic()
                    if (hospital := await getting_help.ask_the_next_hospital(db, alert, call)) is not None:
                        places.append(hospital.id)
                        last_ring = -PHONES_AGAIN  # its phones ring now
            if not need:  # if the nurse who pressed the button never arrives, `_nobody_came` starts it again
                await push.tell_nurses(rang, "taken")
                return
            pause = PHONES_AGAIN if need == "join" else AND_AFTER_THE_CALL
            if time.monotonic() - last_ring >= pause:
                last_ring = time.monotonic()
                rang |= await push.tell_nurses(set(places), "nurse")
            await asyncio.sleep(LOOKS)
    except Exception:
        log.exception("looking for a nurse for alert %s broke off", alert_id)
    finally:
        _looking.discard(alert_id)


# --- what the AI may say about it ------------------------------------------------------------------------------------------------

async def nurse_now(db: AsyncSession, alert: Alert, call: Call) -> dict:
    """`nurse`: "asked" (it rings, nobody has reacted), "joining" (she has pressed the button), "has_case", or "" after a nurse has closed it."""
    home = await db.get(Hospital, alert.hospital_id)
    out = {"nurse": "asked", "nurse_name": "", "nurse_at": home.name, "also_asked": [a["name"] for a in alert.also_asked]}
    if call.nurse_id:
        state, who = "joining", call.nurse_id
    elif alert.status != "open":
        state, who = "has_case", alert.acknowledged_by
    elif alert.family == "hospital" or alert.taken_by_id:
        state, who = "has_case", None
    else:
        return out
    if where := (_joining.get(call.id) if state == "joining" else None) or alert.taken_by_id or (alert.go_to_id if alert.family == "hospital" else None):
        at = await db.get(Hospital, where)
        out["nurse_at"] = at.name if at else home.name
    user = await db.get(User, who) if who else None
    return out | {"nurse": state, "nurse_name": user.full_name if user else ""}
