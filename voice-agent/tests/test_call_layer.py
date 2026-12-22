import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from careline_voice import triage_stub
from careline_voice.backend import HttpBackend, LocalBackend
from careline_voice.controller import CallController
from careline_voice.location import match_location
from careline_voice.prompts import (
    checkin_instructions,
    emergency_instructions,
    family_alert_instructions,
    weeks_pregnant,
)
from careline_voice.schema import CallReport, CallType, SymptomReport, TriageLevel, TriageResult

DATA = Path(__file__).resolve().parents[1] / "data" / "demo_patients.json"


def S(code, present=True, conf=0.9, words=""):
    return SymptomReport(code=code, present=present, confidence=conf, patient_words=words)


@pytest.fixture
def backend(tmp_path):
    return LocalBackend(DATA, tmp_path)


class FailingBackend(LocalBackend):
    async def submit_symptoms(self, *a, **k):
        raise httpx.ConnectError("backend down")

    async def complete_call(self, report):
        raise httpx.ConnectError("backend down")


# --- placeholder rule engine --------------------------------------------------

def test_preeclampsia_pattern_is_red():
    r = triage_stub.score([S("severe_headache"), S("blurred_vision"), S("swelling_face_hands")])
    assert r.level == TriageLevel.RED
    assert "pre_eclampsia_headache_vision" in r.matched_rules


def test_single_warning_sign_is_amber_and_denials_are_ignored():
    assert triage_stub.score([S("severe_headache")]).level == TriageLevel.AMBER
    assert triage_stub.score([S("vaginal_bleeding", present=False)]).level == TriageLevel.GREEN
    assert triage_stub.score([]).level == TriageLevel.GREEN


def test_unsure_danger_sign_is_never_green():
    r = triage_stub.score([S("vaginal_bleeding", conf=0.4)])
    assert r.level == TriageLevel.AMBER
    assert r.clarify == ["vaginal_bleeding"]


# --- location ---------------------------------------------------------------

@pytest.mark.parametrize("said,ok", [
    ("I dey near the Mobil filling station for Abakpa", True),
    ("opposite mobil filing station abakpa", True),          # spelling slip
    ("Ugwuaji street, Abakpa", True),                        # address instead of landmark
    ("Ogbete main market", False),
    ("", False),
])
def test_location_matching(said, ok):
    matched, score = match_location(
        said, "12 Ugwuaji Street, Abakpa, Enugu", "opposite the Mobil filling station, Abakpa")
    assert matched is ok, score


# --- controller (what the tools do) -----------------------------------------

async def test_red_checkin_tells_patient_to_go_now_and_names_who_is_alerted(backend):
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_amaka"))
    out = await c.record_symptoms([S("severe_headache"), S("blurred_vision", conf=0.4), S("swelling_face_hands")])
    assert out["level"] == "red"
    assert "Abakpa Primary Health Centre" in out["say_to_patient"]
    assert "Chinedu Okafor" in out["say_to_patient"]
    assert "follow-up" not in out["say_to_patient"]          # red is never delayed
    assert backend.alerts and backend.alerts[0]["patient_id"] == "p_amaka"


async def test_red_cannot_be_undone_later_in_the_same_call(backend):
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_amaka"))
    await c.record_symptoms([S("vaginal_bleeding")])
    out = await c.record_symptoms([S("vaginal_bleeding", present=False)])
    assert out["level"] == "red"


async def test_symptoms_accumulate_across_turns(backend):
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_amaka"))
    assert (await c.record_symptoms([S("severe_headache")]))["level"] == "amber"
    assert (await c.record_symptoms([S("blurred_vision")]))["level"] == "red"


async def test_amber_with_unclear_answer_asks_follow_up(backend):
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_funke"))
    out = await c.record_symptoms([S("reduced_fetal_movement", conf=0.4)])
    assert out["level"] == "amber"
    assert out["clarify"] == ["reduced_fetal_movement"]
    assert "follow-up" in out["say_to_patient"]


async def test_green_reminds_next_visit(backend):
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_funke"))
    out = await c.record_symptoms([S("severe_headache", present=False)])
    assert out["level"] == "green"
    assert "January" in out["say_to_patient"]


async def test_emergency_line_unknown_caller(backend):
    c = CallController(backend, CallType.EMERGENCY, None, caller_phone="+2348099999999")
    out = await c.record_symptoms([S("other", words="my wife fell down")])
    # A call to the emergency line is never green, and no family is claimed for a stranger.
    assert out["level"] == "amber"
    assert "nearest hospital" in out["say_to_patient"]
    red = await c.record_symptoms([S("convulsions")])
    assert red["level"] == "red"
    assert "family" not in " ".join(red["alerts_sent"])
    assert "location" in red["say_to_patient"]


async def test_emergency_caller_found_by_phone_in_any_format(backend):
    for phone in ["+2348000000005", "08000000005", "234 800 000 0005"]:
        p = await backend.find_patient_by_phone(phone)
        assert p and p.id == "p_hauwa", phone


async def test_backend_down_fails_safe(tmp_path):
    b = FailingBackend(DATA, tmp_path)
    emergency = CallController(b, CallType.EMERGENCY, None, caller_phone="+2348099999999")
    out = await emergency.record_symptoms([S("other", words="pain")])
    assert "112" in out["say_to_patient"]
    checkin = CallController(b, CallType.CHECKIN, await b.get_patient("p_funke"))
    out = await checkin.record_symptoms([S("fever")])
    assert "nurse will call her back" in out["say_to_patient"]
    assert "fine" in out["say_to_patient"]                  # "Do not tell her she is fine"
    await checkin.finish()                                  # must not raise


