"""A woman in danger is never left alone: a nurse comes on the call on which the AI stays with her (services/nurse_wanted.py)."""

import json
import uuid

import pytest

from app.services import nurse_wanted, push, scheduler, voice_line
from tests.conftest import by_sms, new_patient_body
from tests.test_help import SWEAR, H, V, alert_of, danger, family_call, help_her, nsukka  # noqa: F401
from tests.test_push import Browser, service  # noqa: F401
from tests.test_nurse_calls import HER, NURSE, PHONE, room, until  # noqa: F401

WATER = [{"code": "water_broke", "present": True, "confidence": 0.95, "patient_words": "my water just broke"}]


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(nurse_wanted, "LOOKS", 0.02)
    monkeypatch.setattr(nurse_wanted, "PHONES_AGAIN", 0.05)
    monkeypatch.setattr(nurse_wanted, "AND_AFTER_THE_CALL", 0.05)


async def wanted(c, name=None):
    out = (await c.get(PHONE)).json()["wanted"]
    return [w for w in out if w["name"] == name] if name else out


async def test_the_moment_it_is_red_the_clinic_rings(nurse, other_nurse, voice):
    _, call, _ = await danger(nurse, voice, "Alone Now")
    [w] = await wanted(nurse, "Alone Now")
    assert w["need"] == "join" and w["rings"] and w["weeks"] == 24 and any("headache" in s for s in w["signs"])
    assert not await wanted(other_nurse, "Alone Now")  # only her own clinic, for now
    out = await help_her(voice, call, can_go=False)
    assert out["nurse"] == "asked" and out["nurse_at"] == "Abakpa Primary Health Centre" and out["nurse_name"] == ""
    assert "ringing Emeka Test (husband)" in (await wanted(nurse, "Alone Now"))[0]["family"]
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


async def test_a_nurse_comes_on_the_same_call_and_the_ai_leaves(nurse, voice, room, owner_db):  # noqa: F811
    pid, call, _ = await danger(nurse, voice, "Joined Mother")
    await help_her(voice, call, can_go=False)
    room.update({HER})
    [w] = await wanted(nurse, "Joined Mother")
    r = await nurse.post(f"{PHONE}/join/{w['alert_id']}")
    assert r.status_code == 200 and r.json()["token"] == f"{NURSE}:{call}" and r.json()["joins"], r.text
    assert (await nurse.post(f"{PHONE}/join/{w['alert_id']}")).status_code == 409  # one nurse
    assert not await wanted(nurse, "Joined Mother")
    # She has pressed the button and is not there yet: nothing else is claimed, and the case is still open.
    out = await help_her(voice, call)
    assert out["nurse"] == "joining" and out["nurse_name"] and (await alert_of(nurse, call))["status"] == "open"
    room.add(NURSE)

    async def taken():
        return (await alert_of(nurse, call))["status"] == "acknowledged"
    assert await until(taken)
    # The AI reports and goes. The call goes on.
    said = [{"role": "user", "text": "my water just broke"}]
    await voice.post(f"{V}/{call}/complete", json={"summary": "Her water broke, she is alone.", "transcript": said, "outcome": "completed"})
    await voice.post(f"{V}/{call}/complete", json={"summary": "The call broke off. Please call back.", "outcome": "failed"})  # voice_line.py
    row = next(c for c in (await nurse.get(f"{H}/calls")).json() if c["id"] == call)
    assert row["status"] == "in_progress"
    assert (await nurse.post(f"{PHONE}/{call}/hang-up")).json() == {"talked": True}
    assert (await nurse.post(f"{PHONE}/{call}/note", {"text": "Ambulance of the clinic is on its way."})).status_code == 200
    a = await alert_of(nurse, call)
    assert a["call"]["summary"] == "Her water broke, she is alone.\n\nThe nurse who took over: Ambulance of the clinic is on its way."
    assert "The nurse came on her call and took over from the AI" in [d["text"] for d in a["done"]]
    assert json.loads(json.dumps(said)) == said and await owner_db.fetchval("SELECT status FROM calls WHERE id = $1", uuid.UUID(call)) == "completed"


