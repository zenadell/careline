# CareLine: voice and calls layer

Role 1 of the team plan: the AI health worker on the phone. One LiveKit agent
(`careline`) running Gemini Live handles three kinds of call:

| Call | Direction | What happens |
|---|---|---|
| **Check-in** | CareLine → patient | Scheduled call in her language. Asks the WHO danger-sign questions, sends the answers to the rule engine, says what it decides, reminds her of her next visit. |
| **Family alert** | CareLine → emergency contact | She has a danger sign and cannot come by herself: tells the husband or guardian what is wrong and which hospital to take her to, and asks if they are going now. If not, the nurses take charge. |
| **Emergency line** | Caller → CareLine | Answers at once, finds out what's wrong and where they are, raises the alert. Works for unregistered callers too. |

```
 phone ──SIP── LiveKit ── careline agent (Gemini Live: Pidgin, English, Yoruba, Hausa, Igbo)
                               │  tools: record_symptoms / record_location / get_help / finish_call
                               ▼
                         CallController ── Backend ──► CareLine backend rules engine (decides green/amber/red, sends alerts)
                                                    └► Dashboard (call reports, map, transcripts)
```

**The AI talks and extracts symptoms. Code decides urgency.** The agent never scores danger
itself; it says what the rule engine tells it to (`controller.py` writes that instruction, so it
only ever claims alerts that were really sent).

**It asks before it decides.** "My eyes are a bit blurry" is not yet a reason to send anybody to a hospital. For a headache, blurry
eyes, swelling and belly pain the rule engine first wants to know how strong it is, if it is there now and since when
(`ask_first`). What cannot wait (bleeding, fits, fainting, no breath, a sick newborn) is decided at once.

**It finishes what it says.** What the code has to tell the AI during a call waits for the AI's next turn (`controller.news`), and
never breaks into a sentence. When the caller talks over it, it answers them, then picks up what they have not heard.

## Quick start (no keys needed)

```bash
cd voice-agent
uv sync
uv run pytest
uv run careline-sim      # the demo scenarios through the real pipeline, AI turns scripted
```

## With a Gemini key: test the conversation in text

Put `GOOGLE_API_KEY` in `.env` (copy `.env.example`). Voice calls use that account's credit: when it is used up the AI
cannot talk, and the call log says so. Then:

```bash
uv run careline-chat checkin --patient p_amaka         # Pidgin antenatal check-in
uv run careline-chat checkin --patient p_hauwa         # Pidgin postnatal check-in
uv run careline-chat emergency --phone +2348000000005  # emergency line, registered caller
uv run careline-chat emergency --phone +2348099999999  # emergency line, unknown caller
```

Same prompts and tools as the phone calls, with a text model. Good for testing scripts with
native speakers fast.

## Which Gemini model

`gemini-live-1` with **minimal** thinking (`GEMINI_THINKING`). With a free Google key and more thinking it only says "let me
write that down", again and again, and never calls the tool. If the AI still does not hand over an answer, the code reads it
from the conversation and saves it (`notes.py`); the rules engine decides as always. `gemini-live-duplex-1` is not an option: it is built
for English and does not support phone (SIP) audio.

## Which voice

Each clinic chooses on its **Team & Settings** page, where both voices can be listened to. A platform admin can choose for
any clinic under **Facilities**. It counts from the next call.

| Choice | Voice id in Google's library | How she sounds |
|---|---|---|
| Voice 1 | `en-ke-podcaster-1` | Warm and lively, East African woman |
| Voice 2 | `en-za-csagent-7` | Calm and friendly, South African woman |

The library has no Nigerian voice, so `language="en-NG"` and the script ask for the accent. `CARELINE_VOICE` in `.env` only
counts when the backend names no voice. If Google refuses a voice, the call goes on with `CARELINE_SPARE_VOICE`.

## Why she does not sound like a machine

- **She reacts before she asks.** The script in `prompts.py` has her laugh, tease and say "Yay!" or "Eiya", with good and bad
  answers side by side. When there is pain, fear or a danger sign she is soft and serious at once, and the two emergency calls
  have no jokes at all. The model says such example lines word for word, so every call gets other ones, picked at random.
- **The line is alive.** `sounds.py` plays a quiet clinic behind her, and typing while she writes something down. Voices in the
  background are heard on check-ins only and stop when a danger sign is found. `CARELINE_BACKGROUND_SOUND=0` turns it all off.
