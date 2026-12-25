#!/bin/zsh
# Double-click on the Mac: CareLine's sign-in codes go out as SMS through your iPhone while this window is open.
cd "$(dirname "$0")/.." && exec uv run --offline python scripts/sms_phone.py
