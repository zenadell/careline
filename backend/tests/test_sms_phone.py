"""Our own phone sends the sign-in codes (services/sms_phone.py). A stand-in plays the Mac: no SMS leaves this computer."""

import asyncio
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from app.config import get_settings
from app.services import sms, sms_phone

M, P = "/api/v1/mother", "/api/sms-phone"
TOKEN = "t" * 40
spec = importlib.util.spec_from_file_location("the_mac", Path(__file__).parent.parent / "scripts" / "sms_phone.py")
the_mac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(the_mac)


class Mac:
    """Asks and sends like scripts/sms_phone.py."""

    def __init__(self, c):
        self.http, self.got, self.why, self.answers = c.http, [], "", True

    async def ask(self, path="next", body=None, token=TOKEN):
        return await self.http.post(f"{P}/{path}", json=body, headers={"authorization": f"Bearer {token}"})

    async def run(self):
        phone = the_mac.Phone(lambda to, text: self.got.append((to, text)) or self.why)
        while True:
            m = (await self.ask()).json()
            if m["id"] and self.answers:
                await self.ask("done", {"id": m["id"], "why": phone.handle(m["to"], m["text"])})


@pytest.fixture
async def mac(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "sms_phone_token", TOKEN)
    monkeypatch.setattr(sms_phone, "LOOKS", 0.01)
    monkeypatch.setattr(sms_phone, "PATIENCE", 1.0)
    monkeypatch.setattr(sms_phone, "ASKS_FOR", 0.2)
    mac = Mac(client())
    task = asyncio.create_task(mac.run())
    await asyncio.sleep(0.05)
    yield mac
    task.cancel()
    sms_phone._state["seen"] = float("-inf")


async def test_any_number_gets_its_code_from_our_phone(client, twilio, mac, owner_db, caplog):
    c, phone = client(), "+2348031230020"
    r = await c.post(f"{M}/otp/request", {"phone": phone, "new": True}, csrf=False)
    assert r.status_code == 202 and "dev_code" not in r.json() and twilio.asked == []
    [(to, text)] = mac.got
    code = text[:6]
    assert to == phone and code.isdigit() and code not in r.text and code not in caplog.text
    assert code not in await owner_db.fetchval("SELECT code_hash FROM mother_otps ORDER BY created_at DESC LIMIT 1")
    wrong = "111111" if code != "111111" else "222222"
    assert (await c.post(f"{M}/otp/verify", {"phone": phone, "code": wrong}, csrf=False)).status_code == 400
    assert (await c.post(f"{M}/otp/verify", {"phone": phone, "code": code}, csrf=False)).json()["proof"]
    assert (await c.post(f"{M}/otp/verify", {"phone": phone, "code": code}, csrf=False)).status_code == 400  # once


async def test_the_next_way_sends_when_our_phone_does_not(client, twilio, mac, caplog):
    c = client()
    mac.why = "messages error -1700"
    assert (await c.post(f"{M}/otp/request", {"phone": "+2348031230021", "new": True}, csrf=False)).status_code == 202
    assert len(twilio.got("Verifications")) == 1 and "messages error -1700" in caplog.text and "8031230021" not in caplog.text
    mac.answers = False  # it took the message and then went to sleep
    assert (await c.post(f"{M}/otp/request", {"phone": "+2348031230022", "new": True}, csrf=False)).status_code == 202
    assert len(twilio.got("Verifications")) == 2 and "our iPhone: no answer" in caplog.text


async def test_nobody_waits_for_a_mac_that_is_off(client, twilio):
    assert not sms_phone.connected()
    assert (await client().post(f"{M}/otp/request", {"phone": "+2348031230023", "new": True}, csrf=False)).status_code == 202
    assert len(twilio.got("Verifications")) == 1


async def test_only_our_mac_gets_the_codes(client, mac, monkeypatch):
    for token in ("", "wrong", "x" * 40):
        assert (await mac.ask(token=token)).status_code == 401
    assert (await mac.ask("done", {"id": "nobody", "why": ""})).json() == {"ok": False}
    assert (await mac.ask("done", {"id": "x", "why": "could not send to +2348031230020"})).status_code == 422  # no number in our log
    monkeypatch.setattr(get_settings(), "sms_phone_token", "")
    assert (await mac.ask(token="")).status_code == 401 and sms.state is not None


@pytest.mark.skipif(sys.platform != "darwin", reason="AppleScript is only on a Mac")
def test_the_real_script_gets_the_number_and_the_text(monkeypatch):
    """The real script on the real AppleScript, only without Messages: it gives back what it would have sent."""
    lines = the_mac.SCRIPT.splitlines()
    assert lines[1].strip() == 'tell application "Messages"' and lines[2].strip().startswith("send theText to participant toNumber of")
    said = subprocess.run(["/usr/bin/osascript", "-", "+2348031230020", "123456 is"], capture_output=True, text=True, timeout=20,
                          input="\n".join([lines[0], 'return toNumber & "/" & theText', lines[-1]]))
    assert (said.returncode, said.stdout.strip()) == (0, "+2348031230020/123456 is"), said.stderr
    monkeypatch.setattr(the_mac, "SCRIPT", 'error "no" number -1750')
    assert the_mac.by_iphone("+2348031230020", "x") == "messages error -1750"


def test_the_mac_sends_nothing_but_our_codes():
    sent = []
    phone = the_mac.Phone(lambda to, text: sent.append(to) or "")
    good = "123456 is your CareLine code. It works for 10 minutes. Do not give it to anybody."
    for to, text in (("+15551234567", good), ("+2348031230020", "Send me money"), ("+2348031230020", good + " Call me"),
                     ('+2348031230020" & quit', good)):
        assert phone.handle(to, text) == "this is no code of ours"
    assert sent == [] and phone.handle("+2348031230020", good) == ""
    for _ in range(the_mac.AN_HOUR):
        last = phone.handle("+2348031230020", good)
    assert last == "too many in one hour" and len(sent) == the_mac.AN_HOUR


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
    assert (await c.post(f"{M}/otp/request", {"phone": phone, "new": True}, csrf=False)).status_code == 202
    assert len(twilio.got("Verifications")) == (sent_by == "twilio") and bool(cancelled) == (states == ["Pending"])
    if sent_by == "android":
        assert got[0]["phoneNumbers"] == [phone]
        code = got[0]["textMessage"]["text"][:6]
        assert (await c.post(f"{M}/otp/verify", {"phone": phone, "code": code}, csrf=False)).json()["proof"]
