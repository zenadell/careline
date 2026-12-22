"""Everything in frontend/BACKEND_NEEDS.md: appointments, callbacks, profile, settings,
assignment, reports, paging and alert notes."""

import uuid
from datetime import date, datetime, timedelta, timezone

import asyncpg
import pytest

from tests.conftest import find_patient, new_patient_body

H = "/api/v1/hospital"
LAGOS = timezone(timedelta(hours=1))
HAUWA, FUNKE = "+2348000000005", "+2348000000003"


def today() -> date:
    return datetime.now(LAGOS).date()


async def register(c, **over) -> str:
    r = await c.post(f"{H}/patients", new_patient_body(**over))
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def detail(c, pid):
    return (await c.get(f"{H}/patients/{pid}")).json()


async def staff_id(c, name):
    return next(s["user_id"] for s in (await c.get(f"{H}/staff")).json() if name in s["full_name"])


@pytest.fixture
async def facility_admin(client):
    c = client()
    await c.login("admin.abakpa@demo.careline.ng")
    return c


async def sign_in_mother(client, phone):
    m = client()
    code = (await m.post("/api/v1/mother/otp/request", {"phone": phone}, csrf=False)).json()["dev_code"]
    r = await m.post("/api/v1/mother/otp/verify", {"phone": phone, "code": code}, csrf=False)
    assert r.status_code == 200, r.text
    return m


def lagos(iso):
    return datetime.fromisoformat(iso).astimezone(LAGOS)


# --- appointments ---------------------------------------------------------------------

async def test_appointments_list_shape_filters_and_isolation(nurse, other_nurse):
    pid = await register(nurse, full_name="List Mother")
    q = {"from": today().isoformat(), "to": (today() + timedelta(days=200)).isoformat()}
    rows = (await nurse.get(f"{H}/appointments", params=q)).json()
    mine = [r for r in rows if r["patient_id"] == pid]
    assert mine and mine[0]["patient_name"] == "List Mother" and mine[0]["kind"] == "anc"
    assert mine[0]["time"] is None and all(r["reminder_status"] == "queued" for r in mine)
    assert [r["date"] for r in rows] == sorted(r["date"] for r in rows)
    assert (await nurse.get(f"{H}/appointments", params=q | {"status": "missed"})).json() == []
    others = (await other_nurse.get(f"{H}/appointments", params=q)).json()
    assert others and not {r["patient_id"] for r in others} & {r["patient_id"] for r in rows}
    bad = await nurse.get(f"{H}/appointments", params={"from": "2026-05-01", "to": "2026-01-01"})
    assert bad.status_code == 422


async def test_reschedule_moves_the_linked_reminder(nurse, other_nurse):
    pid = await register(nurse)
    d = await detail(nurse, pid)
    a = d["appointments"][-1]
    before = len(d["follow_ups"])
    new = today() + timedelta(days=30)
    url = f"{H}/appointments/{a['id']}"
    assert (await other_nurse.patch(url, {"date": new.isoformat()})).status_code == 404
    r = await nurse.patch(url, {"date": new.isoformat(), "time": "11:30"})
    assert r.status_code == 200, r.text
    assert (r.json()["date"], r.json()["time"], r.json()["reminder_status"]) == (new.isoformat(), "11:30", "queued")
    after = await detail(nurse, pid)
    assert len(after["follow_ups"]) == before  # moved, not duplicated
    assert (new - timedelta(days=2)) in [lagos(f["scheduled_at"]).date() for f in after["follow_ups"]]
    # Tomorrow's visit can still get a reminder only if it falls before the visit.
    r = await nurse.patch(url, {"date": today().isoformat()})
    assert r.json()["reminder_status"] == "none"


async def test_attended_and_missed(nurse):
    pid = await register(nurse)
    a = (await detail(nurse, pid))["appointments"][0]
    url = f"{H}/appointments/{a['id']}"
    assert (await nurse.patch(url, {"status": "attended"})).status_code == 409  # still in the future
    assert (await nurse.patch(url, {"date": "2020-01-01"})).status_code == 422
    assert (await nurse.patch(url, {})).status_code == 422
    assert (await nurse.patch(url, {"date": today().isoformat()})).status_code == 200
    assert (await nurse.patch(url, {"status": "missed"})).json()["status"] == "missed"
    # A missed visit can be booked again, and gets a new reminder call.
    r = await nurse.patch(url, {"date": (today() + timedelta(days=9)).isoformat()})
    assert (r.json()["status"], r.json()["reminder_status"]) == ("scheduled", "queued")


