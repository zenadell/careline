"""Tests run against a real PostgreSQL database (careline_test), rebuilt from the
migrations at the start of the run, so row-level security is really exercised."""

import asyncio
import contextlib
import os
import urllib.parse

os.environ.update({
    "CARELINE_ENV": "test",
    "CARELINE_DATABASE_URL": "postgresql+asyncpg://careline_app:dev_app_pw@localhost:5433/careline_test",
    "CARELINE_MIGRATION_DATABASE_URL": "postgresql+asyncpg://careline_owner:dev_owner_pw@localhost:5433/careline_test",
    "CARELINE_SCHEDULER_ENABLED": "false",
    "CARELINE_INBOUND_DEFAULT_HOSPITAL": "abakpa-phc",
    "CARELINE_CALL_LOG_DIR": "",  # a developer may have it on
    # No test may ever send a real SMS.
    "CARELINE_TWILIO_ACCOUNT_SID": "", "CARELINE_TWILIO_AUTH_TOKEN": "", "CARELINE_TWILIO_VERIFY_SID": "",
    "CARELINE_TWILIO_FROM": "", "CARELINE_VERIFYNOW_TOKEN": "", "CARELINE_SMS_PHONE_TOKEN": "", "CARELINE_ANDROID_SMS_USER": "", "CARELINE_DEMO_CODE": "",
})

import asyncpg  # noqa: E402
import httpx  # noqa: E402
import pyotp  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

from app.cli import DEMO_PASSWORD, seed_demo  # noqa: E402
from app.config import ROOT, get_settings  # noqa: E402
from app.db import jobs_done  # noqa: E402
from app.security import limiter  # noqa: E402
from app.services import sms  # noqa: E402

OWNER_DSN = "postgresql://careline_owner:dev_owner_pw@localhost:5433/careline_test"
APP_DSN = "postgresql://careline_app:dev_app_pw@localhost:5433/careline_test"
VOICE_TOKEN = "dev-voice-service-token-change-me"


@pytest.fixture(scope="session", autouse=True)
async def database():
    conn = await asyncpg.connect(OWNER_DSN)
    await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public; GRANT USAGE ON SCHEMA public TO careline_app;")
    await conn.close()
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    await asyncio.to_thread(command.upgrade, cfg, "head")
    await seed_demo()
    yield


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    limiter.reset()


@pytest.fixture(autouse=True)
def the_familys_page_is_open(monkeypatch, request):
    """So it rings where they are. `@pytest.mark.real_pages`: it is looked up."""
    async def yes(db, contact):
        return True
    if "real_pages" not in request.keywords:
        monkeypatch.setattr("app.services.help._hears_it_ring", yes)


@pytest.fixture(scope="session")
def app():
    from app.main import create_app
    return create_app()


class Client:
    """An HTTPS test client that remembers its session and sends the CSRF header."""

    def __init__(self, app):
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://careline.test")

    def _headers(self, url=""):
        portal = next((f"_{p}" for p in ("mother", "family") if f"/{p}/" in url), "")
        csrf = self.http.cookies.get(f"careline{portal}_csrf")
        return {"x-csrf-token": csrf} if csrf else {}

    async def get(self, url, **kw):
        return await self.http.get(url, **kw)

    async def post(self, url, json=None, csrf=True, **kw):
        return await self.http.post(url, json=json, headers=self._headers(url) if csrf else {}, **kw)

    async def put(self, url, json=None, csrf=True, **kw):
        return await self.http.put(url, json=json, headers=self._headers(url) if csrf else {}, **kw)

    async def delete(self, url, **kw):
        return await self.http.delete(url, headers=self._headers(url), **kw)

    async def patch(self, url, json=None, **kw):
        return await self.http.patch(url, json=json, headers=self._headers(url), **kw)

    async def login(self, email, portal="hospital", password=DEMO_PASSWORD):
        r = await self.post("/api/v1/auth/login", {"email": email, "password": password, "portal": portal}, csrf=False)
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture
def client(app):
    def make():
        return Client(app)
    return make


