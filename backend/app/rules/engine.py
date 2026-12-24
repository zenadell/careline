"""Deterministic clinical rules engine. The AI never decides urgency: it only
reports symptom codes with a confidence score; this module decides.

PROTOTYPE RULE TABLE: based on WHO maternal danger signs, NOT yet clinician-approved.
It must be reviewed and signed off by qualified clinicians before real patient use.
"""

from __future__ import annotations

from dataclasses import dataclass, field

RULES_VERSION = "maternal-danger-signs-v4-prototype"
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
    # WHO lists both as newborn danger signs. A baby can get worse within hours, so neither waits for a call back.
    _r("newborn_not_feeding", "red", ["baby_not_feeding"], "Newborn not feeding well is a danger sign."),
    _r("newborn_fever", "red", ["baby_fever"], "Newborn fever, or a very cold body, is a danger sign."),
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
        "vomiting_persistent", "baby_yellow_skin", "feeling_very_sad",
        "missed_medicine", "other"]],
]

DANGER_CODES = {c for r in RULES for c in r.all_of}

# A headache, blurry eyes, swelling or belly pain are an emergency when they are strong, or still there. So the assistant first finds
# that out, as a nurse would, before anybody is frightened or rung. Every other red sign (bleeding, fits, no breath, a sick
# newborn) waits for nothing. Whatever is not known counts as the worse answer. Needs sign-off by a clinician.
DETAILS: dict[str, dict[str, str]] = {
    "severe_headache": {
        "strong": "how strong the headache is: can she still do her normal work with it, or does it stop her",
        "still_there": "if her head is still paining her right now, and since when"},
    "blurred_vision": {"still_there": "if her eyes are blurry right now, as you talk, and since when"},
    "swelling_face_hands": {"still_there": "if the swelling is still there right now, and since when"},
    "severe_abdominal_pain": {
        "strong": "how strong the belly pain is: can she walk and talk through it, or does it stop her",
        "still_there": "if the belly pain is there right now, and if it stays or comes and goes"},
}
# What else she is asked then, one thing only: the codes that answer it, and the question.
ALSO_ASK: dict[str, list[tuple[tuple[str, ...], str]]] = {
    "pre_eclampsia_headache_vision": [(("swelling_face_hands",), "any swelling of her face or hands")],
    "pre_eclampsia_headache_swelling": [(("blurred_vision",), "if her eyes are clear, or blurry")],
    "pre_eclampsia_vision_swelling": [(("severe_headache",), "any strong headache")],
    "severe_abdominal_pain": [(("vaginal_bleeding", "heavy_bleeding_after_birth"), "any blood from her private part")],
}
MOST_QUESTIONS = 4

# Why she has to go, in words she can be told. No disease is named.
_PRESSURE_WHY = "together these can mean that her blood pressure is too high, so it has to be measured now"
WHY = {
    "bleeding_in_pregnancy": "blood in pregnancy must always be looked at right away",
    "convulsions": "after fits a doctor has to see them at once",
    "fainting": "somebody who faints in pregnancy or after birth has to be checked at once",
    "difficulty_breathing": "trouble with breathing cannot wait",
    "no_fetal_movement": "when a baby stops moving, the nurses have to listen to its heart now",
    "postpartum_haemorrhage": "she is losing too much blood, and that has to be stopped quickly",
    "severe_abdominal_pain": "belly pain as strong as this has to be looked at now",
    "rupture_of_membranes": "when the water has broken, she and the baby have to be checked now",
    "newborn_convulsions": "a baby with fits has to be seen at once",
    "newborn_breathing": "a baby who struggles to breathe needs help now",
    "newborn_not_feeding": "a new baby who does not feed can get weak within hours",
    "newborn_fever": "a new baby who is hot or very cold can get worse within hours",
    "pre_eclampsia_headache_vision": _PRESSURE_WHY,
    "pre_eclampsia_headache_swelling": _PRESSURE_WHY,
    "pre_eclampsia_vision_swelling": _PRESSURE_WHY,
    "maternal_sepsis": "fever with a bad smell can be an infection, and that has to be treated today",
    "newborn_sepsis": "a new baby who is hot and does not feed has to be seen at once",
}

