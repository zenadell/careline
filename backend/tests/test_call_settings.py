"""Call settings in the admin portal, calls nobody answered, and the private line to the voice agent on LiveKit's server.
Nothing here uses the network: the line is asked directly, the way LiveKit hands over a question."""

import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import asyncpg
import pytest

from app.services import scheduler, voice_line, webcall
from app.services.appointments import LAGOS
from app.services.voice_line import Line, pack, unpack
from tests.test_frontend_needs import H, _claims, detail, register, sign_in_mother

A = "/api/v1/admin"


@pytest.fixture
async def settings(admin):
    """Change the call settings for one test, then put them back."""
    before = (await admin.get(f"{A}/call-settings")).json()

    async def change(**fields):
        r = await admin.patch(f"{A}/call-settings", fields)
        assert r.status_code == 200, r.text
        return r.json()
    yield change
    before.pop("updated_at")
    await change(**before)


async def ring(nurse, name="Line Mother", **over) -> dict:
    pid = await register(nurse, full_name=name, **over)
    return {"patient": pid, **(await nurse.post(f"{H}/patients/{pid}/call-now")).json()}


async def ask(line: Line, method: str, path: str, body=None, number=None, piece=12_000, caller="careline-agent"):
    question = pack({"method": method, "path": path, "body": json.dumps(body) if body is not None else ""})
    parts = [question[i:i + piece] for i in range(0, len(question), piece)]
    number, answer = number or uuid.uuid4().hex, ""
    for i, data in enumerate(parts):
        answer = await line.answer(SimpleNamespace(caller_identity=caller, payload=json.dumps(
            {"number": number, "piece": i, "of": len(parts), "data": data})))
    told = unpack(answer)
    return told["status"], json.loads(told["body"])


# --- settings -----------------------------------------------------------------------------------------------------------

async def test_only_the_platform_admin_changes_how_careline_calls(admin, nurse, settings, app_db):
    s = (await admin.get(f"{A}/call-settings")).json()
    assert s["automatic_calls"] and (s["ring_minutes"], s["tries"], s["retry_minutes"]) == (5, 3, 120)
    assert s["agent_place"] == "computer"
    assert (await settings(tries=2, jokes=False))["tries"] == 2
    entry = next(e for e in (await admin.get(f"{A}/audit")).json() if e["action"] == "call_settings.updated")
    assert entry["details"] == {"tries": 2, "jokes": False}
    for wrong in ({"ring_minutes": 0}, {"tries": 9}, {"agent_place": "moon"}, {"unknown": 1}):
        assert (await admin.patch(f"{A}/call-settings", wrong)).status_code == 422
    assert (await nurse.get(f"{A}/call-settings")).status_code in (401, 403)
    assert (await nurse.patch(f"{A}/call-settings", {"tries": 5})).status_code in (401, 403)
    # and the database itself refuses: only the platform's own scope may write
    async with app_db.transaction():
        await app_db.execute("SELECT set_config('app.scope', 'hospital', true)")
        assert await app_db.execute("UPDATE call_settings SET tries = 5") == "UPDATE 0"
        assert await app_db.fetchval("SELECT tries FROM call_settings") == 2


async def test_the_admin_sets_a_clinics_time_languages_and_voice(admin, nurse):
    clinic = next(h for h in (await admin.get(f"{A}/hospitals")).json() if h["slug"] == "abakpa-phc")
    url, before = f"{A}/hospitals/{clinic['id']}", {k: clinic[k] for k in ("voice", "checkin_time", "languages")}
    r = await admin.patch(url, {"checkin_time": "11:30", "languages": ["en", "ig"]})
    assert r.status_code == 200 and (r.json()["checkin_time"], r.json()["languages"]) == ("11:30", ["en", "ig"])
    assert (await nurse.get(f"{H}/settings")).json()["checkin_time"] == "11:30"
    for wrong in ({"checkin_time": "23:00"}, {"languages": []}, {"phone": "+2348030000000"}, {"address": "elsewhere"}):
        assert (await admin.patch(url, wrong)).status_code == 422
    assert (await admin.patch(url, before)).status_code == 200


