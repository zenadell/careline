import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from careline_voice import triage_stub
from careline_voice.backend import HttpBackend, LocalBackend
from careline_voice.controller import MAX_REMINDERS, CallController
from careline_voice.location import match_location
from careline_voice.prompts import (
    checkin_instructions,
    checkin_questions,
    emergency_instructions,
    family_alert_instructions,
    weeks_pregnant,
)
from careline_voice.schema import CallReport, CallType, SymptomReport, TriageLevel, TriageResult

DATA = Path(__file__).resolve().parents[1] / "data" / "demo_patients.json"


def S(code, present=True, conf=0.9, words="", **more):
    return SymptomReport(code=code, present=present, confidence=conf, patient_words=words, **more)


BAD = {"strong": True, "still_there": True}  # she was asked how bad it is


def answered(patient, *yes):
    """Every check-in question answered with a clear no, plus the given symptoms."""
    given = {s.code for s in yes}
    return [S(q.codes[0], present=False) for q in checkin_questions(patient) if not given & set(q.codes)] + list(yes)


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

async def test_red_checkin_tells_patient_to_go_now_and_who_knows_about_it(backend):
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_amaka"))
    out = await c.record_symptoms([S("severe_headache", **BAD), S("blurred_vision", conf=0.4), S("swelling_face_hands", **BAD)])
    assert out["level"] == "red"
    assert "Abakpa Primary Health Centre" in out["say_to_patient"]
    assert "ringing the nurses of Abakpa Primary Health Centre right now. Nobody has picked up yet" in out["say_to_patient"]
    assert "follow-up" not in out["say_to_patient"]          # red is never delayed
    assert backend.alerts and backend.alerts[0]["patient_id"] == "p_amaka"


async def test_red_cannot_be_undone_later_in_the_same_call(backend):
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_amaka"))
    await c.record_symptoms([S("vaginal_bleeding")])
    out = await c.record_symptoms([S("vaginal_bleeding", present=False)])
    assert out["level"] == "red"


async def test_symptoms_accumulate_across_turns(backend):
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_amaka"))
    assert (await c.record_symptoms([S("severe_headache", **BAD)]))["level"] == "amber"
    assert (await c.record_symptoms([S("blurred_vision")]))["level"] == "undecided"
    assert (await c.record_symptoms([S("blurred_vision", still_there=True), S("swelling_face_hands", False)]))["level"] == "red"


async def test_amber_with_unclear_answer_asks_follow_up(backend):
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_amaka"))
    c._reminders = MAX_REMINDERS  # already sent back for it: now decide with what there is
    out = await c.record_symptoms(answered(c.patient, S("reduced_fetal_movement", conf=0.4)))
    assert out["level"] == "amber"
    assert out["clarify"] == ["reduced_fetal_movement"]
    assert "follow-up" in out["say_to_patient"]


async def test_green_reminds_next_visit(backend):
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_funke"))
    out = await c.record_symptoms(answered(c.patient))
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
    assert "nearest hospital" in out["say_to_patient"] and "do not say that anybody was told" in out["say_to_patient"]
    checkin = CallController(b, CallType.CHECKIN, await b.get_patient("p_funke"))
    out = await checkin.record_symptoms([S("fever")])
    assert "nurse will call her back" in out["say_to_patient"]
    assert "fine" in out["say_to_patient"]                  # "Do not tell her she is fine"
    await checkin.finish()                                  # must not raise


class LostLine(LocalBackend):
    """The first requests do not get through."""

    def __init__(self, *a, lost: int) -> None:
        super().__init__(*a)
        self.lost, self.got = lost, []

    async def _through(self, what):
        if self.lost:
            self.lost -= 1
            raise httpx.ConnectError("the line is down")
        self.got.append(what)

    async def submit_symptoms(self, call_id, call_type, patient_id, caller_phone, symptoms, asking=False):
        await self._through([s.code for s in symptoms if s.present])
        return await super().submit_symptoms(call_id, call_type, patient_id, caller_phone, symptoms, asking)

    async def submit_location(self, call_id, patient_id, caller_phone, location):
        await self._through(location.description)


