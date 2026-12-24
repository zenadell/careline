# CareLine frontend

Next.js 16 (App Router) + TypeScript + Tailwind CSS v4. Three portals:

- **Hospital portal** (`/overview`, `/patients`, `/alerts`, `/calls`, `/follow-ups`, `/appointments`, `/reports`, `/settings`), with staff sign-in at `/login`
- **Mother portal** (`/mother/...`), with her own sign-up at `/mother/signup` and phone + SMS code sign-in at `/mother/login`; her family joins with the link she sends them (`/family/join`); both are rung also while the page is closed (`public/sw.js`; on an iPhone from the Home Screen icon, `lib/homeScreenApp.ts`)
- **Platform admin** (`/admin`, `/admin/facilities`, `/admin/call-settings`, `/admin/users`, `/admin/audit`), with sign-in at `/admin/login`. Admins always use 2-step sign-in: the first time, the page shows a QR code for an authenticator app
- **Public:** portal chooser `/` and facility sign-up `/register` (creates a pending facility for an admin to approve)

## Run it

1. Start the backend first (see `../backend/README.md`). It must be on `http://127.0.0.1:8000`.
2. Then:

```bash
cd frontend
npm install
npm run dev
```

3. Open http://localhost:3000. Demo accounts come from the backend seed (`seed-demo`):
   - Staff: `nurse.abakpa@demo.careline.ng` / `CareLine-Demo-2026!`
   - Platform admin: `admin@demo.careline.ng` / `CareLine-Demo-2026!` (sets up an authenticator app on first sign-in)
   - Mother: phone `08000000001`. In dev mode the code is shown on screen.

If the backend runs somewhere else, copy `.env.example` to `.env.local` and change `CARELINE_API_URL`.

## Design

The hospital and admin dashboards share one shell (`src/components/dashboard/AppShell.tsx`: floating sidebar, header, profile menu) and one set of chart widgets (`widgets.tsx`: stat cards, paired bars, ring and bubble charts). Card styles are the `cl-card`, `cl-card-hero` and `cl-icon-tile` utilities in `src/app/globals.css`. Charts are computed from real backend records.

## How it talks to the backend

| Where | File | How |
|---|---|---|
| Pages (server) | `src/lib/api/index.ts` (hospital, mother), `src/lib/api/admin.ts` (admin) → `server-http.ts` | Calls `CARELINE_API_URL/api/v1/...` and forwards the browser's session cookie |
| Buttons and forms (browser) | `src/lib/api/actions.ts` → `client-http.ts` | Calls `/api/v1/...` on this site; `next.config.ts` proxies it to the backend. Sends `X-CSRF-Token` on POST/PATCH |
| Turning backend data into screen data | `src/lib/api/map.ts` | Pure functions, used on both sides |
| CareLine's two voices | `VOICES` in `src/lib/api/map.ts`, samples in `public/voices/<voice id>.mp3` | Chosen per clinic on Team & Settings, or by a platform admin under Call settings or Facilities. The backend accepts only these two |
| Sign-in guard | `src/proxy.ts` | No session cookie → redirect to `/login`, `/mother/login` or `/admin/login` |

- **401** → sign-in page. **403 "password change required"** → sign-in page, new-password step.
- Error text from the backend (`detail`, `errors[]`) is shown to the user.
- Missing endpoints and fields are listed in [`BACKEND_NEEDS.md`](./BACKEND_NEEDS.md).

## Checks

```bash
npm run lint
npx tsc --noEmit
npm run build
```
