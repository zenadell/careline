"""Settings, read from environment variables (and a .env file if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

AGENT_NAME = "careline"


@dataclass(frozen=True)
class Settings:
    # "local" = offline demo backend; "http" = the team's real backend.
    backend: str = field(default_factory=lambda: os.getenv("CARELINE_BACKEND", "local"))
    api_url: str = field(default_factory=lambda: os.getenv("CARELINE_API_URL", "http://localhost:3000"))
    api_key: str = field(default_factory=lambda: os.getenv("CARELINE_API_KEY", ""))
    patients_file: Path = field(
        default_factory=lambda: Path(os.getenv("CARELINE_PATIENTS_FILE", ROOT / "data" / "demo_patients.json"))
    )
    out_dir: Path = field(default_factory=lambda: Path(os.getenv("CARELINE_OUT_DIR", ROOT / "runs")))
    # Local mode only: place the family alert call automatically on a red result.
    auto_family_call: bool = field(
        default_factory=lambda: os.getenv("CARELINE_AUTO_FAMILY_CALL", "1") == "1"
    )

    sip_outbound_trunk_id: str = field(default_factory=lambda: os.getenv("SIP_OUTBOUND_TRUNK_ID", ""))
    gemini_live_model: str = field(default_factory=lambda: os.getenv("GEMINI_LIVE_MODEL", ""))
    gemini_text_model: str = field(default_factory=lambda: os.getenv("GEMINI_TEXT_MODEL", "gemini-2.5-flash"))
    voice: str = field(default_factory=lambda: os.getenv("CARELINE_VOICE", "Aoede"))


def make_backend(s: Settings | None = None):
    from .backend import HttpBackend, LocalBackend

    s = s or Settings()
    if s.backend == "http":
        return HttpBackend(s.api_url, s.api_key)
    return LocalBackend(s.patients_file, s.out_dir)
