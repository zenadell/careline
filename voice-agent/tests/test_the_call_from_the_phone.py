"""The call of 24 December, 18:01, the first one that was started from a phone. The nurses read that she had no bleeding, no fever and
no belly pain, and nobody had asked her. "I'm too weak to move" became "the baby moves less". She was told "take care now" five seconds
after her husband had picked up, and never heard that his brother was on his way. And his call raised a second alert."""

import asyncio

import pytest

from careline_voice.controller import KEPT_WAITING, CallController
from careline_voice.notes import take_notes
from careline_voice.prompts import checkin_questions
from careline_voice.schema import CallType, Language, SymptomReport
from test_asking_first import DATA, Backend, conversation, her  # noqa: F401

WHAT_SHE_SAID = [
    ("said", "Oh no, not sleeping properly? Eiya. Let me see... do you have any headache these days?"),
    ("heard", "I had a terrible headache yesterday night, but it's now reduced because I got enough sleep and stuff."),
    ("said", "Oh, since last night? Eiya, sorry about that! Is it completely gone now, or do you still feel it a bit?"),
    ("heard", "I still feel it a bit, though."),
    ("said", "Hmm, I understand. Let me see... now, tell me, are your eyes clear, or do you notice any blurriness?"),
    ("heard", "Yeah, now that you said about that, I noticed my eyes were blurred yesterday."),
    ("said", "Eiya, sorry. And right now, as we talk, can you see clearly, or is it still blurry?"),
    ("heard", "It's still a little bit blurry."),
    ("said", "Hmm... okay, okay. Let me see... can you still do your daily things with it, or does it stop you?"),
    ("heard", "I mean, it's getting me weak and tired."),
    ("said", "Okay, and since when did your eyes start to blur like that?"),
    ("heard", "Like about 3 days ago."),
]
NEVER_ASKED = ["swelling_face_hands", "swelling_legs_feet", "vaginal_bleeding", "fever", "severe_abdominal_pain", "reduced_fetal_movement",
               "no_fetal_movement", "missed_medicine"]


def yes(code, words="", **more):
    return SymptomReport(code=code, present=True, confidence=0.9, patient_words=words, **more)


def no(*codes):
    return [SymptomReport(code=c, present=False, confidence=0.9) for c in codes]


# --- only what she was asked is her answer ---------------------------------------------------------------------------------

async def test_nothing_is_written_down_that_nobody_asked(her):  # noqa: F811
    her.add(*WHAT_SHE_SAID)
    out = await her.c.record_symptoms([yes("severe_headache", "still feel it a bit", strong=True, still_there=True),
                                       yes("blurred_vision", "eyes were blurred", strong=True, still_there=True, since="3 days ago"),
                                       *no(*NEVER_ASKED)])
    assert not set(NEVER_ASKED) & set(her.c.symptoms)
    assert out["not_saved_you_never_asked"] == NEVER_ASKED
    assert out["level"] == "undecided" and any("swelling" in q for q in out["ask_first"])  # so now it is really asked
    her.add(("said", "And your face or your hands, are they swollen?"), ("heard", "No, not at all."))
    out = await her.c.record_symptoms(no("swelling_face_hands"))
    assert out["level"] == "red" and "not_saved_you_never_asked" not in out
    assert [r.code for r in her.c.build_report().symptoms if not r.present] == ["swelling_face_hands"]


async def test_what_she_was_asked_is_believed(her):  # noqa: F811
    for q in checkin_questions(her.c.patient):
        her.add(("said", f"Okay. {q.english}"), ("heard", "Hmm, you know how it is."))  # the code cannot tell, the AI can
    out = await her.c.record_symptoms(no(*NEVER_ASKED, "severe_headache", "blurred_vision"))
    assert "not_saved_you_never_asked" not in out and not her.c.not_asked_yet()


async def test_it_does_not_ask_for_ever_when_the_code_does_not_know_the_words(her):  # noqa: F811
    her.add(("said", "Any headache?"), ("heard", "No."), ("said", "Do you feel feverish?"), ("heard", "No."),
            ("said", "Is your water supply okay these days?"), ("heard", "Yes."))
    out = await her.c.record_symptoms(no("severe_headache", "missed_medicine", "vaginal_bleeding"))
    assert out["not_saved_you_never_asked"] == ["missed_medicine", "vaginal_bleeding"]
    her.add(("said", "Are you taking the pills we gave you?"), ("heard", "Every day."))  # no word that the code knows
    out = await her.c.record_symptoms(no("missed_medicine", "vaginal_bleeding"))
    assert out["not_saved_you_never_asked"] == ["vaginal_bleeding"] and "missed_medicine" in her.c.symptoms


async def test_in_hausa_the_ai_is_believed(her):  # noqa: F811
    her.add(("said", "Akwai ciwon kai?"), ("heard", "A'a."))
    await her.c.record_symptoms(no("severe_headache", "fever"), Language.HAUSA)
    assert {"severe_headache", "fever"} <= set(her.c.symptoms)


# --- she is too weak to move, not the baby -----------------------------------------------------------------------------------

