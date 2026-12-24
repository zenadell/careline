# What the frontend needs from the backend

> **Status, 22 Dec 2026: items 1 to 10 are built in the backend and connected to these screens.**
> Differences from the request:
> - Mothers can change only their call language (item 4). The clinic changes phone, address and emergency contact, because a changed number would send health calls to someone else.
> - The facility name cannot be changed in settings (item 5): the platform approved the facility under that name.
> - Patient lists return the town (`area`), not the full address.
> - An appointment's `time` is null until staff set one.
> - Since then, on the frontend: the assigned worker can be chosen when registering a patient and changed on her profile; calls, follow-ups and alerts have page buttons (20 per page, total from `X-Total-Count`).
> - Follow-up tabs use several statuses at once: `GET /follow-ups?status=scheduled,dispatching,in_progress` (item 11, built).
>
> **24 Dec 2026, getting help in an emergency (built in the backend and connected to these screens):**
> - No screen sends anybody to 112 any more: CareLine is the emergency line. The mother has **I need help now** (`HelpNow`, `/mother/call/help`) and sees live what is being done for her.
> - New family screen for her husband or guardian: `/family` and `/family/login`. It rings when she cannot come by herself.
> - Alerts show "Take charge now" when nobody is bringing her, which hospital she was sent to, and cases sent over by another facility.
> - Patient page: "Her Phone" (is the number confirmed?). Mothers make their own account at `/mother/signup` and sign in with an SMS code; the clinic never handles codes.
> - Settings: where the facility is, so CareLine can find the nearest one.
> - Alert page: what she said (how strong, still there, since when), every step CareLine took with its time, and what her family was told. It updates itself while her family is being called (`KeepFresh`).
> - Family page: after a call or a missed call it keeps showing who needs them, what she told CareLine (only if they picked up) and where to take her.
> - Calls, patient and alert pages show one full report of a call (`CaseReportCard`: what was found out, what to do now, her own words, what was not asked, her family, every step). Code puts it together in the backend (`report`); a chosen call stands above the list.
> - The ringing screens of the mother and her family ring out loud (`ringing.ts`, `RingSound`), also in a tab that is not in front. Before the first touch on a page a browser allows no sound; then the screen says so.
> - `next dev` can be opened from a phone on the same Wi-Fi **or hotspot** (`allowedDevOrigins`). Clinic pages work there. To answer a call on that phone the page must be https, because browsers give the microphone only to secure pages.
>
> The original request is kept below for reference.

The frontend is connected to every endpoint in `backend/API.md` that a screen uses.
This file lists what screens still need. Each item says which screen, what to add, and what the frontend does until then.

Priority: **P1** = a screen is empty or a button can't work. **P2** = the screen works but shows less than it could. **P3** = nice to have.

---

## P1 — Hospital portal

### 1. Facility-wide appointments list
**Screen:** Appointments (`/appointments`) and the "Upcoming Appointments" card on Overview.
**Now:** these show an empty state. Appointments exist only inside `GET /patients/{id}`, and calling that for every patient would write a `patient.viewed` audit row for each one.
**Please add:** `GET /api/v1/hospital/appointments?from=YYYY-MM-DD&to=YYYY-MM-DD&status=scheduled|attended|missed|cancelled`

```json
[{ "id": "uuid", "patient_id": "uuid", "patient_name": "Amaka Okafor", "hospital_number": "ABK/0001",
   "kind": "anc", "contact_number": 4, "gestational_week": 30, "date": "2026-12-29",
   "time": "10:00", "status": "scheduled", "reminder_status": "queued|sent|failed|none" }]
```

### 2. Reschedule / mark attended / mark missed
**Screen:** Appointments, the "Reschedule" button.
**Now:** shows "Rescheduling appointments is not available yet."
**Please add:** `PATCH /api/v1/hospital/appointments/{id}` with `{ "date": "YYYY-MM-DD", "time": "HH:MM"?, "status": "attended|missed|scheduled"? }`. It should move the linked check-in follow-up too.

---

## P1 — Mother portal

### 3. Request a nurse callback
**Screen:** Mother home and Support, the "Ask a nurse to call me" button.
**Now:** the button tells her the feature isn't available yet and links her clinic's phone number.
**Please add:** `POST /api/v1/mother/callback-request` (body optional: `{ "reason": "string" }`) → creates a follow-up task or an amber alert that staff see. Answer `{ "ok": true, "expected_within_minutes": 30 }`. Rate-limit it per mother.

### 4. Mother's own profile (read, and change what she may change)
**Screen:** Mother "About me" (`/mother/my-info`).
**Now:** shows only her first name, plus "call your clinic to change your details".
**Please add:**
- `GET /api/v1/mother/profile` → `{ "full_name", "phone" (masked is fine), "language", "address", "landmark", "emergency_contact": { "name", "relationship", "phone" } }`
- `PATCH /api/v1/mother/profile` → at least `language`. If staff should approve changes to phone and address, return `{ "pending_review": true }`.