async def test_she_hangs_up_while_the_nurse_talks_to_her(nurse, voice, room):  # noqa: F811
    _, call, _ = await danger(nurse, voice, "Hung Up Mother")
    room.update({HER, NURSE})
    [w] = await wanted(nurse, "Hung Up Mother")
    await nurse.post(f"{PHONE}/join/{w['alert_id']}")
    await until(lambda: _is(nurse, call, "acknowledged"))
    room.discard(HER)

    async def closed():
        return next(c for c in (await nurse.get(f"{H}/calls")).json() if c["id"] == call)["status"] == "completed"
    assert await until(closed)
    assert not await wanted(nurse, "Hung Up Mother")


async def _is(nurse, call, status):
    return (await alert_of(nurse, call))["status"] == status


async def test_the_nurses_page_never_arrives_so_it_rings_again(nurse, voice, room, monkeypatch):  # noqa: F811
    monkeypatch.setattr(nurse_wanted, "CONNECTS_WITHIN", 0.05)
    _, call, _ = await danger(nurse, voice, "Still Waiting")
    room.update({HER})
    [w] = await wanted(nurse, "Still Waiting")
    await nurse.post(f"{PHONE}/join/{w['alert_id']}")

    async def rings_again():
        return await wanted(nurse, "Still Waiting")
    assert (await until(rings_again))[0]["need"] == "join"
    assert (await help_her(voice, call))["nurse"] == "asked"
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


async def test_a_nurse_takes_the_case_and_has_not_talked_to_her(nurse, voice, room):  # noqa: F811
    pid, call, _ = await danger(nurse, voice, "Taken Not Talked")
    a = await alert_of(nurse, call)
    await nurse.post(f"{H}/alerts/{a['id']}/acknowledge")
    out = await help_her(voice, call, can_go=False)
    assert out["nurse"] == "has_case" and out["nurse_name"]
    [w] = await wanted(nurse, "Taken Not Talked")
    assert w["need"] == "join" and not w["rings"]  # nobody else is disturbed, and she can still go to her
    r = await nurse.post(f"{PHONE}/call", {"patient_id": pid})  # "Call her" on any page brings the nurse on that same call
    assert r.status_code == 200 and r.json()["call_id"] == call and r.json()["joins"]
    room.update({HER, NURSE})
    await nurse.post(f"{PHONE}/{call}/hang-up")


async def test_help_that_is_real_stops_the_ringing(nurse, voice):
    pid, call, _ = await danger(nurse, voice, "Can Go Mother")
    await help_her(voice, call, can_go=True)
    assert not await wanted(nurse, "Can Go Mother")
    await help_her(voice, call, can_go=False)  # and then she cannot
    assert await wanted(nurse, "Can Go Mother")
    [his] = await family_call(nurse, pid)
    await voice.post(f"{V}/{his['id']}/family", json={"coming": True})
    assert not await wanted(nurse, "Can Go Mother")
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


async def test_the_line_breaks_and_she_is_still_alone(nurse, voice):
    _, call, _ = await danger(nurse, voice, "Lost Mother")
    await help_her(voice, call, can_go=False)
    await voice.post(f"{V}/{call}/complete", json=SWEAR | {"outcome": "failed"})
    [w] = await wanted(nurse, "Lost Mother")
    assert w["need"] == "call" and w["patient_id"]
    await nurse.post(f"{H}/alerts/{w['alert_id']}/acknowledge")
    assert not await wanted(nurse, "Lost Mother")


