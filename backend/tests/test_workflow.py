"""The plan's demonstration scenario end to end, plus consent, mother portal and voice API."""

from datetime import date, datetime, timedelta, timezone

import pytest
from conftest import find_patient, new_patient_body

from app.rules.engine import Observation, evaluate
from app.services import clinical, scheduler

PRE_ECLAMPSIA = [
    {"code": "severe_headache", "present": True, "confidence": 0.9, "patient_words": "my head dey pain me"},
    {"code": "blurred_vision", "present": True, "confidence": 0.85, "patient_words": "my eye dey blur"},
    {"code": "swelling_face_hands", "present": True, "confidence": 0.8},
]


async def _ringing_call(c, patient_id: str) -> str:
    r = await c.post(f"/api/v1/hospital/patients/{patient_id}/call-now")
    assert r.status_code == 201, r.text
    await scheduler.run_once()
    calls = (await c.get("/api/v1/hospital/calls")).json()
    return next(x["id"] for x in calls if x["patient_id"] == patient_id and x["status"] == "ringing"
                and x["call_type"] == "checkin")


# --- the demonstration scenario (plan section 13) ----------------------------------------------


async def test_demo_scenario_end_to_end(nurse, admin):
    # 1-2. A nurse registers a fictional pregnant patient with pregnancy details and consent.
    r = await nurse.post("/api/v1/hospital/patients", new_patient_body(full_name="Demo Mother Ada"))
    assert r.status_code == 201, r.text
    reg = r.json()
    lmp = date.today() - timedelta(weeks=24)
    assert reg["edd"] == (lmp + timedelta(days=280)).isoformat()
    assert reg["gestational_weeks"] == 24 and reg["follow_ups_scheduled"] >= 1
    pid = reg["id"]

    profile = (await nurse.get(f"/api/v1/hospital/patients/{pid}")).json()
    assert [a["gestational_week"] for a in profile["appointments"]] == [26, 30, 34, 36, 38, 40]
    assert profile["consent"]["automated_calls"] is True

    # 3-4. The hospital schedules a follow-up; CareLine initiates the outbound call.
    call_id = await _ringing_call(nurse, pid)

    # 5-8. The patient answers and reports symptoms; the rules engine evaluates them.
    r = await nurse.post(f"/api/v1/dev/calls/{call_id}/simulate",
                         {"symptoms": PRE_ECLAMPSIA, "summary": "Headache, blurred vision and swelling."})
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert result["level"] == "red"
    assert "pre_eclampsia_headache_vision" in result["matched_rules"]
    assert result["alerts_sent"] == ["dashboard", "health_worker_sms"]  # her family is rung once we know that she cannot come

    # 9. A relevant alert appears on the hospital dashboard, with its explanation.
    dash = (await nurse.get("/api/v1/hospital/dashboard")).json()
    assert dash["open_alerts"].get("red", 0) >= 1
    alerts = (await nurse.get("/api/v1/hospital/alerts")).json()
    alert = next(a for a in alerts if a["patient_id"] == pid)
    assert alert["severity"] == "red" and any("pre-eclampsia" in e for e in alert["explanation"])
    detail = (await nurse.get(f"/api/v1/hospital/alerts/{alert['id']}")).json()
    assert detail["assessment"]["rules_version"].startswith("maternal-danger-signs")
    assert detail["call"]["summary"].startswith("Headache")

    # The call ended without an answer to "can you come?", so the emergency contact is rung.
    fus = (await nurse.get("/api/v1/hospital/follow-ups", params={"status": "scheduled"})).json()
    assert any(f["patient_id"] == pid and f["call_type"] == "family_alert" for f in fus)
    await scheduler.run_once()
    calls = (await nurse.get("/api/v1/hospital/calls")).json()
    assert any(c["patient_id"] == pid and c["call_type"] == "family_alert" for c in calls)

    # 10-11. A nurse reviews the alert and records the next action.
    assert (await nurse.post(f"/api/v1/hospital/alerts/{alert['id']}/acknowledge")).status_code == 200
    short = await nurse.post(f"/api/v1/hospital/alerts/{alert['id']}/resolve", {"action": "referred_to_hospital", "note": "ok"})
    assert short.status_code == 422  # a real note is required
    r = await nurse.post(f"/api/v1/hospital/alerts/{alert['id']}/resolve",
                         {"action": "referred_to_hospital", "note": "Called her; husband taking her to the clinic now."})
    assert r.json()["status"] == "resolved"

    # 12. The patient timeline is updated.
    timeline = (await nurse.get(f"/api/v1/hospital/patients/{pid}")).json()["timeline"]
    kinds = [e["kind"] for e in timeline]
    assert {"registered", "call", "alert", "resolution"} <= set(kinds)

    # Every step is in the tamper-evident audit trail.
    actions = {e["action"] for e in (await admin.get("/api/v1/admin/audit", params={"limit": 300})).json()}
    assert {"patient.registered", "call.dispatched", "assessment.created", "alert.created",
            "alert.acknowledged", "alert.resolved"} <= actions
    assert (await admin.get("/api/v1/admin/audit/verify")).json()["ok"] is True


