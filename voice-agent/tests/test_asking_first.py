"""The call of 24 December, 13:45. She said that her eyes were blurry and her head ached "a little bit", and was sent to the hospital
in the middle of the next question. Then she heard "Chinedu is coming", while his phone was only ringing, and nobody picked up."""

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from careline_voice.agent import CareLineAgent, says_they_come_at
from careline_voice.backend import LocalBackend
from careline_voice.call_flow import CallFlow
from careline_voice.call_log import CallLog
from careline_voice.controller import ANSWERS_BEFORE_DECIDING, CallController
from careline_voice.notes import HowBad, how_bad, take_notes
from careline_voice.prompts import checkin_questions
from careline_voice.schema import CallType, SymptomReport
from test_call_behaviour import FAST, FakeSession, her_voice, speak

DATA = Path(__file__).resolve().parents[1] / "data" / "demo_patients.json"
HIS_CALL = [
    ("said", "Oh, I'm good, I'm good! Thank you! That's music to my ears! Let's check the rest. Any headache today?"),
    ("said", "Hello? Can you hear me?"),
    ("heard", "Yes, I can hear you. I said I was feeling a little bit dizzy before and now I'm feeling a little bit of headache on my forehead."),
    ("said", "Ah, sorry about that! Has the dizziness passed now, or is that headache strong?"),
    ("heard", "Yeah, the headache is strong but the dizziness is past now, yeah."),
    ("said", "Eiya, sorry. Okay, and your eyes, are they clear, or is anything blurry?"),
    ("heard", "Yeah, yesterday I noticed that my eyes are getting a little bit blurred, but it stopped at night and I noticed it again this "
              "morning, so I wasn't sure."),
]


class Backend(LocalBackend):
    """Her husband's phone does what `phone` says."""

    phone = "calling"

    async def submit_help(self, call_id, can_go):
        out = await super().submit_help(call_id, can_go)
        self.cannot = getattr(self, "cannot", False) or can_go is False
        return out.model_copy(update={"family_state": self.phone if self.cannot else "waiting", "family_name": "Chinedu Okafor (husband)"})


@pytest.fixture
def her(tmp_path):
    b = Backend(DATA, tmp_path)
    c = CallController(b, CallType.CHECKIN, b.patients["p_amaka"])
    log = CallLog(c)
    log.path = None

    def add(*talk):
        for kind, text in talk:
            log.add(kind, text)
            if kind == "heard":
                c.heard.append(text)
    return NS(c=c, b=b, log=log, add=add)


def conversation(her, **more):
    s, events = FakeSession(), []
    s.on("conversation_item_added", lambda ev: her.log.add("said" if ev.item.role == "assistant" else "heard", ev.item.text_content))
    f = CallFlow(s, her.c, lambda: events.append("hung up"), lambda kind, text: events.append(text), FAST, **more)
    f.voice = her_voice()
    return s, f, events


# --- first she is asked ----------------------------------------------------------------------------------------------------

async def test_the_call_of_24_december_again(her):
    her.add(*HIS_CALL)
    assert her.c.danger_unsaved()
    say = await her.c.save_notes()
    assert her.c.undecided and not her.b.alerts and her.c.triage is None  # nobody is told or rung, and she is sent nowhere
    assert "Nothing is decided yet" in say and "blurry right now" in say and "NOW" not in say
    assert "how strong the headache is" not in say  # she has said that
    her.add(("said", "And right now, as we talk, is your head still paining you?"), ("heard", "Yes, it's still paining me."),
            ("said", "And your eyes, are they blurry right now too?"), ("heard", "Yes, a little."),
            ("said", "Any swelling in your face or your hands?"), ("heard", "No, no swelling."))
    say = await her.c.save_notes()
    assert her.c.red and her.b.alerts and "NOW" in say and not her.c.undecided
    s = her.c.symptoms
    assert (s["severe_headache"].strong, s["severe_headache"].still_there, s["blurred_vision"].since) == (True, True, "yesterday")


async def test_minor_stuff_is_for_the_nurse_and_nobody_is_rung(her):
    her.add(("said", "Any headache?"), ("heard", "Yes, a headache."), ("said", "Are your eyes clear?"), ("heard", "No, they are blurry."))
    await her.c.save_notes()
    assert her.c.undecided
    her.add(("said", "How strong is that headache, can you still do your work with it?"), ("heard", "Yes, it's only small."),
            ("said", "And are your eyes blurry right now?"), ("heard", "No, it has passed."),
            ("said", "Any swelling in your face or your hands?"), ("heard", "No."))
    await her.c.save_notes()
    assert her.c.triage.level.value == "amber" and not her.b.alerts and "today" in her.c.triage.advice


