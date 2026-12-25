"""The logic behind the agent's tools, with no LiveKit dependency so it can be
unit-tested and driven by the offline simulator."""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import replace

from . import clock
from .backend import Backend
from .location import match_location
from .notes import (
    ASKED_ABOUT, SIGNS, Notes, asked_about, asks_something_else, call_back_in, can_go, how_bad, is_mild, must_go, sounds_bad, take_notes, topic, was_asked,
)
from .prompts import GREETING_NAME, checkin_questions
from .schema import (
    CallReport,
    CallType,
    Help,
    Language,
    LocationReport,
    Patient,
    SymptomReport,
    TriageLevel,
    TriageResult,
    reports,
)
from .triage_stub import RED_ALONE, score

log = logging.getLogger("careline.controller")

_LEVEL_ORDER = {TriageLevel.GREEN: 0, TriageLevel.AMBER: 1, TriageLevel.RED: 2}

FAILSAFE_URGENT = (
    "The CareLine system could not be reached, so nobody else knows about this yet: do not say that anybody was told. Tell them "
    "to go to the nearest hospital or clinic right now, with whoever is near them, a neighbour or a driver. Do not tell them "
    "they are fine. Ask if they can go now, then call get_help."
)
FAILSAFE_ROUTINE = (
    "The CareLine system could not be reached. Tell the patient a nurse will call her back today, and to go "
    "to the clinic at once if anything gets worse. Do not tell her she is fine."
)

CAN_THEY_GO = ("can they get there right now, by themselves or with somebody who is with them? As soon as they answer, also if the answer "
               "is no or they do not know, call get_help.")

# A danger sign that can wait for a few questions: when she has answered this often, it is decided with what is known.
ANSWERS_BEFORE_DECIDING = 6
# Her family's phone rings for one minute, and she stays on the line to hear if they pick up.
RINGS_FOR = 80.0
# They have picked up. In the call of 24 December, 18:01, she was told "take care now" five seconds later, and never heard that her
# husband's brother was on his way. So long she waits for the answer. After that the goodbye says who else knows.
TALKS_FOR = 150.0
KEPT_WAITING = 6  # so often a goodbye is sent back while she waits
STAY = ("Until then stay with her, one short, calm thing in each turn, and leave her time to breathe: who is near her now; that she sits, or lies "
        "down on her left side; that the door is open; that her clinic card and her phone are next to her.")
STAY_WHILE_IT_RINGS = "Do not say goodbye yet: the phone is ringing, and you are told in a moment if somebody picks up. " + STAY
BYE = ("Then a warm goodbye in your own words: keep the phone near, and call CareLine again at once if anything gets worse. "
       "Call finish_call in the same turn.")
STAY_WHILE_THEY_TALK = "Do not say goodbye yet: you are told in a moment what they answer. " + STAY

# The AI is sent back this many times for questions it skipped. After that a nurse follows up instead.
MAX_REMINDERS = 3
A_WEEK = 7 * 24 * 60  # minutes


PIDGIN = re.compile(r"\b(dey|wey|abeg|una|wetin|di|dis|dat|sabi|comot|pikin|belle|don(?!['’]t))\b|\bsweet for my\b|"
                    r"(?<!should )(?<!could )(?<!would )(?<!will )(?<!can )(?<!may )(?<!must )(?<!might )\bi be\b", re.IGNORECASE)
_HER_PIDGIN = re.compile(r"\b(dey|wey|abeg|una|wetin|sabi|comot|pikin|belle|na|don(?!['’]t)|no be|oga|make i)\b", re.IGNORECASE)
# Words that English needs and Pidgin does without: "it stopped" is "e don stop", "how are you" is "how you dey".
_HER_ENGLISH = re.compile(r"\b(it|it['’]s|is|are|am|i['’]m|was|were|been|has|had|have|i['’]ve|that['’]s|they['’]re|you['’]re|does|did|"
                          r"(is|are|was|were|does|did|do|have|has)n['’]t|(feel|do|talk|kick|bleed|tak|sleep|eat|go|pain|hurt|call)ing)\b",
                          re.IGNORECASE)


def speaks_english(heard: list[str]) -> bool:
    """She asked for English, or speaks it: in two answers, or clearly in one, and no Pidgin word lately. The model tends to
    drift to the language on her file, so this is worked out here and not left to it."""
    asked = [w for t in heard for w in re.findall(r"english|pidgin|hausa|yoruba|igbo", t.lower())]
    if asked:
        return asked[-1] == "english"
    english = [n for t in heard if (n := len(_HER_ENGLISH.findall(t)))]
    return (len(english) >= 2 or sum(english) >= 3) and not any(_HER_PIDGIN.search(t) for t in heard[-4:])


_HURTS = re.compile(r"\b(pain\w*|hurt\w*|blood|bleed\w*|fever|dizz\w+|vomit\w*|faint\w*|swell\w*|swollen|blur\w*|sick|weak|"
                    r"cry\w*|sad|afraid|scared|worried|died?|dead)\b", re.IGNORECASE)
_DENIED = re.compile(r"\b(no|not|never|nope|nothing|none|don['’]?t|didn['’]?t|isn['’]?t|without|a['’]a|babu|mba|rara)\b", re.IGNORECASE)


def hurts(text: str) -> bool:
    """She says something is wrong. "No pain" is good news."""
    return bool(_HURTS.search(text)) and not _DENIED.search(text)


def _key(r: SymptomReport) -> str:
    """"other" can repeat with different words; keep each one."""
    return r.code if r.code != "other" else f"other:{r.patient_words[:40]}"


_ONLY_A_TOE = re.compile(r"\b(toe|finger|toenail|insect|mosquito|bite)s?\b", re.IGNORECASE)
_LEG = re.compile(r"\b(legs?|foot|feet|ankles?|calf|calves)\b", re.IGNORECASE)
# She has been told where to go if it gets worse.
_WHERE_TO_GO = re.compile(r"clinic|hospital|health cent|asibiti|ìwòsàn|iwosan|ọgwụ|ogwu", re.IGNORECASE)