async def test_what_she_told_on_a_dead_line_still_reaches_the_rules_after_the_call(tmp_path):
    """She was told to go to the clinic, but nobody there would have known that she is bleeding."""
    b = LostLine(DATA, tmp_path, lost=2)
    c = CallController(b, CallType.CHECKIN, await b.get_patient("p_funke"))
    assert (await c.record_symptoms([S("vaginal_bleeding")]))["level"] == "unknown" and not b.got
    report = await c.finish()
    assert b.got == [["vaginal_bleeding"]] and report.triage.level == TriageLevel.RED
    assert report.outcome == "failed" and "call her back" in report.summary  # she has not heard the result

    b = LostLine(DATA, tmp_path, lost=0)  # and when only her last words were lost
    c = CallController(b, CallType.CHECKIN, await b.get_patient("p_funke"))
    await c.record_symptoms(answered(c.patient))
    b.lost = 2
    await c.record_symptoms([S("convulsions")])
    await c.record_location("Ogbete main market")
    report = await c.finish()
    assert report.triage.level == TriageLevel.RED and report.outcome == "failed"
    assert "convulsions" in b.got[1] and b.got[2:] == ["Ogbete main market"]
    await c.finish()
    assert len(b.got) == 3  # once is enough


async def test_report_written_once(backend, tmp_path):
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_funke"), call_id="call_t1")
    await c.record_symptoms(answered(c.patient))
    c.finish_call("All well.")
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
    tools, _ = create_tools_config(llm.ToolContext(CareLineAgent(c, "test").tools))
    assert {f.name for t in tools for f in t.function_declarations} == {
        "record_symptoms", "record_location", "get_help", "finish_call"}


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
            "reason": "pre-eclampsia signs", "voice": "en-za-csagent-7", "patient": json.loads(DATA.read_text())[0]})

    b = HttpBackend("http://backend", "tok", transport=httpx.MockTransport(handler))
    ctx = await b.get_call_context("abc", {})
    assert seen["auth"] == "Bearer tok"
    assert ctx.call_type == CallType.FAMILY_ALERT and ctx.dial_to == "+2348000000002"
    assert ctx.voice == "en-za-csagent-7"  # the one the clinic chose


async def test_emergency_line_fails_safe_when_backend_unreachable():
    b = HttpBackend("http://127.0.0.1:9", "x")  # nothing listens here
    c = CallController(b, CallType.EMERGENCY, None, caller_phone="+2348099990000", call_id="offline_1")
    out = await c.record_symptoms([S("convulsions")])
    assert "nearest hospital" in out["say_to_patient"] and "fine" in out["say_to_patient"]
    await c.finish([], "completed")  # must not raise


async def test_early_hang_up_is_never_filed_as_a_finished_check(backend):
    c = CallController(backend, CallType.CHECKIN, backend.patients["p_amaka"])
    report = await c.finish([{"role": "user", "text": "hello?"}], "completed")
    assert report.outcome == "failed" and "before the symptoms were checked" in report.summary


def test_model_settings_that_make_tool_calls_reliable(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test")
    from careline_voice import worker
    opts = worker._realtime_model()._opts
    assert opts.model == "gemini-live-1" and opts.thinking_config.thinking_level == "MINIMAL"
    assert opts.realtime_input_config.automatic_activity_detection.silence_duration_ms == 900


async def test_nurse_gets_the_facts_when_the_caller_hangs_up_first(backend):
    c = CallController(backend, CallType.CHECKIN, backend.patients["p_amaka"])
    await c.record_symptoms([S("severe_headache"), S("blurred_vision"), S("fever", present=False)])
    report = await c.finish([], "completed")
    assert report.outcome == "completed"
    assert "severe headache, blurred vision" in report.summary and "red" in report.summary
    assert "fever" not in report.summary


def test_worker_outlasts_a_long_internet_drop():
    from careline_voice import worker
    # it retries every 10 seconds at most; an hour offline must not leave the clinic with nobody to call
    assert worker.server._max_retry * 10 >= 60 * 60
