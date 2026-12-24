"""What a nurse has to know after a call, in one look: what is wrong, in her own words, why it is urgent, what CareLine did about it,
what her family said, and what is still to be done.

Everything here is put together by code from what was written down during the call. The AI's own summary is only one line of it."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Alert, Assessment, Call, EmergencyContact, FollowUp, Hospital, Patient, Pregnancy, SymptomObservation, User
from ..rules.engine import CONFIDENCE_THRESHOLD, SYMPTOM_CODES, WHY
from . import clinical
from . import help as getting_help

# The questions of a check-in: any of the codes answers it.
PREGNANT = {("severe_headache",): "headache", ("blurred_vision",): "her eyes", ("swelling_face_hands", "swelling_legs_feet"): "swelling",
            ("vaginal_bleeding",): "bleeding", ("fever",): "fever", ("severe_abdominal_pain",): "belly pain",
            ("reduced_fetal_movement", "no_fetal_movement"): "the baby's movements", ("missed_medicine",): "her tablets"}
DELIVERED = {("heavy_bleeding_after_birth",): "bleeding", ("fever",): "fever", ("foul_smelling_discharge",): "bad-smelling discharge",
             ("severe_headache",): "headache", ("blurred_vision",): "her eyes", ("baby_not_feeding",): "the baby's feeding",
             ("baby_fever",): "the baby's temperature", ("baby_breathing_problem",): "the baby's breathing",
             ("baby_yellow_skin",): "yellow skin of the baby", ("feeling_very_sad",): "her mood"}
FROM_WEEK_20 = "the baby's movements"
# What the reason for a danger sign (engine.WHY) asks for first. Needs sign-off by a clinician, like the rules.
# What the voice agent sends when a call broke off: the same symptoms again, as a list of codes. The report has them in good English.
UNFINISHED = "The call ended before the assistant wrote a summary."
NO_SUMMARY = "The call ended before CareLine could sum it up. What she said is below, in her own words."
NO_NOTE = "No note was written. Calls between a nurse and a patient are not recorded."
STILL_BUSY = timedelta(minutes=15)  # after an alert: by then the call and the calls to her family are over
FIRST_CHECK = {**dict.fromkeys(["pre_eclampsia_headache_vision", "pre_eclampsia_headache_swelling", "pre_eclampsia_vision_swelling"],
                               "Measure her blood pressure as soon as she arrives."),
               "no_fetal_movement": "Listen to the baby's heart as soon as she arrives."}


def _first_name(name: str) -> str:
    return name.split()[0] if name else ""


SHORT = {"severe_headache": "headache", "blurred_vision": "blurry eyes", "swelling_face_hands": "swollen face or hands", "swelling_legs_feet": "swollen legs or feet",
         "vaginal_bleeding": "bleeding", "convulsions": "fits", "fainting": "fainting", "fever": "fever", "severe_abdominal_pain": "belly pain",
         "difficulty_breathing": "trouble breathing", "reduced_fetal_movement": "baby moves less", "no_fetal_movement": "baby does not move",
         "water_broke": "waters broken", "labour_pains": "labour pains", "foul_smelling_discharge": "bad-smelling discharge",
         "heavy_bleeding_after_birth": "heavy bleeding", "painful_urination": "pain when passing urine", "vomiting_persistent": "vomiting that does not stop",
         "baby_not_feeding": "baby does not feed", "baby_fever": "baby hot or very cold", "baby_breathing_problem": "baby breathes badly",
         "baby_convulsions": "baby has fits", "baby_yellow_skin": "baby is yellow", "feeling_very_sad": "very low mood",
         "missed_medicine": "not taking her tablets", "other": "another complaint"}


def _signs(codes) -> str:
    names = [SHORT.get(c, c) for c in codes]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def said_rows(said: dict) -> list[dict]:
    return [{"code": code, "sign": SYMPTOM_CODES.get(code, code), "words": s.words, "strong": s.strong, "still_there": s.still_there,
             "since": s.since, "sure": s.confidence >= CONFIDENCE_THRESHOLD} for code, s in said.items() if s.present]


async def alert_of(db: AsyncSession, call: Call) -> Alert | None:
    """The case that this call raised, or that her family was called about."""
    if call.call_type == "family_alert":
        fu = await db.get(FollowUp, call.follow_up_id) if call.follow_up_id else None
        return await db.get(Alert, fu.alert_id) if fu and fu.alert_id else None
    return (await db.execute(select(Alert).where(Alert.call_id == call.id))).scalars().first()


async def _not_asked(db: AsyncSession, call: Call, said: dict) -> list[str]:
    """Only for a check-in that has ended. What she answered on another call that day counts too: she is not asked twice."""
    if call.call_type != "checkin" or call.status != "completed" or not call.patient_id or not said:
        return []
    pg = (await db.execute(select(Pregnancy).where(Pregnancy.patient_id == call.patient_id).order_by(Pregnancy.created_at.desc()))).scalars().first()
    if pg is None or pg.status == "closed":
        return []
    known = set(said) | set((await db.execute(select(SymptomObservation.code).join(Call, Call.id == SymptomObservation.call_id).where(
        Call.patient_id == call.patient_id, Call.created_at.between(call.created_at - timedelta(hours=16), call.created_at)))).scalars())
    early = pg.status == "active" and pg.lmp and (call.created_at.date() - pg.lmp).days < 20 * 7
    return [about for codes, about in (PREGNANT if pg.status == "active" else DELIVERED).items()
            if not known & set(codes) and not (early and about == FROM_WEEK_20)]


def to_do(alert: Alert | None, *, level: str, said: dict, rules: list[str], her: str, phone: str, contact: EmergencyContact | None,
          to: Hospital | None, not_asked: list[str], asked_for: str = "") -> list[str]:
    """The next steps for the nurse. They follow from what has really happened, so they change as it goes on."""
    call_her = f"{her} on {phone}" if phone else her
    if alert and alert.status == "resolved":
        return []
    out: list[str] = []
    if level == "red" and alert:
        family = f"{_first_name(contact.name)} ({contact.relationship})" if contact and contact.relationship else contact.name if contact else "her family"
        ring_family = f"{_first_name(contact.name)} on {contact.phone}" if contact else "her family"
        there = f"to {to.name}" if to and to.id != alert.hospital_id else "here"
        if alert.family == "hospital":
            out.append(f"{to.name if to else 'The nearest hospital'} has taken charge of her. Ring them to hear how she is.")
        elif alert.take_over_at:
            why = {"cannot": f"{family} cannot bring her", "not_reached": f"{family} could not be reached"}.get(alert.family, "nobody can bring her")
            out.append(f"Call {call_her} NOW and find a way to get her {there}: {why}.")
        elif alert.family == "coming":
            out += [f"{family} said yes: they, or somebody they send, bring her {there}. Be ready to see her at once.",
                    f"If she does not arrive soon, call {ring_family}, then {call_her}."]
        elif alert.can_go:
            out += [f"She said that she is coming {there} by herself. Be ready to see her at once.", f"If she does not arrive soon, call {call_her}."]
        elif alert.family not in ("waiting", "calling") and datetime.now(timezone.utc) - alert.created_at > STILL_BUSY:
            out.append(f"Call {call_her} NOW: CareLine did not find out how she gets {there}.")
        else:
            out.append(f"CareLine is still finding out how she gets {there}. If nothing changes in a few minutes, call {call_her}.")
        out += list(dict.fromkeys(FIRST_CHECK[r] for r in rules if r in FIRST_CHECK))
    elif level == "amber":
        out.append(f"Call {call_her} back today.")
        if words := [s.words for code, s in said.items() if code == "other" and s.present and s.words]:
            out.append(f"She also told CareLine: “{'”, “'.join(words)}”.")
        if any(s.present and s.still_there is not False for code, s in said.items() if code in ("severe_headache", "blurred_vision", "swelling_face_hands")):
            out.append("Have her come today, so that her blood pressure is measured.")
        if (moves := said.get("reduced_fetal_movement")) and moves.present:
            out.append("Have her come today: the baby is moving less than usual.")
        if (tablets := said.get("missed_medicine")) and tablets.present:
            out.append("Ask why she does not take her tablets.")
    elif asked_for:
        out.append(f"Call {call_her} back.")
    if unsure := [SYMPTOM_CODES.get(code, code) for code, s in said.items() if s.present and s.confidence < CONFIDENCE_THRESHOLD]:
        out.append(f"Ask her again about: {', '.join(unsure).lower()}. Her answer was not clear.")
    if not_asked and level != "green":
        out.append(f"Ask her about {', '.join(not_asked)}: the call ended before that.")
    return out


def _title(level: str, call: Call, matched: list[str], said: dict) -> str:
    present = sorted((c for c, s in said.items() if s.present), key=list(SYMPTOM_CODES).index)
    signs = _signs(present)
    if level == "red":
        return f"Danger sign: {signs}" if signs else "Danger sign"
    if level == "amber":
        return f"Call her back today: {signs}" if signs else "Call her back today"
    if level == "undecided":
        return f"CareLine is still asking her about: {signs}" if signs else "CareLine is still asking her"
    if level == "green":
        return "Nothing worrying was reported"
    return {"no_answer": "She was not reached", "ringing": "Her phone is ringing", "in_progress": "She is talking to CareLine now",
            "queued": "The call has not started"}.get(call.status, "Her health was not checked on this call")


async def _family(db: AsyncSession, alert: Alert, contact: EmergencyContact | None) -> list[dict]:
    out = []
    for c in await getting_help.family_calls(db, alert):
        talk = json.loads(c.transcript) if c.transcript else []
        out.append({"call_id": str(c.id), "at": c.created_at, "status": c.status, "answered": c.started_at is not None,
                    "name": contact.name if contact else "Her family", "relationship": contact.relationship if contact else "",
                    "phone": contact.phone if contact else "", "summary": c.summary or "",
                    "words": [t["text"] for t in talk if t.get("role") == "user" and t.get("text")][:8]})
    return out


async def of_call(db: AsyncSession, call: Call) -> dict:
    """The whole case, seen from this call. A call to her family tells about the call that made us ring them."""
    alert = await alert_of(db, call)
    about = await db.get(Call, alert.call_id) if call.call_type == "family_alert" and alert and alert.call_id else call
    patient = await db.get(Patient, about.patient_id) if about.patient_id else None
    contact = await getting_help.contact_of(db, about.patient_id) if about.patient_id else None
    said = await clinical.what_she_said(db, about.id)
    last = (await db.execute(select(Assessment).where(Assessment.call_id == about.id).order_by(Assessment.created_at.desc()))).scalars().first()
    level = last.level if last else "undecided" if about.decide_by else "none"
    rules = last.matched_rules if last else []
    not_asked = await _not_asked(db, about, said)
    to = await db.get(Hospital, alert.go_to_id) if alert and alert.go_to_id else None
    phone = patient.phone if patient else about.caller_phone or ""
    steps = to_do(alert, level=level, said=said, rules=rules, her=_first_name(patient.full_name) if patient else "the caller", phone=phone,
                  contact=contact, to=to, not_asked=not_asked)
    nurse = (await db.get(User, about.nurse_id)).full_name.split(" (")[0] if about.nurse_id else ""
    title = _title(level, about, rules, said)
    if nurse:  # the AI was not on this call
        steps = []
        title = f"{nurse} spoke with her" if about.started_at else "She did not pick up"
    elif level == "none" and about.status in ("no_answer", "failed", "completed"):
        steps = [f"Her health was not checked. Call {_first_name(patient.full_name) if patient else 'them'} back{f' on {phone}' if phone else ''}."]
    return {
        "call_id": str(about.id), "at": about.created_at, "level": level, "title": title,
        "summary": NO_NOTE if nurse and about.ended_at and about.started_at and not about.summary else NO_SUMMARY if UNFINISHED in (about.summary or "") else about.summary or "", "why": list(dict.fromkeys(WHY[r] for r in rules if r in WHY)), "rules": last.explanation if last else [],
        "rule_ids": rules, "rules_version": last.rules_version if last else "",
        "said": said_rows(said), "denied": [SYMPTOM_CODES.get(code, code) for code, s in said.items() if not s.present and code != "other"],
        "not_asked": not_asked, "to_do": steps,
        "done": await getting_help.what_was_done(db, alert, about) if alert else [],
        "family": await _family(db, alert, contact) if alert and level == "red" else [],
        "goes_to": {"name": to.name, "address": to.address, "phone": to.phone, "here": to.id == alert.hospital_id} if to else None,
        "location": about.location or "", "location_matched": about.location_matched,
        "alert_id": str(alert.id) if alert else None, "alert_status": alert.status if alert else None,
    }


async def latest(db: AsyncSession, calls: list[Call]) -> dict | None:
    """For her page: the last call on which she really spoke with CareLine. `calls` has the newest first."""
    spoke = next((c for c in calls if c.call_type != "family_alert" and not c.nurse_id and c.started_at and (c.summary or c.status in ("completed", "in_progress"))), None)
    return await of_call(db, spoke) if spoke else None
