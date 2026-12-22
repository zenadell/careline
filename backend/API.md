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
| Follow-ups | `GET /follow-ups?status=`, `POST /patients/{id}/follow-ups {scheduled_at}`, `POST /follow-ups/{id}/cancel` |
| Call now | `POST /patients/{id}/call-now` (rings at once) |
| Call history and summary | `GET /calls`, `GET /calls/{id}` (transcript, symptoms, rules-engine result) |
| Alert centre | `GET /alerts?status=active\|resolved\|all` (red first, oldest first) |
| Alert review | `GET /alerts/{id}`, `POST /alerts/{id}/acknowledge`, `POST /alerts/{id}/assign {user_id}`, `POST /alerts/{id}/resolve {action, note}` |
| Staff | `GET /staff`, `POST /staff`, `PATCH /staff/{user_id}` (hospital_admin only) |
| Audit | `GET /audit` (hospital_admin only) |

Every alert carries `explanation` (plain-language reasons) and the rules version. Show it: the plan requires that
every alert explains itself. Never show green as "safe". The API words it as "no danger sign reported on this call".

## Admin portal: `/api/v1/admin/...`

`GET /stats` (de-identified counts only), `GET /hospitals`, `POST /hospitals/{id}/approve|suspend|reject|reinstate`,
`GET /users`, `POST /users/{id}/disable|enable|unlock`, `GET /services` (telephony, AI and scheduler health),
`GET /audit`, `GET /audit/verify` (checks the tamper-evident audit chain).
Admins have **no** endpoint that returns identifiable patient data.

Facility sign-up (public): `POST /api/v1/hospitals/register` creates a *pending* facility, which an admin must approve.

## Mother portal: `/api/v1/mother/...` (optional)

`POST /otp/request {phone}` (always 202, whether or not the number exists), `POST /otp/verify {phone, code}`,
`GET /me` (her pregnancies, next visits, calls in plain language, emergency guidance). She sees only records
registered to her own phone number, across hospitals.

## Not for the frontend

- `/api/voice/*`: voice agent only (service token). See `../voice-agent/contracts/CONTRACT.md`.
- `/api/v1/dev/*`: test console only. Disabled in production.
