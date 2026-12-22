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
    "painful_urination", "vomiting_persistent", "baby_not_feeding", "baby_fever",
    "baby_yellow_skin", "feeling_very_sad", "missed_medicine", "other",
}

DANGER_CODES = set(RED_ALONE) | {c for combo, _ in RED_COMBOS for c in combo} | AMBER



def score(symptoms: list[SymptomReport]) -> TriageResult:
    sure = {s.code for s in symptoms if s.present and s.confidence >= CONFIDENCE_THRESHOLD}
    unsure = [
        s.code for s in symptoms
        if s.present and s.confidence < CONFIDENCE_THRESHOLD and s.code in DANGER_CODES
    ]

    matched = [rule for code, rule in RED_ALONE.items() if code in sure]
    matched += [rule for combo, rule in RED_COMBOS if combo <= sure]
    if matched:
        level = TriageLevel.RED
    elif sure & AMBER or unsure:
        # Unsure about a danger sign: never call it green. A human checks.
        level = TriageLevel.AMBER
        matched = [f"amber:{c}" for c in sorted(sure & AMBER)] + [f"unsure:{c}" for c in unsure]
    else:
        level = TriageLevel.GREEN

    return TriageResult(level=level, matched_rules=matched, clarify=unsure)