@pytest.fixture
async def nurse(client):
    c = client()
    await c.login("nurse.abakpa@demo.careline.ng")
    return c


@pytest.fixture
async def other_nurse(client):
    c = client()
    await c.login("nurse.bodija@demo.careline.ng")
    return c


_admin_secret = {}


@pytest.fixture
async def admin(client):
    c = client()
    out = await c.login("admin@demo.careline.ng", portal="admin")
    if out["mfa_setup_required"]:
        secret = (await c.post("/api/v1/auth/mfa/setup")).json()["secret"]
        r = await c.post("/api/v1/auth/mfa/enable", {"code": pyotp.TOTP(secret).now()})
        assert r.status_code == 200, r.text
        _admin_secret["s"] = secret
    else:
        r = await c.post("/api/v1/auth/mfa/verify", {"code": pyotp.TOTP(_admin_secret["s"]).now()})
        assert r.status_code == 200, r.text
    return c


@pytest.fixture
def voice(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://careline.test",
                             headers={"Authorization": f"Bearer {VOICE_TOKEN}"})


@pytest.fixture
async def app_db():
    """A raw connection as the restricted app role, for database-level checks."""
    conn = await asyncpg.connect(APP_DSN)
    yield conn
    await conn.close()


@pytest.fixture
async def owner_db():
    conn = await asyncpg.connect(OWNER_DSN)
    yield conn
    await conn.close()


async def find_patient(c: Client, name: str) -> str:
    rows = (await c.get("/api/v1/hospital/patients", params={"q": name})).json()
    return rows[0]["id"]


def new_patient_body(number="ABK/T-%s", phone="+2348011112222", calls=True, **over):
    import uuid
    from datetime import date, timedelta
    body = {
        "hospital_number": number % uuid.uuid4().hex[:6] if "%s" in number else number,
        "full_name": "Test Mother", "phone": phone, "language": "pcm",
        "address": "5 Test Street, Abakpa", "landmark": "near the Abakpa water tank",
        "lmp": (date.today() - timedelta(weeks=24)).isoformat(),
        "emergency_contact": {"name": "Test Husband", "relationship": "husband", "phone": "+2348011113333"},
        "consent": {"data_processing": True, "automated_calls": calls, "sms": True},
    }
    body.update(over)
    return body


# --- a stand-in for Twilio: nothing leaves this computer -----------------------------------------------

SMS_CODE = "482913"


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
            return httpx.Response(200, json={"status": "approved" if form["Code"] == SMS_CODE else "pending"})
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


@contextlib.contextmanager
def sms_sender():
    s, stand_in, now = get_settings(), Twilio(), sms.transport
    values = {"twilio_account_sid": "ACtest", "twilio_auth_token": "secret", "twilio_verify_sid": "VAtest", "twilio_from": "CareLine"}
    before = {k: getattr(s, k) for k in values}
    for k, v in values.items():
        setattr(s, k, v)
    sms.transport, sms.state["last_error"] = httpx.MockTransport(stand_in), None
    try:
        yield stand_in
    finally:
        sms.transport = now
        for k, v in before.items():
            setattr(s, k, v)


@pytest.fixture
def twilio():
    with sms_sender() as stand_in:
        yield stand_in


async def by_sms(c, phone, portal="mother", *, new=False):
    """Signs in with a real-looking number, the way she or her family does it. Returns the answer to the right code.
    `new`: she is making her account."""
    with sms_sender():
        r = await c.post(f"/api/v1/{portal}/otp/request", {"phone": phone} | ({"new": True} if new else {}), csrf=False)
        assert r.status_code == 202, r.text
        return await c.post(f"/api/v1/{portal}/otp/verify", {"phone": phone, "code": SMS_CODE}, csrf=False)
