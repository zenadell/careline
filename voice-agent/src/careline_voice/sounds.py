"""What is heard on the line besides the words. A line that is dead silent between sentences sounds like a machine.

- A clinic around her: a quiet room, and on a check-in also people talking and laughing far away. They fall silent when
  a danger sign is found, and are never there on the two emergency calls.
- Typing while she writes something down ("One moment..."), and between two sentences when a slow line keeps the next one.
- Now and then a small sound people make before they speak: a breath, clearing the throat, a sniff, a cough. The voice model
  cannot be told when to do these, so they are short recordings in the same voice, in sounds/<voice>/<kind>-<n>.wav (how they
  were made: README). Each goes in front of her next sentence, on her own track, so it never runs into her words.
- "One moment.", cut out of one of her own calls, before she types on a slow line: the typing must not come out of nowhere.
"""

from __future__ import annotations

import asyncio
import logging
import random
import wave
from pathlib import Path

from livekit import rtc
from livekit.agents import AudioConfig, BackgroundAudioPlayer, BuiltinAudioClip

from .call_flow import GOODBYE, HOLD_ON, asks
from .config import ROOT
from .controller import CallController
from .schema import CallType, TriageLevel
from .steady_voice import SMALL

log = logging.getLogger("careline.sounds")

# Her voice is at about -20 dB. Together these are near -38 dB: there when you listen for it, never in the way.
ROOM = AudioConfig(BuiltinAudioClip.OFFICE_AMBIENCE, volume=5.0, fade_in=0.5)
PEOPLE = AudioConfig(BuiltinAudioClip.CROWDED_ROOM, volume=0.18, fade_in=1.0, fade_out=2.0)
TYPING = AudioConfig(BuiltinAudioClip.KEYBOARD_TYPING, volume=0.5, fade_in=0.1, fade_out=0.2)
TYPING_AT_MOST = 8.0  # seconds, if she does not go on by herself
TYPING_ON_A_SLOW_LINE = 14.0
# On its own track, light and without a second copy: on a weak network her voice needs the room.
BACKGROUND_TRACK = rtc.TrackPublishOptions(audio_encoding={"max_bitrate": 16_000}, red=False, dtx=True)

MOMENT_AGAIN = 40.0  # seconds: "one moment" is not said twice in a row
SPOKEN = {"breath": "takes a breath", "throat": "clears her throat", "sniff": "sniffs", "cough": "coughs a little"}


class ClinicSound:
    def __init__(self, controller: CallController, clinic: bool = True) -> None:
        self.controller, self.clinic = controller, clinic
        self._player = BackgroundAudioPlayer()
        self._starting: asyncio.Task | None = None
        self._people = self._typing = None
        self._timer: asyncio.TimerHandle | None = None

    def start(self, room: rtc.Room, session) -> asyncio.Task:
        """In the background: her hello must not wait for it."""
        self._starting = asyncio.create_task(self._start(room, session))
        return self._starting

    async def _start(self, room: rtc.Room, session) -> None:
        """Nothing here may ever stop a call: without it, the line is only quieter."""
        try:
            await self._player.start(room=room, track_publish_options=BACKGROUND_TRACK)
            if self.clinic:
                self._player.play(ROOM, loop=True)
            if self.clinic and self.controller.call_type == CallType.CHECKIN:
                self._people = self._player.play(PEOPLE, loop=True)
        except Exception:
            log.exception("no background sound on this call")
            return
        session.on("conversation_item_added", self._on_item)
        session.on("agent_state_changed", self._on_agent)

    async def stop(self) -> None:
        if self._starting:
            self._starting.cancel()
        self._stop_typing()
        await self._player.aclose()

    def play_soon(self, clip: Path, after: float = 0.5) -> None:
        """Not at once: she may still be finishing her sentence."""
        def play() -> None:
            try:
                self._player.play(str(clip))
            except RuntimeError:
                log.info("no background sound on this call")
        asyncio.get_running_loop().call_later(after, play)

    def _on_item(self, ev) -> None:
        text = getattr(ev.item, "text_content", None) or ""
        if getattr(ev.item, "role", "") == "assistant" and HOLD_ON.search(text) and not asks(text):
            self._type()

    def _on_agent(self, ev) -> None:
        if self._people and self.controller.triage and self.controller.triage.level == TriageLevel.RED:
            self._people.stop()  # nobody laughs behind her while she sends someone to hospital
            self._people = None
        if ev.new_state == "thinking":  # a tool is running
            self._type()
        elif ev.new_state == "speaking":
            self._stop_typing()

    def cover(self, waiting: bool) -> None:
        """On a slow line her next sentence takes a while. She types until it is here, and nobody thinks the line is dead."""
        if waiting:
            self._type(at_most=TYPING_ON_A_SLOW_LINE)
        else:
            self._stop_typing()

    def _type(self, at_most: float = TYPING_AT_MOST) -> None:
        if self._typing is None or self._typing.done():
            try:
                self._typing = self._player.play(TYPING, loop=True)
            except RuntimeError:
                return log.info("no background sound on this call")
            self._timer = asyncio.get_running_loop().call_later(at_most, self._stop_typing)

    def _stop_typing(self) -> None:
        if self._timer:
            self._timer.cancel()
        if self._typing:
            self._typing.stop()
        self._typing = self._timer = None


