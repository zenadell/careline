"""After a danger sign CareLine gets her to a hospital itself: she goes, or her family is rung, or the nurses take charge."""

import json
import re
from pathlib import Path

import pytest

from careline_voice.backend import LocalBackend
from careline_voice.controller import CallController
from careline_voice.location import match_location
from careline_voice.notes import can_go
from careline_voice.prompts import checkin_instructions, emergency_instructions, family_alert_instructions
from careline_voice.schema import CallReport, CallType, Clinic, Help, SymptomReport

DATA = Path(__file__).parent.parent / "data" / "demo_patients.json"
NSUKKA = Clinic(name="Nsukka Demo Hospital", address="Enugu Road, Nsukka")
ASK = "Amaka, you must be seen at the hospital now. Can you get there right now?"


class Backend(LocalBackend):
    """Answers like the real one: it knows the hospital in Nsukka."""

    asked: list
    down = False

    async def submit_help(self, call_id, can_go):
        if self.down:
            raise ConnectionError("the line is down")
        self.__dict__.setdefault("asked", []).append(can_go)
        out = await super().submit_help(call_id, can_go)
        if out.hospital is None and "nsukka" in (self.place or "").lower():
            return out.model_copy(update={"hospital": NSUKKA, "handed_over": True})
        return out

    place = ""

    async def submit_location(self, call_id, patient_id, caller_phone, location):
        self.place = location.description
        return await super().submit_location(call_id, patient_id, caller_phone, location)


@pytest.fixture
def backend(tmp_path):
    return Backend(DATA, tmp_path)


async def in_danger(backend, who="p_amaka", kind=CallType.CHECKIN):
    c = CallController(backend, kind, backend.patients.get(who), caller_phone="+2348099999999", call_id="c1")
    talk = [("said", "Any headache?"), ("heard", "Yes, a very bad one, and my eyes are blurry."),
            ("said", "Any swelling in your face or your hands?"), ("heard", "No.")]
    c.talk = lambda: talk
    c.talked = talk
    # strong, and still there: it has been asked (test_asking_first.py)
    out = await c.record_symptoms([SymptomReport(code=c, present=True, confidence=0.9, strong=True, still_there=True)
                                   for c in ("severe_headache", "blurred_vision")]
                                  + [SymptomReport(code="swelling_face_hands", present=False, confidence=0.9)])
    assert out["level"] == "red"
    return c, out["say_to_patient"]


async def test_first_she_is_asked_if_she_can_go(backend):
    c, say = await in_danger(backend)
    assert "Abakpa Primary Health Centre" in say and "who can bring them there" in say and "get_help" in say
    assert "Chinedu" not in say  # nobody has been rung yet, so nobody is claimed


async def test_she_can_go(backend):
    c, _ = await in_danger(backend)
    out = await c.get_help(True)
    assert "go to Abakpa Primary Health Centre" in out["say_to_patient"] and "at home now?" in out["say_to_patient"]
    assert "calling_now" not in out and "Chinedu" not in out["say_to_patient"]
    assert "safe journey" in (await c.record_location("yes, I'm at home"))["next"]
    assert c.finish_call("Severe headache, goes to the clinic now.").startswith("Saved")


async def test_she_cannot_go_so_her_husband_is_called_while_she_is_on_the_line(backend):
    c, _ = await in_danger(backend)
    out = await c.get_help(False)
    assert out["calling_now"] == "Chinedu Okafor (husband)" and "You are calling Chinedu Okafor (husband) right now" in out["say_to_patient"]
    assert "at home now?" in out["say_to_patient"]  # he has to know where to go
    hint = (await c.record_location("I'm at home"))["next"]
    assert "stay on the line with them until somebody has them" in hint and "finish_call" not in hint


async def test_she_is_in_another_town(backend):
    c, _ = await in_danger(backend)
    out = await c.get_help(False, "I'm in Nsukka, near the main market")
    say = out["say_to_patient"]
    assert "Nsukka Demo Hospital, Enugu Road" in say and "has just received everything" in say
    assert "at home now?" not in say and out["hospital"] == "Nsukka Demo Hospital"


