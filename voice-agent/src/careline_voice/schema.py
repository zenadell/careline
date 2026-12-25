"""Shared data shapes between the voice agent and the rest of CareLine.

The symptom codes here are the contract with the Brain (rule engine). The AI may
only report these codes; it never decides urgency. `export_json_schema()` writes
them to contracts/ so the TypeScript side can import the same list.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class Language(str, Enum):
    PIDGIN = "pcm"
    ENGLISH = "en"
    YORUBA = "yo"
    HAUSA = "ha"
    IGBO = "ig"


class CallType(str, Enum):
    CHECKIN = "checkin"            # scheduled outbound check-in with a patient
    FAMILY_ALERT = "family_alert"  # outbound call to the emergency contact after a red result
    EMERGENCY = "emergency"        # inbound call to the CareLine number


class Programme(str, Enum):
    ANTENATAL = "antenatal"
    POSTNATAL = "postnatal"


# Pregnancy and postnatal danger signs (WHO-based). Keep this list in sync with
# the Brain's rule table: the codes are the shared vocabulary.
SymptomCode = Literal[
    "severe_headache",
    "blurred_vision",
    "swelling_face_hands",
    "swelling_legs_feet",
    "vaginal_bleeding",
    "convulsions",
    "fainting",
    "fever",
    "severe_abdominal_pain",
    "difficulty_breathing",
    "reduced_fetal_movement",
    "no_fetal_movement",
    "water_broke",
    "labour_pains",
    "foul_smelling_discharge",
    "heavy_bleeding_after_birth",
    "painful_urination",
    "vomiting_persistent",
    "baby_not_feeding",
    "baby_fever",
    "baby_breathing_problem",
    "baby_convulsions",
    "baby_yellow_skin",
    "feeling_very_sad",
    "missed_medicine",
    "other",
]

SYMPTOM_DESCRIPTIONS: dict[str, str] = {
    "severe_headache": "strong headache that does not go away",
    "blurred_vision": "blurry or dim eyes, seeing spots or flashes",
    "swelling_face_hands": "swelling of the face or hands",
    "swelling_legs_feet": "swelling of the legs or feet",
    "vaginal_bleeding": "any bleeding from the vagina during pregnancy",
    "convulsions": "fits, shaking, jerking, losing consciousness",
    "fainting": "fainting or collapsing",
    "fever": "body hot, fever, chills",
    "severe_abdominal_pain": "strong belly pain",
    "difficulty_breathing": "hard to breathe, short of breath",
    "reduced_fetal_movement": "baby is moving less than usual",
    "no_fetal_movement": "baby has stopped moving",
    "water_broke": "water broke or fluid leaking",
    "labour_pains": "regular painful contractions",
    "foul_smelling_discharge": "smelly discharge from the vagina",
    "heavy_bleeding_after_birth": "heavy bleeding after delivery, soaking pads",
    "painful_urination": "pain or burning when passing urine",
    "vomiting_persistent": "vomiting that does not stop, cannot keep food down",
    "baby_not_feeding": "newborn not feeding or sucking well",
    "baby_fever": "newborn body hot or very cold",
    "baby_breathing_problem": "newborn breathing fast or with difficulty",
    "baby_convulsions": "newborn having fits",
    "baby_yellow_skin": "newborn skin or eyes yellow",
    "feeling_very_sad": "feeling very sad, hopeless or thinking of self-harm",
    "missed_medicine": "has not been taking prescribed medicine or supplements",
    "other": "any other complaint (describe it in patient_words)",
}


class SymptomReport(BaseModel):
    """One symptom the AI heard. Produced by the AI, scored by code."""

    code: SymptomCode = Field(description="Symptom code from the fixed list")
    present: bool = Field(description="true if the patient has it, false if they clearly said they do not")
    confidence: float = Field(ge=0.0, le=1.0, description="How sure you are about what the patient meant, 0 to 1")
    patient_words: str = Field(default="", description="The patient's own words, short quote")
    strong: bool | None = Field(default=None, description="How bad it is. Empty if that is not known")
    still_there: bool | None = Field(default=None, description="If it is there right now. Empty if that is not known")
    since: str = Field(default="", description="Since when, in the patient's own words")


class Problem(BaseModel):
    """How the AI sends one problem. Kept short: she waits in silence while the AI writes it."""

    code: SymptomCode = Field(description="Code from the fixed list")
    words: str = Field(default="", description="What they said about it, 8 words at most")
    sure: bool = Field(default=True, description="false if the answer was unclear or you had to guess")
    strong: bool | None = Field(default=None, description="Only if they said it: true if it is strong or stops them, false if it is mild")
    still_there: bool | None = Field(default=None, description="Only if they said it: true if it is there right now, false if it has passed")
    since: str = Field(default="", description="Only if they said it: since when, in their words")


def reports(problems: Sequence[Problem], fine: Sequence[SymptomCode]) -> list[SymptomReport]:
    """What was handed over with a tool, as the rules engine gets it."""
    named = {p.code for p in problems}  # named in both lists: the problem counts
    return [SymptomReport(code=p.code, present=True, confidence=0.9 if p.sure else 0.4, patient_words=p.words, strong=p.strong,
                          still_there=p.still_there, since=p.since) for p in problems] + [
        SymptomReport(code=c, present=False, confidence=0.9) for c in fine if c not in named and c != "other"]


class TriageLevel(str, Enum):
    GREEN = "green"
    AMBER = "amber"
    RED = "red"


class Clinic(BaseModel):
    name: str
    address: str = ""
    phone: str = ""


class Help(BaseModel):
    """What the backend has really done after a danger sign. The AI may claim nothing else."""

    hospital: Clinic | None = None  # where they should go. None: no CareLine hospital is known near them
    own: bool = False  # it is the one she is registered with
    family: str = ""  # "Chinedu Okafor (husband)": is being rung right now
    family_name: str = ""  # the same, whatever has come of it
    family_state: str = ""  # ""|waiting|calling (it rings)|talking (they picked up)|coming|cannot|not_reached|hospital
    family_hears: bool = True  # False: nothing rings where they are, so nobody should count on them
    staff: bool = False  # nobody can bring her: the nurses have been told to take charge
    nurse: str = ""  # ""|asked (it rings, nobody has reacted)|joining (she comes on this call)|has_case (she has seen it)
    nurse_name: str = ""
    nurse_at: str = ""  # the facility whose nurses are asked, or have her
    also_asked: list[str] = Field(default_factory=list)  # other hospitals that ring now, because nobody at her clinic reacted
    handed_over: bool = False  # `hospital` is not her own, and it has her details


class TriageResult(BaseModel):
    """What the rule engine decided. The AI must follow `say_to_patient`."""

    level: TriageLevel
    matched_rules: list[str] = Field(default_factory=list)
    # Symptom codes the agent should re-ask about because confidence was too low.
    clarify: list[str] = Field(default_factory=list)
    alerts_sent: list[str] = Field(default_factory=list)
    advice: str = ""  # plain instruction for the AI to pass on (e.g. "go to clinic now")
    why: str = ""  # red: the reason, in words they can be told
    ask_first: list[str] = Field(default_factory=list)  # nothing is decided yet, and nobody was alerted: first ask this
    help: Help | None = None  # red only


class Contact(BaseModel):
    name: str
    phone: str
    relationship: str = ""
    language: Language = Language.PIDGIN


class Patient(BaseModel):
    id: str
    name: str
    phone: str
    language: Language = Language.PIDGIN
    programme: Programme = Programme.ANTENATAL
    address: str = ""
    landmark: str = ""
    last_period: date | None = None
    due_date: date | None = None
    delivery_date: date | None = None
    next_visit: date | None = None
    clinic: Clinic | None = None
    emergency_contact: Contact | None = None
    birthday: bool = False  # today. Only this comes here, never her date of birth


class CallContext(BaseModel):
    """What the backend tells the agent about a call. Telephony metadata carries only the call id."""

    call_id: str
    call_type: CallType
    direction: str = "outbound"
    dial_to: str | None = None
    reason: str = ""  # family alert: the danger signs. Check-in: only if she asked to be called back
    voice: str = ""  # the voice this clinic chose; empty = the agent's own setting
    patient: Patient | None = None
    told_earlier: list[SymptomReport] = Field(default_factory=list)  # on the call she had to leave a short while ago
    # Family alert: what she complained of, where they must bring her, and where she is if she is not at home
    danger_signs: list[str] = Field(default_factory=list)
    go_to: Clinic | None = None
    she_is_at: str = ""
    # Call settings from the admin portal
    clinic_sounds: bool = True  # a quiet clinic behind her
    small_sounds: bool = True  # a breath, a sniff, a cough
    jokes: bool = True


class LocationReport(BaseModel):
    description: str
    matched_registered_address: bool = False
    match_score: float = 0.0
    gps_link_sent: bool = False


class CallReport(BaseModel):
    """Everything the dashboard needs after a call ends."""

    call_id: str
    call_type: CallType
    patient_id: str | None = None
    caller_phone: str | None = None
    language: Language = Language.PIDGIN
    symptoms: list[SymptomReport] = Field(default_factory=list)
    triage: TriageResult | None = None
    location: LocationReport | None = None
    summary: str = ""
    transcript: list[dict] = Field(default_factory=list)
    outcome: str = ""  # completed | call_back | no_answer | failed
    call_back_minutes: int | None = None  # call her again then. 0: she named no time
    family_coming: bool | None = None  # family alert: they, or somebody they named, bring her now


def export_json_schema(out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    schema = {
        "symptom_codes": {c: SYMPTOM_DESCRIPTIONS[c] for c in SYMPTOM_DESCRIPTIONS},
        "SymptomReport": SymptomReport.model_json_schema(),
        "TriageResult": TriageResult.model_json_schema(),
        "Patient": Patient.model_json_schema(),
        "CallReport": CallReport.model_json_schema(),
    }
    path = out_dir / "careline-voice.schema.json"
    path.write_text(json.dumps(schema, indent=2, default=str))
    return path
