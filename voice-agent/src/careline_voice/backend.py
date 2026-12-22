"""How the voice agent talks to the rest of CareLine.

Two implementations of the same interface:
- HttpBackend: the real one. Calls the team's backend (Brain + dashboard API).
  The endpoints are documented in contracts/CONTRACT.md.
- LocalBackend: offline stand-in. Reads demo patients from a JSON file, scores
  with the placeholder rule engine, and writes calls and alerts to disk.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

import httpx

from . import triage_stub
from .schema import (
    CallContext,
    CallReport,
    CallType,
    LocationReport,
    Patient,
    SymptomReport,
    TriageLevel,
    TriageResult,
)

log = logging.getLogger("careline.backend")


class Backend(Protocol):
    async def get_call_context(self, call_id: str, meta: dict) -> CallContext: ...
    async def start_inbound(self, caller_phone: str | None) -> CallContext: ...
    async def set_status(self, call_id: str, status: str, detail: str = "") -> None: ...
    async def get_patient(self, patient_id: str) -> Patient | None: ...
    async def find_patient_by_phone(self, phone: str) -> Patient | None: ...
    async def submit_symptoms(
        self, call_id: str, call_type: CallType, patient_id: str | None,
        caller_phone: str | None, symptoms: list[SymptomReport],
    ) -> TriageResult: ...
    async def submit_location(
        self, call_id: str, patient_id: str | None, caller_phone: str | None,
        location: LocationReport,
    ) -> None: ...
    async def complete_call(self, report: CallReport) -> None: ...


def _norm_phone(phone: str) -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    # Nigerian numbers: 0803... and +234803... are the same line.
    if digits.startswith("234"):
        digits = digits[3:]
    return digits.lstrip("0")


class HttpBackend:
    def __init__(
        self, base_url: str, api_key: str = "", timeout: float = 8.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout, transport=transport
        )

    async def get_call_context(self, call_id: str, meta: dict) -> CallContext:
        r = await self._client.get(f"/api/voice/calls/{call_id}/context")
        r.raise_for_status()
        return CallContext.model_validate(r.json())

    async def start_inbound(self, caller_phone: str | None) -> CallContext:
        r = await self._client.post("/api/voice/calls/inbound", json={"caller_phone": caller_phone or "unknown"})
        r.raise_for_status()
        return CallContext.model_validate(r.json())

    async def set_status(self, call_id: str, status: str, detail: str = "") -> None:
        r = await self._client.post(f"/api/voice/calls/{call_id}/status", json={"status": status, "detail": detail[:200]})
        r.raise_for_status()

    async def get_patient(self, patient_id: str) -> Patient | None:
        r = await self._client.get(f"/api/voice/patients/{patient_id}")
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return Patient.model_validate(r.json())

    async def find_patient_by_phone(self, phone: str) -> Patient | None:
        # POST so the phone number never sits in a URL or access log.
        r = await self._client.post("/api/voice/patients/lookup", json={"phone": phone})
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return Patient.model_validate(r.json())

    async def submit_symptoms(self, call_id, call_type, patient_id, caller_phone, symptoms):
        r = await self._client.post(
            f"/api/voice/calls/{call_id}/symptoms",
            json={
                "call_type": call_type.value,
                "patient_id": patient_id,
                "caller_phone": caller_phone,
                "symptoms": [s.model_dump() for s in symptoms],
            },
        )
        r.raise_for_status()
        return TriageResult.model_validate(r.json())

    async def submit_location(self, call_id, patient_id, caller_phone, location):
        r = await self._client.post(
            f"/api/voice/calls/{call_id}/location",
            json={"patient_id": patient_id, "caller_phone": caller_phone, **location.model_dump()},
        )
        r.raise_for_status()

    async def complete_call(self, report: CallReport) -> None:
        r = await self._client.post(
            f"/api/voice/calls/{report.call_id}/complete", json=report.model_dump(mode="json")
        )
        r.raise_for_status()

    async def aclose(self) -> None:
        await self._client.aclose()


class LocalBackend:
    """Offline backend for building and demoing before the team API exists."""

    def __init__(self, patients_file: Path, out_dir: Path) -> None:
        raw = json.loads(Path(patients_file).read_text())
        self.patients = {p["id"]: Patient.model_validate(p) for p in raw}
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.alerts: list[dict] = []

    def _log_event(self, call_id: str, kind: str, data: dict) -> None:
        line = {"at": datetime.now(timezone.utc).isoformat(), "call_id": call_id, "kind": kind, **data}
        with (self.out_dir / "events.jsonl").open("a") as f:
            f.write(json.dumps(line, default=str) + "\n")

    async def get_call_context(self, call_id: str, meta: dict) -> CallContext:
        call_type = CallType(meta.get("call_type", CallType.CHECKIN.value))
        patient = self.patients.get(meta.get("patient_id", ""))
        if patient is None:
            raise LookupError(f"unknown patient {meta.get('patient_id')}")
        contact = patient.emergency_contact
        if call_type == CallType.FAMILY_ALERT and contact is None:
            raise LookupError(f"patient {patient.id} has no emergency contact")
        dial_to = contact.phone if call_type == CallType.FAMILY_ALERT else patient.phone
        return CallContext(call_id=call_id, call_type=call_type, dial_to=dial_to,
                           reason=meta.get("reason", ""), patient=patient)

    async def start_inbound(self, caller_phone: str | None) -> CallContext:
        patient = await self.find_patient_by_phone(caller_phone) if caller_phone else None
        return CallContext(call_id=f"call_{datetime.now(timezone.utc):%Y%m%d%H%M%S%f}", call_type=CallType.EMERGENCY,
                           direction="inbound", patient=patient)

    async def set_status(self, call_id: str, status: str, detail: str = "") -> None:
        self._log_event(call_id, "status", {"status": status, "detail": detail})

    async def get_patient(self, patient_id: str) -> Patient | None:
        return self.patients.get(patient_id)

    async def find_patient_by_phone(self, phone: str) -> Patient | None:
        want = _norm_phone(phone)
        return next((p for p in self.patients.values() if _norm_phone(p.phone) == want), None)

    async def submit_symptoms(self, call_id, call_type, patient_id, caller_phone, symptoms):
        result = triage_stub.score(symptoms)
        if call_type == CallType.EMERGENCY and result.level == TriageLevel.GREEN:
            # Someone called the emergency line: a human always looks at it.
            result.level = TriageLevel.AMBER
            result.matched_rules.append("emergency_line_call")
        if result.level == TriageLevel.RED:
            result.alerts_sent = self._raise_alert(call_id, patient_id, caller_phone, result)
        self._log_event(call_id, "triage", {
            "patient_id": patient_id, "symptoms": [s.model_dump() for s in symptoms],
            "result": result.model_dump(mode="json"),
        })
        return result

    def _raise_alert(self, call_id, patient_id, caller_phone, result: TriageResult) -> list[str]:
        patient = self.patients.get(patient_id or "")
        sent = ["dashboard"]
        if patient and patient.emergency_contact:
            sent.append(f"family_call:{patient.emergency_contact.name}")
        sent.append("health_worker_sms")
        alert = {"call_id": call_id, "patient_id": patient_id, "caller_phone": caller_phone,
                 "rules": result.matched_rules, "sent": sent}
        self.alerts.append(alert)
        self._log_event(call_id, "alert", alert)
        log.warning("RED ALERT %s", alert)
        return sent

    async def submit_location(self, call_id, patient_id, caller_phone, location):
        self._log_event(call_id, "location", {"patient_id": patient_id, **location.model_dump()})

    async def complete_call(self, report: CallReport) -> None:
        (self.out_dir / f"{report.call_id}.json").write_text(report.model_dump_json(indent=2))
        self._log_event(report.call_id, "complete", {"outcome": report.outcome, "summary": report.summary})
