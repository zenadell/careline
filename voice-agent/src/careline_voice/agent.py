"""The LiveKit agent: wires the call script and tools to a CallController."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable, Awaitable, Callable
import re
from typing import Literal

from google.genai import types
from livekit import rtc
from livekit.agents import Agent, ModelSettings, RunContext, function_tool
from livekit.agents.utils.aio.channel import ChanClosed, ChanEmpty
from livekit.agents.voice.io import TimedString

from .call_flow import CARRY_ON, SECONDS_PER_WORD, asks, leaves_a_question, says_goodbye
from .controller import PIDGIN, CallController, speaks_english
from .schema import CallType, Language, Problem, SymptomCode, reports
from .sounds import SmallSounds
from .steady_voice import SteadyVoice
from .voice_check import VoiceCheck

OPENING = {
    CallType.CHECKIN: "The phone has just been picked up. Say your first words now (step 1 only), smiling and happy to call. "
                      "Then wait.",
    CallType.FAMILY_ALERT: "The phone has just been picked up. Say your first words now (step 1 only), then wait.",
    CallType.EMERGENCY: "The caller has just been connected. Answer at once and ask what happened.",
}

TAKE_OVER = """\
THE CALL IS ALREADY GOING ON. You had to cough for a moment. Said so far (CARELINE is you):
{so_far}
Do not greet again and do not start over. A quick "sorry" for the cough is enough, or nothing at all. Go on from there: the \
next step of the call, or the first question that has no answer yet."""

# On 24 December she asked "Is she at home right now?" and saved the call in the same breath. The result of that made her say goodbye
# before he could open his mouth. A result can wait, an answer cannot.
LET_THEM_ANSWER = ("You have just asked them something and they have not answered yet, so say nothing at all now, not one word: listen. When they have "
                   "answered, react to it in a few words. ")
NOT_SAVED_YET = LET_THEM_ANSWER + "The call is NOT saved yet: only when nothing is open any more, say goodbye and call finish_call again."

# The model was trained to add this to health talk, and rules in the prompt do not always stop it.
DISCLAIMER = re.compile(r"not (a )?(medical advice|substitute|diagnos)|(is|are) not (a )?(medical|diagnos)|"
                        r"(see|speak (to|with)|consult|contact) (a|your) (qualified )?(healthcare|medical|health care)|"
                        r"\bshow (it|this|that|them) to (a|your) (doctor|nurse)",
                        re.IGNORECASE)


# Now and then the model reads its tool call out loud ("tool code, print, record symptoms...") for twenty seconds
# instead of making it. It happened three times on one call, so it is handled as something normal, not as a rare fault.
CODE = re.compile(r"<\s*/?\s*tool|\btool_code\b|print\s*\(|default_api|```|\b(record_symptoms|record_location|get_help|finish_call)\b", re.IGNORECASE)
_ALL_WELL = re.compile(r"(?<!is )(?<!if )(?<!sure )\beverything\s+(\w+\s+){0,3}(okay|ok|fine|well|good|normal)\b|"
                      r"\byou (and (the |your )?baby )?(are|dey) (both )?(doing )?(fine|okay|healthy)\b(?!\?)", re.IGNORECASE)
# "I'm so glad you are fine": she is only happy about what she has just been told.
_GLAD = re.compile(r"\b(glad|happy|hope|thank\w*|(good|nice|sweet|great|lovely|wonderful) to (hear|know))\b", re.IGNORECASE)


def all_well_at(text: str, ended: bool = True) -> int | None:
    """Where the sentence begins in which she says that all is well. "Everything okay at home?" is a question, so a sentence is
    judged once it has ended."""
    for m in re.finditer(r"[^.!?]+[.!?]*", text):
        sentence = m[0]
        if not ended and m.end() == len(text) and sentence.rstrip()[-1:] not in tuple(".!?"):
            break
        if _ALL_WELL.search(sentence) and "?" not in sentence and not _GLAD.search(sentence):
            return m.start()
    return None


# "Chinedu is coming", "until your husband arrives": she once said it while his phone was still ringing, and nobody picked up.
_COMES = re.compile(r"\b(?<!you )(is|are|was|['’]s|(?<!you)['’]re) (already |now |just |also )*(coming|on (his|her|their|the) way|on the road|driving|heading|leaving)\b|"
                    r"\b(until|when|before|till|once|as soon as) (?!you\b|i\b)(\w+ ){1,3}(arrives?|comes?|gets? (there|here|to you)|reach\w*|is there)\b|"
                    r"\b(?<!you )(will|['’]ll|is going to) (be there|come|take you|bring you|pick you|carry you|drive you|arrive|reach you)\b|"
                    r"\bdey (come|road)\b", re.IGNORECASE)
_NOT_SAID_AS_TRUE = re.compile(r"\b(if|whether|ask\w*|hope|baby|babies|nobody|no one|contractions?|pains?)\b|\b(can|could) (come|bring|take|go)\b|"
                               r"(\bnot|n['’]t) (yet|here|on|coming|come|be)\b", re.IGNORECASE)


def says_they_come_at(text: str, ended: bool = True) -> int | None:
    """Where the sentence begins in which she says that somebody is on the way to them."""
    for m in re.finditer(r"[^.!?]+[.!?]*", text):
        sentence = m[0]
        if not ended and m.end() == len(text) and sentence.rstrip()[-1:] not in tuple(".!?"):
            break
        if _COMES.search(sentence) and "?" not in sentence and not _NOT_SAID_AS_TRUE.search(sentence):
            return m.start()
    return None


# "The nurses will call you", "go with any driver", "bye bye": on 25 December that was the end of the call for a woman whose water had broken.
_BYE = re.compile(r"\b(good ?bye|bye( ?-?bye)?)\b|\btake care( now| of yourself)?\s*[.!,]|\btalk (to you )?(soon|later)\b", re.IGNORECASE)
_NO_BYE = re.compile(r"(\b(not|never|no|without|before)|n['’]t)( \w+){0,4} (good ?bye|bye)", re.IGNORECASE)
_WILL_BE_CALLED = re.compile(
    r"\b(nurses?|clinic|hospital|they|somebody|someone|we|i|careline|doctor|midwife|centre)\b[^.!?]{0,40}?\b(will|(is|are) going to|go)( \w+)? "
    r"(call|ring|phone|contact) you\b|\b(they|we|i|she|he)['’]ll( \w+)? (call|ring|phone|contact) you\b|"
    r"\byou( will|['’]ll)( \w+)? be (called|rung|contacted)\b", re.IGNORECASE)
_SENDS_OFF = re.compile(
    r"\b(go|come|leave|travel|ride) (now |at once |straight away |there )*(together )?(with|by) (any|a|an|the|your|whoever|whichever|somebody|someone|anybody|anyone)\b"
    r"[^.!?]*|\b(find|make) your( own)? way\b|\b(get|take|bring) yourself\b|\b(go|get|head|come|rush|run) (straight |now |quickly )*(to|for) (the |that |your )?"
    r"(nearest )?(clinic|hospital|health cent\w+|emergency)\b[^.!?]*\b(now|right away|at once|immediately|yourself|quickly)\b", re.IGNORECASE)
_ASKS_AGAIN = re.compile(r"\b(can|could|are|will) you (able to |be able to |manage to )?(get|go|come|reach|make it|travel|walk)\b[^.!?]*\b(there|clinic|hospital|health cent\w+|here)"
                         r"\b[^.!?]*\?", re.IGNORECASE)


def leaves_her_at(text: str, ended: bool = True, cannot_go: bool = True, has_a_nurse: bool = False) -> int | None:
    """Where the sentence begins that would leave somebody in danger alone. `cannot_go`: they have said so, so nobody sends them off either."""
    for m in re.finditer(r"[^.!?]+[.!?]*", text):
        s = m[0]
        if not ended and m.end() == len(text) and s.rstrip()[-1:] not in tuple(".!?"):
            break
        if cannot_go and _ASKS_AGAIN.search(s):
            return m.start()
        if "?" in s:
            continue
        if (_BYE.search(s) and not _NO_BYE.search(s) or not has_a_nurse and _WILL_BE_CALLED.search(s) or cannot_go and _SENDS_OFF.search(s)):
            return m.start()
    return None


def says_all_well(text: str, ended: bool = True) -> bool:
    return all_well_at(text, ended) is not None


def sentence_start(text: str, at: int) -> int:
    return max(text.rfind(mark, 0, at) for mark in ".!?") + 1


class CareLineAgent(Agent):
    def __init__(
        self,
        controller: CallController,
        instructions: str,
        on_family_call: Callable[[CallController], Awaitable[None]] | None = None,
        greet_on_enter: bool = True,
        on_sound: Callable[[float], None] = lambda seconds: None,
        on_event: Callable[[str, str], None] = lambda kind, text: None,
        on_slip: Callable[[str], None] | None = None,
        on_stuck_voice: Callable[[], None] | None = None,
        small_sounds: SmallSounds | None = None,
    ) -> None:
        super().__init__(instructions=instructions)
        # Outbound calls greet only once the phone is answered (see worker.py).
        self._greet_on_enter = greet_on_enter
        self._first_words = ""  # only for an AI that takes over a call
        self._told_to_greet = False
        self.controller = controller
        self._on_family_call = on_family_call
        self._on_sound, self._on_event = on_sound, on_event
        self._family_called = False
        self._on_slip, self._slips = on_slip, 0
        self._stayed = 0  # how often it was kept from leaving her alone
        self._slipped = ""  # what was wrong with this turn, until the call flow is told
        self._sounding, self._got = False, 0.0  # her sound is coming in, and the seconds of it so far
        self._pieces: list[tuple[int, float]] = []  # for each piece of text: letters before it, and seconds of sound
        self._passed: dict[str, int] = {}  # what she was allowed to finish in this turn, up to that letter
        self._on_stuck_voice, self._voice_check = on_stuck_voice, VoiceCheck()
        self._small_sounds = small_sounds
        self._waited = 0  # for an answer, before the call was saved

    async def on_enter(self) -> None:
        try:
            self.realtime_llm_session.on("input_speech_started", self._on_google_hears)
        except RuntimeError:
            pass  # another kind of model
        if self._greet_on_enter:
            self.greet()
        elif self._first_words:
            self._speaking_first = asyncio.create_task(self._speak_when_connected())

    async def _speak_when_connected(self) -> None:
        """On a slow line a fresh AI needs up to 15 seconds to connect, and LiveKit forgets what it was told after 5."""
        for _ in range(600):
            if self.connected():
                break
            await asyncio.sleep(0.05)
        try:
            if self.session.current_agent is self:
                self.session.generate_reply(instructions=self._first_words)
        except RuntimeError:
            pass  # the call has ended

    def _on_google_hears(self, _) -> None:
        """The plugin also says this when the AI only begins its next sentence."""
        if self.steady and not getattr(self.realtime_llm_session, "_opening_generation", False):
            self.steady.caller_cut_in()

    # --- the line to Google (the plugin has no public names for it: without them, the call flow is only less sure) ---

    @property
    def steady(self) -> SteadyVoice | None:
        try:
            voice = self.session.output.audio
        except RuntimeError:
            return None  # not on a call
        return voice if isinstance(voice, SteadyVoice) else None

    def connected(self) -> bool:
        try:
            return getattr(self.realtime_llm_session, "_active_session", True) is not None
        except RuntimeError:
            return False  # it has not even started

    async def sign_of_life(self, patience: float = 6.0) -> float | None:
        """Seconds until Google answers. All it has sent before that answer is here by then, also on a slow line."""
        try:
            line = self.realtime_llm_session._active_session._ws
            async with asyncio.timeout(patience):
                return await (await line.ping())
        except TimeoutError:
            return patience
        except Exception:
            return None

    def tell_now(self, instructions: str) -> bool:
        """Straight to Google, past LiveKit's queue. False: not possible (after an upgrade, say)."""
        try:
            self.realtime_llm_session._send_client_event(types.LiveClientRealtimeInput(
                text=f"<instructions>\n{instructions}\n</instructions>"))
            return True
        except (AttributeError, RuntimeError):
            return False

    def taking_over(self, so_far: str, first_words: str = CARRY_ON) -> CareLineAgent:
        """A fresh AI for a call that is already going on, because this one stopped working."""
        script = f"{self.instructions}\n\n{TAKE_OVER.format(so_far=so_far)}" if so_far else self.instructions
        fresh = CareLineAgent(self.controller, script,
                              on_family_call=self._on_family_call, greet_on_enter=self._told_to_greet and not so_far, on_sound=self._on_sound,
                              on_event=self._on_event, on_slip=self._on_slip, on_stuck_voice=self._on_stuck_voice,
                              small_sounds=self._small_sounds)
        fresh._family_called = self._family_called
        fresh._first_words = first_words if so_far else ""
        return fresh

    def drop_reply(self) -> None:
        """Close the reply Gemini opened and left empty. LiveKit has no public call for it, so without this (after an
        upgrade, say) the call still goes on, only about 10 seconds later."""
        close = getattr(self.realtime_llm_session, "_mark_current_generation_done", None)
        if close:
            close()

    def _slip(self, said: str, ended: bool = False) -> tuple[str, int] | None:
        """Things she must never hear, and where in the text they begin."""
        c, passed = self.controller, self._passed
        if c.nurse_here:
            return ("code", m.start()) if (m := CODE.search(said)) else None
        if c.news and "news" not in passed and not c.finished:
            return "news", 0  # the AI does not know it yet: this turn is begun anew
        if m := CODE.search(said):
            return "code", m.start()
        if "disclaimer" not in passed and (m := DISCLAIMER.search(said)):
            return "disclaimer", sentence_start(said, m.start())
        if (c.call_type == CallType.CHECKIN and c.triage is None and "all_well" not in passed
                and (at := all_well_at(said, ended)) is not None):
            return "all_well", at
        if c.nobody_is_coming_yet() and "not_coming" not in passed and (at := says_they_come_at(said, ended)) is not None:
            return "not_coming", at
        alone = c.she_waits or c.in_danger and c.can_go is None and c.call_type != CallType.FAMILY_ALERT and not c.finished
        if alone and "leaving" not in passed and self._stayed < 15 and (at := leaves_her_at(
                said, ended, cannot_go=c.can_go is False, has_a_nurse=bool(c.help and c.help.nurse in ("has_case", "joining")))) is not None:
            return "leaving", at
        if (m := PIDGIN.search(said, passed.get("pidgin", 0))) and speaks_english(c.heard):
            return "pidgin", sentence_start(said, m.start())
        return None

    def _keep_from_her(self, kind: str, said: str, begins: int) -> bool:
        """She is never stopped in the middle of a sentence: it is taken out as a whole before she begins it, or she finishes
        it. True if it is out."""
        voice, good = self.steady, said[:begins]
        if kind == "pidgin" and not asks(good):
            if good and voice and voice.is_heard:
                kind = "pidgin_end"  # she goes on in English while her first words are still being heard
            else:
                good = ""  # nothing was heard yet: she says it all again in English
        gone = voice is None or voice.take_back(self._seconds_of(good, words=kind != "code"))
        if kind == "code" and not gone:  # nobody should hear that to the end
            voice.silence()
            gone = True
        if not gone:
            self._slipped = {"all_well": "said_well", "not_coming": "said_coming", "leaving": "said_leaving"}.get(kind, "")  # she corrects herself afterwards
            return False
        if kind == "disclaimer" or good and kind == "pidgin":
            self._on_event("nudge", "left out a robotic disclaimer" if kind == "disclaimer" else
                           "left out the Pidgin end of an English turn")
            return True
        self._slipped = kind
        if not self._sounding:
            self._tell_slip()
        return True

    def _tell_slip(self) -> None:
        if self._slipped:
            kind, self._slipped = self._slipped, ""
            self._slips += kind != "news" and not kind.endswith("leaving")  # no mistake of the AI, or one that is never let pass
            self._stayed += kind.endswith("leaving")
            self._on_slip(kind)

    def _seconds_of(self, text: str, words: bool = True) -> float:
        """Where in her sound this text ends: each piece of text comes right before the second of sound it belongs to. Without
        `words`: rather one good word too few than one bad word."""
        if not text.strip():
            return 0.0
        letters, seconds = max((p for p in self._pieces if p[0] <= len(text)), default=(0, 0.0))
        by_words = len(text[:letters].split()) * SECONDS_PER_WORD
        if seconds > by_words + 1.5:  # this turn had to wait and came all at once
            seconds = by_words
        return max(0.1, seconds + len(text[letters:].split()) * SECONDS_PER_WORD * words)

    def _call_is_over(self) -> bool:
        """Saved, goodbye said, and she has not spoken since. The model still answers the tool result, with a second
        goodbye or "I have said it already", and nobody should hear that."""
        c = self.controller
        return c.finished and c.goodbye_said and not c.spoke_after_goodbye

    def _they_owe_an_answer(self) -> bool:
        """She has asked them something in this turn, and they have not said a word since."""
        c = self.controller
        try:
            talking = self.session.user_state == "speaking"
        except RuntimeError:
            talking = False
        return not c.answered and not talking and not c.hearing and leaves_a_question(c.saying)

    def _after_their_answer(self, out: dict) -> dict:
        """The result of a tool must not talk into the answer to her own question. What it says is done after that."""
        c, tell = self.controller, out.get("say_to_patient", "")
        if not tell or not self._they_owe_an_answer():
            return out
        c.holding = True
        if c.red or c.all_said():
            c.news = tell  # this must be said, whatever they answer
        return out | {"say_to_patient": f"{LET_THEM_ANSWER}Then: {tell}"}

    async def realtime_audio_output_node(
        self, audio: AsyncIterable[rtc.AudioFrame], model_settings: ModelSettings
    ) -> AsyncIterable[rtc.AudioFrame]:
        if self._call_is_over() or self.controller.holding:
            async for _ in audio:
                pass
            return
        self._sounding, self._got, to_its_end = True, 0.0, False
        try:
            async for frame in Agent.default.realtime_audio_output_node(self, audio, model_settings):
                if self._on_stuck_voice and self._voice_check.is_stuck(frame):
                    self._on_stuck_voice()
                    break
                if not self._got:
                    for small in self._small_sound(frame.sample_rate):
                        yield small
                self._got += frame.duration
                self._on_sound(frame.duration)
                yield frame
                if self.steady and self.steady.turn_is_over:
                    break  # the rest was taken back
            to_its_end = True
        finally:
            self._sounding, self._got = False, 0.0
            if not to_its_end and self.steady:
                self._keep_the_rest(audio)
        if self.steady:
            self.steady.all_here()
        self._tell_slip()

    def _keep_the_rest(self, audio: AsyncIterable[rtc.AudioFrame]) -> None:
        """LiveKit stops a sentence when the next one begins. On a slow line the end of it often came in the same moment, and
        it still belongs to her sentence."""
        try:
            while True:
                self.steady.add(audio.recv_nowait())
        except (ChanEmpty, ChanClosed, AttributeError):
            if getattr(audio, "closed", False):
                self.steady.all_here()

    def _small_sound(self, rate: int) -> list[rtc.AudioFrame]:
        what, frames = self._small_sounds.next(rate) if self._small_sounds else ("", [])
        if what:
            self._on_event("sound", what)
        return list(frames)

    async def transcription_node(
        self, text: AsyncIterable[str | TimedString], model_settings: ModelSettings
    ) -> AsyncIterable[str | TimedString]:
        """Captions and transcripts without the model's own stage directions, e.g. *call_tool_use_thinker_agent* or <laugh>.
        The text arrives about a second before its sound is played, so a disclaimer can still be left out."""
        hidden, said = False, ""
        if self._call_is_over() or self.controller.holding:
            async for _ in text:
                pass
            return
        self._voice_check.new_turn()
        self._pieces, self._passed, self._slipped = [], {}, ""
        if self.steady:
            self.steady.new_turn()
        async for part in text:
            self._pieces.append((len(said), self._got))
            if self.steady:
                self.steady.says(str(part), self._seconds_of(said))
            if not said:
                self.controller.said_before, self.controller.answered = self.controller.saying, False
            said += str(part)
            self.controller.saying = said
            self._voice_check.says(said)
            slip = self._slip(said) if self._on_slip and self._slips < 5 else None
            if slip:
                if self._keep_from_her(slip[0], said, slip[1]):
                    if good := said[:slip[1]][len(said) - len(str(part)):]:
                        yield good
                    return
                self._passed[slip[0]] = len(said)
            if says_goodbye(said):  # set while it speaks: finish_call runs before the end of this text
                self.controller.goodbye_said, self.controller.spoke_after_goodbye = True, False
            shown = ""
            for piece in re.split(r"([*<>])", str(part)):
                if piece in ("*", "<", ">"):
                    hidden = not hidden if piece == "*" else piece == "<"
                elif not hidden:
                    shown += piece
            if shown == str(part):
                yield part
            elif shown:
                yield shown
        if self._on_slip and self._slips < 5 and (slip := self._slip(said, ended=True)):
            self._keep_from_her(slip[0], said, slip[1])  # its last sentence had no full stop
        if said.strip() and not says_goodbye(said):
            self.controller.goodbye_said = False  # the call goes on

    def greet(self) -> None:
        self._told_to_greet = True
        self.session.generate_reply(instructions=OPENING[self.controller.call_type])

    @function_tool
    async def record_symptoms(self, context: RunContext, problems: list[Problem], fine: list[SymptomCode],
                              caller_language: Language | None = None) -> dict:
        """Send what you heard to the CareLine rule engine, which decides urgency. It may first want to know more.

        Args:
            problems: Every problem they have, also a mild one, and every answer that was not clear.
            fine: Codes of everything you asked about that is clearly fine.
            caller_language: The language they are speaking now (pcm = Nigerian Pidgin), or asked you to speak.
        """
        return self._after_their_answer(await self.controller.record_symptoms(reports(problems, fine), caller_language))

    async def _family_call(self) -> None:
        help_ = self.controller.help
        if help_ and help_.family and self._on_family_call and not self._family_called:
            self._family_called = True
            await self._on_family_call(self.controller)

    @function_tool
    async def get_help(self, context: RunContext, can_go_now: bool, place: str = "") -> dict:
        """After a danger sign: get them help. Call it as soon as they have said if somebody with them can bring them to the hospital now. If not,
        CareLine rings their family and the nurses at once, and you stay on the line until somebody has them. Call it again with true if
        somebody turns up who brings them.

        Args:
            can_go_now: True if they leave for the hospital now, with somebody who brings them. False if they are alone, cannot move, have
                no transport, or do not know how.
            place: Where they are now, in their own words, if they have told you.
        """
        out = await self.controller.get_help(can_go_now, place)
        await self._family_call()
        return self._after_their_answer(out)

    @function_tool
    async def record_location(self, context: RunContext, description: str) -> dict:
        """Record where the caller is right now, in their own words.

        Args:
            description: The place as the caller described it: landmark, junction, church, market, street, town.
        """
        return await self.controller.record_location(description)

    @function_tool
    async def finish_call(
        self, context: RunContext, summary: str,
        reason: Literal["all_done", "caller_must_go", "not_the_patient"] = "all_done",
        problems: list[Problem] | None = None, fine: list[SymptomCode] | None = None,
        call_back_minutes: int | None = None, coming: bool | None = None,
    ) -> dict | str:
        """Save the summary for the nurse and close the call. Call it in the same turn as your goodbye, and never in a turn with a question.

        Args:
            summary: ONE short sentence in English, 20 words at most, because they are waiting on the line: the main
                problem, what was agreed, and any question for the nurse. Do not list what is fine.
            reason: all_done when the call is complete, caller_must_go when they want to hang up now,
                not_the_patient when someone else answered and she cannot come to the phone.
            problems: Only with caller_must_go: the problems she told you about, if you have not sent them yet.
            fine: Only with caller_must_go: codes of what she said is fine, if you have not sent them yet.
            call_back_minutes: If you call again: in how many minutes, as they said it. 0 if they named no time, -1 if they
                want no other call.
            coming: Only on a call to the family: true if they, or somebody they named, bring her now, false if nobody can.
        """
        await asyncio.sleep(0.05)  # her last words are on their way through transcription_node
        if reason == "all_done" and self._waited < 3 and self._they_owe_an_answer():
            self._waited += 1
            self.controller.holding, self.controller.goodbye_said = True, False
            return NOT_SAVED_YET
        out = await self.controller.record_and_finish(reports(problems or [], fine or []), summary, reason, call_back_minutes, coming)
        await self._family_call()
        return out