async def test_she_says_only_afterwards_that_she_has_travelled(backend):
    c, _ = await in_danger(backend)
    await c.get_help(True)
    hint = (await c.record_location("no, I travelled to Nsukka"))["next"]
    assert "Nsukka Demo Hospital" in hint and "safe journey" in hint


async def test_a_place_nobody_knows_is_asked_once_more_and_never_twice(backend):
    c, _ = await in_danger(backend)
    assert "town or area" in (await c.record_location("by the big mango tree"))["next"]
    again = (await c.record_location("the big mango tree"))["next"]
    assert "nearest hospital or clinic to where they are now" in again and "who can bring them there" in again


async def test_no_family_so_the_nurses_take_charge(backend):
    backend.patients["p_amaka"].emergency_contact = None
    c, _ = await in_danger(backend)
    out = await c.get_help(False)
    assert out["nurses_take_charge"] and "rung right now, to take charge of them" in out["say_to_patient"] and "calling_now" not in out


async def test_a_stranger_is_first_asked_where_they_are(backend):
    c, say = await in_danger(backend, who="", kind=CallType.EMERGENCY)
    assert "record_location" in say and "CareLine's nurses" in say
    assert "Nsukka Demo Hospital" in (await c.record_location("Nsukka, by the main market"))["next"]


async def test_the_line_is_down_and_nothing_is_claimed(backend, tmp_path):
    c, _ = await in_danger(backend)
    backend.down = True
    say = (await c.get_help(False))["say_to_patient"]
    assert "do not say that anybody was called" in say and "neighbour" in say and "Chinedu" not in say
    assert c.she_waits and not await c.look_at_help()
    backend.down = False
    assert await c.look_at_help()  # it is tried again every few seconds, and then he is rung
    assert backend.asked[-1] is False and "line to the nurses is back" in c.news and "calling Chinedu" in c.news


# --- the AI forgets the tool: the code does it --------------------------------------------------------------------------

@pytest.mark.parametrize("question, answer, expected", [
    (ASK, "I'm sorry, I can't.", False),  # the call of 24 December, 12:11: she was told to dial 112, and nobody was rung
    (ASK, "No.", False),
    (ASK, "No, my husband is not around.", False),
    (ASK, "Yes, I can go now.", True),
    (ASK, "Okay, I'll go.", True),
    (ASK, "No problem, I'm going now.", True),
    (ASK, "I no fit waka at all.", False),
    (ASK, "I don't have money for transport.", False),
    (ASK, "My sister will take me.", True),
    ("Somebody dey wey fit carry you go?", "Nobody dey.", False),
    (ASK, "Ah, is it that bad?", None),
    ("Is anyone there with you?", "No, that's why I called.", False),  # 25 December, 08:06
    ("Can you get there right now?", "How do you expect me to get there right now?", False),
    ("Is somebody with you now?", "Yes, my sister.", None),  # she is not alone. If they can go is another question
    ("Is somebody with you who can bring you there?", "Yes, my sister.", True),
    ("Are you at home now?", "No.", None),  # that is no answer to the question
    ("Oh, you have to go? No problem at all! If", "Yeah. Mhm.", None),  # 24 December, 18:43: she wanted to hang up, not to come
    ("Do you have to go? Or can somebody take you to the clinic now?", "Yes, my neighbour can take me.", True),
])
def test_what_her_answer_means(question, answer, expected):
    assert can_go([("said", question), ("heard", answer)]) is expected


async def test_the_code_gets_help_when_the_ai_does_not(backend):
    c, _ = await in_danger(backend)
    assert not c.danger_unsaved()
    c.talked += [("said", ASK), ("heard", "I'm sorry, I can't.")]
    assert c.danger_unsaved()
    assert "calling Chinedu" in await c.save_notes()
    assert backend.asked == [None, False] or backend.asked == [False]
    assert not c.danger_unsaved()


async def test_the_call_does_not_end_on_i_cannot(backend):
    c, _ = await in_danger(backend)
    c.talked += [("said", ASK), ("heard", "I'm sorry, I can't.")]
    out = await c.record_and_finish([], "Bad headache.", "all_done")
    assert out["say_to_patient"].startswith("Not yet") and "calling Chinedu" in out["say_to_patient"] and not c.finished


