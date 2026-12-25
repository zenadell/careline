"""How the AI must behave on the phone: no dead air, no skipped question, no scripted talk, one goodbye.
Each test comes from something that went wrong on a real test call."""

import asyncio
import json
import re
import wave
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from livekit import rtc
from livekit.agents import Agent

from careline_voice import call_flow
from careline_voice.agent import DISCLAIMER, CareLineAgent, says_all_well
from careline_voice.backend import LocalBackend
from careline_voice.call_flow import CallFlow, Waits, asks, says_goodbye, until_she_can_hear
from careline_voice.call_log import CallLog
from careline_voice.controller import CallController, speaks_english
from careline_voice.prompts import (
    CHEERFUL_EXAMPLES,
    ENGLISH_SECOND_TURN,
    GOODBYES,
    NO_JOKES,
    checkin_instructions,
    checkin_questions,
    emergency_instructions,
    family_alert_instructions,
)
from careline_voice.schema import CallType, Language, Problem, SymptomReport
from careline_voice.sounds import ClinicSound, SmallSounds
from careline_voice.voice_check import RATE, VoiceCheck

DATA = Path(__file__).resolve().parents[1] / "data" / "demo_patients.json"
FAST = Waits(go_on=0.03, tool=0.06, answer=0.06, cut_in=0.03, after_tool=0.12, quiet=0.09, goodbye=0.02, last_words=0.06,
             no_goodbye=0.05, frozen=0.03, broke_off=0.01, dead=0.1, fresh=0.1, last_answer=0.03, say_bye=0.05,
             hello=0.02, ignored=0.03, unheard=0.02, danger=0.02, news=0.02, unanswered=0.05, look=0.02, company=0.06,
             reconnect=(0.0, 0.0, 0.0))


def S(code, present=True, conf=0.9, words=""):
    return SymptomReport(code=code, present=present, confidence=conf, patient_words=words)


@pytest.fixture
def backend(tmp_path):
    return LocalBackend(DATA, tmp_path)


@pytest.fixture
def checkin(backend):
    return CallController(backend, CallType.CHECKIN, backend.patients["p_amaka"])


# --- nothing is skipped -------------------------------------------------------------------------------


async def test_advice_waits_until_every_question_is_asked(checkin):
    """She reported a nosebleed, and the call jumped to advice without asking about the baby."""
    out = await checkin.record_symptoms([S("severe_headache", False), S("vaginal_bleeding", False),
                                         S("other", words="nose bleeding")])
    assert out["level"] == "amber" and "baby moving as usual" in out["not_asked_yet"]
    assert "nurse" not in out["say_to_patient"] and "strong belly pain" in out["say_to_patient"]
    out = await checkin.record_symptoms([S(q.codes[0], False) for q in checkin_questions(checkin.patient)])
    assert "not_asked_yet" not in out and "nurse will call" in out["say_to_patient"]


async def test_danger_sign_never_waits_for_the_other_questions(checkin):
    out = await checkin.record_symptoms([S("vaginal_bleeding")])
    assert out["level"] == "red" and "NOW" in out["say_to_patient"] and "not_asked_yet" not in out


async def test_unanswered_questions_never_end_as_all_well(checkin):
    for _ in range(4):  # she will not answer: the AI is not sent back for ever
        out = await checkin.record_symptoms([S("severe_headache", False)])
    assert out["level"] == "green" and "nurse will call" in out["say_to_patient"]


@pytest.mark.parametrize("sign", ["baby_not_feeding", "baby_fever"])
async def test_newborn_danger_signs_mean_take_the_baby_now(backend, sign):
    """"The baby is not sucking well since last night" only got a call back later that day."""
    c = CallController(backend, CallType.CHECKIN, backend.patients["p_hauwa"])
    out = await c.record_symptoms([S(sign)])
    assert out["level"] == "red" and "the baby must be seen at" in out["say_to_patient"]


def test_baby_movement_is_only_asked_when_it_can_be_felt(backend):
    asks = lambda p: any("no_fetal_movement" in q.codes for q in checkin_questions(backend.patients[p]))
    assert asks("p_amaka") and not asks("p_funke")  # 29 and 14 weeks


async def test_call_cannot_be_closed_with_questions_skipped(checkin):
    assert "Not yet" in checkin.finish_call("done") and not checkin.finished
    await checkin.record_symptoms([S(q.codes[0], False) for q in checkin_questions(checkin.patient)])
    assert "goodbye" in checkin.finish_call("done") and checkin.finished


async def test_caller_who_must_go_is_let_go_and_her_answers_are_kept(checkin):
    """It took three tool calls: "still updating", "let me sort out that schedule", "just waiting on this final confirmation"."""
    checkin.saying, checkin.goodbye_said = "If it gets worse, go to the clinic. I'll call you in five minutes. Bye bye!", True
    out = await CareLineAgent(checkin, "x").finish_call(
        None, "Dizzy now and then. She had to go.", "caller_must_go", [Problem(code="other", words="dizzy now and then")],
        ["severe_headache"], 5)
    assert checkin.finished and out["level"] == "amber" and "say nothing more" in out["say_to_patient"]
    report = await checkin.finish([])
    assert (report.outcome, report.call_back_minutes, len(report.symptoms)) == ("completed", 5, 2)


@pytest.mark.parametrize("said, minutes, booked", [
    (S("fever", False), None, 0),  # no time named: the check is not done, so she is called again anyway
    (S("fever", False), 30, 30), (S("fever", False), 10 ** 6, 7 * 24 * 60),
    (S("fever", False), -1, None),  # she wants no other call
    (None, 5, 5),  # she had not told her anything yet
])
async def test_her_call_back_is_really_booked(checkin, said, minutes, booked):
    """"Call me back in 5 minutes." "I will make sure we follow up." And nobody ever did."""
    out = await checkin.record_and_finish([said] if said else [], "", "caller_must_go", minutes)
    assert checkin.finished and "goodbye" in str(out)
    report = await checkin.finish([])
    assert report.call_back_minutes == booked and report.outcome == ("completed" if said else "call_back")
    assert said or "CareLine calls her again" in report.summary
    checkin.finish_call("", "caller_must_go", 10)  # "no, wait, ten minutes!"
    assert checkin.build_report().call_back_minutes == 10
    checkin.finish_call("", "caller_must_go")
    assert checkin.build_report().call_back_minutes == 10


async def test_no_call_is_booked_that_nobody_asked_for(checkin):
    await checkin.record_symptoms([S(q.codes[0], False) for q in checkin_questions(checkin.patient)])
    checkin.finish_call("done", "all_done", 0)
    assert checkin.finished and checkin.build_report().call_back_minutes is None


async def test_she_does_not_leave_without_the_advice_that_matters(checkin):
    checkin.goodbye_said = True
    red = await checkin.record_and_finish([S("vaginal_bleeding")], "", "caller_must_go", 5)
    assert not checkin.finished and not checkin.goodbye_said and "NOW" in red["say_to_patient"]
    assert "Not yet" in await checkin.record_and_finish([], "", "caller_must_go", 5)  # nobody knows how she gets there
    await checkin.get_help(True)
    assert "Saved" in await checkin.record_and_finish([S("vaginal_bleeding")], "", "caller_must_go", 5)
    assert checkin.finished and checkin.build_report().call_back_minutes is None  # to the hospital, not to the phone


async def test_she_is_told_where_to_go_before_the_goodbye(checkin):
    checkin.saying, checkin.goodbye_said = "Okay, I'll call you in five minutes. Bye bye!", True
    out = await checkin.record_and_finish([S("other", words="dizzy")], "", "caller_must_go", 5)
    assert checkin.finished and not checkin.goodbye_said and "if anything gets worse" in out["say_to_patient"]
    s = FakeSession()
    CallFlow(s, checkin, lambda: None, waits=FAST)._no_goodbye()
    assert "if anything gets worse" in s.told[-1]
    checkin.saying = "If it gets worse, go to the clinic. Bye bye!"
    assert "worse" not in checkin.finish_call("", "caller_must_go")


