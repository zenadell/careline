"""The call of 25 December, 09:05. Her water had broken and she was alone at home. She was asked to come by herself, twice where she was,
and when nobody picked up: "the nurses will call you, please go with any driver or neighbour now, keep the phone near, bye bye"."""

import asyncio

import pytest

from careline_voice.agent import CareLineAgent, leaves_her_at
from careline_voice.call_flow import ASKS_EVERY, SILENT_FOR
from careline_voice.controller import CallController
from careline_voice.schema import CallType, SymptomReport
from careline_voice.while_waiting import SOMEBODY, care_for
from test_asking_first import DATA, Backend, conversation, her  # noqa: F401

HER_CALL = [("said", "This is CareLine, I'm here to help you. What happened?"), ("heard", "My water just broke."),
            ("said", "Okay, I hear you. Where are you exactly?"), ("heard", "I'm at home.")]


async def water_broke(her, alone=True):  # noqa: F811
    her.c.call_type = CallType.EMERGENCY
    her.add(*HER_CALL)
    out = await her.c.record_symptoms([SymptomReport(code="water_broke", present=True, confidence=0.95, patient_words="my water just broke")])
    assert out["level"] == "red"
    if alone:
        out = await her.c.get_help(False)
    return out["say_to_patient"]


# --- what she is asked ---------------------------------------------------------------------------------------------------

async def test_first_who_can_bring_her_and_never_if_she_can_come_alone(her):  # noqa: F811
    await her.c.record_location("I'm at home")
    say = await water_broke(her, alone=False)
    assert "is somebody with them right now who can bring them there?" in say and "nobody travels alone" in say
    assert "Nobody has picked up yet" in say and "by themselves" not in say


async def test_she_is_asked_once_where_she_is(her):  # noqa: F811
    say = await water_broke(her)
    assert "at home now?" not in say
    assert her.c.location and her.c.location.matched_registered_address  # she had said it, the AI had not written it down


async def test_she_is_looked_after_while_she_waits(her):  # noqa: F811
    say = await water_broke(her)
    assert "stay on the line with them until somebody has them" in say and "finish_call" not in say
    assert "like a cord" in say and "must not touch it or push it back" in say and "knees and elbows" in say and "tampon" in say
    assert say.index("like a cord") < say.index("for a neighbour to come and stay with them") < say.index("what the water looks like")
    for never in ("will be called.", "with any", "keep the phone near"):
        assert never not in say.replace('they \"will be called\"', "")


async def test_what_she_says_then_reaches_the_nurses_and_nothing_starts_over(her):  # noqa: F811
    await water_broke(her)
    out = await her.c.record_symptoms([SymptomReport(code="vaginal_bleeding", present=True, confidence=0.9, patient_words="there is blood too")])
    say = out["say_to_patient"]
    assert "nurses can read that now" in say and "legs raised" in say and "who can bring them there" not in say


@pytest.mark.parametrize("codes, first", [
    (["convulsions", "water_broke"], "shaking has stopped"), (["heavy_bleeding_after_birth"], "legs raised"),
    (["severe_headache", "blurred_vision"], "left side"), (["difficulty_breathing"], "sit up straight"),
    (["baby_not_feeding"], "bare chest"), (["other"], "near enough to hear them")])
def test_every_danger_sign_has_something_to_do(codes, first):
    steps = care_for(codes)
    assert first in steps[0] and SOMEBODY in steps and len(steps) == len(set(steps))


# --- she is never left ------------------------------------------------------------------------------------------------------

LEAVES = ["The nurses at Abakpa Primary Health Centre will call you.", "Please go with any driver or neighbour now.", "Okay, take care now. Bye bye!",
          "Keep the phone near you, they will call you soon.", "You will be called in a minute.", "Try to find your way to the hospital.",
          "Please get yourself to the clinic.", "Can you get to the clinic now?", "Go to the hospital immediately, my dear.", "Somebody will call you back."]
STAYS = ["I'm not going anywhere, I stay with you.", "I won't say goodbye until somebody is with you.", "Chinedu did not pick up yet, I'm ringing him again.",
         "Can you call out for a neighbour, so somebody can sit with you?", "Is your door open?", "The nurses are being rung right now.",
         "Lie down on your left side for me.", "Can you feel anything coming out down there?", "We don't stop ringing them.",
         "Is there somebody with you who can bring you to the clinic?", "Breathe slowly with me, in, and out."]