- **Small human sounds.** Now and then she takes a breath, clears her throat, sniffs or coughs before a sentence. These are short
  recordings of the same voice in `sounds/<voice id>/<kind>-<n>.wav` (kinds `breath`, `throat`, `sniff`, `cough`, and `moment`: "One moment." for a very slow line; 24 kHz, mono,
  16 bit). A kind without a file is left out. At most two of the bigger ones in a call, and never right after a caller spoke of pain.
  They were made once with Google's speech model (`gemini-3.8-flash-tts`, sound tags like `<throat-clearing>` and `<cough>` between
  short sentences) and cut out; the breaths come from the voice samples.
- **No "mm-hm" while a caller talks.** It would sound human, but after "Can I take this medicine?" it is a yes.
- **She stays honest.** Asked who she is, or whether she is a real person, she says she is an AI assistant.

## She knows what day it is

`clock.py` works out the hour, the season and what is being celebrated (public holidays, Easter, Mothering Sunday, Sallah, the mother's
birthday, the day her baby turns one month) and hands it to the AI as facts. On Christmas night at one she says "Happy Christmas! But it's
past one at night, and you're still awake! What is keeping you up?", and stays with the answer before any other question. If she forgets the
wish, the code reminds her before the goodbye. After a danger sign nobody is wished anything. Sallah depends on the moon: add the dates of
each new year to `SALLAH`.

## How a call is kept natural

What the AI must do on the phone is in `prompts.py`. Because a voice model does not always follow its script, code
backs up each rule that matters:

| On the phone | What the code does |
|---|---|
| Nobody should wait in silence | `call_flow.py`: if the AI stops without asking anything, or does not answer, it is told to go on within seconds |
| She says "hello?" as she picks up, before her browser is connected to our sound. LiveKit 1.9.6 then never plays a single word, while the captions go on | `worker.py` says nothing before she can hear it (`until_she_can_hear`), and opens the microphone with our first sound. If her voice is ever made but not played, the log says so |
| A short "hello" is not noticed by the AI | At the start of a call it is told to answer after 2 seconds. Every silence of 3 seconds or more after the caller spoke is in the call log as `SILENCE` |
| The AI service can freeze in the middle of a sentence, or its voice gets stuck and repeats itself | `call_flow.py` notices the freeze, `voice_check.py` hears the stuck voice (an old sound under new words). At once a fresh AI takes over the same call: it knows what was said and repeats any advice that broke off. It needs about 3 seconds, and she coughs in between |
| On a slow internet line her sound arrives in bits ("Now, let... me ask, a... re your ey... es clear") | `steady_voice.py` keeps every bit until it can be said without a hole: a phrase on a good line, a whole sentence on a slow one. Is the next sentence late, she is heard typing until it is here. The caller's browser also keeps a little more sound in hand whenever pieces come too late (`steadySound`) |
| The AI starts a new sentence while she is still saying the one before. LiveKit then cuts the first one in the middle | `steady_voice.py`: she always finishes the sentence, takes a breath, and only then says the next one or types. Only the caller's own voice stops her, and then after a whole phrase |
| Somebody interrupts her, and the AI does not notice (a phone makes the caller quieter while she speaks) | `steady_voice.py`: our own detector is enough. Whoever speaks over her for 0.7 seconds gets the word; "mm-hm" does not stop her. She answers, then goes on with what they have not heard. A noise stopped her? She goes on, and is harder to stop from then on. The call log shows every time (`SPOKE OVER HER`) |
| She asks something and says goodbye in the same breath, or the result of a tool makes her talk over the answer | `agent.py`: with a question open, `finish_call` is not accepted, and what a tool result says waits until they have answered. The nurses are alerted at once all the same |
| She has to go: "call me back in 5 minutes" | `controller.py` saves what she has said and closes the call in one step, with one goodbye. The backend books that call for real, and the next call does not ask everything again |
| A promise to record something must be kept | If the AI says "one moment" and no tool call follows, it is told to make it, so a danger sign still reaches the rules engine |
| Google refuses the voice, or drops the connection | A fresh AI goes on with the same call; if nothing had been heard yet, it uses the spare voice |
| She stops to think in the middle of a sentence | The AI waits for 0.9 seconds of silence before it answers (`worker.py`) |
| No robotic disclaimers | The model likes to add "this is not medical advice" to health talk. `agent.py` cuts it off before it is heard |
| A caller goes quiet | Asks "Hello? Can you hear me?", repeats the question, then says it will call back and hangs up (the emergency line keeps trying much longer) |
| No question is skipped | `controller.py`: no advice and no goodbye until every check-in question has an answer. A danger sign never waits |
| She is not at home | The backend finds the nearest hospital on CareLine; she and her husband are sent there, and it gets her details |
| A danger sign must end in help, not in a phone number | `controller.py`: after red the AI must ask if she can come by herself and call `get_help`. Until that is settled the call cannot be finished. It claims "I am calling your husband" only when the backend does it |
| **She is never alone in danger** | After red there is no goodbye, no "they will call you" and no "find a driver" until a nurse is on the line or somebody has said yes: `agent.py` takes such a sentence out before she hears it, and `controller.py` refuses `finish_call`. While she waits she is looked after with one small step at a time (`while_waiting.py`), hears only what is really happening, and is asked if she can still hear. When a nurse joins the call the AI says who it is and leaves within 9 seconds; if the nurse's line breaks before that, it stays |
| One goodbye, then hang up | It says goodbye and calls `finish_call` in one turn. If it forgets either, `call_flow.py` does it; anything it says after the goodbye is muted |
| Never reads code aloud | Now and then the model speaks its tool call as text. `agent.py` cuts it off and has the call made properly; after the goodbye the code saves the call itself |
| Never "all is well" too early | Cut off when it comes before the rules engine has decided |
| Her language, not the one on her file | `speaks_english()` works it out from what she says, mostly from her first real answer. A Pidgin sentence to an English speaker is taken out before it is heard, and the AI says it again in English |
| "Ah, dizzy? Eiya, sorry." is no question, but it has a question mark | `asks()` tells a word that is only repeated from a question that waits for an answer. Without a question, the AI is told to go on after 3 seconds |
| She talks to someone else in the room | The AI says "No problem, take your time" and waits |