@pytest.mark.parametrize("code", ["vaginal_bleeding", "convulsions", "fainting", "no_fetal_movement", "water_broke", "difficulty_breathing"])
async def test_what_cannot_wait_is_not_asked_about(her, code):
    out = await her.c.record_symptoms([SymptomReport(code=code, present=True, confidence=0.9)])
    assert out["level"] == "red" and her.b.alerts


async def test_she_is_not_asked_for_ever(her):
    her.add(*HIS_CALL)
    await her.c.save_notes()
    her.add(*[("heard", "What do you mean?")] * ANSWERS_BEFORE_DECIDING)
    assert her.c.danger_unsaved()
    await her.c.save_notes()
    assert her.c.red  # what is not known counts as the worse


async def test_she_hangs_up_or_has_to_go_while_she_is_being_asked(her, tmp_path):
    her.add(*HIS_CALL)
    await her.c.save_notes()
    out = await her.c.record_and_finish([], "Headache.", "caller_must_go", 10)
    assert out["say_to_patient"].startswith("Not yet") and "danger sign" in out["say_to_patient"] and her.c.red

    c = CallController(her.b, CallType.CHECKIN, her.b.patients["p_amaka"], call_id="c9")
    c.talk = lambda: HIS_CALL
    await c.save_notes()
    report = await c.finish()
    assert report.triage.level.value == "red" and report.outcome == "completed"


async def test_the_ai_cannot_end_the_call_before_it_is_decided(her):
    her.add(*HIS_CALL)
    await her.c.save_notes()
    assert her.c.finish_call("Headache.").startswith("Not yet. Nothing is decided yet")
    assert not her.c.finished and not her.c.all_said()


async def test_asking_about_her_tablets_can_wait(her):
    her.add(*HIS_CALL)
    await her.c.save_notes()
    for on_it in ("Is it there right now?", "And any swelling in your face?", "Can you still do your work with it?", "Who is with you?"):
        assert not her.c.wanders_off(on_it), on_it
    assert her.c.wanders_off("Okay. And are you taking your tablets?") and her.c.wanders_off("And is the baby kicking well?")


def talk(*lines):
    return [(("said", "heard")[i % 2], t) for i, t in enumerate(lines)]


@pytest.mark.parametrize("lines, code, strong, still_there, since", [
    (["Any headache?", "Yes, a bad one.", "Is it still paining you right now?", "Yes.", "Can you still do your work with it?", "No, I lay down."],
     "severe_headache", True, True, ""),
    (["Any headache?", "Yes.", "Is it strong?", "No, not really.", "Has it gone now?", "Yes, it has gone."], "severe_headache", False, False, ""),
    (["Any headache?", "Yes, small one.", "Since when?", "Since yesterday evening."], "severe_headache", False, None, "Since yesterday evening"),
    (["Are your eyes clear, or blurry?", "Blurry.", "Are they blurry right now, as we talk?", "No, not now."], "blurred_vision", None, False, ""),
    (["Any headache?", "It hasn't gone for three days.", "And any fever?", "Yes, it's strong."], "severe_headache", None, True, "for three days"),
    (["Any strong belly pain?", "Yes, too much, I can't even stand."], "severe_abdominal_pain", True, None, ""),
    (["Any headache?", "E dey pain me well well since morning."], "severe_headache", True, None, "since morning"),
    (["Any headache?", "Yes.", "Has it passed, or is it still strong?", "Yes."], "severe_headache", None, None, None),  # nobody knows
])
def test_how_bad_it_is(lines, code, strong, still_there, since):
    h = how_bad(talk(*lines)).get(code)
    assert h == (None if since is None else HowBad(strong, still_there, since))


async def test_a_noise_is_no_symptom(her):
    """"First round", from somebody next to her, was reported to the nurse as swelling."""
    notes = take_notes([*HIS_CALL, ("said", "And your face, hands, or legs, do you notice any swelling there?"), ("heard", "first round")],
                       checkin_questions(her.c.patient))
    assert "swelling_face_hands" not in {p.code for p in notes.problems} | set(notes.fine)
    for real in ("Small small.", "My feet.", "Yes.", "I don't know"):
        notes = take_notes(talk("Any swelling in your face, hands or legs?", real), checkin_questions(her.c.patient))
        assert notes.problems, real


# --- nobody's sentence is broken off -----------------------------------------------------------------------------------------

async def test_a_danger_sign_is_saved_without_breaking_into_the_talk(her):
    s, f, events = conversation(her)
    s.says("Any headache?")
    s.hears("Yes, and I fainted this morning.")
    s.emit("agent_state_changed", old_state="listening", new_state="speaking")  # she is asking her next question
    await asyncio.sleep(0.06)
    assert her.c.red and her.b.alerts  # the nurses know
    assert s.told == []  # and nobody was interrupted
    assert "NOW" in her.c.news


