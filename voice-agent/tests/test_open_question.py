"""The calls of 24 December, 15:14. "Is she at home right now? Okay, take care, bye!" was said to Chinedu in one breath, Amaka's answer was
talked over by the result of a tool, and whoever wanted to interrupt had to wait until she had finished."""

import asyncio
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from careline_voice import steady_voice
from careline_voice.agent import CareLineAgent, Problem
from careline_voice.backend import LocalBackend
from careline_voice.call_flow import leaves_a_question
from careline_voice.controller import CallController
from careline_voice.prompts import emergency_instructions, family_alert_instructions
from careline_voice.schema import CallType, SymptomReport
from test_asking_first import conversation, her  # noqa: F401
from test_steady_voice import call, says, sound

DATA = Path(__file__).resolve().parents[1] / "data" / "demo_patients.json"
AT_HOME = "Thank goodness. Please make sure she goes with someone straight to the health centre. Is she at home right now?"


@pytest.fixture
def him(tmp_path):
    b = LocalBackend(DATA, tmp_path)
    c = CallController(b, CallType.FAMILY_ALERT, b.patients["p_amaka"], call_id="c_his")
    return c, CareLineAgent(c, "x")


def she_asks(c, text):
    c.saying, c.answered = text, False


@pytest.mark.parametrize("text, waits", [
    (AT_HOME, True), ("Since when? And have you seen any bleeding at all?", True), ("Is she at home right now? Okay, take care. Bye bye!", True),
    ("Call us if anything changes, okay? Bye bye!", False), ("Okay, take care. Bye bye!", False), ("Thank you, that helps.", False),
    ("Alright? Bye bye.", False)])
def test_do_they_owe_her_an_answer(text, waits):
    assert leaves_a_question(text) is waits


async def test_she_does_not_say_goodbye_before_he_has_answered(him):
    c, agent = him
    she_asks(c, AT_HOME)
    out = await agent.finish_call(None, "He brings her.", coming=True)
    assert "NOT saved yet" in out and "listen" in out and not c.finished and c.holding
    c.answered, c.holding = True, False  # "Yes, she is at home."
    c.saying = "Good. Then we expect her. Bye bye!"
    out = await agent.finish_call(None, "He brings her.", coming=True)
    assert c.finished and "Saved" in out


async def test_the_call_does_end_when_he_never_answers(him):
    c, agent = him
    for _ in range(4):
        she_asks(c, AT_HOME)
        await agent.finish_call(None, "He brings her.", coming=True)
    assert c.finished


async def test_somebody_who_has_to_go_is_not_kept(him):
    c, agent = him
    she_asks(c, AT_HOME)
    await agent.finish_call(None, "He is driving.", reason="caller_must_go", coming=True)
    assert c.finished


async def test_a_result_waits_for_the_answer_and_is_told_after_it(her):  # noqa: F811
    s, f, events = conversation(her)
    agent = CareLineAgent(her.c, "x")
    s.says("Have you seen any bleeding at all?")
    she_asks(her.c, "Have you seen any bleeding at all?")
    out = await agent.record_symptoms(None, [Problem(code="convulsions", words="I had a fit")], [])
    assert out["level"] == "red" and out["say_to_patient"].startswith("You have just asked them something") and her.c.holding
    assert her.b.alerts, "the nurses know at once, whatever she is being asked"
    s.told.clear()
    s.hears("No, no bleeding.")
    assert not her.c.holding and her.c.news
    await asyncio.sleep(0.2)
    assert any("hospital" in t.lower() or "NOW" in t for t in s.told), s.told


async def test_what_she_says_while_she_should_listen_is_not_heard(him):
    c, agent = him

    async def frames():
        for _ in range(3):
            yield b"x"

    async def words():
        yield "Okay, take care. Bye bye!"
    c.holding = True
    assert [x async for x in agent.realtime_audio_output_node(frames(), None)] == []
    assert "".join([str(x) async for x in agent.transcription_node(words(), None)]) == ""


async def test_he_is_not_asked_where_she_is(him):
    c, agent = him
    out = await agent.get_help(None, can_go_now=True)
    assert c.family_coming is True and "Never ask them where she is" in out["say_to_patient"] and "how soon" in out["say_to_patient"]
    out = await agent.get_help(None, can_go_now=False)
    assert c.family_coming is False and "who else can take her" in out["say_to_patient"]


