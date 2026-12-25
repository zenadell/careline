# CareLine backend

Python (FastAPI + PostgreSQL) backend for CareLine: hospital, admin and mother portals; scheduler; rules engine;
alerts; audit; and the API the voice agent uses. Frontend guide: [API.md](API.md).
Voice agent contract: [../voice-agent/contracts/CONTRACT.md](../voice-agent/contracts/CONTRACT.md).

All data is fictional. Never put real patient data in a development database.

## Run it

Needs: Python 3.11+, [uv](https://docs.astral.sh/uv/), PostgreSQL 16 (`brew install postgresql@16`).

```bash
cd backend
cp .env.example .env              # development defaults
scripts/dev-db.sh start           # private Postgres on port 5433 (data in backend/.pgdata)
uv run alembic upgrade head       # tables, row-level security, grants
uv run python -m app.cli seed-demo
uv run uvicorn app.main:create_app --factory --port 8000
```

Open **http://localhost:8000/console**, the test console for every core feature. Demo accounts (password
`CareLine-Demo-2026!`): `nurse.abakpa@demo.careline.ng`, `admin.abakpa@demo.careline.ng`,
`nurse.bodija@demo.careline.ng` (a different hospital), `admin@demo.careline.ng` (platform admin, sets up MFA on
first sign-in), `nurse.nsukka@demo.careline.ng` (a hospital in another town, for the nearest-hospital story).
Mother: `/mother/login`, phone `08000000001`. Her husband: `/family/login`, phone `08000000002`. For these made-up numbers
the code is `CARELINE_DEMO_CODE` from `.env` (no SMS is sent). A real number gets its code by SMS. A new mother makes her own account
at `/mother/signup`; to try it without SMS, use a made-up number such as `08000000777`.

Demo flow: Patients → Amaka → **Call now** → Calls → **Answer with a form** → tick severe headache + blurred vision →
**Finish call** → Alert centre shows RED with the reasons → open it → Acknowledge → Resolve.

### What happens when a mother is in danger

CareLine is the emergency line; nobody is sent to another number. `app/services/help.py`:

0. A headache, blurry eyes, swelling or belly pain can be small. The rules engine first asks how strong it is, if it is there right now
   and since when (`ask_first`, at most 4 questions, 3 minutes). Nobody is alerted or rung before that. If she hangs up, it is decided
   with what is known, and what is not known counts as the worse. Bleeding, fits, fainting and the like wait for nothing.
1. The rules engine says red. Her clinic is alerted at once, and the agent asks: can you come by yourself now?
2. **Yes:** she is told which hospital. Her own if she is near it, otherwise the nearest one on CareLine (`places.py`): from
   where she says she is, else the position she shared, else her registered address.
   Nobody in danger travels alone: "yes" means that somebody is with her who can bring her now.
3. **A nurse, from the first second** (`app/services/nurse_wanted.py`): every open dashboard of her clinic rings, and the devices of its
   nurses that said "Yes, ring here", also while CareLine is closed there. **Talk to her now** puts the nurse on the running call; the
   AI says who it is and leaves. The first nurse gets her. No nurse after 35 seconds: the next nearest hospitals on CareLine, up to two,
   get her case and ring too. Her call broke off and nobody has her: it rings on, and the button calls her.
4. **No, she cannot:** CareLine rings her husband or guardian, says what is wrong and where to take her. If she never answers the
   question, this happens by itself after 3 minutes or when the call ends. She stays on the line and hears what really happens: that it
   rings, that he picked up, that he said yes. If she calls twice, he is rung once, about the newer call.
5. **He does not pick up (60 seconds) or cannot come:** the staff get "Take charge now" at the top of their alerts, and
   CareLine keeps ringing him until a nurse has the case, every 10 seconds while she waits on the line. If his CareLine page is closed and
   may not ring, nothing can be heard there: then she and the nurses are told so at once, and the nurses see his number.
   The AI stays with her all that time (`../voice-agent`, "never alone").
6. **Another hospital is nearer:** it gets the case with what she said, her age, weeks, language and phone numbers, and nothing else
   of her record. When it takes the case, her own clinic sees that.

**Before real patients use it, a clinician has to approve** the rules in `app/rules/` and what the AI tells a woman to do while she waits
(`../voice-agent/src/careline_voice/while_waiting.py`, with its sources).

It cannot send an ambulance, and it knows only hospitals that are on CareLine and have set where they are.

Other commands: `scripts/dev-db.sh stop|status|reset`, `uv run python -m app.cli create-admin`, `uv run pytest`.

### Talk to the AI over the internet (no phone line needed)

