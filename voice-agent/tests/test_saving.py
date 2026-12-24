"""What she is told must always be saved, whatever she is saying in that moment. All the way from Google's message to the rules
engine, with the real LiveKit code, and a stand-in for Google that behaves as in the call of 23 December, 20:01."""

import asyncio
import base64
import json
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
import websockets
from google.genai import _api_client, live
from livekit import rtc
from livekit.agents import AgentSession
from livekit.agents.voice import io

from careline_voice.agent import CareLineAgent
from careline_voice.backend import LocalBackend
from careline_voice.call_flow import CallFlow
from careline_voice.call_log import CallLog
from careline_voice.controller import CallController
from careline_voice.prompts import checkin_instructions
from careline_voice.schema import CallType, Problem, SymptomReport, reports
from careline_voice.steady_voice import SteadyVoice

DATA = Path(__file__).resolve().parents[1] / "data" / "demo_patients.json"
RATE = 24000
ALL_FINE = ["severe_headache", "blurred_vision", "swelling_face_hands", "vaginal_bleeding", "fever", "severe_abdominal_pain",
            "no_fetal_movement", "missed_medicine"]
BLURRY = {"name": "record_symptoms", "args": {
    "problems": [{"code": "blurred_vision", "words": "kind of blurry, since a week"}, {"code": "fever", "words": "a little bit"}],
    "fine": [c for c in ALL_FINE if c not in ("blurred_vision", "fever")]}}


def voice(text: str) -> bytes:
    """As long as she needs for it: 0.3 s for a word, and a short silence after each sentence."""
    out = []
    for word in text.split():
        out += [np.full(int(0.27 * RATE), 5000, np.int16), np.zeros(int((0.3 if word[-1] in ".?!," else 0.03) * RATE), np.int16)]
    return np.concatenate(out).tobytes()


class Google:
    """`script`: what she says, one turn after the other, each with the tool she then calls. The first turn follows our "say
    hello", the next one the tool's answer. An answer that takes longer than `patience` seconds is lost for her: she says so and
    makes the same call again."""

    def __init__(self, *script, patience=1.5, together=False):
        self.script, self.patience, self.together = list(script), patience, together
        self.calls, self.answers, self.told, self.waited = [], {}, [], []
        self._answered = asyncio.Event()

    async def __call__(self, ws):
        self.ws = ws
        await ws.recv()
        await self.send(setupComplete={})
        talk = None
        try:
            async for m in ws:
                d = json.loads(m)
                if text := (d.get("realtime_input") or d.get("realtimeInput") or {}).get("text"):
                    self.told.append(text)
                    talk = talk or asyncio.create_task(self.talk())
                answer = d.get("tool_response") or d.get("toolResponse") or {}
                for r in answer.get("function_responses") or answer.get("functionResponses") or []:
                    self.answers[r["id"]] = r["response"]
                    self._answered.set()
        except websockets.ConnectionClosed:
            pass
        if talk:
            talk.cancel()

    async def send(self, **what):
        await self.ws.send(json.dumps(what).encode())

    async def say(self, text, tool=None):
        words, sound = text.split(), voice(text)
        step = len(sound) // len(words) // 2 * 2
        for i, word in enumerate(words):  # faster than she speaks, as on the server
            await self.send(serverContent={"outputTranscription": {"text": word + " "}})
            await self.send(serverContent={"modelTurn": {"parts": [{"inlineData": {
                "mimeType": "audio/pcm;rate=24000", "data": base64.b64encode(
                    sound[i * step:(i + 1) * step if i + 1 < len(words) else None]).decode()}}]}})
            await asyncio.sleep(0.03)
        if tool and self.together:
            await self.call(tool)
        await self.send(serverContent={"generationComplete": True})
        await self.send(serverContent={"turnComplete": True})
        if tool and not self.together:
            await self.call(tool)

    async def call(self, tool):
        self._answered.clear()
        self.calls.append(f"c{len(self.calls) + 1}")
        await self.send(toolCall={"functionCalls": [{"id": self.calls[-1], **tool}]})

    async def talk(self):
        for text, tool in self.script:
            await self.say(text, tool)
            while tool:
                asked = time.monotonic()
                try:
                    await asyncio.wait_for(self._answered.wait(), self.patience)
                    self.waited.append(time.monotonic() - asked)
                    break
                except TimeoutError:
                    if len(self.calls) >= 5:
                        return
                    await self.say("That did not quite go through, let me try that again for you.", tool)