class SmallSounds:
    """The small sound, if any, before her next sentence."""

    def __init__(self, controller: CallController, voice: str, folder: Path = ROOT / "sounds", human: bool = True) -> None:
        self.controller = controller
        self.clips: dict[str, list[Path]] = {}
        for f in sorted((folder / voice).glob("*-*.wav")):
            if human or f.stem.startswith("moment"):  # switched off in the call settings: only "one moment" is left
                self.clips.setdefault(f.stem.split("-")[0], []).append(f)
        # At most two of the bigger ones in a call, at turns picked beforehand, so that it never becomes a habit.
        bigger = [k for k in ("throat", "sniff", "cough") if k in self.clips]
        random.shuffle(bigger)
        first = random.randint(3, 5)
        self._plan = dict(zip((first, first + random.randint(5, 8)), bigger))
        self._turn = 0
        self._next_moment = 0.0

    def cough(self) -> Path | None:
        """A cough for right now: a fresh AI is taking over the call, and nobody wonders why she stopped for 3 seconds."""
        self._plan = {turn: kind for turn, kind in self._plan.items() if kind != "cough"}
        return random.choice(self.clips["cough"]) if "cough" in self.clips else None

    def one_moment(self, saying: str, sample_rate: int = 24000) -> list[rtc.AudioFrame]:
        """"One moment.", before she types because her next sentence is still on its way over a slow line."""
        now = asyncio.get_running_loop().time()
        fits = not self.controller.finished and "moment" not in saying.lower() and not GOODBYE.search(saying)
        if "moment" not in self.clips or now < self._next_moment or not fits:
            return []
        self._next_moment = now + MOMENT_AGAIN
        return _frames(random.choice(self.clips["moment"]), sample_rate)

    def next(self, sample_rate: int) -> tuple[str, list[rtc.AudioFrame]]:
        self._turn += 1
        kind = self._plan.pop(self._turn, None)
        if kind not in self.clips:
            kind = None
        if kind and self.controller.is_serious():
            self._plan[self._turn + 2], kind = kind, None  # not now: she has just told her about pain
        if kind is None and "breath" in self.clips and self._turn > 1 and random.random() < 0.3:
            kind = "breath"
        frames = _frames(random.choice(self.clips[kind]), sample_rate) if kind else []
        return (SPOKEN[kind], frames) if frames else ("", [])


def _frames(path: Path, sample_rate: int) -> list[rtc.AudioFrame]:
    with wave.open(str(path)) as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (sample_rate, 1, 2):
            log.warning("%s does not fit the voice (%s Hz, mono, 16 bit)", path, sample_rate)
            return []
        pcm = w.readframes(w.getnframes())
    step = sample_rate // 50 * 2  # 20 ms
    return [rtc.AudioFrame(pcm[i:i + step], sample_rate, 1, step // 2, userdata={SMALL: True})
            for i in range(0, len(pcm) - step + 1, step)]
