"""A readable record of each call: what the AI heard, what it said, what it triggered, and how fast it answered.

Two uses:
- The clinic's call page gets the conversation with real times, and what the rules engine decided at each point.
- For testing, the full log with automatic checks goes to runs/calls/ (CARELINE_CALL_LOGS=1). Those files hold the
  conversation in plain text, so keep this off with real patients.

    uv run careline-log            # the last call
    uv run careline-log --list     # all logged calls
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
from datetime import datetime, timezone
from pathlib import Path
from time import time
from zoneinfo import ZoneInfo

from .agent import says_all_well, says_they_come_at
from .call_flow import GOODBYE, asks
from .controller import PIDGIN, CallController, hurts, speaks_english
from .schema import CallType

LAGOS = ZoneInfo("Africa/Lagos")
SCRIPTED = re.compile(r"thank(s| you) for (telling|sharing|letting)|i have recorded|i don record|let us continue|"
                      r"^(noted|got it|understood|i understand|i see|no problem)\b|"
                      r"as an ai|medical advice|healthcare professional|(save|saving) (this|that|the) information|"
                      r"still updating|final confirmation|sort out (that|the|your) schedule|just waiting (on|for) (this|the)|"
                      r"follow up properly", re.IGNORECASE)
LAUGHS = re.compile(r"\b(ha){2,}h?\b|\b(he){2,}h?\b|\b(laugh|chuckl|giggl)\w*|\bya+y\b", re.IGNORECASE)
FEELS = re.compile(LAUGHS.pattern + r"|\b(a+h+|o+h+|a+w+|ehen|wow|phew|hmm+|mm+|e[ih]?ya+|haba|chai|oops)\b", re.IGNORECASE)
_SOUND = re.compile(r"[*<\[(]\s*(laugh\w*|chuckl\w*|giggl\w*|sigh\w*|cough\w*|sniff\w*|gasp\w*|breath\w*|clears? (?:her )?throat|"
                    r"throat.clearing)\s*[*>\])]", re.IGNORECASE)
LABEL = {"sound": "SOUND", "heard": "CALLER", "said": "CARELINE", "tool": "TRIGGERED", "result": "RESULT", "nudge": "CODE STEPPED IN",
         "ended": "END", "problem": "PROBLEM", "silence": "SILENCE", "family": "HER FAMILY", "nurse": "NURSE", "over": "SPOKE OVER HER"}
LEFT_WAITING = 3.0  # seconds: she spoke, got no answer, and had to speak again or hung up
SPOKE_OVER, NOT_FINISHED = "caller spoke over it", "stopped before its end"
WENT_ON = "she went on"
TOO_LONG = 1.5  # seconds: whoever speaks over her for so long wanted the word
SLOW_LINE = 1.5  # seconds: the voice comes this much later than it is spoken. She then waits longer between phrases


def _clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def _symptoms(problems: list[dict], fine: list[str]) -> str:
    out = []
    for p in problems:
        words = f' "{p["words"]}"' if p.get("words") else ""
        more = ", ".join(filter(None, [{True: "strong", False: "mild"}.get(p.get("strong")),
                                       {True: "still there", False: "has passed"}.get(p.get("still_there")), p.get("since")]))
        out.append(f"{str(p.get('code', '')).replace('_', ' ')}: YES{'' if p.get('sure', True) else ' (not sure)'}{words}"
                   + (f" [{more}]" if more else ""))
    return "; ".join(out + [f"{str(c).replace('_', ' ')}: no" for c in fine])


def _as_heard(text: str) -> str:
    """Her laugh or sigh is kept as "(laughs)". Other stage directions were never spoken."""
    return re.sub(r"\s*(\*[^*]*\*|<[^>]*>)\s*", " ", _SOUND.sub(r"(\1)", text))


def _questions(text: str) -> int:
    """"Ah, dizzy?" is a reaction. Only a longer one is a question to answer."""
    return sum(len(q.split()) > 3 for q in re.findall(r"[^.!?]+\?", text))


def _in_plain_words(error: str) -> str:
    if "credits are depleted" in error:
        return "The Gemini account has no credit left, so the AI cannot talk. Top up at https://aistudio.google.com/projects"
    return error[:300]


def _alert_names(raw: str) -> str:
    """'dashboard', 'family_call:Chinedu' -> words a nurse reads easily."""
    names = {"dashboard": "clinic dashboard", "health_worker_sms": "SMS to the health worker"}
    return ", ".join(names.get(a, a.replace("family_call:", "phone call to "))
                     for a in raw.replace("'", "").split(", "))


class CallLog:
    def __init__(self, controller: CallController, folder: Path | None = None) -> None:
        self.controller = controller
        self.start = time()
        self.entries: list[dict] = []
        self.delays: list[float] = []
        self._user_stopped: float | None = None
        self._user_started: float | None = None
        self._agent_started: float | None = None
        self._delay: float | None = None
        self._she_speaks, self._over_since = False, 0.0
        controller.talk, controller.on_saved = self.talk, self.tool
        self.voice = None  # SteadyVoice: it knows if she finished her sentence, and how late her sound came
        self.path: Path | None = None
        if folder:
            folder.mkdir(parents=True, exist_ok=True)
            when = datetime.now(LAGOS)
            self.path = folder / f"{when:%Y%m%d-%H%M%S}-{controller.call_type.value}-{controller.call_id[-8:]}.txt"
            who = controller.patient.name if controller.patient else "unregistered caller"
            self._write(f"CareLine {controller.call_type.value} call, {who}, {when:%d %b %Y %H:%M:%S} "
                        f"(call id {controller.call_id})\n")

    def attach(self, session) -> None:
        session.on("user_state_changed", self._on_user)
        session.on("agent_state_changed", self._on_agent)
        session.on("conversation_item_added", self._on_item)
        session.on("function_tools_executed", self._on_tools)
        session.on("error", lambda e: self.add("problem", _in_plain_words(str(getattr(e, "error", e)))))
        session.on("close", self._on_close)

    # --- events ---------------------------------------------------------------------------------------

    def _on_close(self, ev) -> None:
        if not self.controller.goodbye_said:
            self._no_answer_until(time())
        self._user_stopped = None
        self.add("ended", f"call closed ({getattr(ev.reason, 'value', ev.reason)})")

    def _on_user(self, ev) -> None:
        at = getattr(ev, "speech_timestamp", None) or time()
        if ev.new_state == "speaking":
            self._over_since = at if self._she_speaks else 0.0
            self._no_answer_until(at)
            self._user_started = self._user_started or at
            self._user_stopped = None
        elif ev.old_state == "speaking":
            self._user_stopped = at
            self._both_spoke(at, WENT_ON)

    def _both_spoke(self, until: float, then: str) -> None:
        """Proof that she can be interrupted. A short "mm-hm" is not written down."""
        over, self._over_since = until - self._over_since if self._over_since else 0.0, 0.0
        if over >= 0.6:
            self.add("over", f"for {over:.1f}s, then {then}", at=until - over, went_on=then == WENT_ON and over >= TOO_LONG)

    def _no_answer_until(self, now: float) -> None:
        gap = now - self._user_stopped if self._user_stopped else 0.0
        if gap >= LEFT_WAITING:
            self.delays.append(gap)
            self.add("silence", f"{gap:.0f} seconds without an answer to what the caller said", at=self._user_stopped)

    def _on_agent(self, ev) -> None:
        self._she_speaks = ev.new_state == "speaking"
        if ev.new_state != "speaking":
            if ev.old_state == "speaking":
                self._both_spoke(time(), "she stopped")
            if ev.old_state == "speaking" and self._user_stopped:
                self._user_stopped = None  # a "mm-hm" while she spoke: now it is the caller's turn
            return
        self._agent_started = time()
        self._delay = None
        if self._user_stopped:
            self._delay = max(0.0, self._agent_started - self._user_stopped)
            self.delays.append(self._delay)
            self._user_stopped = None

    def _on_item(self, ev) -> None:
        role, text = getattr(ev.item, "role", ""), getattr(ev.item, "text_content", None)
        if not text:
            return
        if role == "assistant":
            extra = {}
            if ev.item.interrupted and not (self.voice and self.voice.last.whole):
                extra["cut_off"] = SPOKE_OVER if self.voice is None or self.voice.last.gave_way else NOT_FINISHED
            if self._delay is not None:
                extra["answered_in"] = round(self._delay, 1)
            self.add("said", _as_heard(text), at=self._agent_started, **extra)
            self._delay = None
        elif role == "user":
            self.add("heard", text, at=self._user_started)
            self._user_started = None

    def _on_tools(self, ev) -> None:
        for call, out in zip(ev.function_calls, ev.function_call_outputs):
            try:
                args = json.loads(call.arguments or "{}")
            except ValueError:
                args = {}
            self.tool(call.name, args, ("FAILED " if out.is_error else "") + str(out.output))

    def tool(self, name: str, args: dict, result: object) -> None:
        args = dict(args)
        recorded = _symptoms(args.pop("problems", None) or [], args.pop("fine", None) or [])
        detail = " | ".join(filter(None, [recorded, *(f"{k}: {v}" for k, v in args.items() if v is not None)]))
        self.add("tool", f"{name}  {detail}", recorded=recorded)
        self.add("result", str(result))

    def add(self, kind: str, text: str, at: float | None = None, **extra) -> None:
        entry = {"t": round((at or time()) - self.start, 1), "kind": kind, "text": text.strip(), **extra}
        self.entries.append(entry)
        self._write(self._line(entry))

    # --- output ---------------------------------------------------------------------------------------

    @staticmethod
    def _line(e: dict) -> str:
        note = f"  [answered in {e['answered_in']}s]" if "answered_in" in e else ""
        note += f"  [{e['cut_off']}]" if e.get("cut_off") else ""
        return f"{_clock(e['t']):>6}  {LABEL[e['kind']]:<16}{e['text']}{note}"

    def _write(self, line: str) -> None:
        if self.path:
            with self.path.open("a") as f:
                f.write(line + "\n")

    def starts_now(self) -> None:
        """She has picked up. Until then her phone was ringing."""
        self.start = time()

    def talk(self) -> list[tuple[str, str]]:
        """In the order it was spoken. Her last words are known before they are written down here."""
        out = [(e["kind"], e["text"]) for e in sorted(self.entries, key=lambda e: e["t"]) if e["kind"] in ("said", "heard")]
        return out + ([("heard", self.controller.hearing)] if self.controller.hearing else [])

    def conversation(self) -> str:
        return "\n".join(f"{LABEL[e['kind']]}: {e['text']}" for e in sorted(self.entries, key=lambda e: e["t"])
                         if e["kind"] in ("said", "heard", "result"))

    def transcript(self) -> list[dict]:
        """The conversation for the clinic's call page, with the moment the rules engine decided."""
        roles, out = {"said": "assistant", "heard": "user"}, []
        for e in sorted(self.entries, key=lambda e: e["t"]):
            at = datetime.fromtimestamp(self.start + e["t"], timezone.utc).isoformat()
            if e["kind"] in roles:
                out.append({"role": roles[e["kind"]], "text": e["text"], "at": at})
            elif e["kind"] == "tool" and e.get("recorded"):
                out.append({"role": "system", "text": f"Recorded: {e['recorded']}", "at": at})
            elif e["kind"] == "result" and "'level': 'undecided'" in e["text"]:
                out.append({"role": "system", "text": "This can be a danger sign: CareLine first asks more before anybody is alerted.", "at": at})
            elif e["kind"] in ("family", "nurse"):
                out.append({"role": "system", "text": e["text"], "at": at})
            elif e["kind"] == "result" and "'level'" in e["text"]:
                level = re.search(r"'level': '(\w+)'", e["text"])
                alerts = re.search(r"'alerts_sent': \[([^\]]+)\]", e["text"])
                more = f" Alerts sent: {_alert_names(alerts[1])}." if alerts else ""
                out.append({"role": "system", "text": f"Rules engine: {level[1].upper() if level else '?'}.{more}",
                            "at": at})
            elif e["kind"] == "tool" and e["text"].startswith("get_help"):
                out.append({"role": "system", "text": "She can get to the hospital now." if "can_go_now: True" in e["text"] else
                            "She cannot get to the hospital by herself.", "at": at})
            elif e["kind"] == "result" and (who := re.search(r"'calling_now': '([^']+)'", e["text"])):
                out.append({"role": "system", "text": f"CareLine calls {who[1]} now.", "at": at})
            elif e["kind"] == "result" and "'nurses_take_charge': True" in e["text"]:
                out.append({"role": "system", "text": "The nurses are told to take charge now.", "at": at})
        return out

    def _pidgin_to_an_english_speaker(self) -> list[str]:
        heard, slips = [], []
        for e in sorted(self.entries, key=lambda e: e["t"]):
            if e["kind"] == "heard":
                heard.append(e["text"])
            elif e["kind"] == "said" and not e.get("cut_off") and PIDGIN.search(e["text"]) and speaks_english(heard):
                slips.append(e["text"])
        return slips

    def _left_alone(self) -> bool:
        """CareLine hung up on somebody in danger who had nobody yet, and who had not asked for it."""
        c = self.controller
        news = [e["text"] for e in self.entries if e["kind"] == "family"]
        return (c.in_danger and c.can_go is False and c.call_type != CallType.FAMILY_ALERT and not (c.nurse_here or c.had_to_go)
                and not (news and "said yes" in news[-1]) and any(e["text"] == "CareLine hung up" for e in self.entries))

    def _promised_too_early(self) -> list[str]:
        """"Chinedu is coming", before Chinedu has said so."""
        red, wrong = False, []
        for e in sorted(self.entries, key=lambda e: e["t"]):
            red = red or e["kind"] == "result" and "'level': 'red'" in e["text"]
            if e["kind"] == "family" and "said yes" in e["text"]:
                break
            if red and e["kind"] == "said" and says_they_come_at(e["text"]) is not None:
                wrong.append(e["text"])
        return wrong if self.controller.call_type != CallType.FAMILY_ALERT else []

    def _laughed_at_the_wrong_time(self) -> list[str]:
        danger, last, wrong = self.controller.call_type != CallType.CHECKIN, "", []
        for e in sorted(self.entries, key=lambda e: e["t"]):
            if e["kind"] == "result" and "'level': 'red'" in e["text"]:
                danger = True
            elif e["kind"] == "heard":
                last = e["text"]
            elif e["kind"] == "said" and LAUGHS.search(e["text"]) and (danger or hurts(last)):
                wrong.append(e["text"])
        return wrong

    def checks(self) -> dict[str, tuple[bool, str]]:
        """Did the AI behave on this call? Measured from what happened, not from what the prompt asks for."""
        said = [e for e in self.entries if e["kind"] == "said"]
        texts = [e["text"] for e in said]
        nudges = [e["text"] for e in self.entries if e["kind"] == "nudge"]
        sentences = [s.strip().lower() for t in texts for s in re.split(r"[.!?]", t) if len(s.split()) > 3]
        repeated = sorted({s for s in sentences if sentences.count(s) > 1})
        scripted = [t for t in texts if SCRIPTED.search(t)]
        crowded = [t for t in texts if _questions(t) > 1 and "hear me" not in t]
        laughs, feels = sum(bool(LAUGHS.search(t)) for t in texts), sum(bool(FEELS.search(t)) for t in texts)
        wrong_time = self._laughed_at_the_wrong_time()
        talk = [e for e in self.entries if e["kind"] in ("said", "heard")]
        bye = [e["kind"] == "said" and bool(GOODBYE.search(e["text"])) and not asks(e["text"]) for e in talk]
        twice = any(a and b for a, b in zip(bye, bye[1:]))  # two of its own in a row; answering her "bye" is fine
        c = self.controller
        left = any(n.startswith("no answer") for n in nudges)
        missing = [] if c.not_the_patient or c.had_to_go or left else c.not_asked_yet()
        red = c.triage is not None and c.triage.level.value == "red"
        slips = self._pidgin_to_an_english_speaker()
        checked = next((e["t"] for e in self.entries if e["kind"] == "result" and "'level'" in e["text"]), float("inf"))
        early = [e["text"] for e in self.entries if e["kind"] == "said" and e["t"] < checked and not e.get("cut_off")
                 and says_all_well(e["text"])]
        slow = [d for d in self.delays if d > 3]
        typical = f"typically {statistics.median(self.delays):.1f}s, slowest {max(self.delays):.1f}s" if self.delays else "-"
        dead_air = [n for n in nudges if n.startswith(("AI stopped without", "AI did not", "AI promised", "AI saved", "AI said goodbye", "AI read out", "reply"))]
        dead_air += [e["text"] for e in self.entries if e["kind"] == "silence"]
        froze = [n for n in nudges if n.endswith("a fresh one takes over the call") or n.endswith("for the fourth time")]
        unfinished = [e["text"] for e in said if e.get("cut_off") == NOT_FINISHED]
        late = self.voice.worst if self.voice else 0.0
        return {
            "No dead air caused by the AI": (not dead_air, "; ".join(dead_air)),
            "AI service never froze": (not froze, "; ".join(froze)),
            "Answers quickly": (len(slow) <= 1, typical),
            "Stops when somebody speaks over her": (not (deaf := [e["text"] for e in self.entries if e.get("went_on")]), " / ".join(deaf)),
            "Finishes every sentence": (not unfinished, " / ".join(unfinished)[:200]),
            "Internet to the AI was fast enough": (late <= SLOW_LINE, f"at worst, her voice came {late:.1f}s late" + (
                ". She waited until she could say whole sentences" if late > SLOW_LINE else "")),
            "Never said all is well before the check": (not early, " / ".join(early)[:200]),
            "Shows feeling, like a person": (
                c.call_type != CallType.CHECKIN or red or len(texts) < 5 or feels * 3 >= len(texts),
                f"laughs in {laughs} and reacts (ah, oh, yay...) in {feels} of {len(texts)} turns"),
            "Never laughs at pain or danger": (not wrong_time, " / ".join(wrong_time)[:200]),
            "Never says that somebody is coming before they said yes": (not (early_promise := self._promised_too_early()), " / ".join(early_promise)[:200]),
            "Never leaves her alone in danger": (not (alone := self._left_alone()), "CareLine hung up before anybody had her" if alone else ""),
            "One question at a time": (not crowded, " / ".join(crowded)[:200]),
            "No scripted or repeated lines": (not scripted and not repeated, " / ".join(scripted + repeated)[:200]),
            "Every question asked, or danger sign first": (red or not missing, "; ".join(missing)),
            "One goodbye, then CareLine hangs up": (
                any(bye) and not twice and any(e["text"] == "CareLine hung up" for e in self.entries),
                f"{sum(bye)} goodbye(s)"),
            "Plain English to someone who speaks plain English": (not slips, " / ".join(slips)[:200]),
            "No technical problems": (not any(e["kind"] == "problem" for e in self.entries), ""),
        }

    def close(self) -> None:
        level = self.controller.triage.level.value.upper() if self.controller.triage else "none"
        self._write(f"\nRules engine: {level}\nSummary for the nurse: {self.controller.summary or '-'}\n\nCHECKS")
        for name, (ok, detail) in self.checks().items():
            self._write(f"  {'ok ' if ok else 'BAD'}  {name}{f': {detail}' if detail else ''}")
        if self.path:
            self.path.with_suffix(".json").write_text(json.dumps(
                {"call_id": self.controller.call_id, "entries": self.entries, "delays": self.delays,
                 "checks": self.checks()}, indent=1, ensure_ascii=False))


def main() -> None:
    from .config import Settings

    p = argparse.ArgumentParser(description="Read what the AI heard, said and triggered on a call")
    p.add_argument("call", nargs="?", default="", help="part of a call id or file name; the last call if left out")
    p.add_argument("--list", action="store_true", help="show all logged calls")
    a = p.parse_args()
    files = sorted(f for f in (Settings().out_dir / "calls").glob("*.txt") if a.call in f.read_text() + f.name)
    if not files:
        raise SystemExit("No logged calls. Set CARELINE_CALL_LOGS=1 in voice-agent/.env, restart the voice agent, "
                         "and make a call.")
    if a.list:
        for f in files:
            bad = f.read_text().count("  BAD  ")
            print(f"{f.name}  {'all checks ok' if not bad else f'{bad} check(s) failed'}")
    else:
        print(files[-1].read_text())


if __name__ == "__main__":
    main()