async def test_on_the_call_back_she_is_not_asked_everything_again(backend):
    told = [S("severe_headache", False), S("other", words="dizzy now and then")]
    c = CallController(backend, CallType.CHECKIN, backend.patients["p_amaka"], told_earlier=told)
    script = checkin_instructions(c.patient, told=told)
    assert "CareLine again" in script and "calling back as she asked" in script and '"dizzy now and then": yes' in script
    assert "(severe_headache)" not in script and "(blurred_vision)" in script and len(c.not_asked_yet()) == 7
    out = await c.record_symptoms([S(q.codes[0], False) for q in checkin_questions(c.patient)[1:]])
    assert out["level"] == "amber" and not c.not_asked_yet()  # the rules engine sees both calls together

    everything = [S(q.codes[0], False) for q in checkin_questions(c.patient)]
    c = CallController(backend, CallType.CHECKIN, backend.patients["p_amaka"], told_earlier=everything)
    assert "Only if anything has changed" in checkin_instructions(c.patient, told=everything)
    assert (await c.record_and_finish([], "Nothing new."))["level"] == "green" and not c.finished  # she must hear it first
    assert "Saved" in await c.record_and_finish([], "Nothing new.") and (await c.finish([])).outcome == "completed"
    assert "CareLine again" not in checkin_instructions(c.patient) and "CareLine again" in checkin_instructions(c.patient, told=[])


@pytest.mark.parametrize("reason", ["caller_must_go", "not_the_patient"])
async def test_her_old_answers_are_no_news(backend, reason):
    """24 December, 18:42: a call back. She only said "all right, bye bye", and her danger signs from before went out as a new alert."""
    told = [SymptomReport(code="severe_headache", present=True, confidence=0.9), SymptomReport(code="blurred_vision", present=True, confidence=0.9)]
    c = CallController(backend, CallType.CHECKIN, backend.patients["p_amaka"], told_earlier=told)
    out = await c.record_and_finish(told, "She had to go.", reason, 0)
    assert "Saved" in out and c.finished and c.triage is None


async def test_wrong_person_ends_the_call_and_she_is_tried_again(checkin):
    checkin.finish_call("A neighbour answered.", "not_the_patient")
    report = await checkin.finish([])
    assert checkin.finished and report.outcome == "no_answer" and "neighbour" in report.summary


async def test_short_tool_call_reaches_the_rules_engine_whole(checkin):
    agent = CareLineAgent(checkin, "x")
    out = await agent.record_symptoms(None, [Problem(code="swelling_legs_feet", words="both legs"),
                                             Problem(code="vaginal_bleeding", sure=False)],
                                      ["severe_headache", "vaginal_bleeding", "other"])
    got = {s.code: (s.present, s.confidence) for s in checkin.symptoms.values()}
    assert got == {"swelling_legs_feet": (True, 0.9), "vaginal_bleeding": (True, 0.4), "severe_headache": (False, 0.9)}
    assert out["level"] == "amber" and out["clarify"] == ["vaginal_bleeding"]


async def test_baby_moving_less_is_checked_the_same_day(checkin):
    """The rules only promised a call back, while the AI told her on its own to go right now."""
    fine = [S(q.codes[0], False) for q in checkin_questions(checkin.patient)]
    out = await checkin.record_symptoms(fine + [S("reduced_fetal_movement")])
    assert out["level"] == "amber" and "checked today, not tomorrow" in out["say_to_patient"]
    assert "nurse will also call" in out["say_to_patient"]


async def test_unclear_answer_about_tablets_is_left_to_the_nurse(checkin):
    """"What tablets?" sent the AI back for a follow-up question, and it went silent for 28 seconds."""
    fine = [S(q.codes[0], False) for q in checkin_questions(checkin.patient)]
    out = await checkin.record_symptoms(fine + [S("missed_medicine", conf=0.4)])
    assert "follow-up" not in out["say_to_patient"] and "nurse will call" in out["say_to_patient"]


# --- she is listened to -------------------------------------------------------------------------------


async def test_language_she_asked_for_is_kept_after_a_tool_result(checkin):
    out = await checkin.record_symptoms([S("vaginal_bleeding")], Language.ENGLISH)
    assert out["say_to_patient"].endswith("Speak plain English.")
    assert "plain English" in checkin.finish_call("x")


async def test_when_she_is_away_she_is_not_sent_to_the_clinic_at_home(checkin):
    out = await checkin.record_location("I dey Onitsha main market")
    assert "nearest hospital" in out["next"]
    out = await checkin.record_symptoms([S("vaginal_bleeding")])
    assert "at the nearest hospital or clinic to where they are now NOW" in out["say_to_patient"]


def test_script_forbids_the_robotic_lines_it_used_to_teach(backend):
    text = checkin_instructions(backend.patients["p_amaka"])
    assert 'Say: "Thank you for telling me' not in text  # the old rule
    assert "EVERY turn ends with a question" in text
    assert "UNMISTAKABLY IN THAT LANGUAGE" in text.replace("\n", " ")


# --- she sounds like a person ---------------------------------------------------------------------------


def test_she_laughs_and_jokes_on_check_ins_only(backend):
    p = backend.patients["p_amaka"]
    checkin = checkin_instructions(p)
    assert "You LAUGH, out loud" in checkin and "Yay!" in checkin and "CHECK YOUR FEELING" in checkin
    assert "WHEN IT IS NOT A TIME TO LAUGH: pain, blood" in checkin
    for serious in (family_alert_instructions(p.emergency_contact, p, "x"), emergency_instructions(p), emergency_instructions(None)):
        assert "no jokes, no laughing" in serious and "Haha" not in serious and "Yay" not in serious


def test_no_guard_cuts_off_her_natural_reactions(checkin):
    """Every good example in the script, and more of the kind, said to someone who speaks English."""
    checkin.heard = ["Yes, this is Amaka.", "I am feeling fine."]
    agent = CareLineAgent(checkin, "x")
    lines = re.findall(r'Good: "(.+?)"(?: \(then|\n)', checkin_instructions(checkin.patient)) + [
        line.format(name="Amaka") for _, good, _ in CHEERFUL_EXAMPLES for line in good] + [
        line.format(name="Amaka") for line in ENGLISH_SECOND_TURN] + [
        "Ehen! That is what I like to hear! And any fever?", "Haba! This heat! Did you sleep at all?",
        "Oya, tell me, how is the baby?", "Ahem, sorry! So, any fever these days?", "Chai! No sleep at all? And any headache?",
        "Haha, I can't wait to hear that baby cry! Any swelling?"]
    assert len(lines) > 18
    for line in lines:
        assert agent._slip(line, ended=True) is None and not DISCLAIMER.search(line) and asks(line), line


def test_every_call_has_other_jokes(checkin):
    """She says the lines of her script word for word: "A footballer already!" on every single call."""
    scripts = [checkin_instructions(checkin.patient) for _ in range(40)]
    assert len(set(scripts)) > 30 and sum("A footballer already!" in s for s in scripts) < 30
    for s in scripts:
        assert "{" not in s and s.count("They say:") == 9 + len(CHEERFUL_EXAMPLES)
    agent = CareLineAgent(checkin, "x")
    for bye in GOODBYES:
        assert says_goodbye(bye.format(name="Amaka")) and agent._slip(bye, ended=True) is None


def test_she_never_passes_for_a_human_when_asked(backend):
    p = backend.patients["p_amaka"]
    for text in (checkin_instructions(p), family_alert_instructions(p.emergency_contact, p, "x"), emergency_instructions(None)):
        assert "say you are an AI assistant, not a doctor or nurse. Never say you are a human being." in text


