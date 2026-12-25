"""The logic behind the agent's tools, with no LiveKit dependency so it can be
unit-tested and driven by the offline simulator."""

from __future__ import annotations

import logging
import re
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
from .while_waiting import AND_THEN, care_for

log = logging.getLogger("careline.controller")

_LEVEL_ORDER = {TriageLevel.GREEN: 0, TriageLevel.AMBER: 1, TriageLevel.RED: 2}

FAILSAFE_URGENT = (
    "The CareLine system could not be reached, so nobody else knows about this yet: do not say that anybody was told. Do not tell them "
    "they are fine. Say honestly that you keep trying to reach the nurses, and that you stay on the line with them. Then ask ONE question: is "
    "somebody with them right now who can bring them to the nearest hospital? As soon as they answer, also if it is no, call get_help."
)
FAILSAFE_ROUTINE = (
    "The CareLine system could not be reached. Tell the patient a nurse will call her back today, and to go "
    "to the clinic at once if anything gets worse. Do not tell her she is fine."
)

CAN_THEY_GO = ("is somebody with them right now who can bring them there? Do not ask if they can go alone: with a danger sign nobody travels alone. As "
               "soon as they answer, also if the answer is no or they do not know, call get_help.")

# A danger sign that can wait for a few questions: when she has answered this often, it is decided with what is known.
ANSWERS_BEFORE_DECIDING = 6
# On 25 December her water had broken and she was alone. Nobody picked up, and she was told to go "with any driver or neighbour", that the
# nurses would call her, and bye bye. Since then: whoever is in danger and cannot come is not left before somebody has her.
STAY = ("You stay on the line with them until somebody has them. So no goodbye, never say that they \"will be called\", and never send them off "
        "by themselves or with just anybody. ")
IF_SOMEBODY_TURNS_UP = ("If they tell you something new about their body, call record_symptoms with it: the nurses read it at once. If somebody turns up who "
                        "can bring them, call get_help with can_go_now true.")