async def test_paused_calls_leave_only_the_staff_button_and_the_family(nurse, settings, owner_db):
    pid = await register(nurse, full_name="Paused Mother")
    await settings(automatic_calls=False)
    await owner_db.execute("UPDATE follow_ups SET scheduled_at = now() WHERE patient_id = $1", uuid.UUID(pid))
    await scheduler.run_once(limit=100)
    assert not [c for c in (await nurse.get(f"{H}/calls")).json() if c["patient_id"] == pid]
    assert (await nurse.post(f"{H}/patients/{pid}/call-now")).status_code == 201
    calls = [c for c in (await nurse.get(f"{H}/calls")).json() if c["patient_id"] == pid]
    assert len(calls) == 1
    await nurse.post(f"/api/v1/dev/calls/{calls[0]['id']}/simulate", {"outcome": "completed", "symptoms": [
        {"code": "convulsions", "present": True, "confidence": 0.95}]})
    await scheduler.run_once(limit=100)  # a danger sign: her family is still rung
    assert "family_alert" in {c["call_type"] for c in (await nurse.get(f"{H}/calls")).json() if c["patient_id"] == pid}


async def test_the_jokes_and_sounds_reach_the_voice_agent(nurse, voice, settings):
    call = (await ring(nurse, "Sound Mother"))["call_id"]
    c = (await voice.get(f"/api/voice/calls/{call}/context")).json()
    assert c["clinic_sounds"] and c["small_sounds"] and c["jokes"]
    await settings(clinic_sounds=False, jokes=False)
    c = (await voice.get(f"/api/voice/calls/{call}/context")).json()
    assert (c["clinic_sounds"], c["small_sounds"], c["jokes"]) == (False, True, False)


# --- calls that nobody answered ----------------------------------------------------------------------------------------

async def test_a_phone_does_not_ring_for_ever(nurse, settings, owner_db):
    await settings(retry_minutes=60)
    late, old, broken, fresh = [await ring(nurse, f"{n} Mother") for n in ("Late", "Old", "Broken", "Fresh")]
    for call, ago in ((late, "6 minutes"), (old, "3 hours")):
        await owner_db.execute(f"UPDATE calls SET created_at = now() - interval '{ago}' WHERE id = $1", uuid.UUID(call["call_id"]))
    await owner_db.execute("UPDATE calls SET status = 'in_progress', started_at = now() - interval '2 hours' WHERE id = $1",
                           uuid.UUID(broken["call_id"]))
    await scheduler.close_unfinished(ring_minutes=5)

    async def now(c):
        fu = next(f for f in (await detail(nurse, c["patient"]))["follow_ups"] if f["id"] == c["id"])
        return (await nurse.get(f"{H}/calls/{c['call_id']}")).json()["status"], fu["status"], fu["scheduled_at"]
    status, follow_up, at = await now(late)
    assert (status, follow_up) == ("no_answer", "scheduled")  # tried again, after the time in the call settings
    assert datetime.fromisoformat(at) > datetime.now(timezone.utc) + timedelta(minutes=55)
    assert (await now(old))[:2] == ("no_answer", "no_answer")  # hours ago: nobody is rung for it now
    assert (await now(broken))[:2] == ("failed", "failed")
    assert (await now(fresh))[0] == "ringing"


# --- the private line --------------------------------------------------------------------------------------------------

async def test_the_agent_asks_over_the_private_line(nurse):
    call = await ring(nurse)
    line, api = Line("careline-line-x", call["call_id"]), f"/api/voice/calls/{call['call_id']}"
    status, context = await ask(line, "GET", f"{api}/context")
    assert status == 200 and context["patient"]["name"] == "Line Mother" and line.ready.is_set()

    # asked again on a bad line (the same number): the same answer, and it is written once
    said = {"symptoms": [{"code": "severe_headache", "present": True, "confidence": 0.9}]}
    first = await ask(line, "POST", f"{api}/symptoms", said, number="n1")
    assert first[0] == 200 and await ask(line, "POST", f"{api}/symptoms", said, number="n1") == first
    shown = (await nurse.get(f"{H}/calls/{call['call_id']}")).json()
    assert len(shown["symptoms"]) == 1

    # a long conversation goes over in pieces
    talk = [{"role": "user", "text": f"{i} {uuid.uuid4()}", "at": "2026-12-23T10:00:00+00:00"} for i in range(300)]
    status, _ = await ask(line, "POST", f"{api}/complete", {"summary": "Fine.", "transcript": talk, "outcome": "completed"},
                          piece=2_000)
    assert status == 200 and (await nurse.get(f"{H}/calls/{call['call_id']}")).json()["status"] == "completed"
    assert (await ask(line, "POST", f"{api}/symptoms", {"nonsense": 1}))[0] == 422  # refused like anywhere else


