"""API request/response models. Strict: unknown fields are rejected, lengths bounded."""

from __future__ import annotations

import datetime as dt
import re
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .crypto import normalize_phone
from .rules.engine import SYMPTOM_CODES

Language = Literal["pcm", "en", "yo", "ha", "ig"]
# The voices CareLine can call with: ids from Google's voice library. The screens show their names (frontend map.ts).
Voice = Literal["en-ke-podcaster-1", "en-za-csagent-7"]
HospitalRole = Literal["hospital_admin", "clinician", "nurse", "viewer"]
ResolutionAction = Literal[
    "advised_clinic_visit", "referred_to_hospital", "ambulance_dispatched", "home_visit",
    "patient_reached_stable", "unable_to_reach", "false_alarm", "other",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _phone(v: str) -> str:
    try:
        return normalize_phone(v)
    except ValueError:
        raise ValueError("enter a valid Nigerian phone number") from None


def check_password_strength(pw: str) -> str:
    if len(pw) < 12:
        raise ValueError("password must be at least 12 characters")
    classes = sum(bool(re.search(p, pw)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"))
    if classes < 3:
        raise ValueError("password needs at least 3 of: lowercase, uppercase, number, symbol")
    return pw


# --- auth -------------------------------------------------------------------------

class LoginIn(Strict):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    portal: Literal["hospital", "admin"]
    hospital_id: uuid.UUID | None = None


class CodeIn(Strict):
    code: str = Field(pattern=r"^\d{6}$")


class PasswordChangeIn(Strict):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


    @field_validator("new_password")
    @classmethod
    def _check_new_password(cls, v: str) -> str:
        return check_password_strength(v)


class HospitalRegisterIn(Strict):
    name: str = Field(min_length=3, max_length=200)
    facility_type: Literal["primary_health_centre", "general_hospital", "teaching_hospital",
                           "private_hospital", "maternity_home", "other"] = "primary_health_centre"
    address: str = Field(min_length=3, max_length=300)
    state: str = Field(min_length=2, max_length=60)
    lga: str = Field(default="", max_length=80)
    phone: str = Field(max_length=30)
    email: EmailStr
    admin_full_name: str = Field(min_length=2, max_length=200)
    admin_email: EmailStr
    admin_password: str = Field(max_length=256)


    @field_validator("phone")
    @classmethod
    def _check_phone(cls, v: str) -> str:
        return _phone(v)

    @field_validator("admin_password")
    @classmethod
    def _check_admin_password(cls, v: str) -> str:
        return check_password_strength(v)


class StaffIn(Strict):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    role: HospitalRole


class StaffUpdateIn(Strict):
    role: HospitalRole | None = None
    is_active: bool | None = None


# --- patients ---------------------------------------------------------------------

class EmergencyContactIn(Strict):
    name: str = Field(min_length=2, max_length=200)
    relationship: str = Field(default="", max_length=40)
    phone: str = Field(max_length=30)
    language: Language = "pcm"


    @field_validator("phone")
    @classmethod
    def _check_phone(cls, v: str) -> str:
        return _phone(v)


class ConsentIn(Strict):
    data_processing: bool
    automated_calls: bool
    sms: bool = False
    call_recording: bool = False
    method: Literal["verbal", "written"] = "verbal"


class PatientRegisterIn(Strict):
    hospital_number: str = Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9/\-_. ]+$")
    full_name: str = Field(min_length=2, max_length=200)
    phone: str = Field(max_length=30)
    date_of_birth: date | None = None
    language: Language = "pcm"
    address: str = Field(default="", max_length=300)
    landmark: str = Field(default="", max_length=300)
    lmp: date
    gravida: int | None = Field(default=None, ge=0, le=30)
    parity: int | None = Field(default=None, ge=0, le=30)
    emergency_contact: EmergencyContactIn | None = None
    consent: ConsentIn
    auto_schedule_checkins: bool = True
    assigned_to: uuid.UUID | None = None


    @field_validator("phone")
    @classmethod
    def _check_phone(cls, v: str) -> str:
        return _phone(v)

    @field_validator("consent")
    @classmethod
    def _needs_processing_consent(cls, v: ConsentIn) -> ConsentIn:
        if not v.data_processing:
            raise ValueError("the patient must consent to data processing to be registered")
        return v


class PatientUpdateIn(Strict):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=30)
    language: Language | None = None
    address: str | None = Field(default=None, max_length=300)
    landmark: str | None = Field(default=None, max_length=300)
    status: Literal["active", "inactive"] | None = None
    assigned_to: uuid.UUID | None = None  # send null to unassign

    @field_validator("phone")
    @classmethod
    def _p(cls, v):
        return None if v is None else _phone(v)


class ConsentChangeIn(Strict):
    consent_type: Literal["automated_calls", "sms", "call_recording", "data_processing"]
    granted: bool
    method: Literal["verbal", "written"] = "verbal"


class DeliveryIn(Strict):
    delivery_date: date


class FollowUpIn(Strict):
    scheduled_at: datetime
    reason: str = Field(default="", max_length=300)
    assigned_to: uuid.UUID | None = None


_HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"


class AppointmentUpdateIn(Strict):
    date: dt.date | None = None
    time: str | None = Field(default=None, pattern=_HHMM)
    status: Literal["scheduled", "attended", "missed"] | None = None

    @model_validator(mode="after")
    def _something(self):
        if self.date is None and self.time is None and self.status is None:
            raise ValueError("choose a new date, time or status")
        if self.status in ("attended", "missed") and (self.date or self.time):
            raise ValueError("a visit cannot be moved and marked attended or missed at the same time")
        return self


class WhoAnswersIn(Strict):
    answers: Literal["nurse", "ai"]


class CallHerIn(Strict):
    patient_id: uuid.UUID


class CallNoteIn(Strict):
    text: str = Field(min_length=1, max_length=2000)


class FacilitySettingsIn(Strict):
    """The facility's name is not here: the platform approved it, so staff cannot change it."""
    checkin_time: str | None = Field(default=None, pattern=_HHMM)
    languages: list[Language] | None = Field(default=None, min_length=1, max_length=5)
    sms_escalation: bool | None = None
    voice: Voice | None = None
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, min_length=3, max_length=300)
    latitude: float | None = Field(default=None, ge=-90, le=90)  # to be found as the nearest hospital
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("checkin_time")
    @classmethod
    def _daytime(cls, v: str | None) -> str | None:
        if v is not None and not "07:00" <= v <= "20:00":
            raise ValueError("choose a time between 07:00 and 20:00")
        return v

    @field_validator("phone")
    @classmethod
    def _p(cls, v: str | None) -> str | None:
        return None if v is None else _phone(v)