def clip(folder, name, seconds=0.3, rate=24000):
    folder.mkdir(parents=True, exist_ok=True)
    with wave.open(str(folder / f"{name}.wav"), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes(b"\1\0" * int(rate * seconds))


def test_small_sounds_come_now_and_then_and_never_when_she_is_in_pain(checkin, tmp_path):
    for kind in ("breath-1", "throat-1", "sniff-1", "cough-1", "cough-2"):
        clip(tmp_path / "v", kind)
    for _ in range(30):
        checkin.heard = ["I'm fine"]
        her = SmallSounds(checkin, "v", tmp_path)
        turns = [her.next(24000) for _ in range(20)]
        assert turns[0] == ("", [])  # the greeting starts with the greeting
        bigger = [what for what, _ in turns if what and what != "takes a breath"]
        assert len(bigger) == len(set(bigger)) == 2 and sum(bool(w) for w, _ in turns) < 16
        checkin.heard = ["My belly is paining me since morning"]
        her = SmallSounds(checkin, "v", tmp_path)
        assert {what for what, _ in (her.next(24000) for _ in range(20))} <= {"", "takes a breath"}
    her._plan = {21: "throat"}
    checkin.heard = ["No pain at all"]
    what, frames = her.next(24000)
    assert what == "clears her throat" and sum(f.duration for f in frames) == pytest.approx(0.3, abs=0.02)


def test_a_voice_without_small_sounds_still_works(checkin, tmp_path):
    clip(tmp_path / "v", "throat-1", rate=16000)
    wrong_format, none = SmallSounds(checkin, "v", tmp_path), SmallSounds(checkin, "another", tmp_path)
    assert all(s.next(24000) == ("", []) for s in (wrong_format, none) for _ in range(20))


async def test_small_sound_is_heard_right_before_her_words(checkin, monkeypatch):
    heard, events = [], []

    async def model_audio(*_):
        for _ in range(3):
            yield rtc.AudioFrame(b"\0\0" * 480, 24000, 1, 480)

    monkeypatch.setattr(Agent.default, "realtime_audio_output_node", model_audio)
    agent = CareLineAgent(checkin, "x", on_event=lambda kind, text: events.append((kind, text)), on_sound=heard.append)
    sniff = rtc.AudioFrame(b"\1\0" * 480, 24000, 1, 480)
    agent._small_sounds = NS(next=lambda rate: ("sniffs", [sniff]))
    out = [f async for f in agent.realtime_audio_output_node(None, None)]
    assert out[0] is sniff and len(out) == 4 and events == [("sound", "sniffs")]
    assert sum(heard) == pytest.approx(0.06)  # only her words count as an answer


class FakePlayer:
    def __init__(self, broken=False):
        self.broken, self.playing = broken, []

    async def start(self, room, track_publish_options=None):
        if self.broken:
            raise RuntimeError("no track")

    def play(self, sound, loop=False):
        h = NS(sound=sound, stopped=False)
        h.stop, h.done = lambda: setattr(h, "stopped", True), lambda: h.stopped
        self.playing.append(h)
        return h


async def test_a_clinic_is_heard_behind_her_and_typing_while_she_writes(checkin):
    line, s = ClinicSound(checkin), FakeSession()
    line._player = FakePlayer()
    await line.start(None, s)
    room, people = line._player.playing
    s.says("Ah, dizzy? Has it passed now?")
    assert len(line._player.playing) == 2  # nothing to write down
    s.says("One moment.")
    s.emit("agent_state_changed", old_state="listening", new_state="thinking")
    typing = line._player.playing[2:]
    assert len(typing) == 1 and not typing[0].stopped
    s.says("Yay! Well done!")
    assert typing[0].stopped and not room.stopped and not people.stopped


async def test_nobody_laughs_in_the_background_when_there_is_danger(checkin, backend):
    line, s = ClinicSound(checkin), FakeSession()
    line._player = FakePlayer()
    await line.start(None, s)
    room, people = line._player.playing
    s.says("One moment.")
    assert not people.stopped
    await checkin.record_symptoms([S("convulsions")])
    s.says("Please go to the hospital now.")
    assert people.stopped and not room.stopped
    for kind in (CallType.EMERGENCY, CallType.FAMILY_ALERT):
        line = ClinicSound(CallController(backend, kind, backend.patients["p_amaka"]))
        line._player = FakePlayer()
        await line.start(None, FakeSession())
        assert len(line._player.playing) == 1  # only the quiet room


async def test_a_problem_with_the_background_never_stops_a_call(checkin):
    line, s = ClinicSound(checkin), FakeSession()
    line._player = FakePlayer(broken=True)
    await line.start(None, s)
    s.says("One moment.")
    assert not line._player.playing


async def test_a_cough_covers_the_gap_while_a_fresh_ai_takes_over(checkin, tmp_path):
    clip(tmp_path / "v", "cough-1")
    her, line = SmallSounds(checkin, "v", tmp_path), ClinicSound(checkin)
    line._player = FakePlayer()
    line.play_soon(her.cough(), after=0.02)
    assert not line._player.playing  # she cannot cough while her last words are still heard
    await asyncio.sleep(0.03)
    assert line._player.playing[0].sound.endswith("cough-1.wav")
    assert not any(what for what, _ in (her.next(24000) for _ in range(20)))  # that was her cough for this call
    assert SmallSounds(checkin, "another", tmp_path).cough() is None


async def test_one_moment_is_not_said_twice_in_a_row_or_in_a_goodbye(checkin):
    her = SmallSounds(checkin, "en-ke-podcaster-1")
    assert not her.one_moment("Okay, one moment. ")  # the AI is saying it itself
    assert not her.one_moment("Okay, take care! Bye")
    assert 0.8 < sum(f.duration for f in her.one_moment("Hello, good evening! This is")) < 1.2
    assert not her.one_moment("And your eyes? Are they")
    assert SmallSounds(checkin, "en-ke-podcaster-1").one_moment("Hmm, I hear you. Now, let me")
    another = SmallSounds(checkin, "en-ke-podcaster-1")
    checkin.finished = True
    assert not another.one_moment("Okay, take care! ") and not SmallSounds(checkin, "no-recordings").one_moment("Hello! ")


async def test_looking_forward_to_something_is_not_a_promise(checkin):
    s, _, events = flow(checkin)
    s.says("Haha! I can't wait to hear that baby cry!")
    await asyncio.sleep(0.045)
    assert events == ["AI stopped without a question"]


# --- no dead air --------------------------------------------------------------------------------------


class FakeSession:
    def __init__(self):
        self.handlers, self.told, self.microphone = {}, [], True
        self.input = NS(set_audio_enabled=lambda on: setattr(self, "microphone", on))

    def on(self, name, fn):
        self.handlers.setdefault(name, []).append(fn)

    def emit(self, name, **ev):
        for fn in self.handlers.get(name, []):
            fn(NS(**ev))

    def generate_reply(self, instructions):
        self.told.append(instructions)

    def interrupt(self, force=False):
        self.told.append("interrupt")

    def says(self, text):
        self.emit("agent_state_changed", old_state="listening", new_state="speaking")
        self.emit("conversation_item_added", item=NS(role="assistant", text_content=text, interrupted=False))
        self.emit("agent_state_changed", old_state="speaking", new_state="listening")

    def hears(self, text="yes"):
        self.emit("user_state_changed", old_state="listening", new_state="speaking")
        self.emit("user_state_changed", old_state="speaking", new_state="listening")
        self.emit("conversation_item_added", item=NS(role="user", text_content=text, interrupted=False))


def flow(controller):
    s, ended, events = FakeSession(), [], []
    CallFlow(s, controller, lambda: ended.append(1), lambda kind, text: events.append(text), FAST)
    return s, ended, events


async def test_ai_that_stops_without_a_question_is_told_to_go_on(checkin):
    """'I understand. I will speak in standard English now.' and then silence, on the real call."""
    s, _, events = flow(checkin)
    s.says("I understand. I will speak in standard English now.")
    await asyncio.sleep(0.05)
    assert events == ["AI stopped without a question"] and "next question" in s.told[0]


async def test_nothing_is_said_before_she_can_hear_it():
    """On a real call she spoke before her browser had our sound. LiveKit then never played her a single word."""
    connected, never = asyncio.Future(), asyncio.Future()
    hello = asyncio.create_task(until_she_can_hear(NS(room_io=NS(subscribed_fut=connected))))
    await asyncio.sleep(0.01)
    assert not hello.done()
    connected.set_result(None)
    assert await hello
    assert not await until_she_can_hear(NS(room_io=NS(subscribed_fut=never)), patience=0.01)
    assert not never.cancelled()  # that is what broke the call


@pytest.mark.parametrize("call_type, closed", [(CallType.CHECKIN, True), (CallType.EMERGENCY, False)])
async def test_her_hello_at_pick_up_does_not_cut_off_ours(backend, call_type, closed):
    s = FakeSession()
    f = CallFlow(s, CallController(backend, call_type, backend.patients["p_amaka"], call_id="c"), lambda: None, waits=FAST)
    f.told_to_greet()
    assert s.microphone is not closed
    s.says("Hello, good afternoon! Is this Amaka?")
    assert s.microphone


async def test_a_microphone_never_stays_closed_when_the_first_ai_is_dead(checkin):
    s, fresh = FakeSession(), []
    CallFlow(s, checkin, lambda: None, waits=FAST, replace_ai=fresh.append).told_to_greet()
    await asyncio.sleep(0.15)
    assert fresh and s.microphone


def her_voice(**now):
    """What CallFlow asks the player (steady_voice.py)."""
    v = NS(left=lambda: 0.0, playing_until=0.0, is_coming=False, last=NS(whole=True, gave_way=False), worst=0.0, was_only_a_noise=lambda: None)
    v.__dict__.update(now)
    return v


async def test_a_slow_line_is_not_a_dead_ai(checkin):
    """Google answers a ping only after everything it has sent before it. So a late voice is told from no voice."""
    s, fresh, pong, asked = FakeSession(), [], asyncio.Event(), []

    async def sign_of_life():
        asked.append(1)
        await pong.wait()
        return 0.0

    f = CallFlow(s, checkin, lambda: None, waits=FAST, replace_ai=fresh.append, sign_of_life=sign_of_life)
    s.says("Have you seen any blood?")
    s.hears("No, nothing.")
    await asyncio.sleep(0.1)
    assert asked and not s.told  # the wait is over, but nobody is told anything yet
    f.on_sound(0.02)  # her answer was only late
    pong.set()
    await asyncio.sleep(0.01)
    assert not s.told and not fresh
    await asyncio.sleep(0.15)  # and now nothing more comes, and the ping is answered: this one is frozen
    assert len(asked) >= 2 and fresh


async def test_a_line_that_is_still_connecting_is_given_time(checkin):
    s, fresh, online = FakeSession(), [], []
    f = CallFlow(s, checkin, lambda: None, waits=FAST, replace_ai=fresh.append, connected=lambda: bool(online))
    f.told_to_greet()
    await asyncio.sleep(0.4)
    assert not fresh  # starting over would only take longer
    online.append(1)
    await asyncio.sleep(0.4)
    assert fresh


async def test_the_line_is_not_closed_in_the_middle_of_her_goodbye(checkin):
    s, ended = FakeSession(), []
    f = CallFlow(s, checkin, lambda: ended.append(1), waits=FAST)
    f.voice = her_voice(left=lambda: 0.1)
    f._end()
    await asyncio.sleep(0.3)
    assert not ended
    await asyncio.sleep(0.4)
    assert ended == [1]


async def test_a_sentence_she_finished_was_not_cut_off_by_the_caller(checkin):
    """LiveKit marks every sentence as interrupted when the next one was already waiting."""
    s, log = FakeSession(), CallLog(checkin)
    f = CallFlow(s, checkin, lambda: None, waits=FAST)
    f.voice = log.voice = her_voice()
    log.attach(s)
    item = NS(role="assistant", text_content="Aww, that melody sweet for my ear!", interrupted=True)
    s.emit("conversation_item_added", item=item)
    assert not f._she_cut_in and "cut_off" not in log.entries[-1] and log.checks()["Finishes every sentence"][0]
    f.voice.last = NS(whole=False, gave_way=True)  # now she really spoke over it
    s.emit("conversation_item_added", item=item)
    assert f._she_cut_in and "cut_off" in log.entries[-1]
    log.voice.worst = 12.2
    ok, text = log.checks()["Internet to the AI was fast enough"]
    assert not ok and "12.2s late" in text and "whole sentences" in text


@pytest.mark.parametrize("call_type, open_", [(CallType.CHECKIN, False), (CallType.FAMILY_ALERT, False), (CallType.EMERGENCY, True)])
async def test_what_is_said_before_our_hello_is_not_answered(backend, call_type, open_):
    """"Admin dey very simple", she told somebody in the room while the line was connecting. The AI answered that."""
    s = FakeSession()
    f = CallFlow(s, CallController(backend, call_type, backend.patients["p_amaka"], call_id="c"), lambda: None, waits=FAST)
    f.not_listening_yet()  # before the session starts
    assert s.microphone is open_
    f.told_to_greet()
    s.says("Hello, good evening! Is this Amaka?")
    assert s.microphone


async def test_when_googles_limit_is_used_up_she_does_not_try_for_ever(checkin):
    s, fresh, ended, events = FakeSession(), [], [], []
    CallFlow(s, checkin, lambda: ended.append(1), lambda _, text: events.append(text), FAST, replace_ai=fresh.append)
    s.says("Hello, good evening! Is this Amaka?")
    for _ in range(2):
        s.handlers["conversation_item_added"][0].__self__.on_error(
            NS(error=NS(recoverable=False, error=Exception("1011 None. You exceeded your current quota, please check your plan"))))
        await asyncio.sleep(0.01)
    assert len(fresh) == 1 and ended == [1] and "used up" in events[-2]


async def test_a_short_hello_is_answered_soon(checkin):
    s, _, events = flow(checkin)
    s.says("Hello, good afternoon! Is this Amaka?")
    s.hears("Hello?")
    await asyncio.sleep(0.04)  # an answer later in the call gets 0.06
    assert events == ["AI did not answer her"]


async def test_a_hello_under_our_greeting_does_not_hurry_her(checkin):
    s, _, events = flow(checkin)
    s.emit("agent_state_changed", old_state="listening", new_state="speaking")
    s.emit("user_state_changed", old_state="listening", new_state="speaking")
    s.emit("user_state_changed", old_state="speaking", new_state="listening")
    await asyncio.sleep(0.01)
    s.emit("agent_state_changed", old_state="speaking", new_state="listening")
    s.emit("conversation_item_added", item=NS(role="assistant", text_content="Is this Amaka?", interrupted=False))
    await asyncio.sleep(0.04)
    assert not events


async def test_she_does_not_wait_the_full_time_twice(checkin):
    """She said "hello", waited, and said "hello" again. That started the whole waiting time from the beginning."""
    s, _, events = flow(checkin)
    for question in ("Is this Amaka?", "How are you?", "Any headache?"):
        s.says(question)
    s.hears("Hello?")
    await asyncio.sleep(0.04)
    assert not events
    s.hears("Hello?")
    await asyncio.sleep(0.04)
    assert events == ["AI did not answer her"]


async def test_a_voice_that_is_never_played_is_noticed(checkin):
    s, events = FakeSession(), []
    f = CallFlow(s, checkin, lambda: None, lambda kind, text: events.append((kind, text)), FAST)
    for _ in range(4):  # on a good call it plays after the first of these
        f.on_sound(0.01)
        await asyncio.sleep(0.01)
    assert events == [("problem", "her voice is not being played: the caller hears nothing")]
    events.clear()
    s.emit("agent_state_changed", old_state="listening", new_state="speaking")
    for _ in range(4):
        f.on_sound(0.01)
        await asyncio.sleep(0.01)
    assert not events


async def test_log_shows_when_she_was_left_waiting(checkin, monkeypatch):
    import careline_voice.call_log as module
    now = [1000.0]
    monkeypatch.setattr(module, "time", lambda: now[0])
    s, log = FakeSession(), CallLog(checkin)
    log.attach(s)
    s.says("Is this Amaka?")
    assert log.checks()["No dead air caused by the AI"][0]
    s.hears("Hello?")
    now[0] += 7.8
    s.hears("Hello?")
    now[0] += 2
    s.emit("agent_state_changed", old_state="listening", new_state="speaking")
    s.emit("user_state_changed", old_state="listening", new_state="speaking")  # "mm-hm", while she speaks
    s.emit("user_state_changed", old_state="speaking", new_state="listening")
    s.emit("agent_state_changed", old_state="speaking", new_state="listening")
    now[0] += 30  # she thinks about the question: that is not the AI's silence
    s.hears("Yes, it's me.")
    now[0] += 12
    s.emit("close", reason="participant_disconnected")
    ok = log.checks()
    assert [e["text"][:10] for e in log.entries if e["kind"] == "silence"] == ["8 seconds ", "12 seconds"]
    assert not ok["No dead air caused by the AI"][0] and not ok["Answers quickly"][0]


async def test_ai_that_does_not_answer_her_is_told_to(checkin):
    s, _, events = flow(checkin)
    s.says("How are you feeling?")
    s.hears("Is that right? Oh, I see.")
    await asyncio.sleep(0.08)
    assert events == ["AI did not answer her"]


async def test_she_gets_time_to_think_and_is_never_interrupted(checkin):
    s, ended, events = flow(checkin)
    s.says("Any headache?")
    await asyncio.sleep(0.05)
    s.emit("user_state_changed", old_state="listening", new_state="speaking")
    await asyncio.sleep(0.2)  # a long answer
    assert not events and not ended


async def test_quiet_caller_is_asked_twice_then_called_back_later(checkin):
    s, ended, events = flow(checkin)
    s.says("Any headache?")
    for _ in range(3):
        await asyncio.sleep(0.11)
        s.says("Hello? Can you hear me?" if not events[-1].startswith("no answer") else "I will call back. Bye.")
    await asyncio.sleep(0.04)
    assert events[:2] == ["she went quiet"] * 2 and events[2].startswith("no answer") and ended == [1]


async def test_hangs_up_after_the_goodbye_but_not_while_she_speaks(checkin):
    s, ended, _ = flow(checkin)
    checkin.finished = True
    s.says("Okay, take care. Bye bye.")
    s.emit("user_state_changed", old_state="listening", new_state="speaking")
    await asyncio.sleep(0.06)
    assert not ended
    s.emit("user_state_changed", old_state="speaking", new_state="listening")
    await asyncio.sleep(0.08)
    assert ended == [1]


async def test_she_may_say_bye_too_and_get_an_answer(checkin):
    s, ended, _ = flow(checkin)
    checkin.finished = True
    s.says("Okay, take care. Bye bye.")
    s.hears("Okay, bye bye.")
    await asyncio.sleep(0.04)
    assert not ended  # its "bye bye" may still come
    await asyncio.sleep(0.04)
    assert ended == [1]


async def speak(agent, text):
    async def parts():
        for word in text.split(" "):
            yield word + " "
    return "".join([str(p) async for p in agent.transcription_node(parts(), None)]).strip()


async def test_nothing_is_heard_after_the_goodbye_unless_she_speaks(checkin):
    """"Okay, take care. Bye bye." ... "I don talk am already. Okay, be safe o." """
    agent = CareLineAgent(checkin, "x")
    await checkin.record_symptoms([S(q.codes[0], False) for q in checkin_questions(checkin.patient)])
    assert await speak(agent, "Okay, take care. Bye bye.") and checkin.goodbye_said
    assert "say nothing more" in checkin.finish_call("done")
    assert await speak(agent, "I don talk am already.") == ""
    checkin.spoke_after_goodbye = True
    assert await speak(agent, "Yes, the nurse will call.") == "Yes, the nurse will call."


async def test_take_care_inside_advice_is_not_a_goodbye(checkin):
    agent = CareLineAgent(checkin, "x")
    await speak(agent, "Take care of yourself and the baby, a nurse will call you back later today, rest well and drink water.")
    assert not checkin.goodbye_said


async def test_code_saves_the_call_when_the_ai_forgets_to(checkin):
    s, ended, events = flow(checkin)
    await checkin.record_symptoms([S(q.codes[0], False) for q in checkin_questions(checkin.patient)])
    checkin.goodbye_said = True
    s.says("Okay, take care. Bye bye.")
    await asyncio.sleep(0.07)
    assert ended == [1] and checkin.finished and "saved it" in events[0]


async def test_goodbye_never_ends_a_check_that_is_not_complete(checkin):
    s, ended, events = flow(checkin)
    checkin.goodbye_said = True
    s.says("Okay, take care. Bye bye.")
    await asyncio.sleep(0.07)
    assert not ended and not checkin.finished and "record_symptoms now" in s.told[-1]


# --- her language -------------------------------------------------------------------------------------


@pytest.mark.parametrize("heard, english", [
    (["Yes, this is Hauwa.", "I am feeling fine."], True),
    (["Yes, this is Hauwa."], False),  # not enough to be sure
    (["Yes, na me.", "I dey fine, thank you.", "It is small."], False),
    (["Naomi", "My head dey pain me."], False),  # "na me", misheard
    (["Yes.", "No."], False),
    (["Yes, na me.", "Can you just speak normal English, okay?"], True),
    (["Yes, this is Amaka.", "I am fine.", "Abeg speak Pidgin."], False),
    (["I'm just normal.", "I don't know, I have a little pain."], True),  # "don't" is not the Pidgin "don"
    (["Hello. I'm feeling fine, thank you. How are you doing?"], True),
    (["Hello. I'm feeling fine, thank you. How are you doing?", "I dey alright."], False),  # she has changed to Pidgin
    (["Na me.", "I'm fine.", "It is okay.", "It was small.", "It stopped."], True),  # and back
    (["Eh, ni ce.", "Lafiya lau, na gode."], False),
])
def test_knows_when_she_speaks_english(heard, english):
    assert speaks_english(heard) == english


async def test_pidgin_to_an_english_speaker_is_stopped_and_said_again(checkin):
    """She answered ten questions in plain English and got Pidgin back every time."""
    s, _, events = flow(checkin)
    f = s.handlers["agent_state_changed"][0].__self__
    f.drop_reply = lambda: s.told.append("dropped")
    agent = CareLineAgent(checkin, "x", on_slip=f.on_slip)
    s.hears("Yes, this is Hauwa.")
    s.hears("I am feeling fine.")
    assert await speak(agent, "Okay. Your body dey hot?") == "Okay. Your body"
    await asyncio.sleep(0.01)
    assert s.told[0] == "interrupt" and "now in plain English" in s.told[1] and "dropped" not in s.told  # or its rest is spoken
    assert await speak(agent, "Okay. Any fever?") == "Okay. Any fever?"


def with_voice(agent, monkeypatch, heard=False):
    """The agent on a call. What it asks its player to leave out lands in `taken`, in seconds from the beginning."""
    taken = []
    voice = NS(is_heard=heard, turn_is_over=False, new_turn=lambda: None, all_here=lambda: None, add=lambda _: None, says=lambda *_: None,
               silence=lambda: taken.append("silence"), take_back=lambda s: taken.append(round(s, 2)) or not (heard and s < 1))
    monkeypatch.setattr(CareLineAgent, "steady", voice)
    return taken


async def say_in_pieces(agent, monkeypatch, pieces):
    """Like Google: each piece of text comes right before the second of sound that it belongs to."""
    turn, text = asyncio.Event(), asyncio.Queue()

    async def sound(*_):
        for piece in pieces:
            text.put_nowait(piece)
            await asyncio.sleep(0.001)
            yield rtc.AudioFrame(b"\0\0" * RATE, RATE, 1, RATE)
        text.put_nowait(None)
        turn.set()

    async def words():
        while (piece := await text.get()) is not None:
            yield piece

    async def hear():
        return sum([f.duration async for f in agent.realtime_audio_output_node(None, None)])

    async def read():
        return "".join([str(x) async for x in agent.transcription_node(words(), None)])

    monkeypatch.setattr(Agent.default, "realtime_audio_output_node", sound)
    return (await asyncio.gather(hear(), read()))[1]


@pytest.mark.parametrize("pieces, seconds", [
    (["Yay! Any swelling in your hands", " or your leg?", " E dey swell well well?"], 2.0),
    (["Yay! Any swelling in your hands", " or your leg? E dey swell?"], 1 + 3 * call_flow.SECONDS_PER_WORD),
])
async def test_pidgin_after_a_finished_question_is_dropped_and_nothing_is_said_twice(checkin, monkeypatch, pieces, seconds):
    """She heard "how about your face, your hand" and then the whole sentence once more, because "E dey swell?" followed."""
    slips, events = [], []
    agent = CareLineAgent(checkin, "x", on_slip=slips.append, on_event=lambda _, text: events.append(text))
    checkin.heard = ["Yes, this is Amaka.", "I am feeling fine.", "It is okay."]
    taken = with_voice(agent, monkeypatch, heard=True)
    shown = await say_in_pieces(agent, monkeypatch, pieces)
    assert shown == "Yay! Any swelling in your hands or your leg?" and taken == [pytest.approx(seconds, abs=.01)]
    assert not slips and events == ["left out the Pidgin end of an English turn"]


async def test_a_sentence_she_has_begun_is_never_stopped(checkin, monkeypatch):
    """"Aww, that melody sweet for my ear! I'm" "One moment." "Hmm..." It was our own check that cut her off, twice."""
    slips = []
    agent = CareLineAgent(checkin, "x", on_slip=slips.append)
    checkin.heard = ["Yes, this is Amaka.", "I am feeling fine.", "I'm doing very well."]
    with_voice(agent, monkeypatch, heard=True)
    sentence = ["Aww, that ", "melody dey sweet", " for my ear!", " I'm so glad", " you dey fine."]
    shown = await say_in_pieces(agent, monkeypatch, sentence)
    assert shown.startswith("Aww, that melody dey sweet for my ear!") and slips == ["pidgin_end"]  # only the next one is said anew
    slips.clear()
    assert await say_in_pieces(agent, monkeypatch, ["Everything is", " fine. ", "Any fever?"]) == "Everything is fine. Any fever?"
    assert slips == ["said_well"]  # she takes it back afterwards, in her own words
    with_voice(agent, monkeypatch)
    assert await say_in_pieces(agent, monkeypatch, ["Your body", " dey hot?"]) == "Your body"
    assert slips == ["said_well", "pidgin"]  # not one word of it was heard: she says it in English


async def test_a_question_that_slid_into_pidgin_is_not_lost(checkin, monkeypatch):
    """The call of 23 December, 18:44. Her question was left out as "the Pidgin end", and then the line was silent for 6
    seconds: "Ah, dizzy?" counted as the question."""
    s, _, events = flow(checkin)
    f = s.handlers["agent_state_changed"][0].__self__
    agent = CareLineAgent(checkin, "x", on_slip=f.on_slip, on_event=lambda _, text: events.append(text))
    s.hears("Hello. I'm feeling fine, thank you. How are you doing?")  # that one answer is enough to know that it is English
    with_voice(agent, monkeypatch, heard=True)
    shown = await say_in_pieces(agent, monkeypatch, ["Ah, dizzy? Eiya,", " sorry. Thank God it", " has stopped. ", "Your eye dey clear?"])
    await asyncio.sleep(0.01)
    assert shown.strip() == "Ah, dizzy? Eiya, sorry. Thank God it has stopped."
    assert events[0] == "AI slid into Pidgin: went on in English" and "Ask it now in plain English" in s.told[-1]


@pytest.mark.parametrize("text, waits", [
    ("Is this Amaka?", True),
    ("Any headache? Tell me.", True),
    ("How are you today? I hope this heat is not worrying you too much!", True),
    ("Ah, dizzy? Eiya, sorry. Has it passed?", True),
    ("Ah, dizzy? Eiya, sorry o. Thank God it stopped after you rested.", False),
    ("Okay, take care.", False),
])
def test_knows_when_she_waits_for_an_answer(text, waits):
    assert call_flow.asks(text) == waits


async def test_she_gives_someone_time_who_talks_to_another_person(checkin):
    """"I wasn't talking to you." She answered every word that was meant for somebody else in the room."""
    s, _, events = flow(checkin)
    s.says("Oh, no problem, take your time.")
    await asyncio.sleep(0.06)  # without a question she is usually told to go on after 0.03
    assert not events
    await asyncio.sleep(0.05)
    assert events == ["she went quiet"]
    assert "not meant for you" in checkin_instructions(checkin.patient)


async def test_her_pain_is_known_before_the_answer_starts(checkin):
    """She cleared her throat right after "my belly was paining me": that was not in the list of heard sentences yet."""
    s, _, _ = flow(checkin)
    s.hears("No fever at all.")
    assert not checkin.is_serious()
    s.emit("user_input_transcribed", transcript="My belly was paining me last night, and I was scared.", is_final=False)
    assert checkin.is_serious()
    s.hears("My belly was paining me last night, and I was scared.")
    assert checkin.is_serious()
    s.emit("user_input_transcribed", transcript="Yes, it has stopped now.", is_final=False)
    assert not checkin.is_serious()


async def test_code_is_never_read_out_to_her(checkin):
    """The AI read "tool code, print, record symptoms, caller language..." to her for twenty seconds."""
    s, _, events = flow(checkin)
    f = s.handlers["agent_state_changed"][0].__self__
    agent = CareLineAgent(checkin, "x", on_slip=f.on_slip)
    said = await speak(agent, 'One moment. <tool_code> print(record_symptoms(caller_language="pcm", symptoms={}))</tool_code>')
    assert said == "One moment."
    await asyncio.sleep(0.01)
    assert events == ["AI read out a tool call instead of making it"] and "real function call" in s.told[-1]


async def test_good_words_before_the_code_are_still_heard(checkin, monkeypatch):
    """She heard only "One" and "Okay, safe": the sound was cut the moment the code showed up in the text."""
    slips = []
    agent = CareLineAgent(checkin, "x", on_slip=slips.append)
    taken = with_voice(agent, monkeypatch, heard=True)
    assert await say_in_pieces(agent, monkeypatch, ["Okay, one moment.", " <tool_code> print("]) == "Okay, one moment. "
    assert taken == [1.0] and slips == ["code"]
    assert await say_in_pieces(agent, monkeypatch, ["tool_code print("]) == "" and taken[1:] == [0.0, "silence"]


async def test_code_read_out_after_the_goodbye_is_not_asked_for_again(checkin):
    await checkin.record_symptoms([S(q.codes[0], False) for q in checkin_questions(checkin.patient)])
    s, ended, _ = flow(checkin)
    f = s.handlers["agent_state_changed"][0].__self__
    agent = CareLineAgent(checkin, "x", on_slip=f.on_slip)
    said = await speak(agent, "Okay, safe journey. Bye bye. <tool_code> print(finish_call())")
    await asyncio.sleep(0.02)
    assert said.startswith("Okay, safe journey. Bye bye.") and checkin.finished and ended and s.told == ["interrupt"]


async def test_never_all_well_before_the_rules_engine_decided(checkin):
    """"Everything con dey okay", and nothing had been checked."""
    s, _, events = flow(checkin)
    f = s.handlers["agent_state_changed"][0].__self__
    agent = CareLineAgent(checkin, "x", on_slip=f.on_slip)
    for asked, then in ((2, "just ask your next question"), (8, "call record_symptoms")):
        f._turns = asked
        assert await speak(agent, "Everything con dey okay. You get any question?") == "Everything con dey"
        await asyncio.sleep(0.01)
        assert events.pop() == "AI wanted to say all is well before the check was done" and then in s.told[-1]
    await checkin.record_symptoms([S(q.codes[0], False) for q in checkin_questions(checkin.patient)])
    assert await speak(agent, "Everything is fine, keep it up.") == "Everything is fine, keep it up."


@pytest.mark.parametrize("fine", ["Is everything okay with the baby?", "To make sure everything is okay, any headache?",
                                  "How you dey? You dey sleep well?", "Good, I'm glad you are feeling well.",
                                  "Haha! Everything okay at home?", "Aww, I'm so glad you dey fine.", "Good to hear you are well!",
                                  "Thank God you are okay."])
def test_normal_questions_are_not_mistaken_for_all_well(fine):
    assert not says_all_well(fine)


def test_all_well_is_judged_when_the_sentence_has_ended():
    assert not says_all_well("Haha! Everything okay", ended=False)  # it may become a question
    assert says_all_well("Haha! Everything is okay.", ended=False) and says_all_well("Everything is okay")


async def test_goodbye_before_a_refused_finish_does_not_close_the_call(checkin):
    """It said "bye bye" with nothing recorded. The nurse's call-back was then never told: the code hung up first."""
    s, ended, _ = flow(checkin)
    agent = CareLineAgent(checkin, "x")

    async def parts():
        yield "Okay, take care. Bye bye."
        assert checkin.goodbye_said and "Not yet" in checkin.finish_call("done")  # the tool runs before the text ends
        yield " "
    [p async for p in agent.transcription_node(parts(), None)]
    s.says("Okay, take care. Bye bye.")
    await checkin.record_symptoms([S(q.codes[0], False) for q in checkin_questions(checkin.patient)] + [S("fever")])
    s.emit("function_tools_executed", function_calls=[], function_call_outputs=[])
    s.says("I dey listen, one moment.")
    await asyncio.sleep(0.045)
    assert not ended and "nurse will call" in s.told[-1]


async def test_filler_after_a_tool_result_is_not_waited_for(checkin):
    """"hmm... let me see..." and then eight seconds of nothing."""
    s, _, events = flow(checkin)
    s.says("One moment.")
    s.emit("function_tools_executed", function_calls=[], function_call_outputs=[])
    s.says("hmm... let me see...")
    await asyncio.sleep(0.045)
    assert events == ["AI stopped without a question"]


async def test_saved_call_never_ends_without_a_goodbye(checkin):
    """"I'll let you know as soon as the line is ready", and then the line went dead."""
    s, ended, events = flow(checkin)
    checkin.finished = True
    s.says("Almost done.")
    await asyncio.sleep(0.03)
    assert events == ["AI saved the call but did not say goodbye"] and "Bye bye" in s.told[-1] and not ended
    s.says("Okay, take care. Bye bye.")
    await asyncio.sleep(0.03)
    assert ended == [1]


async def test_line_still_closes_when_the_ai_cannot_say_goodbye(checkin):
    s, ended, _ = flow(checkin)
    s.says("Any question for the nurse?")
    checkin.finished = True
    s.emit("function_tools_executed", function_calls=[], function_call_outputs=[])
    s.emit("agent_state_changed", old_state="listening", new_state="thinking")
    await asyncio.sleep(0.16)
    assert ended == [1]


@pytest.mark.parametrize("asked, she_says, danger, quick", [
    ("Do you have any questions for the nurse?", "No, that's all.", False, True),
    ("You get any question?", "No, I no get question.", False, True),
    ("Kina da wata tambaya?", "A'a, babu.", False, True),
    ("Do you have any questions for the nurse?", "No, but now my eye dey blur and my head dey pain me.", False, False),
    ("Is the pain strong?", "No.", False, False),
    ("Can you leave now? Do you have any questions?", "No.", True, False),  # "no, I can't go" is not a goodbye
])
async def test_only_a_plain_no_to_any_questions_ends_the_call_quickly(checkin, asked, she_says, danger, quick):
    await checkin.record_symptoms([S(q.codes[0], False) for q in checkin_questions(checkin.patient)])
    if danger:
        await checkin.record_symptoms([S("vaginal_bleeding")])
    s, _, events = flow(checkin)
    s.says(asked)
    s.hears(she_says)
    await asyncio.sleep(0.045)
    assert bool(events) == quick and (not quick or "finish_call" in s.told[-1])


async def test_promise_to_record_must_be_kept_and_is_not_interrupted(checkin):
    """The RED alert went out 52 s late: a nudge 2.5 s after "I dey record this one" made the AI drop the tool call."""
    s, _, events = flow(checkin)
    s.says("Ehya, sorry o. I dey record this one now.")
    await asyncio.sleep(0.045)
    assert not events  # give the tool call time to arrive
    await asyncio.sleep(0.03)
    assert events == ["AI promised to record something and did not"] and "record_symptoms now" in s.told[0]


async def test_call_him_right_away_is_no_promise_and_she_is_not_left_in_silence(checkin):
    """She could not travel. "Please call 112 right away" was taken for "I'll do it right away", and she was told to make a
    tool call that had long been made: "I am must let you go". (Since then CareLine calls her family itself.)"""
    s, _, events = flow(checkin)
    await checkin.record_symptoms([S("fainting")])
    s.says("If he is near you, please call him right away. He will help you.")
    await asyncio.sleep(0.09)
    assert events == ["AI stopped without a question"] and "who can bring them to the hospital" in s.told[0]


async def test_captions_hide_the_models_stage_directions(checkin):
    agent = CareLineAgent(checkin, "test")

    async def parts():
        for x in ("One moment.", " *call_tool", "_use_thinker_agent*", " Okay?"):
            yield x

    assert "".join([x async for x in agent.transcription_node(parts(), None)]) == "One moment.  Okay?"
    said = await speak(agent, "Ah! <laugh> A footballer <short pause> already?")
    assert said.split() == ["Ah!", "A", "footballer", "already?"]


def test_disclaimers_are_recognised_but_normal_answers_are_not():
    for bad in ("This information is not medical advice or diagnosis.", "You should speak with a healthcare professional.",
                "Please see a healthcare professional or seek care."):
        assert DISCLAIMER.search(bad), bad
    for good in ("I can't advise on medicine, but I'll put it down for the nurse.", "Please go to the clinic now.",
                 "A nurse will call you back today.", "That is not good. Since when?"):
        assert not DISCLAIMER.search(good), good


async def test_reading_a_tool_result_is_not_mistaken_for_silence(checkin):
    s, _, events = flow(checkin)
    s.says("One moment.")
    s.emit("function_tools_executed", function_calls=[], function_call_outputs=[])
    await asyncio.sleep(0.08)
    assert not events


async def test_ai_stuck_thinking_after_a_tool_is_woken_up(checkin):
    """The tool was done, the library kept saying "thinking", and she waited 19 and 28 seconds."""
    s, _, events = flow(checkin)
    s.says("One moment.")
    s.emit("agent_state_changed", old_state="speaking", new_state="thinking")
    await checkin.record_symptoms([S("swelling_legs_feet")])
    s.emit("function_tools_executed", function_calls=[], function_call_outputs=[])
    await asyncio.sleep(0.16)
    assert events[0] == "reply was missing after a tool" and "headache" in s.told[0]


async def test_lost_connection_does_not_end_the_call(checkin):
    s, replaced = FakeSession(), []
    f = CallFlow(s, checkin, lambda: None, waits=FAST, replace_ai=replaced.append)
    for n in range(5):
        ev = NS(error=NS(recoverable=False))
        f.on_error(ev)
        await asyncio.sleep(0.005)
        assert ev.error.recoverable is (n < 3)  # it does not go on for ever, for example with no credit left
    assert len(replaced) == 3


def test_fresh_ai_greets_only_if_nobody_did(checkin):
    old = CareLineAgent(checkin, "x", greet_on_enter=False)
    assert not old.taking_over("")._greet_on_enter  # the phone has not been answered yet
    old._told_to_greet = True
    assert old.taking_over("")._greet_on_enter and not old.taking_over("")._first_words
    assert not old.taking_over("CARELINE: Hello")._greet_on_enter and old.taking_over("CARELINE: Hello")._first_words


def breaking(controller):
    """A call whose AI is about to break. What the fresh one is told to say first lands in `replaced`."""
    s, replaced, events, ended = FakeSession(), [], [], []
    f = CallFlow(s, controller, lambda: ended.append(1), lambda kind, text: events.append(text), FAST, replaced.append)
    return s, f, replaced, events, ended


async def test_frozen_ai_is_replaced_at_once(checkin):
    """On real calls it froze again soon after its second try, or came back with nothing but noise."""
    s, f, replaced, events, _ = breaking(checkin)
    s.says("Any fever?")
    s.emit("agent_state_changed", old_state="listening", new_state="speaking")
    f.on_sound(0.05)
    await asyncio.sleep(0.04)
    assert not events  # still playing what it said
    await asyncio.sleep(0.06)
    assert events == ["AI froze in the middle of a sentence: a fresh one takes over the call"]
    assert s.told == ["interrupt"] and len(replaced) == 1 and "react to them first" in replaced[0]


async def test_fresh_ai_repeats_the_danger_advice_that_broke_off(checkin):
    s, f, replaced, _, _ = breaking(checkin)
    s.says("One moment.")
    await checkin.record_symptoms([S("vaginal_bleeding")])
    s.emit("function_tools_executed", function_calls=[], function_call_outputs=[])
    s.emit("agent_state_changed", old_state="thinking", new_state="speaking")
    f.on_sound(0.01)
    await asyncio.sleep(0.06)
    assert "danger sign" in replaced[0] and "NOW" in replaced[0]


async def test_fresh_ai_that_stays_silent_is_replaced_too_but_not_for_ever(checkin):
    s, f, replaced, events, ended = breaking(checkin)
    s.says("Any fever?")
    s.emit("agent_state_changed", old_state="listening", new_state="speaking")
    await asyncio.sleep(0.5)
    assert len(replaced) == 3 and ended == [1] and events[-2].endswith("for the fourth time")


async def test_ai_that_never_says_hello_is_replaced(checkin):
    s, f, replaced, _, _ = breaking(checkin)
    f.told_to_greet()
    s.emit("agent_state_changed", old_state="listening", new_state="thinking")
    await asyncio.sleep(0.12)
    assert len(replaced) == 1 and not f.has_been_heard


@pytest.mark.parametrize("said, interrupted, broken", [
    ("Haha! A footballer already! Eiya, you need some rest. And", False, True),
    ("Haha! A footballer already! Eiya, you need some rest. And", True, False),  # she spoke over it
    ("Okay, one moment", False, False),  # a tool call is on its way
    ("Eiya, you need some rest.", False, False),  # a whole sentence: it only forgot the question
])
async def test_turn_that_ends_in_the_middle_of_a_sentence_means_a_broken_ai(checkin, said, interrupted, broken):
    s, _, replaced, _, _ = breaking(checkin)
    s.emit("conversation_item_added", item=NS(role="assistant", text_content=said, interrupted=interrupted))
    await asyncio.sleep(0.025)
    assert bool(replaced) == broken


async def test_ai_that_breaks_in_its_goodbye_just_ends_the_call(checkin):
    s, f, replaced, _, ended = breaking(checkin)
    s.says("Any question for the nurse?")
    checkin.finished = checkin.goodbye_said = True
    s.emit("agent_state_changed", old_state="listening", new_state="speaking")
    await asyncio.sleep(0.05)
    assert ended == [1] and not replaced


async def test_empty_reply_after_she_cuts_in_is_closed_and_asked_again(checkin):
    """She said "wait, hold on", the AI opened an empty reply, and the line was silent for 18 seconds."""
    s, dropped, events = FakeSession(), [], []
    CallFlow(s, checkin, lambda: None, lambda kind, text: events.append(text), FAST, drop_reply=lambda: dropped.append(1))
    s.emit("conversation_item_added", item=NS(role="assistant", text_content="Do you have", interrupted=True))
    s.emit("user_state_changed", old_state="listening", new_state="speaking")
    s.emit("user_state_changed", old_state="speaking", new_state="listening")
    await asyncio.sleep(0.045)
    assert dropped == [1] and events == ["AI did not answer her"] and len(s.told) == 1


async def test_long_speech_is_not_taken_for_a_freeze(checkin):
    s, events = FakeSession(), []
    f = CallFlow(s, checkin, lambda: None, lambda kind, text: events.append(text), FAST)
    s.emit("agent_state_changed", old_state="listening", new_state="speaking")
    for _ in range(5):
        f.on_sound(0.04)
        await asyncio.sleep(0.03)
    assert not events


# --- a stuck voice ------------------------------------------------------------------------------------


def speech(seed: int, seconds: float = 3.0) -> np.ndarray:
    """Sounds that change every 80 ms, like syllables. The same seed is the same sentence."""
    rng, t = np.random.default_rng(seed), np.arange(int(0.08 * RATE)) / RATE
    syllables = [sum(np.sin(2 * np.pi * f * t) for f in rng.uniform(150, 5000, 4)) * rng.uniform(1000, 3000)
                 for _ in range(int(seconds / 0.08))]
    return np.concatenate(syllables).astype(np.int16)


def frames_of(sound: np.ndarray, ms: int = 100):
    n = RATE * ms // 1000
    return [rtc.AudioFrame(sound[i:i + n].tobytes(), RATE, 1, n) for i in range(0, len(sound) - n + 1, n)]


def play(check: VoiceCheck, seed: int, words: str) -> bool:
    check.new_turn()
    check.says(words)
    sound = speech(seed)
    noise = np.random.default_rng().integers(-60, 60, len(sound))  # never exactly the same sound twice
    return any([check.is_stuck(f) for f in frames_of((sound + noise).astype(np.int16))])


def test_stuck_voice_is_the_old_sound_with_new_words():
    """On a real call she was heard saying "Haha, I'm doing great" four times, while the text went on normally."""
    check = VoiceCheck()
    assert not play(check, 1, "Haha, I'm doing great, thank you for asking!")
    assert not play(check, 2, "And any headache these days?")
    assert not play(check, 1, "Haha, I'm doing great, thank you!")  # she really says it again
    assert play(check, 2, "Ah-ah, a footballer already! You need some rest.")


async def test_stuck_voice_is_cut_off_and_replaced(checkin, monkeypatch):
    async def sound(*_):
        for frame in frames_of(speech(1)):
            yield frame

    monkeypatch.setattr(Agent.default, "realtime_audio_output_node", sound)
    _, f, replaced, events, _ = breaking(checkin)
    agent = CareLineAgent(checkin, "x", on_stuck_voice=f.on_stuck_voice)
    seconds = []
    for words in ("Haha, I'm doing great, thank you for asking!", "Ah-ah, a footballer already!"):
        await speak(agent, words)
        seconds.append(sum([x.duration async for x in agent.realtime_audio_output_node(None, None)]))
    await asyncio.sleep(0)
    assert seconds[0] > 2.8 and seconds[1] < 1.8  # and most of that is still waiting to be played
    assert events == ["AI's voice got stuck: a fresh one takes over the call"] and len(replaced) == 1


# --- the log ------------------------------------------------------------------------------------------


async def test_log_shows_heard_said_and_triggered_and_catches_bad_behaviour(checkin, tmp_path):
    s, log = FakeSession(), CallLog(checkin, tmp_path / "calls")
    log.attach(s)
    s.says("Thank you for telling me. I have recorded it.")
    s.hears("My nose dey bleed.")
    out = await checkin.record_symptoms([S("vaginal_bleeding", words="blood dey comot")])
    s.emit("function_tools_executed", function_calls=[NS(name="record_symptoms", arguments=json.dumps(
        {"problems": [{"code": "vaginal_bleeding", "words": "blood dey comot"}], "fine": ["fever"]}))],
        function_call_outputs=[NS(output=str(out), is_error=False)])
    log.close()
    text = log.path.read_text()
    assert "CALLER          My nose dey bleed." in text and 'vaginal bleeding: YES "blood dey comot"' in text
    assert "fever: no" in text and "BAD  No scripted or repeated lines" in text
    rows = log.transcript()
    assert [r["role"] for r in rows] == ["assistant", "user", "system", "system"]
    assert rows[3]["text"].startswith("Rules engine: RED. Alerts sent: clinic dashboard") and rows[0]["at"].endswith("+00:00")


async def test_log_shows_her_laughing_and_catches_it_at_the_wrong_time(checkin):
    s, log = FakeSession(), CallLog(checkin)
    log.attach(s)
    s.says("Hello, good morning! Is this Amaka?")
    s.hears("Yes, I'm fine. This baby kicks all night!")
    s.says("*laughs* Ah-ah, a footballer already! And any headache these days?")
    s.hears("No pain, no headache.")
    s.says("Yay! Ah, dizzy? Erm, and have you seen any blood in your pants?")
    ok = log.checks()
    assert log.entries[2]["text"].startswith("(laughs) Ah-ah")
    assert ok["Never laughs at pain or danger"][0] and ok["One question at a time"][0]
    assert ok["Shows feeling, like a person"][1] == "laughs in 2 and reacts (ah, oh, yay...) in 2 of 3 turns"
    s.hears("My belly is paining me since yesterday.")
    s.says("Haha! Since yesterday? And is it strong, or does it come and go?")
    assert not log.checks()["Never laughs at pain or danger"][0]


def test_log_notices_a_flat_voice(checkin):
    log = CallLog(checkin)
    for text in ("Good morning.", "Any headache?", "Okay. Any fever?", "Good. Any swelling?", "Okay. Any bleeding?"):
        log.add("said", text)
    assert not log.checks()["Shows feeling, like a person"][0]


async def test_log_file_is_off_unless_asked_for(checkin, monkeypatch):
    from careline_voice.config import Settings
    monkeypatch.delenv("CARELINE_CALL_LOGS", raising=False)
    assert Settings().call_logs is False and CallLog(checkin).path is None


# --- call settings from the admin portal ------------------------------------------------------------------------------

def test_a_clinic_can_switch_the_jokes_off(backend):
    amaka = backend.patients["p_amaka"]
    funny, calm = checkin_instructions(amaka), checkin_instructions(amaka, jokes=False)
    assert "You LAUGH" in funny and "You tease" in funny and NO_JOKES not in funny
    assert NO_JOKES in calm
    for gone in ("You LAUGH", "You tease", "Haha", "playful", "funny"):
        assert gone not in calm, gone
    assert "{" not in calm and "None" not in calm  # nothing was cut in half


def test_a_clinic_can_switch_the_small_sounds_off_but_not_one_moment(tmp_path):
    voice = tmp_path / "v"
    voice.mkdir()
    for name in ("breath-1", "cough-1", "sniff-1", "moment-1", "moment-2"):
        (voice / f"{name}.wav").write_bytes(b"")
    assert set(SmallSounds(None, "v", tmp_path).clips) == {"breath", "cough", "sniff", "moment"}
    assert set(SmallSounds(None, "v", tmp_path, human=False).clips) == {"moment"}