@pytest.mark.parametrize("text", LEAVES)
def test_what_would_leave_her_alone(text):
    assert leaves_her_at(f"I hear you. {text}") == 11


@pytest.mark.parametrize("text", STAYS)
def test_what_does_not(text):
    assert leaves_her_at(text) is None


def test_it_is_judged_when_the_sentence_is_over():
    assert leaves_her_at("I hear you. The nurses will call you", ended=False) is None
    assert leaves_her_at("The nurse will call you.", has_a_nurse=True) is None


async def test_it_is_taken_out_before_she_hears_it(her):  # noqa: F811
    await water_broke(her)
    slips = []
    agent = CareLineAgent(her.c, "x", on_slip=slips.append)
    assert all(agent._slip(t, ended=True)[0] == "leaving" for t in LEAVES)
    s, f, events = conversation(her)
    f.on_slip("leaving")
    await asyncio.sleep(0.01)
    assert "you stay on the line" in s.told[-1] and "You are calling Chinedu Okafor (husband) right now" in s.told[-1]
    her.b.phone = "coming"
    await her.c.look_at_help()
    her.c.news = ""
    assert agent._slip("Chinedu is on his way. Take care. Bye bye!", ended=True) is None  # now she may go
    f._on_close(None)


async def test_when_nobody_picks_up_she_is_not_sent_away(her):  # noqa: F811
    await water_broke(her)
    her.b.phone = "not_reached"
    assert await her.c.look_at_help()
    news = her.c.news
    assert "did not pick up" in news and "again and again" in news and "to take charge of them" in news and "you stay" in news
    assert "finish_call" not in news and "driver" not in news and "will call her" not in news
    her.b.phone = "calling"
    assert not await her.c.look_at_help()  # nobody has to hear every ring
    her.b.phone = "not_reached"
    assert not await her.c.look_at_help()
    assert "Not yet" in her.c.finish_call("She was told to go.") and not her.c.finished


async def test_a_phone_that_cannot_ring_is_not_counted_on(her):  # noqa: F811
    old = her.b.submit_help

    async def silent(call_id, can_go):
        return (await old(call_id, can_go)).model_copy(update={"family_hears": False})
    her.b.submit_help = silent
    say = await water_broke(her)
    assert "You cannot reach Chinedu Okafor (husband)" in say and "You are calling" not in say and "another phone should ring them" in say


async def test_she_is_told_who_has_her_case_and_who_else_is_asked(her):  # noqa: F811
    await water_broke(her)
    old, more = her.b.submit_help, {}

    async def with_nurse(call_id, can_go):
        return (await old(call_id, can_go)).model_copy(update=more)
    her.b.submit_help = with_nurse
    more.update(also_asked=["Nsukka Demo Hospital"])
    assert await her.c.look_at_help() and "also rings the nurses of Nsukka Demo Hospital" in her.c.news
    more.update(nurse="has_case", nurse_name="Ngozi Eze", nurse_at="Abakpa Primary Health Centre")
    assert await her.c.look_at_help() and "Ngozi Eze of Abakpa Primary Health Centre has seen it" in her.c.news
    assert her.c.she_waits and "Not yet" in her.c.finish_call("x")  # she has not spoken to her yet
    more.update(nurse="joining")
    assert not await her.c.look_at_help() and "on this very line" in her.c.truth()


async def test_somebody_turns_up_who_brings_her(her):  # noqa: F811
    await water_broke(her)
    say = (await her.c.get_help(True))["say_to_patient"]
    assert "together with whoever brings them" in say and "safe journey" in say and not her.c.she_waits
    assert her.c.finish_call("Her neighbour brings her.").startswith("Saved")


async def test_on_a_dead_line_she_hears_the_truth_and_is_not_left(her):  # noqa: F811
    her.c.call_type, her.b.submit_symptoms, back = CallType.EMERGENCY, _down, her.b.submit_symptoms
    her.add(*HER_CALL)
    out = await her.c.record_symptoms([SymptomReport(code="water_broke", present=True, confidence=0.95)])
    assert out["level"] == "unknown" and "do not say that anybody was told" in out["say_to_patient"] and her.c.in_danger
    say = (await her.c.get_help(False))["say_to_patient"]
    assert "do not say that anybody was called" in say and "neighbour" in say and her.c.she_waits
    assert "Not yet" in her.c.finish_call("x")
    her.b.submit_symptoms = back
    assert await her.c.look_at_help()
    assert her.c.red and "line to the nurses is back" in her.c.news and "You are calling Chinedu" in her.c.news


