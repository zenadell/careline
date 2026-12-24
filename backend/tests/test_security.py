"""Security: tenant isolation, authentication, sessions, CSRF, MFA, audit integrity."""

from pathlib import Path

import pytest
from conftest import DEMO_PASSWORD, Client, find_patient, new_patient_body

from app.config import Settings

# --- hospital isolation (plan acceptance criterion: Hospital A cannot access Hospital B) -------


async def test_database_blocks_other_hospitals(app_db):
    assert await app_db.fetchval("SELECT count(*) FROM patients") == 0  # no context = nothing
    h1 = await app_db.fetchval("SELECT id FROM hospitals WHERE slug='abakpa-phc'")
    h2 = await app_db.fetchval("SELECT id FROM hospitals WHERE slug='bodija-hc'")
    async with app_db.transaction():
        await app_db.execute("SELECT set_config('app.hospital_id', $1, true)", str(h2))
        names = {r["full_name"] for r in await app_db.fetch("SELECT full_name FROM patients")}
        assert "Amaka Okafor" not in names and "Funke Adeyemi" in names
    with pytest.raises(Exception, match="row-level security"):
        async with app_db.transaction():
            await app_db.execute("SELECT set_config('app.hospital_id', $1, true)", str(h2))
            await app_db.execute(
                "INSERT INTO patients (id, hospital_id, hospital_number, full_name, phone, phone_index, language,"
                " status, created_at) VALUES (gen_random_uuid(), $1, 'X', 'x', 'x', 'x', 'pcm', 'active', now())", h1)


async def test_app_role_cannot_tamper_with_audit_or_clinical_records(app_db):
    for sql in ("DELETE FROM audit_logs", "UPDATE audit_logs SET action='x'", "DELETE FROM calls",
                "DELETE FROM alerts", "DELETE FROM patients",
                "INSERT INTO audit_logs (actor_type, action, prev_hash, hash) VALUES ('x', 'forged', 'x', 'x')"):
        with pytest.raises(Exception, match="permission denied"):
            await app_db.execute(sql)
    # Appending through the function only works if the entry chains onto the real last hash.
    with pytest.raises(Exception, match="audit chain mismatch"):
        await app_db.execute("SELECT audit_append(now(), 'user', '', NULL, 'forged', '', '', '', '{}'::jsonb, $1, $1)",
                             "f" * 64)


async def test_api_isolation_between_hospitals(nurse, other_nurse):
    amaka = await find_patient(nurse, "Amaka")
    assert (await other_nurse.get(f"/api/v1/hospital/patients/{amaka}")).status_code == 404
    listed = (await other_nurse.get("/api/v1/hospital/patients", params={"q": "Amaka"})).json()
    assert listed == []
    # Searching by Amaka's phone number from the other hospital finds nothing either.
    assert (await other_nurse.get("/api/v1/hospital/patients", params={"q": "08000000001"})).json() == []
    r = await other_nurse.post(f"/api/v1/hospital/patients/{amaka}/call-now")
    assert r.status_code == 404


async def test_sensitive_fields_encrypted_at_rest(owner_db):
    row = await owner_db.fetchrow("SELECT phone, address, phone_index FROM patients WHERE full_name='Amaka Okafor'")
    assert row["phone"].startswith("v1:") and "8000000001" not in row["phone"]
    assert row["address"].startswith("v1:") and "Ugwuaji" not in row["address"]
    assert len(row["phone_index"]) == 64  # HMAC, not the number


# --- authentication -------------------------------------------------------------------------------


async def test_wrong_password_and_unknown_user_look_the_same(client):
    c = client()
    a = await c.post("/api/v1/auth/login", {"email": "nurse.abakpa@demo.careline.ng", "password": "wrong", "portal": "hospital"}, csrf=False)
    b = await c.post("/api/v1/auth/login", {"email": "nobody@demo.careline.ng", "password": "wrong", "portal": "hospital"}, csrf=False)
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