async def test_a_line_reaches_only_its_own_call(nurse):
    call, other = await ring(nurse, "Own Mother"), await ring(nurse, "Other Mother")
    line = Line("careline-line-x", call["call_id"])
    for path in (f"/api/voice/calls/{other['call_id']}/context", "/api/v1/hospital/patients", "/api/voice/calls/inbound",
                 f"/api/voice/calls/{call['call_id']}/context/../../{other['call_id']}/context",
                 f"/api/voice/calls/{call['call_id']}/context?x=1", f"/api/voice/calls/{call['call_id']}/context\n"):
        assert (await ask(line, "GET", path))[0] == 403, path
    with pytest.raises(PermissionError):
        await ask(line, "GET", f"/api/voice/calls/{call['call_id']}/context", caller="web-caller")

    emergency = Line("careline-line-y")  # the emergency line: the call is created by the first question, then it is this one
    status, new = await ask(emergency, "POST", "/api/voice/calls/inbound", {"caller_phone": "+2348099999999"})
    assert status == 201 and emergency.call_id == new["call_id"]
    assert (await ask(emergency, "POST", "/api/voice/calls/inbound", {"caller_phone": "+2348099999999"}))[0] == 403


@pytest.fixture
def livekit(monkeypatch):
    """LiveKit without the network: which rooms were made and closed."""
    from livekit import api
    from livekit.protocol.agent import Job, JobState
    from livekit.protocol.agent_dispatch import AgentDispatchState

    from app.config import get_settings
    for k, v in (("livekit_url", "wss://example.livekit.cloud"), ("livekit_api_key", "key"), ("livekit_api_secret", "s" * 40)):
        monkeypatch.setattr(get_settings(), k, v)
    made, closed, came, rooms = [], [], [], []

    class Rooms:
        async def create_room(self, r):
            made.append(r)

        async def delete_room(self, r):
            closed.append(r.room)

        async def list_rooms(self, _):
            return api.ListRoomsResponse(rooms=[api.Room(name=n) for n in rooms])

    class Agents:
        async def list_dispatch(self, room):  # she is not there yet the first time we ask
            came.append(room)
            return [api.AgentDispatch(state=AgentDispatchState(jobs=[Job(state=JobState(started_at=len(came) - 1))]))]

    class Api:
        room, agent_dispatch = Rooms(), Agents()

        def __init__(self, *_): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *_): ...

    async def no_network(self):
        await self.over.wait()
    monkeypatch.setattr(api, "LiveKitAPI", Api)
    monkeypatch.setattr(Line, "_stay", no_network)
    yield SimpleNamespace(made=made, closed=closed, came=came, rooms=rooms, Agents=Agents)
    for line in list(voice_line._lines.values()):
        line.over.set()


async def planned(nurse, owner_db, name, phone) -> dict:
    """A call that nobody is waiting for: it was planned, and now it is time."""
    pid = await register(nurse, full_name=name, phone=phone)
    at = (datetime.now(LAGOS) + timedelta(hours=1)).isoformat()
    fu = (await nurse.post(f"{H}/patients/{pid}/follow-ups", json={"scheduled_at": at, "reason": "Weekly check"})).json()["id"]
    await owner_db.execute("UPDATE follow_ups SET scheduled_at = now() - interval '1 second' WHERE id = $1", uuid.UUID(fu))
    await scheduler.run_once()
    return {"call_id": str(await owner_db.fetchval("SELECT id FROM calls WHERE follow_up_id = $1", uuid.UUID(fu)))}


