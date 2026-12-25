"""Sends CareLine's sign-in codes by SMS from this Mac, through its owner's iPhone. No SMS company is needed.

    uv run python scripts/sms_phone.py              for the live site (settings from .env.live)
    uv run python scripts/sms_phone.py .env         for the backend on this computer
    add --pretend                                   sends nothing and shows the message instead

The iPhone and this Mac use the same Apple account, and on the iPhone Settings > Apps > Messages > Text Message Forwarding is on for this
Mac. The first time, macOS asks whether this window may control Messages. Each code costs one normal SMS on that SIM, and the mother sees
its number as the sender. It works while this runs: the Mac must be on and online."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

import httpx
from dotenv import dotenv_values

BACKEND = Path(__file__).resolve().parent.parent
# Whatever the server says, this phone sends nothing but our codes, to Nigerian mobile numbers, and not many.
TO = re.compile(r"\+234[789]\d{9}")
TEXT = re.compile(r"\d{6} is your CareLine code\. It works for \d{1,2} minutes\. Do not give it to anybody\.")
AN_HOUR = 40
# "number" would be a word of AppleScript itself, and then nothing is ever sent (error -1750).
SCRIPT = """on run {toNumber, theText}
  tell application "Messages"
    send theText to participant toNumber of (first account whose service type is SMS)
  end tell
end run"""


def by_iphone(to: str, text: str) -> str:
    """Returns "" when Messages took it, otherwise why not. The number and the text are never part of the script itself."""
    try:
        r = subprocess.run(["/usr/bin/osascript", "-", to, text], input=SCRIPT, capture_output=True, text=True, timeout=15)
    except subprocess.TimeoutExpired:
        return "messages did not answer"
    if r.returncode == 0:
        return ""
    number = re.search(r"\((-?\d+)\)\s*$", r.stderr)
    return f"messages error {number.group(1) if number else 'unknown'}"


class Phone:
    def __init__(self, send=by_iphone) -> None:
        self.send, self.sent = send, deque()

    def handle(self, to: str, text: str) -> str:
        now = time.monotonic()
        while self.sent and self.sent[0] < now - 3600:
            self.sent.popleft()
        if not TO.fullmatch(to) or not TEXT.fullmatch(text):
            return "this is no code of ours"
        if len(self.sent) >= AN_HOUR:
            return "too many in one hour"
        self.sent.append(now)
        return self.send(to, text)


def say(what: str) -> None:
    print(f"{time.strftime('%H:%M:%S')}  {what}", flush=True)


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--pretend"]
    settings = dotenv_values(BACKEND / (args[0] if args else ".env.live"))
    site = (settings.get("CARELINE_SITE_URL") or "http://localhost:8000").rstrip("/")
    token = settings.get("CARELINE_SMS_PHONE_TOKEN")
    if not token:
        sys.exit("CARELINE_SMS_PHONE_TOKEN is not set")
    if args[:1] == [".env"]:
        site = "http://localhost:8000"
    if "--pretend" in sys.argv:
        phone = Phone(lambda to, text: print(f"PRETEND {to}: {text}", flush=True) or "")
    else:
        phone = Phone()
        subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())])  # the Mac does not fall asleep meanwhile
    http, ok = httpx.Client(base_url=site, headers={"authorization": f"Bearer {token}"}, timeout=40), None
    say(f"CareLine sends its codes from this phone, for {site}. Keep this window open.")
    while True:
        try:
            r = http.post("/api/sms-phone/next")
            r.raise_for_status()
            message = r.json()
            if ok is not True:
                say("connected")
            ok = True
            if message["id"]:
                why = phone.handle(message["to"], message["text"])
                say(f"a code to …{message['to'][-3:]}: {why or 'sent'}")
                http.post("/api/sms-phone/done", json={"id": message["id"], "why": why}).raise_for_status()
        except (httpx.HTTPError, ValueError) as e:
            if ok is not False:
                say(f"no connection ({type(e).__name__}), trying again")
            ok = False
            time.sleep(3)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