async def test_one_itchy_toe_is_not_swollen_legs(her):  # noqa: F811
    await her.c.record_symptoms([SymptomReport(code="swelling_legs_feet", present=True, confidence=0.9, patient_words="one of my toes, it itches")])
    assert not her.c.symptoms["swelling_legs_feet"].present
    assert any(k.startswith("other") and "toe" in r.patient_words for k, r in her.c.symptoms.items())
    await her.c.record_symptoms([SymptomReport(code="swelling_legs_feet", present=True, confidence=0.9, patient_words="my whole foot and the toes")])
    assert her.c.symptoms["swelling_legs_feet"].present


# --- whoever speaks over her gets the word -------------------------------------------------------------------------------

@pytest.fixture
def awake(monkeypatch):
    monkeypatch.setattr(steady_voice, "HELLO_FIRST", 0.0)


def speaks(s, after, seconds):
    loop = asyncio.get_running_loop()
    loop.call_later(after, s.caller, "speaking")
    loop.call_later(after + seconds, s.caller, "listening")


async def one_long_turn(s, voice, player):
    told = []

    def interrupt(force=False):
        told.append(force)
        voice.flush()
        voice.clear_buffer()
    s.interrupt = interrupt
    await says(voice, sound(*[.3, .15] * 12))  # five and a half seconds
    voice.all_here()
    voice.flush()
    return told


async def test_she_stops_when_somebody_speaks_over_her_though_google_heard_nothing(awake):
    s, player, voice = call()
    told = await one_long_turn(s, voice, player)
    speaks(s, 0.5, 2.0)
    await asyncio.wait_for(voice.wait_for_playout(), 8)
    assert told == [True] and voice.last.gave_way and 1.0 < player.turns[0].seconds < 2.6


async def test_mm_hm_does_not_stop_her(awake):
    s, player, voice = call()
    told = await one_long_turn(s, voice, player)
    speaks(s, 0.5, 0.5)
    speaks(s, 2.0, 0.4)
    await asyncio.wait_for(voice.wait_for_playout(), 8)
    assert not told and player.turns[0].seconds > 5


async def test_hello_as_they_pick_up_does_not_stop_her_first_words():
    s, player, voice = call()
    told = await one_long_turn(s, voice, player)
    speaks(s, 0.2, 1.5)
    await asyncio.wait_for(voice.wait_for_playout(), 8)
    assert not told


async def test_after_a_false_stop_she_is_harder_to_stop(awake):
    s, player, voice = call()
    voice.was_only_a_noise()
    told = await one_long_turn(s, voice, player)
    speaks(s, 0.5, 1.0)
    await asyncio.wait_for(voice.wait_for_playout(), 8)
    assert not told


def test_the_log_proves_that_she_can_be_interrupted(her, monkeypatch):  # noqa: F811
    from careline_voice import call_log
    log, now = her.log, NS(t=100.0)
    monkeypatch.setattr(call_log, "time", lambda: now.t)

    def at(t, who, old, new):
        now.t = t
        (log._on_agent if who == "she" else log._on_user)(NS(old_state=old, new_state=new, created_at=t))
    at(100, "she", "listening", "speaking")
    at(103, "they", "listening", "speaking")
    at(104, "she", "speaking", "listening")
    assert [e["text"] for e in log.entries if e["kind"] == "over"] == ["for 1.0s, then she stopped"]
    assert log.checks()["Stops when somebody speaks over her"][0]
    at(105, "they", "speaking", "listening")
    at(106, "she", "listening", "speaking")
    at(107, "they", "listening", "speaking")
    at(110, "they", "speaking", "listening")
    assert not log.checks()["Stops when somebody speaks over her"][0]


# --- somebody calls CareLine ---------------------------------------------------------------------------------------------

def test_the_script_for_somebody_who_calls_is_not_only_for_emergencies(her):  # noqa: F811
    p = her.c.patient
    text = emergency_instructions(p)
    assert "Somebody is calling YOU" in text and "IF IT IS NO EMERGENCY" in text and "Is this Amaka?" in text
    assert "{name}" not in emergency_instructions(None)
    assert "never ask them where she is" in family_alert_instructions(p.emergency_contact, p, "danger signs", signs=[], go_to=None, she_is_at="")


async def test_a_question_about_her_visit_is_a_finished_call(tmp_path):
    b = LocalBackend(DATA, tmp_path)
    c = CallController(b, CallType.EMERGENCY, b.patients["p_amaka"], call_id="c_in")
    agent = CareLineAgent(c, "x")
    c.saying = "Your next visit is on Monday. Bye bye!"
    await agent.finish_call(None, "She asked when her next visit is.")
    assert c.finished
    report = await c.finish([])
    assert report.outcome == "completed" and "next visit" in report.summary


