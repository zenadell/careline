"""Settings, read from environment variables (and a .env file if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

AGENT_NAME = os.getenv("CARELINE_AGENT_NAME", "careline")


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
    # Testing only: keep a readable log of every call in runs/calls/ (plain text, so never with real patients).
    call_logs: bool = field(default_factory=lambda: os.getenv("CARELINE_CALL_LOGS", "0") == "1")
    # Local mode only: place the family alert call automatically on a red result.
    auto_family_call: bool = field(
        default_factory=lambda: os.getenv("CARELINE_AUTO_FAMILY_CALL", "1") == "1"
    )

    # A clinic in the background and typing, so the line never sounds dead (sounds.py).
    background_sound: bool = field(default_factory=lambda: os.getenv("CARELINE_BACKGROUND_SOUND", "1") == "1")

    sip_outbound_trunk_id: str = field(default_factory=lambda: os.getenv("SIP_OUTBOUND_TRUNK_ID", ""))
    gemini_live_model: str = field(default_factory=lambda: os.getenv("GEMINI_LIVE_MODEL") or "gemini-live-1")
    # "low" and above let the AI think in the background. With a FREE Google key it then only says that it saves something, and
    # never calls the tool (the call of 23 December, 20:01, and Google's own forum). With a paid key "low" works too.
    thinking: str = field(default_factory=lambda: os.getenv("GEMINI_THINKING") or "minimal")
    gemini_text_model: str = field(default_factory=lambda: os.getenv("GEMINI_TEXT_MODEL", "gemini-2.5-flash"))
    # From Google's voice library: a warm East African woman, 38. It has no Nigerian voice; language="en-NG" in worker.py
    # and the prompt ask for the accent. Each clinic chooses its own voice in the app, and that one wins over this.
    # The spare is used when Google refuses the voice.
    voice: str = field(default_factory=lambda: os.getenv("CARELINE_VOICE") or "en-ke-podcaster-1")
    spare_voice: str = field(default_factory=lambda: os.getenv("CARELINE_SPARE_VOICE") or "Sulafat")


def make_backend(s: Settings | None = None, line: str = ""):
    """`line`: the backend asked to be reached over a private line of this name (it has no public address)."""
    from .backend import HttpBackend, LocalBackend

    s = s or Settings()
    if line:
        from .private_line import PrivateLine

        # The phone is still ringing, and on bad internet the backend once needed 26 s to dial in to its end of the line.
        return HttpBackend("http://careline", transport=PrivateLine(line), first_patience=100)
    if s.backend == "http":
        return HttpBackend(s.api_url, s.api_key)
    return LocalBackend(s.patients_file, s.out_dir)
