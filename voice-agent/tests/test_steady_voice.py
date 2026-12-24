"""Her voice on a slow line, and when she is told to stop. The numbers are from the test call of 23 December, 17:32."""

import asyncio
from types import SimpleNamespace as NS

import numpy as np
import pytest
from livekit import rtc
from livekit.agents.voice import io

from careline_voice import steady_voice
from careline_voice.steady_voice import AHEAD, BREATH, SLICE, SMALL, SteadyVoice, Turn

RATE = 24000


def sound(*seconds):
    """A word, a pause, a word, a pause..."""
    return np.concatenate([np.full(int(s * RATE), 0 if n % 2 else 5000, np.int16) for n, s in enumerate(seconds)])


# --- the sound of one turn, with a clock that is not real ---------------------------------------------

# Seconds after the first piece, and seconds of sound in it. Then where she pauses, in seconds of sound.
SLOW = ([(0, .1), (.01, .24), (.02, .12), (.04, .24), (.05, .12), (.29, .28), (.46, .2), (.8, .12), (.83, .24), (1.82, .32), (2.33, .32),
         (2.52, .12), (2.81, .16), (3.29, .24), (4.78, .48), (5.71, .28), (6.09, .24), (7.42, .36), (7.81, .24), (8.93, .4), (9.4, .32),
         (9.82, .24), (10.62, .28), (12.87, .24), (16.29, .44), (18.1, .44), (18.8, .24), (19.26, .24), (19.35, .04)],
        [(.6, .82), (1.88, 2.08), (2.12, 2.44), (2.68, 2.94), (3.58, 3.92), (5.12, 5.44), (7.04, 7.3)])
SLOW_TEXT = [(0, 0, "Hmm, I hear"), (.83, .84, " you. Now,"), (2.7, 1.8, " let me"), (4.2, 2.8, " ask, are"), (7.0, 3.8, " your eyes clear,"),
             (9.8, 4.8, " or do you see"), (13.8, 5.9, " any blurry spots?")]
GOOD = ([(0, .08), (.23, .12), (.25, .16), (.27, .32), (.28, .2), (.31, .32), (1.13, .2), (1.15, .28), (1.16, .2), (1.31, .2), (1.32, .24),
         (1.38, .28), (1.7, .28), (1.98, .44), (2.3, .24), (2.62, .32), (3.34, .24), (3.73, .32), (3.75, .36)],
        [(.98, 1.1), (3.26, 3.8)])  # "Aww, that melody sweet for my ear! I'm so glad you dey fine."


def pieces(turn):
    arrivals, pauses = turn
    x = np.full(round(sum(s for _, s in arrivals) * RATE), 5000, np.int16)
    for a, b in pauses:
        x[round(a * RATE):round(b * RATE)] = 0
    at = 0
    for t, seconds in arrivals:
        n = round(seconds * RATE)
        yield t, x[at:at + n]
        at += n


def heard(turn, arrivals, text=(), typing=None):
    """When each slice is heard, and if it is part of a word."""
    waiting, now, out, text = list(arrivals), 0.0, [], list(text)
    while not turn.done:
        while text and text[0][0] <= now:
            _, seconds, words = text.pop(0)
            turn.says(words, seconds)
        if typing is not None and turn.is_waiting(now):
            typing.append(now)
        while waiting and waiting[0][0] <= now:
            turn.add(now, waiting.pop(0)[1])
        if not waiting:
            turn.end()
        at = max(now, turn.until)
        for s in turn.due(now):
            out.append((at, s.max() > 0))
            at += SLICE
        now += 0.02
        assert now < 60, "she never finishes"
    return out


def holes(slices):
    return [round(b - a - SLICE, 2) for (a, word), (b, goes_on) in zip(slices, slices[1:]) if word and goes_on and b - a > SLICE + 0.015]


