"""After a danger sign CareLine gets help itself (services/help.py, places.py), and people sign in without any SMS company."""

import json
import uuid

import pytest

from app.models import Hospital
from app.services import places, scheduler
from tests.conftest import new_patient_body
from tests.test_workflow import PRE_ECLAMPSIA, _ringing_call

H, V = "/api/v1/hospital", "/api/voice/calls"
SWEAR = {"summary": "Bad headache, cannot see well.", "transcript": [], "outcome": "completed"}
numbers = iter(range(10, 99))


@pytest.fixture
async def nsukka(client):
    c = client()
    await c.login("nurse.nsukka@demo.careline.ng")
    return c


async def danger(nurse, voice, name, **body):
    """She has told CareLine about a danger sign, and is still on the line. Returns her id, the call and her family's number."""
    family = f"+23480355500{next(numbers)}"
    if "emergency_contact" not in body:
        body["emergency_contact"] = {"name": "Emeka Test", "relationship": "husband", "phone": family, "language": "en"}
    r = await nurse.post(f"{H}/patients", new_patient_body(full_name=name, phone=f"+23480355600{next(numbers)}", **body))
    assert r.status_code == 201, r.text
    call = await _ringing_call(nurse, r.json()["id"])
    out = (await voice.post(f"{V}/{call}/symptoms", json={"symptoms": PRE_ECLAMPSIA})).json()
    assert out["level"] == "red" and not any("family" in a for a in out["alerts_sent"])  # nobody has been rung yet
    return r.json()["id"], call, family


async def alert_of(nurse, call):
    row = next(a for a in (await nurse.get(f"{H}/alerts")).json() if a["call_id"] == call)
    return (await nurse.get(f"{H}/alerts/{row['id']}")).json()


async def family_call(nurse, pid):
    await scheduler.run_once(limit=100)
    return [c for c in (await nurse.get(f"{H}/calls")).json() if c["patient_id"] == pid and c["call_type"] == "family_alert"]


