# CareLine

An AI health line for Nigerian mothers. CareLine phones mothers during and after pregnancy, asks about danger signs, and when something is wrong it gets them to a hospital: it finds the nearest one, calls the husband if she cannot come by herself, and hands the case to the nurses. Built for ForgeHacks 2026 (AI for Social Good).

| Folder | What it is |
|---|---|
| [`backend/`](backend/README.md) | FastAPI + PostgreSQL API, rules engine, test console |
| [`voice-agent/`](voice-agent/README.md) | The voice assistant that makes and answers calls |
| [`frontend/`](frontend/README.md) | The Next.js web app: clinic, admin, mother and family |

Building the frontend? Start with [`backend/API.md`](backend/API.md).

## Setup

Copy `.env.example` to `.env` in `backend/` and `voice-agent/`, then follow each folder's README. Never commit `.env` files or real patient data.

## Going live

See [DEPLOY.md](DEPLOY.md).

## Working together

1. `git pull` on `main` before you start.
2. Make a branch: `git checkout -b your-change`.
3. Commit, push the branch, and open a pull request into `main`.