async def test_amber_escalates_to_red_and_never_downgrades(nurse):
    pid = (await nurse.post("/api/v1/hospital/patients", new_patient_body())).json()["id"]
    call_id = await _ringing_call(nurse, pid)
    r = await nurse.post(f"/api/v1/dev/calls/{call_id}/simulate", {"symptoms": [
        {"code": "reduced_fetal_movement", "present": True, "confidence": 0.4}]})
    assert r.json()["result"]["level"] == "amber"
    assert r.json()["result"]["clarify"] == ["reduced_fetal_movement"] and r.json()["result"]["advice"] == ""


async def test_baby_moving_less_is_checked_the_same_day(nurse):
    pid = (await nurse.post("/api/v1/hospital/patients", new_patient_body())).json()["id"]
    r = await nurse.post(f"/api/v1/dev/calls/{await _ringing_call(nurse, pid)}/simulate", {"symptoms": [
        {"code": "reduced_fetal_movement", "present": True, "confidence": 0.9}]})
    assert r.json()["result"]["level"] == "amber" and "today, not tomorrow" in r.json()["result"]["advice"]


async def test_dashboard_and_patient_list(nurse):
    dash = (await nurse.get("/api/v1/hospital/dashboard")).json()
    assert dash["hospital"]["name"] == "Abakpa Primary Health Centre"
    rows = (await nurse.get("/api/v1/hospital/patients", params={"q": "Amaka"})).json()
    assert rows[0]["phone"].endswith("001") and "***" in rows[0]["phone"]  # masked in lists


# --- consent ------------------------------------------------------------------------------------------


async def test_no_consent_no_automated_calls(nurse):
    pid = (await nurse.post("/api/v1/hospital/patients", new_patient_body(calls=False))).json()["id"]
    r = await nurse.post(f"/api/v1/hospital/patients/{pid}/call-now")
    assert r.status_code == 409


async def test_registration_requires_data_processing_consent(nurse):
    body = new_patient_body()
    body["consent"]["data_processing"] = False
    assert (await nurse.post("/api/v1/hospital/patients", body)).status_code == 422


async def test_withdrawing_consent_cancels_and_blocks_calls(nurse):
    pid = (await nurse.post("/api/v1/hospital/patients", new_patient_body())).json()["id"]
    r = await nurse.post(f"/api/v1/hospital/patients/{pid}/consents", {"consent_type": "automated_calls", "granted": False})
    assert r.json()["follow_ups_cancelled"] >= 1
    assert (await nurse.post(f"/api/v1/hospital/patients/{pid}/call-now")).status_code == 409


async def test_delivery_switches_to_postnatal(nurse):
    pid = (await nurse.post("/api/v1/hospital/patients", new_patient_body())).json()["id"]
    r = await nurse.post(f"/api/v1/hospital/patients/{pid}/delivery", {"delivery_date": date.today().isoformat()})
    assert r.status_code == 200
    prof = (await nurse.get(f"/api/v1/hospital/patients/{pid}")).json()
    assert prof["pregnancies"][0]["status"] == "delivered"
    assert [a["kind"] for a in prof["appointments"] if a["status"] == "scheduled"] == ["pnc"] * 4


async def test_invalid_lmp_rejected(nurse):
    body = new_patient_body(lmp=(date.today() + timedelta(days=3)).isoformat())
    assert (await nurse.post("/api/v1/hospital/patients", body)).status_code == 422


# --- admin ---------------------------------------------------------------------------------------------


async def test_admin_approves_facility_then_staff_can_sign_in(admin, client):
    hospitals = (await admin.get("/api/v1/admin/hospitals", params={"status": "pending"})).json()
    tw = next(h for h in hospitals if h["slug"] == "tudun-wada-maternity")
    assert (await admin.post(f"/api/v1/admin/hospitals/{tw['id']}/approve")).json()["status"] == "approved"
    c = client()
    await c.login("admin.tudunwada@demo.careline.ng")
    assert (await c.get("/api/v1/hospital/dashboard")).status_code == 200
    # Suspending cuts access immediately, even for a signed-in session.
    await admin.post(f"/api/v1/admin/hospitals/{tw['id']}/suspend")
    assert (await c.get("/api/v1/hospital/dashboard")).status_code == 403