class Player(io.AudioOutput):
    """Plays in real time, as LiveKit's own does."""

    def __init__(self):
        super().__init__(label="player", sample_rate=RATE, capabilities=io.AudioOutputCapabilities(pause=True))
        self._began, self._until, self._ends = None, 0.0, None

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        await super().capture_frame(frame)
        now = asyncio.get_running_loop().time()
        if self._began is None:
            self._began = self._until = now
            self.on_playback_started(created_at=time.time())
        self._until = max(self._until, now) + frame.duration

    def flush(self) -> None:
        super().flush()
        if self._began is not None:
            left, position = self._until - asyncio.get_running_loop().time(), self._until - self._began
            self._ends = asyncio.get_running_loop().call_later(max(0.0, left), self._finished, position, False)

    def clear_buffer(self) -> None:
        if self._began is not None:
            if self._ends:
                self._ends.cancel()
            self._finished(asyncio.get_running_loop().time() - self._began, True)

    def _finished(self, position: float, interrupted: bool) -> None:
        self._began = self._ends = None
        self.on_playback_finished(playback_position=position, interrupted=interrupted)


class SlowLine(LocalBackend):
    """The private line to a laptop: an answer normally takes 0.7 seconds."""

    takes = 0.7

    async def submit_symptoms(self, *a):
        await asyncio.sleep(self.takes)
        return await super().submit_symptoms(*a)


@pytest.fixture
async def call(tmp_path, monkeypatch):
    """A call in which only Google, the telephone and the time she needs to think are not real."""
    monkeypatch.setenv("GOOGLE_API_KEY", "test")
    from careline_voice import worker

    running = []

    async def start(google: Google, backend=SlowLine):
        server = await websockets.serve(google, "127.0.0.1", 0, max_size=None)
        port = server.sockets[0].getsockname()[1]
        connect = live.ws_connect
        monkeypatch.setattr(live, "ws_connect", lambda uri, **k: connect(uri, **{n: v for n, v in k.items() if n != "ssl"}))
        monkeypatch.setattr(_api_client.BaseApiClient, "_websocket_base_url", lambda self, o=None: f"ws://127.0.0.1:{port}")
        b = backend(DATA, tmp_path)
        controller = CallController(b, CallType.CHECKIN, b.patients["p_amaka"])
        session = AgentSession(llm=worker._realtime_model(), vad=None, user_away_timeout=None)
        log, ended = CallLog(controller), []
        log.attach(session)
        flow = CallFlow(session, controller, lambda: ended.append(1), on_event=log.add,
                        drop_reply=lambda: session.current_agent.drop_reply(), tell_now=lambda t: session.current_agent.tell_now(t))
        session.output.audio = Player()
        await session.start(CareLineAgent(controller, checkin_instructions(controller.patient), greet_on_enter=False,
                                          on_sound=flow.on_sound, on_event=log.add, on_slip=flow.on_slip))
        flow.voice = log.voice = SteadyVoice.put_on(session)
        session.current_agent.greet()
        flow.told_to_greet()
        running.append((session, server))
        return NS(controller=controller, session=session, log=log, flow=flow, ended=ended)

    yield start
    for session, server in running:
        await session.aclose()
        server.close()


async def until(true, seconds: float) -> bool:
    for _ in range(int(seconds / 0.05)):
        if true():
            return True
        await asyncio.sleep(0.05)
    return bool(true())


@pytest.mark.parametrize("together", [False, True])
async def test_what_she_was_told_is_saved_while_she_is_still_speaking(call, together):
    google = Google(("Yay! Look at you, well done! Let me write that down.", BLURRY),
                    ("Okay, a nurse will call you back today. Do you have any question for her?", None), together=together)
    c = await call(google)
    assert await until(lambda: c.controller.triage, 8), "her answers were never saved"
    assert c.controller.symptoms["blurred_vision"].present