class HospitalCallsIn(FacilitySettingsIn):
    """What a platform admin may change of a facility: how it calls, not where it is."""
    phone: None = None
    address: None = None
    latitude: None = None
    longitude: None = None


class CallSettingsIn(Strict):
    """How CareLine calls, for every facility."""
    automatic_calls: bool | None = None
    ring_minutes: int | None = Field(default=None, ge=1, le=30)
    tries: int | None = Field(default=None, ge=1, le=5)
    retry_minutes: int | None = Field(default=None, ge=5, le=24 * 60)
    clinic_sounds: bool | None = None
    small_sounds: bool | None = None
    jokes: bool | None = None
    agent_place: Literal["computer", "server"] | None = None


# --- alerts -------------------------------------------------------------------------

class AssignIn(Strict):
    user_id: uuid.UUID


class ResolveIn(Strict):
    action: ResolutionAction
    note: str = Field(min_length=5, max_length=2000)


class AlertNoteIn(Strict):
    text: str = Field(min_length=2, max_length=2000)


# --- mother -------------------------------------------------------------------------

class OtpRequestIn(Strict):
    phone: str = Field(max_length=30)

    @field_validator("phone")
    @classmethod
    def _check_phone(cls, v: str) -> str:
        return _phone(v)


class MotherOtpRequestIn(OtpRequestIn):
    new: bool = False  # she is making her account


class OtpVerifyIn(OtpRequestIn):
    code: str = Field(pattern=r"^\d{6}$")


class ContactIn(Strict):
    """Whom CareLine calls when she needs help."""
    name: str = Field(min_length=2, max_length=200)
    relationship: str = Field(default="", max_length=40)
    phone: str = Field(max_length=30)

    @field_validator("phone")
    @classmethod
    def _check_phone(cls, v: str) -> str:
        return _phone(v)


