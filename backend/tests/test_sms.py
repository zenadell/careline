"""Real SMS (services/sms.py), with a stand-in for Twilio: nothing leaves this computer."""

import json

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


class VerifyNow:
    """The stand-in for Message Central. What is not for it goes on to Twilio's stand-in."""

    def __init__(self, twilio):
        self.twilio, self.sent, self.refuse = twilio, [], None

    def __call__(self, request):
        if request.url.host != "cpaas.messagecentral.com":
            return self.twilio(request)
        assert request.headers["authToken"] == "vn-test"
        what, q = request.url.path, dict(request.url.params)
        if self.refuse:
            return httpx.Response(200, json={"responseCode": self.refuse, "message": "NO", "data": None})
        if what == "/verification/v3/send":
            assert request.method == "POST" and q["countryCode"] == "234" and q["flowType"] == "SMS" and q["otpLength"] == "6"
            self.sent.append(q["mobileNumber"])
            return httpx.Response(200, json={"responseCode": 200, "message": "SUCCESS", "data": {
                "verificationId": "2949", "mobileNumber": q["mobileNumber"], "responseCode": "200", "timeout": "60"}})
        assert what == "/verification/v3/validateOtp" and request.method == "GET" and q["verificationId"] == "2949"
        if q["code"] != CODE:
            return httpx.Response(400, json={"responseCode": 702, "message": "WRONG_OTP_PROVIDED", "data": None})
        return httpx.Response(200, json={"responseCode": 200, "data": {"responseCode": "200", "verificationStatus": "VERIFICATION_COMPLETED"}})


@pytest.fixture
def verifynow(twilio, monkeypatch):
    monkeypatch.setattr(get_settings(), "verifynow_token", "vn-test")
    service = VerifyNow(twilio)
    monkeypatch.setattr(sms, "transport", httpx.MockTransport(service))
    return service


async def test_any_number_gets_its_code_from_verifynow(client, twilio, verifynow, caplog):
    caplog.set_level("DEBUG")
    twilio.down = True
    c, phone = client(), "+2348031230010"
    r = await c.post(f"{M}/request", {"phone": phone, "new": True}, csrf=False)
    assert r.status_code == 202 and "dev_code" not in r.json()
    assert verifynow.sent == ["8031230010"]
    assert (await c.post(f"{M}/verify", {"phone": phone, "code": "111111"}, csrf=False)).status_code == 400
    ok = await c.post(f"{M}/verify", {"phone": phone, "code": CODE}, csrf=False)
    assert ok.json()["account"] is False and ok.json()["proof"]
    assert (await c.post(f"{M}/verify", {"phone": phone, "code": CODE}, csrf=False)).status_code == 400  # once
    assert "8031230010" not in caplog.text and CODE not in caplog.text


async def test_a_code_that_never_came_goes_another_way_the_next_time(client, twilio, verifynow):
    c, new = client(), {"phone": "+2348031230012", "new": True}
    assert (await c.post(f"{M}/request", new, csrf=False)).status_code == 202
    assert len(twilio.got("Verifications")) == 1 and verifynow.sent == []
    assert (await c.post(f"{M}/request", new, csrf=False)).status_code == 202  # "Send a new code": the first one was lost
    assert len(twilio.got("Verifications")) == 1 and len(verifynow.sent) == 1
    assert (await c.post(f"{M}/verify", {"phone": new["phone"], "code": "111111"}, csrf=False)).status_code == 400
    assert (await c.post(f"{M}/request", new, csrf=False)).status_code == 202  # that one did come: the usual order is back
    assert len(twilio.got("Verifications")) == 2 and len(verifynow.sent) == 1


async def test_when_verifynow_does_not_send(client, twilio, verifynow, caplog):
    c, new = client(), {"phone": "+2348031230011", "new": True}
    twilio.down = True
    verifynow.refuse = sms.STILL_GOOD  # the code she already has still works, so nothing else is sent
    r = await c.post(f"{M}/request", new, csrf=False)
    assert r.status_code == 429 and "a moment ago" in r.json()["detail"]
    verifynow.refuse = 501
    assert (await c.post(f"{M}/request", new, csrf=False)).status_code == 502 and sms.state["last_error"] == "VerifyNow error 501"
    assert "VerifyNow error 501" in caplog.text and "8031230011" not in caplog.text


@pytest.mark.parametrize("answer, sent_by", [
    ({"response": {"status": "SUCCESS", "totalsent": 1, "cost": 2}}, "ebulksms"), ({"response": {"status": "INSUFFICIENT_CREDIT"}}, "twilio"),
    ({"response": {"status": "SUCCESS", "totalsent": 0, "cost": 0}}, "twilio"), (None, "twilio")])