async def test_no_reminder_without_call_consent(nurse):
    pid = await register(nurse, consent={"data_processing": True, "automated_calls": False})
    a = (await detail(nurse, pid))["appointments"][0]
    r = await nurse.patch(f"{H}/appointments/{a['id']}", {"date": (today() + timedelta(days=12)).isoformat()})
    assert r.json()["reminder_status"] == "none"
    assert (await detail(nurse, pid))["follow_ups"] == []


# --- mother: callback and profile --------------------------------------------------------

async def test_callback_request_reaches_staff_once(nurse, other_nurse, client):
    m = await sign_in_mother(client, HAUWA)
    assert (await m.post("/api/v1/mother/callback-request", csrf=False)).status_code == 403
    r = await m.post("/api/v1/mother/callback-request", {"reason": "my leg dey swell"})
    assert r.status_code == 201 and r.json()["expected_within_minutes"] == 30 and "112" in r.json()["message"]
    await m.post("/api/v1/mother/callback-request")  # a second tap does not make a second alert
    rows = [a for a in (await nurse.get(f"{H}/alerts")).json() if a["source"] == "callback_request"]
    assert len(rows) == 1
    a = rows[0]
    assert (a["severity"], a["call_id"], a["patient_name"], a["hospital_number"]) == ("amber", None, "Hauwa Musa", "ABK/0002")
    d = (await nurse.get(f"{H}/alerts/{a['id']}")).json()
    assert d["request_reason"] == "my leg dey swell" and d["call"] is None and d["assessment"] is None
    assert "swell" not in str(a)  # her words are only on the audited detail page
    assert not [x for x in (await other_nurse.get(f"{H}/alerts?status=all")).json() if x["source"] == "callback_request"]
    r = await nurse.post(f"{H}/alerts/{a['id']}/resolve", {"action": "patient_reached_stable", "note": "Called her back"})
    assert r.status_code == 200
    assert (await m.post("/api/v1/mother/callback-request")).status_code == 201  # can ask again later


async def test_callback_is_rate_limited(client):
    m = await sign_in_mother(client, FUNKE)
    codes = [(await m.post("/api/v1/mother/callback-request")).status_code for _ in range(6)]
    assert codes == [201] * 5 + [429]


async def test_callback_reason_encrypted_at_rest(owner_db, client):
    m = await sign_in_mother(client, FUNKE)
    await m.post("/api/v1/mother/callback-request", {"reason": "secret words here"})
    stored = [r["request_reason"] for r in await owner_db.fetch("SELECT request_reason FROM alerts WHERE request_reason IS NOT NULL")]
    assert stored and not any("secret" in s for s in stored)


async def test_mother_profile(client, nurse):
    m = await sign_in_mother(client, HAUWA)
    p = (await m.get("/api/v1/mother/profile")).json()
    assert p["full_name"] == "Hauwa Musa" and "***" in p["phone"] and p["emergency_contact"]["name"] == "Aisha Musa"
    assert "***" in p["emergency_contact"]["phone"]
    assert (await m.patch("/api/v1/mother/profile", {"phone": "+2348011119999"})).status_code == 422
    assert (await m.patch("/api/v1/mother/profile", {"language": "ha"})).status_code == 200
    pid = await find_patient(nurse, "Hauwa")
    assert (await detail(nurse, pid))["patient"]["language"] == "ha"
    assert (await detail(nurse, await find_patient(nurse, "Amaka")))["patient"]["language"] == "pcm"  # nobody else's


async def test_mother_me_new_fields(client):
    rec = (await (await sign_in_mother(client, HAUWA)).get("/api/v1/mother/me")).json()
    r = rec["records"][0]
    assert "careline_phone" in rec and r["next_call_at"]
    assert r["pregnancies"][0]["days"] // 7 == r["pregnancies"][0]["weeks"]
    assert r["upcoming_appointments"][0]["time"] == "09:00"


