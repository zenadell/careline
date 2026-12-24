"""Hears when her voice gets stuck.

On a real call the voice model played "Haha, I'm doing great" four times and then only noise, while its text went on
normally. No error comes with that and the text looks fine, so the sound itself is checked: is this a second of speech we
have heard before, although the words are new? The same words again are no fault: one voice says one sentence almost the
same way each time."""

from __future__ import annotations

import re
from collections import Counter, deque

import numpy as np
from livekit import rtc

RATE = 24000  # what Gemini sends
HOP, SIZE = 480, 960  # a print of the sound every 20 ms, each taken over 40 ms
SECOND = 50  # prints
KEEP = 20 * SECOND
EVERY = 12  # prints between two checks: about a quarter of a second
ALIKE = 0.93  # measured on real calls: different sentences reach 0.82 at most, the stuck voice 0.97
QUIET = np.log(1e6)  # anything below this counts as silence


def _filters(bands: int = 20, low: float = 120, high: float = 6000) -> np.ndarray:
    """Splits the sound into bands the way an ear does: narrow for low tones, wide for high ones."""
    def mel(f):
        return 2595 * np.log10(1 + np.asarray(f) / 700)
    edges, tones = np.linspace(mel(low), mel(high), bands + 2), mel(np.fft.rfftfreq(SIZE, 1 / RATE))
    return np.array([np.clip(np.minimum((tones - a) / (b - a), (c - tones) / (c - b)), 0, None)
                     for a, b, c in zip(edges, edges[1:], edges[2:])]).T


FILTERS, SHAPE = _filters(), np.hanning(SIZE)


class VoiceCheck:
    def __init__(self) -> None:
        self._turns: deque[str] = deque([""], maxlen=8)
        self._samples = np.empty(0)
        self._prints = np.empty((0, FILTERS.shape[1]), np.float32)
        self._unchecked = self._same = 0

    def new_turn(self) -> None:
        self._turns.append("")

    def says(self, text: str) -> None:
        """Everything she says in this turn, as far as it is known. It comes about a second before its sound."""
        self._turns[-1] = text

    def is_stuck(self, frame: rtc.AudioFrame) -> bool:
        if frame.sample_rate != RATE:
            return False
        self._samples = np.append(self._samples, np.frombuffer(frame.data, np.int16))
        new = (len(self._samples) - SIZE) // HOP + 1
        if new < 1:
            return False
        pieces = np.lib.stride_tricks.sliding_window_view(self._samples, SIZE)[::HOP][:new]
        power = np.abs(np.fft.rfft(pieces * SHAPE)) ** 2 @ FILTERS
        self._prints = np.concatenate([self._prints, np.log(power + np.exp(QUIET)).astype(np.float32)])[-KEEP:]
        self._samples = self._samples[new * HOP:]
        self._unchecked += new
        if self._unchecked < EVERY:
            return False
        self._unchecked = 0
        self._same = self._same + 1 if self._heard_before() else 0
        return self._same > 1 and self._words_are_new()

    def _heard_before(self) -> bool:
        """The last second of sound is just like an earlier one."""
        if len(self._prints) < 2 * SECOND:
            return False
        seconds = np.lib.stride_tricks.sliding_window_view(self._prints, SECOND, axis=0)
        speech = (seconds.mean(axis=1) > QUIET + 2.5).mean(axis=1) > 0.6
        if not speech[-1]:
            return False
        seconds = seconds - seconds.mean(axis=2, keepdims=True)
        seconds = seconds.reshape(len(seconds), -1)
        now, before = seconds[-1], seconds[:-SECOND]
        alike = before @ now / (np.linalg.norm(before, axis=1) * np.linalg.norm(now) + 1e-6)
        return bool((alike * speech[:-SECOND]).max() > ALIKE)

    def _words_are_new(self) -> bool:
        """No three words in a row of this turn were said before."""
        runs = [[tuple(w[i:i + 3]) for i in range(len(w) - 2)] for w in (re.findall(r"\w+", t.lower()) for t in self._turns)]
        times = Counter(r for turn in runs for r in turn)
        return all(times[r] == 1 for r in runs[-1])