async def test_a_call_somebody_waits_for_rings_at_once(client, nurse, settings, livekit):
    """25 December: a nurse pressed the button, and it took a minute until the call began. The agent wakes up while it rings."""
    M, phone = "/api/v1/mother/call", "+2348033330077"
    await settings(agent_place="server")
    call = await ring(nurse, "Quick Mother", phone=phone)
    key, her = call["call_id"], await sign_in_mother(client, phone)
    assert not voice_line._lines[f"careline-line-{key}"].ready.is_set()
    assert (await her.get(M)).json() == {"ringing": True, "nurse": None}
    assert (await nurse.get(f"{H}/calls/{key}")).json()["getting_ready"] is False
    await asyncio.sleep(0)
    assert f"careline-web-{key}" in [r.name for r in livekit.made]  # it is on its way
    assert (await her.post(f"{M}/decline")).status_code == 200
    await asyncio.sleep(0.05)
    assert uuid.UUID(key) not in voice_line._at_once


async def test_the_agent_wakes_up_when_a_nurse_opens_a_patient(nurse, settings, livekit, monkeypatch):
    ready = "/api/v1/hospital/phone/ready"
    monkeypatch.setattr(voice_line, "_awake_until", 0.0)
    assert (await nurse.post(ready)).json() == {"ok": True}
    await asyncio.sleep(0.05)
    assert not livekit.made  # the agent on the laptop never sleeps
    await settings(agent_place="server")
    for _ in range(3):  # every nurse, every patient: it is woken once
        assert (await nurse.post(ready)).status_code == 200
    await asyncio.sleep(1.2)
    assert [json.loads(r.agents[0].metadata) for r in livekit.made] == [{"wake": True}] and not voice_line._lines

    async def broken():
        raise OSError("no internet")
    monkeypatch.setattr(voice_line, "_awake_until", 0.0)
    monkeypatch.setattr(voice_line, "wake", broken)
    assert (await nurse.post(ready)).status_code == 200  # the page does not notice
    await asyncio.sleep(0.05)
    assert voice_line._awake_until == 0.0  # and the next one tries again


async def test_a_planned_call_waits_for_the_agent(client, nurse, settings, livekit, owner_db):
    M, phone = "/api/v1/mother/call", "+2348033330088"
    await settings(agent_place="server")
    call = await planned(nurse, owner_db, "Waking Mother", phone)
    key, her = call["call_id"], await sign_in_mother(client, phone)
    await asyncio.sleep(0)
    room = next(r for r in livekit.made if r.name == f"careline-web-{key}")
    sent = json.loads(room.agents[0].metadata)
    assert room.agents[0].agent_name == "careline-server"
    assert sent == {"call_id": key, "web": True, "line": f"careline-line-{key}"}  # no name, phone number or health data

    assert (await her.get(M)).json() == {"ringing": False, "nurse": None}  # the agent is still waking up
    assert (await nurse.get(f"{H}/calls/{key}")).json()["getting_ready"] is True  # and the clinic sees why
    await ask(voice_line._lines[f"careline-line-{key}"], "GET", f"/api/voice/calls/{key}/context")
    assert (await her.get(M)).json() == {"ringing": True, "nurse": None}
    assert (await nurse.get(f"{H}/calls/{key}")).json()["getting_ready"] is False

    claims = _claims((await her.post(f"{M}/answer")).json()["token"])
    agent = claims["roomConfig"]["agents"][0]
    assert agent["agentName"] == "careline-server" and json.loads(agent["metadata"]) == sent
    assert (await her.post(f"{M}/decline")).status_code == 200  # the agent stops waiting
    await asyncio.sleep(0.05)
    assert f"careline-web-{key}" in livekit.closed and f"careline-line-{key}" not in voice_line._lines


async def test_a_slow_agent_does_not_keep_a_call_from_ringing(client, nurse, settings, livekit, owner_db):
    M, phone = "/api/v1/mother/call", "+2348033330099"
    await settings(agent_place="server")
    key, her = (await planned(nurse, owner_db, "Slow Mother", phone))["call_id"], await sign_in_mother(client, phone)
    assert (await her.get(M)).json() == {"ringing": False, "nurse": None}
    await owner_db.execute("UPDATE calls SET created_at = now() - interval '41 seconds' WHERE id = $1", uuid.UUID(key))
    assert (await her.get(M)).json() == {"ringing": True, "nurse": None}


