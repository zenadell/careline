"""PLACEHOLDER rule engine, used only in local/offline mode.

The real WHO danger-sign rule table belongs to the Brain (TypeScript, unit-tested).
This stub exists so the voice agent can be built and demoed before that is ready.
It follows the same contract: symptoms in, TriageResult out. It is deliberately
cautious: when unsure, it escalates.
"""

from __future__ import annotations

from .schema import SymptomReport, TriageLevel, TriageResult

CONFIDENCE_THRESHOLD = 0.6

# Any one of these on its own is red.
RED_ALONE = {
    "vaginal_bleeding": "bleeding_in_pregnancy",
    "convulsions": "convulsions",
    "fainting": "fainting",
    "difficulty_breathing": "difficulty_breathing",
    "no_fetal_movement": "no_fetal_movement",
    "heavy_bleeding_after_birth": "postpartum_haemorrhage",
    "severe_abdominal_pain": "severe_abdominal_pain",
    "water_broke": "water_broke",
    "baby_convulsions": "newborn_convulsions",
    "baby_breathing_problem": "newborn_breathing",
    "baby_not_feeding": "newborn_not_feeding",
    "baby_fever": "newborn_fever",
}

# Combinations that are red together.
RED_COMBOS = [
    ({"severe_headache", "blurred_vision"}, "pre_eclampsia_headache_vision"),
    ({"severe_headache", "swelling_face_hands"}, "pre_eclampsia_headache_swelling"),
    ({"blurred_vision", "swelling_face_hands"}, "pre_eclampsia_vision_swelling"),
    ({"fever", "foul_smelling_discharge"}, "possible_sepsis"),
    ({"baby_fever", "baby_not_feeding"}, "newborn_possible_sepsis"),
]

# Anything here (present, without a red rule) is amber.
AMBER = {
    "severe_headache", "blurred_vision", "swelling_face_hands", "swelling_legs_feet",
    "fever", "reduced_fetal_movement", "labour_pains", "foul_smelling_discharge",
    "painful_urination", "vomiting_persistent",
    "baby_yellow_skin", "feeling_very_sad", "missed_medicine", "other",
}

# Not red, but more than a call back. Source for baby movement: RCOG, "Your baby's movements in pregnancy".
ADVICE = {
    "reduced_fetal_movement": "The baby is moving less than usual, so they must be checked today, not tomorrow.",
}

# These four are an emergency when they are strong or still there, so that is asked first. What is not known counts as the worse.
DETAILS = {
    "severe_headache": {"strong": "how strong the headache is", "still_there": "if her head is still paining her right now, and since when"},
    "blurred_vision": {"still_there": "if her eyes are blurry right now, and since when"},
    "swelling_face_hands": {"still_there": "if the swelling is still there right now, and since when"},
    "severe_abdominal_pain": {"strong": "how strong the belly pain is", "still_there": "if the belly pain is there right now"},
}
ALSO_ASK = {
    "pre_eclampsia_headache_vision": {"swelling_face_hands": "any swelling of her face or hands"},
    "severe_abdominal_pain": {"vaginal_bleeding": "any blood from her private part"},
}

DANGER_CODES = set(RED_ALONE) | {c for combo, _ in RED_COMBOS for c in combo} | AMBER



def _ask_first(rules: dict[str, set[str]], by_code: dict[str, SymptomReport]) -> list[str]:
    if any(not codes <= DETAILS.keys() for codes in rules.values()):
        return []  # one of them cannot wait
    out = [text for codes in rules.values() for c in sorted(codes, key=list(DETAILS).index) for name, text in DETAILS[c].items()
           if getattr(by_code[c], name) is None]
    out += [text for rule in rules for code, text in ALSO_ASK.get(rule, {}).items() if code not in by_code]
    return list(dict.fromkeys(out))


def score(symptoms: list[SymptomReport], asking: bool = False) -> TriageResult:
    """`asking`: they are on the line and can be asked more before it is decided."""
    by_code = {s.code: s for s in symptoms}
    sure = {s.code for s in symptoms if s.present and s.confidence >= CONFIDENCE_THRESHOLD}
    unsure = [
        s.code for s in symptoms
        if s.present and s.confidence < CONFIDENCE_THRESHOLD and s.code in DANGER_CODES
    ]

    def eased(codes: set[str]) -> bool:
        return (any(by_code[c].strong is False and "strong" in DETAILS.get(c, {}) for c in codes)
                or all(by_code[c].still_there is False for c in codes))

    found = {rule: {code} for code, rule in RED_ALONE.items() if code in sure} | {rule: codes for codes, rule in RED_COMBOS if codes <= sure}
    red = {rule: codes for rule, codes in found.items() if not eased(codes)}
    if ask_first := _ask_first(red, by_code) if asking and red else []:
        return TriageResult(level=TriageLevel.AMBER, matched_rules=list(red), ask_first=ask_first)
    matched = list(red)
    if matched:
        level = TriageLevel.RED
    elif found:
        level, matched = TriageLevel.AMBER, [f"eased_{rule}" for rule in found]
    elif sure & AMBER or unsure:
        # Unsure about a danger sign: never call it green. A human checks.
        level = TriageLevel.AMBER
        matched = [f"amber:{c}" for c in sorted(sure & AMBER)] + [f"unsure:{c}" for c in unsure]
    else:
        level = TriageLevel.GREEN

    if level == TriageLevel.AMBER and found:
        return TriageResult(level=level, matched_rules=matched, clarify=unsure,
                            advice="It is not so bad right now, but it must still be checked today.")
    advice = " ".join(text for code, text in ADVICE.items() if code in sure) if level == TriageLevel.AMBER else ""
    return TriageResult(level=level, matched_rules=matched, clarify=unsure, advice=advice)