TALK = [("said", "Do you have any headache these days?"), ("heard", "No, not really."),
        ("said", "Are your eyes clear, or do you see any spots?"), ("heard", "It's kind of blurry, since a week."),
        ("said", "Any swelling in your face, hands or legs?"), ("heard", "Just one of my toes, it is itchy."),
        ("said", "Have you seen any blood?"), ("heard", "No, I didn't see any."),
        ("said", "Any fever?"), ("heard", "Yeah, a little bit."),
        ("said", "Any strong pain in your belly?"), ("heard", "No."),
        ("said", "Is the baby moving as well as usual?"), ("heard", "Yes, it's moving as well as usual."),
        ("said", "Are you taking your clinic tablets?"), ("heard", "Yes, I've been taking them every day.")]


class OnlyTalks(Google):
    """It never calls a tool. When it is told something in the middle of a sentence, a few more words of that still come."""

    def __init__(self, *says, answer):
        super().__init__()
        self.says, self.answer, self.now = says, answer, None

    async def __call__(self, ws):
        self.ws = ws
        await ws.recv()
        await self.send(setupComplete={})
        try:
            async for m in ws:
                d = json.loads(m)
                if text := (d.get("realtime_input") or d.get("realtimeInput") or {}).get("text"):
                    self.told.append(text)
                    self.now = asyncio.create_task(self.reply(self.now))
        except websockets.ConnectionClosed:
            pass
        if self.now:
            self.now.cancel()

    async def reply(self, old):
        if old is None:
            for text in self.says:
                await self.say(text)
                await asyncio.sleep(len(text.split()) * 0.35)
            return
        if not old.done():
            await asyncio.sleep(0.1)
            old.cancel()
            await self.send(serverContent={"interrupted": True})
            await self.send(serverContent={"turnComplete": True})
        await asyncio.sleep(0.3)
        await self.say(self.answer)


async def test_when_the_ai_only_says_that_it_saves_the_code_saves(call):
    """23 December, 20:01: two and a half minutes of "let me try that again", and not one answer reached the nurse."""
    google = OnlyTalks("Yay! Look at you, well done! Let me write that down.", "That didn't quite go through, let me try that again.",
                       *["I'm right here with you, let me sort that out."] * 20, answer="Okay, a nurse will call you back today. Any question for her?")
    c = await call(google)
    for n, (kind, text) in enumerate(TALK):
        c.log.add(kind, text, at=c.log.start - 60 + n)
    assert await until(lambda: c.controller.triage, 15), "her answers were never saved"
    s = c.controller.symptoms
    assert s["blurred_vision"].present and s["fever"].present and not s["swelling_legs_feet"].present and not s["vaginal_bleeding"].present
    assert any(code.startswith("other") and "toe" in r.patient_words for code, r in s.items()), "one toe is not a swollen leg, and the nurse still hears of it"
    assert c.controller.triage.level.value == "amber" and not c.controller.not_asked_yet()
    assert await until(lambda: any("Any question" in e["text"] for e in c.log.entries if e["kind"] == "said"), 12)
    assert "nurse will call them back" in google.told[-1]
    assert sum("sort that out" in e["text"] for e in c.log.entries) <= 1
    assert any("Recorded: " in line["text"] for line in c.log.transcript())


async def test_a_danger_sign_does_not_wait_for_the_ai(call):
    c = await call(OnlyTalks("Is your head paining you?", answer="Please go to the clinic now. Can you leave now?"))
    c.flow.waits = replace(c.flow.waits, danger=0.3)
    c.log.add("said", "Have you seen any blood?")
    c.log.add("heard", "Yes, since this morning.")
    c.flow._look_for_danger()
    assert await until(lambda: c.controller.triage, 5) and c.controller.triage.level.value == "red"