async def test_her_clinic_does_not_react_so_the_next_hospital_is_asked(nurse, nsukka, other_nurse, voice, room, owner_db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(nurse_wanted, "NEXT_HOSPITAL_AFTER", 0.1)
    told = []

    async def tell_nurses(hospitals, kind):
        told.append((len(hospitals), kind))
        return set(hospitals)
    monkeypatch.setattr(push, "tell_nurses", tell_nurses)
    _, call, _ = await danger(nurse, voice, "Nobody Reacts")
    await help_her(voice, call, can_go=False)
    a = await alert_of(nurse, call)
    home = await owner_db.fetchval("SELECT hospital_id FROM calls WHERE id = $1", uuid.UUID(call))
    voice_line.in_background(nurse_wanted._look(uuid.UUID(a["id"]), home))

    async def asked():
        return (await help_her(voice, call))["also_asked"]
    assert (await until(asked))[0] == "Nsukka Demo Hospital"  # the nearest one that is not hers
    who = nsukka

    async def rings_there():
        return await wanted(who, "Nobody Reacts")
    [w] = await until(rings_there)
    assert w["from_facility"] == "Abakpa Primary Health Centre" and w["patient_id"] is None and w["need"] == "join"
    theirs = (await who.get(f"{H}/alerts/{w['alert_id']}")).json()
    assert theirs["explanation"][0].startswith("Nobody at Abakpa Primary Health Centre has reacted yet")
    assert told[0] == (1, "nurse") and any(n == 2 for n, _ in told)
    # A nurse there comes on the call. It is a patient of another clinic, and she can still hang up and write her note.
    await owner_db.execute("UPDATE calls SET started_at = NULL WHERE id = $1", uuid.UUID(call))  # she dialled on an ordinary phone
    room.clear()
    room.add(HER)
    assert (await who.post(f"{PHONE}/join/{w['alert_id']}")).status_code == 200
    out = await help_her(voice, call)
    assert (out["nurse"], out["nurse_at"]) == ("joining", "Nsukka Demo Hospital")  # the AI says who is coming, and from where
    room.add(NURSE)

    async def has_her():
        return (await help_her(voice, call))["family_state"] == "hospital"
    assert await until(has_her)
    out = await help_her(voice, call)
    assert out["family_state"] == "hospital" and out["hospital"]["name"] == "Nsukka Demo Hospital"
    assert (await alert_of(nurse, call))["family"] == "hospital" and not await wanted(nurse, "Nobody Reacts")
    assert (await other_nurse.post(f"{PHONE}/{call}/hang-up")).status_code == 404
    assert (await who.post(f"{PHONE}/{call}/hang-up")).json() == {"talked": True}
    assert (await who.post(f"{PHONE}/{call}/note", {"text": "She comes to us."})).status_code == 200
    assert (await until(lambda: _said(told))) and told[-1][1] == "taken"


async def _said(told):
    return told[-1][1] == "taken"


async def test_her_family_is_rung_again_at_once_while_she_waits(nurse, voice, owner_db):
    pid, call, _ = await danger(nurse, voice, "Rung Again Mother")
    await help_her(voice, call, can_go=False)

    async def seconds():
        return await owner_db.fetchval("SELECT extract(epoch FROM scheduled_at - now()) FROM follow_ups WHERE patient_id = $1 "
                                       "AND call_type = 'family_alert' AND status = 'scheduled'", uuid.UUID(pid))
    for _ in range(4):  # more often than after the call
        [ringing] = [c for c in await family_call(nurse, pid) if c["status"] == "ringing"]
        assert (await help_her(voice, call))["family_state"] == "calling"
        await voice.post(f"{V}/{ringing['id']}/complete", json={"summary": "", "transcript": [], "outcome": "no_answer"})
        assert (await help_her(voice, call))["family_state"] == "not_reached" and await seconds() <= 10
        await owner_db.execute("UPDATE follow_ups SET scheduled_at = now() WHERE patient_id = $1 AND status = 'scheduled'", uuid.UUID(pid))
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


@pytest.mark.real_pages
async def test_a_phone_that_is_silent_is_not_counted_on(nurse, voice, client, owner_db):
    """Tim's page was closed on 25 December, so nothing rang anywhere, and she was told for a minute that he was being called."""
    pid, call, family = await danger(nurse, voice, "Silent Husband")
    out = await help_her(voice, call, can_go=False)
    assert out["family_state"] == "calling" and not out["family_hears"] and out["staff"]  # the nurses take charge now, not a minute later
    [w] = [x for x in (await nurse.get(PHONE)).json()["wanted"] if x["patient_id"] == pid]
    assert "cannot be reached by CareLine. Please ring them: +234" in w["family"]
    alert = (await nurse.get(f"{H}/alerts/{w['alert_id']}")).json()
    assert any("Nothing rings at" in d["text"] for d in alert["done"])
    he = client()
    await by_sms(he, family, "family")
    assert (await help_her(voice, call))["family_hears"]
    await owner_db.execute("UPDATE sessions SET last_seen_at = now() - interval '10 minutes' WHERE portal = 'family'")
    assert not (await help_her(voice, call))["family_hears"]
    await owner_db.execute("UPDATE sessions SET push_to = 'x' WHERE portal = 'family'")
    assert (await help_her(voice, call))["family_hears"]
    await owner_db.execute("UPDATE sessions SET push_to = NULL")
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


async def test_one_mother_is_never_rung_twice_at_once(nurse, owner_db):
    r = await nurse.post(f"{H}/patients", new_patient_body(full_name="Three Check-ins", phone="+2348035570077"))
    pid = uuid.UUID(r.json()["id"])
    await owner_db.execute("UPDATE follow_ups SET scheduled_at = now() - interval '1 minute' WHERE id IN "
                           "(SELECT id FROM follow_ups WHERE patient_id = $1 AND status = 'scheduled' LIMIT 3)", pid)
    due = await owner_db.fetchval("SELECT count(*) FROM follow_ups WHERE patient_id = $1 AND scheduled_at < now()", pid)
    assert due > 1
    await scheduler.run_once(limit=100)
    assert await owner_db.fetchval("SELECT count(*) FROM calls WHERE patient_id = $1", pid) == 1
    assert await owner_db.fetchval("SELECT count(*) FROM follow_ups WHERE patient_id = $1 AND last_error = 'she was on another call'", pid) == due - 1


async def test_a_nurses_computer_rings_while_careline_is_closed(nurse, other_nurse, voice, service, owner_db):  # noqa: F811
    """Also after the nurse was signed out because nobody used the page. After signing out by hand nothing rings."""
    mine, theirs = Browser("clinic-desk"), Browser("another-clinic")
    for who, b in ((nurse, mine), (other_nurse, theirs)):
        assert (await who.get(f"{PHONE}/ring")).json()["key"]
        assert (await who.put(f"{PHONE}/ring", b.body | {"show": False})).status_code == 200
    await owner_db.execute("UPDATE sessions SET last_seen_at = now() - interval '3 hours' WHERE portal = 'hospital'")
    home = await owner_db.fetchval("SELECT id FROM hospitals WHERE name = 'Abakpa Primary Health Centre'")
    assert await push.tell_nurses({home}, "nurse") == {home}
    assert service.kinds(mine) == ["nurse"] and not service.kinds(theirs)
    told = mine.open(service.got[-1].content)
    assert told["portal"] == "hospital" and set(told) <= {"kind", "portal"}  # no name on a locked phone
    service.gone.add(mine.endpoint)  # the browser took its yes back
    await push.tell_nurses({home}, "nurse")
    assert not await push.tell_nurses({home}, "nurse")
    await owner_db.execute("UPDATE sessions SET push_to = NULL")


async def test_the_hospital_whose_nurse_talked_to_her_has_the_case(nurse, voice, room, owner_db):  # noqa: F811
    """Her husband says no after the nurse has come: nobody is told to "take charge now" a second time."""
    pid, call, _ = await danger(nurse, voice, "Nurse Was First")
    await help_her(voice, call, can_go=False)
    [his] = await family_call(nurse, pid)
    [w] = await wanted(nurse, "Nurse Was First")
    room.update({HER, NURSE})
    await nurse.post(f"{PHONE}/join/{w['alert_id']}")
    await until(lambda: _is(nurse, call, "acknowledged"))
    await voice.post(f"{V}/{his['id']}/complete", json={"summary": "", "transcript": [], "outcome": "no_answer"})
    a = await alert_of(nurse, call)
    assert a["take_over_at"] is None and a["family"] == "not_reached"
    await nurse.post(f"{PHONE}/{call}/hang-up")
    assert not await wanted(nurse, "Nurse Was First")
