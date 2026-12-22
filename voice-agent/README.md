# CareLine: voice and calls layer

Role 1 of the team plan: the AI health worker on the phone. One LiveKit agent
(`careline`) running Gemini Live handles three kinds of call:

| Call | Direction | What happens |
|---|---|---|
| **Check-in** | CareLine → patient | Scheduled call in her language. Asks the WHO danger-sign questions, sends the answers to the rule engine, says what it decides, reminds her of her next visit. |
| **Family alert** | CareLine → emergency contact | After a red result: tells the husband, guardian or community health worker to take her to the clinic now. |
| **Emergency line** | Caller → CareLine | Answers at once, finds out what's wrong and where they are, raises the alert. Works for unregistered callers too. |

```
 phone ──SIP── LiveKit ── careline agent (Gemini Live: Pidgin, English, Yoruba, Hausa, Igbo)
                               │  tools: record_symptoms / record_location / save_call_summary / end_call
                               ▼
                         CallController ── Backend ──► CareLine backend rules engine (decides green/amber/red, sends alerts)
                                                    └► Dashboard (call reports, map, transcripts)
```

**The AI talks and extracts symptoms. Code decides urgency.** The agent never scores danger
itself; it says what the rule engine tells it to (`controller.py` writes that instruction, so it
only ever claims alerts that were really sent).

## Quick start (no keys needed)

```bash
cd voice-agent
uv sync
uv run pytest            # 22 tests
uv run careline-sim      # the demo scenarios through the real pipeline, AI turns scripted
```

## With a Gemini key: test the conversation in text

Put `GOOGLE_API_KEY` in `.env` (copy `.env.example`), then:

```bash
uv run careline-chat checkin --patient p_amaka         # Pidgin antenatal check-in
uv run careline-chat checkin --patient p_hauwa         # Pidgin postnatal check-in
uv run careline-chat emergency --phone +2348000000005  # emergency line, registered caller
uv run careline-chat emergency --phone +2348099999999  # emergency line, unknown caller
```

Same prompts and tools as the phone calls, with a text model. Good for testing scripts with
native speakers fast.

## With LiveKit too: talk to it by voice

Add `LIVEKIT_URL`, `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET`, then:

```bash
CARELINE_TEST_CALL=checkin:p_amaka uv run python -m careline_voice.worker console
```

## Real phone calls

We use **Twilio Elastic SIP Trunking** with a US number for the hackathon (reliable, instant sign-up, tested
by LiveKit; calls to Nigerian mobiles about $0.23/min). Any LiveKit-supported SIP provider works the same way.

1. **Twilio** (console.twilio.com): upgrade the account (a trial plays a "trial account" message and can only
   ring verified numbers). Buy a voice-capable US number.
2. **Allow calls to Nigeria:** Voice > Settings > Geo permissions > tick Nigeria (Africa is off by default).
3. **Elastic SIP Trunking > Trunks > Create:**
   - Termination: pick a URI such as `careline.pstn.twilio.com`; add a Credential List (username + password).
   - Origination: add your LiveKit SIP URI (LiveKit Cloud > Settings > Project), e.g. `sip:xxxx.sip.livekit.cloud`.
   - Numbers: attach the number you bought.
4. Fill `CARELINE_PHONE_NUMBER`, `SIP_TERMINATION_URI`, `SIP_USERNAME`, `SIP_PASSWORD` and the `LIVEKIT_*`
   values in `.env`, then run `uv run careline-phone setup` and paste the printed `SIP_OUTBOUND_TRUNK_ID` into `.env`.
   (`uv run careline-phone status` lists what exists.)
5. Run the worker: `uv run python -m careline_voice.worker dev`.
6. With the backend: set `CARELINE_TELEPHONY=livekit` and the `CARELINE_LIVEKIT_*` values in `backend/.env`,
   register a test patient with **your own phone number**, and press **Call now**. Your phone rings.
   Calling the CareLine number reaches the emergency line.
   Without the backend: put your number in `data/demo_patients.json` and run `uv run careline-call checkin --patient p_amaka`.

In local mode a red result automatically rings the emergency contact (`CARELINE_AUTO_FAMILY_CALL=1`).

## Connecting to the rest of CareLine

The real system is the Python backend in [`../backend`](../backend/README.md): it schedules calls,
runs the rules engine, raises alerts and keeps the record. Set `CARELINE_BACKEND=http`,
`CARELINE_API_URL` and `CARELINE_API_KEY` (the backend's voice service token). The backend places
calls by dispatching this agent with only a call id; the agent fetches everything else.
Endpoints and shapes: [`contracts/CONTRACT.md`](contracts/CONTRACT.md).

Without a phone, talk to the agent about a call the backend created:
`uv run careline-chat checkin --call-id <id>` (text) or
`CARELINE_TEST_CALL=call:<id> uv run python -m careline_voice.worker console` (microphone).

`triage_stub.py` is only for local mode (no backend). It's a placeholder and deliberately cautious.

## Files

| File | What it is |
|---|---|
| `src/careline_voice/prompts.py` | Call scripts per call type and language, safety rules |
| `src/careline_voice/agent.py` | The LiveKit agent and its tools |
| `src/careline_voice/worker.py` | Entry point for every call: outbound dialling, inbound emergency line |
| `src/careline_voice/controller.py` | What the tools do; fail-safe behaviour; call report |
| `src/careline_voice/backend.py` | HTTP client for the team backend, plus the offline local backend |
| `src/careline_voice/location.py` | Matches "where you dey" against the registered address and landmark |
| `src/careline_voice/schema.py` | Symptom codes and data shapes shared with the backend |
| `src/careline_voice/triage_stub.py` | Placeholder rule engine (local mode only) |
| `src/careline_voice/dispatch.py` | Place an outbound call |
| `src/careline_voice/simulate.py` / `chat.py` | Offline simulator / text chat with Gemini |
| `data/demo_patients.json` | Made-up demo patients |
