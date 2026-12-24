"""Her voice stays whole on a slow line, and she finishes what she is saying.

Google sends her voice in small pieces. On a weak network they come late, and a player that plays each piece as it comes
leaves a hole in the middle of a word every time: "Hel... lo, how a... re you". On the call of 23 December, 17:32, one
sentence had 12 such holes, 9 seconds in all.

So a phrase (what she says in one breath, between two short silences) is played only when the whole of it is here, and on a
slow line the whole sentence. While the next one is on its way, she is heard typing, or just seems to think for a moment. That
call, played like this, has no hole inside a word, and on a good line she answers 0.04 seconds later than before.

LiveKit also stops her the moment the AI begins another sentence: "that melody sweet for..." "One moment." "Let me..."
Here she first finishes the one she is in. Only when the caller speaks does she stop early, after a phrase, as people do.

She used to stop only when Google noticed the caller. But a phone makes the caller quieter while she speaks, so that she does not hear
herself, and Google then often noticed nothing: on 24 December she went on to the end while somebody tried to get a word in. So our
own detector is enough: whoever speaks over her for GIVES_WAY seconds gets the word. A "yes" or "mm-hm" is shorter."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable

import numpy as np
from livekit import rtc
from livekit.agents.voice import io

log = logging.getLogger("careline.voice")

SLICE = 0.02  # seconds: the sound is looked at, and handed on, in slices of this length
QUIET = (32768 * 10 ** (-45 / 20)) ** 2  # -45 dB: between her words it is as good as silent
PAUSE = 6  # quiet slices in a row, 0.12 s: a phrase is over
AHEAD = 0.25  # seconds given to the player in advance. All the rest can still be taken back
SLOW = 0.6  # seconds: the line has fallen this far behind real time
LONGEST = 2.2  # seconds: a phrase that is longer than this may start before its end is here
SENTENCE = 6.0  # seconds: her longest sentences. On a slow line she starts when so much can be said without a hole
PATIENCE = 12.0  # seconds without a word: then she goes on with what is here, even if it is only a part of the sentence
IN_SENTENCE = 6.0  # the same when she has already begun that sentence
TYPES_AFTER = 1.2  # seconds of waiting between two sentences: then she is heard typing
BREATH = 0.25  # seconds between two sentences that come right after each other
AT_MOST = 12.0  # seconds to finish a sentence after she was told to stop (see INTERRUPTION_TIMEOUT in worker.py)
GIVES_WAY = 0.7  # seconds that the caller must speak, with the quarter of a second it takes to notice that they have stopped
GIVES_WAY_LATER = 1.4  # in a noisy place, where she has stopped for nothing before
HELLO_FIRST = 3.0  # people say "hello?" as they pick up: that does not stop her first words
SMALL = "small_sound"  # marks a breath or a cough: heard at once, while her words are still on their way
FULL_STOP = re.compile(r"[.!?…]+(?=\s|$)")


class Turn:
    """The sound of one turn of hers, and how much of it may be played now. The time is handed in, so that a recorded call can
    be run through it (tests/test_steady_voice.py)."""

    def __init__(self, line_was: float = 0.0) -> None:
        self.line_was = line_was  # seconds the line fell behind on the turns before
        self.behind = 0.0  # and on this one, at worst
        self.slices: list[np.ndarray] = []
        self.loud: list[float] = []
        self.pause: list[bool] = []  # up to and with this slice, phrases are complete
        self.at = 0  # the next slice to be played
        self.until = 0.0  # when all that was given to the player will have been heard
        self.ended = False  # nothing more will come, or nothing more is wanted
        self.whole = True  # all she had to say was heard
        self.gave_way = False  # she stopped because the caller spoke
        self.told_to_stop = self.at_once = self.handed_over = False
        self.rate = 24000
        self._small = 0  # slices of a breath or a cough in front of her words
        self._first_word: int | None = None
        self._began = 0.0
        self._quiet = 0
        self._last_pause = -1
        self._rest = np.empty(0, np.int16)
        self._ready_to = 0  # complete phrases, on their way to the player
        self._open = False  # she is in a phrase whose end was not here when it started
        self._no_further: int | None = None  # see take_back()
        self._marks: list[float] = []  # where the text says that sentences end, in seconds of her sound
        self._sentence = 0  # sentences are here up to this slice
        self._text_ends = self._asked = False  # with a full stop, or with a question, as far as it is here
        self.text, self.has_text = "", False
        self._arrived: list[tuple[float, int]] = []

    # --- sound comes in -------------------------------------------------------------------------------

    def add(self, now: float, samples: np.ndarray, rate: int = 24000, small: bool = False) -> None:
        if self.ended:
            return
        self.rate = rate
        if not small:
            if len(self.slices) == self._small:
                self._began = now
            self.behind = max(self.behind, self._is_behind(now))
            self._arrived.append((now, len(self.slices) - self._small))
        size = int(rate * SLICE)
        x = np.concatenate([self._rest, samples])
        whole = len(x) // size * size
        self._rest = x[whole:]
        for s in x[:whole].reshape(-1, size):
            self._append(s, small)
            if self.ended:
                return
        self._find_sentences()

    def _append(self, s: np.ndarray, small: bool = False) -> None:
        k = len(self.slices)
        self.loud.append(float(np.mean(s.astype(np.float32) ** 2)))
        self._quiet = self._quiet + 1 if self.loud[k] < QUIET and not small else 0
        self.slices.append(s)
        self.pause.append(small or self._quiet >= PAUSE)
        if self.pause[k]:
            self._last_pause = k
        if small:
            self._small = k + 1
        elif self._first_word is None and self.loud[k] >= QUIET:
            self._first_word = k
        if self._no_further is not None and k >= self._no_further:
            if self.pause[k]:
                self._cut(k + 1)
            elif k >= self._no_further + 75:  # 1.5 s, and she never stops for breath
                self._cut(self._no_further + 15)

    def says(self, text: str, seconds: float) -> None:
        """The next piece of her text. It comes shortly before the sound that belongs to it, which begins after `seconds`."""
        self.text += text
        for stop in FULL_STOP.finditer(text):
            self._marks.append(seconds + len(text[:stop.start()].split()) * 0.4)
        self._text_ends, self._asked = bool(FULL_STOP.search(text.rstrip()[-1:])), text.rstrip()[-1:] == "?"
        self._find_sentences()

    def _find_sentences(self) -> None:
        """The pause that goes with each full stop. In 14 sentences of three real calls it began 0.3 s earlier to 0.9 s later."""
        while self._marks:
            first = max(self._sentence, self._small + int((self._marks[0] - 0.4) / SLICE), 0)
            last = self._small + int((self._marks[0] + 1.5) / SLICE)
            quiet = 0
            for k in range(first, min(last, len(self.loud))):
                quiet = quiet + 1 if self.loud[k] < QUIET else 0
                if quiet == 10:  # 0.2 s: a comma is often shorter
                    self._sentence = k + 1
                    break
            else:
                k, words = len(self.loud), sum(x >= QUIET for x in self.loud[self._sentence:])
                if self._text_ends and len(self._marks) == 1 and self._quiet >= PAUSE and k >= first - 20 and words > 5:
                    self._sentence = k  # all the text that is here has been said, and she is silent
                elif k < last:
                    return  # not here yet
            self._marks.pop(0)

    def end(self) -> None:
        """No more sound will come."""
        if self.ended:
            return
        if len(self._rest):
            self._append(np.pad(self._rest, (0, int(self.rate * SLICE) - len(self._rest))))
        if self._no_further is not None and not self.ended:
            self._cut(self._no_further + 15)
        self.ended = True

    def _is_behind(self, now: float) -> float:
        return now - self._began - (len(self.slices) - self._small) * SLICE

    def _speed(self, now: float) -> float:
        """Seconds of sound that arrive in one second, over the last four. 0: not known yet."""
        then, had = next(((t, n) for t, n in self._arrived if t >= now - 4), (now, 0))
        return min(1.0, (len(self.slices) - self._small - had) * SLICE / (now - then)) if now - then > 0.6 else 0.0

    # --- sound goes out -------------------------------------------------------------------------------

    def due(self, now: float) -> list[np.ndarray]:
        """The slices the player gets now."""
        out = []
        while self.until - now < AHEAD and self._may_go_on(now):
            out.append(self.slices[self.at])
            self._open = self._open and not self.pause[self.at]
            self.at += 1
            self.until = max(self.until, now) + SLICE
        return out

    def _may_go_on(self, now: float) -> bool:
        here = len(self.slices) - self.at
        if not here:
            return False
        if self.ended or self._open or self.at < self._ready_to:
            return True
        slow = max(self.behind, self.line_was, self._is_behind(now)) > SLOW
        first = self._first_word is None or self.at <= self._first_word
        ready = self._last_pause + 1 - self.at
        enough = min(LONGEST, max(0.5 if first else 1.0, self.line_was))
        if slow:
            if self._sentence > self.at:
                self._ready_to = self._sentence
                return True
            enough = max(LONGEST, SENTENCE * (1 - self._speed(now)) + 1.0)
            quick = first and ready * SLICE <= 1.2  # "Hmm," "Ah," "Okay,": people do pause after it
            patience = PATIENCE if first or self._between_sentences() else IN_SENTENCE
            if ready > 0 and not quick and here * SLICE < enough and now - max(self.until, self._began) < patience:
                return False
        if ready > 0:
            self._ready_to = self._last_pause + 1
            return True
        self._open = here * SLICE >= enough
        return self._open

    def _between_sentences(self) -> bool:
        """She has said one to its end, and nothing of the next."""
        return self.at >= self._sentence > 0 and sum(x >= QUIET for x in self.loud[self._sentence:self.at]) <= 5  # a click

    def is_waiting(self, now: float) -> bool:
        """Her next sentence is on its way. When a question has been said it is the caller's turn, and nobody types."""
        asked = self._asked and not self._marks
        return (not self.done and not asked and len(self.slices) > self._small and now - max(self.until, self._began) > TYPES_AFTER
                and (not self.heard or self._between_sentences()))

    def takes_long(self, now: float) -> bool:
        """Not even half of her voice comes through."""
        return self._speed(now) < 0.5

    @property
    def done(self) -> bool:
        return self.ended and self.at >= len(self.slices)

    @property
    def heard(self) -> bool:
        """At least the beginning of a word."""
        return self._first_word is not None and self.at > self._first_word

    def left(self, now: float) -> float:
        return max(0.0, self.until - now) + (len(self.slices) - self.at) * SLICE

    # --- where she stops ------------------------------------------------------------------------------

    def stop(self, caller_speaks: bool, all_here: bool = False) -> None:
        """She was told to stop. `all_here`: the AI had finished this turn, it only has not been heard yet."""
        if caller_speaks:
            self.gave_way = not self.done
            near = range(self.at, min(self.at + 50, len(self.slices))) if self.heard else ()  # within a second
            gap = next((k for k in near if max(self.loud[k:k + 3]) < QUIET), None)
            if gap is None:
                gap = min(near, key=self.loud.__getitem__, default=self.at - 1)
            return self._cut(gap + 1)
        if all_here:
            self.end()
        end = len(self.slices)
        if not self.ended:  # the rest of this turn will never come
            end = self._last_pause + 1 if self._last_pause >= self.at else end if self._open else self.at
            if self.heard and (self._sentence >= self.at or self._between_sentences()):
                end = max(self.at, self._sentence)  # and she does not begin a sentence that has no end
            self.whole = self._no_further is not None
        if (end - self.at) * SLICE > AT_MOST:
            end = next((k + 1 for k in range(self.at + int(AT_MOST / SLICE), self.at, -1) if self.pause[k]), end)
        self._cut(end)

    def take_back(self, seconds: float) -> bool:
        """The sentence that begins about here must not be heard, only what is in front of it. Its text comes up to a second
        before its sound, so mostly not one word of it is here yet. False: too late, she is already saying it."""
        if seconds < 0.1:  # the first sentence
            if self.heard:
                return False
            self._no_further = 0
            self._cut(self.at)
            return True
        self._no_further = max(0, self._small + int(seconds / SLICE) - 15)
        for k in range(self._no_further, len(self.slices)):
            if self.pause[k]:
                if max(self.loud[k + 1:self.at], default=0.0) >= QUIET:
                    self._no_further = None
                    return False
                self._cut(k + 1)
                break
        else:
            if self.ended and max(self.loud[max(self._no_further, self.at):], default=0.0) >= QUIET:  # nothing more comes in that could be left out
                self._no_further = None
                return False
        return True

    def silence(self) -> None:
        """Not one more sound."""
        self.at_once = True
        self._cut(self.at)

    def _cut(self, end: int) -> None:
        end = min(max(end, self.at), len(self.slices))
        if self._no_further is None:  # else the rest was taken back on purpose
            self.whole = self.whole and max(self.loud[end:], default=0.0) < QUIET
        if end > self.at and self.loud[end - 1] >= QUIET:  # in the middle of a word: at least it fades away
            for back, volume in enumerate((0.15, 0.4, 0.7), 1):
                if end - back >= self.at:
                    self.slices[end - back] = (self.slices[end - back] * volume).astype(np.int16)
        del self.slices[end:], self.loud[end:], self.pause[end:]
        self._last_pause, self.ended = min(self._last_pause, end - 1), True


