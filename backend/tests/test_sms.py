"""Real SMS (services/sms.py), with a stand-in for Twilio: nothing leaves this computer."""

import json
import re

import httpx
import pytest

from app.config import Settings, get_settings
from app.services import sms
from tests.conftest import SMS_CODE as CODE
from tests.conftest import find_patient, new_patient_body
from tests.test_workflow import _ringing_call

M = "/api/v1/mother/otp"
PHONE = "+2348031234567"


async def test_her_code_comes_by_sms_and_never_on_the_screen(nurse, client, twilio, caplog):
    """Her clinic registered her. She signs in without the clinic, and typing the code also shows that it is her phone."""
    pid = (await nurse.post("/api/v1/hospital/patients", new_patient_body(full_name="Code Mother", phone=PHONE))).json()["id"]
    assert (await nurse.get(f"/api/v1/hospital/patients/{pid}")).json()["patient"]["phone_checked_at"] is None
    c = client()
    r = await c.post(f"{M}/request", {"phone": "0803 123 4567"}, csrf=False)
    assert r.status_code == 202 and "dev_code" not in r.json() and "DEV ONLY" not in caplog.text
    assert twilio.got("Verifications") == [{"To": PHONE, "Channel": "sms"}]

    for wrong in ("111111", "000000"):
        assert (await c.post(f"{M}/verify", {"phone": PHONE, "code": wrong}, csrf=False)).status_code == 400
    ok = await c.post(f"{M}/verify", {"phone": PHONE, "code": CODE}, csrf=False)
    assert ok.json() == {"ok": True, "account": True}
    assert [x["first_name"] for x in (await c.get("/api/v1/mother/me")).json()["records"]] == ["Code"]
    assert (await nurse.get(f"/api/v1/hospital/patients/{pid}")).json()["patient"]["phone_checked_at"]
    # The same code does not open it twice, even if Twilio would say yes again.
    assert (await client().post(f"{M}/verify", {"phone": PHONE, "code": CODE}, csrf=False)).status_code == 400


NEW = {"phone": "+2348031230009", "new": True}  # she is making her account


async def test_nobody_can_try_many_numbers(client):
    """Signing in says whether a number is registered, so one place may only ask a few times."""
    c = client()
    said = [(await c.post(f"{M}/request", {"phone": f"+23480999900{n:02d}"}, csrf=False)).status_code for n in range(12)]
    assert said == [404] * 10 + [429] * 2


async def test_she_is_told_when_no_sms_can_go_out(client, twilio, caplog, monkeypatch):
    c, phone = client(), NEW["phone"]
    twilio.down = True
    r = await c.post(f"{M}/request", NEW, csrf=False)
    assert r.status_code == 503 and "Your number is fine" in r.json()["detail"]  # Twilio's free account, not her mistake
    assert sms.state["last_error"] == "Twilio error 21608" and phone not in caplog.text and phone not in r.text
    twilio.down = False
    monkeypatch.setattr(get_settings(), "sms_codes_per_day", 0)
    r = await c.post(f"{M}/request", NEW, csrf=False)
    assert r.status_code == 503 and "today" in r.json()["detail"]
    monkeypatch.setattr(get_settings(), "twilio_auth_token", "")
    r = await c.post(f"{M}/request", NEW, csrf=False)
    assert r.status_code == 503 and "clinic" not in r.json()["detail"]  # nobody is sent to the clinic for a code


class Sendchamp:
    """The stand-in for the Nigerian SMS service. What it does not take goes on to Twilio's stand-in."""

    def __init__(self, twilio):
        self.twilio, self.got, self.answer = twilio, [], httpx.Response(200, json={"status": "success", "message": "processing"})

    def __call__(self, request):
        if request.url.host != "api.sendchamp.com":
            return self.twilio(request)
        assert request.headers["authorization"] == "Bearer sc-test" and request.url.path == "/api/v1/sms/send"
        self.got.append(json.loads(request.content))
        return self.answer


