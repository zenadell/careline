"""The logic behind the agent's tools, with no LiveKit dependency so it can be
unit-tested and driven by the offline simulator."""

from __future__ import annotations

import logging
import uuid

from .backend import Backend
from .location import match_location
from .schema import (
    CallReport,
    CallType,
    Language,
    LocationReport,
    Patient,
    SymptomReport,
    TriageLevel,
    TriageResult,
)
from .triage_stub import RED_ALONE

log = logging.getLogger("careline.controller")

_LEVEL_ORDER = {TriageLevel.GREEN: 0, TriageLevel.AMBER: 1, TriageLevel.RED: 2}

FAILSAFE_URGENT = (
    "The CareLine system could not be reached. Tell the caller to go to the nearest clinic or hospital "
    "right now, or call 112. Do not tell them they are fine."
)
FAILSAFE_ROUTINE = (
    "The CareLine system could not be reached. Tell the patient a nurse will call her back today, and to go "
    "to the clinic at once if anything gets worse. Do not tell her she is fine."
)


class CallController:
    def __init__(
        self,
        backend: Backend,
        call_type: CallType,
        patient: Patient | None = None,
        caller_phone: str | None = None,
        language: Language | None = None,
        call_id: str | None = None,
    ) -> None:
        self.backend = backend
        self.call_type = call_type
        self.patient = patient
        self.caller_phone = caller_phone
        self.language = language or (patient.language if patient else Language.PIDGIN)
        self.call_id = call_id or f"call_{uuid.uuid4().hex[:12]}"
        self.symptoms: dict[str, SymptomReport] = {}
        self.triage: TriageResult | None = None
        self.location: LocationReport | None = None
        self.summary = ""
        self.backend_errors = 0
        self._completed = False

    @property
    def patient_id(self) -> str | None:
        return self.patient.id if self.patient else None

    # --- tools -----------------------------------------------------------------

    async def record_symptoms(self, reports: list[SymptomReport]) -> dict:
        for r in reports:
            # "other" can repeat with different words; keep each one.
            key = r.code if r.code != "other" else f"other:{r.patient_words[:40]}"
            self.symptoms[key] = r
        all_symptoms = list(self.symptoms.values())

        try:
            result = await self.backend.submit_symptoms(
                self.call_id, self.call_type, self.patient_id, self.caller_phone, all_symptoms
            )
        except Exception:
            log.exception("submit_symptoms failed for %s", self.call_id)
            self.backend_errors += 1
            urgent = self.call_type == CallType.EMERGENCY or any(
                s.present and s.code in RED_ALONE for s in all_symptoms
            )
            return {"level": "unknown", "say_to_patient": FAILSAFE_URGENT if urgent else FAILSAFE_ROUTINE,
                    "clarify": []}

        # Once alerts have gone out for red, a later answer in the same call cannot undo them.
        if self.triage and _LEVEL_ORDER[self.triage.level] > _LEVEL_ORDER[result.level]:
            result = self.triage.model_copy(update={"clarify": result.clarify})
        self.triage = result
        return {
            "level": result.level.value,
            "say_to_patient": self._say(result),
            "clarify": result.clarify,
            "alerts_sent": result.alerts_sent,
        }

    def _say(self, result: TriageResult) -> str:
        """Turn the rule engine's decision into an instruction for the AI. Code
        writes this, so the AI only ever claims alerts that were really sent."""
        clinic = self.patient.clinic if self.patient else None
        where = f"{clinic.name}, {clinic.address}" if clinic else "the nearest hospital or clinic"

        if result.level == TriageLevel.RED:
            parts = [f"This is a danger sign. Calmly but firmly tell them to go to {where} NOW, "
                     "or call 112 if they cannot travel."]
            told = []
            if any(a.startswith("family_call") for a in result.alerts_sent) and self.patient \
                    and self.patient.emergency_contact:
                told.append(f"{self.patient.emergency_contact.name} ({self.patient.emergency_contact.relationship})")
            if any(a.startswith("health_worker") for a in result.alerts_sent):
                told.append("their clinic's health worker" if self.patient else "a health worker")
            if told:
                verb = "is" if len(told) == 1 else "are"
                parts.append("Tell them " + " and ".join(told) + f" {verb} being alerted right now.")
            if self.call_type == CallType.EMERGENCY and not self.location:
                parts.append("Then get their exact location (record_location) so help can find them.")
            # Red is never delayed by follow-up questions.
            say = " ".join(parts)
        elif result.level == TriageLevel.AMBER:
            say = ("Tell them a nurse will call them back today, and to go to "
                   f"{where} at once if anything gets worse. Do not say they are fine.")
            if result.clarify:
                say = ("First ask one simple follow-up question about each of: " + ", ".join(result.clarify)
                       + ", then call record_symptoms again. If they still cannot say, " + say[0].lower() + say[1:])
        else:
            say = "Encourage them"
            if self.patient and self.patient.next_visit:
                say += f" and remind them of the next clinic visit on {self.patient.next_visit:%A %d %B}"
            say += "."
        if result.advice:
            say += f" Note from the clinic system: {result.advice}"
        return say

    async def record_location(self, description: str) -> dict:
        matched, score = (False, 0.0)
        if self.patient:
            matched, score = match_location(description, self.patient.address, self.patient.landmark)
        self.location = LocationReport(
            description=description, matched_registered_address=matched, match_score=score
        )
        try:
            await self.backend.submit_location(self.call_id, self.patient_id, self.caller_phone, self.location)
        except Exception:
            log.exception("submit_location failed for %s", self.call_id)
            self.backend_errors += 1

        if matched:
            hint = "The location matches the registered home. Confirm it briefly with the caller."
        elif self.patient:
            hint = ("This does not match the registered home. Ask for one more clear landmark "
                    "(a church, school, filling station or market) and call record_location again.")
        else:
            hint = "Caller is not registered. Make sure you have a clear landmark and the area or town name."
        return {"matched_registered_address": matched, "next": hint}

    def save_call_summary(self, summary: str) -> str:
        self.summary = summary.strip()
        return "Summary saved. Now say goodbye and end the call."

    # --- end of call -------------------------------------------------------------

    def build_report(self, transcript: list[dict] | None = None, outcome: str = "completed") -> CallReport:
        return CallReport(
            call_id=self.call_id,
            call_type=self.call_type,
            patient_id=self.patient_id,
            caller_phone=self.caller_phone,
            language=self.language,
            symptoms=list(self.symptoms.values()),
            triage=self.triage,
            location=self.location,
            summary=self.summary,
            transcript=transcript or [],
            outcome=outcome,
        )

    async def finish(self, transcript: list[dict] | None = None, outcome: str = "completed") -> CallReport:
        """Send the call report once, however the call ended."""
        report = self.build_report(transcript, outcome)
        if self._completed:
            return report
        self._completed = True
        try:
            await self.backend.complete_call(report)
        except Exception:
            log.exception("complete_call failed for %s", self.call_id)
        return report
