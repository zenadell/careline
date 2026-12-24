"""Offline simulator: runs the demo-video scenarios through the real call
pipeline (controller, rule engine contract, location matching, alerts, call
report) with the AI's turns scripted. Needs no API keys and no phone.

    uv run careline-sim            # all scenarios
    uv run careline-sim red        # one scenario
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

from .backend import LocalBackend
from .config import Settings
from .controller import CallController
from .schema import CallType, SymptomReport

S = SymptomReport


def _say(who: str, text: str) -> None:
    print(f"  {who:>8}: {text}")


def _tool(name: str, result: dict | str) -> None:
    print(f"  {'[tool]':>8}  {name} -> {json.dumps(result) if isinstance(result, dict) else result}")


async def scenario_green(backend: LocalBackend) -> CallController:
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_funke"))
    _say("AI", "Good morning, this is CareLine calling from Bodija Health Centre. Am I speaking with Funke?")
    _say("Patient", "Yes, it's me. I'm fine, just tired.")
    _say("AI", "(asks one at a time) headache, eyes, swelling, bleeding, fever, belly pain, tablets")
    _say("Patient", "No, none of those. I take my tablets every day.")
    _tool("record_symptoms", await c.record_symptoms([
        S(code="severe_headache", present=False, confidence=0.95),
        S(code="blurred_vision", present=False, confidence=0.95),
        S(code="swelling_face_hands", present=False, confidence=0.9),
        S(code="vaginal_bleeding", present=False, confidence=0.95),
        S(code="fever", present=False, confidence=0.9),
        S(code="severe_abdominal_pain", present=False, confidence=0.95),
        S(code="missed_medicine", present=False, confidence=0.9, patient_words="I take my tablets every day"),
    ]))
    _tool("finish_call", c.finish_call(
        "Funke (14 weeks) reports tiredness only, no danger signs. Reminded of visit on 5 Jan."))
    return c


async def scenario_red(backend: LocalBackend) -> CallController:
    c = CallController(backend, CallType.CHECKIN, await backend.get_patient("p_amaka"))
    _say("AI", "Good afternoon o! Na CareLine dey call you from Abakpa PHC. Na Amaka I dey talk to?")
    _say("Patient", "Yes na me.")
    _say("AI", "How body? Any headache wey no gree go?")
    _say("Patient", "My head dey pain me since yesterday, e strong well well.")
    _say("AI", "Sorry o. Your eye dey blur? You dey see spots?")
    _say("Patient", "Small small, e be like say e dey dim sometimes.")
    _say("AI", "Your face or hand dey swell?")
    _say("Patient", "My leg don swell, and my face too this morning.")
    first = await c.record_symptoms([
        S(code="severe_headache", present=True, confidence=0.9, patient_words="my head dey pain me since yesterday"),
        S(code="blurred_vision", present=True, confidence=0.5, patient_words="e be like say e dey dim sometimes"),
        S(code="swelling_face_hands", present=True, confidence=0.85, patient_words="my face too this morning"),
        S(code="swelling_legs_feet", present=True, confidence=0.9, patient_words="my leg don swell"),
        S(code="vaginal_bleeding", present=False, confidence=0.9),
    ])
    _tool("record_symptoms", first)
    return c


async def scenario_emergency(backend: LocalBackend) -> CallController:
    caller = "+234 800 000 0005"  # Hauwa's number, written differently
    patient = await backend.find_patient_by_phone(caller)
    c = CallController(backend, CallType.EMERGENCY, patient, caller_phone=caller)
    _say("AI", "CareLine here, I dey here to help. Wetin happen?")
    _say("Caller", "Abeg, blood dey comot from me well well, since I born last week.")
    _tool("record_symptoms", await c.record_symptoms([
        S(code="heavy_bleeding_after_birth", present=True, confidence=0.9,
          patient_words="blood dey comot from me well well"),
    ]))
    _say("AI", "Where you dey now? Which junction or mosque dey near you?")
    _say("Caller", "I dey house, near the central mosque for Tudun Wada.")
    _tool("record_location", await c.record_location("near the central mosque for Tudun Wada"))
    _tool("finish_call", c.finish_call(
        "Hauwa (6 days postpartum) called the emergency line with heavy bleeding. At home near Tudun Wada "
        "central mosque. Told to go to clinic now; family and health worker alerted."))
    return c


async def scenario_unregistered(backend: LocalBackend) -> CallController:
    c = CallController(backend, CallType.EMERGENCY, None, caller_phone="+2348099999999")
    _say("AI", "CareLine here, I dey here to help. Wetin happen?")
    _say("Caller", "My wife dey shake, she fall down for ground, she no dey talk.")
    _tool("record_symptoms", await c.record_symptoms([
        S(code="convulsions", present=True, confidence=0.85, patient_words="she dey shake, she fall down"),
    ]))
    _say("AI", "Where una dey now?")
    _say("Caller", "Ogbete main market, by the gate near First Bank, Enugu.")
    _tool("record_location", await c.record_location("Ogbete main market, by the gate near First Bank, Enugu"))
    return c


async def red_followup(c: CallController) -> None:
    _say("AI", "You talk say your eye dey dim. E dey happen now now, or e don pass?")
    _say("Patient", "E dey happen now, everything dey blur.")
    _tool("record_symptoms", await c.record_symptoms([
        S(code="blurred_vision", present=True, confidence=0.9, patient_words="everything dey blur"),
    ]))
    _tool("finish_call", c.finish_call(
        "Amaka (29 weeks) reports severe headache since yesterday, blurred vision, face and leg swelling. "
        "RED. Told to go to Abakpa PHC now; husband and health worker alerted."))


SCENARIOS = {
    "green": ("Check-in, all well (English)", scenario_green),
    "red": ("Check-in, danger signs (Pidgin): the demo-video moment", scenario_red),
    "emergency": ("Emergency line, registered patient", scenario_emergency),
    "unregistered": ("Emergency line, unknown caller", scenario_unregistered),
}


async def run(names: list[str], out_dir: Path) -> list[dict]:
    backend = LocalBackend(Settings().patients_file, out_dir)
    results = []
    for name in names:
        title, fn = SCENARIOS[name]
        print(f"\n=== {name}: {title} ===")
        c = await fn(backend)
        if name == "red":
            await red_followup(c)
        report = await c.finish(outcome="completed")
        level = report.triage.level.value if report.triage else "none"
        print(f"  {'RESULT':>8}: level={level.upper()} rules={report.triage.matched_rules if report.triage else []}"
              f" alerts={report.triage.alerts_sent if report.triage else []}")
        if report.location:
            print(f"  {'':>8}  location matched registered home: {report.location.matched_registered_address}"
                  f" (score {report.location.match_score})")
        results.append({"scenario": name, "level": level, "report": report})
    print(f"\nCall reports and events written to {out_dir}")
    return results


def main() -> None:
    names = sys.argv[1:] or list(SCENARIOS)
    out = Path(tempfile.mkdtemp(prefix="careline-sim-")) if "--tmp" in names else Settings().out_dir
    names = [n for n in names if n != "--tmp"] or list(SCENARIOS)
    asyncio.run(run(names, out))


if __name__ == "__main__":
    main()
