"""Real SMS (services/sms.py), with a stand-in for Twilio: nothing leaves this computer."""

import asyncio
import urllib.parse

import httpx
import pytest

from app.config import Settings, get_settings
from app.db import jobs_done
from app.services import sms
from tests.conftest import find_patient, new_patient_body
from tests.test_workflow import _ringing_call

M = "/api/v1/mother/otp"
PHONE, CODE = "+2348031234567", "482913"


class Twilio:
    def __init__(self):
        self.asked: list[tuple[str, dict]] = []
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        form = dict(urllib.parse.parse_qsl(request.content.decode()))
        assert request.headers["authorization"].startswith("Basic ")
        what = request.url.path.rsplit("/", 1)[-1]
        self.asked.append((what, form))
        if self.down:
            return httpx.Response(400, json={"code": 21608, "message": f"The number {form['To']} is unverified."})
        if what == "VerificationCheck":
            if form["Code"] == "000000":
                return httpx.Response(404, json={"code": 20404})
            return httpx.Response(200, json={"status": "approved" if form["Code"] == CODE else "pending"})
        return httpx.Response(201, json={"status": "pending"})

    async def was_asked(self, times):
        """Sending starts at the commit, which can come just after the answer. Then a moment for one too many."""
        for _ in range(100):
            if len(self.asked) >= times:
                break
            await asyncio.sleep(0.02)
        await asyncio.sleep(0.05)
        await jobs_done()
        assert len(self.asked) == times

    def got(self, what):
        return [form for name, form in self.asked if name == what]


@pytest.fixture
def twilio(monkeypatch):
    s, stand_in = get_settings(), Twilio()
    for name, value in {"account_sid": "ACtest", "auth_token": "secret", "verify_sid": "VAtest", "from": "CareLine"}.items():
        monkeypatch.setattr(s, f"twilio_{name}", value)
    monkeypatch.setattr(sms, "transport", httpx.MockTransport(stand_in))
    monkeypatch.setattr(sms, "state", {"sent": 0, "last_error": None})
    return stand_in


async def test_her_code_comes_by_sms_and_never_on_the_screen(nurse, client, twilio, caplog):
    r = await nurse.post("/api/v1/hospital/patients", new_patient_body(full_name="Code Mother", phone=PHONE))
    assert r.status_code == 201, r.text
    shown = (await nurse.get(f"/api/v1/hospital/patients/{r.json()['id']}")).json()
    assert shown["patient"]["code_by_sms"] is True and [c["code_by_sms"] for c in shown["emergency_contacts"]] == [True]
    amaka = (await nurse.get(f"/api/v1/hospital/patients/{await find_patient(nurse, 'Amaka')}")).json()["patient"]
    assert amaka["code_by_sms"] is False  # a made-up number: no SMS can reach it
    c = client()
    r = await c.post(f"{M}/request", {"phone": "0803 123 4567"}, csrf=False)
    await twilio.was_asked(1)
    assert r.status_code == 202 and "dev_code" not in r.json() and "DEV ONLY" not in caplog.text
    assert twilio.got("Verifications") == [{"To": PHONE, "Channel": "sms"}]

    for wrong in ("111111", "000000"):
        assert (await c.post(f"{M}/verify", {"phone": PHONE, "code": wrong}, csrf=False)).status_code == 400
    assert (await c.post(f"{M}/verify", {"phone": PHONE, "code": CODE}, csrf=False)).status_code == 200
    assert [x["first_name"] for x in (await c.get("/api/v1/mother/me")).json()["records"]] == ["Code"]
    # The same code does not open it twice, even if Twilio would say yes again.
    assert (await client().post(f"{M}/verify", {"phone": PHONE, "code": CODE}, csrf=False)).status_code == 400

    # Twilio refuses: she is not told (that would show who is registered), but the admin sees why.
    twilio.down = True
    again = await c.post(f"{M}/request", {"phone": PHONE}, csrf=False)
    await twilio.was_asked(5)
    assert again.json() == r.json()
    assert sms.state["last_error"] == "Twilio error 21608" and PHONE not in caplog.text


async def test_unknown_and_demo_numbers_cost_nothing(client, twilio):
    c = client()
    unknown = await c.post(f"{M}/request", {"phone": "08099990000"}, csrf=False)
    demo = await c.post(f"{M}/request", {"phone": "+2348000000001"}, csrf=False)
    await twilio.was_asked(0)
    assert twilio.asked == [] and "dev_code" not in unknown.json()
    code = demo.json()["dev_code"]
    assert (await c.post(f"{M}/verify", {"phone": "+2348000000001", "code": code}, csrf=False)).status_code == 200


@pytest.mark.parametrize("down, status", [(False, "sent"), (True, "failed")])
async def test_a_danger_sign_sends_a_real_sms_to_the_clinic(nurse, voice, owner_db, twilio, down, status):
    twilio.down = down
    clinic = "UPDATE hospitals SET phone = $1 WHERE slug = 'abakpa-phc'"
    await owner_db.execute(clinic, "+2348035590070")  # the demo clinic's own number is made up: it gets no SMS
    pid = await find_patient(nurse, "Amaka")
    call = await _ringing_call(nurse, pid)
    r = await voice.post(f"/api/voice/calls/{call}/symptoms", json={"symptoms": [
        {"code": "vaginal_bleeding", "present": True, "confidence": 0.95, "patient_words": "I am bleeding"}]})
    assert r.json()["level"] == "red" and "health_worker_sms" in r.json()["alerts_sent"]
    await twilio.was_asked(1)
    await owner_db.execute(clinic, "+2348000000090")
    [message] = twilio.got("Messages.json")
    assert message["From"] == "CareLine" and message["To"].startswith("+234")
    assert "ABK/0001" in message["Body"] and "Amaka" not in message["Body"] and "bleed" not in message["Body"]
    assert await owner_db.fetchval("SELECT n.status FROM notifications n JOIN alerts a ON a.id = n.alert_id "
                                   "WHERE a.call_id = $1 AND n.channel = 'sms'", call) == status
    await voice.post(f"/api/voice/calls/{call}/complete", json={"summary": "", "transcript": [], "outcome": "completed"})