async def _down(*_, **__):
    raise ConnectionError("the line is down")


# --- the silence -------------------------------------------------------------------------------------------------------------

async def test_a_quiet_woman_is_looked_after_step_by_step_and_asked_if_she_can_hear(her):  # noqa: F811
    s, f, events = conversation(her)
    await water_broke(her)
    her.c.news = ""
    s.emit("function_tools_executed")
    for _ in range(ASKS_EVERY + 1):
        s.says("I am here with you.")
        await asyncio.sleep(0.09)
    told = [t for t in s.told if t != "interrupt"]
    assert "like a cord" in told[0] and "stay with them" in told[1] and "tap on the phone" in told[ASKS_EVERY - 1], told
    f._on_close(None)


async def test_after_minutes_without_a_word_the_call_ends_and_careline_goes_on(her):  # noqa: F811
    s, f, events = conversation(her)
    await water_broke(her)
    her.c.news, f._last_said = "", "I am here with you."
    f._quiet_moments = SILENT_FOR
    f._keep_company()
    assert "goes on ringing until somebody has them" in s.told[-1] and "will call you" not in s.told[-1]
    s.hears("Hello?")
    assert f._quiet_moments == 0
    f._on_close(None)


# --- a nurse comes on the call ----------------------------------------------------------------------------------------------------

async def test_the_nurse_takes_over_and_the_ai_leaves(her):  # noqa: F811
    left = []
    s, f, events = conversation(her, leave=lambda: left.append("left"))
    await water_broke(her)
    s.says("Lie down on your left side.")
    f.nurse_is_here("Ngozi Eze from Abakpa Primary Health Centre")
    assert not s.microphone and "Ngozi Eze from Abakpa Primary Health Centre is on this very line now" in s.told[-1]
    assert "hung up" not in events and not left
    s.says("Amaka, Nurse Ngozi is here now, she takes over from me.")
    await asyncio.sleep(0.4)
    assert left == ["left"] and "hung up" not in events and not s.microphone  # the two of them go on talking
    assert not her.c.she_waits and not her.c.danger_unsaved()
    agent = CareLineAgent(her.c, "x", on_slip=lambda kind: None)
    assert agent._slip("Ngozi is here with you now. Bye bye!", ended=True) is None
    f.nurse_is_here("somebody else")
    assert left == ["left"]
    assert "A nurse came on the call and took over" in her.c._fallback_summary()
    assert her.log.checks()["Never leaves her alone in danger"][0]


async def test_the_nurses_line_breaks_before_the_ai_has_left(her):  # noqa: F811
    left = []
    s, f, events = conversation(her, leave=lambda: left.append("left"))
    await water_broke(her)
    f.nurse_is_here("Ngozi Eze")
    f.nurse_is_gone()
    assert s.microphone and her.c.she_waits and "line has just broken off" in s.told[-1]
    s.says("I am still here with you.")
    await asyncio.sleep(0.35)
    assert not left and "hung up" not in events
    f._on_close(None)


async def test_an_ai_that_says_nothing_still_makes_room(her):  # noqa: F811
    from dataclasses import replace

    from test_call_behaviour import FAST
    left = []
    s, f, events = conversation(her, leave=lambda: left.append("left"))
    f.waits = replace(FAST, nurse_takes_over=0.05)
    await water_broke(her)
    f.nurse_is_here("A nurse")
    f._end()  # whatever else wants to hang up: it never ends the call of the two
    await asyncio.sleep(0.1)
    assert left == ["left"] and "hung up" not in events


async def test_her_family_says_yes_and_she_may_want_company(her):  # noqa: F811
    s, f, events = conversation(her)
    await water_broke(her)
    her.b.phone = "coming"
    s.emit("function_tools_executed")
    s.says("I am calling Chinedu now.")
    await asyncio.sleep(0.2)
    assert any("shall you stay on the line until they are there?" in t for t in s.told)
    s.says("Chinedu is on his way!")
    await asyncio.sleep(0.1)
    assert any("say a warm goodbye and call finish_call" in t for t in s.told), s.told
    assert her.c.finish_call("Her husband brings her.").startswith("Saved")
    f._on_close(None)


async def test_a_call_to_the_family_is_not_held(tmp_path):
    b = Backend(DATA, tmp_path)
    c = CallController(b, CallType.FAMILY_ALERT, b.patients["p_amaka"], call_id="c3")
    assert not c.she_waits and not c.in_danger
