"""On 25 December a nurse clicked "Let the AI call" several times. The page blamed her patient's consent, and the clicks that were too many
rang her again half an hour and an hour later."""

import asyncio
import uuid

import pytest

from app.services import scheduler, telephony
from tests.conftest import new_patient_body

H = "/api/v1/hospital"


@pytest.fixture
async def mother(nurse, request):
    n = abs(hash(request.node.name)) % 10**6
    r = await nurse.post(f"{H}/patients", new_patient_body(full_name="Often Clicked", phone=f"+234807{n:07d}"))
    return r.json()["id"]


async def rows(owner_db, pid):
    calls = await owner_db.fetch("SELECT id, status, call_type FROM calls WHERE patient_id = $1 ORDER BY created_at", uuid.UUID(pid))
    waiting = await owner_db.fetchval("SELECT count(*) FROM follow_ups WHERE patient_id = $1 AND reason = $2 AND status IN "
                                      "('scheduled', 'dispatching')", uuid.UUID(pid), scheduler.CALL_NOW)
    return calls, waiting


async def test_many_clicks_at_once_are_one_call(nurse, mother, owner_db, monkeypatch):
    rung = []

    async def ring(self, call_id, call_type):
        rung.append(str(call_id))
    monkeypatch.setattr(telephony.SimulatedTelephony, "place_call", ring)
    url = f"{H}/patients/{mother}/call-now"
    answers = await asyncio.gather(*[nurse.post(url) for _ in range(15)], *[scheduler.run_once() for _ in range(3)])
    answers = [a for a in answers if not isinstance(a, int)]
    assert sorted(a.status_code for a in answers) == [200] * 14 + [201]
    [call_id] = {a.json()["call_id"] for a in answers}
    calls, waiting = await rows(owner_db, mother)
    assert [str(c["id"]) for c in calls] == rung == [call_id] and waiting == 0  # and nothing is left that rings her later
    await scheduler.run_once()
    assert len(rung) == 1


async def test_the_click_does_not_wait_for_the_scheduler(nurse, mother, monkeypatch):
    """The clocks of the server and the database differ a little, so the scheduler did not see the request until its next round."""
    async def sees_nothing(limit=20):
        return 0
    monkeypatch.setattr(scheduler, "run_once", sees_nothing)
    r = await nurse.post(f"{H}/patients/{mother}/call-now")
    assert r.status_code == 201 and r.json()["call_id"] and r.json()["already"] is False


async def test_a_nurse_and_the_ai_do_not_ring_her_together(nurse, mother, owner_db, monkeypatch):
    from app.services import webcall
    monkeypatch.setattr(webcall, "talk_pass", lambda call, who: {"token": f"{who}:{call}"})
    answers = await asyncio.gather(nurse.post(f"{H}/patients/{mother}/call-now"), nurse.post(f"{H}/phone/call", {"patient_id": mother}),
                                   return_exceptions=True)
    calls, _ = await rows(owner_db, mother)
    assert len(calls) == 1, answers


async def test_the_page_says_the_true_reason(nurse, mother, owner_db, monkeypatch):
    url = f"{H}/patients/{mother}/call-now"

    async def line_is_down(self, call_id, call_type):
        raise OSError("no line")
    with monkeypatch.context() as m:
        m.setattr(telephony.SimulatedTelephony, "place_call", line_is_down)
        r = await nurse.post(url)
    assert r.status_code == 503 and "could not be started" in r.json()["detail"] and "consent" not in r.text
    calls, waiting = await rows(owner_db, mother)
    assert [c["status"] for c in calls] == ["failed"] and waiting == 0  # nothing rings her later by itself
    assert (await nurse.post(url)).status_code == 201  # and it does not block the next try
    await nurse.post(f"{H}/patients/{mother}/consents", {"consent_type": "automated_calls", "granted": False})
    await owner_db.execute("UPDATE calls SET status = 'completed' WHERE patient_id = $1", uuid.UUID(mother))
    r = await nurse.post(url)
    assert r.status_code == 409 and "not consented" in r.json()["detail"]


async def test_ten_calls_in_ten_minutes_are_enough(nurse, mother, owner_db):
    url = f"{H}/patients/{mother}/call-now"
    for _ in range(10):
        assert (await nurse.post(url)).status_code == 201
        assert (await nurse.post(url)).status_code == 200  # a click that starts nothing does not count
        await owner_db.execute("UPDATE calls SET status = 'no_answer' WHERE patient_id = $1", uuid.UUID(mother))
    r = await nurse.post(url)
    assert r.status_code == 429 and "Often was called 10 times" in r.json()["detail"]
    assert len((await rows(owner_db, mother))[0]) == 10


async def test_a_waiting_request_is_dropped_when_she_is_on_the_phone(nurse, mother, owner_db):
    """What the old clicks left behind."""
    first = (await nurse.post(f"{H}/patients/{mother}/call-now")).json()["call_id"]
    await owner_db.execute("INSERT INTO follow_ups (id, hospital_id, patient_id, call_type, scheduled_at, status, attempts, reason, last_error, created_at) "
                           "SELECT gen_random_uuid(), hospital_id, patient_id, 'checkin', now() - interval '1 minute', 'scheduled', 0, reason, '', now() "
                           "FROM follow_ups WHERE patient_id = $1 AND reason = $2", uuid.UUID(mother), scheduler.CALL_NOW)
    await scheduler.run_once(limit=100)
    calls, waiting = await rows(owner_db, mother)
    assert [str(c["id"]) for c in calls] == [first] and waiting == 0


async def test_saving_a_call_for_later_twice_is_one_call(nurse, mother, owner_db):
    body = {"scheduled_at": "2027-03-01T10:00:00+01:00", "reason": "Blood pressure"}
    made = await asyncio.gather(*[nurse.post(f"{H}/patients/{mother}/follow-ups", body) for _ in range(5)])
    assert {r.status_code for r in made} == {201} and len({r.json()["id"] for r in made}) == 1