# --- settings, assignment --------------------------------------------------------------------

async def test_facility_settings(facility_admin, nurse, other_nurse):
    s = (await nurse.get(f"{H}/settings")).json()
    assert s["checkin_time"] == "10:00" and len(s["languages"]) == 5
    assert (await nurse.patch(f"{H}/settings", {"checkin_time": "09:00"})).status_code == 403
    assert (await facility_admin.patch(f"{H}/settings", {"checkin_time": "03:00"})).status_code == 422
    assert (await facility_admin.patch(f"{H}/settings", {"name": "Teaching Hospital"})).status_code == 422
    try:
        r = await facility_admin.patch(f"{H}/settings", {"checkin_time": "14:30", "languages": ["en", "pcm"]})
        assert r.status_code == 200, r.text
        assert (await other_nurse.get(f"{H}/settings")).json()["checkin_time"] == "10:00"
        fus = (await detail(nurse, await register(nurse)))["follow_ups"]
        assert {lagos(f["scheduled_at"]).strftime("%H:%M") for f in fus} == {"14:30"}
        assert (await nurse.post(f"{H}/patients", new_patient_body(language="yo"))).status_code == 422
    finally:
        await facility_admin.patch(f"{H}/settings", {"checkin_time": "10:00", "languages": ["pcm", "en", "yo", "ha", "ig"]})


async def test_sms_escalation_off_keeps_dashboard_and_family(facility_admin, nurse):
    try:
        await facility_admin.patch(f"{H}/settings", {"sms_escalation": False})
        pid = await register(nurse, full_name="Sms Mother")
        await nurse.post(f"{H}/patients/{pid}/call-now")
        call = next(c for c in (await nurse.get(f"{H}/calls")).json() if c["patient_id"] == pid)
        await nurse.post(f"/api/v1/dev/calls/{call['id']}/simulate",
                         {"symptoms": [{"code": "vaginal_bleeding", "present": True, "confidence": 0.95}]})
        a = next(x for x in (await nurse.get(f"{H}/alerts")).json() if x["patient_id"] == pid)
        assert a["severity"] == "red" and a["matched_rules"]
        channels = {n["channel"] for n in (await nurse.get(f"{H}/alerts/{a['id']}")).json()["notifications"]}
        assert channels == {"dashboard", "call"}
    finally:
        await facility_admin.patch(f"{H}/settings", {"sms_escalation": True})


async def test_assignment(nurse, other_nurse):
    me = await staff_id(nurse, "Ngozi")
    outsider = await staff_id(other_nurse, "Bisi")
    assert (await nurse.post(f"{H}/patients", new_patient_body(assigned_to=outsider))).status_code == 422
    pid = await register(nurse, assigned_to=me, date_of_birth="2000-01-15")
    row = next(r for r in (await nurse.get(f"{H}/patients", params={"limit": 200})).json() if r["id"] == pid)
    assert row["assigned_to"] == me and row["age"] >= 26 and row["area"] == "Abakpa"
    assert row["next_follow_up_at"] and row["open_alert"] is False and "Test Street" not in str(row)
    at = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    f = (await nurse.post(f"{H}/patients/{pid}/follow-ups", {"scheduled_at": at})).json()
    assert f["assigned_to"] == me and f["hospital_number"]  # defaults to her assigned worker
    assert (await nurse.post(f"{H}/patients/{pid}/follow-ups", {"scheduled_at": at, "assigned_to": outsider})).status_code == 422
    assert (await nurse.patch(f"{H}/patients/{pid}", {"assigned_to": None})).status_code == 200
    assert (await detail(nurse, pid))["patient"]["assigned_to"] is None


# --- reports, paging, notes -----------------------------------------------------------------------

async def test_reports(nurse, other_nurse):
    r = (await nurse.get(f"{H}/reports", params={"days": 7})).json()
    assert set(r) >= {"completion_rate", "response_rate", "missed_rate", "median_resolution_minutes", "alert_categories"}
    assert sum(c["count"] for c in r["alert_categories"]) == r["counts"]["alerts"] == \
        len((await nurse.get(f"{H}/alerts?status=all")).json())
    other = (await other_nurse.get(f"{H}/reports")).json()
    assert other["counts"]["calls"] == 0 and other["response_rate"] is None
    assert (await nurse.get(f"{H}/reports", params={"days": 0})).status_code == 422