async def test_account_locks_after_repeated_failures(client, owner_db):
    c = client()
    for _ in range(5):
        await c.post("/api/v1/auth/login", {"email": "admin.abakpa@demo.careline.ng", "password": "bad", "portal": "hospital"}, csrf=False)
    from app.security import limiter
    limiter.reset()
    r = await c.post("/api/v1/auth/login", {"email": "admin.abakpa@demo.careline.ng",
                                            "password": "CareLine-Demo-2026!", "portal": "hospital"}, csrf=False)
    assert r.status_code == 429  # locked even with the right password
    await owner_db.execute("UPDATE users SET locked_until = NULL, failed_logins = 0 WHERE email='admin.abakpa@demo.careline.ng'")


async def test_login_rate_limit(client):
    c = client()
    codes = [(await c.post("/api/v1/auth/login", {"email": f"x{i}@demo.careline.ng", "password": "x", "portal": "hospital"},
                           csrf=False)).status_code for i in range(11)]
    assert codes[-1] == 429


async def test_session_cookie_is_locked_down(client):
    c = client()
    r = await c.http.post("/api/v1/auth/login", json={"email": "nurse.abakpa@demo.careline.ng",
                                                      "password": "CareLine-Demo-2026!", "portal": "hospital"})
    cookie = next(h for h in r.headers.get_list("set-cookie") if h.startswith("careline_session="))
    low = cookie.lower()
    assert "httponly" in low and "secure" in low and "samesite=strict" in low


async def test_csrf_required_for_changes(nurse):
    r = await nurse.post("/api/v1/hospital/patients", new_patient_body(), csrf=False)
    assert r.status_code == 403


async def test_logout_revokes_session(client):
    c = client()
    await c.login("nurse.abakpa@demo.careline.ng")
    assert (await c.get("/api/v1/hospital/dashboard")).status_code == 200
    stolen = c.http.cookies.get("careline_session")
    await c.post("/api/v1/auth/logout")
    other = client()
    other.http.cookies.set("careline_session", stolen, domain="careline.test")
    assert (await other.get("/api/v1/hospital/dashboard")).status_code == 401


async def test_admin_portal_requires_mfa(client):
    c = client()
    out = await c.login("admin@demo.careline.ng", portal="admin")
    assert out["mfa_setup_required"] or out["mfa_required"]
    assert (await c.get("/api/v1/admin/stats")).status_code == 401


async def test_staff_cannot_use_admin_portal(nurse, client):
    assert (await nurse.get("/api/v1/admin/hospitals")).status_code == 403
    c = client()
    r = await c.post("/api/v1/auth/login", {"email": "nurse.abakpa@demo.careline.ng", "password": "CareLine-Demo-2026!",
                                            "portal": "admin"}, csrf=False)
    assert r.status_code == 401


async def test_pending_facility_cannot_sign_in(client):
    c = client()
    r = await c.post("/api/v1/auth/login", {"email": "admin.tudunwada@demo.careline.ng", "password": "CareLine-Demo-2026!",
                                            "portal": "hospital"}, csrf=False)
    assert r.status_code == 403


async def test_new_staff_must_change_temporary_password(client):
    fac_admin = client()
    await fac_admin.login("admin.abakpa@demo.careline.ng")
    r = await fac_admin.post("/api/v1/hospital/staff", {"email": "new.nurse@demo.careline.ng", "full_name": "New Nurse",
                                                         "role": "nurse"})
    assert r.status_code == 201, r.text
    temp = r.json()["temporary_password"]
    c = client()
    out = await c.login("new.nurse@demo.careline.ng", password=temp)
    assert out["must_change_password"]
    assert (await c.get("/api/v1/hospital/patients")).status_code == 403
    weak = await c.post("/api/v1/auth/password", {"current_password": temp, "new_password": "short"})
    assert weak.status_code == 422
    ok = await c.post("/api/v1/auth/password", {"current_password": temp, "new_password": "A-much-Stronger-pass-1"})
    assert ok.status_code == 200
    assert (await c.get("/api/v1/hospital/patients")).status_code == 200


async def test_viewer_role_cannot_change_anything(client):
    fac_admin = client()
    await fac_admin.login("admin.abakpa@demo.careline.ng")
    temp = (await fac_admin.post("/api/v1/hospital/staff", {"email": "viewer@demo.careline.ng", "full_name": "Viewer",
                                                             "role": "viewer"})).json()["temporary_password"]
    v = client()
    await v.login("viewer@demo.careline.ng", password=temp)
    await v.post("/api/v1/auth/password", {"current_password": temp, "new_password": "Viewer-Strong-pass-1"})
    assert (await v.get("/api/v1/hospital/patients")).status_code == 200
    assert (await v.post("/api/v1/hospital/patients", new_patient_body())).status_code == 403


