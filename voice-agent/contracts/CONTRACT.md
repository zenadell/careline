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
nearest hospital with somebody beside them, and never tells them they are fine. CareLine is the emergency line: it never
sends a caller to another number. The emergency line never hangs
up on a caller because the backend is down.

## 1. Backend → Voice: place a call

The backend's scheduler decides who to call and when (consent and emergency-contact checks
included). It creates the call record, then dispatches agent `careline` on LiveKit with
**only the call id** in the metadata. No patient data travels through telephony metadata.

```json
{"call_id": "8f0c…"}
```

Internet test calls (development only) add `"web": true`: the browser is already in the room, so nothing is dialled.

When the agent runs on LiveKit's server, the dispatch goes to agent `careline-server` and adds
`"line": "careline-line-{call_id}"`: the name of the private line to the backend (section 3).

Room name: `careline-{call_type}-{call_id}` (`careline-web-{call_id}` for internet test calls). Inbound calls to the CareLine number need no
dispatch: a LiveKit SIP dispatch rule sends them to the agent (section 3), and they are the
**emergency line**.

## 2. Voice → Backend: HTTP endpoints

Base URL `CARELINE_API_URL`, header `Authorization: Bearer $CARELINE_API_KEY`
(= the backend's `CARELINE_VOICE_SERVICE_TOKEN`). Every call is tenant-scoped by the backend
from the call id; the agent never names a hospital.

| Method and path | When | Body | Response |
|---|---|---|---|
| `GET /api/voice/calls/{id}/context` | Outbound call starts | – | `CallContext` (below) |
| `POST /api/voice/calls/inbound` | Someone rings the emergency line | `{"caller_phone"}` | `CallContext` (new call; `patient` null if unregistered) |
| `POST /api/voice/calls/{id}/status` | Answered / dial failed / no answer | `{"status": "no_answer"\|"failed"\|"in_progress", "detail"}` | `{"ok": true}` |
| `POST /api/voice/calls/{id}/symptoms` | Each time the caller reports symptoms | `{"symptoms": [SymptomReport], "asking": true\|false}`. A report may have `strong`, `still_there` (null: not known) and `since`. `asking`: she is on the line and can be asked more | `TriageResult`. With `ask_first` nothing is decided yet and nobody was alerted: ask these, then send again. `why`: why she has to go, in words for her |
| `POST /api/voice/calls/{id}/location` | Caller says where they are | `{"description", "matched_registered_address", "match_score"}` | `{"ok": true}`, or `Help` (below) after a danger sign: the nearest hospital can change |
| `POST /api/voice/calls/{id}/help` | After a danger sign, when she has said if she can come by herself | `{"can_go": true\|false\|null}` (null: only look how it stands) | `Help`: `{"hospital": {name, address, phone}, "own", "km", "family", "staff", "handed_over"}`. `family` is who CareLine is ringing now (empty: nobody), `staff` true if the nurses were told to take charge, `handed_over` true if another hospital has her details. `family_name`, and `family_state`: `calling` (it rings), `talking` (picked up), `coming`, `cannot`, `not_reached`, `hospital` |
| `POST /api/voice/calls/{id}/family` | On the family call, as soon as they say yes: she may still be on the line | `{"coming": true}` | `{"ok": true}`, 409 on any other call |
| `POST /api/voice/calls/{id}/log` | After a call on LiveKit's server | `{"files": {"<name>.txt": "…", "<name>.json": "…"}}`: the readable call log | `{"ok": true}`, or 404 unless the backend is testing (`CARELINE_CALL_LOG_DIR`) |
| `POST /api/voice/calls/{id}/complete` | Call ends (idempotent) | `{"summary", "transcript": [{role, text, at}], "outcome", "call_back_minutes"}`. `role` is `assistant`, `user` or `system` (what was recorded and what the rules engine decided). `outcome` is `failed` if the call ended before the symptoms were checked, `no_answer` if someone else picked up, `call_back` if she had to go before anything was checked. `call_back_minutes`: she had to go, call again then (0: she named no time; null: no other call) | `{"ok": true}` |

`CallContext`:

```json
{
  "call_id": "8f0c…", "call_type": "checkin" | "family_alert" | "emergency",
  "direction": "outbound" | "inbound",
  "dial_to": "+2348000000001",          // patient for checkin, emergency contact for family_alert
  "reason": "possible pre-eclampsia",   // family_alert; on a check-in only if she asked to be called back
  "told_earlier": [SymptomReport],      // what she said on the call she had to leave less than 3 hours ago
  "voice": "en-ke-podcaster-1",         // the voice this clinic chose
  "clinic_sounds": true,                // Call settings in the admin portal: a quiet clinic behind her,
  "small_sounds": true,                 //   a breath, a sniff or a cough now and then,
  "jokes": true,                        //   and jokes. All true when missing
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

## 3. The private line: the same requests, without a public address

On LiveKit's server the agent cannot reach a backend that runs on a laptop or inside a clinic's network, and nothing there
should be opened to the internet. So for the time of one call both sides dial **out** to a LiveKit room of their own,
`careline-line-{call_id}`, and the agent asks its questions there (`private_line.py`; the backend's end is
`backend/app/services/voice_line.py`).

- Only two identities exist in that room, `careline-agent` and `careline-backend`. Joining takes a pass signed with our LiveKit
  secret. The mother's pass opens only the call's own room.
- A question is a LiveKit RPC, method `voice_api`: `{"method", "path", "body"}` as JSON, compressed, base64, in pieces of at
  most 12,000 characters: `{"number", "piece", "of", "data"}`. The answer is `{"status", "body"}`, packed the same way.
- On a bad line the agent asks again with the same `number`, and the backend gives the same answer: nothing is written twice.
- A line reaches the endpoints of **its own call** and nothing else. The voice service token never leaves the backend.
- The line opens when the phone starts to ring and closes 20 seconds after the agent has left.

The agent sleeps between calls (LiveKit's free plan) and needs up to 20 seconds to wake up. So the backend sends it to the
call's room as soon as the phone should ring, and the phone rings when the agent has asked for the `CallContext`, or after 40
seconds. The agent keeps asking for 100 seconds: on bad internet, the backend's own dialling in has taken 26. It connects to
Gemini only when somebody has picked up.

If the line was down while the caller told a symptom or a place, the agent sends it again when the call is over, before the
report: the rules see it and the alerts go out.

A phone call that comes **in** (the emergency line) is not made by the backend. `careline-phone setup` makes a dispatch rule that gives
each such call a room `careline-emergency-...` and sends the agent there with `{"phone": true}`. The backend looks for these rooms every
1.5 seconds (`backend/app/services/reception.py`) and opens the line `careline-line-{room name}`. On it only `POST /calls/inbound` is
answered; from then on it is a line for that call alone. If the backend cannot be reached, the agent still helps the caller.

If the agent breaks down in the middle of a call, the backend closes the call as `failed` when its line closes, so the clinic calls back.

## 4. Trying it without a phone

1. Start the backend and open the test console (`backend/README.md`).
2. Press **Call now** on a patient. With `CARELINE_TELEPHONY=simulated`, answer the call in the
   console: **Answer and talk** (real agent, your microphone) or **Answer with a form**. Or talk to the agent by text:
   `CARELINE_BACKEND=http uv run careline-chat checkin --call-id <call id>`
   or by microphone: `CARELINE_TEST_CALL=call:<call id> uv run python -m careline_voice.worker console`.
3. With `CARELINE_TELEPHONY=livekit` in the backend, **Call now** rings the real phone.