class SteadyVoice(io.AudioOutput):
    """Sits between the AI and LiveKit's own player."""

    def __init__(self, player: io.AudioOutput, session) -> None:
        super().__init__(label="SteadyVoice", next_in_chain=player, sample_rate=player.sample_rate,
                         capabilities=io.AudioOutputCapabilities(pause=True))
        self._session = session
        self._turns: list[Turn] = []  # the one that is being heard comes first
        self._coming = False  # the last of them is still coming in
        self._all_here = False  # the AI has sent all of it
        self._cut_in = False  # Google heard the caller speak over it
        self._its: Turn | None = None  # the turn whose text is coming in. None: its sound has not begun
        self._text: list[tuple[str, float]] = []  # its first words, until then
        self._leave_out: float | None = None  # and the sentence to take back
        self._text_first = False
        self.on_waiting: Callable[[bool], None] = lambda waiting: None  # her next sentence is on its way, and it takes a while
        self.one_moment: Callable[[str], list[rtc.AudioFrame]] = lambda text: []  # and what she says before she types
        self._caller_began = self._she_began = self._she_ended = self._first_began = 0.0
        self._gives_way, self._look = GIVES_WAY, None
        self._line_was = 0.0
        self._paused_at: float | None = None
        self._playing: asyncio.Task | None = None
        self.last = Turn()  # the last one that was heard
        self.worst = 0.0  # seconds: how late her sound came, for the call log
        session.on("user_state_changed", self._on_user)
        session.on("close", lambda _: self._playing and self._playing.cancel())

    @classmethod
    def put_on(cls, session) -> SteadyVoice | None:
        """After session.start(): only then is there a player."""
        if session.output.audio is None:
            return None
        session.output.audio = voice = cls(session.output.audio, session)
        return voice

    # --- from the AI ----------------------------------------------------------------------------------

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        await super().capture_frame(frame)
        if not self._coming:
            self._coming, self._all_here, self._cut_in = True, False, False
            self._turns.append(Turn(self._line_was))
            if self._text_first or self._text or self._leave_out is not None:
                self._its = turn = self._turns[-1]
                turn.has_text, self._text_first = True, False
                for text, seconds in self._text:
                    turn.says(text, seconds)
                self._text = []
                if self._leave_out is not None:
                    turn.take_back(self._leave_out)
                    self._leave_out = None
        self.add(frame)
        if self._playing is None or self._playing.done():
            self._playing = asyncio.create_task(self._play())

    def add(self, frame: rtc.AudioFrame) -> None:
        if self._coming and self._turns:  # else the rest of it was taken back, and she has finished
            self._turns[-1].add(_now(), np.frombuffer(frame.data, np.int16), frame.sample_rate, SMALL in frame.userdata)

    def says(self, text: str, seconds: float) -> None:
        """The next piece of her text, and where in her sound it belongs."""
        if self._its:
            self._its.says(text, seconds)
        else:
            self._text.append((text, seconds))

    def all_here(self) -> None:
        """The AI has sent this turn to its end."""
        self._all_here = True

    def flush(self) -> None:
        super().flush()
        if self._coming and self._turns:
            # When LiveKit stops her, clear_buffer() follows at once, and then this is not the real end of her sentence.
            asyncio.get_running_loop().call_soon(self._turns[-1].end)
        elif not self._turns:
            self.next_in_chain.flush()  # words without a sound must not be shown with the next sentence
        self._coming = False

    # --- when she must stop ---------------------------------------------------------------------------

    def clear_buffer(self) -> None:
        if not self._turns or self._turns[-1].told_to_stop:
            return
        turn = self._turns[-1]
        turn.told_to_stop = True
        if self._paused_at is not None or getattr(self._session, "_closing", False):
            return self._silence(turn)  # nothing is being heard right now, or nobody is there any more
        turn.stop(self._session.user_state == "speaking" or self._cut_in, self._all_here)

    def caller_cut_in(self) -> None:
        """Google heard the caller. Our own detector must have heard them too: a door is no reason to stop."""
        self._cut_in = self._caller_began > self._she_began > 0

    def new_turn(self) -> None:
        """The text of her next turn begins. Mostly it is here before the sound. But while the caller speaks, the whole answer waits,
        and then all of its sound can come first: a sentence to take back is in that turn, and never in the one after it."""
        self._leave_out, self._text = None, []
        self._its = self._turns[-1] if self._turns and not self._turns[-1].has_text else None
        self._text_first = self._its is None
        if self._its:
            self._its.has_text = True

    def take_back(self, seconds: float) -> bool:
        if self._its:
            if self._all_here and self._its is (self._turns or [None])[-1]:
                self._its.end()
            return self._its in self._turns and self._its.take_back(seconds)
        self._leave_out = seconds
        return True

    def silence(self) -> None:
        """At once: nobody is listening any more, or the sound itself is broken."""
        for turn in self._turns:
            self._silence(turn)

    def _silence(self, turn: Turn) -> None:
        turn.silence()
        if turn.handed_over:
            self.next_in_chain.clear_buffer()

    def _on_user(self, ev) -> None:
        if ev.new_state == "speaking":
            self._caller_began = _now()
            self._look_again(self._gives_way)

    def _look_again(self, seconds: float) -> None:
        if self._look:
            self._look.cancel()
        self._look = asyncio.get_running_loop().call_later(seconds, self._give_way)

    def _give_way(self) -> None:
        """The caller goes on talking while she is heard: she stops, also when Google has not noticed anything."""
        self._look = None
        if self._session.user_state != "speaking" or getattr(self._session, "_closing", False) or not getattr(self._session, "vad", True):
            return  # without our own detector LiveKit also says "speaking" when only her next sentence begins
        turn, now = self._turns[0] if self._turns else None, _now()
        over = now - max(self._caller_began, self._she_began)  # so long they have both been speaking
        if turn and turn.heard and not turn.done and not turn.gave_way and self._paused_at is None:
            if not turn.told_to_stop and (over < self._gives_way - 0.01 or now - self._first_began < HELLO_FIRST):
                return self._look_again(0.1)
            if not turn.told_to_stop:
                try:
                    self._session.interrupt(force=True)
                except RuntimeError:
                    pass  # LiveKit has finished with this turn already: only its sound is left
            turn.told_to_stop = True
            turn.stop(caller_speaks=True)
        self._look_again(0.1)

    def was_only_a_noise(self) -> None:
        """She stopped, and nobody had said anything."""
        self._gives_way = GIVES_WAY_LATER

    def pause(self) -> None:
        super().pause()
        self._paused_at = self._paused_at or _now()

    def resume(self) -> None:
        super().resume()
        if self._paused_at is not None:
            for turn in self._turns:
                turn.until += _now() - self._paused_at
            self._paused_at = None

    # --- to the player --------------------------------------------------------------------------------

    @property
    def turn_is_over(self) -> bool:
        """Nothing more is wanted of the turn that is coming in."""
        return not self._turns or self._turns[-1].ended

    @property
    def is_heard(self) -> bool:
        """She has begun to say the turn that is coming in."""
        return bool(self._turns) and self._turns[-1].heard

    @property
    def is_coming(self) -> bool:
        """There is something she is saying, or about to say."""
        return bool(self._turns)

    @property
    def playing_until(self) -> float:
        return max((t.until for t in self._turns), default=0.0)

    def left(self) -> float:
        """Seconds until all that is here will have been heard."""
        return sum(t.left(_now()) for t in self._turns)

    async def _play(self) -> None:
        while self._turns:
            turn = self._turns[0]
            try:
                await self._play_one(turn)
            except Exception:
                log.exception("her voice could not be played")
                self.on_playback_finished(playback_position=0.0, interrupted=True)  # or LiveKit waits for ever
            self._line_was = max(self._line_was * 0.85, min(turn.behind, 1.5))
            self.worst = max(self.worst, turn.behind)
            self._turns.remove(turn)

    async def _play_one(self, turn: Turn) -> None:
        player, begun, waiting = self.next_in_chain, False, False
        await asyncio.sleep(self._she_ended + BREATH - _now())
        try:
            while not turn.done:
                for s in turn.due(_now()) if self._paused_at is None else []:
                    if not begun:
                        begun, self._she_began = True, _now()
                        self._first_began = self._first_began or self._she_began
                    await player.capture_frame(rtc.AudioFrame(s.tobytes(), turn.rate, 1, len(s)))
                wait = turn.is_waiting(_now()) and self._paused_at is None
                if wait and not waiting and turn.takes_long(_now()) and (words := self.one_moment(turn.text)):
                    begun = True
                    for frame in words:
                        await player.capture_frame(frame)
                    turn.until = _now() + sum(f.duration for f in words)
                elif wait != waiting:
                    waiting = wait
                    self.on_waiting(waiting)
                if not turn.done:
                    await asyncio.sleep(SLICE)
        finally:
            if waiting:
                self.on_waiting(False)
        self.last = turn
        if begun and not turn.whole:
            player._mark_input_truncated()  # so that only the words she has said are written down
        player.flush()
        if not begun:
            return self.on_playback_finished(playback_position=0.0, interrupted=True)
        turn.handed_over = True
        if turn.at_once:
            player.clear_buffer()
        async with asyncio.timeout(max(0.0, turn.until - _now()) + 15):
            await player.wait_for_playout()
        self._she_ended = _now()


def _now() -> float:
    return asyncio.get_running_loop().time()