@pytest.fixture
def sendchamp(twilio, monkeypatch):
    monkeypatch.setattr(get_settings(), "sendchamp_key", "sc-test")
    service = Sendchamp(twilio)
    monkeypatch.setattr(sms, "transport", httpx.MockTransport(service))
    return service


async def test_any_nigerian_number_gets_its_code_from_sendchamp(client, twilio, sendchamp, owner_db, caplog):
    c, phone = client(), "+2348031230010"
    r = await c.post(f"{M}/request", {"phone": phone, "new": True}, csrf=False)
    assert r.status_code == 202 and "dev_code" not in r.json() and twilio.asked == []
    [message] = sendchamp.got
    assert message["to"] == ["2348031230010"] and message["route"] == "dnd" and message["sender_name"] == "Sendchamp"
    code = re.match(r"\d{6}", message["message"]).group()
    assert code not in caplog.text and code not in r.text
    kept = await owner_db.fetchval("SELECT code_hash FROM mother_otps ORDER BY created_at DESC LIMIT 1")
    assert code not in kept and kept != sms.BY_TWILIO  # only its hash is kept
    wrong = "111111" if code != "111111" else "222222"
    assert (await c.post(f"{M}/verify", {"phone": phone, "code": wrong}, csrf=False)).status_code == 400
    ok = await c.post(f"{M}/verify", {"phone": phone, "code": code}, csrf=False)
    assert ok.json()["account"] is False and ok.json()["proof"]
    assert (await c.post(f"{M}/verify", {"phone": phone, "code": code}, csrf=False)).status_code == 400  # once


async def test_twilio_sends_when_sendchamp_does_not(client, twilio, sendchamp, monkeypatch, caplog):
    c, phone = client(), "+2348031230011"
    sendchamp.answer = httpx.Response(403, json={"code": 403, "error": "insufficient funds", "status": "error"})
    assert (await c.post(f"{M}/request", {"phone": phone, "new": True}, csrf=False)).status_code == 202
    assert len(twilio.got("Verifications")) == 1 and "no money left" in caplog.text and phone not in caplog.text
    assert (await c.post(f"{M}/verify", {"phone": phone, "code": CODE}, csrf=False)).json()["account"] is False
    monkeypatch.setattr(get_settings(), "twilio_verify_sid", "")
    r = await c.post(f"{M}/request", {"phone": phone, "new": True}, csrf=False)
    assert r.status_code == 502 and sms.state["last_error"] == "Sendchamp: no money left"


async def test_demo_numbers_cost_nothing_and_open_with_the_demo_code(client, twilio, monkeypatch):
    s, amaka, c = get_settings(), "+2348000000001", client()
    code = (await c.post(f"{M}/request", {"phone": amaka}, csrf=False)).json()["dev_code"]
    assert (await c.post(f"{M}/verify", {"phone": amaka, "code": code}, csrf=False)).status_code == 200
    monkeypatch.setattr(s, "env", "prod")
    assert (await c.post(f"{M}/request", {"phone": amaka}, csrf=False)).status_code == 422  # no demo code is set: closed
    monkeypatch.setattr(s, "demo_code", "246810")
    r = await c.post(f"{M}/request", {"phone": amaka}, csrf=False)
    assert r.status_code == 202 and "246810" not in r.text and "dev_code" not in r.json()
    assert (await c.post(f"{M}/verify", {"phone": amaka, "code": "246811"}, csrf=False)).status_code == 400
    assert (await c.post(f"{M}/verify", {"phone": amaka, "code": "246810"}, csrf=False)).status_code == 200
    assert twilio.asked == []
    # It opens made-up numbers only, never a real one.
    assert (await c.post(f"{M}/request", NEW, csrf=False)).status_code == 202
    assert (await c.post(f"{M}/verify", {"phone": NEW["phone"], "code": "246810"}, csrf=False)).status_code == 400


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
    assert r.status_code == 422 and r.json()["detail"].startswith("No SMS can reach this number")
    assert not telephony.is_demo_number("+2348035590077") and not twilio.got("Verifications")