@pytest.mark.parametrize("path", ["calls", "follow-ups", "alerts?status=all"])
async def test_paging(nurse, path):
    sep = "&" if "?" in path else "?"
    full = await nurse.get(f"{H}/{path}")
    ids = [r["id"] for r in full.json()]
    assert int(full.headers["x-total-count"]) == len(ids) >= 1
    paged = []
    for offset in range(0, len(ids), 5):
        paged += [r["id"] for r in (await nurse.get(f"{H}/{path}{sep}limit=5&offset={offset}")).json()]
    assert paged == ids


async def test_follow_up_status_filter(nurse):
    async def get(status):
        return await nurse.get(f"{H}/follow-ups", params={"status": status})
    pid = await register(nurse, full_name="Filter Mother")
    fid = (await nurse.post(f"{H}/patients/{pid}/call-now")).json()["id"]  # now being dialled, no longer "scheduled"
    assert fid not in [f["id"] for f in (await get("scheduled")).json()]
    several = await get("scheduled,dispatching,in_progress")
    assert fid in [f["id"] for f in several.json()]
    assert {f["status"] for f in several.json()} <= {"scheduled", "dispatching", "in_progress"}
    counts = [int((await get(s)).headers["x-total-count"]) for s in ("scheduled", "dispatching", "in_progress")]
    assert int(several.headers["x-total-count"]) == sum(counts)
    assert (await get("scheduled,nonsense")).status_code == 422


async def test_alert_notes(nurse, other_nurse, app_db):
    a = (await nurse.get(f"{H}/alerts?status=all")).json()[0]
    url = f"{H}/alerts/{a['id']}/notes"
    assert (await other_nurse.post(url, {"text": "peeking"})).status_code == 404
    assert (await nurse.post(url, {"text": " "})).status_code == 422
    r = await nurse.post(url, {"text": "Called twice, no answer"})
    assert r.status_code == 201 and r.json()["author"].startswith("Ngozi")
    notes = (await nurse.get(f"{H}/alerts/{a['id']}")).json()["notes"]
    assert notes[-1]["text"] == "Called twice, no answer"
    # Database level: invisible without a tenant, and never editable.
    assert await app_db.fetchval("SELECT count(*) FROM alert_notes") == 0
    for sql in ("UPDATE alert_notes SET text = 'x'", "DELETE FROM alert_notes"):
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await app_db.execute(sql)


async def test_unknown_ids_are_404(nurse):
    x = uuid.uuid4()
    assert (await nurse.patch(f"{H}/appointments/{x}", {"time": "10:00"})).status_code == 404
    assert (await nurse.post(f"{H}/alerts/{x}/notes", {"text": "hello"})).status_code == 404


# --- retries ---------------------------------------------------------------------------------------

async def test_unanswered_call_is_retried_then_given_up(nurse, owner_db):
    pid = await register(nurse, full_name="Retry Mother")
    fid = uuid.UUID((await nurse.post(f"{H}/patients/{pid}/call-now")).json()["id"])
    for attempt in (1, 2, 3):
        call = next(c for c in (await nurse.get(f"{H}/calls")).json() if c["patient_id"] == pid and c["status"] == "ringing")
        await nurse.post(f"/api/v1/dev/calls/{call['id']}/simulate", {"outcome": "no_answer"})
        fu = next(f for f in (await detail(nurse, pid))["follow_ups"] if f["id"] == str(fid))
        assert fu["attempts"] == attempt
        if attempt < 3:
            assert fu["status"] == "scheduled" and 8 <= lagos(fu["scheduled_at"]).hour < 20
            assert datetime.fromisoformat(fu["scheduled_at"]) > datetime.now(timezone.utc) + timedelta(hours=1)
            await owner_db.execute("UPDATE follow_ups SET scheduled_at = now() WHERE id = $1", fid)
            await nurse.post("/api/v1/dev/scheduler/run")
    assert fu["status"] == "no_answer"