---

## P2 — Fields to add to existing responses

| Endpoint | Field | Used for |
|---|---|---|
| `GET /mother/me` → `records[]` | `next_call_at` (ISO datetime of the next scheduled check-in) | "Upcoming CareLine call" card on mother home (now says "Your clinic will call you") |
| `GET /mother/me` | `careline_phone` (the hotline number) | "Call CareLine now" on Support (now falls back to the clinic phone) |
| `GET /mother/me` → `records[].upcoming_appointments[]` | `time` | Next-checkup bar on mother home |
| `GET /mother/me` → `records[].pregnancies[]` | `lmp` or `days` (days since LMP) | Exact "32 weeks + 1 day" (now worked out from EDD) |
| `GET /hospital/patients` (list) | `date_of_birth` or `age`, `address`, `assigned_to` (user id) | Age, location and assigned worker columns, worker filter |
| `GET /hospital/patients` (list) | `next_follow_up_at`, `open_alert` (bool) | Now computed by also loading `/follow-ups` and `/alerts` |
| `GET /hospital/patients/{id}` | `assigned_to` | "Assigned healthcare worker" on the patient profile |
| `GET /hospital/calls` (list) | `duration_seconds`, `language` | Call log columns (duration is now worked out from `started_at`/`ended_at`) |
| `GET /hospital/follow-ups` | `hospital_number`, `assigned_to` | Follow-up queue (assigned staff column) |
| `GET /hospital/alerts` (list) | `hospital_number`, `matched_rules` | Alert cards (now looked up from the patient list) |

---

## P2 — Hospital portal

### 5. Facility settings
**Screen:** Settings → "Facility Profile & Voice Config".
**Now:** read-only. It shows the facility name and the backend's current defaults (check-in at 10:00 WAT, 5 languages, SMS escalation on).
**Please add:** `GET` and `PATCH /api/v1/hospital/settings` → `{ "name", "checkin_time": "10:00", "languages": ["pcm","en",...], "sms_escalation": true, "phone", "address" }` (`staff:manage` only).

### 6. Follow-up assignment
**Screen:** Follow-ups, "Schedule Follow-up Call".
**Now:** the form has no "assigned worker" field, because `FollowUpIn` has none.
**Please add:** optional `assigned_to` (user id) on `FollowUpIn`, and return it on follow-up rows.

### 7. Patient assignment
**Screen:** Patient directory filter, patient profile.
**Please add:** optional `assigned_to` on `PatientRegisterIn` / `PatientUpdateIn`.

---

## P3

### 8. Reports endpoint
**Screen:** Reports (`/reports`).
**Now:** the frontend works out the numbers from `/calls`, `/follow-ups` and `/alerts`. That's fine for a small clinic, but those lists stop at 200 rows.
**Later:** `GET /api/v1/hospital/reports?days=7|30|90` → `{ "completion_rate", "response_rate", "missed_rate", "median_resolution_minutes", "alert_categories": [{ "label", "count" }] }`.

### 9. Pagination on lists
`/calls`, `/follow-ups` and `/alerts` stop at 200 rows. Please add `limit`, `offset` (or a cursor) and a total count.

### 10. Alert notes before resolving
**Screen:** Alert detail.
**Now:** a note can only be saved when resolving (`ResolveIn.note`).
**Later:** `POST /api/v1/hospital/alerts/{id}/notes` `{ "text" }`, with notes returned on `GET /alerts/{id}`, so nurses can record progress ("called twice, no answer") before resolving.

---

## New request

### 12. Password reset (P2): built, 24 Dec 2026
Both `reset-password` routes below exist, with buttons in Team & Settings and in the admin's accounts list. A facility admin gets a 409 for someone who also works at another facility: the CareLine team resets that one.

**Screens:** Staff and admin sign-in (`/login`, `/admin/login`), Team & Settings.
**Now:** a forgotten password can't be reset. The "Forgot password?" link on the sign-in page only explains this and points to the facility admin or the CareLine team.
**Later, either of:**
- `POST /api/v1/hospital/staff/{user_id}/reset-password` (hospital_admin only) → `{ "temporary_password" }`, with `must_change_password` set, like a new invite; and the same for platform admins at `/admin/users/{id}/reset-password`.
- Or a self-service email flow: `POST /auth/password/forgot {email}` and `POST /auth/password/reset {token, new_password}`.

---

## Notes for local development

- The frontend proxies `/api/*` to `CARELINE_API_URL` (default `http://127.0.0.1:8000`), so cookies are same-origin and CORS isn't needed.
- Session cookies are `Secure`. Browsers accept them on `http://localhost`, but **not** on a phone opening `http://192.168.x.x:3000`. To test on a phone in dev, set `CARELINE_COOKIE_SECURE=false` in your local `backend/.env` (never in production).
- Error messages from `detail` and `errors[].message` are shown to users as they are, so please keep them in plain language.
