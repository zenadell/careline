# CareLine API: guide for the frontend

Base path `/api/v1`. JSON everywhere. Interactive docs with every field: `http://127.0.0.1:8000/docs`
(development only). A working reference client is the test console:
[`app/static/app.js`](app/static/app.js). Every screen there calls these endpoints.

## How auth works (read this first)

- **Cookies, not tokens.** `POST /auth/login` sets two cookies:
  - `careline_session`: httpOnly, Secure, SameSite=Strict. JavaScript cannot read it, and that is on purpose.
  - `careline_csrf`: readable by JavaScript.
- **Every POST/PATCH must send the header `X-CSRF-Token: <value of the careline_csrf cookie>`.** Without it you get 403.
- **Use the same origin.** SameSite=Strict cookies only flow when the browser sees one site.
  In Next.js, proxy the API through your own origin:
  ```js
  // next.config.js
  async rewrites() { return [{ source: "/api/:path*", destination: "http://127.0.0.1:8000/api/:path*" }]; }
  ```
  Then call `fetch("/api/v1/...", { credentials: "same-origin" })`. Don't call port 8000 directly from the browser.
- **Secure cookies** work on `http://localhost` in development. In production, serve over HTTPS.
- **Status codes:** 401 means signed out or session expired (go to the login page), 403 means not allowed or MFA/password
  change still pending, 404 also covers "belongs to another hospital", 409 means a state conflict (e.g. no consent),
  422 means validation failed (`errors: [{field, message}]`, the input is never echoed back), 429 means rate limited or locked.

### Sign-in flow

```
POST /auth/login {email, password, portal: "hospital" | "admin"}
  → {mfa_required, mfa_setup_required, must_change_password}
if mfa_setup_required: POST /auth/mfa/setup → {secret, otpauth_uri}   (show as QR code)
                       POST /auth/mfa/enable {code}
if mfa_required:       POST /auth/mfa/verify {code}
if must_change_password: POST /auth/password {current_password, new_password}
GET /auth/me → {portal, mfa_verified, user, hospital_id, role, facilities}   (permissions: GET /hospital/reference)
POST /auth/logout
```

Admins always need MFA. Staff accounts created by a facility admin get a temporary password and must change it first.
Sessions expire after 30 minutes idle or 12 hours.

## Hospital portal: `/api/v1/hospital/...`

The hospital is always taken from the session, never from the URL. Roles: `hospital_admin`, `clinician`, `nurse`,
`viewer` (read-only). `GET /reference` returns the signed-in user's `permissions`, the symptom codes and the resolution
actions, so you can hide buttons the user can't use.

| Screen | Endpoints |
|---|---|
| Dashboard | `GET /dashboard` |
| Patient directory | `GET /patients?q=` (name, hospital number or phone; phones come back masked) |
| Register patient | `POST /patients` (pregnancy, LMP, emergency contact, consent; returns EDD, weeks and scheduled calls) |
| Patient profile and timeline | `GET /patients/{id}`, `PATCH /patients/{id}` |
| Consent | `POST /patients/{id}/consents {consent_type, granted}` (withdrawing automated_calls cancels pending calls) |
| Delivery | `POST /patients/{id}/delivery {delivery_date}` (switches to postnatal checks) |
| Appointments | `GET /appointments?from=&to=&status=`, `PATCH /appointments/{id} {date?, time?, status?: attended\|missed}` (moving a visit moves its reminder call) |
| Follow-ups | `GET /follow-ups?status=` (one status, or several separated by commas: `scheduled,dispatching,in_progress`), `POST /patients/{id}/follow-ups {scheduled_at, reason?, assigned_to?}`, `POST /follow-ups/{id}/cancel` |
| Call now | `POST /patients/{id}/call-now` (rings at once) |
| Call history and summary | `GET /calls`, `GET /calls/{id}` (transcript, symptoms, rules-engine result; `getting_ready: true` while the voice agent wakes up on its server and her phone does not ring yet) |
| Alert centre | `GET /alerts?status=active\|resolved\|all` (red first, oldest first) |
| Alert review | `GET /alerts/{id}`, `POST /alerts/{id}/notes {text}` (progress notes, cannot be edited or deleted), `POST /alerts/{id}/acknowledge`, `POST /alerts/{id}/assign {user_id}`, `POST /alerts/{id}/resolve {action, note}` |
| Reports | `GET /reports?days=` (rates are null when there is nothing to measure) |
| Settings | `GET /settings`, `PATCH /settings {checkin_time, languages, sms_escalation, phone, address, voice?, latitude?, longitude?}` (hospital_admin only to change; `voice` is who the mothers hear, `en-ke-podcaster-1` or `en-za-csagent-7`, and counts from the next call; the facility name is fixed at approval) |
| Staff | `GET /staff`, `POST /staff`, `PATCH /staff/{user_id}`, `POST /staff/{user_id}/reset-password` (a `temporary_password`, shown once; 409 for someone who also works at another facility) (hospital_admin only) |
| Audit | `GET /audit` (hospital_admin only) |

**Paging:** `/calls`, `/follow-ups` and `/alerts` accept `limit` and `offset`; the total is in the `X-Total-Count` header.