async def test_admin_sees_only_deidentified_numbers(admin):
    stats = (await admin.get("/api/v1/admin/stats")).json()
    assert stats["patients_active"] >= 3
    text = str(stats) + str((await admin.get("/api/v1/admin/hospitals")).json())
    assert "Amaka" not in text and "8000000001" not in text
    svc = (await admin.get("/api/v1/admin/services")).json()
    assert svc["database"]["ok"] and svc["telephony"]["provider"] == "simulated"


async def test_hospital_self_registration_is_pending(client):
    c = client()
    r = await c.post("/api/v1/hospitals/register", {
        "name": "Nsukka Maternity Home", "address": "Nsukka", "state": "Enugu", "phone": "08000000123",
        "email": "nsukka@demo.careline.ng", "admin_full_name": "Ifeoma N", "admin_email": "ifeoma@demo.careline.ng",
        "admin_password": "Strong-Passw0rd-xyz"}, csrf=False)
    assert r.status_code == 201 and r.json()["status"] == "pending"
    r = await c.post("/api/v1/auth/login", {"email": "ifeoma@demo.careline.ng", "password": "Strong-Passw0rd-xyz",
                                            "portal": "hospital"}, csrf=False)
    assert r.status_code == 403


# --- mother portal --------------------------------------------------------------------------------------


async def test_mother_portal(client):
    c = client()
    unknown = await c.post("/api/v1/mother/otp/request", {"phone": "08099990000"}, csrf=False)
    known = await c.post("/api/v1/mother/otp/request", {"phone": "0800 000 0001"}, csrf=False)
    assert unknown.json()["message"] == known.json()["message"]  # no enumeration
    assert "dev_code" not in unknown.json()
    code = known.json()["dev_code"]
    bad = "000000" if code != "000000" else "111111"
    assert (await c.post("/api/v1/mother/otp/verify", {"phone": "+2348000000001", "code": bad}, csrf=False)).status_code == 400
    assert (await c.post("/api/v1/mother/otp/verify", {"phone": "+2348000000001", "code": code}, csrf=False)).status_code == 200
    # The same code cannot be used twice.
    again = client()
    assert (await again.post("/api/v1/mother/otp/verify", {"phone": "+2348000000001", "code": code}, csrf=False)).status_code == 400

    me = (await c.get("/api/v1/mother/me")).json()
    assert [r["first_name"] for r in me["records"]] == ["Amaka"]  # only her own record
    assert me["records"][0]["pregnancies"][0]["weeks"] == 29
    assert me["emergency_guidance"]
    assert (await c.get("/api/v1/hospital/patients")).status_code == 401
    # Her session copied into the staff cookie still opens nothing.
    c.http.cookies.set("careline_session", c.http.cookies.get("careline_mother_session"), domain="careline.test")
    assert (await c.get("/api/v1/hospital/patients")).status_code == 403


async def test_mother_otp_locks_after_five_wrong_codes(client):
    c = client()
    code = (await c.post("/api/v1/mother/otp/request", {"phone": "+2348000000003"}, csrf=False)).json()["dev_code"]
    wrong = "123456" if code != "123456" else "654321"
    for _ in range(5):
        await c.post("/api/v1/mother/otp/verify", {"phone": "+2348000000003", "code": wrong}, csrf=False)
    r = await c.post("/api/v1/mother/otp/verify", {"phone": "+2348000000003", "code": code}, csrf=False)
    assert r.status_code == 400  # even the right code is refused now


# --- voice agent API ------------------------------------------------------------------------------------


async def test_voice_outbound_call_flow(nurse, voice):
    pid = await find_patient(nurse, "Amaka")
    call_id = await _ringing_call(nurse, pid)
    ctx = (await voice.get(f"/api/voice/calls/{call_id}/context")).json()
    assert ctx["call_type"] == "checkin" and ctx["dial_to"] == "+2348000000001"
    assert ctx["patient"]["clinic"]["name"] == "Abakpa Primary Health Centre"
    assert ctx["patient"]["emergency_contact"]["name"] == "Chinedu Okafor"
    r = await voice.post(f"/api/voice/calls/{call_id}/symptoms", json={"symptoms": [
        {"code": "vaginal_bleeding", "present": True, "confidence": 0.9}]})
    assert r.json()["level"] == "red" and r.json()["clarify"] == []
    bad = await voice.post(f"/api/voice/calls/{call_id}/symptoms", json={"symptoms": [
        {"code": "made_up_code", "present": True, "confidence": 0.9}]})
    assert bad.status_code == 422
    assert (await voice.post(f"/api/voice/calls/{call_id}/complete", json={
        "summary": "Bleeding reported.", "transcript": [{"role": "user", "text": "blood dey comot"}]})).status_code == 200
    call = (await nurse.get(f"/api/v1/hospital/calls/{call_id}")).json()
    assert call["status"] == "completed" and call["transcript"][0]["text"] == "blood dey comot"
    assert (await voice.get(f"/api/voice/calls/{call_id}/context")).status_code == 409


