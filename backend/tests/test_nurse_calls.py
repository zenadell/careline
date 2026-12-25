"""A nurse picks up a patient's call, or rings her (services/nurse_calls.py). LiveKit is replaced: `room` is who is in the call."""

import asyncio
from datetime import timedelta

import pytest

from app.services import nurse_calls, scheduler, voice_line, webcall
from tests.conftest import by_sms, new_patient_body
from tests.test_push import Browser, service  # noqa: F401

H, M, PHONE = "/api/v1/hospital", "/api/v1/mother", "/api/v1/hospital/phone"
HER, NURSE = webcall.HER, webcall.NURSE
numbers = iter(range(10, 99))


class Room(set):
    def __init__(self):
        self.agents, self.ended = [], []


@pytest.fixture
def room(monkeypatch):
    r = Room()

    async def who_is_in(key):
        return set(r)

    async def send_agent(place, key, metadata):
        r.agents.append(metadata)

    async def end_room(name):
        r.ended.append(name)
        r.clear()

    async def wake():
        return 0.0

    monkeypatch.setattr(webcall, "talk_pass", lambda key, who: {"url": "wss://x", "token": f"{who}:{key}"})
    monkeypatch.setattr(webcall, "join_pass", lambda place, key, metadata: {"url": "wss://x", "token": f"ai:{key}"})
    for module, name, fake in ((webcall, "who_is_in", who_is_in), (webcall, "send_agent", send_agent),
                               (voice_line, "end_room", end_room), (voice_line, "wake", wake)):
        monkeypatch.setattr(module, name, fake)
    monkeypatch.setattr(nurse_calls, "LOOKS", 0.02)
    nurse_calls._screens.clear()
    return r


@pytest.fixture
async def kemi(nurse, client):
    """A patient, signed in on her own phone."""
    phone = f"+23480355700{next(numbers)}"
    pid = (await nurse.post(f"{H}/patients", new_patient_body(full_name="Kemi Rings", phone=phone))).json()["id"]
    m = client()
    await by_sms(m, phone)
    m.id = pid
    return m


async def until(true, seconds=3.0):
    for _ in range(int(seconds / 0.02)):
        if out := await true():
            return out
        await asyncio.sleep(0.02)
    raise AssertionError("it did not happen in time")


async def calls_for_help(kemi):
    r = await kemi.post(f"{M}/call/help")
    assert r.status_code == 200, r.text
    who, call_id = r.json()["token"].split(":")
    return who, call_id, r.json()


async def shown(nurse, call_id):
    return (await nurse.get(f"{H}/calls/{call_id}")).json()


# --- she calls -----------------------------------------------------------------------------------------------------------

async def test_her_call_rings_at_the_clinic_and_the_nurse_talks_to_her(nurse, kemi, room):
    assert (await nurse.get(PHONE)).json()["ringing"] == []
    who, call_id, out = await calls_for_help(kemi)
    assert who == HER and out["rings_for"] == nurse_calls.RINGS_FOR  # she is on the line, and no AI was sent
    room.add(HER)
    [ringing] = (await nurse.get(PHONE)).json()["ringing"]
    assert ringing["call_id"] == call_id and ringing["name"] == "Kemi Rings" and 15 <= ringing["seconds_left"] <= 20 and ringing["weeks"]
    assert (await shown(nurse, call_id))["rings_clinic"]

    r = await nurse.post(f"{PHONE}/{call_id}/answer")
    assert r.status_code == 200 and r.json()["token"] == f"{NURSE}:{call_id}"
    room.add(NURSE)
    assert (await nurse.get(PHONE)).json()["ringing"] == []
    call = await shown(nurse, call_id)
    assert call["status"] == "in_progress" and call["nurse"] and not call["rings_clinic"]
    await asyncio.sleep(0.2)
    assert room.agents == []  # the AI stays out of it

    room.discard(HER)  # she hangs up. Nobody has to tell us
    call = await until(lambda: _over(nurse, call_id))
    assert call["status"] == "completed" and call["report"]["title"].endswith("spoke with her") and call["report"]["to_do"] == []
    assert (await nurse.post(f"{PHONE}/{call_id}/hang-up")).json() == {"talked": True}
    assert (await nurse.post(f"{PHONE}/{call_id}/note", {"text": "Told her to come today."})).status_code == 200
    assert (await shown(nurse, call_id))["report"]["summary"] == "Told her to come today."
    [hers] = (await kemi.get(f"{M}/me")).json()["records"][0]["calls"]
    assert hers["summary"].startswith("You spoke with a nurse") and "come today" not in hers["summary"]
    assert room.ended == [webcall.room_of(call_id)]