async def test_after_a_restart_the_backend_is_back_in_its_calls(client, nurse, settings, livekit):
    """24 December, 18:56: restarted while Chinedu was on the phone. For the clinic, his call never ended."""
    key, over = (await ring(nurse, "Restart Mother"))["call_id"], str(uuid.uuid4())
    livekit.rooms += [f"careline-line-{key}", f"careline-line-{over}", f"careline-web-{over}", "careline-wake-x", "careline-line-emergency-+234"]
    await voice_line.back_into_running_calls()
    assert list(voice_line._lines) == [f"careline-line-{key}"]
    line = voice_line._lines[f"careline-line-{key}"]
    assert (await ask(line, "POST", f"/api/voice/calls/{key}/status", {"status": "in_progress"}))[0] == 200  # the agent goes on as before
    line.over.set()  # and once it has gone without a word, the clinic knows it
    await asyncio.sleep(0.2)
    assert (await nurse.get(f"{H}/calls/{key}")).json()["status"] == "failed"


async def test_waking_her_up_before_a_demo(admin, livekit, monkeypatch):
    r = await admin.post(f"{A}/voice-agent/wake")
    assert r.status_code == 200 and r.json()["seconds"] < 5 and len(livekit.came) == 2
    assert json.loads(livekit.made[-1].agents[0].metadata) == {"wake": True} and not voice_line._lines  # no line: no call

    async def nobody_comes(self, room):
        return []
    monkeypatch.setattr(livekit.Agents, "list_dispatch", nobody_comes)
    monkeypatch.setattr(voice_line, "WAKES_UP_IN", 0.05)
    r = await admin.post(f"{A}/voice-agent/wake")
    assert r.status_code == 504 and "This computer" in r.json()["detail"]


async def test_the_readable_log_comes_back_only_for_testing(nurse, voice, monkeypatch, tmp_path):
    from app.config import Settings, get_settings
    call = (await ring(nurse, "Log Mother"))["call_id"]
    url, files = f"/api/voice/calls/{call}/log", {"files": {"20261223-checkin-1.txt": "hello", "20261223-checkin-1.json": "{}"}}
    assert (await voice.post(url, json=files)).status_code == 404  # off
    monkeypatch.setattr(get_settings(), "call_log_dir", str(tmp_path))
    assert (await voice.post(url, json=files)).status_code == 200
    assert (tmp_path / "20261223-checkin-1.txt").read_text() == "hello"
    for name in ("../x.txt", "a/b.txt", ".env", "x.py", ""):
        assert (await voice.post(url, json={"files": {name: "bad"}})).status_code == 422
    with pytest.raises(ValueError, match="CARELINE_CALL_LOG_DIR"):
        Settings(env="prod", call_log_dir="logs")
    with pytest.raises(ValueError, match="prod"):
        Settings(env="production")


async def test_the_claim_functions_belong_to_the_scheduler(app_db):
    with pytest.raises(asyncpg.UndefinedFunctionError):
        await app_db.fetch("SELECT * FROM claim_due_follow_ups(1)")  # the old one is gone
    assert webcall.send_ahead and await app_db.fetch("SELECT * FROM unfinished_calls(100000)") is not None


async def test_she_is_told_that_it_is_her_birthday_and_never_the_date(nurse, voice):
    """The voice agent wishes her a happy birthday. It gets a yes or no, not her date of birth."""
    today = datetime.now(LAGOS).date()
    for n, (born, yes) in enumerate([(today.replace(year=1998, day=min(today.day, 28)), today.day <= 28), (today.replace(year=1998, month=today.month % 12 + 1, day=5), False)]):
        call = await ring(nurse, f"Birthday Mother {n}", date_of_birth=born.isoformat())
        patient = (await voice.get(f"/api/voice/calls/{call['call_id']}/context")).json()["patient"]
        assert patient["birthday"] is yes and "1998" not in str(patient)
