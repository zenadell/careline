#!/bin/sh
# Starts CareLine's backend on a hosted server (DEPLOY.md): first the database, then the web server.
# One process on purpose: the scheduler, the private lines to the voice agent and the rate limits live inside it.
set -e
cd "$(dirname "$0")/.."
python -m app.cli prepare-live
# From here on nothing in the server can get at the database as its owner or superuser.
unset CARELINE_ADMIN_DATABASE_URL CARELINE_MIGRATION_DATABASE_URL CARELINE_DEMO_PASSWORD
# No access log: it would hold the names that nurses search for.
exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port "${PORT:-8000}" --no-server-header --no-proxy-headers --no-access-log