## Read what happened on a call

Set `CARELINE_CALL_LOGS=1` in `.env` and restart the worker. Each call is written to `runs/calls/` while it happens: what the AI
heard, what it said, how long it took to answer, what it triggered, what the rules engine decided, and when the code had
to step in. It ends with automatic checks (dead air, slow answers, repeated lines, skipped questions, goodbye, how often she
laughed and reacted, and whether she ever laughed at pain or danger).

```bash
uv run careline-log          # the last call
uv run careline-log --list   # all calls, and which failed a check
```

These files are plain text: testing only, never with real patients. The clinic's **Calls** page always shows the
conversation with times and the rules engine's decisions (encrypted in the backend).

## With LiveKit too: talk to it by voice

Easiest: **Answer and talk** in the backend's test console (see `../backend/README.md`). Without the backend:

Add `LIVEKIT_URL`, `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET`, then:

```bash
CARELINE_TEST_CALL=checkin:p_amaka uv run python -m careline_voice.worker console
```

## Real phone calls

**The free way, only for calls that come in.** Every LiveKit plan includes one US number; the free plan has 50 minutes a month of incoming
calls. `lk number search --country-code US`, `lk number purchase --numbers +1…`, then `uv run careline-phone setup --incoming` and the two
settings it prints. She rings the number from any phone, without internet, and CareLine answers. CareLine itself keeps ringing her on her own page.

**Only calls that go out, prepaid.** Any calling account with a login and password works (Zadarma for example: about $0.10 a minute to
Nigerian mobiles, and the phones that are rung need not be confirmed anywhere). Put `SIP_TERMINATION_URI` (`sip.zadarma.com`), `SIP_USERNAME` and
`SIP_PASSWORD` into `.env`, then `uv run careline-phone setup --outgoing`. `uv run careline-phone ring +234…` rings one phone without the AI, to see
whether the line reaches it. It works beside the free number above.

**Both ways, paid.** We use **Twilio Elastic SIP Trunking** with a US number for the hackathon (reliable, instant sign-up, tested
by LiveKit; calls to Nigerian mobiles about $0.23/min). Any LiveKit-supported SIP provider works the same way.

1. **Twilio** (console.twilio.com): upgrade the account (a trial plays a "trial account" message and can only
   ring verified numbers). Buy a voice-capable US number.
2. **Allow calls to Nigeria:** Voice > Settings > Geo permissions > tick Nigeria (Africa is off by default).
3. **Elastic SIP Trunking > Trunks > Create:**
   - Termination: pick a URI such as `careline.pstn.twilio.com`; add a Credential List (username + password).
   - Origination: add your LiveKit SIP URI (LiveKit Cloud > Settings > Project), e.g. `sip:xxxx.sip.livekit.cloud`.
   - Numbers: attach the number you bought.