1. Put the `CARELINE_LIVEKIT_*` values in `.env` and keep `CARELINE_TELEPHONY=simulated`.
2. Choose where the voice agent runs, in the admin portal under **Call settings**:
   - **LiveKit's server** (upload it once with `../voice-agent/deploy.sh`): the best sound. This backend may stay on a laptop:
     it only dials out, and nothing on it is opened to the internet (`app/services/voice_line.py`).
   - **This computer**, the spare. In `../voice-agent`, with `GOOGLE_API_KEY` and `CARELINE_BACKEND=http` set:
     `uv run python -m careline_voice.worker dev`.
3. Run the frontend (`../frontend`). In one tab sign in as the clinic (`/login`), in another as the mother
   (`/mother/login`, phone `08000000001`). They are separate sign-ins, so both stay open in one browser.
4. Clinic: open Amaka → **Call now**. Mother: her screen rings → **Answer**, allow the microphone, and talk.
   When the call ends, the clinic sees the transcript, symptoms and alert.

The husband has his own screen: `/family/login`, phone `08000000002`. It rings when she has a danger sign and cannot come.
The mother can start the emergency call herself: **I need help now** on her home page.

It is the same agent, rules and alerts as a phone call; only the ringing differs. Once a phone line is
connected, the mother's own phone rings and her screen no longer does.

Nobody picked up? The call ends after the ringing time in **Call settings** and is tried again later. The same page pauses
all automatic calls; **Call now** and family alerts after a danger sign still ring.

### Real phone calls

Set `CARELINE_TELEPHONY=livekit` and the `CARELINE_LIVEKIT_*` values in `.env`, run the voice agent with
`CARELINE_BACKEND=http` (see `../voice-agent/README.md`), and **Call now** rings the patient's phone.

## Security model

| Control | How |
|---|---|
| Hospital isolation | PostgreSQL **row-level security** on every patient table. The app connects as a role that cannot bypass it, and each request sets its hospital in the transaction. A bug in an endpoint still cannot read another hospital's rows. Tested at the database and API level. |
| Least privilege | No DELETE on clinical records, calls, alerts or patients. Cross-tenant work (scheduler, voice lookup, admin stats) goes only through narrow `SECURITY DEFINER` functions. |
| Encryption at rest | Phone numbers, addresses, landmarks, transcripts, summaries, patients' words, MFA secrets: AES-256-GCM per field, keys from env with rotation (`CARELINE_DATA_KEYS`). Phones are found by HMAC blind index, never plaintext. |
| Passwords | Argon2id, 12+ characters with 3 character classes, lockout after 5 failures, rate-limited login, the same error for unknown users. |
| MFA | TOTP. Required for platform admins; available for all staff. |
| Sessions | Random opaque tokens (only a hash is stored), httpOnly + Secure + SameSite=Strict cookies, CSRF header, 30-minute idle and 12-hour absolute expiry, revocation on logout and password change. |
| Audit | Every sign-in, view of a patient record, change, call, alert and admin action. Hash-chained and append-only: the app can only append through a function that checks the chain, and `GET /admin/audit/verify` detects any edit. |
| Clinical safety | The AI only extracts symptom codes and confidence. A versioned, deterministic rules engine decides the level; low confidence goes to human review; red is never delayed; levels never go down; every alert explains itself; green never claims the patient is safe. |
| Consent | Recorded per type with who, when and how. No automated calls without consent; withdrawal cancels pending calls. |
| Hardening | Strict input validation (unknown fields rejected), 1 MB body limit, CSP/HSTS/no-store headers, generic 500s, no docs and no test console in production. Production refuses to start with any development secret. |

## Tests

`uv run pytest`: 128 tests against a real PostgreSQL test database (`careline_test`, rebuilt on each run). They
cover tenant isolation, encryption at rest, auth, lockout, MFA, CSRF, roles, audit tampering, the full demo
scenario, consent, delivery, admin approval, mother OTP, the voice API and the rules engine.

## Layout

```
app/main.py            app, security headers, error handling
app/security.py        sessions, CSRF, roles, MFA gate, rate limits
app/crypto.py          field encryption, blind index, password hashing
app/models.py          tables
app/rules/             rules engine (danger signs) and pregnancy dates
app/services/          clinical workflow, the report of a call, incoming phone calls, getting help, nearest hospital, sign-in codes, scheduler, telephony, private line to the voice agent, call settings, audit
app/api/               auth, hospital, admin, mother, family, voice, dev
app/static/            test console (vanilla JS, no inline scripts)
migrations/            schema, row-level security policies, grants, database functions
```
