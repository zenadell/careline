"""Makes the settings of the live server once: backend/.env.live (never committed). See DEPLOY.md.

    uv run python scripts/live-settings.py

New keys and passwords for the live server, never the development ones. The LiveKit and Twilio values are copied from .env.
KEEP THE FILE SAFE: without CARELINE_DATA_KEYS nobody can read the patient records again. Running it again keeps every key and
only takes over changed LiveKit and Twilio values."""

import base64
import os
import secrets
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
LIVE = HERE / ".env.live"
COPIED = ["CARELINE_LIVEKIT_URL", "CARELINE_LIVEKIT_API_KEY", "CARELINE_LIVEKIT_API_SECRET", "CARELINE_TWILIO_ACCOUNT_SID",
          "CARELINE_TWILIO_AUTH_TOKEN", "CARELINE_TWILIO_VERIFY_SID", "CARELINE_TWILIO_FROM"]


def read(path: Path) -> dict[str, str]:
    lines = path.read_text().splitlines() if path.exists() else []
    pairs = (line.split("=", 1) for line in lines if "=" in line and not line.lstrip().startswith("#"))
    return {k.strip(): v.strip().strip("\"'") for k, v in pairs}


def key() -> str:
    return base64.b64encode(os.urandom(32)).decode()


def main() -> None:
    old, here = read(LIVE), read(HERE / ".env")
    # ${{Postgres.…}} is filled in by Railway: its database is called Postgres.
    place = "${{Postgres.PGHOST}}:${{Postgres.PGPORT}}/${{Postgres.PGDATABASE}}"
    settings = {
        "CARELINE_ENV": "prod",
        "CARELINE_TEST_CONSOLE": "false",
        "CARELINE_TELEPHONY": "simulated",
        "CARELINE_INBOUND_DEFAULT_HOSPITAL": "abakpa-phc",
        "CARELINE_CLIENT_IP_HEADER": "x-real-ip",
        "CARELINE_ADMIN_DATABASE_URL": "${{Postgres.DATABASE_URL}}",
        "CARELINE_MIGRATION_DATABASE_URL": f"postgresql+asyncpg://careline_owner:{secrets.token_urlsafe(24)}@{place}",
        "CARELINE_DATABASE_URL": f"postgresql+asyncpg://careline_app:{secrets.token_urlsafe(24)}@{place}",
        "CARELINE_DATA_KEYS": f"k1:{key()}",
        "CARELINE_BLIND_INDEX_KEY": key(),
        "CARELINE_VOICE_SERVICE_TOKEN": secrets.token_urlsafe(48),
        "CARELINE_DEMO_PASSWORD": f"CareLine-{secrets.token_urlsafe(9)}",
        "CARELINE_DEMO_CODE": f"{secrets.randbelow(900_000) + 100_000}",  # opens the made-up demo numbers, which cannot get an SMS
        "PORT": "8000",
    } | old | {k: here[k] for k in COPIED if here.get(k)}
    if missing := [k for k in COPIED[:3] if not settings.get(k)]:
        raise SystemExit("Missing in .env: " + ", ".join(missing))
    fd = os.open(LIVE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # readable by you only
    with os.fdopen(fd, "w") as f:
        f.write("".join(f"{k}={v}\n" for k, v in settings.items()))
    print(f"{LIVE}: {'kept, values from .env taken over' if old else 'made'}. {len(settings)} settings."
          f" SMS codes: {'on' if settings.get('CARELINE_TWILIO_VERIFY_SID') else 'off (no Twilio values in .env)'}")


if __name__ == "__main__":
    main()