async def test_validation_errors_never_echo_input(nurse):
    r = await nurse.post("/api/v1/hospital/patients", new_patient_body(phone="not-a-phone-SECRET123"))
    assert r.status_code == 422
    assert "SECRET123" not in r.text


async def test_security_headers(nurse):
    r = await nurse.get("/api/v1/hospital/dashboard")
    h = r.headers
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff" and h["cache-control"] == "no-store"
    assert "max-age" in h["strict-transport-security"]


async def test_voice_api_requires_service_token(app):
    import httpx
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://careline.test") as c:
        r = await c.post("/api/voice/calls/inbound", json={"caller_phone": "+2348000000001"})
        assert r.status_code == 401
        r = await c.post("/api/voice/calls/inbound", json={"caller_phone": "+2348000000001"},
                         headers={"Authorization": "Bearer wrong"})
        assert r.status_code == 401


def test_production_refuses_dev_secrets():
    with pytest.raises(ValueError, match="CARELINE_DATA_KEYS"):
        Settings(env="prod")


# --- audit trail ---------------------------------------------------------------------------------------


async def test_audit_chain_detects_tampering(admin, owner_db):
    assert (await admin.get("/api/v1/admin/audit/verify")).json()["ok"] is True
    row = await owner_db.fetchrow("SELECT id, action FROM audit_logs ORDER BY id LIMIT 1 OFFSET 2")
    await owner_db.execute("UPDATE audit_logs SET action = 'tampered' WHERE id = $1", row["id"])
    try:
        out = (await admin.get("/api/v1/admin/audit/verify")).json()
        assert out["ok"] is False and out["broken_at_id"] == row["id"]
    finally:
        await owner_db.execute("UPDATE audit_logs SET action = $2 WHERE id = $1", row["id"], row["action"])


async def test_a_phone_on_the_same_wifi_can_stay_signed_in_while_developing(client, monkeypatch):
    """The phone threw the cookie away (https only, on a plain http address), so signing in led back to the sign-in page."""
    from app.config import get_settings
    from app.security import limiter

    async def cookies(host):
        limiter.reset()
        r = await client().http.post("/api/v1/auth/login", headers={"x-forwarded-host": host},
                                     json={"email": "nurse.abakpa@demo.careline.ng", "password": DEMO_PASSWORD, "portal": "hospital"})
        assert r.status_code == 200
        return ["Secure" in c for c in r.headers.get_list("set-cookie")]
    monkeypatch.setattr(get_settings(), "env", "dev")
    assert await cookies("172.20.10.3:3000") == [False, False]
    assert await cookies("localhost:3000") == await cookies("careline.example.org") == await cookies("8.8.8.8") == [True, True]
    monkeypatch.setattr(get_settings(), "env", "prod")
    assert await cookies("172.20.10.3:3000") == [True, True]


async def test_what_was_done_is_saved_before_the_answer_goes_out(app, nurse, owner_db):
    """On the live server, 24 December: the nurse gave a code, and it was refused half a second later. The answer was faster than the database."""
    pid, saved, count = await find_patient(nurse, "Amaka"), [], "SELECT count(*) FROM mother_otps WHERE given_by = 'clinic'"

    async def watched(scope, receive, send):
        async def answers(message):
            if message["type"] == "http.response.start":
                saved.append(await owner_db.fetchval(count))
            await send(message)
        await app(scope, receive, answers)
    clinic = Client(watched)
    await clinic.login("nurse.abakpa@demo.careline.ng")
    before = await owner_db.fetchval(count)
    assert (await clinic.post(f"/api/v1/hospital/patients/{pid}/sign-in-code", {"who": "patient"})).status_code == 200
    assert saved[-1] == before + 1
    late = [f"{p.name}:{n}" for p in Path("app").rglob("*.py") for n, line in enumerate(p.read_text().splitlines(), 1)
            if "Depends(get_db)" in line]
    assert late == []
