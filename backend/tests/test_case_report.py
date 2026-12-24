"""What the clinic sees after a call (services/case_report.py), and somebody who rings the CareLine number while the voice agent runs on
LiveKit's server (services/reception.py)."""

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from app.services import reception, voice_line
from app.services.telephony import on_her_screen
from app.services.case_report import NO_SUMMARY, UNFINISHED, to_do
from app.services.voice_line import Line
from tests.conftest import new_patient_body
from tests.test_call_settings import ask, livekit, ring, settings  # noqa: F401 (fixtures)
from tests.test_help import SWEAR, danger, help_her
from tests.test_workflow import _ringing_call

H, V = "/api/v1/hospital", "/api/voice/calls"
FINE = ["vaginal_bleeding", "fever", "swelling_face_hands"]


async def tell(voice, call, *present, fine=()):
    body = [{"present": True, "confidence": 0.9, **s} for s in present] + [{"code": c, "present": False, "confidence": 0.9} for c in fine]
    return (await voice.post(f"{V}/{call}/symptoms", json={"symptoms": body})).json()


async def test_the_nurse_sees_the_whole_case_on_the_call(nurse, voice):
    pid, call, family = await danger(nurse, voice, "Report Mother")
    await tell(voice, call, {"code": "severe_headache", "patient_words": "my head is banging", "strong": True, "still_there": True, "since": "yesterday"},
               fine=["vaginal_bleeding"])
    await help_her(voice, call, can_go=False)
    r = (await nurse.get(f"{H}/calls/{call}")).json()["report"]
    assert r["level"] == "red" and r["title"] == "Danger sign: headache, blurry eyes and swollen face or hands" and "blood pressure" in r["why"][0]
    head = next(s for s in r["said"] if s["code"] == "severe_headache")
    assert (head["words"], head["strong"], head["still_there"], head["since"]) == ("my head is banging", True, True, "yesterday")
    assert "Vaginal bleeding during pregnancy" in r["denied"] and "Measure her blood pressure as soon as she arrives." in r["to_do"]
    assert "still finding out" in r["to_do"][0] and "She said that she cannot come by herself" in [d["text"] for d in r["done"]]

    # he picks up and sends his brother: the nurse sees who comes, in his words
    from app.services import scheduler
    await scheduler.run_once()
    his = (await nurse.get(f"{H}/calls/{call}")).json()["report"]["family"][-1]["call_id"]
    await voice.post(f"{V}/{his}/status", json={"status": "in_progress"})
    await voice.post(f"{V}/{his}/complete", json={"summary": "His brother picks her up now.", "outcome": "completed", "family_coming": True, "transcript": [
        {"role": "assistant", "text": "Can you bring her?"}, {"role": "user", "text": "My brother will take her, I meet them there."}]})
    r = (await nurse.get(f"{H}/calls/{call}")).json()["report"]
    assert "said yes: they, or somebody they send, bring her here" in r["to_do"][0] and family in r["to_do"][1]
    assert r["family"][-1]["words"] == ["My brother will take her, I meet them there."] and r["family"][-1]["summary"] == "His brother picks her up now."
    seen_from_his = (await nurse.get(f"{H}/calls/{his}")).json()["report"]
    assert seen_from_his["call_id"] == call and seen_from_his["title"] == r["title"]
    on_her_page = (await nurse.get(f"{H}/patients/{pid}")).json()["report"]
    assert on_her_page["call_id"] == call and on_her_page["to_do"] == r["to_do"]
    alert = (await nurse.get(f"{H}/alerts/{r['alert_id']}")).json()
    assert alert["to_do"] == r["to_do"] and alert["why"] == r["why"]
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


async def test_nobody_can_bring_her_so_the_nurse_is_told_to_call(nurse, voice):
    _, call, _ = await danger(nurse, voice, "Alone Mother", emergency_contact=None)
    await help_her(voice, call, can_go=False)
    r = (await nurse.get(f"{H}/calls/{call}")).json()["report"]
    assert "NOW and find a way to get her here: nobody can bring her." in r["to_do"][0] and "+234" in r["to_do"][0]
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


async def test_a_worry_for_today_and_what_was_not_asked(nurse, voice):
    pid = (await nurse.post(f"{H}/patients", new_patient_body(full_name="Amber Mother", phone="+2348035590001"))).json()["id"]
    call = await _ringing_call(nurse, pid)
    await tell(voice, call, {"code": "fever", "patient_words": "a little hot"}, {"code": "other", "patient_words": "one itchy toe"}, fine=["vaginal_bleeding"])
    await voice.post(f"{V}/{call}/complete", json={"summary": "", "outcome": "completed", "transcript": []})
    r = (await nurse.get(f"{H}/calls/{call}")).json()["report"]
    assert r["level"] == "amber" and r["to_do"][0].startswith("Call Amber on +2348035590001 back today")
    assert any("one itchy toe" in t for t in r["to_do"]) and "headache" in r["not_asked"] and "bleeding" not in r["not_asked"]


