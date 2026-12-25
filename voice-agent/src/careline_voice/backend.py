"""How the voice agent talks to the rest of CareLine.

Two implementations of the same interface:
- HttpBackend: the real one. Calls the team's backend (Brain + dashboard API).
  The endpoints are documented in contracts/CONTRACT.md. Its requests go over HTTP, or
  over a private line when the backend has no public address (private_line.py).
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
    Help,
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
    ) -> Help | None: ...
    async def submit_help(self, call_id: str, can_go: bool | None) -> Help: ...
    async def submit_family(self, call_id: str, coming: bool) -> None: ...
    async def complete_call(self, report: CallReport) -> None: ...
    async def save_log(self, call_id: str, files: dict[str, str]) -> None: ...
    async def aclose(self) -> None: ...


def _norm_phone(phone: str) -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    # Nigerian numbers: 0803... and +234803... are the same line.
    if digits.startswith("234"):
        digits = digits[3:]
    return digits.lstrip("0")


class HttpBackend:
    def __init__(
        self, base_url: str, api_key: str = "", timeout: float = 8.0,
        transport: httpx.AsyncBaseTransport | None = None, first_patience: float = 20.0,
    ) -> None:
        self._first_patience = first_patience  # seconds for the first question of a call
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout, transport=transport
        )

    async def get_call_context(self, call_id: str, meta: dict) -> CallContext:
        r = await self._client.get(f"/api/voice/calls/{call_id}/context", timeout=self._first_patience)
        r.raise_for_status()
        return CallContext.model_validate(r.json())

    async def start_inbound(self, caller_phone: str | None) -> CallContext:
        r = await self._client.post("/api/voice/calls/inbound", json={"caller_phone": caller_phone or "unknown"}, timeout=self._first_patience)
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

    async def submit_symptoms(self, call_id, call_type, patient_id, caller_phone, symptoms, asking=False):
        r = await self._client.post(
            f"/api/voice/calls/{call_id}/symptoms",
            json={
                "call_type": call_type.value,
                "patient_id": patient_id,
                "caller_phone": caller_phone,
                "symptoms": [s.model_dump() for s in symptoms],
                "asking": asking,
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
        return Help.model_validate(r.json()) if r.content else None

    async def submit_help(self, call_id, can_go):
        r = await self._client.post(f"/api/voice/calls/{call_id}/help", json={"can_go": can_go})
        r.raise_for_status()
        return Help.model_validate(r.json())

    async def submit_family(self, call_id, coming):
        r = await self._client.post(f"/api/voice/calls/{call_id}/family", json={"coming": coming})
        r.raise_for_status()

    async def complete_call(self, report: CallReport) -> None:
        r = await self._client.post(
            f"/api/voice/calls/{report.call_id}/complete", json=report.model_dump(mode="json"),
            timeout=60,  # the call is over, so nobody waits: on a bad line it is worth trying for longer
        )
        r.raise_for_status()

    async def save_log(self, call_id: str, files: dict[str, str]) -> None:
        r = await self._client.post(f"/api/voice/calls/{call_id}/log", json={"files": files}, timeout=20)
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
        self._where: dict[str, tuple[str | None, bool]] = {}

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

    async def submit_symptoms(self, call_id, call_type, patient_id, caller_phone, symptoms, asking=False):
        result = triage_stub.score(symptoms, asking)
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
        sent = ["dashboard", "health_worker_sms"]
        alert = {"call_id": call_id, "patient_id": patient_id, "caller_phone": caller_phone,
                 "rules": result.matched_rules, "sent": sent}
        self.alerts.append(alert)
        self._log_event(call_id, "alert", alert)
        log.warning("RED ALERT %s", alert)
        return sent

    async def submit_location(self, call_id, patient_id, caller_phone, location):
        self._log_event(call_id, "location", {"patient_id": patient_id, **location.model_dump()})
        self._where[call_id] = (patient_id, location.matched_registered_address)
        return await self.submit_help(call_id, None)

    async def submit_help(self, call_id, can_go):
        """Knows only the clinic a patient is registered with. The real backend looks for the nearest hospital."""
        patient_id, at_home = self._where.get(call_id, (None, True))
        patient_id = patient_id or next((a["patient_id"] for a in self.alerts if a["call_id"] == call_id), None)
        p, red = self.patients.get(patient_id or ""), any(a["call_id"] == call_id for a in self.alerts)
        contact, stuck = p.emergency_contact if p else None, can_go is False and red
        out = Help(hospital=p.clinic if p and at_home else None, own=bool(p and at_home),
                   family=f"{contact.name} ({contact.relationship})" if contact and stuck else "", staff=stuck and not contact,
                   family_name=f"{contact.name} ({contact.relationship})" if contact else "",
                   family_state="calling" if contact and stuck else "", nurse="asked" if red else "",
                   nurse_at=p.clinic.name if p and red else "")
        self._log_event(call_id, "help", {"can_go": can_go, **out.model_dump()})
        return out

    async def submit_family(self, call_id, coming):
        self._log_event(call_id, "family", {"coming": coming})

    async def complete_call(self, report: CallReport) -> None:
        (self.out_dir / f"{report.call_id}.json").write_text(report.model_dump_json(indent=2))
        self._log_event(report.call_id, "complete", {"outcome": report.outcome, "summary": report.summary})

    async def save_log(self, call_id: str, files: dict[str, str]) -> None:
        pass  # they are already on this computer

    async def aclose(self) -> None:
        pass