def as_it_comes(arrivals):
    out, end = [], 0.0
    for t, x in arrivals:
        for s in x[:len(x) // 480 * 480].reshape(-1, 480):
            end = max(end, t)
            out.append((end, s.max() > 0))
            end += SLICE
    return out


def test_on_a_slow_line_no_word_is_broken():
    """"Now, let... me ask, a... re your ey... es clear": 9 seconds of holes inside words, in one sentence."""
    before = holes(as_it_comes(pieces(SLOW)))
    assert len(before) >= 9 and sum(before) > 7
    slices = heard(Turn(), pieces(SLOW))
    assert not holes(slices) and len(slices) == pytest.approx(7.3 / SLICE, abs=2)
    assert slices[0][0] < 0.1  # "Hmm, I hear you." does not wait for the rest


def test_on_a_slow_line_she_says_whole_sentences_and_types_in_between():
    """"Hmm, I hear you. (typing) Now, let me ask, are your eyes clear, or do you see any blurry spots?" """
    typing = []
    slices = heard(Turn(), pieces(SLOW), SLOW_TEXT, typing)
    pauses = [(a, b) for (a, _), (b, _) in zip(slices, slices[1:]) if b - a > 1.1]
    assert not holes(slices) and len(pauses) == 1  # not one inside the question
    before, after = pauses[0]
    assert sum(at <= before for at, _ in slices) * SLICE == pytest.approx(2.4, abs=.1)  # "Hmm, I hear you."
    assert before + 1.1 < typing[0] < before + 1.4 and typing[-1] <= after and after - before < 12.5
    assert slices[-1][0] < as_it_comes(pieces(SLOW))[-1][0] + 2.0  # and it is over just as soon


def test_a_short_sentence_is_said_as_soon_as_it_is_here():
    """After a slow turn, "One moment." once waited 2.4 seconds for Google to say that nothing more comes."""
    turn = Turn(1.3)
    slices = heard(turn, [(0, sound(.6)), (.8, sound(.4, .24)), (3.2, sound(0, .1))], [(0, 0, "One"), (.8, 1.1, " moment.")])
    assert slices[0][0] <= .9 and slices[45][0] <= 2.0


def test_nobody_types_while_the_caller_should_answer():
    typing = []
    heard(Turn(1.3), [(0, sound(.6)), (.8, sound(.4, .24)), (6, sound(0, .1))], [(0, 0, "Any"), (.8, 1.1, " fever?")], typing)
    assert not typing


def test_a_sentence_that_has_no_end_is_not_begun():
    """The AI starts over in the middle of it: she stays with what she has said."""
    turn = Turn()
    turn.says("Oh, good. And any", 0.0)
    turn.add(0.0, sound(.5, .15, .5, .3, .4, .15, .3))
    for t in range(40):
        turn.due(t / 50)
    turn.stop(caller_speaks=False)
    assert turn.ended and .85 <= len(turn.slices) * SLICE <= 1.45


@pytest.mark.parametrize("behind", [0.0, 1.5])  # also right after a slow turn
def test_on_a_good_line_she_answers_at_once(behind):
    slices = heard(Turn(behind), pieces(GOOD))
    assert not holes(slices) and slices[0][0] <= (0.3 if not behind else 1.2)
    assert slices[-1][0] <= as_it_comes(pieces(GOOD))[-1][0] + (0.3 if not behind else 1.0)


def test_a_phrase_without_an_end_is_not_waited_for_for_ever():
    slices = heard(Turn(), [(t / 2, sound(.25)) for t in range(20)])  # twice as slow as real, and no pause anywhere
    assert slices[0][0] <= 1.0 and len(slices) > 200


def test_a_breath_is_heard_while_her_words_are_still_on_their_way():
    turn = Turn(line_was=1.5)
    turn.add(0.0, sound(.4), small=True)
    turn.add(0.0, sound(.1))
    assert sum(len(turn.due(t / 50)) for t in range(30)) == 20 and not turn.heard  # all of it, and not one word yet


def test_a_sentence_is_taken_back_before_she_says_it():
    """"Okay, and any fever? Everything is fine." The second one was not true yet."""
    turn = Turn()
    turn.add(0.0, sound(1.0, .4))
    turn.due(0.0)
    assert turn.take_back(1.3)  # its text comes before its sound
    turn.add(0.5, sound(.9, .3))
    turn.end()
    slices = heard(turn, [])
    assert 0.9 < (len(slices) + round(AHEAD / SLICE)) * SLICE < 1.45


def test_what_she_is_already_saying_is_not_taken_back():
    turn = Turn()
    turn.add(0.0, sound(1.0, .4, .8, .3, .6, .3))
    for t in range(90):  # 1.8 seconds later
        turn.due(t / 50)
    assert not turn.take_back(1.4) and not turn.take_back(0.0)
    assert turn.take_back(2.6)
    turn.end()
    assert len(turn.slices) * SLICE == pytest.approx(2.3, abs=0.2)  # she still finishes this one


# --- between the AI and LiveKit -----------------------------------------------------------------------


class Player(io.AudioOutput):
    """Plays in real time, like LiveKit's own."""

    def __init__(self, broken=False):
        super().__init__(label="player", capabilities=io.AudioOutputCapabilities(pause=True), sample_rate=RATE)
        self.broken, self.turns, self._now, self._until, self._over = broken, [], None, 0.0, None

    async def capture_frame(self, frame):
        await super().capture_frame(frame)
        if self.broken:
            raise RuntimeError("no track")
        now = asyncio.get_running_loop().time()
        if self._now is None:
            self._now = NS(start=now, seconds=0.0)
            self.on_playback_started(created_at=now)
        self._now.seconds += frame.duration
        self._until = max(self._until, now) + frame.duration

    def flush(self):
        super().flush()
        if self._now:
            self._over = asyncio.get_running_loop().call_at(self._until, self._finish, False)

    def clear_buffer(self):
        if self._over:
            self._over.cancel()
            self._finish(True)

    def _finish(self, interrupted):
        turn, self._now, self._over = self._now, None, None
        self.turns.append(turn)
        self.on_playback_finished(playback_position=turn.seconds, interrupted=interrupted)


class Session:
    def __init__(self, player):
        self.handlers, self.user_state, self.output = {}, "listening", NS(audio=player)

    def on(self, name, fn):
        self.handlers.setdefault(name, []).append(fn)

    def caller(self, state):
        self.user_state = state
        for fn in self.handlers["user_state_changed"]:
            fn(NS(new_state=state))


def call(broken=False):
    player = Player(broken)
    s = Session(player)
    return s, player, SteadyVoice.put_on(s)


async def says(voice, x, small=False):
    for i in range(0, len(x), 2400):
        part = x[i:i + 2400]
        await voice.capture_frame(rtc.AudioFrame(part.tobytes(), RATE, 1, len(part), userdata={SMALL: True} if small else {}))


async def stop(voice):
    """What LiveKit does when it stops a turn."""
    voice.flush()
    voice.clear_buffer()
    voice.clear_buffer()
    return await asyncio.wait_for(voice.wait_for_playout(), 5)


async def test_she_finishes_her_sentence_when_the_next_one_is_waiting():
    """"Aww, that melody sweet for my ear! I'm" "One moment." "Hmm..." "So, tell me..." """
    _, player, voice = call()
    await says(voice, sound(.3, .15, .3))
    voice.all_here()
    await asyncio.sleep(0.05)
    ev = await stop(voice)
    assert player.turns[0].seconds == pytest.approx(.75, abs=.03) and voice.last.whole and not ev.interrupted


async def test_she_is_heard_typing_until_her_next_sentence_is_here(monkeypatch):
    monkeypatch.setattr(steady_voice, "TYPES_AFTER", 0.2)
    _, player, voice = call()
    now, typing = asyncio.get_running_loop().time, []
    voice.on_waiting = lambda on: typing.append((on, now()))
    voice.says("Okay. And", 0.0)  # the text is here before the first sound
    await says(voice, sound(.3, .3))
    voice.says(" any fever?", 0.6)
    await asyncio.sleep(1.5)
    await says(voice, sound(.3, .3))
    voice.flush()
    await asyncio.wait_for(voice.wait_for_playout(), 3)
    assert [on for on, _ in typing] == [True, False] and .5 < typing[1][1] - typing[0][1] < .9
    assert player.turns[0].seconds == pytest.approx(1.2, abs=.05)


async def test_on_a_very_slow_line_she_says_one_moment_before_she_types(monkeypatch):
    """The call of 23 December, 18:41: "Hello, good evening!", and then half a minute of typing out of nowhere."""
    monkeypatch.setattr(steady_voice, "TYPES_AFTER", 0.7)
    _, player, voice = call()
    now, done = asyncio.get_running_loop().time, []
    clip = [rtc.AudioFrame(sound(.02).tobytes(), RATE, 1, 480) for _ in range(20)]
    voice.one_moment = lambda text: [] if done else done.append((text, now())) or clip
    voice.on_waiting = lambda on: done.append((on, now()))
    voice.says("Hello! This", 0.0)
    await says(voice, sound(.3, .3))
    await asyncio.sleep(2.6)
    await says(voice, sound(.3, .3))
    voice.flush()
    await asyncio.wait_for(voice.wait_for_playout(), 3)
    (text, said), (typing, since), (stopped, _) = done
    assert text == "Hello! This" and typing and not stopped and 1.0 < since - said < 1.3  # her words, a pause, the keyboard
    assert player.turns[0].seconds == pytest.approx(1.2 + .4, abs=.05)


async def test_two_sentences_have_a_breath_in_between():
    _, player, voice = call()
    for _ in range(2):
        await says(voice, sound(.2))
        voice.flush()
        await voice.wait_for_playout()
    first, second = player.turns
    assert second.start - first.start - first.seconds == pytest.approx(BREATH, abs=.08)


async def test_she_stops_after_a_phrase_when_the_caller_speaks():
    s, player, voice = call()
    await says(voice, sound(.3, .15, .3, .15, 3.0))
    voice.all_here()
    await asyncio.sleep(0.05)
    s.caller("speaking")
    await stop(voice)
    assert player.turns[0].seconds < 1.0 and voice.last.gave_way and not voice.last.whole


async def test_she_also_gives_way_while_she_is_only_finishing():
    s, player, voice = call()
    await says(voice, sound(.3, .15, .3, .15, .3, .15, 3.0))
    voice.all_here()
    await asyncio.sleep(0.05)
    asyncio.get_running_loop().call_later(0.05, s.caller, "speaking")
    await stop(voice)
    assert player.turns[0].seconds < 2.2 and voice.last.gave_way


async def test_a_noise_is_no_reason_to_stop():
    """Google thinks it heard her, our own detector heard nobody."""
    s, player, voice = call()
    await says(voice, sound(.3, .15, .3))
    voice.all_here()
    await asyncio.sleep(0.05)
    voice.caller_cut_in()
    await stop(voice)
    assert player.turns[0].seconds == pytest.approx(.75, abs=.03)


async def test_when_the_rest_never_comes_she_stops_after_a_whole_phrase():
    _, player, voice = call()
    await says(voice, sound(.4, .15, .2))  # "Okay, and... yo"
    await asyncio.sleep(0.02)
    await stop(voice)
    assert player.turns[0].seconds == pytest.approx(.55, abs=.05) and not voice.last.whole


async def test_a_held_turn_is_not_heard_until_the_caller_is_quiet():
    _, player, voice = call()
    voice.pause()
    await says(voice, sound(.3))
    voice.flush()
    await asyncio.sleep(0.1)
    assert not player.turns and player._now is None
    voice.resume()
    await asyncio.wait_for(voice.wait_for_playout(), 2)
    assert player.turns[0].seconds == pytest.approx(.3, abs=.03)
    voice.pause()
    await says(voice, sound(.3))
    ev = await stop(voice)  # the caller goes on talking: the answer is dropped
    assert len(player.turns) == 1 and ev.interrupted and ev.playback_position == 0


async def test_nothing_goes_on_after_the_line_is_closed():
    s, player, voice = call()
    await says(voice, sound(3.0))
    voice.all_here()
    await asyncio.sleep(0.05)
    s._closing = True
    await stop(voice)
    assert player.turns[0].seconds <= AHEAD + 0.1


async def test_a_taken_back_answer_never_takes_the_next_sentence_with_it():
    """The rehearsal of 24 December: she was interrupted, and her outdated answer was here with all of its sound before its first word
    of text. It was said, and "Chinedu's phone is ringing now", the sentence after it, was never heard."""
    _, player, voice = call()
    await says(voice, sound(.3, .2, .3))
    voice.all_here()
    voice.flush()
    voice.new_turn()
    assert voice.take_back(0.0)
    voice.says("I hear you.", 0.0)
    await asyncio.wait_for(voice.wait_for_playout(), 2)
    assert not player.turns
    voice.new_turn()
    voice.says("Chinedu's phone is ringing now.", 0.0)
    assert voice.last.text == "I hear you."
    await says(voice, sound(.4))
    voice.flush()
    await asyncio.wait_for(voice.wait_for_playout(), 2)
    assert player.turns[0].seconds == pytest.approx(.4, abs=.03) and voice.last.text == "Chinedu's phone is ringing now."


async def test_nothing_is_promised_when_a_sentence_can_no_longer_be_left_out():
    _, player, voice = call()
    await says(voice, sound(.8))
    voice.all_here()
    voice.flush()
    voice.new_turn()
    assert not voice.take_back(.7)  # there is no pause in front of it any more
    await asyncio.wait_for(voice.wait_for_playout(), 2)
    assert player.turns[0].seconds == pytest.approx(.8, abs=.03)


@pytest.mark.parametrize("broken", [False, True])
async def test_livekit_is_always_told_that_a_turn_is_over(broken):
    """Otherwise it waits for ever, and the whole call is silent from then on."""
    _, player, voice = call(broken)
    await says(voice, sound(.1))
    voice.flush()
    await asyncio.wait_for(voice.wait_for_playout(), 2)
    await says(voice, sound(.3, .2))
    voice.new_turn()
    voice.take_back(0.0)
    voice.flush()
    await asyncio.wait_for(voice.wait_for_playout(), 2)
    await says(voice, np.zeros(0, np.int16))
    await stop(voice)
    voice.flush()
    await asyncio.wait_for(voice.wait_for_playout(), 2)
    assert len(player.turns) == (0 if broken else 1) and voice.left() == 0