**The report of a call:** `GET /calls/{id}` and `GET /patients/{id}` (her last call; null if there is none) have `report`, put together
by code (`app/services/case_report.py`): `level` (`red|amber|green|undecided|none`), `title`, `why`, `summary`, `said` (as on an
alert), `denied`, `not_asked`, `to_do` (the nurse's next steps, from what has really happened), `done [{at, text}]`, `family
[{at, status, summary, words, phone}]`, `goes_to`, `location`, `alert_id`. For a call to her family it is the report of **her** call.
`GET /alerts/{id}` has `to_do`, `why` and `not_asked` too.

**Her phone and her sign-in:** `POST /patients/{id}/phone-checked` (the nurse rang the number and her phone rang;
`phone_checked_at` on the patient, cleared when the number changes) and `POST /patients/{id}/sign-in-code
{who: "patient" | "contact"}` → `{name, phone, code, page}`, shown once: the code for her or for her husband. No SMS needed.

**Getting her to a hospital:** a red alert also carries `can_go` (can she come by herself: true, false or null = not known
yet), `family` (`""`, `waiting`, `calling`, `coming`, `cannot`, `not_reached`, or `hospital` when the nearer hospital has
taken charge), `take_over_at` (set = nobody is bringing her, **the staff must act now**; these come first in the list) and
`go_to {name, address, phone, here}`. An alert with `source: "referral"` came from another facility because this one is
nearest to her: `from_facility` and `handover` hold what this hospital needs, and there is no patient record behind it.
The nearest hospital is worked out from the `latitude` and `longitude` in `/settings`.

`GET /alerts/{id}` also has what the person who receives her needs: `said [{code, sign, words, strong, still_there, since, sure}]`
(null = not known), `done [{at, text, call_id}]` (every step CareLine really took, with its time), `family_calls [{id, at, answered_at,
ended_at, status, summary, transcript}]` (what her family was told, and what they said) and `no_phone_line` (true while calls ring
on `/mother` and `/family` instead of on real phones).

**Callback requests:** an alert with `source: "callback_request"` was raised by the mother from her portal, not by a
call. Its `call_id`, and `call` and `assessment` on the detail, are `null`; her words are in `request_reason`.

**Unanswered calls** are rung again up to 3 times: check-ins after 2 hours (08:00 to 20:00 only), family alerts after 2 minutes, while the staff are already told to act.

Every alert carries `explanation` (plain-language reasons) and the rules version. Show it: the plan requires that
every alert explains itself. Never show green as "safe". The API words it as "no danger sign reported on this call".

## Admin portal: `/api/v1/admin/...`

`GET /stats` (de-identified counts only), `GET /hospitals`, `POST /hospitals/{id}/approve|suspend|reject|reinstate`,
`PATCH /hospitals/{id} {voice?, checkin_time?, languages?, sms_escalation?}` (how this clinic calls),
`GET /call-settings`, `PATCH /call-settings {automatic_calls?, ring_minutes?, tries?, retry_minutes?, clinic_sounds?,
small_sounds?, jokes?, agent_place?}` (how CareLine calls, for every clinic, from the next call on; `agent_place` is
`server` or `computer`), `POST /voice-agent/wake` (wakes the voice agent on LiveKit's server: `{seconds}`, up to 28),
`GET /users`, `POST /users/{id}/disable|enable|unlock`, `POST /users/{id}/reset-password` (a `temporary_password`, shown once),
`GET /services` (telephony, SMS, AI and scheduler health),
`GET /audit`, `GET /audit/verify` (checks the tamper-evident audit chain).
Admins have **no** endpoint that returns identifiable patient data.

Facility sign-up (public): `POST /api/v1/hospitals/register` creates a *pending* facility, which an admin must approve.

## Mother portal: `/api/v1/mother/...` (optional)

`POST /otp/request {phone}` (always 202, whether or not the number exists; `by_sms` says if a code was sent, otherwise she uses the one her clinic gave her; `dev_code` is only in the answer outside production, for a demo number), `POST /otp/verify {phone, code}`,
`GET /me` (her pregnancies, next visits, next call, calls in plain language, what to do in an emergency),
`POST /callback-request {reason?}` (raises an amber alert for staff), `GET /profile`, `PATCH /profile {language}` (she can
change only her call language; the clinic changes phone, address and emergency contact). She sees only records
registered to her own phone number, across hospitals.

Help, day or night: `POST /call/help` ("I need help now": opens an emergency call and gives the pass to join it),
`POST /call/where {latitude, longitude}` (only after she agreed to share it), `GET /help` (what CareLine is doing for her
right now: which hospital, whether her family is coming, whether a nurse has seen it).
Calls on her screen: `GET /call`, `POST /call/answer`, `POST /call/decline`.

## Family portal: `/api/v1/family/...`

`GET /call` also has `last` when nothing rings and the case is still open: `{at, about, picked_up, coming, told, rings_again, go_to}`.
`told` (what she told CareLine) is empty unless they picked up.

For her emergency contact (husband, mother, sister). The same sign-in with the number she gave: `POST /otp/request`,
`POST /otp/verify`, `POST /logout`; `GET /me` (who they are the contact for, nothing medical); `GET /call`,
`POST /call/answer`, `POST /call/decline`. Own cookies, so the clinic, the mother and the family can be open in one browser.

## Not for the frontend

- `/api/voice/*`: voice agent only (service token). See `../voice-agent/contracts/CONTRACT.md`.
- `/api/v1/dev/*`: test console only. Disabled in production.
