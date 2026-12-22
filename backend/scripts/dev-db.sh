#!/usr/bin/env bash
# Private PostgreSQL for local development, inside backend/.pgdata on port 5433.
# Usage: scripts/dev-db.sh start|stop|status|reset
set -euo pipefail
cd "$(dirname "$0")/.."
export LC_ALL=C LANG=C
DATA=.pgdata; PORT=${CARELINE_DB_PORT:-5433}
case "${1:-start}" in
  start)
    if [ ! -d "$DATA" ]; then
      LC_ALL=C initdb -D "$DATA" --locale=C -E UTF8 -U postgres --auth=scram-sha-256 --pwfile=<(echo devsuperpass) >/dev/null
    fi
    pg_ctl -D "$DATA" -o "-p $PORT -k /tmp" -l "$DATA/server.log" status >/dev/null 2>&1 || \
      pg_ctl -D "$DATA" -o "-p $PORT -k /tmp" -l "$DATA/server.log" -w start >/dev/null
    export PGPASSWORD=devsuperpass
    psql -h localhost -p "$PORT" -U postgres -qtA -d postgres <<'SQL'
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='careline_owner') THEN
    CREATE ROLE careline_owner LOGIN PASSWORD 'dev_owner_pw' NOSUPERUSER NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='careline_app') THEN
    CREATE ROLE careline_app LOGIN PASSWORD 'dev_app_pw' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  END IF;
END $$;
SQL
    for db in careline careline_test; do
      psql -h localhost -p "$PORT" -U postgres -qtA -d postgres -c "SELECT 1 FROM pg_database WHERE datname='$db'" | grep -q 1 || \
        psql -h localhost -p "$PORT" -U postgres -q -d postgres -c "CREATE DATABASE $db OWNER careline_owner"
      psql -h localhost -p "$PORT" -U postgres -q -d "$db" -c "REVOKE ALL ON SCHEMA public FROM PUBLIC; GRANT ALL ON SCHEMA public TO careline_owner; GRANT USAGE ON SCHEMA public TO careline_app; ALTER SCHEMA public OWNER TO careline_owner;"
    done
    echo "postgres running on localhost:$PORT (databases careline, careline_test)";;
  stop) pg_ctl -D "$DATA" -w stop ;;
  status) pg_ctl -D "$DATA" status ;;
  reset) pg_ctl -D "$DATA" -w stop 2>/dev/null || true; rm -rf "$DATA"; "$0" start ;;
esac