UNTIL_THEY_ARE_THERE = ("Then ask ONE question: shall you stay on the line until they are there? If they want that, stay with them, one short, calm thing in "
                        "each turn. If they do not need you any more, a warm goodbye (keep the phone near, and call CareLine again at once if anything "
                        "gets worse), and finish_call in the same turn.")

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
_ASKS_WHERE = re.compile(r"\b(where (exactly )?(are|is) (you|she)|(are|is) (you|she)[^.?!]*\b(at home|in the house)|you dey (house|home))\b[^.!]*\?", re.IGNORECASE)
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
        self.nurse_here = False  # she is on this call, and the AI leaves
        self._asked_to_stay = False  # they wanted to hang up while nobody had them
        self._missed_once = False  # they have heard that their family did not pick up
        self._steps_done: list[str] = []  # what the AI was told to do for them while they wait
        self._unasked_since: int | None = None  # how much had been said when the AI handed over a "no" to what nobody had asked
        self._told_her = False
        self.family_coming: bool | None = None  # on a call to her family: they bring her now
        self._asked_the_town = False
        self._feared = False  # a danger sign that the rules engine has not seen yet, because the line is down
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
        return (self.call_type != CallType.CHECKIN or self.undecided or self.in_danger
                or hurts(self.hearing or " ".join(self.heard[-1:])))

    @property
    def red(self) -> bool:
        return self.triage is not None and self.triage.level == TriageLevel.RED

    @property
    def in_danger(self) -> bool:
        """The rules engine said red. Or it cannot be reached, and what she told us must be treated as if it had."""
        return self.red or self._feared and "symptoms" in self._unsent

    @property
    def undecided(self) -> bool:
        return bool(self.ask_first)

    @property
    def family_state(self) -> str:
        return self.help.family_state if self.help and self.can_go is False else ""

    @property
    def she_waits(self) -> bool:
        """In danger, she cannot come by herself, and nobody has her yet: no nurse on this line, and no yes from her family."""
        return (self.in_danger and self.can_go is False and self.call_type != CallType.FAMILY_ALERT and not self.nurse_here
                and not self.finished and self.family_state != "coming")

    @property
    def family_is_coming(self) -> bool:
        """She may go now, and she may also want company until they are there."""
        return self.red and self.family_state == "coming" and not (self.finished or self.nurse_here)

    @property
    def wants_news(self) -> bool:
        """Is it worth looking what has become of the calls for help?"""
        return (self.in_danger and self.call_type != CallType.FAMILY_ALERT and self.can_go is not True
                and not (self.finished or self.nurse_here or self.family_is_coming))

    def nobody_is_coming_yet(self) -> bool:
        """After a danger sign, "your husband is coming" is only true once he has said so."""
        return self.call_type != CallType.FAMILY_ALERT and self.in_danger and self.family_state != "coming" and not self.nurse_here

    def _can_they_go(self) -> bool | None:
        """Their answer, if the AI has not acted on it yet."""
        if not self.in_danger or self.can_go is not None or self.nurse_here or self.call_type == CallType.FAMILY_ALERT:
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
            if urgent and not self.in_danger:
                self._red_since = len(self.talk())
            self._feared = self._feared or urgent
            say = (f"The CareLine system still cannot be reached. {self._stay()}" if self.she_waits else FAILSAFE_URGENT) if urgent else FAILSAFE_ROUTINE
            return {"level": "unknown", "say_to_patient": say, "clarify": []}

        self._unsent.discard("symptoms")
        self.ask_first = result.ask_first
        if self.undecided:
            self._asking_since = len(self.heard) if self._asking_since is None else self._asking_since
            return {"level": "undecided", "clarify": [], "alerts_sent": [], "ask_first": result.ask_first,
                    "say_to_patient": self.to_ask() + self._in_her_language()} | ({"not_saved_you_never_asked": never_asked} if never_asked else {})
        # Once alerts have gone out for red, a later answer in the same call cannot undo them.
        if self.triage and _LEVEL_ORDER[self.triage.level] > _LEVEL_ORDER[result.level]:
            result = self.triage.model_copy(update={"clarify": result.clarify})
        if result.level == TriageLevel.RED and not self.in_danger and not self._feared:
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
            if self.can_go is not None:  # they know all this already
                return ("The nurses can read that now. React to it in a few caring words. "
                        + (self._stay() if self.she_waits else f"Nothing changes: they go to {where}. " + self._last_words() if self.can_go else
                           UNTIL_THEY_ARE_THERE))
            baby = any(s.present and s.code.startswith("baby_") for s in self.symptoms.values())
            parts = [f"This is a danger sign: {'the baby' if baby else 'they'} must be seen at {where} NOW. Be calm, warm and clear. "
                     "You stay with them until somebody has them."]
            if result.why:
                parts.append(f"First say why, so that they understand it, in your own easy words: {result.why}.")
            if any(a.startswith("health_worker") for a in result.alerts_sent):
                parts.append(f"Tell them that CareLine is ringing {self._staff()} right now. Nobody has picked up yet, so do not say that they know it.")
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
        if self.triage and not self.in_danger:
            say = ("No danger sign is recorded. If they told you about one, call record_symptoms with it now, then call get_help "
                   "again. If not, go on with the call.")
            return self._told(say)
        if not (place.strip() or self.location) and self.call_type != CallType.FAMILY_ALERT:
            place = self._notes().place  # "I'm at home": she had said it, the AI had not written it down, and she was asked again
        if place.strip() and not (self.location and self.location.description == place):
            await self.record_location(place)
        if self.call_type == CallType.FAMILY_ALERT:
            return self._told(await self._family_says(can_go_now))
        self.can_go = can_go_now
        await self._send_can_go()
        if self._unsent & {"help", "symptoms"}:
            if can_go_now:
                return self._told("The CareLine system could not be reached, so do not say that anybody was called or told. Tell them to go to "
                                  f"{self._where()} right now, together with whoever brings them, and to say there what they told you.")
            return self._told("Tell them, warmly and honestly, in two or three short sentences: they are not alone with this. " + self.truth()
                              + " Ask them to call out loud for a neighbour: with the line down that is the fastest help, and if that neighbour can bring "
                              f"them to {self._where()}, they go together. " + self._stay())
        h = self.help
        # Whoever comes for them has to know where they are.
        ask = not self.location and not (h.hospital and not h.own) and not self._asked_where()
        return self._told(f"{self._what_is_done()} " + (
            "Then ask ONE question: are they at home now? If they are somewhere else, call record_location with the place. "
            + (self._stay() if self.she_waits else "") if ask else self._last_words())) | {k: v for k, v in {
                "hospital": h.hospital.name if h.hospital else "", "calling_now": h.family if h.family_hears else "",
                "nurses_take_charge": h.staff}.items() if v}

    async def _send_can_go(self) -> None:
        try:
            self.help = await self.backend.submit_help(self.call_id, self.can_go)
            self._unsent.discard("help")
        except Exception:
            log.exception("submit_help failed for %s", self.call_id)
            self.backend_errors += 1
            self._unsent.add("help")

    def _asked_where(self) -> bool:
        """Once is enough: "Where are you exactly?" and a minute later "are you still at home right now?" sounds as if nobody listens."""
        return any(_ASKS_WHERE.search(text) for kind, text in self.talk() if kind == "said")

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
        if self.can_go:
            knows = "That hospital has just received everything they told you." if h.handed_over else \
                f"{self._staff().capitalize()} can read everything they told you."
            return (f"Tell them, in two short sentences: go to {where} now, together with whoever brings them, and not alone. {knows}")
        if self.family_is_coming:
            return f"Tell them that {h.family_name or 'their family'} has said yes already, and brings them to {where}."
        return ("Tell them, warmly, in two or three short sentences: they are not alone with this, you stay on the line, and you are getting them "
                f"somebody who brings them to {where}. " + self.truth())

    def _last_words(self) -> str:
        if self.can_go:
            return ("Then a short, warm goodbye that wishes them a safe journey and says that they can call CareLine again at once if anything "
                    "changes, and call finish_call in the same turn.")
        return self._stay() if self.she_waits else UNTIL_THEY_ARE_THERE if self.family_is_coming else ""

    # --- while she waits on the line, and CareLine looks for somebody ---------------

    def _steps(self) -> list[str]:
        return care_for(code for code, r in self.symptoms.items() if r.present)

    def _stay(self) -> str:
        done = [s for s in self._steps() if s not in self._steps_done]
        care = ("Look after them until then, ONE of these in each turn, in your own easy words and in this order. Leave out what they have told you, and "
                "react to what they say: " + " ".join(f"({i}) {s}." for i, s in enumerate(done, 1)) + " ") if done else ""
        return f"{STAY}{care}{IF_SOMEBODY_TURNS_UP}"

    def next_step(self) -> str:
        """For the next quiet moment. Each one comes once, and then the kind words take turns."""
        step = next((s for s in self._steps() if s not in self._steps_done), AND_THEN[len(self._steps_done) % len(AND_THEN)])
        self._steps_done.append(step)
        return step

    def truth(self) -> str:
        """What is really being done for them at this moment. The AI may say nothing else about it."""
        if self._unsent & {"help", "symptoms"}:
            return ("CareLine's system cannot be reached at the moment, so do not say that anybody was called or told. You keep trying to reach the nurses, "
                    "again every few seconds.")
        return f"{self._family_truth()} {self._nurse_truth()}".strip()

    def _family_truth(self) -> str:
        h, where = self.help or Help(), self._where()
        who, state = h.family_name, self.family_state
        if not who or state in ("", "waiting"):
            return ""
        if state in ("calling", "not_reached") and not h.family_hears:
            return (f"You cannot reach {who}: nothing rings there, because CareLine is not open on their phone. Say so honestly, and that somebody near them "
                    "with another phone should ring them.")
        return {
            "calling": f"You are calling {who} right now, to ask them to come and bring them to {where}. Nobody has picked up yet, so never say that "
                       "somebody is coming or on the way.",
            "talking": f"{who} has picked up and is hearing it now, and has not said yes yet.",
            "cannot": f"{who} cannot come.",
            "not_reached": f"{who} did not pick up yet. CareLine rings them again and again while they wait.",
            "coming": f"{who} has said yes and brings them to {where}.",
        }.get(state, "")

    def _nurse_truth(self) -> str:
        h = self.help or Help()
        at = f"the nurses of {h.nurse_at}" if h.nurse_at else self._staff()
        if h.nurse == "joining":
            return f"{h.nurse_name or 'A nurse'} of {h.nurse_at} is coming on this very line at this moment."
        if h.nurse == "has_case":
            return f"{h.nurse_name or 'A nurse'} of {h.nurse_at} has seen it and has taken their case."
        if h.handed_over and h.hospital and not h.also_asked:
            at += f", and those of {h.hospital.name}, which has just received everything they told you,"
        more = f" CareLine now rings {' and '.join(h.also_asked)} too, because nobody there has reacted." if h.also_asked else ""
        return f"{at[0].upper()}{at[1:]} are being rung right now, to take charge of them. No nurse has picked up yet.{more}"

    async def look_at_help(self) -> bool:
        """What has become of the calls for help. True if there is something new for her, in `news`."""
        if self._unsent and self.in_danger:
            return await self._try_the_line_again()
        before = self.help or Help()
        try:
            self.help = await self.backend.submit_help(self.call_id, None)
        except Exception:
            return False  # the next look is in a few seconds
        if self.can_go is not False:
            return False  # first they are asked if somebody can bring them
        news = " ".join(filter(None, [self._family_news(before.family_state), self._nurse_news(before)]))
        if not news:
            return False
        self.news = f"{news} {'' if self.family_is_coming else self._go_on()}".strip() + self._in_her_language()
        return True

    async def _try_the_line_again(self) -> bool:
        """It was down when they told us. Nobody knows about them yet, so this cannot wait for the end of the call."""
        said = self.to_tell
        await self._send_what_is_left()
        self.to_tell = said
        if self._unsent:
            return False
        if not self.in_danger:
            return False
        self.news = ("The line to the nurses is back. " + (f"{self._what_is_done()} {self._go_on()}" if self.can_go is False else
                                                           self._say(self.triage) if self.triage else "")) + self._in_her_language()
        return True

    def _go_on(self) -> str:
        return f"No goodbye: nobody has them yet, so you stay. In the same turn go on looking after them: {self.next_step()}."

    def _family_news(self, before: str) -> str:
        """Nobody has to hear every time that it rings again. That they picked up, or what they said, is always news."""
        h, state = self.help, self.family_state
        if state == before:
            return ""
        who = h.family_name or "Their family"
        if state == "talking":
            return (f"{who} has just picked up, and CareLine is telling them now what happened and asking them to come. Tell her that, in one or two "
                    "warm sentences. They have not said yes yet, so do not say that they are coming.")
        if state == "coming":
            return (f"{who} has just said yes: they, or somebody they send, pick her up and bring her to {self._where()}. Tell her, relieved, in one or two "
                    f"short sentences. {UNTIL_THEY_ARE_THERE}")
        if state == "cannot":
            return f"{who} cannot come. Tell her so, honestly and calmly, and in the same breath what happens now. {self._nurse_truth()}"
        if state == "not_reached" and not self._missed_once:
            self._missed_once = True
            return (f"{who} did not pick up. Tell her so, honestly and calmly, and in the same breath what happens now: CareLine rings them again and again. "
                    f"{self._nurse_truth()}")
        return ""

    def _nurse_news(self, before: Help) -> str:
        h = self.help
        if h.nurse == "has_case" and before.nurse != "has_case":
            return f"{self._nurse_truth()} Tell them that, with relief, in one short sentence."
        if len(h.also_asked) > len(before.also_asked) and h.nurse == "asked":
            return (f"Nobody at {h.nurse_at} has reacted yet, so CareLine now also rings the nurses of {h.also_asked[-1]}. Tell them that honestly, in one short "
                    "sentence.")
        return ""

    def nurse_arrives(self) -> None:
        self.nurse_here, self.news, self.holding = True, "", False

    def nurse_is_gone(self) -> None:
        """Her line broke before the AI had left: she is not left with nobody."""
        self.nurse_here = False
        self.news = ("The nurse's line has just broken off, and you are still with them. Tell them so in one calm sentence, and that CareLine rings the nurses "
                     f"again. {self._go_on() if self.she_waits else ''}") + self._in_her_language()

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
        return Notes([p for p in notes.problems if p.code not in said and not (done and p.code == "other") and (p.sure or not self.in_danger)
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
        if self.in_danger:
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
        if (answer := self._can_they_go()) is None and self._not_settled(reason) and self._sent_back >= 2 and reason != "caller_must_go":
            answer = False  # asked three times, and nobody knows how they get there: help is called now, while they are on the line
        if answer is not None:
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
        return self.in_danger and self.can_go is None and not self.nurse_here

    def finish_call(self, summary: str, reason: str = "all_done", call_back_minutes: int | None = None) -> str:
        """Accepts the end of the call, unless a check-in would end with questions the AI simply skipped, or somebody in danger would be
        left alone."""
        if self.nurse_here:
            self.summary, self.finished, self.goodbye_said = summary.strip() or self.summary, True, True
            return "Saved. A nurse is with them now: say nothing more."
        if self.she_waits and not (reason == "caller_must_go" and self._asked_to_stay):
            self.goodbye_said = False
            if reason != "caller_must_go":
                return f"Not yet. Nobody has them yet. {self._stay()}" + self._in_her_language()
            self._asked_to_stay = True
            return ("Not yet. They want to hang up while they are in danger and nobody has them. Ask them warmly, once, to stay with you, and say what is true: "
                    f"{self.truth()} If they still have to go, call finish_call with caller_must_go again." + self._in_her_language())
        alone = self.she_waits
        self.not_the_patient, self.had_to_go = reason == "not_the_patient", reason == "caller_must_go"
        red = self.red
        if self._not_settled(reason) and self._sent_back < 2:
            self._sent_back += 1
            self.goodbye_said = False
            return ("Not yet. Ask if they, or somebody they name, will bring her now. Then call finish_call again with `coming`."
                    if self.call_type == CallType.FAMILY_ALERT else f"Not yet. {self.to_ask()}" if self.undecided else
                    f"Not yet: this is a danger sign, and nobody knows how they get to the hospital. Ask: {CAN_THEY_GO}"
                    ) + self._in_her_language()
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
        if alone:  # they insist
            return (f"Saved. Now two or three short, warm sentences, with only what is true: {self.truth()} CareLine goes on ringing until somebody has them. The "
                    'phone stays in their hand, and they can call CareLine again at any second. Then "Bye bye."' + self._in_her_language())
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
                + ("A nurse came on the call and took over." if self.nurse_here else "The call ended before the assistant wrote a summary."))

    async def _send_the_rest(self) -> None:
        """The line was down when she told us this. She heard the safe advice, but the rules have not seen it, and nobody was
        alerted."""
        for _ in range(3):  # each try is patient by itself
            await self._send_what_is_left()

    async def _send_what_is_left(self) -> None:
        if "symptoms" in self._unsent:
            await self._record_symptoms([], None)
        if "location" in self._unsent and self.location:
            await self.record_location(self.location.description)
        if "help" in self._unsent and self.can_go is not None:
            await self._send_can_go()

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