class CallController:
    def __init__(
        self,
        backend: Backend,
        call_type: CallType,
        patient: Patient | None = None,
        caller_phone: str | None = None,
        language: Language | None = None,
        call_id: str | None = None,
        told_earlier: Sequence[SymptomReport] = (),
    ) -> None:
        self.backend = backend
        self.call_type = call_type
        self.patient = patient
        self.caller_phone = caller_phone
        self.language = language or (patient.language if patient else Language.ENGLISH)
        self.call_id = call_id or f"call_{uuid.uuid4().hex[:12]}"
        self.symptoms: dict[str, SymptomReport] = {_key(r): r for r in told_earlier}  # she is not asked these again
        self.triage: TriageResult | None = None
        self.location: LocationReport | None = None
        self.help: Help | None = None  # after a danger sign: what CareLine has done about it
        self.can_go: bool | None = None  # and if they can get to the hospital by themselves
        self.ask_first: list[str] = []  # a danger sign is known and not decided yet: what has to be asked before
        self.news = ""  # what the AI must be told as soon as it can hear it without breaking off a sentence
        self._asking_since: int | None = None  # how many answers she had given when that began
        self._last_known: object = None  # what was known about it when it was last sent
        self._leaving = False
        self._ringing_since = self._talking_since = 0.0
        self._waited_enough = False
        self._unasked_since: int | None = None  # how much had been said when the AI handed over a "no" to what nobody had asked
        self._kept_waiting = 0
        self._told_her = False
        self.family_coming: bool | None = None  # on a call to her family: they bring her now
        self._asked_the_town = False
        self._red_since = 0  # how much had been said when the rules engine found it
        self.summary = ""
        self.backend_errors = 0
        self._unsent: set[str] = set()  # "symptoms", "location": the backend could not be reached when she told us
        self.finished = False  # finish_call was accepted: only the goodbye is left
        self.goodbye_said = False
        self.spoke_after_goodbye = False
        self.heard: list[str] = []  # everything the caller said
        self.hearing = ""  # what the caller has just said: it is known here before it is in `heard`
        self.saying = ""  # what the AI is saying in this turn, so far
        self.said_before = ""  # and in the turn before
        self.answered = True  # they have said something since she began her last turn
        self.holding = False  # she has asked them something: she is silent until they have answered, whatever a tool result says
        self.to_tell = ""  # what the last result asks the AI to say or do
        self.last_advice = ""  # she is leaving and has not been told this yet
        self.not_the_patient = False
        self.had_to_go = False
        self.call_back_minutes: int | None = None  # -1: she wants no other call
        self.talk: Callable[[], list[tuple[str, str]]] = list  # the conversation so far, from the call log
        self.on_saved: Callable[[str, dict, object], None] = lambda tool, args, result: None
        self._noted: set[str] = set()  # what she had complained of when the AI last handed over her answers
        self._reminders, self._missing = 0, 99
        self._sent_back = 0
        self._language_heard = False  # until then `language` is only what her file says
        self._completed = False

    @property
    def patient_id(self) -> str | None:
        return self.patient.id if self.patient else None

    def is_serious(self) -> bool:
        """No moment for a joke, or for a cough."""
        return (self.call_type != CallType.CHECKIN or self.undecided or (self.triage is not None and self.triage.level == TriageLevel.RED)
                or hurts(self.hearing or " ".join(self.heard[-1:])))

    @property
    def red(self) -> bool:
        return self.triage is not None and self.triage.level == TriageLevel.RED

    @property
    def undecided(self) -> bool:
        return bool(self.ask_first)

    @property
    def family_state(self) -> str:
        return self.help.family_state if self.help and self.can_go is False else ""

    @property
    def it_rings(self) -> bool:
        """Her family's phone rings right now, and she is waiting to hear if they pick up."""
        return self.family_state == "calling" and time.monotonic() - self._ringing_since < RINGS_FOR

    @property
    def she_waits(self) -> bool:
        """For what her family answers: she stays on the line until she knows it."""
        return self.it_rings or self.family_state == "talking" and time.monotonic() - self._talking_since < TALKS_FOR

    def _stay(self) -> str:
        first = "" if self.location or self.help and self.help.hospital and not self.help.own else \
            "If she has not said it yet, first ask if she is at home now. "
        return first + (STAY_WHILE_IT_RINGS if self.family_state == "calling" else STAY_WHILE_THEY_TALK)

    def nobody_is_coming_yet(self) -> bool:
        """After a danger sign, "your husband is coming" is only true once he has said so."""
        return self.call_type != CallType.FAMILY_ALERT and self.red and self.family_state != "coming"

    def _can_they_go(self) -> bool | None:
        """Their answer, if the AI has not acted on it yet."""
        if not self.red or self.can_go is not None or self.call_type == CallType.FAMILY_ALERT:
            return None
        return can_go(self.talk()[self._red_since:])

    # --- tools -----------------------------------------------------------------

    def not_asked_yet(self) -> list[str]:
        """Check-in questions with no recorded answer. Counted here, so the AI cannot forget one."""
        if self.call_type != CallType.CHECKIN or not self.patient:
            return []
        return [q.ask for q in checkin_questions(self.patient) if not any(c in self.symptoms for c in q.codes)]

    def all_said(self) -> bool:
        """The caller has been given the result: nothing is left but her own questions."""
        if self.call_type == CallType.FAMILY_ALERT or self.undecided:
            return False
        return self.triage is not None and (
            self.triage.level == TriageLevel.RED or not self.not_asked_yet() or self._reminders >= MAX_REMINDERS)

    async def record_symptoms(self, reports: list[SymptomReport], language: Language | None = None) -> dict:
        out = await self._record_symptoms(reports, language)
        self.to_tell, self.goodbye_said = out["say_to_patient"], False  # there is something new to tell her
        self.news = ""  # older than this
        return out

    def _may_ask_more(self) -> bool:
        asked_enough = self._asking_since is not None and len(self.heard) - self._asking_since >= ANSWERS_BEFORE_DECIDING
        return not (self.red or self.finished or self._leaving or asked_enough)

    def _what_is_known(self) -> object:
        """About what is asked before it is decided."""
        notes = self._notes()
        return ({c: h for c, h in self._how_bad().items()}, sorted({p.code for p in notes.problems if p.sure} & set(ASKED_ABOUT)),
                sorted(c for c in notes.fine if c in ASKED_ABOUT))

    def _how_bad(self) -> dict:
        return how_bad(self.talk()) if self.call_type != CallType.FAMILY_ALERT and not self.not_the_patient else {}

    def _put_in_how_bad(self) -> None:
        """What the AI has not handed over about it, as far as the code understands it."""
        for code, h in self._how_bad().items():
            if (r := self.symptoms.get(code)) and r.present:
                if h.strong is False and sounds_bad(r.patient_words):  # the AI understood it the other way: she is asked
                    h = replace(h, strong=None)
                self.symptoms[code] = r.model_copy(update={
                    "strong": r.strong if r.strong is not None else h.strong,
                    "still_there": r.still_there if r.still_there is not None else h.still_there, "since": r.since or h.since})

    def to_ask(self) -> str:
        """A good nurse first finds out how bad it is. Code writes what is still open."""
        return ("Nothing is decided yet, so do not send them anywhere, do not say that anybody is called or told, and do not frighten them. "
                "Stay with this complaint and first find out: " + "; ".join(self.ask_first) + ". ONE of these per turn, in your own easy words. "
                "React to each answer, and leave out what they have told you already. When you know it, call record_symptoms again with what "
                "they said in strong, still_there and since. Only then go on with anything else.")

    def wanders_off(self, said: str) -> bool:
        """It asks about her tablets while nobody knows yet how bad her headache is."""
        return self.undecided and bool(about := asked_about(said)) and not set(about) & {
            *ASKED_ABOUT, "vaginal_bleeding", "heavy_bleeding_after_birth"}

    def _never_asked(self, new: list[SymptomReport], notes: Notes) -> list[str]:
        """What the AI calls fine, and nobody has asked her about. It is not written down: the nurses would read it as her answer, and
        CareLine would never ask. In a language that the code does not read, the AI is believed."""
        talk = self.talk()
        if self.call_type != CallType.CHECKIN or not talk or self.language not in (Language.ENGLISH, Language.PIDGIN):
            return []
        asks = {c for q in checkin_questions(self.patient) for c in q.codes} if self.patient else set()
        said = [text for kind, text in talk if kind == "said"]
        out = [r.code for r in new if not r.present and r.code not in notes.fine and _key(r) not in self.symptoms
               and not any(was_asked(r.code, text, asks) for text in said)]
        if out and self._unasked_since is not None:  # sent back once already, and it has asked since, in words the code does not know
            out = out[sum(asks_something_else(text) for kind, text in talk[self._unasked_since:] if kind == "said"):]
        if out:
            self._unasked_since = len(talk)
            log.info("%s: the AI called fine what nobody asked about: %s", self.call_id, ", ".join(out))
        return out

    async def _record_symptoms(self, new: list[SymptomReport], language: Language | None) -> dict:
        if self.call_type == CallType.FAMILY_ALERT:
            # He is told what she said. Handed over again from his call, it was a second alert for the same emergency.
            return {"say_to_patient": "The nurses have all of this already, so there is nothing to record on this call. If they told you something new "
                                      "about her, put it in the summary of finish_call. Go on with getting her to the hospital."}
        self.language, self._language_heard = language or self.language, bool(language) or self._language_heard
        notes = self._notes()
        never_asked = self._never_asked(new, notes)
        new = [r for r in new if r.present or r.code not in never_asked]
        for r in [exact for r in new for exact in self._as_strong_as_she_said(r, notes)]:
            if (old := self.symptoms.get(_key(r))) and old.present and r.present:  # sent again: what was known about it stays
                r = r.model_copy(update={"strong": old.strong if r.strong is None else r.strong, "since": r.since or old.since,
                                         "still_there": old.still_there if r.still_there is None else r.still_there,
                                         "patient_words": r.patient_words or old.patient_words})
            self.symptoms[_key(r)] = r
        self._noted = {topic(p) for p in notes.problems}
        added = self._add_what_was_left_out(notes)
        self._put_in_how_bad()
        self._last_known = self._what_is_known()
        all_symptoms = list(self.symptoms.values())

        try:
            result = await self.backend.submit_symptoms(
                self.call_id, self.call_type, self.patient_id, self.caller_phone, all_symptoms, self._may_ask_more()
            )
        except Exception:
            log.exception("submit_symptoms failed for %s", self.call_id)
            self.backend_errors += 1
            self._unsent.add("symptoms")
            urgent = self.call_type == CallType.EMERGENCY or any(
                s.present and s.code in RED_ALONE for s in all_symptoms
            )
            return {"level": "unknown", "say_to_patient": FAILSAFE_URGENT if urgent else FAILSAFE_ROUTINE,
                    "clarify": []}

        self._unsent.discard("symptoms")
        self.ask_first = result.ask_first
        if self.undecided:
            self._asking_since = len(self.heard) if self._asking_since is None else self._asking_since
            return {"level": "undecided", "clarify": [], "alerts_sent": [], "ask_first": result.ask_first,
                    "say_to_patient": self.to_ask() + self._in_her_language()} | ({"not_saved_you_never_asked": never_asked} if never_asked else {})
        # Once alerts have gone out for red, a later answer in the same call cannot undo them.
        if self.triage and _LEVEL_ORDER[self.triage.level] > _LEVEL_ORDER[result.level]:
            result = self.triage.model_copy(update={"clarify": result.clarify})
        if result.level == TriageLevel.RED and not self.red:
            self._red_since = len(self.talk())
        self.triage, self.help = result, self.help or result.help
        out = {"level": result.level.value, "clarify": result.clarify, "alerts_sent": result.alerts_sent}
        if added:
            out["also_noted"] = added
        if never_asked:
            out["not_saved_you_never_asked"] = never_asked
        missing = self.not_asked_yet()
        if len(missing) < self._missing < 99:
            self._reminders = 0  # it is getting on with it
        self._missing = len(missing)
        if missing and result.level != TriageLevel.RED and self._reminders < MAX_REMINDERS:
            # Red never waits. Anything else is only decided once every question has been asked.
            self._reminders += 1
            unclear = [f"{c.replace('_', ' ')} (her answer was not clear)" for c in result.clarify]
            return out | {
                "not_asked_yet": missing,
                "say_to_patient": ("No advice yet: you still have to ask about: " + "; ".join(unclear + missing)
                                   + ". Go on naturally with the next one now, one per turn, then call "
                                   "record_symptoms again." + self._in_her_language()),
            }
        return out | {"say_to_patient": self._say(result) + self._in_her_language()}

    def _in_her_language(self) -> str:
        if speaks_english(self.heard):
            return f" Speak {GREETING_NAME[Language.ENGLISH]}."
        return f" Speak {GREETING_NAME[self.language]}." if self._language_heard else " Use the language they last spoke."

    def _say(self, result: TriageResult) -> str:
        """Turn the rule engine's decision into an instruction for the AI. Code
        writes this, so the AI only ever claims alerts that were really sent."""
        where = self._where()
        if result.level == TriageLevel.RED:
            baby = any(s.present and s.code.startswith("baby_") for s in self.symptoms.values())
            parts = [f"This is a danger sign. Calmly but firmly: they must {'take the baby' if baby else 'go'} to {where} NOW. "
                     "You stay with them until it is clear how they get there."]
            if result.why:
                parts.append(f"First say why, so that they understand it, in your own easy words: {result.why}.")
            if any(a.startswith("health_worker") for a in result.alerts_sent):
                parts.append(f"Tell them {self._staff()} have just been told about it.")
            # Red is never delayed by follow-up questions.
            if self.call_type == CallType.EMERGENCY and not self.location:
                parts.append("Then ask exactly where they are now and call record_location: the nearest hospital depends on it.")
            else:
                parts.append(f"Say it in two or three short sentences, as somebody who cares, then ask ONE question: {CAN_THEY_GO}")
            say = " ".join(parts)
        elif result.level == TriageLevel.AMBER:
            say = ("Tell them a nurse will call them back today, and to go to "
                   f"{where} at once if anything gets worse. ")
            if result.advice:  # the rules want more than a call back
                say = f"Tell them: {result.advice} Today they should go to {where}. A nurse will also call them. "
            say += ("Do not say they are fine. "
                    "One or two short sentences in a soft, caring voice, then ask if she has any question for the nurse.")
            # Not worth sending the AI back for: the nurse asks about it when she calls.
            unclear = [c for c in result.clarify if c not in ("missed_medicine", "other")]
            if unclear:
                say = ("First ask one simple follow-up question about each of: " + ", ".join(unclear)
                       + ", then call record_symptoms again. If they still cannot say, " + say[0].lower() + say[1:])
        elif self.not_asked_yet():
            say = ("Not every question was answered, so do not say all is well. Tell them a nurse will call them "
                   f"back, and to go to {where} at once if anything worries them.")
        else:
            say = 'Good news. Be happy with her in one short sentence, like "Yay! Well done, keep it up!"'
            if self.patient and self.patient.next_visit:
                say += f", and remind them of the next clinic visit on {self.patient.next_visit:%A %d %B}"
            say += ". Then ask if she has any question."
        if result.advice and result.level != TriageLevel.AMBER:
            say += f" Note from the clinic system: {result.advice}"
        return say + (self._for_today() if result.level != TriageLevel.RED else "")

    def _for_today(self) -> str:
        """For her goodbye: what the day or the hour asks for, and she has not said yet."""
        if self.call_type != CallType.CHECKIN:
            return ""
        at, said = clock.now(), " ".join(text for kind, text in self.talk() if kind == "said")
        o = clock.occasion(at.date(), self.patient)
        wish = f' It is {o.name}, and you have not said it yet: in your goodbye, wish her "{o.wish}".' if o and not o.was_wished(said) else ""
        return wish + (" It is night: your goodbye sends her to bed." if clock.is_night(at) else "")

    def _staff(self) -> str:
        clinic = self.patient.clinic if self.patient else None
        return f"the nurses of {clinic.name}" if clinic else "CareLine's nurses"

    def _where(self) -> str:
        """Where they should go if they need care."""
        if self.help and self.help.hospital:
            return ", ".join(filter(None, [self.help.hospital.name, self.help.hospital.address]))
        if self.location and not self.location.matched_registered_address:
            return "the nearest hospital or clinic to where they are now"  # not a clinic in another town
        clinic = self.patient.clinic if self.patient else None
        return f"{clinic.name}, {clinic.address}" if clinic else "the nearest hospital or clinic"

    async def record_location(self, description: str) -> dict:
        matched, score = (False, 0.0)
        if self.patient:
            matched, score = match_location(description, self.patient.address, self.patient.landmark)
        self.location = LocationReport(
            description=description, matched_registered_address=matched, match_score=score
        )
        try:
            self.help = await self.backend.submit_location(self.call_id, self.patient_id, self.caller_phone, self.location) or self.help
            self._unsent.discard("location")
        except Exception:
            log.exception("submit_location failed for %s", self.call_id)
            self.backend_errors += 1
            self._unsent.add("location")

        red = self.red
        if red and not self.finished:
            hint = self._after_the_place(matched)
        elif self.call_type == CallType.CHECKIN and not matched and not red and (self.finished or self.all_said()):
            hint = ("She is not at home. Tell her in one sentence: if anything gets worse, go to the nearest hospital or "
                    "clinic to where she is now." + (" Then say goodbye." if self.finished else ""))
        elif self.finished:
            hint = "Noted. Ask nothing more."
        elif self.call_type == CallType.CHECKIN and not matched:
            hint = ("Noted: she is not at home. If she needs care, it is the nearest hospital or clinic to where she "
                    "is now. No need for more details of the place. Go on with your next question.")
        elif matched:
            hint = "The location matches the registered home. Confirm it briefly with the caller."
        elif self.patient:
            hint = ("This does not match the registered home. Ask for one more clear landmark "
                    "(a church, school, filling station or market) and call record_location again.")
        else:
            hint = "Caller is not registered. Make sure you have a clear landmark and the area or town name."
        return {"matched_registered_address": matched, "next": hint}

    # --- after a danger sign: CareLine gets help itself (the backend's help.py) ------

    def _after_the_place(self, at_home: bool) -> str:
        nowhere = self.help is None or self.help.hospital is None
        if nowhere and not at_home and not self._asked_the_town:
            self._asked_the_town = True
            return ("No hospital is known there yet. Ask for the town or area and one clear landmark, in one short question, and call "
                    "record_location again.")
        if self.can_go is None:
            return f"{self._hospital_now()} Then ask ONE question: {CAN_THEY_GO}"
        if at_home:
            return "Good, that is what everybody was told. " + self._last_words()
        return f"{self._hospital_now()} {self._what_is_done()} {self._last_words()}"

    def _hospital_now(self) -> str:
        h = self.help
        if h and h.hospital and not h.own:
            return (f"Tell them the hospital nearest to where they are now: {self._where()}."
                    + (" It has just received everything they told you." if h.handed_over else ""))
        return f"Tell them where to go: {self._where()}."

    async def get_help(self, can_go_now: bool, place: str = "") -> dict:
        """They have said if they can get to a hospital."""
        if "symptoms" in self._unsent:  # the line was down when they told us
            await self._record_symptoms([], None)
        if self.triage and self.triage.level == TriageLevel.AMBER and not can_go_now and self.call_type != CallType.FAMILY_ALERT:
            return self._told(await self._no_way_to_the_clinic())
        if self.triage and not self.red:
            say = ("No danger sign is recorded. If they told you about one, call record_symptoms with it now, then call get_help "
                   "again. If not, go on with the call.")
            return self._told(say)
        if place.strip() and not (self.location and self.location.description == place):
            await self.record_location(place)
        if self.call_type == CallType.FAMILY_ALERT:
            return self._told(await self._family_says(can_go_now))
        self.can_go = can_go_now
        try:
            self.help = await self.backend.submit_help(self.call_id, can_go_now)
            self._ringing_since = time.monotonic()
            self._unsent.discard("help")
        except Exception:
            log.exception("submit_help failed for %s", self.call_id)
            self.backend_errors += 1
            self._unsent.add("help")
        if self._unsent & {"help", "symptoms"}:
            return self._told("The CareLine system could not be reached, so do not say that anybody was called or told. Tell them to go to "
                              f"{self._where()} right now with whoever is near them, a neighbour or a driver, and that CareLine keeps "
                              "trying to reach their family and the nurses. Then ask who is near them.")
        h = self.help
        # Whoever comes for them has to know where they are.
        ask = not self.location and not (h.hospital and not h.own)
        return self._told(f"{self._what_is_done()} " + (
            "Then ask ONE question: are they at home now? If they are somewhere else, call record_location with the place. "
            + (STAY_WHILE_IT_RINGS if self.she_waits else "") if ask else self._last_words())) | {k: v for k, v in {
                "hospital": h.hospital.name if h.hospital else "", "calling_now": h.family, "nurses_take_charge": h.staff}.items() if v}

    async def _no_way_to_the_clinic(self) -> str:
        """No danger sign, but she should be seen today and has nobody to bring her. On 25 December, 01:15, she was told "I can't send transport",
        and the nurses never learned that she needs it."""
        hers = next((t for t in reversed(self.heard) if can_go([("said", "Can you go there?"), ("heard", t)]) is False), "")
        out = await self._record_symptoms([SymptomReport(code="other", present=True, confidence=1.0,
                                                         patient_words=hers[:160] or "I have no way to get to the clinic today.")], None)
        if self.red or "symptoms" in self._unsent:
            return out["say_to_patient"]
        return (f"Tell them, warmly, in two short sentences: they are not alone with this. {self._staff().capitalize()} can see now that they have no way "
                "to come, and settle it with them when they call today. Never say \"I can't send transport\", promise no car and no hour, and say that if it "
                "gets worse they call CareLine again at once, day or night. Then ask ONE question: is there somebody near, a neighbour or family, "
                "who could bring them today?")

    async def _family_says(self, coming: bool) -> str:
        """On the call to her family the AI also uses get_help for their answer. What it hears back is about her, not about them."""
        self.family_coming = coming
        await self.tell_her_family_is_coming()
        who = self.patient.name.split()[0] if self.patient else "She"
        if not coming:
            return ("Ask who else can take her right now: a brother, a neighbour, a driver. If they can name nobody, tell them that the nurses are told "
                    "at once to take charge, say goodbye, and call finish_call with coming false.")
        return (f"Say in two short sentences: {who} hears now that she is being picked up, and where exactly she is, as your facts say. Never ask them where "
                f"she is: you know it. Then ask ONE question: how soon can they, or whoever they send, be with her? When they have answered, a warm "
                "goodbye, and finish_call in the same turn with coming true.")

    def _told(self, say: str) -> dict:
        self.to_tell, self.goodbye_said = say + self._in_her_language(), False
        self.news = ""  # older than this
        return {"say_to_patient": self.to_tell}

    def _what_is_done(self) -> str:
        """Every word of it has happened, or happens this second."""
        h, where = self.help or Help(), self._where()
        knows = "That hospital has just received everything they told you." if h.handed_over else \
            f"{self._staff().capitalize()} know about it already."
        if self.can_go:
            return f"Tell them, in two short sentences: go to {where} now, and not alone if somebody can go along. {knows}"
        if h.family:
            return (f"Tell them, warmly, in two or three short sentences: they are not alone with this. You are calling {h.family} right now, to "
                    f"ask them to come and bring them to {where}. Nobody has picked up yet, so never say that somebody is coming or on the way. {knows}")
        if h.staff:
            return (f"Tell them, warmly, in two or three short sentences: they are not alone with this. {self._staff().capitalize()} have just been "
                    "told that they cannot come, and to take charge now. If a neighbour or a driver is near, they should go with them "
                    f"to {where} at once and not wait.")
        return f"Tell them their family has already been told to bring them to {where}. {knows}"

    def _last_words(self) -> str:
        if self.can_go:
            return ("Then a short, warm goodbye that wishes them a safe journey and says that they can call CareLine again at once if anything "
                    "changes, and call finish_call in the same turn.")
        if self.she_waits:
            return self._stay()
        return "Ask them to keep the phone near them, because they will be called. Then say a warm goodbye and call finish_call in the same turn."

    # --- while her family's phone rings, and she waits on the line ------------------

    async def look_at_family(self) -> bool:
        """What has become of the call to her family. True if there is something new for her."""
        try:
            now = await self.backend.submit_help(self.call_id, None)
        except Exception:
            return False  # the next look is in a few seconds
        if now.family_state != self.family_state:
            self.help = now
            self._talking_since = time.monotonic() if self.family_state == "talking" else self._talking_since
            self.news = self._family_news() + self._in_her_language()
            return True
        if self.she_waits or self._waited_enough or self.finished:
            return False
        self._waited_enough = True
        self.news = self._no_answer_yet() + self._in_her_language()
        return True

    def _no_answer_yet(self) -> str:
        who = self.help.family_name or "their family"
        what = f"{who} is still on the phone with CareLine, and has not said yes yet" if self.family_state == "talking" else \
            f"{who} did not pick up yet, and CareLine keeps trying"
        return (f"This takes longer. Tell her honestly and calmly: {what}. {self._staff().capitalize()} know about her. She keeps her phone near her, because "
                f"she will be called. If a neighbour or a driver is near, she goes with them to {self._where()} at once and does not wait. {BYE}")

    def truth_about_family(self) -> str:
        who = self.help.family_name if self.help and self.help.family_name else "their family"
        return {"calling": f"you are calling {who} right now, and will tell them as soon as somebody picks up.",
                "talking": f"{who} has picked up and is hearing it now, and has not said yes yet.",
                "cannot": f"{who} cannot come, and {self._staff()} take charge.",
                "not_reached": f"{who} did not pick up yet, and {self._staff()} take charge.",
                }.get(self.family_state, f"{self._staff()} know about it. Then ask how they get to {self._where()}.")

    def _family_news(self) -> str:
        h, bye = self.help, BYE
        who, state = h.family_name or "Their family", h.family_state
        if state == "talking":
            return (f"{who} has just picked up, and CareLine is telling them now what happened and asking them to come. Tell her that, in one or two "
                    f"warm sentences. They have not said yes yet, so do not say that they are coming. {self._stay()}")
        if state == "coming":
            return (f"{who} has just said yes: they, or somebody they send, pick her up and bring her to {self._where()}. Tell her, relieved, in one or two "
                    f"short sentences. {bye}")
        if state == "hospital":
            return f"{self._where()} has taken charge of her: tell her that the nurses there call her now. {bye}"
        what = "cannot come" if state == "cannot" else "did not pick up"
        again = "" if state == "cannot" else " CareLine rings them again in two minutes."
        return (f"{who} {what}. Tell her so, honestly and calmly.{again} {self._staff().capitalize()} have just been told to take charge of her now, "
                f"and will call her. If a neighbour or a driver is near, she goes with them to {self._where()} at once and does not wait. {bye}")

    async def tell_her_family_is_coming(self) -> None:
        """On the call to her family: they have just said yes. She may still be on the line, waiting to hear it."""
        if self.family_coming and not self._told_her:
            self._told_her = True
            try:
                await self.backend.submit_family(self.call_id, True)
            except Exception:
                log.exception("submit_family failed for %s", self.call_id)  # the report at the end of the call says it too

    # --- when the AI does not call a tool (notes.py) ------------------------------

    def _notes(self) -> Notes:
        if self.call_type == CallType.FAMILY_ALERT or self.not_the_patient:
            return Notes()
        checkin = self.call_type == CallType.CHECKIN and self.patient
        return take_notes(self.talk(), checkin_questions(self.patient) if checkin else ())

    @staticmethod
    def _as_strong_as_she_said(r: SymptomReport, notes: Notes) -> list[SymptomReport]:
        """The AI once handed over "sometimes feel a small pain" as severe belly pain, and her family was called. Only when its own
        words for it are mild, and her answer was too, is it what she said: a complaint for the nurse, and no emergency."""
        if r.present and r.code == "swelling_legs_feet" and _ONLY_A_TOE.search(r.patient_words) and not _LEG.search(r.patient_words):
            # "Swollen legs" was what her husband heard about one itchy toe.
            return [r.model_copy(update={"present": False, "patient_words": ""}), r.model_copy(update={"code": "other"})]
        severe = r.present and r.code in SIGNS and SIGNS[r.code].severe
        if not (severe and r.code in notes.fine and is_mild(r.patient_words)):
            return [r]
        return [r.model_copy(update={"present": False, "patient_words": ""}), r.model_copy(update={"code": "other"})]

    def _add_what_was_left_out(self, notes: Notes) -> list[str]:
        """The AI hands over her answers and forgets one: "one of my toes is swollen" was only "other". She had answered, and must
        not be asked the same again. Only a clear answer is added, and never against what the AI has said."""
        added = []
        for q in checkin_questions(self.patient) if self.call_type == CallType.CHECKIN and self.patient else ():
            if any(c in self.symptoms for c in q.codes):
                continue
            mine = {*q.codes, *q.also}
            for r in reports([p for p in notes.problems if p.sure and p.code in mine], [c for c in notes.fine if c in mine]):
                if r.code not in self.symptoms:
                    self.symptoms[r.code] = r
                    added.append(f"{r.code}: {'yes' if r.present else 'no'}")
        return added

    def unsaved(self) -> Notes:
        """What she has said and the AI has not handed over, as far as the code understands it."""
        notes, said = self._notes(), {c for c, r in self.symptoms.items() if r.present}
        open_codes = {c for q in checkin_questions(self.patient) if not any(c in self.symptoms for c in q.codes)
                      for c in q.codes} if self.call_type == CallType.CHECKIN and self.patient else set()
        # Once the AI has handed over every answer, only a real sign counts: not all that is said in a chat is a complaint.
        done = bool(self.triage) and not open_codes and self.call_type == CallType.CHECKIN
        return Notes([p for p in notes.problems if p.code not in said and not (done and p.code == "other") and (p.sure or not self.red)
                      and (topic(p) not in self._noted or p.code in open_codes)],
                     [c for c in notes.fine if c in open_codes],
                     notes.place if self.call_type == CallType.EMERGENCY and not self.location else "", self._can_they_go())

    def all_answered(self) -> bool:
        """With what the code has understood, no question is left."""
        notes = self.unsaved()
        new = {*(p.code for p in notes.problems), *notes.fine}
        return bool(new) and self.call_type == CallType.CHECKIN and all(
            any(c in self.symptoms or c in new for c in q.codes) for q in checkin_questions(self.patient))

    def danger_unsaved(self) -> bool:
        """Only decides how soon it is saved. How urgent it is, the rules engine says."""
        if self.call_type == CallType.FAMILY_ALERT:
            return not self._told_her and can_go(self.talk()) is True  # she is waiting to hear it
        if self.red:
            return self._can_they_go() is not None  # her family is waiting for our call
        if self.undecided:
            return self._what_is_known() != self._last_known or not self._may_ask_more()
        notes = self.unsaved()
        return bool(notes.problems) and score([*self.symptoms.values(), *reports(notes.problems, [])]).level == TriageLevel.RED

    async def save_notes(self) -> str:
        """The code hands over what she said. Returns what the AI has to tell her now."""
        if self.call_type == CallType.FAMILY_ALERT:
            if self.family_coming is None and can_go(self.talk()):
                self.family_coming = True
            await self.tell_her_family_is_coming()
            return ""
        notes, tell = self.unsaved(), ""
        if notes.place:
            out = await self.record_location(notes.place)
            self.on_saved("record_location", {"description": notes.place}, out)
            tell = out["next"]
        if notes.problems or notes.fine or self.undecided:
            out = await self.record_symptoms(reports(notes.problems, notes.fine))
            self.on_saved("record_symptoms", {"problems": [p.model_dump() for p in notes.problems], "fine": notes.fine}, out)
            tell = out["say_to_patient"]
        if notes.can_go is not None:
            out = await self.get_help(notes.can_go)
            self.on_saved("get_help", {"can_go_now": notes.can_go}, out)
            tell = out["say_to_patient"]
        return tell

    def wants_to_go(self) -> str:
        """Her last words, if she says that she has to go."""
        last = " ".join([text for kind, text in self.talk() if kind == "heard"][-2:])
        return last if self.call_type == CallType.CHECKIN and must_go(last) else ""

    async def let_her_go(self) -> str:
        """The same for finish_call: she has to go, and the AI did not save that."""
        notes, minutes = self.unsaved(), call_back_in(self.wants_to_go())
        out = await self.record_and_finish(reports(notes.problems, notes.fine), "", "caller_must_go", minutes)
        self.on_saved("finish_call", {"reason": "caller_must_go", "call_back_minutes": minutes, "fine": notes.fine,
                                      "problems": [p.model_dump() for p in notes.problems]}, out)
        return out if isinstance(out, str) else out["say_to_patient"]

    async def record_and_finish(self, reports: list[SymptomReport], summary: str, reason: str = "all_done",
                                call_back_minutes: int | None = None, coming: bool | None = None) -> dict | str:
        """She has to go: what she said, the goodbye and the next call in one step. It used to take three, and she heard "still
        updating", "let me sort out that schedule", "just waiting on this final confirmation"."""
        if self.call_type == CallType.FAMILY_ALERT:
            self.family_coming = coming if coming is not None else self.family_coming
            await self.tell_her_family_is_coming()
            return self.finish_call(summary, reason, call_back_minutes)
        self._leaving = reason == "caller_must_go"
        if (answer := self._can_they_go()) is not None:
            out = await self.get_help(answer)
            if not answer:  # they have not heard yet that their family is being called
                return out | {"say_to_patient": f"Not yet. {out['say_to_patient']}"}
        new = [r for r in reports if _key(r) not in self.symptoms or self.symptoms[_key(r)].present != r.present]
        decide = self.undecided and (self._leaving or not self._may_ask_more() or self._sent_back >= 2)
        self._leaving = self._leaving or decide  # nothing more is asked: the rules engine decides with what is known
        # On a call back she had nothing to add: now it is decided with what she said before. Not if this check was never done: her old
        # answers are no news, and on 24 December, 18:42, "bye bye" became a second red alert.
        if not (new or decide) and (self.triage or not self.symptoms or self.undecided or reason != "all_done"):
            return self.finish_call(summary, reason, call_back_minutes)
        if reason == "caller_must_go":
            self._reminders = MAX_REMINDERS  # ask nothing more, only keep what she said
        before, said_bye = self.triage, self.goodbye_said
        out = await self.record_symptoms(new)
        news = before is None or before.level.value != out["level"]
        if news and (reason != "caller_must_go" or out["level"] in ("red", "unknown")):
            return out | {"say_to_patient": f"Not yet. {out['say_to_patient']} Then call finish_call again."}
        self.goodbye_said = said_bye
        if news and out["level"] == "amber":
            self.last_advice = f"if anything gets worse, she should go to {self._where()} at once"
        return {k: v for k, v in out.items() if k in ("level", "alerts_sent")} | {
            "say_to_patient": self.finish_call(summary, reason, call_back_minutes)}

    def _not_settled(self, reason: str) -> bool:
        if self.call_type == CallType.FAMILY_ALERT:
            return reason == "all_done" and self.family_coming is None and can_go(self.talk()) is None
        if self.undecided:
            return reason == "all_done"
        return self.red and self.can_go is None and reason != "not_the_patient"

    def finish_call(self, summary: str, reason: str = "all_done", call_back_minutes: int | None = None) -> str:
        """Accepts the end of the call, unless a check-in would end with questions the AI simply skipped."""
        self.not_the_patient, self.had_to_go = reason == "not_the_patient", reason == "caller_must_go"
        red = self.red
        if self._not_settled(reason) and self._sent_back < 2:
            self._sent_back += 1
            self.goodbye_said = False
            return ("Not yet. Ask if they, or somebody they name, will bring her now. Then call finish_call again with `coming`."
                    if self.call_type == CallType.FAMILY_ALERT else f"Not yet. {self.to_ask()}" if self.undecided else
                    f"Not yet: this is a danger sign, and nobody knows how they get to the hospital. Ask: {CAN_THEY_GO}"
                    ) + self._in_her_language()
        if self.she_waits and reason == "all_done" and self._kept_waiting < KEPT_WAITING:
            self._kept_waiting += 1
            self.goodbye_said = False
            return f"Not yet. {self._stay()}" + self._in_her_language()
        if (reason == "all_done" and self.call_type == CallType.CHECKIN and not red
                and self.not_asked_yet() and self._reminders < MAX_REMINDERS):
            self._reminders += 1
            self.goodbye_said = False
            return ("Not yet. No answer is recorded for: " + "; ".join(self.not_asked_yet())
                    + ". If she already answered, call record_symptoms. If not, ask the next one now.")
        if self.call_type == CallType.CHECKIN and not red:
            if call_back_minutes is not None and (call_back_minutes or reason != "all_done"):
                self.call_back_minutes = min(call_back_minutes, A_WEEK)
            elif self.had_to_go and self.call_back_minutes is None and self.not_asked_yet():
                self.call_back_minutes = 0  # the check is not done
        self.summary = summary.strip() or self._fallback_summary()
        self.finished = True
        if self.last_advice and not _WHERE_TO_GO.search(self.saying):
            self.goodbye_said = False
            return (f'Saved. One last thing before they go, in one short, caring sentence: {self.last_advice}. Then "Bye bye!", '
                    "and nothing else." + self._in_her_language())
        if self.goodbye_said:
            return ('Saved, and you have said goodbye: say nothing more. If they say bye too, answer only "Bye bye." If they '
                    "ask something, answer it in one short sentence." + self._in_her_language())
        if red:
            return ("Saved. Now a warm goodbye in your own words, one or two short sentences, as somebody who has been with them in this: they are not "
                    'alone, the phone stays near them, and they call CareLine again at once if anything gets worse. Then "Bye bye."' + self._in_her_language())
        return ('Saved. Now say only a few warm words of goodbye, like "Okay, take care. Bye bye!", or just "Bye bye!" if you '
                "already said goodbye. No advice, no question, nothing about the call." + self._in_her_language())

    # --- end of call -------------------------------------------------------------

    def build_report(self, transcript: list[dict] | None = None, outcome: str = "completed") -> CallReport:
        return CallReport(
            call_id=self.call_id,
            call_type=self.call_type,
            patient_id=self.patient_id,
            caller_phone=self.caller_phone,
            language=self.language,
            symptoms=list(self.symptoms.values()),
            triage=self.triage,
            location=self.location,
            summary=self.summary,
            transcript=transcript or [],
            outcome=outcome,
            call_back_minutes=self._call_back(),
            family_coming=self.family_coming,
        )

    def _call_back(self) -> int | None:
        return None if self.call_back_minutes is None or self.call_back_minutes < 0 else self.call_back_minutes

    def _fallback_summary(self) -> str:
        """Written by code from what was recorded, so it can never contain anything the caller did not report."""
        if not self.triage:
            return ("She had to go before the check was done. CareLine calls her again." if self._call_back() is not None else
                    "No summary was recorded for this call.")
        said = [s.patient_words or s.code if s.code == "other" else
                s.code.replace("_", " ") + (f' ("{s.patient_words}")' if s.patient_words else "")
                for s in self.symptoms.values() if s.present]
        return (f"Reported: {', '.join(said) or 'no symptoms'}. Rules engine result: {self.triage.level.value}. "
                "The call ended before the assistant wrote a summary.")

    async def _send_the_rest(self) -> None:
        """The line was down when she told us this. She heard the safe advice, but the rules have not seen it, and nobody was
        alerted."""
        for _ in range(3):  # each try is patient by itself
            if "symptoms" in self._unsent:
                await self._record_symptoms([], None)
            if "location" in self._unsent and self.location:
                await self.record_location(self.location.description)
            if "help" in self._unsent and self.can_go is not None:
                await self.get_help(self.can_go)

    async def finish(self, transcript: list[dict] | None = None, outcome: str = "completed") -> CallReport:
        """Send the call report once, however the call ended."""
        if self.undecided and not self._completed:  # she hung up while she was being asked: it is decided with what is known
            self._leaving = True
            await self._record_symptoms([], None)
        if self.call_type == CallType.FAMILY_ALERT and self.family_coming is None and not self.not_the_patient:
            self.family_coming = can_go(self.talk())  # "Yes, I'm going now!", and he hung up
        if outcome == "completed" and self.not_the_patient:
            outcome = "no_answer"  # someone else picked up: the backend tries her again later
            self.summary = self.summary or "Someone else answered the phone. No health details were shared."
        if (self.call_type == CallType.CHECKIN and not self.finished and self.triage and self.triage.level != TriageLevel.RED
                and self.not_asked_yet() and self.call_back_minutes is None):
            self.call_back_minutes = 0  # she hung up in the middle: the rest is asked on another call
        if outcome == "completed" and self.triage is None and self._call_back() is not None:
            outcome = "call_back"  # she had no time at all: nothing went wrong
        only_asked = self.call_type == CallType.EMERGENCY and self.finished and not self.symptoms  # "when is my next visit?"
        if outcome == "completed" and self.call_type != CallType.FAMILY_ALERT and not only_asked and (
                self.triage is None or "symptoms" in self._unsent):
            # Hung up early, or the rules engine was not reached. Never file this as a finished check.
            outcome = "failed"
            self.summary = self.summary or (
                "CareLine's system could not be reached during the call, so she has not heard the result of the check. Please "
                "call her back." if self._unsent else "The call ended before the symptoms were checked. Please call back.")
        if not self._completed:
            await self._send_the_rest()
        report = self.build_report(transcript, outcome)
        if self._completed:
            return report
        if not report.summary:  # she hung up before the AI wrote one: the nurse still gets the facts
            report.summary = self._fallback_summary()
        self._completed = True
        try:
            await self.backend.complete_call(report)
        except Exception:
            log.exception("complete_call failed for %s", self.call_id)
        return report