# Amber, but more than a call back: what the assistant tells her on top of it.
# Source for baby movement: RCOG, "Your baby's movements in pregnancy". Needs sign-off by a Nigerian clinician.
ADVICE = {
    "reduced_fetal_movement": "The baby is moving less than usual, so they must be checked today, not tomorrow.",
    "blurred_vision": "Blurry eyes must be checked today: her blood pressure has to be measured.",
}
EASED = "It is not so bad right now, but it must still be checked today: her blood pressure has to be measured."
EASED_BELLY = "The belly pain is not so bad right now, but it must still be checked today."


@dataclass(frozen=True)
class Observation:
    code: str
    present: bool
    confidence: float
    strong: bool | None = None  # None: not known
    still_there: bool | None = None


@dataclass
class Evaluation:
    level: str
    matched_rules: list[str] = field(default_factory=list)
    explanation: list[str] = field(default_factory=list)
    clarify: list[str] = field(default_factory=list)
    advice: str = ""
    why: str = ""
    ask_first: list[str] = field(default_factory=list)  # not decided yet: what has to be asked before
    rules_version: str = RULES_VERSION


def _still_open(rules: list[Rule], latest: dict[str, Observation]) -> list[str]:
    """What a nurse would still ask before she decides. Nothing at all once one of the rules cannot wait."""
    if any(not r.all_of <= DETAILS.keys() for r in rules):
        return []
    out = [text for r in rules for c in sorted(r.all_of, key=list(DETAILS).index) for detail, text in DETAILS[c].items()
           if getattr(latest[c], detail) is None]
    out += [text for r in rules for codes, text in ALSO_ASK.get(r.id, []) if not latest.keys() & set(codes)]
    return list(dict.fromkeys(out))[:MOST_QUESTIONS]


def evaluate(observations: list[Observation], *, emergency_line: bool = False, asking: bool = False) -> Evaluation:
    """`asking`: she is still on the line and can be asked more. A red result may then come back with `ask_first`: nothing is decided
    until those questions are answered, or the time for them is over (services/clinical.py)."""
    # Latest observation per code wins (the agent re-sends after clarifying).
    latest: dict[str, Observation] = {}
    for o in observations:
        if o.code not in SYMPTOM_CODES:
            raise ValueError(f"unknown symptom code: {o.code}")
        latest[o.code] = o

    sure = {c for c, o in latest.items() if o.present and o.confidence >= CONFIDENCE_THRESHOLD}
    unsure = sorted(c for c, o in latest.items()
                    if o.present and o.confidence < CONFIDENCE_THRESHOLD and c in DANGER_CODES)

    def eased(r: Rule) -> bool:
        """She has said that one of them is only mild, or that all of it has passed."""
        return any(latest[c].strong is False and "strong" in DETAILS.get(c, {}) for c in r.all_of) or all(latest[c].still_there is False for c in r.all_of)

    matched = [r for r in RULES if r.level == "red" and r.all_of <= sure]
    red = [r for r in matched if not eased(r)]
    if red:
        return Evaluation("red", [r.id for r in red], [r.explanation for r in red], why=WHY[red[0].id],
                          ask_first=_still_open(red, latest) if asking else [])

    amber = [r for r in RULES if r.level == "amber" and r.all_of <= sure]
    ev = Evaluation("green", [f"eased_{r.id}" for r in matched] + [r.id for r in amber],
                    [f"{r.explanation[:-1]}. She says it is mild, or has passed: check her today." for r in matched]
                    + [r.explanation for r in amber], unsure)
    if amber or unsure or matched:
        ev.level = "amber"
        ev.advice = (EASED if any("pre_eclampsia" in r.id for r in matched) else EASED_BELLY if matched else
                     " ".join(text for code, text in ADVICE.items() if code in sure))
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