class RingIn(Strict):
    """What a browser gives out when its owner allows notifications (PushSubscription)."""
    endpoint: str = Field(min_length=12, max_length=1000)
    p256dh: str = Field(min_length=80, max_length=100)
    auth: str = Field(min_length=20, max_length=40)
    show: bool = False  # they have just said yes: one notification proves that it works


class FamilyJoinIn(Strict):
    token: str = Field(min_length=20, max_length=100)


class SignUpIn(OtpRequestIn):
    """A mother makes her own account. `proof` comes with the right code (otp/verify)."""
    proof: str = Field(max_length=100)
    full_name: str = Field(min_length=3, max_length=200)
    clinic_id: uuid.UUID
    contact: ContactIn
    agrees: Literal[True]  # to calls, SMS, and her clinic seeing what she tells CareLine

    @field_validator("full_name")
    @classmethod
    def _first_and_last(cls, v: str) -> str:
        if len(v.split()) < 2 or any(ch.isdigit() for ch in v):
            raise ValueError("enter your first name and your last name")
        return " ".join(v.split())

    @model_validator(mode="after")
    def _somebody_else(self):
        if self.contact.phone == self.phone:
            raise ValueError("your contact person needs a different phone number from yours")
        return self


class PregnancyIn(Strict):
    kind: Literal["due", "period", "born"]  # the baby is due, her last period began, or the baby was born, on this day
    day: date


class CallbackRequestIn(Strict):
    reason: str = Field(default="", max_length=300)
    could_not_call: bool = False  # she pressed a call button, and her page could not start the call


class PhonePositionIn(Strict):
    """From her own phone, only if she allows it, and only for the call she is on."""
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    accuracy: float = Field(default=0, ge=0, le=10_000_000)  # metres


class MotherProfileIn(Strict):
    """Only what is safe to change without the clinic. Phone, address and emergency contact
    decide who CareLine calls in an emergency, so the clinic changes those."""
    language: Language


# --- voice service (matches voice-agent/contracts) -------------------------------------

class SymptomIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    code: str
    present: bool
    confidence: float = Field(ge=0, le=1)
    patient_words: str = Field(default="", max_length=500)
    strong: bool | None = None  # None: she was not asked, or it was not clear
    still_there: bool | None = None
    since: str = Field(default="", max_length=120)  # her words

    @field_validator("code")
    @classmethod
    def _known(cls, v: str) -> str:
        if v not in SYMPTOM_CODES:
            raise ValueError(f"unknown symptom code {v}")
        return v


class VoiceSymptomsIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    symptoms: list[SymptomIn] = Field(max_length=40)
    asking: bool = False  # she is still on the line: the rules may want to know more before they decide


class VoiceFamilyIn(Strict):
    coming: bool


class VoiceLocationIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    description: str = Field(max_length=500)
    matched_registered_address: bool = False
    match_score: float = 0.0


class VoiceCompleteIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    summary: str = Field(default="", max_length=4000)
    transcript: list[dict] = Field(default_factory=list, max_length=500)
    outcome: str = Field(default="completed", max_length=30)
    call_back_minutes: int | None = Field(default=None, ge=0, le=7 * 24 * 60)  # she had to go. 0: she named no time
    family_coming: bool | None = None  # a call to her family: will they bring her?


class VoiceHelpIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    can_go: bool | None = None  # she can get to the hospital by herself, or with somebody who is with her


class VoiceLogIn(Strict):
    files: dict[Annotated[str, Field(pattern=r"^[\w-]{1,80}\.(txt|json)$")], Annotated[str, Field(max_length=400_000)]]


class VoiceStatusIn(Strict):
    status: Literal["ringing", "in_progress", "no_answer", "failed"]
    detail: str = Field(default="", max_length=200)


class VoiceInboundIn(Strict):
    caller_phone: str = Field(max_length=40)


class SimulateCallIn(Strict):
    """Developer test console only: play the patient's side of a call."""
    symptoms: list[SymptomIn] = Field(default_factory=list, max_length=40)
    location: str = Field(default="", max_length=500)
    summary: str = Field(default="", max_length=4000)
    outcome: Literal["completed", "no_answer", "failed"] = "completed"