async def test_the_rest_of_a_stopped_sentence_is_never_said(call):
    """"...here with you, just one moment more", all alone: the end of a sentence that was stopped for its Pidgin."""
    google = OnlyTalks("Oh good, good. Now tell me about it. Your body dey hot at all since we last talked, my dear sister Amaka?",
                       answer="Do you have any fever these days?")
    c = await call(google)
    c.controller.heard = ["Yes, this is Amaka.", "It's fine, I am doing well."]
    assert await until(lambda: any("fever" in e["text"] for e in c.log.entries if e["kind"] == "said"), 12)
    said = [e["text"] for e in c.log.entries if e["kind"] == "said"]
    assert len(said) <= 2 and not any("sister" in t or "talked" in t for t in said), said


async def test_she_hangs_up_in_the_middle(tmp_path):
    b = LocalBackend(DATA, tmp_path)
    c = CallController(b, CallType.CHECKIN, b.patients["p_amaka"])
    log = CallLog(c)
    for kind, text in TALK[:4]:
        log.add(kind, text)
    await c.save_notes()
    report = await c.finish(log.transcript())
    assert report.outcome == "completed" and report.call_back_minutes == 0 and "blurry" in report.summary


async def test_she_has_to_go_and_the_ai_does_not_save_it(tmp_path):
    b = LocalBackend(DATA, tmp_path)
    c = CallController(b, CallType.CHECKIN, b.patients["p_amaka"])
    log = CallLog(c)
    for kind, text in [*TALK[:2], ("heard", "Sorry, let me end the call. Call me back in 5 minutes.")]:
        log.add(kind, text)
    assert c.wants_to_go()
    await c.let_her_go()
    assert c.finished and c.call_back_minutes == 5 and not c.symptoms["severe_headache"].present


class SlowInternet(Google):
    """The sound comes slower than she speaks, and the tool call in the middle of the sentence, as in the call of 24 December."""

    async def say(self, text, tool=None):
        words, sound = text.split(), voice(text)
        step = len(sound) // len(words) // 2 * 2
        for i, word in enumerate(words):
            await self.send(serverContent={"outputTranscription": {"text": word + " "}})
            await self.send(serverContent={"modelTurn": {"parts": [{"inlineData": {
                "mimeType": "audio/pcm;rate=24000", "data": base64.b64encode(
                    sound[i * step:(i + 1) * step if i + 1 < len(words) else None]).decode()}}]}})
            if tool and word == "put":
                await self.call(tool)
                await asyncio.sleep(0.9)
            await asyncio.sleep(0.36)
        await self.send(serverContent={"generationComplete": True})
        await self.send(serverContent={"turnComplete": True})


async def test_the_sentence_that_announces_a_save_is_not_cut_in_two(call):
    c = await call(SlowInternet(("Ehen, I love that! Let me put that down for you.", BLURRY),
                                ("Okay, a nurse will call you back today. Do you have any question for her?", None), patience=9))
    assert await until(lambda: any("any question" in e["text"] for e in c.log.entries if e["kind"] == "said"), 25)
    said = [e["text"] for e in c.log.entries if e["kind"] == "said"]
    assert said[0].strip() == "Ehen, I love that! Let me put that down for you.", said


async def test_she_is_not_asked_again_what_the_ai_left_out(tmp_path):
    """Call of 24 December: "one of my toes is swollen" was only "other", and she was asked about swelling twice more."""
    b = LocalBackend(DATA, tmp_path)
    c = CallController(b, CallType.CHECKIN, b.patients["p_amaka"])
    log = CallLog(c)
    for kind, text in TALK:
        log.add(kind, text)
    fine = ["severe_headache", "vaginal_bleeding", "severe_abdominal_pain", "reduced_fetal_movement", "missed_medicine"]
    out = await c.record_symptoms(reports([Problem(code="blurred_vision", words="blurry"), Problem(code="other", words="swollen toe"),
                                           Problem(code="fever", words="a little")], fine))
    assert "not_asked_yet" not in out and out["level"] == "amber"
    assert out["also_noted"] == ["swelling_legs_feet: yes", "swelling_face_hands: no"]