async def test_report_written_once(backend, tmp_path):
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_funke"), call_id="call_t1")
    await c.record_symptoms([S("fever", present=False)])
    c.save_call_summary("All well.")
    await c.finish([{"role": "user", "text": "hi"}])
    await c.finish()
    report = CallReport.model_validate_json((tmp_path / "call_t1.json").read_text())
    assert report.summary == "All well." and report.transcript
    assert sum(1 for l in (tmp_path / "events.jsonl").read_text().splitlines() if '"complete"' in l) == 1


async def test_location_mismatch_asks_again(backend):
    c = CallController(backend, CallType.EMERGENCY, await backend.get_patient("p_amaka"))
    out = await c.record_location("I dey Ogbete market")
    assert out["matched_registered_address"] is False
    assert "record_location again" in out["next"]


# --- prompts ----------------------------------------------------------------

def test_prompts_carry_facts_and_safety(backend):
    p = backend.patients["p_amaka"]
    text = checkin_instructions(p, today=date(2026, 12, 21))
    assert weeks_pregnant(p.last_period, date(2026, 12, 21)) == 29
    assert "about 29 weeks pregnant" in text
    assert "Never diagnose" in text and "Pidgin" in text
    assert "reduced_fetal_movement" in text

    post = checkin_instructions(backend.patients["p_hauwa"], today=date(2026, 12, 21))
    assert "gave birth 6 days ago" in post and "heavy_bleeding_after_birth" in post

    fam = family_alert_instructions(p.emergency_contact, p, "pre_eclampsia_headache_vision")
    assert "Chinedu" in fam and "Do NOT name a disease" in fam

    assert "NOT registered" in emergency_instructions(None)


# --- HTTP backend contract ----------------------------------------------------

async def test_http_backend_contract():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen[(req.method, req.url.path)] = json.loads(req.content or b"null")
        assert req.headers["authorization"] == "Bearer k"
        if req.url.path == "/api/voice/patients/lookup":
            return httpx.Response(404)
        if req.url.path.endswith("/symptoms"):
            return httpx.Response(200, json={"level": "red", "matched_rules": ["x"], "alerts_sent": ["dashboard"]})
        return httpx.Response(204)

    b = HttpBackend("http://api.test/", "k", transport=httpx.MockTransport(handler))
    assert await b.find_patient_by_phone("+2348000000001") is None
    r = await b.submit_symptoms("call_1", CallType.EMERGENCY, None, "+234", [S("convulsions")])
    assert isinstance(r, TriageResult) and r.level == TriageLevel.RED
    await b.complete_call(CallReport(call_id="call_1", call_type=CallType.EMERGENCY))
    body = seen[("POST", "/api/voice/calls/call_1/symptoms")]
    assert body["call_type"] == "emergency" and body["symptoms"][0]["code"] == "convulsions"
    assert seen[("POST", "/api/voice/patients/lookup")] == {"phone": "+2348000000001"}
    await b.aclose()


# --- the tools as Gemini sees them --------------------------------------------

def test_tools_schema_accepted_by_gemini(backend):
    from livekit.agents import llm
    from livekit.plugins.google.utils import create_tools_config

    from careline_voice.agent import CareLineAgent

    c = CallController(backend, CallType.CHECKIN, backend.patients["p_amaka"])
    for phone_call in (True, False):
        agent = CareLineAgent(c, "test", phone_call=phone_call)
        tools, _ = create_tools_config(llm.ToolContext(agent.tools))
        names = {f.name for t in tools for f in t.function_declarations}
        assert {"record_symptoms", "record_location", "save_call_summary", "end_call"} <= names


# --- backend call contract (metadata carries only the call id) --------------------------------


async def test_local_call_context_dials_the_right_person(backend):
    checkin = await backend.get_call_context("c1", {"call_type": "checkin", "patient_id": "p_amaka"})
    family = await backend.get_call_context("c2", {"call_type": "family_alert", "patient_id": "p_amaka"})
    assert checkin.dial_to == checkin.patient.phone
    assert family.dial_to == family.patient.emergency_contact.phone != checkin.dial_to
    with pytest.raises(LookupError):
        await backend.get_call_context("c3", {"call_type": "checkin", "patient_id": "nobody"})


async def test_http_backend_reads_call_context_and_sends_service_token():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["auth"] = req.headers.get("authorization")
        assert req.url.path == "/api/voice/calls/abc/context"
        return httpx.Response(200, json={
            "call_id": "abc", "call_type": "family_alert", "direction": "outbound", "dial_to": "+2348000000002",
            "reason": "pre-eclampsia signs", "patient": json.loads(DATA.read_text())[0]})

    b = HttpBackend("http://backend", "tok", transport=httpx.MockTransport(handler))
    ctx = await b.get_call_context("abc", {})
    assert seen["auth"] == "Bearer tok"
    assert ctx.call_type == CallType.FAMILY_ALERT and ctx.dial_to == "+2348000000002"


async def test_emergency_line_fails_safe_when_backend_unreachable():
    b = HttpBackend("http://127.0.0.1:9", "x")  # nothing listens here
    c = CallController(b, CallType.EMERGENCY, None, caller_phone="+2348099990000", call_id="offline_1")
    out = await c.record_symptoms([S("convulsions")])
    assert "112" in out["say_to_patient"] and "fine" in out["say_to_patient"]
    await c.finish([], "completed")  # must not raise
