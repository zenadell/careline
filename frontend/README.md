# CareLine frontend

Next.js 16 (App Router) + TypeScript + Tailwind CSS v4. Two portals:

- **Hospital portal** (`/overview`, `/patients`, `/alerts`, `/calls`, `/follow-ups`, `/appointments`, `/reports`, `/settings`), with staff sign-in at `/login`
- **Mother portal** (`/mother/...`), with phone + one-time-code sign-in at `/mother/login`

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
   - Mother: phone `08000000001`. In dev mode the code is shown on screen.

If the backend runs somewhere else, copy `.env.example` to `.env.local` and change `CARELINE_API_URL`.

## How it talks to the backend

| Where | File | How |
|---|---|---|
| Pages (server) | `src/lib/api/index.ts` → `server-http.ts` | Calls `CARELINE_API_URL/api/v1/...` and forwards the browser's session cookie |
| Buttons and forms (browser) | `src/lib/api/actions.ts` → `client-http.ts` | Calls `/api/v1/...` on this site; `next.config.ts` proxies it to the backend. Sends `X-CSRF-Token` on POST/PATCH |
| Turning backend data into screen data | `src/lib/api/map.ts` | Pure functions, used on both sides |
| Sign-in guard | `src/proxy.ts` | No session cookie → redirect to `/login` or `/mother/login` |

- **401** → sign-in page. **403 "password change required"** → sign-in page, new-password step.
- Error text from the backend (`detail`, `errors[]`) is shown to the user.
- Missing endpoints and fields are listed in [`BACKEND_NEEDS.md`](./BACKEND_NEEDS.md).

## Checks

```bash
npm run lint
npx tsc --noEmit
npm run build
```