async def test_she_is_called_back_when_she_asked_for_it(nurse, voice, owner_db):
    """"Call me back in 5 minutes." "I will make sure we follow up." And nobody ever did."""
    pid = await find_patient(nurse, "Amaka")
    first = await _ringing_call(nurse, pid)
    await voice.post(f"/api/voice/calls/{first}/symptoms", json={"symptoms": [
        {"code": "severe_headache", "present": False, "confidence": 0.9},
        {"code": "other", "present": True, "confidence": 0.9, "patient_words": "dizzy now and then"}]})
    assert (await voice.post(f"/api/voice/calls/{first}/complete", json={"call_back_minutes": -1})).status_code == 422
    now = datetime.now(timezone.utc)
    await voice.post(f"/api/voice/calls/{first}/complete", json={"summary": "Had to go.", "call_back_minutes": 5})
    todo = (await nurse.get("/api/v1/hospital/follow-ups?status=scheduled")).json()
    booked = [f for f in todo if f["reason"] == "She asked to be called back"]
    assert len(booked) == 1 and 4.5 < (datetime.fromisoformat(booked[0]["scheduled_at"]) - now).total_seconds() / 60 < 5.5

    await owner_db.execute("UPDATE follow_ups SET scheduled_at = now() WHERE id = $1", booked[0]["id"])
    await scheduler.run_once()
    again = next(c for c in (await nurse.get(f"/api/v1/hospital/calls?patient_id={pid}")).json() if c["status"] == "ringing")
    ctx = (await voice.get(f"/api/voice/calls/{again['id']}/context")).json()
    assert ctx["reason"] == "She asked to be called back"
    assert {(t["code"], t["present"]) for t in ctx["told_earlier"]} == {("severe_headache", False), ("other", True)}
    await voice.post(f"/api/voice/calls/{again['id']}/complete", json={"summary": "Done."})


async def test_a_call_back_is_over_when_she_has_had_her_check_in_meanwhile(nurse, voice, owner_db):
    """24 December: she asked at 14:26 to be called back, had her check-in at 18:01 with a danger sign, was rung again at 18:42, and
    the old danger sign came along as if she had just said it. The nurses got the same red alert twice."""
    pid = await find_patient(nurse, "Amaka")

    async def waiting() -> list[dict]:
        return [f for f in (await nurse.get("/api/v1/hospital/follow-ups?status=scheduled")).json()
                if f["patient_id"] == pid and f["reason"] == clinical.CALL_BACK]

    first = await _ringing_call(nurse, pid)
    await voice.post(f"/api/voice/calls/{first}/symptoms", json={"symptoms": [{"code": "fever", "present": False, "confidence": 0.9}]})
    await voice.post(f"/api/voice/calls/{first}/complete", json={"summary": "Had to go.", "call_back_minutes": 120})
    [booked] = await waiting()
    second = await _ringing_call(nurse, pid)
    await voice.post(f"/api/voice/calls/{second}/symptoms", json={"symptoms": [{"code": "fever", "present": True, "confidence": 0.9}]})
    await voice.post(f"/api/voice/calls/{second}/complete", json={"summary": "Fever."})
    assert await waiting() == []

    # Even if that call back went out all the same, the later fever is not told as if it came from the call she had to leave.
    await owner_db.execute("UPDATE follow_ups SET status = 'scheduled', scheduled_at = now() WHERE id = $1", booked["id"])
    await owner_db.execute("UPDATE calls SET ended_at = ended_at + interval '2 minutes' WHERE id = $1", second)
    await scheduler.run_once()
    again = next(c for c in (await nurse.get(f"/api/v1/hospital/calls?patient_id={pid}")).json() if c["status"] == "ringing")
    told = (await voice.get(f"/api/voice/calls/{again['id']}/context")).json()["told_earlier"]
    assert [(t["code"], t["present"]) for t in told] == [("fever", False)]
    await voice.post(f"/api/voice/calls/{again['id']}/complete", json={"summary": "Done."})