async def test_the_next_turn_begins_with_the_news_before_a_word_of_it_is_heard(her, monkeypatch):
    told, gone = [], []
    monkeypatch.setattr(CareLineAgent, "steady", NS(is_heard=False, take_back=lambda s: gone.append(s) or True, new_turn=lambda: None,
                                                   says=lambda *a: None, all_here=lambda: None))
    agent = CareLineAgent(her.c, "x", on_slip=told.append)
    her.c.news = "They must go to the hospital now."
    assert await speak(agent, "Okay, and are you taking your tablets?") == ""
    assert told == ["news"] and gone == [0.0] and agent._slips == 0


async def test_a_sentence_she_has_begun_is_finished_first(her, monkeypatch):
    told = []
    monkeypatch.setattr(CareLineAgent, "steady", NS(is_heard=True, take_back=lambda s: False, new_turn=lambda: None,
                                                   says=lambda *a: None, all_here=lambda: None))
    agent = CareLineAgent(her.c, "x", on_slip=told.append)
    her.c.news = "They must go to the hospital now."
    assert await speak(agent, "And your face, any swelling there?") == "And your face, any swelling there?"
    assert told == [] and her.c.news  # it is told in the next turn


async def test_the_news_is_told_in_a_quiet_moment(her):
    s, f, events = conversation(her)
    her.c.news = "They must go to the hospital now."
    s.says("Any swelling in your face?")
    await asyncio.sleep(0.03)
    assert s.told == []  # she may be thinking about her answer
    await asyncio.sleep(0.05)
    assert len(s.told) == 1 and "hospital now" in s.told[0] and her.c.news == ""


async def test_with_her_answer_she_first_gets_a_reaction(her):
    s, f, events = conversation(her)
    s.says("Any swelling in your face?")
    s.hears("Yes, since this morning.")
    f._she_stopped = f._ai_stopped + 1
    her.c.news = "They must go to the hospital now."
    f.on_slip("news")
    await asyncio.sleep(0.01)
    assert s.told[0] == "interrupt" and s.told[1].startswith("They have just answered you. React to that first") and "hospital now" in s.told[1]


async def test_what_she_was_saying_is_picked_up_again_after_an_interruption(her):
    s, f, events = conversation(her)
    f.voice = her_voice(last=NS(whole=False, gave_way=True))
    her.c.saying = "Eiya, three days already? And your face or your hands, do you see any swelling there?"
    s.emit("agent_state_changed", old_state="listening", new_state="speaking")
    s.emit("user_state_changed", old_state="listening", new_state="speaking")
    s.emit("conversation_item_added", item=NS(role="assistant", text_content="Eiya, three days already? And your", interrupted=True))
    assert 'they have NOT heard this: "face or your hands, do you see any swelling there?"' in her.c.news
    s.emit("agent_state_changed", old_state="speaking", new_state="listening")
    s.emit("user_state_changed", old_state="speaking", new_state="listening")
    s.emit("conversation_item_added", item=NS(role="user", text_content="Is that bad?", interrupted=False))
    await asyncio.sleep(0.06)
    assert "First answer what they have just said" in s.told[-1]


async def test_a_noise_made_her_stop_and_she_goes_on(her):
    s, f, events = conversation(her)
    noises = []
    f.voice = her_voice(last=NS(whole=False, gave_way=True), was_only_a_noise=lambda: noises.append(1))
    her.c.saying = "Eiya, three days already? And your face or your hands, do you see any swelling there?"
    s.emit("agent_state_changed", old_state="listening", new_state="speaking")
    s.emit("user_state_changed", old_state="listening", new_state="speaking")
    s.emit("conversation_item_added", item=NS(role="assistant", text_content="Eiya, three days already? And your", interrupted=True))
    s.emit("agent_state_changed", old_state="speaking", new_state="listening")
    s.emit("user_state_changed", old_state="speaking", new_state="listening")
    await asyncio.sleep(0.06)
    assert "no words came through" in s.told[-1] and "do you see any swelling there" in s.told[-1] and noises == [1]


async def test_an_ended_sentence_is_not_said_twice(her):
    s, f, events = conversation(her)
    her.c.saying = "Any swelling there?"
    s.emit("conversation_item_added", item=NS(role="assistant", text_content="Any swelling", interrupted=True))  # all of it was heard
    assert her.c.news == ""


async def test_it_comes_back_to_her_headache_when_the_ai_wanders_off(her):
    s, f, events = conversation(her)
    her.add(*HIS_CALL)
    await her.c.save_notes()
    s.says("Okay. And are you taking your tablets?")
    assert "Stay with this complaint" in her.c.news