async def test_ebulksms_sends_to_any_nigerian_number(client, twilio, monkeypatch, caplog, answer, sent_by):
    s, got = get_settings(), []

    def company(request):
        if request.url.host != "api.ebulksms.com":
            return twilio(request)
        assert request.method == "POST" and request.url.path == "/sendsms.json" and request.headers["content-type"] == "application/json"
        got.append(json.loads(request.content)["SMS"])
        return httpx.Response(200, json=answer) if answer else httpx.Response(500, text="server error")

    monkeypatch.setattr(s, "ebulksms_user", "owner@example.com")
    monkeypatch.setattr(s, "ebulksms_key", "eb-key")
    monkeypatch.setattr(sms, "transport", httpx.MockTransport(company))
    c, phone = client(), "+2348031230040"
    assert (await c.post(f"{M}/request", {"phone": phone, "new": True}, csrf=False)).status_code == 202
    assert len(twilio.got("Verifications")) == (sent_by == "twilio") and "8031230040" not in caplog.text and "eb-key" not in caplog.text
    [asked] = got
    text = asked["message"]["messagetext"]
    assert asked["auth"] == {"username": "owner@example.com", "apikey": "eb-key"} and asked["dndsender"] == "1"
    assert asked["recipients"]["gsm"][0]["msidn"] == "2348031230040" and asked["message"]["sender"] == "CareLine" and len(text) <= 160
    if sent_by == "ebulksms":
        assert (await c.post(f"{M}/verify", {"phone": phone, "code": text[:6]}, csrf=False)).json()["proof"]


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
    # Many people at once with the same number and code, also on a development computer, and it is never in the answer.
    monkeypatch.setattr(s, "env", "dev")
    monkeypatch.setattr(s, "demo_code", "000000")
    people = [client() for _ in range(4)]
    for one in people:
        r = await one.post(f"{M}/request", {"phone": amaka}, csrf=False)
        assert r.status_code == 202 and "000000" not in r.text and "dev_code" not in r.json()
    for one in people:
        assert (await one.post(f"{M}/verify", {"phone": amaka, "code": "000000"}, csrf=False)).status_code == 200
    # It opens made-up numbers only, never a real one.
    assert (await c.post(f"{M}/request", NEW, csrf=False)).status_code == 202
    assert (await c.post(f"{M}/verify", {"phone": NEW["phone"], "code": "000000"}, csrf=False)).status_code == 400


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


@pytest.mark.parametrize("states, sent_by", [
    (["Pending", "Processed", "Sent"], "android"), (["Pending", "Failed"], "twilio"), (["Pending"], "twilio"), ([401], "twilio")])
async def test_our_android_phone_sends_without_any_computer(client, twilio, monkeypatch, states, sent_by):
    s, got, cancelled, left = get_settings(), [], [], list(states)

    def app(request):
        if request.url.host != "api.sms-gate.app":
            return twilio(request)
        assert request.headers["authorization"].startswith("Basic ")
        if left[0] == 401:
            return httpx.Response(401)
        if request.method == "POST":
            got.append(json.loads(request.content))
            return httpx.Response(202, json={"id": got[0]["id"], "state": "Pending"})
        assert request.url.path == f"/3rdparty/v1/messages/{got[0]['id']}"
        if request.method == "DELETE":
            cancelled.append(True)
            return httpx.Response(202, json={"state": "Cancelling"})
        return httpx.Response(200, json={"id": got[0]["id"], "state": left.pop(0) if len(left) > 1 else left[0]})

    for k, v in {"android_sms_user": "u", "android_sms_password": "p"}.items():
        monkeypatch.setattr(s, k, v)
    monkeypatch.setattr(sms, "ANDROID_WAITS", 0)
    monkeypatch.setattr(sms, "transport", httpx.MockTransport(app))
    c, phone = client(), "+2348031230030"
    assert (await c.post(f"{M}/request", {"phone": phone, "new": True}, csrf=False)).status_code == 202
    assert len(twilio.got("Verifications")) == (sent_by == "twilio") and bool(cancelled) == (states == ["Pending"])
    if sent_by == "android":
        assert got[0]["phoneNumbers"] == [phone]
        code = got[0]["textMessage"]["text"][:6]
        assert (await c.post(f"{M}/verify", {"phone": phone, "code": code}, csrf=False)).json()["proof"]
