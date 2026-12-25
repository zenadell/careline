"""Keeps a call moving, the way a good caller does.

The voice model runs the conversation, but it can stop after "okay, I understand", stay quiet after an answer, or
forget to hang up. On the phone each of those is dead air: the mother cannot see whose turn it is. So the code
listens for silence and, depending on who should be speaking, tells the model to go on, asks if she is still there,
or ends the call after the goodbye.

The model service itself can also freeze in the middle of a sentence, or its voice gets stuck (see voice_check.py). On
the real calls where that happened, the same AI broke again soon after. So it gets no second try: a fresh one takes over
the call at once, knowing everything said so far.

A slow line looks just like an AI that has stopped. So before the code steps in, it asks Google for a sign of life: when that
comes back, everything Google sent before it has arrived too. And nothing here ever stops a sentence that she has begun.

What the code has to tell the AI while the two are talking (what the rules engine decided, that her husband has picked up, or that
she was interrupted and has not been heard to the end) is `controller.news`. It never breaks into her question, nor into the
caller's answer to it, as it did in the call of 24 December, 13:45. It waits for the AI's next turn, which is then begun anew with
the news, before a word of it was heard (`on_slip`). Or for a moment in which nobody speaks (`_wait`)."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from .controller import CallController, speaks_english
from .schema import CallType, TriageLevel
from .steady_voice import SteadyVoice

log = logging.getLogger("careline.flow")

GOODBYE = re.compile(
    r"\b(good\s?bye|bye|take care|god bless|safe journey|have a (good|nice|lovely|blessed)|call (you |her )?back later|"
    r"we go (yarn|talk)|sai an jima|ka [oọ] d[iị]|[oó] d[aà]b[oọ])", re.IGNORECASE)

GO_ON = ("You stopped without asking anything, so she is waiting in silence and does not know it is her turn. "
         "Say only your next question now, naturally. Do not apologise or explain.")
WRAP_UP = ("The caller has had your advice. If they agreed or have nothing more to ask, call finish_call now, without "
           "saying anything first. Otherwise ask the one thing that is still open.")
STAY_WITH_HER = ("There is a danger sign and nothing is settled yet, so do not leave them in silence. If they have not said yet if somebody can bring "
                 "them, ask one short question now: is somebody with them right now who can bring them to the hospital? If they have said it, "
                 "call get_help now, without saying anything first.")
KEEP_COMPANY = ("They are in danger and wait on the line, nobody has them yet, and it is quiet. True right now: {truth} If they owe you an answer, ask it once more "
                "in easier words. If not, go on looking after them: {step}. One short, calm turn, and nothing that you have said already. No goodbye, and never "
                "say that somebody is coming.")
UNTIL_THEY_COME = ("Their family has said yes and is on the way, and it is quiet. If they have said that they do not need you any more, say a warm goodbye and "
                   "call finish_call in the same turn. If not, stay with them: {step}. One short, calm turn.")
ARE_YOU_THERE = ("They have not said a word for a while, and they are in danger. Say their name if you know it, ask if they can hear you, and that they can also "
                 "tap on the phone or make any sound. Then be quiet and listen.")
NO_WORD_FOR_MINUTES = ("They have not answered for many minutes. In two or three short, warm sentences, with only what is true: {truth} CareLine goes on ringing until "
                       "somebody has them, and they can call CareLine again at any second. Then a soft goodbye.")
NURSE_HERE = ("{who} is on this very line now, and the two of them can hear each other. Say this in ONE short, warm sentence, to both: that {who} is here now and "
              "takes over from you. No question, no advice, no goodbye, and nothing after it.")
INTERRUPTED = ('They spoke while you were talking, so you stopped, and they have NOT heard this: "{left}". First answer what they have just said, '
               'in a few words. Then finish what you were saying, in easy words, as people do ("so, what I was asking..."), unless they have '
               "already answered it. Begin nothing else before that is done.")
ONLY_A_NOISE = ('You stopped because it sounded as if they spoke, but no words came through. They have NOT heard this: "{left}". Say in two or '
                'three words that you did not catch them, and go on with it in the same breath, in easy words ("sorry, I didn\'t catch that. '
                'So, as I was saying..."). Never ask twice.')
JUST_SPOKE = "They have just answered you. React to that first, in a few words of your own, so that they feel heard. Then: "
# "One moment", "I dey record am": the AI is preparing a tool call, which takes it a few seconds. Speaking to it now
# would make it drop that call, and a danger sign would not reach the rules engine.
HOLD_ON = re.compile(r"moment|second|hold on|wait(?! to)|let me|make (i|we)\b|\b(i|we)\b(?! (want|need))[^.?!]*right away|quick|record|note|sav(e|ing)|check|"
                     r"(writ(e|ing)|put(ting)?) (it|that|this|them|everything)( all)? down", re.IGNORECASE)
# After a tool result, "hmm, let me see" is only a filler: no tool call is on its way.
RECORDING = re.compile(r"record|note|sav(e|ing)|check|updat|file|writ(e|ing)|down", re.IGNORECASE)
TOOL_NOW = ("You said you would do something, but no tool has been called. If they told you about any symptom that is not "
            "recorded yet, call record_symptoms now. If they said if they can get to the hospital, call get_help now. If the call is over, call finish_call now. Otherwise ask your next "
            "question.")
# What the AI is stopped from saying, and what it is told instead.
SLIPS = {
    "code": ("AI read out a tool call instead of making it", "Your tool call did not go through: you spoke it as text. "
             "Make the same call again now, as a real function call, and say nothing with it."),
    "all_well": ("AI wanted to say all is well before the check was done", "Nothing has been checked yet, so never say that "
                 "all is well. "),
    "said_well": ("AI said all is well before the check was done", "You have just said that all is well, but nothing has been "
                  "checked yet. Take it back in a few easy words, as people do (\"well, let me check that properly first\"). "),
}
RECORD_NOW = 'Then call record_symptoms with every answer she gave, and say only "one moment" with it.'
ASK_ON = "Say nothing about checking: just ask your next question, naturally."
IN_ENGLISH = ("They speak plain English, and what you were going to say was Pidgin. They have not heard a word of it. Say the same "
              "now in plain English, and only plain English from now on. Do not mention the language.")
SLIPS["not_coming"] = ("AI wanted to say that somebody is coming, before anybody has said yes", "You were going to say that somebody is coming "
                       "for them. Nobody has said yes yet. Say only what is true: {truth}")
SLIPS["said_coming"] = ("AI said that somebody is coming, before anybody has said yes", "You have just said that somebody is coming for them, "
                        "but nobody has said yes yet. Put it right at once, in a few easy words: {truth}")
SLIPS["leaving"] = ("AI wanted to leave her alone: taken out", "You were going to say goodbye, or that they will be called, or to send them off by themselves. They "
                    "are in danger and nobody has them yet, so you stay on the line. True right now: {truth} Say that in a few warm words, and go on looking "
                    "after them: {step}.")
SLIPS["said_leaving"] = ("AI said something that leaves her alone: it takes that back", "What you have just said sounds as if you leave them alone. Take it back at "
                         "once: you are not going anywhere, you stay on the line until somebody has them. True right now: {truth} Then go on looking after "
                         "them: {step}.")
SLIPS["pidgin"] = ("AI answered English in Pidgin: said again in English", IN_ENGLISH)
SLIPS["pidgin_end"] = ("AI slid into Pidgin: went on in English", "They speak plain English, and in the middle of your turn you went over "
                       "to Pidgin. They have heard only your first words, not your question. Ask it now in plain English, without "
                       "repeating the first words, and only plain English from now on. Do not mention the language.")
TELL = "You have the tool result and they are still waiting. Do now what it says: "
ANSWER = ("They have just spoken and are waiting for you. Respond to what they said in a few words and go on with "
          "your next question. If you did not hear them well, say so and ask again.")
# "No, that's all": nothing can follow but goodbye, so there is no reason to wait long for the AI.
NOTHING_MORE = re.compile(r"\W*(no|nope|nothing|none|okay|ok|thank|that'?s (all|it)|bye|a'?a\b|babu|mba|rara|r[aá]r[aá])\b",
                          re.IGNORECASE)
ANY_QUESTION = re.compile(r"\b(questions?|ask|anything else|tambaya|aj[uụ]j[uụ]|[iì]b[eé][eè]r[eè])\b", re.IGNORECASE)
CLOSE = ('They have nothing more to ask. Say only "Okay, take care. Bye bye." in their language, and call finish_call in '
         "the same turn.")
SAY_BYE = ('The call is saved and they are still on the line. If they just asked something, answer it in one short '
           'sentence. Then say "Okay, take care. Bye bye." in their language, and nothing else.')
STILL_THERE = ('They have gone quiet. Say only what people say on the phone, such as "Hello? Can you hear me?" '
               '("Hello? You dey hear me?" in Pidgin), and wait.')
ASK_AGAIN = "Still nothing. Ask your last question once more, in fewer and simpler words. Say nothing else."
# The first words of a fresh AI in a call that is already going on.
CARRY_ON = ("Go on with the call now, in one short turn. If their last words have had no answer yet, react to them first, in a "
            "few words of your own. Then the next step of the call.")
# "Eiya, you need some rest. And": the end of a turn, but not of a sentence.
BROKE_OFF = re.compile(r"[\w,]\s*$")
CALL_BACK = ("They are not answering any more. Say in one sentence that you will call back later, and say goodbye.")


FAMILY = {"talking": "has picked up, CareLine is telling them now", "coming": "said yes: they, or somebody they send, bring her",
          "cannot": "cannot come, the nurses are rung to take charge", "not_reached": "did not pick up, the nurses are rung to take charge",
          "hospital": "is not needed any more, the hospital has taken charge"}


@dataclass(frozen=True)
class Waits:
    """Seconds of silence before the code steps in."""

    go_on: float = 3.0  # the AI ended its turn without a question
    tool: float = 5.0  # the AI said "one moment": its tool call must come within this time
    danger: float = 6.0  # she named a danger sign: so long the AI has to hand it over, then the code does it
    answer: float = 6.0  # she spoke, no reply: it may be preparing a tool call without a word
    last_answer: float = 3.0  # she said she has no more questions: only the goodbye is left
    cut_in: float = 3.0  # the same after she talked over it: then the reply is usually empty and never ends
    hello: float = 2.2  # the same after a short "hello" at the start, which the AI may not notice: no symptom can be lost
    ignored: float = 3.0  # she got no answer for this long and speaks again: she must not wait the full time twice
    unheard: float = 2.5  # this much of its voice was sent and not played
    after_tool: float = 6.0  # the AI is reading a tool result: it normally speaks after 2 to 3 s, at most 5
    stuck: float = 12.0  # a tool that never comes back
    quiet: float = 9.0  # she has not answered a question
    news: float = 1.0  # there is something to tell her, and nobody speaks
    unanswered: float = 4.0  # the same after a question of ours: she may be thinking about her answer
    look: float = 3.0  # between two looks at the call to her family
    company: float = 11.0  # she waits for help, and nobody has spoken for so long
    nurse_takes_over: float = 9.0  # a nurse is on the line: at the latest then the AI is gone
    goodbye: float = 2.5  # after the goodbye, before hanging up: on a weak network she hears it up to 2 s later
    last_words: float = 3.5  # she says bye too, and the AI may answer her
    say_bye: float = 4.0  # the call is saved: the goodbye normally starts within 2 to 4 s
    no_goodbye: float = 6.0  # told to say goodbye, and still nothing: hang up anyway
    frozen: float = 3.0  # in the middle of a turn no more sound comes. In 309 real replies: never longer than 0.9 s
    broke_off: float = 0.8  # its turn is over in the middle of a sentence
    dead: float = 4.5  # told to speak, and still nothing: replace it
    fresh: float = 8.0  # a fresh AI has to connect first: it normally speaks after 3 s
    connect: float = 20.0  # on a slow line it once needed 14 s only for that
    reconnect: tuple[float, ...] = (0.0, 1.0, 3.0)  # before each fresh AI after a lost connection


SECONDS_PER_WORD = 0.4
QUESTION = re.compile(r"([^.!?…]*)\?")
# They are talking to somebody else, and she has said that she waits.
PATIENT = re.compile(r"\btake your time\b|\bi(['’]m| am) (still )?here\b", re.IGNORECASE)
FEW_WORDS = 6  # she had only begun
# In danger and silent: every third quiet moment she is asked if she can hear. After so many, about eight minutes, the call is closed, and
# the backend goes on ringing the nurses.
ASKS_EVERY, SILENT_FOR = 3, 26
SHORT = 1.5  # seconds: a "hello" or "yes", with the half second it takes to notice that she has stopped


def asks(text: str) -> bool:
    """She waits for an answer. "Ah, dizzy? Eiya, sorry. Thank God it has stopped." is no question: it only repeats her word."""
    return any(len(m[1].split()) > 3 or len(text[m.end():].split()) <= 2 for m in QUESTION.finditer(text))


# "Call me again if anything changes, okay?": she waits for no answer.
_ONLY_POLITE = re.compile(r"\b(okay|ok|alright|all right|right|abi|you hear)\s*\?\s*$", re.IGNORECASE)


def leaves_a_question(text: str) -> bool:
    """They owe her an answer. "Is she at home right now? Okay, take care, bye!" does too, and "Okay? Bye bye." does not."""
    before, mark, after = text.strip().rpartition("?")
    if not mark:
        return False
    last = re.split(r"[.!?…]", before)[-1]
    if _ONLY_POLITE.search(last + mark):
        return False
    return len(last.split()) > 3 if GOODBYE.search(after) else asks(text)


def says_goodbye(text: str) -> bool:
    """Only at the end of what it said: "take care of yourself, a nurse will call you" does not end a call."""
    return "?" not in text and bool(GOODBYE.search(text.strip()[-45:]))


async def until_she_can_hear(session, patience: float = 20.0) -> bool:
    """A hello that is said before her phone or browser is connected to our sound is lost. And if she speaks in that moment,
    LiveKit 1.9.6 gives up on the connection: not one sound is played in the whole call, while the captions go on as if all
    is well. That was the call of 23 December, 12:44. So nothing is said before she can hear it."""
    try:
        connected = session.room_io.subscribed_fut
    except RuntimeError:  # the `console` command has no room
        return True
    if connected is None:
        return True
    await asyncio.wait({connected}, timeout=patience)
    return connected.done()


class CallFlow:
    def __init__(self, session, controller: CallController, hang_up: Callable[[], object],
                 on_event: Callable[[str, str], None] = lambda kind, text: None, waits: Waits = Waits(),
                 replace_ai: Callable[[str], object] | None = None,
                 drop_reply: Callable[[], object] = lambda: None,
                 connected: Callable[[], bool] = lambda: True,
                 sign_of_life: Callable[[], Awaitable[float | None]] | None = None,
                 tell_now: Callable[[str], bool] = lambda instructions: False,
                 leave: Callable[[], object] | None = None) -> None:
        self.session, self.controller, self.hang_up = session, controller, hang_up
        self.on_event, self.waits = on_event, waits
        self.replace_ai, self.drop_reply = replace_ai, drop_reply
        self.leave = leave or hang_up  # the call goes on without the AI
        self.connected, self.sign_of_life, self.tell_now = connected, sign_of_life, tell_now
        self.voice: SteadyVoice | None = None  # what she is saying, and what of it is still to be heard
        # Someone who called the emergency line and went silent may have collapsed: keep trying much longer.
        self.max_tries = 8 if controller.call_type == CallType.EMERGENCY else 2
        self._agent, self._user = "listening", "listening"
        self._last_said = ""
        self._broke_off = False
        self._she_spoke = False
        self._she_said = ""
        self._after_tool = False
        self._from_tool = False  # what it says now follows a tool result
        self._she_cut_in = False
        self._left = ""  # what they have not heard of her last sentence, because they spoke
        self._turns, self._ai_stopped = 0, 0.0  # how often the AI has spoken, and when it last stopped
        self._she_started = self._she_stopped = self._her_seconds = 0.0  # since the AI last spoke
        self._ignored = False
        self._unplayed, self._unplayed_since, self._told_unheard = 0.0, 0.0, False
        self._told_to_say_bye = False
        self._tries = 0
        self._quiet_moments = 0  # in danger, and she has said nothing since then
        self._told_of_the_nurse = self._gone = False
        self._leaves: asyncio.TimerHandle | None = None  # the AI, when a nurse has come
        self._giving_up = False
        self._last_sound = 0.0  # when the last piece of her voice came in
        self._sound_until = 0.0  # when the sound received so far will have been played, on a good line
        self._coming = False  # her answer has begun to arrive and is not heard yet
        self._ai_has = 0.0  # it was told to speak or to call a tool and has not started yet: the seconds it gets
        self._told_at = 0.0
        self._hanging_up = False
        self._replacements = self._refused = 0
        self._timer: asyncio.TimerHandle | None = None
        self._asking: asyncio.Task | None = None  # for a sign of life
        self._promises = 0  # "let me write that down", so many times in a row, and no tool was called
        self._stopped = False
        self._saving: asyncio.Task | None = None  # the code is saving what the AI did not
        self._danger: asyncio.TimerHandle | None = None
        self._watching: asyncio.Task | None = None  # what becomes of the calls for help, while she waits
        session.on("agent_state_changed", self._on_agent)
        session.on("user_state_changed", self._on_user)
        session.on("user_input_transcribed", self._on_words)
        session.on("conversation_item_added", self._on_item)
        session.on("function_tools_executed", self._on_tools)
        session.on("close", self._on_close)

    # --- what happened --------------------------------------------------------------------------------

    def not_listening_yet(self) -> None:
        """What is said while the line is still being connected is mostly meant for somebody in the room. In the call of 23
        December, 18:50, the AI answered that, and never said hello."""
        if self.controller.call_type != CallType.EMERGENCY:
            self.session.input.set_audio_enabled(False)

    def told_to_greet(self) -> None:
        """She has picked up, and the first hello must come soon. People say "hello?" as they pick up, and that must not
        cut off our own: the microphone opens with our first sound, and LiveKit shields the next three seconds. Whoever calls
        the emergency line is heard from the first moment."""
        self.not_listening_yet()
        self._give_it(self.waits.fresh)
        self._wait()

    def _give_it(self, seconds: float) -> None:
        self._ai_has, self._told_at = seconds, _now()

    def on_sound(self, seconds: float) -> None:
        """The AI sent this much more speech."""
        now = self._last_sound = _now()
        self._sound_until = max(self._sound_until, now) + seconds
        if self._agent != "speaking" and not self._coming or self._asking:
            self._coming = self._agent != "speaking"
            self._wait()  # it is answering: nobody needs to tell it anything
        if "speaking" in (self._agent, self._user):  # it is being played, or held back until she is quiet
            self._unplayed = 0.0
            return
        self._unplayed_since = self._unplayed_since if self._unplayed else now
        self._unplayed += seconds
        long = min(self._unplayed, now - self._unplayed_since) >= self.waits.unheard
        if long and not self._told_unheard:
            self._told_unheard = True
            self.on_event("problem", "her voice is not being played: the caller hears nothing")

    @property
    def has_been_heard(self) -> bool:
        return self._sound_until > 0

    def _on_agent(self, ev) -> None:
        self._agent, self._coming = ev.new_state, False
        if self.controller.nurse_here:
            if ev.new_state == "speaking":
                self._told_of_the_nurse = True
            elif self._told_of_the_nurse:
                asyncio.get_running_loop().call_later((self.voice.left() if self.voice else 0.0) + 0.3, self._go)
            return
        if ev.new_state == "speaking":
            self._from_tool = self._after_tool
            self._she_spoke = self._after_tool = self._she_cut_in = self._broke_off = self._ignored = False
            self._ai_has = self._her_seconds = self._she_stopped = self._unplayed = 0.0
            self._turns += 1
            self.session.input.set_audio_enabled(True)
        elif ev.old_state == "speaking":
            self._ai_stopped = _now()
        self._wait()

    def _on_user(self, ev) -> None:
        self._user = ev.new_state
        now = _now()
        if ev.new_state == "speaking":
            self.controller.answered, self.controller.holding = True, False
            if self._she_stopped and now - self._she_stopped >= self.waits.ignored:
                self._ignored = True
            self._she_started = now
            self._she_spoke, self._she_said, self._tries, self._quiet_moments = True, "", 0, 0
            self.controller.spoke_after_goodbye = True
        elif ev.old_state == "speaking":
            self._her_seconds += now - self._she_started
            self._she_stopped = now
        self._wait()

    def _on_close(self, _) -> None:
        self._cancel()
        for waiting in (self._danger, self._saving, self._watching):
            if waiting:
                waiting.cancel()

    def _on_words(self, ev) -> None:
        self.controller.hearing = ev.transcript
        self._look_for_danger()

    def _look_for_danger(self) -> None:
        if self._danger is None and not self.controller.nurse_here and self.controller.danger_unsaved():
            self._danger = asyncio.get_running_loop().call_later(self.waits.danger, self._danger_is_waiting)

    def _danger_is_waiting(self) -> None:
        self._danger = None
        if self.controller.danger_unsaved() and not self._saving:
            self._save_while_they_talk()

    def _save_while_they_talk(self) -> None:
        """What she said reaches the rules engine at once. The AI hears the result when that breaks into nobody's sentence."""
        self.on_event("nudge", "danger sign: the code saves what they said, while they go on talking")

        async def save() -> None:
            c = self.controller
            try:
                tell = await c.save_notes()
            finally:
                self._saving = None
            c.goodbye_said = False
            if tell and not c.undecided:  # while it is undecided the AI goes on asking, and is only told if it wanders off
                c.news = tell
            self._watch_for_help()
            self._look_for_danger()
            self._wait()
        self._saving = asyncio.create_task(save())

    def _watch_for_help(self) -> None:
        """She is in danger: who has picked up, who has her case, who has said yes. She hears it as soon as it is true."""
        if self._watching is None and self.controller.wants_news:
            self._watching = asyncio.create_task(self._look_for_help())

    async def _look_for_help(self) -> None:
        c = self.controller
        family = c.family_state
        while c.wants_news:
            await asyncio.sleep(self.waits.look)
            if c.nurse_here:
                break
            nurse = c.help.nurse if c.help else ""
            new = await c.look_at_help()
            if c.family_state != family:
                again, family = family not in ("", "waiting"), c.family_state
                if family != "calling" or again:  # the first ring is in the log already
                    self.on_event("family", f"{c.help.family_name}: {'is being rung again' if family == 'calling' else FAMILY.get(family, family)}")
            if c.help and c.help.nurse != nurse and c.help.nurse in ("joining", "has_case"):
                self.on_event("nurse", f"{c.help.nurse_name or 'A nurse'} of {c.help.nurse_at} " + (
                    "is coming on this call" if c.help.nurse == "joining" else "has taken her case"))
            if new and not c.finished:
                self._wait()
        self._watching = None

    # --- a nurse comes on the call -----------------------------------------------------------------------

    def nurse_is_here(self, who: str) -> None:
        """She can hear them already. The AI finishes its sentence, says who is there, and leaves. The call goes on."""
        if self.controller.nurse_here:
            return
        self.controller.nurse_arrives()
        self._cancel()
        for waiting in (self._danger, self._watching):
            if waiting:
                waiting.cancel()
        self._danger = self._watching = None
        self.on_event("nurse", f"{who} is on the line and takes over from the AI")
        self.session.input.set_audio_enabled(False)  # what the two of them say is not for Google
        self._leaves = asyncio.get_running_loop().call_later(self.waits.nurse_takes_over, self._go)
        self._stop_her()
        self._say("a nurse is on the line: the AI says so, and leaves", NURSE_HERE.format(who=who), at_once=True)

    def nurse_is_gone(self) -> None:
        if self._gone or not self.controller.nurse_here:
            return
        self._leaves.cancel()
        self.controller.nurse_is_gone()
        self.on_event("nurse", "The nurse's line broke off: the AI stays with her")
        self._told_of_the_nurse = False
        self.session.input.set_audio_enabled(True)
        self._watch_for_help()
        self._say("the nurse's line broke off: the AI stays", self.controller.news, at_once=True)

    def _go(self) -> None:
        if not self._gone and self.controller.nurse_here:
            self._gone = True
            self.on_event("ended", "The AI has left the call. The nurse goes on talking to her")
            self.leave()

    def _on_item(self, ev) -> None:
        if getattr(ev.item, "role", "") == "assistant" and ev.item.text_content:
            self._last_said = ev.item.text_content
            # LiveKit also calls it interrupted when only her own next sentence was waiting.
            self._she_cut_in = ev.item.interrupted and not (self.voice and self.voice.last.whole)
            self._broke_off = not ev.item.interrupted and bool(BROKE_OFF.search(self._last_said))
            self._remember_what_was_not_heard()
            if self.controller.wanders_off(self._last_said) and not self.controller.news:
                self.controller.news = self.controller.to_ask()
            holds = HOLD_ON.search(self._last_said) and not asks(self._last_said) and not self._from_tool
            counts, self._stopped = not self._stopped, False  # the sentence that the code has just stopped is an old one
            self._promises = self._promises + 1 if holds and counts else 0
            if self._promises > 1 and not self.controller.finished:  # it once went on like that for two and a half minutes
                return self._promised()
            self._wait()
        elif getattr(ev.item, "role", "") == "user" and ev.item.text_content:
            self._she_said = ev.item.text_content
            self.controller.heard.append(self._she_said)
            self.controller.hearing = ""
            self._look_for_danger()
            self._wait()

    def _remember_what_was_not_heard(self) -> None:
        """Google sends her words much faster than she speaks them, so after an interruption the AI believes that all of it was heard.
        It then begins something new, and what she was saying is left hanging."""
        c, self._left = self.controller, ""
        if not self._she_cut_in or self.voice and not self.voice.last.gave_way or c.news or c.finished or self._stopped:
            return
        whole = next((t for t in (c.saying, c.said_before) if t.split()[:2] == self._last_said.split()[:2]), "").split()
        self._left = " ".join(whole[len(self._last_said.split()):])
        heard = len(self._last_said.split())
        if self._from_tool and c.red and c.to_tell and (heard <= FEW_WORDS or heard < len(self._left.split())):
            c.news = c.to_tell  # "Together," and she was interrupted: why they must go was never said
        elif len(self._left.split()) >= 3:
            c.news = INTERRUPTED.format(left=self._left)

    def _on_tools(self, _) -> None:
        self._after_tool, self._ai_has, self._promises = not self.controller.holding, 0.0, 0
        self._watch_for_help()
        self._wait()

    # --- what to do about the silence -----------------------------------------------------------------

    def _cancel(self) -> None:
        if self._timer:
            self._timer.cancel()
        if self._asking:
            self._asking.cancel()
        self._timer = self._asking = None

    def _in(self, seconds: float, then: Callable[[], object]) -> None:
        self._timer = asyncio.get_running_loop().call_later(max(0.0, seconds), then)

    def _if_nothing_is_coming(self, then: Callable[[], object]) -> None:
        """Asks Google for a sign of life first. Whatever arrives before it (a sound, a tool call) cancels this."""
        if self.sign_of_life is None:
            return then()

        async def ask() -> None:
            for _ in range(2):
                took = await self.sign_of_life()
                if took is None or took < 1:
                    break
                await asyncio.sleep(took)  # so slow that Google itself has only just heard her
            self._asking = None
            then()
        self._asking = asyncio.create_task(ask())

    def _is_coming(self) -> bool:
        """She is saying something, or about to. A sentence that was dropped before it was heard does not count."""
        return self._agent == "speaking" or self._coming and (self.voice is None or self.voice.is_coming)

    def _wait(self) -> None:
        self._cancel()
        if self._saving or self.controller.nurse_here:
            return
        w, closing = self.waits, self.controller.finished or self._giving_up
        if self._is_coming():
            if self._agent == "speaking" or self._user != "speaking":  # else it waits until the caller is quiet
                self._in(max(0.0, self._played_until() - _now()) + w.frozen, self._check_frozen)
            return
        if self._user == "speaking" or not (self._last_said or self._ai_has):
            return
        said_bye = self.controller.goodbye_said or says_goodbye(self._last_said)
        if not self._last_said:
            seconds, then = self._ai_has, self._nothing_came  # not even hello
        elif closing and said_bye:
            seconds, then = (w.last_words if self._she_spoke else w.goodbye), self._end
        elif closing and not self._told_to_say_bye and asks(self._last_said) and not (self._after_tool or self._she_spoke):
            seconds, then = w.quiet, self._no_goodbye
        elif closing and self._told_to_say_bye:
            seconds, then = w.no_goodbye, self._end
        elif closing:
            busy = self._after_tool or self._she_spoke or self._agent == "thinking"
            seconds, then = (w.say_bye if busy else w.goodbye), self._no_goodbye
        elif self.controller.holding:  # she has asked them something, and says nothing before they have answered
            seconds, then = (w.unanswered, self._tell_the_news) if self.controller.news else (w.quiet, self._she_is_quiet)
        elif self._agent == "thinking" and not self._after_tool:
            seconds, then = w.stuck, self._no_reply_after_tool
        elif self._ai_has:
            seconds, then = self._ai_has, self._nothing_came
        elif self._after_tool:
            seconds, then = w.after_tool, self._no_reply_after_tool
        elif self._she_spoke:
            # Not a "hello?" under our own greeting: after that greeting it is her turn, and she gets time to answer.
            only_hello = (self._turns <= 1 and self.controller.triage is None and self._her_seconds < SHORT
                          and self._she_started >= self._ai_stopped)
            seconds = (w.cut_in if self._she_cut_in else w.hello if only_hello or self._ignored else
                       w.last_answer if self._nothing_more() else w.answer)
            then = self._no_answer
        elif self.controller.goodbye_said:
            seconds, then = w.say_bye, self._not_saved
        elif self.controller.news:
            seconds, then = w.unanswered if asks(self._last_said) else w.news, self._tell_the_news
        elif (self.controller.she_waits or self.controller.family_is_coming) and not self._broke_off:
            seconds, then = w.company, self._keep_company
        elif not asks(self._last_said) and not PATIENT.search(self._last_said):
            holds = HOLD_ON.search(self._last_said)
            filler = holds and self._from_tool and not RECORDING.search(self._last_said)
            promised = holds and not filler
            text = TOOL_NOW if promised else TELL + self.controller.to_tell if filler and self.controller.to_tell else \
                STAY_WITH_HER if self.controller.in_danger and self.controller.can_go is None else \
                self.controller.to_ask() if self.controller.undecided else \
                WRAP_UP if self.controller.all_said() else GO_ON
            why = "AI promised to record something and did not" if promised else "AI stopped without a question"
            seconds = w.tool if promised else w.go_on
            then = self._promised if promised else lambda: (
                self._save(why) if self.controller.all_answered() else self._say(why, text))
            if self._broke_off and not holds:
                seconds, then = w.broke_off, lambda: self._replace("AI broke off in the middle of a sentence")
        else:
            seconds, then = w.quiet, self._she_is_quiet
        left = self.voice.left() if self.voice else 0.0  # she may still be finishing a sentence
        self._in(left + seconds, then if then == self._end else lambda: self._if_nothing_is_coming(then))

    def _keep_company(self) -> None:
        """There is nothing to do but wait, and nobody who is in danger waits in silence."""
        c, self._quiet_moments = self.controller, self._quiet_moments + 1
        if self._quiet_moments > SILENT_FOR:
            self._giving_up = self._told_to_say_bye = True
            return self._say("she is in danger and has not said a word for minutes: the call is closed, CareLine goes on ringing",
                             NO_WORD_FOR_MINUTES.format(truth=c.truth()))
        if self._quiet_moments % ASKS_EVERY == 0:
            return self._say("she is in danger and has gone quiet", ARE_YOU_THERE)
        if c.family_is_coming:
            return self._say("her family is on the way: it keeps her company", UNTIL_THEY_COME.format(step=c.next_step()))
        self._say("she waits for help: it looks after her", KEEP_COMPANY.format(truth=c.truth(), step=c.next_step()))

    def _tell_the_news(self) -> None:
        self._say("AI is told the news", self.controller.news)

    def _no_answer(self) -> None:
        if self.controller.goodbye_said and self._she_says_bye():
            return self._not_saved()
        self.drop_reply()  # an empty reply is still open, and nothing else can be said until it is closed
        if self._she_cut_in and self._left and not self._she_said and not self.controller.hearing:
            self.controller.news = ""
            if self.voice:
                self.voice.was_only_a_noise()
            return self._say("it was only a noise: she goes on with what she was saying", ONLY_A_NOISE.format(left=self._left))
        self._say("AI did not answer her", CLOSE if self._nothing_more() else ANSWER)

    def _no_reply_after_tool(self) -> None:
        """The library can keep saying "thinking" after the tool is done. She once waited 28 seconds like that."""
        self.drop_reply()
        self._agent = "listening"
        self._say("reply was missing after a tool",
                  TELL + self.controller.to_tell if self.controller.to_tell else ANSWER)

    def _nothing_more(self) -> bool:
        """She has had her advice and says she has no question. Never after a danger sign, where "no" can mean "I can't
        go". Never guessed from a longer answer: that may hold a new symptom, and hurrying the AI then would make it
        drop the tool call that reports it."""
        c = self.controller
        return (c.call_type == CallType.CHECKIN and c.all_said() and c.triage.level != TriageLevel.RED
                and bool(ANY_QUESTION.search(self._last_said)) and self._she_says_bye())

    def _she_says_bye(self) -> bool:
        return len(self._she_said.split()) <= 6 and bool(NOTHING_MORE.match(self._she_said))

    def _not_saved(self) -> None:
        """It said goodbye without calling finish_call. The code can save a finished check-in itself."""
        c = self.controller
        if c.she_waits:  # she does not go yet
            c.goodbye_said = False
            return self._wait()
        if c.wants_to_go() or c.unsaved():
            return self._save("AI said goodbye but did not save the call")
        if c.call_type == CallType.CHECKIN and c.all_said():
            self.on_event("nudge", "AI said goodbye but did not save the call: the code saved it")
            c.finish_call("")
            return self._end()
        c.goodbye_said = False
        self._say("AI said goodbye but did not save the call", TOOL_NOW)

    def _promised(self) -> None:
        """"Let me write that down", and no tool was called."""
        c, why = self.controller, "AI promised to record something and did not"
        if c.wants_to_go() or c.unsaved():
            return self._save(why)
        if c.call_type == CallType.CHECKIN and c.all_said() and self._she_says_bye():  # nothing is left but the goodbye
            c.finish_call("")
            return self._instead(f"{why}: the code saved the call", self._say_bye())
        if self._promises < 2:
            return self._say(why, TOOL_NOW)
        if self._promises == 2:
            return self._instead(why, TELL + c.to_tell if c.to_tell else GO_ON)
        self._replace("AI only says that it is saving")

    def _save(self, why: str) -> None:
        """The AI had its chance. Now the code saves what she said (notes.py), and the AI is told the result."""
        if self._saving:
            return
        self._cancel()
        self._promises = 0
        self.on_event("nudge", f"{why}: the code saves what she said")

        async def save() -> None:
            c, leaving = self.controller, self.controller.wants_to_go()
            try:
                tell = await (c.let_her_go() if leaving else c.save_notes())
            finally:
                self._saving = None
            if c.finished and c.goodbye_said:
                return self._end()
            c.goodbye_said = False
            self._instead("AI is told the result", self._say_bye() if c.finished else TELL + tell)
        self._saving = asyncio.create_task(save())

    def _instead(self, why: str, instructions: str) -> None:
        self._stop_her()
        self._say(why, instructions, at_once=True)

    def _stop_her(self) -> None:
        """She still finishes the sentence she is in."""
        try:
            self.session.interrupt(force=True)
        except RuntimeError:
            pass  # she has already finished
        self._stopped = self._is_coming()
        self._agent, self._coming = "listening", False

    def on_slip(self, kind: str) -> None:
        """Something she must not say was coming out. It has been taken out (see agent.py), what she said before it is still
        finished, and now it is done right."""
        def again() -> None:
            if self.controller.nurse_here:
                return self._stop_her()
            # The reply is not dropped here: what is still on its way of the old sentence would then be spoken as a new one.
            self._stop_her()
            c = self.controller
            if kind == "news":
                return self._say("AI is told the news", (JUST_SPOKE if self._she_said_something_new() else "") + c.news, at_once=True)
            if kind == "code" and c.goodbye_said and c.all_said():
                return self._not_saved()  # it was only the end of the call: the code saves it
            why, text = SLIPS[kind]
            if kind.endswith("coming"):
                text = text.format(truth=c.truth())
            if kind.endswith("leaving"):
                text = text.format(truth=c.truth(), step=c.next_step())
            if kind.endswith("well"):
                text += RECORD_NOW if self._turns >= len(c.not_asked_yet()) else ASK_ON
            if kind == "code" and c.unsaved():
                return self._save(why)
            self._say(why, text, at_once=True)
        asyncio.get_running_loop().call_soon(again)

    def _she_said_something_new(self) -> bool:
        return self._she_stopped > self._ai_stopped and "They spoke while" not in self.controller.news

    def on_error(self, ev) -> None:
        """Google refused or dropped the connection for good. LiveKit would now end the call; a fresh AI goes on instead."""
        if self.controller.nurse_here:
            ev.error.recoverable = True  # nobody needs the AI any more, and the call must not end with it
            return self._go()
        if ev.error.recoverable or self.replace_ai is None or self._replacements >= 3:
            return
        if "quota" in str(getattr(ev.error, "error", "")).lower():
            self._refused += 1
            if self._refused > 1:  # it once coughed three times into the silence before the line went dead
                self.on_event("problem", "Google's limit for this API key is used up. The free one starts again at midnight in California")
                return self._end()
        ev.error.recoverable = True
        self._agent = "listening"
        self._cancel()
        # At once, then after 1 and 3 seconds: a short network fault must not use up every try in a moment.
        asyncio.get_running_loop().call_later(self.waits.reconnect[self._replacements], self._replace)

    def _no_goodbye(self) -> None:
        self._told_to_say_bye = True
        self.drop_reply()
        self._say("AI saved the call but did not say goodbye", self._say_bye())

    def _played_until(self) -> float:
        return self.voice.playing_until if self.voice else self._sound_until

    def _check_frozen(self) -> None:
        if not self._is_coming():
            return self._wait()  # that sentence was dropped before she began it
        since = max(self._last_sound, self._played_until(), self._she_stopped)
        if since + self.waits.frozen > _now() + 0.01:
            return self._wait()  # more sound came in, or she is still being heard
        self._if_nothing_is_coming(lambda: self._replace("AI froze in the middle of a sentence"))

    def _nothing_came(self) -> None:
        """It was told to speak. A fresh AI on a slow line may still be connecting, and starting over would only take longer."""
        if self.connected():
            return self._replace()
        if _now() - self._told_at > self.waits.connect:
            return self._replace("AI could not connect")

        def look_again() -> None:
            if self.connected():
                self._in(self.waits.dead, lambda: self._if_nothing_is_coming(self._replace))
            else:
                self._nothing_came()
        self._in(0.25, look_again)

    def on_stuck_voice(self) -> None:
        if self.voice:
            self.voice.silence()
        asyncio.get_running_loop().call_soon(self._replace, "AI's voice got stuck")

    def _replace(self, why: str = "AI stopped working") -> None:
        if self.replace_ai is None or self.controller.nurse_here:
            return
        if self._replacements >= 3:
            self.on_event("nudge", f"{why}, for the fourth time")
            return self._end()  # the nurse is told that this call was not finished
        if self.controller.finished and self.controller.goodbye_said:
            return self._end()  # it broke in the last words of its goodbye
        self._replacements += 1
        self.session.input.set_audio_enabled(True)
        self.on_event("nudge", f"{why}: a fresh one takes over the call")
        first_words = self._first_words()
        self.drop_reply()  # or the library waits for the dead one to finish its sentence
        try:
            self.session.interrupt(force=True)
        except RuntimeError:
            pass  # it never started speaking
        self.replace_ai(first_words)
        self._give_it(self.waits.fresh)
        self._agent = "listening"
        self._after_tool = self._she_spoke = self._coming = False
        self._told_to_say_bye = self._told_to_say_bye or self.controller.finished
        self._wait()

    def _first_words(self) -> str:
        """Advice that broke off, above all "go to the hospital now", must be said again by the one who takes over."""
        c = self.controller
        untold = c.to_tell and (self._after_tool or self._from_tool and not self._she_spoke)
        return self._in_her_language(self._say_bye() if c.finished else TELL + c.to_tell if untold else CARRY_ON)

    def _say_bye(self) -> str:
        advice = self.controller.last_advice
        return SAY_BYE + (f" First, in one short sentence: {advice}." if advice else "")

    def _she_is_quiet(self) -> None:
        self._tries += 1
        if self._tries > (8 if self.controller.in_danger else self.max_tries):
            self._giving_up = self._told_to_say_bye = True
            self._say("no answer from her: closing the call", CALL_BACK)
        else:
            self._say("she went quiet", STILL_THERE if self._tries % 2 else ASK_AGAIN)

    def _say(self, why: str, instructions: str, at_once: bool = False) -> None:
        """`at_once`: also while the AI is talking. LiveKit would keep it until she is silent, and forget it when the AI begins
        another sentence before that: nothing could stop the loop of 23 December."""
        c = self.controller
        if c.news and not (c.finished or self._giving_up):  # whatever it was going to be told: this matters more
            instructions = instructions if c.news in instructions else c.news
            c.to_tell, c.news = c.news, ""
        self.on_event("nudge", why)
        c.holding = False
        self._she_spoke = self._after_tool = self._coming = False
        tool_wanted = "record_symptoms" in instructions or "function call" in instructions
        self._give_it(self.waits.tool if tool_wanted else self.waits.dead)
        instructions = self._in_her_language(instructions)
        try:
            if not (at_once and self.tell_now(instructions)):
                self.session.generate_reply(instructions=instructions)
        except RuntimeError:
            log.info("call already closing")
            return
        self._wait()

    def _in_her_language(self, instructions: str) -> str:
        return instructions + (" Speak plain English, not one Pidgin word." if speaks_english(self.controller.heard) else
                               " Use the language they last spoke or asked for.")

    def _end(self) -> None:
        if self.controller.nurse_here:
            return self._go()  # never the whole call
        left = min(6.0, self.voice.left()) if self.voice else 0.0
        if left and not self._hanging_up:  # never in the middle of her goodbye
            self._hanging_up = True
            self._cancel()
            return self._in(left + 0.5, self._end)
        self.on_event("ended", "CareLine hung up")
        self.hang_up()


def _now() -> float:
    return asyncio.get_running_loop().time()
