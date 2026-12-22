# CareLine voice layer: integration contract

How the **voice agent** (this folder) connects to the **CareLine backend** (`../backend`,
Python/FastAPI). Both are ours. The frontend never talks to the voice agent directly.

Field-level JSON Schemas: [`careline-voice.schema.json`](careline-voice.schema.json)
(regenerate with `uv run python -c "from pathlib import Path; from careline_voice.schema import export_json_schema; export_json_schema(Path('contracts'))"`).

## The rule we keep

The AI **only** turns speech into symptom codes with a confidence score. The backend's
**deterministic rules engine** (`backend/app/rules/engine.py`, versioned) decides green, amber
or red, and who gets alerted. The agent then says what the result tells it to say, and only
claims alerts that were actually sent. The AI never raises or lowers urgency.

If the backend cannot be reached, the agent fails safe: it tells the caller to go to the
nearest clinic or call 112, and never tells them they are fine. The emergency line never hangs
up on a caller because the backend is down.

## 1. Backend → Voice: place a call

The backend's scheduler decides who to call and when (consent and emergency-contact checks
included). It creates the call record, then dispatches agent `careline` on LiveKit with
**only the call id** in the metadata. No patient data travels through telephony metadata.

```json
{"call_id": "8f0c…"}
```

Room name: `careline-{call_type}-{call_id}`. Inbound calls to the CareLine number need no
dispatch: a LiveKit SIP dispatch rule sends them to agent `careline`, and they are the
**emergency line**.

## 2. Voice → Backend: HTTP endpoints

Base URL `CARELINE_API_URL`, header `Authorization: Bearer $CARELINE_API_KEY`
(= the backend's `CARELINE_VOICE_SERVICE_TOKEN`). Every call is tenant-scoped by the backend
from the call id; the agent never names a hospital.

| Method and path | When | Body | Response |
|---|---|---|---|
| `GET /api/voice/calls/{id}/context` | Outbound call starts | – | `CallContext` (below) |
| `POST /api/voice/calls/inbound` | Someone rings the emergency line | `{"caller_phone"}` | `CallContext` (new call; `patient` null if unregistered) |
| `POST /api/voice/calls/{id}/status` | Dial failed / no answer | `{"status": "no_answer"\|"failed"\|"in_progress", "detail"}` | `{"ok": true}` |
| `POST /api/voice/calls/{id}/symptoms` | Each time the caller reports symptoms | `{"symptoms": [SymptomReport]}` | `TriageResult` |
| `POST /api/voice/calls/{id}/location` | Caller says where they are | `{"description", "matched_registered_address", "match_score"}` | `{"ok": true}` |
| `POST /api/voice/calls/{id}/complete` | Call ends (idempotent) | `{"summary", "transcript": [{role, text}], "outcome"}` | `{"ok": true}` |

`CallContext`:

```json
{
  "call_id": "8f0c…", "call_type": "checkin" | "family_alert" | "emergency",
  "direction": "outbound" | "inbound",
  "dial_to": "+2348000000001",          // patient for checkin, emergency contact for family_alert
  "reason": "possible pre-eclampsia",   // family_alert only
  "patient": { "id", "name", "phone", "language", "programme", "lmp", "edd", "delivery_date",
               "address", "landmark", "clinic": {"name", "address", "phone"},
               "emergency_contact": {"name", "relationship", "phone", "language"} } | null
}
```

`SymptomReport`: `{"code": <one of the 26 codes>, "present": bool, "confidence": 0..1, "patient_words": "..."}`.
Unknown codes are rejected (422).

`TriageResult`: `{"level": "green"|"amber"|"red", "matched_rules": [...], "clarify": [codes to re-ask],
"alerts_sent": ["dashboard", "health_worker_sms", "family_call:<name>"], "explanation": [...]}`.
Red never carries clarify questions: red is never delayed. A call's level never goes down.
Green means "no danger sign reported on this call", never "the patient is safe".

## 3. Trying it without a phone

1. Start the backend and open the test console (`backend/README.md`).
2. Press **Call now** on a patient. With `CARELINE_TELEPHONY=simulated`, answer the call in the
   console ("Answer as patient"), or talk to the real agent by text:
   `CARELINE_BACKEND=http uv run careline-chat checkin --call-id <call id>`
   or by microphone: `CARELINE_TEST_CALL=call:<call id> uv run python -m careline_voice.worker console`.
3. With `CARELINE_TELEPHONY=livekit` in the backend, **Call now** rings the real phone.