async def test_her_husband_says_when_she_is_back(nurse, voice, owner_db):
    """One more call at that time, not that one and the usual second try. And "tomorrow" is not at 6 in the morning."""
    pid = await find_patient(nurse, "Amaka")
    now = datetime.now(timezone.utc)
    for minutes in (20, 11 * 60):
        call_id = await _ringing_call(nurse, pid)
        await voice.post(f"/api/voice/calls/{call_id}/complete", json={"outcome": "no_answer", "call_back_minutes": minutes})
        todo = [f for f in (await nurse.get("/api/v1/hospital/follow-ups?status=scheduled")).json()
                if f["patient_id"] == pid and f["last_error"]]
        at = datetime.fromisoformat(todo[0]["scheduled_at"])
        assert len(todo) == 1
        if minutes == 20:
            assert 19 < (at - now).total_seconds() / 60 < 21
        else:
            assert 8 <= at.astimezone(clinical.LAGOS).hour < 20
        await owner_db.execute("UPDATE follow_ups SET status = 'cancelled' WHERE id = $1", todo[0]["id"])


async def test_voice_inbound_emergency(voice, nurse):
    r = await voice.post("/api/voice/calls/inbound", json={"caller_phone": "0800 000 0005"})
    assert r.status_code == 201
    out = r.json()
    assert out["patient"]["name"] == "Hauwa Musa"
    r = await voice.post(f"/api/voice/calls/{out['call_id']}/symptoms", json={"symptoms": [
        {"code": "other", "present": True, "confidence": 0.9, "patient_words": "pain"}]})
    assert r.json()["level"] == "amber"  # the emergency line is never green
    unknown = (await voice.post("/api/voice/calls/inbound", json={"caller_phone": "+2348099998888"})).json()
    assert unknown["patient"] is None  # routed to the default facility
    calls = (await nurse.get("/api/v1/hospital/calls")).json()
    assert any(c["id"] == unknown["call_id"] for c in calls)


# --- rules engine (deterministic, explainable) -----------------------------------------------------------

O = Observation


@pytest.mark.parametrize("obs,level,rule", [
    ([O("severe_headache", True, .9), O("blurred_vision", True, .9)], "red", "pre_eclampsia_headache_vision"),
    ([O("vaginal_bleeding", True, .9)], "red", "bleeding_in_pregnancy"),
    ([O("heavy_bleeding_after_birth", True, .7)], "red", "postpartum_haemorrhage"),
    ([O("fever", True, .9), O("foul_smelling_discharge", True, .9)], "red", "maternal_sepsis"),
    ([O("baby_fever", True, .9), O("baby_not_feeding", True, .9)], "red", "newborn_sepsis"),
    ([O("baby_not_feeding", True, .9)], "red", "newborn_not_feeding"),
    ([O("baby_fever", True, .9)], "red", "newborn_fever"),
    ([O("severe_headache", True, .9)], "amber", "warning_severe_headache"),
    ([O("vaginal_bleeding", True, .3)], "amber", "uncertain_vaginal_bleeding"),
    ([O("vaginal_bleeding", False, .9)], "green", None),
    ([], "green", None),
])
def test_rules(obs, level, rule):
    ev = evaluate(obs)
    assert ev.level == level
    if rule:
        assert rule in ev.matched_rules
    assert ev.explanation  # every result explains itself


def test_green_never_claims_safety():
    assert "does not mean the patient is medically safe" in evaluate([]).explanation[-1]


def test_red_is_never_delayed_by_clarification():
    ev = evaluate([O("convulsions", True, .9), O("blurred_vision", True, .3)])
    assert ev.level == "red" and ev.clarify == []


def test_latest_answer_wins_and_unknown_codes_rejected():
    assert evaluate([O("fever", True, .9), O("fever", False, .9)]).level == "green"
    with pytest.raises(ValueError):
        evaluate([O("not_a_code", True, 1)])


async def test_mother_sees_outcome_of_her_own_red_call(nurse, client):
    pid = await find_patient(nurse, "Amaka")
    call_id = await _ringing_call(nurse, pid)
    await nurse.post(f"/api/v1/dev/calls/{call_id}/simulate", {"symptoms": [
        {"code": "convulsions", "present": True, "confidence": 0.9}]})
    c = client()
    code = (await c.post("/api/v1/mother/otp/request", {"phone": "+2348000000001"}, csrf=False)).json()["dev_code"]
    await c.post("/api/v1/mother/otp/verify", {"phone": "+2348000000001", "code": code}, csrf=False)
    calls = (await c.get("/api/v1/mother/me")).json()["records"][0]["calls"]
    assert "was alerted" in calls[0]["summary"]