@pytest.mark.parametrize("answer", ["I'm sorry. I'm too weak to move. I can't I don't think I can go there right now.", "I can't even move.",
                                    "My body is so weak, I cannot move.", "The baby is moving fine, I'm just weak and slow."])
def test_her_own_weakness_is_not_the_babys(answer):
    p = take_notes([("said", "Can you get there right now, by yourself or with somebody?"), ("heard", answer)]).problems
    assert not any("movement" in x.code for x in p), p


@pytest.mark.parametrize("question, answer, code", [
    ("How are you today?", "I feel weak movements since yesterday.", "reduced_fetal_movement"),
    ("How are you today?", "I can't feel the baby move.", "reduced_fetal_movement"),
    ("Is the baby kicking well?", "No, he's not moving like before.", "reduced_fetal_movement"),
    ("Is the baby kicking well?", "The kicks are weak and I'm tired.", "reduced_fetal_movement"),
    ("Is the baby kicking well?", "Yes, he kicks a lot, I'm just weak.", None)])
def test_the_baby_moving_less_is_still_heard(her, question, answer, code):  # noqa: F811
    n = take_notes([("said", question), ("heard", answer)], checkin_questions(her.c.patient))
    assert ([p.code for p in n.problems if "movement" in p.code] or [None])[0] == code


# --- she stays until she knows what her family said -----------------------------------------------------------------------------

async def cannot_go(her, phone="talking"):  # noqa: F811
    await her.c.record_symptoms([yes("severe_headache", strong=True, still_there=True), yes("blurred_vision", strong=True, still_there=True),
                                 *no("swelling_face_hands")])
    assert her.c.red
    await her.c.get_help(False)
    her.b.phone = phone
    assert await her.c.look_at_family()


async def test_she_does_not_go_while_he_is_being_told(her):  # noqa: F811
    await cannot_go(her)
    assert "has just picked up" in her.c.news and "Do not say goodbye yet" in her.c.news and "finish_call" not in her.c.news
    assert "Not yet" in her.c.finish_call("x") and not her.c.finished
    her.b.phone = "coming"
    assert await her.c.look_at_family()
    assert "has just said yes" in her.c.news and "goodbye" in her.c.news
    assert her.c.finish_call("x").startswith("Saved")


async def test_she_can_leave_whenever_she_wants(her):  # noqa: F811
    await cannot_go(her)
    assert her.c.finish_call("x", "caller_must_go").startswith("Saved")


async def test_she_does_not_wait_for_ever(her):  # noqa: F811
    await cannot_go(her)
    assert not await her.c.look_at_family()
    her.c._talking_since -= 1000
    assert await her.c.look_at_family()
    assert "has not said yes yet" in her.c.news and "goodbye" in her.c.news and not await her.c.look_at_family()
    assert her.c.finish_call("x").startswith("Saved")


async def test_the_ai_that_insists_on_leaving_is_let_go(her):  # noqa: F811
    await cannot_go(her)
    assert all("Not yet" in her.c.finish_call("x") for _ in range(KEPT_WAITING))
    assert her.c.finish_call("x").startswith("Saved")


async def test_while_she_waits_nobody_asks_if_she_can_hear(her):  # noqa: F811
    s, f, events = conversation(her)
    await cannot_go(her)
    her.c.news = ""
    s.emit("function_tools_executed")
    s.says("I am here with you. Can you just breathe slowly for me?")
    await asyncio.sleep(0.4)
    assert "hung up" not in events and not any("Can you hear me" in t for t in s.told), s.told
    assert any("They are still waiting on the line" in t and "has not said yes yet" in t for t in s.told), s.told
    f._on_close(None)


async def test_a_goodbye_that_comes_too_early_does_not_end_her_call(her):  # noqa: F811
    s, f, events = conversation(her)
    await cannot_go(her)
    her.c.news, her.c.goodbye_said = "", True
    s.says("Take care now.")
    await asyncio.sleep(0.2)
    assert "hung up" not in events and not her.c.finished and not her.c.goodbye_said
    f._on_close(None)


def test_the_log_says_when_she_was_left_too_early(her):  # noqa: F811
    her.log.add("family", "Chinedu Okafor (husband): has picked up, CareLine is telling them now")
    her.log.add("ended", "CareLine hung up")
    check = "Stays with her until her family has answered"
    assert not her.log.checks()[check][0]
    her.log.add("family", "Chinedu Okafor (husband): said yes: they, or somebody they send, bring her")
    assert her.log.checks()[check][0]


# --- his call ---------------------------------------------------------------------------------------------------------------------

async def test_his_call_records_no_symptoms(tmp_path):
    b = Backend(DATA, tmp_path)
    c = CallController(b, CallType.FAMILY_ALERT, b.patients["p_amaka"], call_id="his")
    out = await c.record_symptoms([yes("severe_headache"), yes("blurred_vision")])
    assert "nothing to record" in out["say_to_patient"] and not c.symptoms and c.triage is None and not b.alerts
    out = await c.record_and_finish([yes("fainting")], "His brother brings her in 15 minutes.", coming=True)
    assert out.startswith("Saved") and c.family_coming and not b.alerts