async def _over(nurse, call_id):
    call = await shown(nurse, call_id)
    return call if call["status"] in nurse_calls.OVER else None


async def test_nobody_picks_up_so_the_ai_takes_the_same_call(nurse, kemi, room, monkeypatch, voice):
    monkeypatch.setattr(nurse_calls, "RINGS_FOR", 0.2)
    await nurse.get(PHONE)
    _, call_id, _ = await calls_for_help(kemi)
    room.add(HER)

    async def sent():
        return room.agents
    assert await until(sent) == [{"call_id": call_id, "call_type": "emergency", "web": True}]  # no name and no number leave us
    r = await nurse.post(f"{PHONE}/{call_id}/answer")
    assert r.status_code == 409 and "AI" in r.json()["detail"]  # too late: the AI is talking to her
    assert (await voice.get(f"/api/voice/calls/{call_id}/context")).status_code == 200
    await voice.post(f"/api/voice/calls/{call_id}/status", json={"status": "in_progress"})
    room.clear()
    await asyncio.sleep(0.2)
    assert (await shown(nurse, call_id))["status"] == "in_progress"  # how it ends is said by the AI, as always
    await voice.post(f"/api/voice/calls/{call_id}/complete", json={"summary": "x", "transcript": [], "outcome": "completed"})


async def test_the_nurse_can_send_her_to_the_ai_at_once(nurse, kemi, room):
    await nurse.get(PHONE)
    _, call_id, _ = await calls_for_help(kemi)
    room.add(HER)
    assert (await nurse.post(f"{PHONE}/{call_id}/let-ai")).json() == {"ok": True}
    assert (await nurse.post(f"{PHONE}/{call_id}/let-ai")).json() == {"ok": False} and len(room.agents) == 1


async def test_the_ai_answers_at_once_when_nobody_is_there_or_the_clinic_wants_it(nurse, kemi, room, monkeypatch):
    monkeypatch.setattr(nurse_calls, "SECOND_TAP", timedelta(0))  # four calls of their own, and not four taps for one
    assert (await calls_for_help(kemi))[0] == "ai"  # no dashboard is open
    await nurse.get(PHONE, params={"can_talk": "false"})
    assert (await calls_for_help(kemi))[0] == "ai"  # only a phone without a microphone
    await nurse.get(PHONE)
    assert (await nurse.post(f"{PHONE}/who-answers", {"answers": "ai"})).json() == {"answers": "ai"}
    try:
        assert (await calls_for_help(kemi))[0] == "ai"
        assert (await nurse.get(f"{H}/settings")).json()["answers"] == "ai"
    finally:
        await nurse.post(f"{PHONE}/who-answers", {"answers": "nurse"})
    assert (await calls_for_help(kemi))[0] == HER


async def missed(nurse, her) -> list[dict]:
    return [a for a in (await nurse.get(f"{H}/alerts")).json() if a["patient_id"] == her.id and "Ring her now" in a["explanation"][0]]


async def test_she_hangs_up_before_anybody_picks_up_and_the_nurses_are_told(nurse, kemi, room):
    """Also when an older "please call me back" is still open. Pressing twice does not fill the list."""
    assert (await kemi.post(f"{M}/callback-request", {})).status_code == 201
    await nurse.get(PHONE)
    _, call_id, _ = await calls_for_help(kemi)
    room.add(HER)
    await asyncio.sleep(0.1)
    room.clear()
    assert (await until(lambda: _over(nurse, call_id)))["status"] == "no_answer"
    [alert] = await missed(nurse, kemi)
    assert alert["severity"] == "amber" and room.agents == []

    await nurse.get(PHONE)
    _, call_id, _ = await calls_for_help(kemi)
    room.add(HER)
    await asyncio.sleep(0.1)
    room.clear()
    assert (await until(lambda: _over(nurse, call_id)))["status"] == "no_answer"
    assert len(await missed(nurse, kemi)) == 1


async def test_only_her_own_clinic_and_only_staff_who_act(nurse, other_nurse, client, kemi, room):
    viewer = client()
    await nurse.get(PHONE)
    _, call_id, _ = await calls_for_help(kemi)
    assert (await other_nurse.get(PHONE)).json() == {"ringing": [], "wanted": [], "with_ai": []}
    assert (await other_nurse.post(f"{PHONE}/{call_id}/answer")).status_code == 404
    assert (await viewer.get(PHONE)).status_code == 401
    assert (await nurse.post(f"{PHONE}/{call_id}/answer", csrf=False)).status_code == 403
    assert (await nurse.post(f"{PHONE}/{call_id}/hang-up")).status_code == 403  # not hers until she has picked up