async def test_a_call_that_reached_nobody_says_so(nurse, voice):
    pid = (await nurse.post(f"{H}/patients", new_patient_body(full_name="Quiet Mother", phone="+2348035590002"))).json()["id"]
    assert (await nurse.get(f"{H}/patients/{pid}")).json()["report"] is None
    call = await _ringing_call(nurse, pid)
    await voice.post(f"{V}/{call}/complete", json={"summary": "", "outcome": "no_answer", "transcript": []})
    r = (await nurse.get(f"{H}/calls/{call}")).json()["report"]
    assert r["title"] == "She was not reached" and r["to_do"] == ["Her health was not checked. Call Quiet back on +2348035590002."] and not r["said"]


# --- somebody rings the CareLine number ---------------------------------------------------------------------------------

async def test_a_phone_call_gets_its_own_line(nurse, monkeypatch, livekit):  # noqa: F811
    phone, name = "+2348035590003", "careline-emergency-_+2348035590003_AbC"
    await nurse.post(f"{H}/patients", new_patient_body(full_name="Calling Mother", phone=phone))
    rooms = [NS(name="careline-web-1"), NS(name=name)]

    async def list_rooms(_):
        return NS(rooms=rooms)
    lk, seen = NS(room=NS(list_rooms=list_rooms)), set()
    await reception.look(lk, seen)
    await reception.look(lk, seen)  # the same call is not opened twice
    assert [n for n in voice_line._lines if "emergency" in n] == [f"careline-line-{name}"] and seen == {name}
    line = voice_line._lines[f"careline-line-{name}"]
    status, call = await ask(line, "POST", "/api/voice/calls/inbound", {"caller_phone": phone})
    assert status == 201 and call["patient"]["name"] == "Calling Mother" and "clinic_sounds" in call and line.call_id == call["call_id"]
    assert (await ask(line, "POST", f"/api/voice/calls/{call['call_id']}/symptoms", {"symptoms": [
        {"code": "vaginal_bleeding", "present": True, "confidence": 0.9}]}))[1]["level"] == "red"
    shown = (await nurse.get(f"{H}/calls/{call['call_id']}")).json()
    assert shown["direction"] == "inbound" and shown["report"]["level"] == "red" and shown["patient_name"] == "Calling Mother"

    # the agent breaks down in the middle: the clinic sees it at once, and is told to call back
    line.over.set()
    for _ in range(40):
        await asyncio.sleep(0.05)
        if (shown := (await nurse.get(f"{H}/calls/{call['call_id']}")).json())["status"] == "failed":
            break
    assert shown["status"] == "failed" and shown["summary"] == "The call broke off. Please call back."


async def test_a_call_that_ended_well_stays_as_it_is(nurse, voice, livekit):  # noqa: F811
    call = (await ring(nurse, "Fine Mother"))["call_id"]
    line = Line("careline-line-fine", call)
    await ask(line, "POST", f"/api/voice/calls/{call}/status", {"status": "in_progress"})
    assert line.talking
    await ask(line, "POST", f"/api/voice/calls/{call}/complete", {"summary": "All fine.", "outcome": "completed"})
    await line._agent_is_gone()
    assert (await nurse.get(f"{H}/calls/{call}")).json()["summary"] == "All fine."


@pytest.mark.parametrize("telephony, place, on", [("simulated", "server", False), ("livekit", "computer", False), ("livekit", "server", True), ("incoming", "server", True)])
async def test_reception_works_only_with_a_phone_line(settings, monkeypatch, livekit, telephony, place, on):  # noqa: F811
    from app.config import get_settings
    await settings(agent_place=place)
    monkeypatch.setattr(get_settings(), "telephony", telephony)
    assert await reception._on_duty() is on
    assert on_her_screen("+2348031234567") is (telephony != "livekit")  # a number that only receives calls never rings anybody




def test_a_call_that_broke_off_is_never_summed_up_in_codes():
    """The nurse once read "swelling legs feet (...). Rules engine result: red." The report has the same in good English."""
    sent = Path(__file__).parents[2] / "voice-agent/src/careline_voice/controller.py"
    assert UNFINISHED in sent.read_text() and "_" not in NO_SUMMARY


def test_an_old_alert_never_says_that_careline_is_still_busy_with_it():
    """An alert of 21 December still said on the 24th that CareLine was finding out how she gets there."""
    def says(minutes, family=""):
        alert = NS(status="open", family=family, take_over_at=None, can_go=None, hospital_id=1, created_at=datetime.now(timezone.utc) - timedelta(minutes=minutes))
        return to_do(alert, level="red", said={}, rules=[], her="Hauwa", phone="+2348000000005", contact=None, to=None, not_asked=[])[0]
    assert "still finding out" in says(3) and "still finding out" in says(40, "calling")
    assert says(40) == "Call Hauwa on +2348000000005 NOW: CareLine did not find out how she gets here."