4. Fill `CARELINE_PHONE_NUMBER`, `SIP_TERMINATION_URI`, `SIP_USERNAME` and `SIP_PASSWORD` in `.env`, then run
   `uv run careline-phone setup`. It makes the phone line in LiveKit and sends every call to the number to the agent on LiveKit's
   server (`--here`: to the one on this computer). Run it again after a change. `uv run careline-phone status` lists what exists.
5. In `backend/.env` set `CARELINE_TELEPHONY=livekit` and `CARELINE_PHONE_NUMBER`, and restart the backend.
6. Register a test patient with **your own phone number**.
   - **CareLine calls her:** press **Call now**. Your phone rings.
   - **She calls CareLine:** ring the number from your phone. CareLine knows who you are by your number, and the clinic sees the
     call and its report. The backend looks for such calls every 1.5 seconds (`backend/app/services/reception.py`), so it needs no
     public address. The free LiveKit plan switches the agent off between calls: the first call may ring for up to 20 seconds, so
     press **Wake her up** on the Call settings page before a demo.
   Without the backend: put your number in `data/demo_patients.json` and run `uv run careline-call checkin --patient p_amaka`.

In local mode a red result automatically rings the emergency contact (`CARELINE_AUTO_FAMILY_CALL=1`).

## Running her on LiveKit's server

Then her side of the call has strong, steady internet, also when the clinic's or the laptop's is weak. Your backend can stay
on your laptop: nothing on it is opened to the internet (how: [`contracts/CONTRACT.md`](contracts/CONTRACT.md), section 3).

1. `brew install livekit-cli`, once.
2. `./deploy.sh`. It uploads the code, the sounds and one secret, `GOOGLE_API_KEY`, to the LiveKit project in `.env`. Do this
   again after every change to the code, the sounds or the Google key. It takes about 5 minutes.
3. In the admin portal, **Call settings > Where she runs > LiveKit's server**. **This computer** is the spare: it needs
   `uv run python -m careline_voice.worker dev`.

Never run `lk agent deploy` in this folder yourself: it uploads everything in `.env` as secrets. `deploy.sh` does not.

Good to know:

- The free plan gives 1,000 minutes a month, 5 calls at once and one version at a time. Between calls she sleeps. The backend
  wakes her when a nurse opens a patient. A call that a nurse starts, and a call to the family, rings at once all the same: whoever
  picks up before she is there hears music. Before a demo, **Wake her up** on the Call settings page makes sure of it.
- She runs in the US (`us-east`). Google does not offer its free Gemini key in Europe.
- Status and live log: `lk agent status` and `lk agent logs`, with the three `LIVEKIT_*` values and `LIVEKIT_LEGACY_AUTH=1` set.
- The server forgets everything after a call. The report goes to the backend, and so does the readable log when
  `CARELINE_CALL_LOG_DIR` is set there (testing only), so `uv run careline-log` works as before.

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
| `src/careline_voice/call_flow.py` | Listens for silence: keeps the call moving, checks on a quiet caller, hangs up |
| `src/careline_voice/steady_voice.py` | Her voice on its way to the caller: whole sentences, also on a slow line |
| `src/careline_voice/sounds.py` | What is heard besides the words: the clinic, typing, a breath or a cough |
| `src/careline_voice/voice_check.py` | Hears when the AI's voice gets stuck |
| `src/careline_voice/call_log.py` | Readable record of each call, with automatic checks |
| `src/careline_voice/worker.py` | Entry point for every call: outbound dialling, inbound emergency line |
| `src/careline_voice/controller.py` | What the tools do; fail-safe behaviour; call report |
| `src/careline_voice/backend.py` | HTTP client for the team backend, plus the offline local backend |
| `src/careline_voice/private_line.py` | Reaches a backend without a public address, from LiveKit's server |
| `Dockerfile`, `deploy.sh`, `livekit.toml` | Running her on LiveKit's server |
| `src/careline_voice/location.py` | Matches "where you dey" against the registered address and landmark |
| `src/careline_voice/schema.py` | Symptom codes and data shapes shared with the backend |
| `src/careline_voice/triage_stub.py` | Placeholder rule engine (local mode only) |
| `src/careline_voice/dispatch.py` | Place an outbound call |
| `src/careline_voice/simulate.py` / `chat.py` | Offline simulator / text chat with Gemini |
| `data/demo_patients.json` | Made-up demo patients |
| `sounds/` | The small human sounds, one folder per voice |