async def test_the_backend_was_restarted_while_it_rang(nurse, kemi, room, owner_db):
    await nurse.get(PHONE)
    _, call_id, _ = await calls_for_help(kemi)
    await owner_db.execute("UPDATE calls SET rings_clinic_until = now() - interval '10 seconds' WHERE id = $1::uuid", call_id)
    await nurse_calls.give_forgotten_to_ai()
    assert [a["call_id"] for a in room.agents] == [call_id]


async def test_an_open_page_is_not_somebody_at_work(nurse, room, owner_db):
    """The page asks for calls by itself. It must not keep a forgotten computer signed in."""
    await owner_db.execute("UPDATE sessions SET last_seen_at = now() - interval '29 minutes' WHERE portal = 'hospital'")
    assert (await nurse.get(PHONE)).status_code == 200
    await owner_db.execute("UPDATE sessions SET last_seen_at = last_seen_at - interval '2 minutes' WHERE portal = 'hospital'")
    assert (await nurse.get(PHONE)).status_code == 401


# --- the nurse calls -----------------------------------------------------------------------------------------------------

async def rings_her(nurse, kemi, room):
    r = await nurse.post(f"{PHONE}/call", {"patient_id": kemi.id})
    assert r.status_code == 200, r.text
    assert r.json()["token"] == f"{NURSE}:{r.json()['call_id']}"
    room.add(NURSE)
    return r.json()["call_id"]


async def test_a_nurse_rings_her_and_they_talk(nurse, kemi, room, voice):
    call_id = await rings_her(nurse, kemi, room)
    out = (await kemi.get(f"{M}/call")).json()
    assert out["ringing"] and out["nurse"]  # she sees that it is a nurse, and who
    r = await nurse.post(f"{PHONE}/call", {"patient_id": kemi.id})
    assert r.status_code == 409 and "ringing already" in r.json()["detail"]
    assert (await nurse.post(f"{H}/patients/{kemi.id}/call-now")).status_code == 409  # and the AI does not ring as well

    assert (await kemi.post(f"{M}/call/answer")).json()["token"] == f"{HER}:{call_id}"
    room.add(HER)
    assert (await kemi.get(f"{M}/call")).json() == {"ringing": False, "nurse": None}
    call = await shown(nurse, call_id)
    assert call["status"] == "in_progress" and call["call_type"] == "nurse"
    assert (await nurse.post(f"{PHONE}/{call_id}/hang-up")).json() == {"talked": True}
    assert (await shown(nurse, call_id))["status"] == "completed" and room.agents == []
    timeline = (await nurse.get(f"{H}/patients/{kemi.id}")).json()["timeline"]
    assert any(e["text"].endswith("spoke with her") for e in timeline if e["kind"] == "call")


async def test_she_declines_or_does_not_pick_up_and_no_ai_rings_her_for_it(nurse, kemi, room, monkeypatch):
    call_id = await rings_her(nurse, kemi, room)
    assert (await kemi.post(f"{M}/call/decline")).status_code == 200
    assert (await nurse.post(f"{PHONE}/{call_id}/hang-up")).json() == {"talked": False}
    monkeypatch.setattr(nurse_calls, "HER_PHONE_RINGS_FOR", 0.1)
    call_id = await rings_her(nurse, kemi, room)
    call = await until(lambda: _over(nurse, call_id))
    assert call["status"] == "no_answer" and call["report"]["title"] == "She did not pick up"
    async def hers():
        return [c["id"] for c in (await nurse.get(f"{H}/calls")).json() if c["patient_id"] == kemi.id]
    before = await hers()
    await scheduler.run_once()
    assert await hers() == before
    assert not [a for a in (await nurse.get(f"{H}/alerts")).json() if a["patient_id"] == kemi.id]


async def test_the_nurse_gives_up_while_it_rings(nurse, kemi, room):
    call_id = await rings_her(nurse, kemi, room)
    await asyncio.sleep(0.1)
    room.clear()  # she has closed the page
    assert (await until(lambda: _over(nurse, call_id)))["status"] == "no_answer"
    assert not (await kemi.get(f"{M}/call")).json()["ringing"]
    assert (await kemi.post(f"{M}/call/answer")).status_code == 409