async def help_her(voice, call, **body):
    r = await voice.post(f"{V}/{call}/help", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# --- can she come? -----------------------------------------------------------------------------------------------------

async def test_she_can_come_so_she_goes_to_her_own_clinic_and_nobody_is_rung(nurse, voice):
    pid, call, _ = await danger(nurse, voice, "Coming Mother")
    out = await help_her(voice, call, can_go=True)
    assert out["hospital"]["name"] == "Abakpa Primary Health Centre" and out["own"] and out["family"] == "" and not out["handed_over"]
    await voice.post(f"{V}/{call}/complete", json=SWEAR)
    assert await family_call(nurse, pid) == []
    a = await alert_of(nurse, call)
    assert a["can_go"] is True and a["take_over_at"] is None and a["go_to"]["here"] and a["call"]["summary"].startswith("Bad headache")


async def test_she_cannot_come_so_her_husband_is_rung_at_once_and_is_coming(nurse, voice):
    pid, call, _ = await danger(nurse, voice, "Stuck Mother")
    out = await help_her(voice, call, can_go=False)
    assert out["family"] == "Emeka Test (husband)" and not out["staff"]
    [ringing] = await family_call(nurse, pid)  # while she is still on the line
    ctx = (await voice.get(f"{V}/{ringing['id']}/context")).json()
    assert ctx["dial_to"].startswith("+23480355500") and ctx["go_to"]["name"] == "Abakpa Primary Health Centre"
    await voice.post(f"{V}/{ringing['id']}/complete", json={"summary": "He is leaving now.", "transcript": [], "outcome": "completed",
                                                            "family_coming": True})
    await voice.post(f"{V}/{call}/complete", json=SWEAR)
    a = await alert_of(nurse, call)
    assert (a["can_go"], a["family"], a["take_over_at"]) == (False, "coming", None)
    assert len(await family_call(nurse, pid)) == 1  # nobody is rung twice


@pytest.mark.parametrize("answer, family", [({"outcome": "no_answer"}, "not_reached"),
                                            ({"outcome": "completed", "family_coming": False}, "cannot"),
                                            ({"outcome": "completed"}, "not_reached")])
async def test_nobody_can_bring_her_so_the_nurses_take_charge_at_once(nurse, voice, owner_db, answer, family):
    pid, call, _ = await danger(nurse, voice, f"Alone {family.title()} Mother")
    await help_her(voice, call, can_go=False)
    [ringing] = await family_call(nurse, pid)
    await voice.post(f"{V}/{ringing['id']}/complete", json={"summary": "", "transcript": []} | answer)
    a = await alert_of(nurse, call)
    assert a["family"] == family and a["take_over_at"]
    assert any(n["recipient"] == "staff must take charge" for n in a["notifications"])
    first = (await nurse.get(f"{H}/alerts")).json()[0]
    assert first["take_over_at"] and first["severity"] == "red"  # such cases are at the top of the list
    # CareLine keeps trying them, unless they said themselves that they cannot come.
    await owner_db.execute("UPDATE follow_ups SET scheduled_at = now() WHERE patient_id = $1 AND status = 'scheduled'", uuid.UUID(pid))
    again = await family_call(nurse, pid)
    assert len(again) == (1 if family == "cannot" else 2)
    if family == "not_reached":
        await voice.post(f"{V}/{again[0]['id']}/complete", json={"summary": "", "transcript": [], "family_coming": True})
        a = await alert_of(nurse, call)
        assert (a["family"], a["take_over_at"]) == ("coming", None)
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


async def test_no_family_on_file_goes_straight_to_the_nurses(nurse, voice):
    _, call, _ = await danger(nurse, voice, "No Family Mother", emergency_contact=None)
    out = await help_her(voice, call, can_go=False)
    assert out["staff"] and out["family"] == ""
    assert (await alert_of(nurse, call))["take_over_at"]
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


async def test_the_line_broke_before_she_could_answer_so_her_family_is_rung(nurse, voice):
    pid, call, _ = await danger(nurse, voice, "Cut Off Mother")
    assert await family_call(nurse, pid) == []  # she is being asked
    await voice.post(f"{V}/{call}/complete", json=SWEAR | {"outcome": "failed"})
    assert len(await family_call(nurse, pid)) == 1


async def test_nobody_ever_says_how_the_call_ended(nurse, voice, owner_db):
    """The voice agent died: three minutes later her family is rung anyway."""
    pid, *_ = await danger(nurse, voice, "Silent Mother")
    minutes = await owner_db.fetchval("SELECT extract(epoch FROM scheduled_at - now()) / 60 FROM follow_ups "
                                      "WHERE patient_id = $1 AND call_type = 'family_alert'", uuid.UUID(pid))
    assert 2 < minutes <= 3


async def test_a_family_that_does_not_pick_up_rings_only_90_seconds(nurse, voice, owner_db):
    pid, call, _ = await danger(nurse, voice, "Ringing Mother")
    await help_her(voice, call, can_go=False)
    [ringing] = await family_call(nurse, pid)
    await owner_db.execute("UPDATE calls SET created_at = now() - interval '95 seconds' WHERE id = $1", uuid.UUID(ringing["id"]))
    await scheduler.close_unfinished(ring_minutes=5)
    assert (await alert_of(nurse, call))["take_over_at"]
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


# --- the nearest hospital -----------------------------------------------------------------------------------------------

async def test_she_is_in_another_town_so_the_hospital_there_gets_her_details(nurse, nsukka, other_nurse, voice, owner_db):
    pid, call, family = await danger(nurse, voice, "Travelling Mother")
    where = (await voice.post(f"{V}/{call}/location", json={"description": "I dey Suka, near the main market"})).json()
    assert where["hospital"]["name"] == "Nsukka Demo Hospital" and not where["own"] and where["handed_over"]
    await help_her(voice, call, can_go=False)
    rows = [a for a in (await nsukka.get(f"{H}/alerts")).json() if a["patient_name"] == "Travelling Mother"]
    assert len(rows) == 1 and (rows[0]["source"], rows[0]["from_facility"]) == ("referral", "Abakpa Primary Health Centre")
    got = (await nsukka.get(f"{H}/alerts/{rows[0]['id']}")).json()
    sent = got["handover"]
    assert sent["contact"]["phone"] == family and "Suka" in sent["location"] and sent["weeks"] and got["can_go"] is False
    assert {s["sign"] for s in sent["said"]} and got["patient"] is None and got["family"] == "calling"
    # Nothing else of her file, and nobody else sees it.
    assert (await nsukka.get(f"{H}/patients/{pid}")).status_code == 404
    assert not [a for a in (await other_nurse.get(f"{H}/alerts")).json() if a["patient_name"] == "Travelling Mother"]

    [ringing] = await family_call(nurse, pid)
    ctx = (await voice.get(f"{V}/{ringing['id']}/context")).json()
    assert ctx["go_to"]["name"] == "Nsukka Demo Hospital" and "Suka" in ctx["she_is_at"]
    await voice.post(f"{V}/{ringing['id']}/complete", json={"summary": "", "transcript": [], "outcome": "no_answer"})
    await voice.post(f"{V}/{call}/complete", json=SWEAR)
    got = (await nsukka.get(f"{H}/alerts/{rows[0]['id']}")).json()  # it follows what happens
    assert got["family"] == "not_reached" and got["take_over_at"] and got["handover"]["summary"].startswith("Bad headache")

    # Her own clinic knows where she was sent, and that they have her there. Nobody is rung again.
    hers = await alert_of(nurse, call)
    assert hers["go_to"]["name"] == "Nsukka Demo Hospital" and not hers["go_to"]["here"] and hers["take_over_at"]
    assert (await nsukka.post(f"{H}/alerts/{rows[0]['id']}/acknowledge")).status_code == 200
    hers = await alert_of(nurse, call)
    assert (hers["family"], hers["take_over_at"], hers["status"]) == ("hospital", None, "open")
    await owner_db.execute("UPDATE follow_ups SET scheduled_at = now() WHERE patient_id = $1 AND status = 'scheduled'", uuid.UUID(pid))
    assert len(await family_call(nurse, pid)) == 1


async def test_a_closed_case_stops_the_calls(nurse, voice, owner_db):
    pid, call, _ = await danger(nurse, voice, "Closed Mother")
    await help_her(voice, call, can_go=False)
    [ringing] = await family_call(nurse, pid)
    await voice.post(f"{V}/{ringing['id']}/complete", json={"summary": "", "transcript": [], "outcome": "no_answer"})
    await voice.post(f"{V}/{call}/complete", json=SWEAR)
    a = await alert_of(nurse, call)
    r = await nurse.post(f"{H}/alerts/{a['id']}/resolve", {"action": "home_visit", "note": "She is here now."})
    assert r.status_code == 200, r.text
    assert await owner_db.fetchval("SELECT count(*) FROM follow_ups WHERE alert_id = $1 AND status = 'scheduled'", uuid.UUID(a["id"])) == 0


async def test_she_corrects_where_she_is(nurse, nsukka, voice):
    _, call, _ = await danger(nurse, voice, "Corrected Mother")
    await voice.post(f"{V}/{call}/location", json={"description": "Nsukka"})
    out = (await voice.post(f"{V}/{call}/location", json={"description": "Ibadan, near Bodija market"})).json()
    assert out["hospital"]["name"] == "Bodija Health Centre"
    old = next(a for a in (await nsukka.get(f"{H}/alerts", params={"status": "all"})).json() if a["patient_name"] == "Corrected Mother")
    assert old["status"] == "resolved"
    out = (await voice.post(f"{V}/{call}/location", json={"description": "at home", "matched_registered_address": True})).json()
    assert out["own"] and out["hospital"]["name"] == "Abakpa Primary Health Centre"
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


async def test_far_from_every_careline_hospital(nurse, voice):
    """Nobody is sent across the country: the nearest one around her, whichever it is, and her clinic still knows."""
    _, call, _ = await danger(nurse, voice, "Far Mother")
    out = (await voice.post(f"{V}/{call}/location", json={"description": "Maiduguri"})).json()
    assert out["hospital"] is None and not out["handed_over"]
    assert (await alert_of(nurse, call))["severity"] == "red"
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


async def test_an_unknown_caller_gets_the_nearest_hospital_too(voice, owner_db):
    call = (await voice.post(f"{V}/inbound", json={"caller_phone": "+2348031112223"})).json()["call_id"]
    await voice.post(f"{V}/{call}/symptoms", json={"symptoms": [{"code": "convulsions", "present": True, "confidence": 0.9}]})
    out = await help_her(voice, call, can_go=False)
    assert out["hospital"] is None and out["staff"]  # nobody knows yet where they are, and there is no family to ring
    out = (await voice.post(f"{V}/{call}/location", json={"description": "Ikeja, Lagos, by the bus stop"})).json()
    assert out["hospital"]["name"] == "Ikeja Demo Hospital" and out["handed_over"]
    name = await owner_db.fetchval("SELECT h.name FROM alerts a JOIN hospitals h ON h.id = a.hospital_id JOIN alerts p ON p.id = a.parent_id "
                                   "WHERE p.call_id = $1", uuid.UUID(call))
    assert name == "Ikeja Demo Hospital"


def _hospital(name, address, spot):
    return Hospital(id=uuid.uuid4(), name=name, address=address, state="", latitude=spot[0], longitude=spot[1])


@pytest.mark.parametrize("words, near", [
    ("I dey Nsukka, for my mama house", "nsukka"), ("somewhere in Suka", "nsukka"), ("Abakpa junction, Enugu", "abakpa"),
    ("Port Harcourt", "port harcourt"), ("we dey Pota Kot", None), ("Lagos, for Lekki side", "lekki"), ("for my sister place", None),
    ("near the big church", None), ("Wuse 2 in Abuja", "wuse"), ("Ado-Ekiti", "ado ekiti")])
def test_the_place_in_her_words(words, near):
    spot = places.spot_of(words, [_hospital("Bodija Health Centre", "Bodija, Ibadan", (7.421, 3.906))])
    assert spot == (places.TOWNS[near] if near else None)


async def test_her_phone_knows_where_she_is(nurse, client, voice, owner_db):
    pid, call, _ = await danger(nurse, voice, "Map Mother")
    at_nsukka = json.dumps({"lat": 6.86, "lng": 7.40, "accuracy": 40})
    async with places_at(at_nsukka) as nearest:
        assert nearest.hospital.name == "Nsukka Demo Hospital" and nearest.km < 2
    async with places_at(json.dumps({"lat": 6.86, "lng": 7.40, "accuracy": 90000})) as nearest:
        assert nearest.hospital is None  # that is no position
    await voice.post(f"{V}/{call}/complete", json=SWEAR)
    raw = await owner_db.fetchval("SELECT gps FROM calls WHERE id = $1", uuid.UUID(call))
    assert raw is None  # she did not share it


class places_at:
    def __init__(self, gps):
        self.gps = gps

    async def __aenter__(self):
        from app.db import TenantContext, transaction
        async with transaction(TenantContext(scope="system")) as db:
            return await places.nearest(db, None, gps=self.gps)

    async def __aexit__(self, *_):
        pass


# --- signing in, and the family's own screen ----------------------------------------------------------------------------

async def give_code(nurse, pid, who="patient"):
    r = await nurse.post(f"{H}/patients/{pid}/sign-in-code", {"who": who})
    assert r.status_code == 200, r.text
    return r.json()


async def test_the_clinic_gives_her_a_code_and_it_keeps_working(nurse, client, owner_db):
    phone = "+2348035570001"
    pid = (await nurse.post(f"{H}/patients", new_patient_body(full_name="Card Mother", phone=phone))).json()["id"]
    c = client()
    asked = (await c.post("/api/v1/mother/otp/request", {"phone": phone}, csrf=False)).json()
    unknown = (await c.post("/api/v1/mother/otp/request", {"phone": "+2348035570002"}, csrf=False)).json()
    assert asked == unknown and "dev_code" not in asked and "clinic" in asked["message"]  # a real number never shows a code
    first = (await give_code(nurse, pid))["code"]
    code = (await give_code(nurse, pid))["code"]
    verify = "/api/v1/mother/otp/verify"
    if first != code:
        assert (await client().post(verify, {"phone": phone, "code": first}, csrf=False)).status_code == 400
    for _ in range(2):  # also tomorrow, after she has signed out
        c = client()
        assert (await c.post(verify, {"phone": phone, "code": code}, csrf=False)).status_code == 200
        assert (await c.get("/api/v1/mother/me")).json()["records"][0]["first_name"] == "Card"
    assert code not in (await owner_db.fetchval("SELECT code_hash FROM mother_otps WHERE given_by = 'clinic' ORDER BY created_at DESC LIMIT 1"))


async def test_nobody_can_guess_the_code(nurse, client):
    phone = "+2348035570003"
    pid = (await nurse.post(f"{H}/patients", new_patient_body(full_name="Guess Mother", phone=phone))).json()["id"]
    code = (await give_code(nurse, pid))["code"]
    wrong = "111111" if code != "111111" else "222222"
    answers = [(await client().post("/api/v1/mother/otp/verify", {"phone": phone, "code": wrong}, csrf=False)).status_code
               for _ in range(8)]
    assert answers == [400] * 6 + [429] * 2


async def test_only_her_own_clinic_gives_her_a_code(nurse, other_nurse, owner_db):
    pid = (await nurse.post(f"{H}/patients", new_patient_body(full_name="Private Mother", phone="+2348035570004"))).json()["id"]
    assert (await other_nurse.post(f"{H}/patients/{pid}/sign-in-code", {"who": "patient"})).status_code == 404
    assert (await nurse.get(f"{H}/patients/{pid}")).json()["patient"]["phone_checked_at"] is None
    assert (await nurse.post(f"{H}/patients/{pid}/phone-checked")).status_code == 200
    assert (await nurse.get(f"{H}/patients/{pid}")).json()["patient"]["phone_checked_at"]
    await nurse.patch(f"{H}/patients/{pid}", {"phone": "+2348035570005"})  # another number is not checked yet
    assert (await nurse.get(f"{H}/patients/{pid}")).json()["patient"]["phone_checked_at"] is None


async def test_the_call_rings_on_her_husbands_own_screen(nurse, client, voice):
    pid, call, family = await danger(nurse, voice, "Screen Mother")
    code = (await give_code(nurse, pid, "contact"))["code"]
    he, stranger = client(), client()
    assert (await he.post("/api/v1/family/otp/verify", {"phone": family, "code": code}, csrf=False)).status_code == 200
    me = (await he.get("/api/v1/family/me")).json()
    assert me["name"] == "Emeka Test" and me["for"] == [
        {"first_name": "Screen", "relationship": "husband", "clinic": "Abakpa Primary Health Centre"}]
    assert (await he.get("/api/v1/family/call")).json() == {"ringing": False, "about": None, "last": None}
    await help_her(voice, call, can_go=False)
    await family_call(nurse, pid)
    assert (await he.get("/api/v1/family/call")).json() == {"ringing": True, "about": "Screen"}
    # Her own page does not ring, and his number does not open her page.
    assert (await stranger.post("/api/v1/mother/otp/verify", {"phone": family, "code": code}, csrf=False)).status_code == 400
    assert (await he.get("/api/v1/mother/me")).status_code == 401
    assert (await he.post("/api/v1/family/call/decline")).status_code == 200  # he cannot talk: the nurses know at once
    assert (await alert_of(nurse, call))["take_over_at"]
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


async def test_she_sees_what_is_being_done(nurse, client, voice):
    phone = "+2348035570009"
    pid = (await nurse.post(f"{H}/patients", new_patient_body(
        full_name="Watching Mother", phone=phone,
        emergency_contact={"name": "Emeka Test", "relationship": "husband", "phone": "+2348035570010", "language": "en"}))).json()["id"]
    m = client()
    await m.post("/api/v1/mother/otp/verify", {"phone": phone, "code": (await give_code(nurse, pid))["code"]}, csrf=False)
    assert (await m.get("/api/v1/mother/help")).json() == {"active": False}
    call = await _ringing_call(nurse, pid)
    assert (await m.post("/api/v1/mother/call/where", {"lat": 6.86, "lng": 7.40, "accuracy": 30})).status_code == 200
    await voice.post(f"{V}/{call}/symptoms", json={"symptoms": PRE_ECLAMPSIA})
    assert (await help_her(voice, call, can_go=False))["hospital"]["name"] == "Nsukka Demo Hospital"  # where her phone is
    out = (await m.get("/api/v1/mother/help")).json()
    assert out["active"] and out["family"] == "calling" and out["family_name"] == "Emeka" and out["hospital"]["name"] == "Nsukka Demo Hospital"
    await voice.post(f"{V}/{call}/complete", json=SWEAR)


async def test_i_need_help_now(nurse, client, voice, monkeypatch, owner_db):
    from app.services import webcall
    passes = []
    monkeypatch.setattr(webcall, "join_pass", lambda place, key, metadata: passes.append(metadata) or {"url": "wss://x", "token": "t"})
    phone = "+2348035570011"
    pid = (await nurse.post(f"{H}/patients", new_patient_body(full_name="Urgent Mother", phone=phone))).json()["id"]
    m = client()
    await m.post("/api/v1/mother/otp/verify", {"phone": phone, "code": (await give_code(nurse, pid))["code"]}, csrf=False)
    assert (await m.post("/api/v1/mother/call/help")).json()["token"] == "t"
    [meta] = passes
    assert set(meta) == {"call_id", "call_type", "web"} and meta["call_type"] == "emergency"  # no name and no number leave us
    ctx = (await voice.get(f"{V}/{meta['call_id']}/context")).json()
    assert ctx["call_type"] == "emergency" and ctx["patient"]["name"] == "Urgent Mother" and ctx["dial_to"] is None
    await voice.post(f"{V}/{meta['call_id']}/status", json={"status": "in_progress"})
    await voice.post(f"{V}/{meta['call_id']}/complete", json=SWEAR)


# --- a nurse asks before she decides -----------------------------------------------------------------------------------

def sign(code, **more):
    return {"code": code, "present": True, "confidence": 0.9} | more


async def on_the_line(nurse, voice, name):
    r = await nurse.post(f"{H}/patients", new_patient_body(full_name=name, phone=f"+23480355600{next(numbers)}", emergency_contact={
        "name": "Emeka Test", "relationship": "husband", "phone": f"+23480355500{next(numbers)}", "language": "en"}))
    call = await _ringing_call(nurse, r.json()["id"])

    async def says(*symptoms, asking=True):
        r = await voice.post(f"{V}/{call}/symptoms", json={"symptoms": symptoms, "asking": asking})
        assert r.status_code == 200, r.text
        return r.json()
    return r.json()["id"], call, says


async def alerts_for(nurse, call):
    return [a for a in (await nurse.get(f"{H}/alerts")).json() if a["call_id"] == call]


async def test_nobody_is_alerted_or_rung_until_she_was_asked_how_bad_it_is(nurse, voice):
    _, call, says = await on_the_line(nurse, voice, "Asked Mother")
    out = await says(sign("severe_headache"), sign("blurred_vision", since="yesterday"))
    assert len(out["ask_first"]) == 4 and "how strong the headache is" in out["ask_first"][0]
    assert out["alerts_sent"] == [] and "help" not in out and await alerts_for(nurse, call) == []
    out = await says(sign("severe_headache", strong=True, still_there=True, since="this morning"), sign("blurred_vision", still_there=True))
    assert out["ask_first"] and "headache" not in " ".join(out["ask_first"])  # never the same again
    out = await says({"code": "swelling_face_hands", "present": False, "confidence": 0.9},
                     {"code": "severe_abdominal_pain", "present": False, "confidence": 0.9})
    assert out["level"] == "red" and out["ask_first"] == [] and "blood pressure" in out["why"] and out["help"]["hospital"]
    a = await alert_of(nurse, call)
    assert {s["code"]: (s["strong"], s["still_there"], s["since"]) for s in a["said"]} == {
        "severe_headache": (True, True, "this morning"), "blurred_vision": (None, True, "yesterday")}
    assert [d["text"] for d in a["done"]][:2] == ["CareLine asked her more before anything was decided", "This alert came up on your screens"]


@pytest.mark.parametrize("head,eyes", [({"strong": False}, {}), ({"still_there": False}, {"still_there": False})])
async def test_a_small_or_passed_complaint_is_for_the_nurse_today_and_no_emergency(nurse, voice, head, eyes):
    pid, call, says = await on_the_line(nurse, voice, "Small Mother")
    await says(sign("severe_headache"), sign("blurred_vision"))
    out = await says(sign("severe_headache", **head), sign("blurred_vision", **eyes))
    assert out["level"] == "amber" and out["ask_first"] == [] and "today" in out["advice"]
    [a] = await alerts_for(nurse, call)
    assert a["severity"] == "amber" and "check her today" in a["explanation"][0]
    await voice.post(f"{V}/{call}/complete", json=SWEAR)
    assert await family_call(nurse, pid) == []


@pytest.mark.parametrize("code", ["vaginal_bleeding", "convulsions", "fainting", "difficulty_breathing", "no_fetal_movement", "water_broke",
                                  "baby_not_feeding"])
async def test_what_cannot_wait_is_never_held_up_by_questions(nurse, voice, code):
    _, call, says = await on_the_line(nurse, voice, "Urgent Mother")
    out = await says(sign(code), sign("severe_headache"), sign("blurred_vision"))
    assert out["level"] == "red" and out["ask_first"] == [] and "dashboard" in out["alerts_sent"]


async def test_she_hangs_up_while_she_is_being_asked(nurse, voice):
    pid, call, says = await on_the_line(nurse, voice, "Cut Off Mother")
    assert (await says(sign("severe_headache"), sign("blurred_vision")))["ask_first"]
    await voice.post(f"{V}/{call}/complete", json=SWEAR)
    [a] = await alerts_for(nurse, call)
    assert a["severity"] == "red"  # what is not known counts as the worse answer
    assert len(await family_call(nurse, pid)) == 1  # nobody knows if she can come


async def test_the_voice_agent_breaks_down_while_she_is_being_asked(nurse, voice, monkeypatch):
    from datetime import timedelta

    from app.services import clinical
    monkeypatch.setattr(clinical, "DECIDE_WITHIN", timedelta(seconds=0))
    _, call, says = await on_the_line(nurse, voice, "Silent Mother")
    assert (await says(sign("severe_headache"), sign("blurred_vision")))["ask_first"]
    assert await alerts_for(nurse, call) == []
    await scheduler.decide_overdue()
    assert (await alerts_for(nurse, call))[0]["severity"] == "red"
    assert (await says(sign("fever")))["level"] == "red"  # and it is not asked again


# --- she hears the truth about her husband while she is on the line -----------------------------------------------------

async def test_she_hears_when_he_picks_up_and_what_he_says(nurse, voice):
    pid, call, _ = await danger(nurse, voice, "Waiting Mother")
    out = await help_her(voice, call, can_go=False)
    assert out["family_state"] == "calling" and out["family_name"] == "Emeka Test (husband)"
    [his] = await family_call(nurse, pid)
    assert (await help_her(voice, call))["family_state"] == "calling"  # rung is not answered
    await voice.post(f"{V}/{his['id']}/status", json={"status": "in_progress"})
    assert (await help_her(voice, call))["family_state"] == "talking"
    assert (await voice.post(f"{V}/{his['id']}/family", json={"coming": True})).status_code == 200  # he is still on the line
    assert (await help_her(voice, call))["family_state"] == "coming"
    told = [{"role": "assistant", "text": "Amaka is not well. Can you bring her now?"}, {"role": "user", "text": "Yes, I am going now."}]
    await voice.post(f"{V}/{his['id']}/complete", json={"summary": "He is leaving now.", "transcript": told, "outcome": "completed",
                                                         "family_coming": True})
    a = await alert_of(nurse, call)
    assert a["family"] == "coming" and a["family_calls"][0]["transcript"] == told and a["family_calls"][0]["summary"] == "He is leaving now."
    done = [d["text"] for d in a["done"]]
    assert done[-4:] == ["She said that she cannot come by herself", "CareLine rang Emeka Test", "Emeka Test picked up",
                         "Emeka Test said yes: they bring her to Abakpa Primary Health Centre"]
    assert (await voice.post(f"{V}/{call}/family", json={"coming": True})).status_code == 409  # that is her own call


async def test_he_said_yes_and_then_the_call_broke_off(nurse, voice):
    """His yes stays. He is not rung again while he is on his way."""
    pid, call, _ = await danger(nurse, voice, "Broken Line Mother")
    await help_her(voice, call, can_go=False)
    [his] = await family_call(nurse, pid)
    await voice.post(f"{V}/{his['id']}/status", json={"status": "in_progress"})
    await voice.post(f"{V}/{his['id']}/family", json={"coming": True})
    await voice.post(f"{V}/{his['id']}/complete", json={"summary": "The call broke off.", "outcome": "failed"})
    a = await alert_of(nurse, call)
    assert a["family"] == "coming" and a["take_over_at"] is None


async def test_his_call_raises_no_second_alert_for_the_same_emergency(nurse, voice):
    pid, call, _ = await danger(nurse, voice, "One Alert Mother")
    await help_her(voice, call, can_go=False)
    [his] = await family_call(nurse, pid)
    await voice.post(f"{V}/{his['id']}/status", json={"status": "in_progress"})
    r = await voice.post(f"{V}/{his['id']}/symptoms", json={"symptoms": [{"code": "convulsions", "present": True, "confidence": 0.9}]})
    assert r.status_code == 200
    assert len(await alerts_for(nurse, call)) == 1 and not await alerts_for(nurse, his["id"])


async def test_he_missed_the_call_and_his_page_tells_him(nurse, voice, client):
    pid, call, family = await danger(nurse, voice, "Missed Mother")
    he = client()
    await he.post("/api/v1/family/otp/verify", {"phone": family, "code": (await give_code(nurse, pid, "contact"))["code"]}, csrf=False)
    await help_her(voice, call, can_go=False)
    await family_call(nurse, pid)
    await he.post("/api/v1/family/call/decline")
    last = (await he.get("/api/v1/family/call")).json()["last"]
    assert last["about"] == "Missed" and not last["picked_up"] and last["rings_again"] and last["go_to"]["name"] == "Abakpa Primary Health Centre"
    assert (await help_her(voice, call))["staff"]
    a = await alert_of(nurse, call)
    assert "Your staff were told to take charge now" in [d["text"] for d in a["done"]]
    await nurse.post(f"{H}/alerts/{a['id']}/resolve", {"action": "home_visit", "note": "We went to her."})
    assert (await he.get("/api/v1/family/call")).json()["last"] is None


async def test_she_calls_twice_and_her_husband_is_rung_once(nurse, voice, owner_db):
    """In a rehearsal his phone rang again for her first call, after he had said yes on the second."""
    pid, first, _ = await danger(nurse, voice, "Twice Mother")
    await help_her(voice, first, can_go=False)
    [old] = await family_call(nurse, pid)
    await voice.post(f"{V}/{first}/complete", json=SWEAR)
    second = await _ringing_call(nurse, pid)
    await voice.post(f"{V}/{second}/symptoms", json={"symptoms": PRE_ECLAMPSIA})
    await help_her(voice, second, can_go=False)
    calls = await family_call(nurse, pid)
    [new] = [c for c in calls if c["status"] == "ringing"]
    assert len(calls) == 2 and new["id"] != old["id"]
    await voice.post(f"{V}/{new['id']}/complete", json={"summary": "On his way.", "transcript": [], "outcome": "completed", "family_coming": True})
    for call in (first, second):
        a = await alert_of(nurse, call)
        assert (a["family"], a["take_over_at"]) == ("coming", None)
    await owner_db.execute("UPDATE follow_ups SET scheduled_at = now() WHERE patient_id = $1 AND status = 'scheduled'", uuid.UUID(pid))
    assert len(await family_call(nurse, pid)) == 2  # and not one ring more
