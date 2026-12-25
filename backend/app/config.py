"""Settings from environment variables. In production, startup fails if any
development default secret is still in use."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]

# Development-only values. Never valid in production (checked below).
_DEV_DATA_KEY = "v1:ZGV2LW9ubHktZGF0YS1rZXktZG8tbm90LXVzZS0zMmI="
_DEV_INDEX_KEY = "ZGV2LW9ubHktYmxpbmQtaW5kZXgta2V5LTMyYnl0ZXM="
_DEV_VOICE_TOKEN = "dev-voice-service-token-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_prefix="CARELINE_", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"  # any other word is refused: "production" must not run as "dev"

    # The app runs as a restricted role that cannot bypass row-level security.
    database_url: str = "postgresql+asyncpg://careline_app:dev_app_pw@localhost:5433/careline"
    # Owner role: migrations only.
    migration_database_url: str = "postgresql+asyncpg://careline_owner:dev_owner_pw@localhost:5433/careline"

    # A hosted backend only (scripts/start-live.sh). The database's own superuser: it makes the two roles above, nothing else.
    admin_database_url: str = ""
    # The header in which the host writes the visitor's address (Railway: x-real-ip). Leave it empty if anybody can reach this
    # backend without passing the host's front door: then they could write anything in it.
    client_ip_header: str = ""
    # Puts the fictional patients and clinics on a live server, with this password instead of the published one.
    demo_password: str = ""

    # Field encryption keys, "id:base64key" comma-separated. The first one encrypts; all decrypt (rotation).
    data_keys: str = _DEV_DATA_KEY
    # HMAC key for blind indexes (lookup of encrypted phone numbers).
    blind_index_key: str = _DEV_INDEX_KEY

    # Service token the voice agent uses for /api/voice/*.
    voice_service_token: str = _DEV_VOICE_TOKEN

    session_idle_minutes: int = 30
    session_absolute_hours: int = 12
    mother_session_hours: int = 24 * 30  # it is her own phone, and every new sign-in costs an SMS
    cookie_secure: bool = True
    cors_origins: list[str] = Field(default_factory=list)

    login_max_failures: int = 5
    login_lockout_minutes: int = 15
    otp_ttl_minutes: int = 10
    sms_codes_per_day: int = 200  # for everybody together, so that nobody can run up the SMS bill
    # Six digits that open the made-up demo numbers (+234 800 000 0xxx) on a server, where no SMS can reach them. Empty: they stay closed.
    demo_code: str = Field(default="", pattern=r"^(\d{6})?$")

    # Telephony: "simulated" (no phone line: everybody is rung on their own CareLine page), "incoming" (people can ring the CareLine
    # number, but CareLine still rings them on their page), or "livekit" (also rings real phones, over a SIP trunk).
    telephony: str = "simulated"
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    voice_agent_name: str = "careline"  # the one that runs beside this backend
    voice_server_agent_name: str = "careline-server"  # the one on LiveKit's server (Call settings in the admin portal)
    # Testing only: the readable log of a call that ran on LiveKit's server is saved in this folder, in plain text.
    call_log_dir: str = ""
    # Optional: real SMS through Twilio (services/sms.py). Without it nobody new can sign in to the mother's and the family's pages,
    # and alerts stay on the dashboard. The first three send sign-in codes. The sender (a number, a name or a messaging service)
    # is for alerts to the clinic.
    android_sms_user: str = ""  # an Android phone with a SIM that is always on (sms-gate.app)
    android_sms_password: str = ""
    ebulksms_user: str = ""  # eBulkSMS, a Nigerian SMS company: the e-mail address of the account, and the key from ebulksms.com/users/api
    ebulksms_key: str = ""
    verifynow_token: str = ""  # Message Central VerifyNow: codes to every number (services/sms.py). Asked when no phone of ours is there
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_verify_sid: str = ""
    twilio_from: str = ""
    # The address of the website. The push services that ring a closed page want to know who is sending.
    site_url: str = "https://localhost"
    # The number mothers can call. Shown in the mother portal once it is set.
    phone_number: str = ""

    # Where emergency calls from unregistered numbers are routed (hospital slug).
    inbound_default_hospital: str = ""

    scheduler_enabled: bool = True
    scheduler_interval_seconds: int = 10

    # Developer test console at /console (never in production).
    test_console: bool = True

    @property
    def is_prod(self) -> bool:
        return self.env == "prod"

    @model_validator(mode="after")
    def _no_dev_secrets_in_prod(self) -> "Settings":
        if self.env == "prod":
            bad = []
            if self.data_keys == _DEV_DATA_KEY:
                bad.append("CARELINE_DATA_KEYS")
            if self.blind_index_key == _DEV_INDEX_KEY:
                bad.append("CARELINE_BLIND_INDEX_KEY")
            if self.voice_service_token == _DEV_VOICE_TOKEN or len(self.voice_service_token) < 32:
                bad.append("CARELINE_VOICE_SERVICE_TOKEN")
            if "dev_app_pw" in self.database_url:
                bad.append("CARELINE_DATABASE_URL")
            if not self.cookie_secure:
                bad.append("CARELINE_COOKIE_SECURE must be true")
            if self.test_console:
                bad.append("CARELINE_TEST_CONSOLE must be false")
            if self.call_log_dir:
                bad.append("CARELINE_CALL_LOG_DIR must be empty (call logs are plain text)")
            if self.telephony != "simulated" and not (self.livekit_url and self.livekit_api_key and self.livekit_api_secret):
                bad.append(f"CARELINE_TELEPHONY={self.telephony} needs CARELINE_LIVEKIT_URL, _API_KEY and _API_SECRET")
            if bad:
                raise ValueError("Refusing to start in production with unsafe settings: " + ", ".join(bad))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
