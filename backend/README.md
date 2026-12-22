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
first sign-in). Mother portal: phone `08000000001`; the code is shown on screen in development.

Demo flow: Patients → Amaka → **Call now** → Calls → **Answer as patient** → tick severe headache + blurred vision →
**Finish call** → Alert centre shows RED with the reasons, a family call is queued → open it → Acknowledge → Resolve.

Other commands: `scripts/dev-db.sh stop|status|reset`, `uv run python -m app.cli create-admin`, `uv run pytest`.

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

`uv run pytest`: 67 tests against a real PostgreSQL test database (`careline_test`, rebuilt on each run). They
cover tenant isolation, encryption at rest, auth, lockout, MFA, CSRF, roles, audit tampering, the full demo
scenario, consent, delivery, admin approval, mother OTP, the voice API and the rules engine.

## Layout

```
app/main.py            app, security headers, error handling
app/security.py        sessions, CSRF, roles, MFA gate, rate limits
app/crypto.py          field encryption, blind index, password hashing
app/models.py          tables
app/rules/             rules engine (danger signs) and pregnancy dates
app/services/          clinical workflow, scheduler, telephony, audit
app/api/               auth, hospital, admin, mother, voice, dev
app/static/            test console (vanilla JS, no inline scripts)
migrations/            schema, row-level security policies, grants, database functions
```
