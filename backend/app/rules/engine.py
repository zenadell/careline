"""Deterministic clinical rules engine. The AI never decides urgency: it only
reports symptom codes with a confidence score; this module decides.

PROTOTYPE RULE TABLE: based on WHO maternal danger signs, NOT yet clinician-approved.
It must be reviewed and signed off by qualified clinicians before real patient use.
"""

from __future__ import annotations

from dataclasses import dataclass, field

RULES_VERSION = "maternal-danger-signs-v1-prototype"
CONFIDENCE_THRESHOLD = 0.6

SYMPTOM_CODES = {
    "severe_headache": "Severe headache that does not go away",
    "blurred_vision": "Blurred or dim vision, spots or flashes",
    "swelling_face_hands": "Swelling of the face or hands",
    "swelling_legs_feet": "Swelling of the legs or feet",
    "vaginal_bleeding": "Vaginal bleeding during pregnancy",
    "convulsions": "Convulsions / fits / loss of consciousness",
    "fainting": "Fainting or collapse",
    "fever": "Fever",
    "severe_abdominal_pain": "Severe abdominal pain",
    "difficulty_breathing": "Difficulty breathing",
    "reduced_fetal_movement": "Reduced fetal movement",
    "no_fetal_movement": "No fetal movement",
    "water_broke": "Rupture of membranes / leaking fluid",
    "labour_pains": "Regular painful contractions",
    "foul_smelling_discharge": "Foul-smelling vaginal discharge",
    "heavy_bleeding_after_birth": "Heavy bleeding after birth",
    "painful_urination": "Pain or burning on urination",
    "vomiting_persistent": "Persistent vomiting",
    "baby_not_feeding": "Newborn not feeding well",
    "baby_fever": "Newborn fever or very cold",
    "baby_breathing_problem": "Newborn fast or difficult breathing",
    "baby_convulsions": "Newborn convulsions",
    "baby_yellow_skin": "Newborn jaundice (yellow skin or eyes)",
    "feeling_very_sad": "Low mood / hopelessness / thoughts of self-harm",
    "missed_medicine": "Not taking prescribed medicine or supplements",
    "other": "Other complaint",
}


@dataclass(frozen=True)
class Rule:
    id: str
    level: str  # red | amber
    all_of: frozenset[str]
    explanation: str


def _r(id_, level, codes, explanation):
    return Rule(id_, level, frozenset(codes), explanation)


RULES: list[Rule] = [
    # Red: any one alone
    _r("bleeding_in_pregnancy", "red", ["vaginal_bleeding"], "Vaginal bleeding in pregnancy is a danger sign."),
    _r("convulsions", "red", ["convulsions"], "Convulsions are a danger sign (possible eclampsia)."),
    _r("fainting", "red", ["fainting"], "Fainting or collapse is a danger sign."),
    _r("difficulty_breathing", "red", ["difficulty_breathing"], "Difficulty breathing is a danger sign."),
    _r("no_fetal_movement", "red", ["no_fetal_movement"], "No fetal movement reported."),
    _r("postpartum_haemorrhage", "red", ["heavy_bleeding_after_birth"], "Heavy bleeding after birth (possible postpartum haemorrhage)."),
    _r("severe_abdominal_pain", "red", ["severe_abdominal_pain"], "Severe abdominal pain is a danger sign."),
    _r("rupture_of_membranes", "red", ["water_broke"], "Fluid leaking / waters broken: needs assessment now."),
    _r("newborn_convulsions", "red", ["baby_convulsions"], "Newborn convulsions are a danger sign."),
    _r("newborn_breathing", "red", ["baby_breathing_problem"], "Newborn fast or difficult breathing is a danger sign."),
    # Red: combinations
    _r("pre_eclampsia_headache_vision", "red", ["severe_headache", "blurred_vision"],
       "Severe headache with blurred vision: possible pre-eclampsia pattern."),
    _r("pre_eclampsia_headache_swelling", "red", ["severe_headache", "swelling_face_hands"],
       "Severe headache with swelling of face or hands: possible pre-eclampsia pattern."),
    _r("pre_eclampsia_vision_swelling", "red", ["blurred_vision", "swelling_face_hands"],
       "Blurred vision with swelling of face or hands: possible pre-eclampsia pattern."),
    _r("maternal_sepsis", "red", ["fever", "foul_smelling_discharge"], "Fever with foul-smelling discharge: possible infection."),
    _r("newborn_sepsis", "red", ["baby_fever", "baby_not_feeding"], "Newborn fever with poor feeding: possible newborn infection."),
    # Amber: single warning signs
    *[_r(f"warning_{c}", "amber", [c], f"Warning sign reported: {SYMPTOM_CODES[c].lower()}.") for c in [
        "severe_headache", "blurred_vision", "swelling_face_hands", "swelling_legs_feet", "fever",
        "reduced_fetal_movement", "labour_pains", "foul_smelling_discharge", "painful_urination",
        "vomiting_persistent", "baby_not_feeding", "baby_fever", "baby_yellow_skin", "feeling_very_sad",
        "missed_medicine", "other"]],
]

DANGER_CODES = {c for r in RULES for c in r.all_of}


@dataclass(frozen=True)
class Observation:
    code: str
    present: bool
    confidence: float


@dataclass
class Evaluation:
    level: str
    matched_rules: list[str] = field(default_factory=list)
    explanation: list[str] = field(default_factory=list)
    clarify: list[str] = field(default_factory=list)
    rules_version: str = RULES_VERSION


def evaluate(observations: list[Observation], *, emergency_line: bool = False) -> Evaluation:
    # Latest observation per code wins (the agent re-sends after clarifying).
    latest: dict[str, Observation] = {}
    for o in observations:
        if o.code not in SYMPTOM_CODES:
            raise ValueError(f"unknown symptom code: {o.code}")
        latest[o.code] = o

    sure = {c for c, o in latest.items() if o.present and o.confidence >= CONFIDENCE_THRESHOLD}
    unsure = sorted(c for c, o in latest.items()
                    if o.present and o.confidence < CONFIDENCE_THRESHOLD and c in DANGER_CODES)

    red = [r for r in RULES if r.level == "red" and r.all_of <= sure]
    if red:
        ev = Evaluation("red", [r.id for r in red], [r.explanation for r in red])
        ev.clarify = []  # never delay a red result with questions
        return ev

    amber = [r for r in RULES if r.level == "amber" and r.all_of <= sure]
    ev = Evaluation("green", [r.id for r in amber], [r.explanation for r in amber], unsure)
    if amber or unsure:
        ev.level = "amber"
    for c in unsure:
        ev.matched_rules.append(f"uncertain_{c}")
        ev.explanation.append(
            f"Unclear answer about {SYMPTOM_CODES[c].lower()} (confidence below {CONFIDENCE_THRESHOLD}): needs human review.")
    if emergency_line and ev.level == "green":
        ev.level = "amber"
        ev.matched_rules.append("emergency_line_call")
        ev.explanation.append("Caller used the emergency line: a health worker must review.")
    if ev.level == "green":
        ev.explanation.append("No danger signs reported on this call. This does not mean the patient is medically safe.")
    return ev