# --- only what is true about her husband -------------------------------------------------------------------------------------

async def in_danger(her):
    await her.c.record_symptoms([SymptomReport(code="fainting", present=True, confidence=0.9)])
    return await her.c.get_help(False)


COMING = ["You are not alone, Chinedu is coming to take you to Abakpa Primary Health Centre right now.",
          "Just rest now, and keep your phone close until Chinedu arrives.", "Your husband is on his way.", "He will bring you there now.",
          "The nurses are coming.", "They're already on the way."]
NOT_YET = ["I'm calling Chinedu now, to ask him to come and bring you.", "Is he coming home soon?", "If he can come, he will take you.",
           "Are you coming by yourself?", "Nobody is coming yet.", "Do you feel that the baby is coming?", "I'm ringing him right now.",
           "Stay near your phone."]


def test_what_counts_as_saying_that_somebody_comes():
    assert all(says_they_come_at(t) is not None for t in COMING), [t for t in COMING if says_they_come_at(t) is None]
    assert not any(says_they_come_at(t) is not None for t in NOT_YET), [t for t in NOT_YET if says_they_come_at(t) is not None]


async def test_nobody_is_said_to_be_coming_before_they_said_yes(her):
    out = await in_danger(her)
    assert "Nobody has picked up yet" in out["say_to_patient"] and "Do not say goodbye yet" in out["say_to_patient"]
    agent = CareLineAgent(her.c, "x", on_slip=lambda kind: None)
    for t in COMING:
        assert agent._slip(t, ended=True)[0] == "not_coming", t
    s, f, events = conversation(her)
    f.on_slip("not_coming")
    await asyncio.sleep(0.01)
    assert "you are calling Chinedu Okafor (husband) right now" in s.told[-1]
    her.c.help = her.c.help.model_copy(update={"family_state": "coming"})
    assert all(agent._slip(t, ended=True) is None for t in COMING)


async def test_the_ai_cannot_write_down_that_he_comes(her):
    await in_danger(her)
    await her.c.record_and_finish([], "x", "caller_must_go", None, coming=True)
    assert her.c.build_report().family_coming is None  # only a call to him can say that


@pytest.mark.parametrize("state, words", [
    ("talking", "has just picked up"), ("coming", "has just said yes"), ("not_reached", "did not pick up"), ("cannot", "cannot come")])
async def test_she_hears_what_becomes_of_the_call_to_him(her, state, words):
    s, f, events = conversation(her)
    await in_danger(her)
    s.emit("function_tools_executed")
    s.says("I'm calling Chinedu now. Who is near you?")
    s.hears("Only my daughter.")
    s.says("Okay. Stay close to her.")
    her.b.phone = state
    await asyncio.sleep(0.08)
    assert any(words in t for t in s.told), s.told
    assert "take charge" in " ".join(s.told) or state in ("talking", "coming")
    f._on_close(None)


async def test_she_is_not_left_alone_while_it_rings(her):
    await in_danger(her)
    assert "Do not say goodbye yet" in her.c.finish_call("x") and not her.c.finished
    her.c._ringing_since -= 100  # nobody picked up for so long
    assert her.c.finish_call("x").startswith("Saved") and "not alone" in " ".join(her.c.finish_call("x").split())


async def test_a_yes_from_her_husband_reaches_her_while_he_is_still_talking(her, tmp_path):
    said = []

    class B(Backend):
        async def submit_family(self, call_id, coming):
            said.append(coming)
    b = B(DATA, tmp_path)
    c = CallController(b, CallType.FAMILY_ALERT, b.patients["p_amaka"], call_id="his")
    c.talk = lambda: [("said", "Can you go and take her there now?"), ("heard", "Yes! I'm leaving now.")]
    assert c.danger_unsaved()
    await c.save_notes()
    await c.save_notes()
    assert said == [True] and not c.danger_unsaved()
    c.talk = lambda: [("said", "Can you go and take her there now?"), ("heard", "I can't, I'm in Lagos.")]
    other = CallController(b, CallType.FAMILY_ALERT, b.patients["p_amaka"], call_id="his2")
    other.talk = c.talk
    assert not other.danger_unsaved()  # perhaps his brother can: that is only known at the end


def test_the_log_shows_a_promise_that_was_not_true(her):
    her.log.add("result", "{'level': 'red'}")
    her.log.add("said", COMING[0])
    ok, what = her.log.checks()["Never says that somebody is coming before they said yes"]
    assert not ok and "Chinedu" in what
    assert re.search("asks more", " ".join(t["text"] for t in (her.log.add("result", "{'level': 'undecided'}"), her.log.transcript())[1]))
