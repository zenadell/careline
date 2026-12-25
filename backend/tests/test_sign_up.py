"""A mother makes her own account: her name, her clinic and whom to call, after the code that came to her phone."""

from datetime import date, timedelta

import pytest

from app.config import get_settings
from app.services import sign_in
from tests.conftest import SMS_CODE, by_sms, find_patient

M, H = "/api/v1/mother", "/api/v1/hospital"
HUSBAND = {"name": "Obinna Eze", "relationship": "husband", "phone": "0803 555 8001"}


async def clinic(c, name="Abakpa"):
    return next(x["id"] for x in (await c.get(f"{M}/clinics")).json() if name in x["name"])


async def sign_up(c, number, name="Ngozi Eze", **changes):
    proof = (await by_sms(c, number, new=True)).json().get("proof", "")
    body = {"phone": number, "proof": proof, "full_name": name, "clinic_id": await clinic(c), "contact": HUSBAND, "agrees": True}
    return await c.post(f"{M}/signup", body | changes, csrf=False)


async def test_she_makes_her_own_account_without_the_clinic(client, nurse, other_nurse):
    phone, c = "+2348035558002", client()
    first = (await by_sms(c, phone, new=True)).json()
    assert first["account"] is False and (await c.get(f"{M}/me")).status_code == 401  # the code alone opens nothing yet
    r = await c.post(f"{M}/signup", {"phone": phone, "proof": first["proof"], "full_name": "  Ngozi   Eze ", "clinic_id": await clinic(c),
                                     "contact": HUSBAND, "agrees": True}, csrf=False)
    assert r.status_code == 201, r.text
    [rec] = (await c.get(f"{M}/me")).json()["records"]
    assert rec["first_name"] == "Ngozi" and "Abakpa" in rec["facility"]["name"] and rec["pregnancies"] == []
    contact = (await c.get(f"{M}/profile")).json()["emergency_contact"]
    assert contact["name"] == "Obinna Eze" and contact["relationship"] == "husband"

    # Her clinic sees her at once: whom to call, what she agreed to, and that the number is hers. Another clinic does not.
    pid = await find_patient(nurse, "Ngozi Eze")
    d = (await nurse.get(f"{H}/patients/{pid}")).json()
    assert d["patient"]["self_registered"] and d["patient"]["phone_checked_at"] and d["patient"]["hospital_number"].startswith("CL-")
    assert d["emergency_contacts"][0]["phone"] == "+2348035558001"
    assert d["consent"]["automated_calls"] and d["consent"]["data_processing"] and d["consent"]["sms"]
    assert (await other_nurse.get(f"{H}/patients/{pid}")).status_code == 404
    row = next(x for x in (await nurse.get(f"{H}/patients")).json() if x["id"] == pid)
    assert row["self_registered"] and "edd" not in row

    # Next time: her number and a code. And her husband signs in with his own number.
    again, he = client(), client()
    assert (await by_sms(again, phone)).json()["account"] is True
    assert (await again.get(f"{M}/me")).json()["records"][0]["first_name"] == "Ngozi"
    assert (await by_sms(he, "+2348035558001", "family")).status_code == 200
    assert (await he.get("/api/v1/family/me")).json()["for"][0]["first_name"] == "Ngozi"


async def test_nobody_makes_an_account_without_the_code(client, monkeypatch):
    c, phone = client(), "+2348035558003"
    assert (await sign_up(c, phone, proof="")).status_code == 400
    assert (await sign_up(c, "+2348035558004", phone=phone)).status_code == 400  # the proof is for another phone
    idx = sign_in.phone_index(phone)
    assert (await sign_up(c, "+2348035558005", phone=phone, proof=sign_in._proof(idx, 1_700_000_000))).status_code == 400  # too old
    assert (await sign_up(c, "+2348035558006", phone=phone, proof="9999999999." + "0" * 64)).status_code == 400
    assert (await c.get(f"{M}/me")).status_code == 401


@pytest.mark.parametrize("wrong", [
    {"full_name": "Ngozi"}, {"full_name": "Ngozi 123"}, {"agrees": False}, {"clinic_id": "00000000-0000-0000-0000-000000000000"},
    {"contact": HUSBAND | {"phone": "+2348035558010"}}, {"contact": HUSBAND | {"phone": "12"}}])
async def test_what_the_form_does_not_take(client, wrong):
    assert (await sign_up(client(), "+2348035558010", **wrong)).status_code == 422


async def test_two_taps_make_one_account(client, nurse):
    c, phone = client(), "+2348035558011"
    proof = (await by_sms(c, phone, new=True)).json()["proof"]
    body = {"phone": phone, "proof": proof, "full_name": "Twice Tapped", "clinic_id": await clinic(c), "contact": HUSBAND, "agrees": True}
    assert [(await c.post(f"{M}/signup", body, csrf=False)).status_code for _ in range(2)] == [201, 201]
    assert len([x for x in (await nurse.get(f"{H}/patients", params={"q": "Twice Tapped"})).json()]) == 1


