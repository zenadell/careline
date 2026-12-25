# Putting CareLine online

Four parts. Only the website can be reached from the internet.

| Part | Where | Notes |
|---|---|---|
| Voice agent | LiveKit's server | `voice-agent/deploy.sh`. It has no address: it talks to the backend over a private line |
| Backend | Railway service `backend` | `backend/Dockerfile`. One copy only, and it must not sleep: it starts the scheduled calls |
| Database | Railway Postgres, named `Postgres` | The backend makes its own two restricted roles in it at the first start |
| Website | Railway service `website` | Next.js. Passes `/api` on to the backend |

## Steps

1. `cd backend && uv run python scripts/live-settings.py` makes `backend/.env.live`: new keys, new passwords, and the LiveKit and
   Twilio values from `.env`. It is never committed. **Keep a safe copy: without `CARELINE_DATA_KEYS` the patient records cannot be
   read again.**
2. Railway: a new project with a Postgres database and two empty services, `backend` and `website`.
3. `backend`: all lines of `backend/.env.live` as variables, then upload the folder `backend/`. No public address.
4. `website`: the variable `CARELINE_API_URL=http://backend.railway.internal:8000` **before** the upload (it is built in), then upload
   the folder `frontend/`, then make a public address for it.
5. Open the address. The demo nurse signs in with `CARELINE_DEMO_PASSWORD` from `.env.live`; Amaka signs in with
   `CARELINE_DEMO_CODE` from the same file. For yourself: `python -m app.cli create-admin --email … --name …` in the backend's shell.

Live since 24 December 2026: https://website-production-c69b4d8d.up.railway.app (Railway project `careline`, Amsterdam).

## A new version

Upload only what is committed, never the working folder: it holds the keys.

```bash
mkdir -p /tmp/careline-live && git archive HEAD backend frontend | tar -x -C /tmp/careline-live && cd /tmp/careline-live
railway link --project careline
railway up ./backend --path-as-root --service backend --ci
railway up ./frontend --path-as-root --service website --ci
```

A new backend interrupts nothing for long: it goes back into the calls that are running. The voice agent has its own `voice-agent/deploy.sh`.
Set a secret with `railway variable set NAME --stdin --service backend`, so that it does not end up in the shell's history.

`CARELINE_ENV=prod` refuses to start with a development key, a test console, plain-text call logs or cookies without https.

## SMS codes (needed for real mothers)

A mother makes her account and signs in with a code sent to her phone. One of these services sends it:

- **Our own iPhone** sends to every number, with no company and no sign-up. A Mac passes each code to its owner's iPhone, which sends it as a
  normal SMS (the mother sees that number). Set `CARELINE_SMS_PHONE_TOKEN` on the server, keep the same value in `backend/.env.live` on the
  Mac, and double-click `backend/scripts/Send codes from my iPhone.command`. It works while that window is open. The iPhone needs
  Settings > Apps > Messages > Text Message Forwarding turned on for the Mac.
- **An Android phone with a SIM** sends to every number without any computer, so it covers day and night. Install the free, open-source app
  SMS Gateway (github.com/capcom6/android-sms-gateway/releases), switch on "Cloud Server", tap "Start Service", and put the user name and
  password it shows into `CARELINE_ANDROID_SMS_USER` and `CARELINE_ANDROID_SMS_PASSWORD`. No account or card. The phone stays plugged in and
  online. The text passes through sms-gate.app. Not tried with a real phone yet.
- **Message Central VerifyNow** (console.messagecentral.com) sends to every number day and night and needs no approved sender name. It has
  not been tried with a real account yet. New accounts get free test credits. One value connects it: `CARELINE_VERIFYNOW_TOKEN`, from Developer Guide > API Credentials.
- **Twilio Verify** is used when the others are not there or do not take the message. Three values: Account SID, Auth Token, and the Verify
  Service SID (`VA…`). A free trial sends 40 codes, **only to numbers confirmed at Twilio**; for everybody the account must be upgraded.

Her family needs no code: she sends them a link from her own phone.

`CARELINE_SITE_URL` is the address of the website. A phone that has said yes is rung also while its CareLine page is closed (on an
iPhone only after CareLine was added to the Home Screen, iOS 16.4 or newer), and the browser makers' push services want to know who is sending.

`CARELINE_SMS_CODES_PER_DAY` (200) stops sending when somebody tries to run up the bill. The made-up demo numbers
(+234 800 000 0xxx) never get an SMS: they open with `CARELINE_DEMO_CODE`.

## A phone line (optional)

Needs a number of your own and a SIP trunk, so an upgraded Twilio account or another provider. Then `careline-phone setup` (see
`voice-agent/README.md`), and in the backend `CARELINE_TELEPHONY=livekit` and `CARELINE_PHONE_NUMBER`. Only one backend at a time may have
`CARELINE_TELEPHONY=livekit`: it answers the calls to that number. The demo patients still answer on their own page.