async def test_the_call_does_not_end_before_she_was_asked(backend):
    c, _ = await in_danger(backend)
    for _ in range(2):
        assert c.finish_call("Bad headache.").startswith("Not yet: this is a danger sign")
    out = await c.record_and_finish([], "Bad headache.")  # she does not say: then help is called while she is on the line, and not after it
    assert out["say_to_patient"].startswith("Not yet") and "calling Chinedu" in out["say_to_patient"] and not c.finished


# --- the call to her family ------------------------------------------------------------------------------------------------

async def family_call(backend, *talk):
    c = CallController(backend, CallType.FAMILY_ALERT, backend.patients["p_amaka"], call_id="c2")
    c.talk = lambda: list(talk)
    return c


async def report_of(c, tmp_path):
    await c.finish()
    return CallReport.model_validate_json((tmp_path / "c2.json").read_text())


async def test_he_is_coming(backend, tmp_path):
    c = await family_call(backend)
    assert "bring her now" in c.finish_call("He agreed.")  # the nurses have to know if somebody comes
    assert (await c.record_and_finish([], "He goes now.", "all_done", None, True)).startswith("Saved")
    assert (await report_of(c, tmp_path)).family_coming is True


@pytest.mark.parametrize("answer, coming", [("Yes! I'm going there now!", True), ("I can't, I'm in Lagos.", False), ("What happened?", None)])
async def test_he_hangs_up_before_the_ai_has_saved_it(backend, tmp_path, answer, coming):
    c = await family_call(backend, ("said", "Can you go and take her there now?"), ("heard", answer))
    assert (await report_of(c, tmp_path)).family_coming is coming


def test_what_he_is_told(backend):
    p = backend.patients["p_amaka"]
    text = family_alert_instructions(p.emergency_contact, p, "pre-eclampsia signs", signs=["severe headache", "blurred vision"],
                                     go_to=NSUKKA, she_is_at="Nsukka, near the main market")
    assert "severe headache, blurred vision" in text and "Nsukka Demo Hospital, Enugu Road" in text and "near the main market" in text
    assert "eclampsia" not in text  # nobody is given a diagnosis
    home = family_alert_instructions(p.emergency_contact, p, "x", signs=["bleeding"], go_to=p.clinic)
    assert p.landmark in home and "nearest to where she is" not in home


# --- CareLine is the emergency line -------------------------------------------------------------------------------------------

def test_nobody_is_ever_sent_to_another_number(backend):
    p = backend.patients["p_amaka"]
    for text in (checkin_instructions(p), emergency_instructions(p), emergency_instructions(None),
                 family_alert_instructions(p.emergency_contact, p, "x")):
        assert not re.search(r"\b112\b|\b199\b", text) and "CareLine IS the emergency line" in text
    for path in (Path(__file__).parent.parent / "src").rglob("*.py"):
        assert "112" not in path.read_text(), path.name


@pytest.mark.parametrize("said, home", [
    ("I'm at home", True), ("I dey house", True), ("I dey my house", True), ("yes, at home", True), ("no, I'm not at home", False),
    ("at my sister's house", False), ("I left the house, I'm in Nsukka", False), ("home", True)])
def test_at_home(said, home):
    assert match_location(said, "12 Nike Road, Abakpa", "opposite St. Mary's Church")[0] is home


def test_the_clinic_reads_in_the_transcript_what_was_done(backend):
    from careline_voice.call_log import CallLog

    log = CallLog(CallController(backend, CallType.CHECKIN, backend.patients["p_amaka"]))
    log.tool("get_help", {"can_go_now": False}, {"say_to_patient": "...", "calling_now": "Chinedu Okafor (husband)"})
    assert [e["text"] for e in log.transcript()] == ["She cannot get to the hospital by herself.", "CareLine calls Chinedu Okafor (husband) now."]


def test_help_is_never_made_up():
    assert Help().family == "" and not Help().staff and json.loads(Help().model_dump_json())["hospital"] is None