async def test_only_a_registered_number_signs_in(client, twilio):
    """A number without an account is told so at once, and no SMS is spent on it. Once she has made her account, it signs in."""
    c, phone = client(), "+2348035558012"
    r = await c.post(f"{M}/otp/request", {"phone": phone}, csrf=False)
    assert r.status_code == 404 and "not registered" in r.json()["detail"] and twilio.asked == []
    r = await c.post("/api/v1/family/otp/request", {"phone": phone}, csrf=False)
    assert r.status_code == 404 and "not registered" in r.json()["detail"] and twilio.asked == []
    assert (await sign_up(c, phone, "Now Registered")).status_code == 201
    assert (await by_sms(client(), phone)).json() == {"ok": True, "account": True}
    # And the other way round: her account is not made twice.
    r = await client().post(f"{M}/otp/request", {"phone": phone, "new": True}, csrf=False)
    assert r.status_code == 409 and "already has an account" in r.json()["detail"] and twilio.asked == []


async def test_a_mother_her_clinic_registered_just_signs_in(client, nurse):
    """Amaka's record is there already: the form does not make a second one."""
    c = client()
    assert (await c.post(f"{M}/otp/request", {"phone": "+2348000000001", "new": True}, csrf=False)).status_code == 409
    code = (await c.post(f"{M}/otp/request", {"phone": "+2348000000001"}, csrf=False)).json()["dev_code"]
    assert (await c.post(f"{M}/otp/verify", {"phone": "+2348000000001", "code": code}, csrf=False)).json() == {"ok": True, "account": True}


@pytest.mark.parametrize("kind, days, status, visit", [("due", 100, "active", "anc"), ("period", -140, "active", "anc"), ("born", -2, "delivered", "pnc")])
async def test_she_says_how_far_she_is_and_the_visits_and_calls_start(client, nurse, kind, days, status, visit):
    phone, c = f"+23480355581{abs(days):02d}"[:14], client()
    name = f"Far {kind.title()}"
    assert (await sign_up(c, phone, name)).status_code == 201
    day = date.today() + timedelta(days=days)
    assert (await c.post(f"{M}/pregnancy", {"kind": kind, "day": (date.today() + timedelta(days=400 if kind != 'born' else 1)).isoformat()})).status_code == 422
    r = await c.post(f"{M}/pregnancy", {"kind": kind, "day": day.isoformat()})
    assert r.status_code == 201 and r.json()["status"] == status, r.text
    rec = (await c.get(f"{M}/me")).json()["records"][0]
    assert rec["pregnancies"][0]["status"] == status and rec["upcoming_appointments"][0]["kind"] == visit and rec["next_call_at"]
    if kind == "period":
        assert rec["pregnancies"][0]["weeks"] == 20
    assert (await c.post(f"{M}/pregnancy", {"kind": kind, "day": day.isoformat()})).status_code == 409  # asked once
    pid = await find_patient(nurse, name)
    assert (await nurse.post(f"{H}/patients/{pid}/pregnancy", {"kind": kind, "day": day.isoformat()})).status_code == 409


async def test_her_nurse_can_say_it_for_her(client, nurse, other_nurse):
    c = client()
    await sign_up(c, "+2348035558020", "Later Told")
    pid, what = await find_patient(nurse, "Later Told"), {"kind": "due", "day": (date.today() + timedelta(days=60)).isoformat()}
    assert (await other_nurse.post(f"{H}/patients/{pid}/pregnancy", what)).status_code == 404
    assert (await nurse.post(f"{H}/patients/{pid}/pregnancy", what)).status_code == 201
    assert (await c.get(f"{M}/me")).json()["records"][0]["pregnancies"][0]["edd"] == what["day"]


async def test_she_can_ask_for_help_before_she_has_said_how_far_she_is(client, nurse, voice):
    phone, c = "+2348035558021", client()
    await sign_up(c, phone, "Quick Help")
    call = (await voice.post("/api/voice/calls/inbound", json={"caller_phone": phone})).json()
    assert call["patient"]["name"] == "Quick Help" and call["patient"]["due_date"] is None
    assert call["patient"]["emergency_contact"]["name"] == "Obinna Eze"
    r = await voice.post(f"/api/voice/calls/{call['call_id']}/symptoms", json={"symptoms": [
        {"code": "vaginal_bleeding", "present": True, "confidence": 0.95, "patient_words": "I am bleeding"}]})
    assert r.status_code == 200 and r.json()["level"] == "red"
    await voice.post(f"/api/voice/calls/{call['call_id']}/complete", json={"summary": "", "transcript": [], "outcome": "completed"})


async def test_a_demo_number_can_show_the_sign_up_on_stage(client, twilio, monkeypatch):
    s, phone, c = get_settings(), "+2348000000777", client()
    monkeypatch.setattr(s, "env", "prod")
    monkeypatch.setattr(s, "demo_code", "246810")
    await c.post(f"{M}/otp/request", {"phone": phone, "new": True}, csrf=False)
    proof = (await c.post(f"{M}/otp/verify", {"phone": phone, "code": "246810"}, csrf=False)).json()["proof"]
    r = await c.post(f"{M}/signup", {"phone": phone, "proof": proof, "full_name": "Stage Mother", "clinic_id": await clinic(c),
                                     "contact": HUSBAND, "agrees": True}, csrf=False)
    assert r.status_code == 201 and twilio.asked == [] and SMS_CODE
