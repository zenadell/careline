"""A phone is rung while its CareLine page is closed, and only the phone of the person who is called."""

import asyncio
import json
import os

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.services import push
from tests.conftest import by_sms, find_patient
from tests.test_help import H, danger, family_call, help_her
from tests.test_invite import F
from tests.test_sign_up import HUSBAND, M, sign_up


class Browser:
    """What a browser does: it makes the keys, and opens what comes in."""

    def __init__(self, name):
        self.key, self.auth, self.endpoint = ec.generate_private_key(ec.SECP256R1()), os.urandom(16), f"https://fcm.googleapis.com/fcm/send/{name}"
        self.public = push._point(self.key.public_key())
        self.body = {"endpoint": self.endpoint, "p256dh": push._b64(self.public), "auth": push._b64(self.auth)}

    def open(self, sealed):
        salt, size, theirs = sealed[:16], sealed[20], sealed[21:21 + sealed[20]]
        assert size == 65
        shared = self.key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
        secret = push._derive(32, self.auth, shared, b"WebPush: info\0" + self.public + theirs)
        plain = AESGCM(push._derive(16, salt, secret, b"Content-Encoding: aes128gcm\0")).decrypt(
            push._derive(12, salt, secret, b"Content-Encoding: nonce\0"), sealed[21 + size:], None)
        assert plain[-1:] == b"\x02"
        return json.loads(plain[:-1])


@pytest.fixture
def service(monkeypatch):
    """The push service of a browser maker: it writes down what it is asked to deliver."""
    import httpx

    got, gone = [], set()

    def deliver(request):
        got.append(request)
        return httpx.Response(410 if str(request.url) in gone else 201)
    monkeypatch.setattr(push, "_http", lambda: httpx.AsyncClient(transport=httpx.MockTransport(deliver)))
    monkeypatch.setattr(push, "LOOKS", 0.02)
    monkeypatch.setattr(push, "AGAIN_AFTER", 0.1)
    got_for = lambda b: [b.open(r.content)["kind"] for r in got if str(r.url) == b.endpoint]  # noqa: E731
    return type("Service", (), {"got": got, "gone": gone, "kinds": staticmethod(got_for)})


async def until(check):
    for _ in range(200):
        if check():
            return True
        await asyncio.sleep(0.02)
    return False


async def test_his_closed_page_is_rung_and_he_is_told_when_he_missed_it(client, nurse, voice, service):
    she_pid, call, number = await danger(nurse, voice, "Pushed Wife")
    he, stranger, b, other = client(), client(), Browser("him"), Browser("stranger")
    assert (await by_sms(he, number, "family")).status_code == 200
    await sign_up(stranger, "+2348035559201", "Somebody Else", contact=HUSBAND | {"phone": "+2348035559202"})
    assert (await he.put(f"{F}/ring", b.body | {"show": True})).status_code == 200
    assert (await stranger.put(f"{M}/ring", other.body)).status_code == 200
    assert await until(lambda: service.kinds(b) == ["ready"])
    await help_her(voice, call, can_go=False)
    assert len(await family_call(nurse, she_pid)) == 1
    assert await until(lambda: service.kinds(b).count("ringing") >= 2)  # it rings again and again
    request = service.got[-1]
    assert b"Pushed" not in request.content and request.headers["urgency"] == "high" and request.headers["content-encoding"] == "aes128gcm"
    token = request.headers["authorization"].split("t=")[1].split(",")[0]
    assert jwt.decode(token, push._our_key().public_key(), algorithms=["ES256"], audience="https://fcm.googleapis.com")
    assert b.open(request.content) == {"kind": "ringing", "portal": "family"}  # nothing about her on a locked phone
    assert (await he.post(f"{F}/call/decline")).status_code == 200
    assert await until(lambda: service.kinds(b)[-1] == "missed")
    assert service.kinds(other) == []


@pytest.mark.parametrize("endpoint", ["http://fcm.googleapis.com/x", "https://localhost/x", "https://169.254.169.254/latest", "https://fcm.googleapis.com.evil.example/x",
                                      "https://evil.example/fcm.googleapis.com", "https://a@fcm.googleapis.com/x", "https://fcm.googleapis.com:8000/x",
                                      "https://evilpush.apple.com/x", "https://[bad/x"])
async def test_this_server_is_never_sent_anywhere_else(client, endpoint):
    assert not push.allowed(endpoint)


async def test_only_real_keys_and_only_for_whoever_is_signed_in(client, service):
    she, b = client(), Browser("her")
    assert (await she.put(f"{M}/ring", b.body, csrf=False)).status_code in (401, 403)
    await sign_up(she, "+2348035559203", "Ring Me", contact=HUSBAND | {"phone": "+2348035559204"})
    assert (await she.get(f"{M}/ring")).json() == {"key": push.public_key()} and len(push._raw(push.public_key())) == 65
    assert (await she.put(f"{M}/ring", b.body | {"p256dh": "A" * 87})).status_code == 422
    assert (await she.put(f"{M}/ring", b.body | {"endpoint": "https://evil.example/x"})).status_code == 422
    assert (await she.put(f"{M}/ring", b.body)).status_code == 200


async def test_signed_out_or_gone_phones_stay_quiet(client, nurse, service):
    phone, b, gone, out = "+2348035559205", Browser("here"), Browser("gone"), Browser("out")
    phones = [client(), client(), client()]
    await sign_up(phones[0], phone, "Quiet Phone", contact=HUSBAND | {"phone": "+2348035559206"})
    for c in phones[1:]:
        await by_sms(c, phone)
    for c, browser in zip(phones, (b, gone, out)):
        assert (await c.put(f"{M}/ring", browser.body)).status_code == 200
    service.gone.add(gone.endpoint)
    assert (await phones[2].post(f"{M}/logout")).status_code == 200
    pid = await find_patient(nurse, "Quiet Phone")
    r = await nurse.post(f"{H}/phone/call", {"patient_id": pid})  # a nurse rings her
    assert r.status_code == 200, r.text
    assert await until(lambda: service.kinds(b).count("ringing") >= 2)
    assert len(service.kinds(gone)) == 1 and service.kinds(out) == []  # the one that is gone was asked once and never again
    assert (await phones[0].post(f"{M}/call/decline")).status_code == 200
    assert await until(lambda: service.kinds(b)[-1] == "missed")
    second = Browser("second")  # she picks up on one phone, so the other one stops asking
    await phones[1].put(f"{M}/ring", second.body)
    assert (await nurse.post(f"{H}/phone/call", {"patient_id": pid})).status_code == 200
    assert await until(lambda: "ringing" in service.kinds(second))
    assert (await phones[0].post(f"{M}/call/answer")).status_code == 200
    assert await until(lambda: service.kinds(second)[-1] == "answered")
    call = next(c["id"] for c in (await nurse.get(f"{H}/calls")).json() if c["patient_id"] == pid)
    await nurse.post(f"{H}/phone/{call}/hang-up")
    await phones[1].post(f"{M}/logout")
    assert (await phones[0].delete(f"{M}/ring")).status_code == 200
    before = len(service.got)
    assert (await nurse.post(f"{H}/phone/call", {"patient_id": pid})).status_code == 200
    await asyncio.sleep(0.3)
    assert len(service.got) == before
    await phones[0].post(f"{M}/call/decline")


def test_the_key_stays_the_same():
    """Phones have said yes to one key. After a restart it must be that key."""
    first = push.public_key()
    push._our_key.cache_clear()
    assert push.public_key() == first