async def test_what_she_did_not_answer_clearly_is_still_asked(tmp_path):
    b = LocalBackend(DATA, tmp_path)
    c = CallController(b, CallType.CHECKIN, b.patients["p_amaka"])
    log = CallLog(c)
    for kind, text in [*TALK[:2], ("said", "Any swelling in your face, hands or legs?"), ("heard", "Yes.")]:
        log.add(kind, text)
    out = await c.record_symptoms(reports([], ["severe_headache"]))
    assert any("swelling" in q for q in out["not_asked_yet"]) and "swelling_face_hands" not in c.symptoms


BELLY = ("said", "And tell me, are you having any strong belly pain?")


@pytest.mark.parametrize("answer, words, level", [
    ("Not very strong, but sometimes I feel a small pain.", "sometimes feel a small pain", "amber"),  # call of 24 December
    ("Yes, it is paining me very badly.", "paining badly", "red"),
    ("Yes, it is paining me very badly.", "small pain", "red"),  # the AI made it smaller than it is
    ("Not very strong, but sometimes I feel a small pain.", "very strong pain", "red"),  # they do not agree: better safe
    ("Yes.", "a little pain", "red"),
])
async def test_a_small_pain_is_no_emergency(tmp_path, answer, words, level):
    b = LocalBackend(DATA, tmp_path)
    c = CallController(b, CallType.CHECKIN, b.patients["p_amaka"])
    log = CallLog(c)
    for kind, text in [*TALK, BELLY, ("heard", answer)] if level == "amber" else [*TALK[:10], BELLY, ("heard", answer)]:
        log.add(kind, text)
    out = await c.record_symptoms(reports([Problem(code="severe_abdominal_pain", words=words)], ["severe_headache", "fever"]))
    if level == "red":  # it can be one: first she is asked if it is still there
        assert out["level"] == "undecided" and "right now" in out["say_to_patient"] and not b.alerts
        log.add("said", "Is it there right now, as we talk?")
        log.add("heard", "Yes, it is still there.")
        out = await c.record_symptoms([])
        if "very strong" in words:  # the AI and the code understood her differently: she is asked that as well
            assert out["level"] == "undecided" and "how strong" in out["say_to_patient"]
            out = await c.record_symptoms([SymptomReport(code="severe_abdominal_pain", present=True, confidence=0.9, strong=True)])
    assert out["level"] == level
    assert c.symptoms["severe_abdominal_pain"].present == (level == "red")
    if level == "amber":
        assert c.symptoms[f"other:{words}"].present  # the nurse still hears of it


class SheGoesOn(OnlyTalks):
    """One question after the other, and she waits a moment for each answer. What the code tells her, she says as `answer`."""

    async def reply(self, old):
        if old is None:
            for text in self.says:
                await self.say(text)
                await asyncio.sleep(len(text.split()) * 0.35 + 0.8)
            return
        await super().reply(old)


async def test_a_danger_sign_cuts_nobodys_sentence_on_the_whole_line(call):
    """24 December, 13:46: "Sorry about that. And your face, hands or legs, do you..." - "Our nurses at Abakpa will take care of you.\""""
    question = "Sorry about that, my dear. And your face, your hands or your legs, do you see any swelling there today?"
    google = SheGoesOn(question, "Okay, and are you taking the clinic tablets every day?", answer="Please go to Abakpa now. Can you get there now?")
    c = await call(google)
    c.flow.waits = replace(c.flow.waits, danger=0.2)
    assert await until(lambda: c.session.agent_state == "speaking", 5)
    c.log.add("said", "Have you fainted?", at=c.log.start - 2)
    c.log.add("heard", "Yes, I fainted this morning.", at=c.log.start - 1)
    c.flow._look_for_danger()
    assert await until(lambda: c.controller.red, 3)
    assert await until(lambda: any("Abakpa" in e["text"] for e in c.log.entries if e["kind"] == "said"), 20)
    said = [e["text"].strip() for e in c.log.entries if e["kind"] == "said"]
    assert said[1:] == [question, "Please go to Abakpa now. Can you get there now?"], said  # to its end, and the tablets not at all
    assert "NOW" in google.told[-1] and c.controller.news == ""