async def test_a_real_phone_number_is_not_rung_through_the_screen(nurse, kemi, room, monkeypatch):
    from app.api import clinic_phone
    monkeypatch.setattr(clinic_phone, "on_her_screen", lambda phone: False)
    r = await nurse.post(f"{PHONE}/call", {"patient_id": kemi.id})
    assert r.status_code == 409 and "ordinary phone" in r.json()["detail"]


# --- 25 December: a mother called, and nobody at the clinic saw it --------------------------------------------------------

async def test_however_often_she_taps_it_is_one_call(nurse, kemi, room, owner_db):
    await nurse.get(PHONE)
    taps = await asyncio.gather(*[kemi.post(f"{M}/call/help") for _ in range(10)])
    assert {t.status_code for t in taps} == {200} and len({t.json()["token"] for t in taps}) == 1
    assert all(0 < t.json()["rings_for"] <= nurse_calls.RINGS_FOR for t in taps)
    call_id = taps[0].json()["token"].split(":")[1]
    assert [c["call_id"] for c in (await nurse.get(PHONE)).json()["ringing"] if c["patient_id"] == kemi.id] == [call_id]
    await nurse.post(f"{PHONE}/{call_id}/let-ai")
    again = await kemi.post(f"{M}/call/help")  # the AI is on its way to her: not a second one
    assert again.json()["token"] == f"ai:{call_id}" and len(room.agents) == 1
    assert await owner_db.fetchval("SELECT count(*) FROM calls WHERE patient_id = $1::uuid", kemi.id) == 1


async def test_it_rings_at_the_clinic_while_the_page_is_closed(nurse, kemi, room, service, owner_db):  # noqa: F811
    who, first, _ = await calls_for_help(kemi)
    assert who == "ai" and not service.got  # nobody can hear it: she does not wait
    await owner_db.execute("UPDATE calls SET status = 'completed' WHERE id = $1::uuid", first)
    computer = Browser("clinic")
    assert (await nurse.put(f"{PHONE}/ring", computer.body)).status_code == 200
    try:
        who, call_id, _ = await calls_for_help(kemi)
        assert who == HER

        async def rung(what):
            return service.kinds(computer) == what
        await until(lambda: rung(["calling"]))
        assert call_id in [c["call_id"] for c in (await nurse.get(PHONE)).json()["ringing"]]  # the nurse has tapped the notification
        room.update({HER, NURSE})
        assert (await nurse.post(f"{PHONE}/{call_id}/answer")).status_code == 200
        await until(lambda: rung(["calling", "over"]))
        assert (await nurse.post(f"{PHONE}/{call_id}/hang-up")).json() == {"talked": True}
        clinic = await owner_db.fetchval("SELECT hospital_id FROM calls WHERE id = $1::uuid", call_id)
        assert await nurse_calls.push.a_nurse_can_be_rung(clinic)
        await owner_db.execute("UPDATE sessions SET last_seen_at = now() - interval '13 hours' WHERE push_to IS NOT NULL")
        assert not await nurse_calls.push.a_nurse_can_be_rung(clinic)  # that computer is off by now: she would wait for nothing
    finally:
        await owner_db.execute("UPDATE sessions SET last_seen_at = now() WHERE push_to IS NOT NULL")
        await owner_db.execute("UPDATE sessions SET push_to = NULL")


async def test_the_nurse_sees_a_call_that_the_ai_has(nurse, kemi, room):
    _, call_id, _ = await calls_for_help(kemi)  # no dashboard was open: the AI has it at once
    seen = (await nurse.get(PHONE)).json()
    assert call_id not in [c["call_id"] for c in seen["ringing"]]
    assert {"patient_id": kemi.id, "name": "Kemi Rings", "call_id": call_id} in seen["with_ai"]


async def test_her_phone_blocks_the_microphone_and_the_clinic_is_told(nurse, kemi):
    """She pressed "I need help now" and no call could start. Before, nobody would have known."""
    mine = lambda rows: [a for a in rows if a["patient_id"] == kemi.id]  # noqa: E731
    assert (await kemi.post(f"{M}/callback-request", {})).status_code == 201
    [first] = mine((await nurse.get(f"{H}/alerts")).json())
    await nurse.post(f"{H}/alerts/{first['id']}/acknowledge")
    for _ in range(3):  # she tries again
        assert (await kemi.post(f"{M}/callback-request", {"could_not_call": True})).status_code == 201
    [a] = mine((await nurse.get(f"{H}/alerts")).json())
    assert a["status"] == "open" and a["explanation"][0].endswith("Ring her now.") and len(a["explanation"]) == 2