def test_production_does_not_need_an_sms_company():
    with pytest.raises(ValueError) as e:  # the other development values are still refused
        Settings(_env_file=None, env="prod", twilio_account_sid="", twilio_auth_token="", twilio_verify_sid="")
    assert "TWILIO" not in str(e.value) and "CARELINE_DATA_KEYS" in str(e.value)


# --- forgotten passwords --------------------------------------------------------------

async def test_facility_admin_gives_a_new_password(client):
    boss, clinician = client(), client()
    await boss.login("admin.abakpa@demo.careline.ng")
    made = (await boss.post("/api/v1/hospital/staff", {"full_name": "Forgetful Nurse", "email": "forgot@demo.careline.ng",
                                                       "role": "nurse"})).json()
    await clinician.login("forgot@demo.careline.ng", password=made["temporary_password"])
    url = f"/api/v1/hospital/staff/{made['user_id']}/reset-password"
    assert (await clinician.post(url)).status_code == 403  # she must change hers first, and is no admin
    r = await boss.post(url)
    assert r.status_code == 200, r.text
    assert (await clinician.get("/api/v1/auth/me")).status_code == 401  # signed out everywhere
    old = await client().post("/api/v1/auth/login", {"email": "forgot@demo.careline.ng", "password": made["temporary_password"],
                                                     "portal": "hospital"}, csrf=False)
    assert old.status_code == 401
    out = await client().login("forgot@demo.careline.ng", password=r.json()["temporary_password"])
    assert out["must_change_password"]


async def test_one_facility_cannot_open_another(client, nurse, other_nurse, admin, owner_db):
    boss = client()
    await boss.login("admin.abakpa@demo.careline.ng")
    stranger = (await other_nurse.get("/api/v1/hospital/staff")).json()[0]["user_id"]
    assert (await boss.post(f"/api/v1/hospital/staff/{stranger}/reset-password")).status_code == 404
    # Someone who works at a second facility too: this facility alone may not change the password.
    made = (await boss.post("/api/v1/hospital/staff", {"full_name": "Two Places", "email": "two@demo.careline.ng",
                                                       "role": "nurse"})).json()
    await owner_db.execute("INSERT INTO hospital_memberships (id, user_id, hospital_id, role, is_active) SELECT "
                           "gen_random_uuid(), $1, hospital_id, 'nurse', true FROM hospital_memberships WHERE user_id = $2",
                           made["user_id"], stranger)
    assert (await boss.post(f"/api/v1/hospital/staff/{made['user_id']}/reset-password")).status_code == 409
    assert (await nurse.post(f"/api/v1/hospital/staff/{made['user_id']}/reset-password")).status_code == 403
    r = await admin.post(f"/api/v1/admin/users/{made['user_id']}/reset-password")
    assert r.status_code == 200 and (await client().login("two@demo.careline.ng", password=r.json()["temporary_password"]))


# --- a phone line, but made-up numbers ----------------------------------------------------------------------------------

async def test_a_made_up_number_is_never_rung_and_never_gets_an_sms(client, nurse, twilio, monkeypatch):
    """With a real phone line and real SMS, the demo patients still answer on their own page. A real patient's phone rings."""
    from app.services import scheduler, telephony
    s, rung = get_settings(), []
    monkeypatch.setattr(s, "telephony", "livekit")
    for k, v in (("livekit_url", "wss://example.livekit.cloud"), ("livekit_api_key", "key"), ("livekit_api_secret", "s" * 40)):
        monkeypatch.setattr(s, k, v)

    async def ring(self, call_id, call_type):
        rung.append((self.name, str(call_id)))
    monkeypatch.setattr(telephony.LiveKitTelephony, "place_call", ring)
    monkeypatch.setattr(telephony.SimulatedTelephony, "place_call", ring)

    real = (await nurse.post("/api/v1/hospital/patients", new_patient_body(full_name="Real Phone", phone="+2348035590077"))).json()["id"]
    demo = (await nurse.post("/api/v1/hospital/patients", new_patient_body(full_name="Made Up", phone="+2348000000555"))).json()["id"]
    for patient, how, on_screen in ((real, "livekit", False), (demo, "simulated", True)):
        r = await nurse.post(f"/api/v1/hospital/patients/{patient}/call-now")
        assert r.status_code == 201, r.text
        assert [n for n, c in rung if c == r.json()["call_id"]] == [how]
        assert (await nurse.get(f"/api/v1/hospital/patients/{patient}")).json()["no_phone_line"] is on_screen
    assert scheduler.state["last_error"] is None

    monkeypatch.setattr(s, "env", "prod")
    r = await client().post(f"{M}/request", {"phone": "08000000555"}, csrf=False)
    assert r.json() == {"by_sms": False, "message": "Enter the sign-in code your clinic gave you."}
    assert not telephony.is_demo_number("+2348035590077") and not twilio.got("Verifications")
