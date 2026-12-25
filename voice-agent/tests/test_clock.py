"""She knows how late it is, what day it is and what is celebrated, and she makes of it what a person would."""

import re
from datetime import date, datetime
from pathlib import Path

import pytest

from careline_voice import clock
from careline_voice.agent import CareLineAgent
from careline_voice.backend import LocalBackend
from careline_voice.controller import CallController
from careline_voice.call_flow import asks
from careline_voice.call_flow import says_goodbye
from careline_voice.prompts import checkin_instructions, emergency_instructions, family_alert_instructions
from careline_voice.schema import CallType, Language, SymptomReport

DATA = Path(__file__).parent.parent / "data" / "demo_patients.json"
CHRISTMAS_NIGHT = datetime(2026, 12, 25, 1, 17, tzinfo=clock.LAGOS)
CHRISTMAS_DAY = datetime(2026, 12, 25, 14, 0, tzinfo=clock.LAGOS)
ORDINARY = datetime(2026, 12, 16, 10, 0, tzinfo=clock.LAGOS)


@pytest.fixture
def backend(tmp_path):
    return LocalBackend(DATA, tmp_path)


def second_turn(script: str) -> str:
    return re.search(r'They answer "Yes, this is .*?-> you: "(.+)"', script)[1]


def test_christmas_night_at_one(backend):
    """The user's call of 25 December, 01:10: "good morning", then the heat, then the symptoms."""
    script = checkin_instructions(backend.patients["p_amaka"], at=CHRISTMAS_NIGHT)
    assert "good morning!" not in script and 'First words: "Hello! This is CareLine' in script
    for _ in range(20):
        says = second_turn(checkin_instructions(backend.patients["p_amaka"], at=CHRISTMAS_NIGHT))
        assert "Happy Christmas!" in says and "past one at night" in says and re.search(r"keeping you up|not sleeping", says) and says.count("?") <= 2
    assert "Stay with that until you understand it" in script and "Good night, bye bye!" in script


def test_an_ordinary_morning_has_neither(backend):
    script = checkin_instructions(backend.patients["p_amaka"], at=ORDINARY)
    assert "Hello, good morning!" in script and "TODAY IS" not in script and "IT IS NIGHT" not in script and "Christmas" not in script


@pytest.mark.parametrize("at", [CHRISTMAS_NIGHT, CHRISTMAS_DAY, ORDINARY, datetime(2027, 3, 28, 22, 5, tzinfo=clock.LAGOS)])
@pytest.mark.parametrize("lang", list(Language))
def test_no_guard_cuts_off_what_she_says_about_the_day(backend, at, lang):
    p = backend.patients["p_amaka"].model_copy(update={"language": lang})
    c = CallController(backend, CallType.CHECKIN, p)
    c.heard = ["Yes, this is Amaka.", "I am feeling fine."]
    agent = CareLineAgent(c, "x")
    for _ in range(12):
        script = checkin_instructions(p, at=at)
        assert "{" not in script and "None" not in script and "!!" not in script
        line = second_turn(script)
        assert agent._slip(line, ended=True) is None and asks(line), line
        bye = re.search(r'a warm goodbye in a few words \("(.+?)"\)', script)[1]
        assert says_goodbye(bye) and agent._slip(bye, ended=True) is None, bye


def test_every_day_of_two_years_makes_a_script(backend):
    p = backend.patients["p_hauwa"]
    for day in range(730):
        at = datetime.fromtimestamp(CHRISTMAS_DAY.timestamp() + day * 86400 + (day % 24) * 3600, clock.LAGOS)
        script = clock.right_now(at, p) + clock.small_talk(at, p) + "".join(clock.goodbyes(at, p))
        assert "None" not in script and clock.spoken(at)


@pytest.mark.parametrize("day, wish", [
    (date(2026, 12, 24), "Merry Christmas in advance"), (date(2026, 12, 25), "Happy Christmas"), (date(2026, 12, 28), "Compliments of the season"),
    (date(2026, 12, 31), "Happy New Year in advance"), (date(2027, 1, 1), "Happy New Year"), (date(2027, 1, 7), "Happy New Year"),
    (date(2027, 1, 8), None), (date(2027, 3, 7), "Happy Mother's Day"), (date(2027, 3, 26), "A blessed Good Friday"), (date(2027, 3, 28), "Happy Easter"),
    (date(2027, 3, 29), "Happy Easter"), (date(2027, 3, 9), None), (date(2027, 3, 10), "Happy Sallah"), (date(2027, 10, 1), "Happy Independence Day")])
def test_the_calendar(day, wish):
    o = clock.occasion(day)
    assert (o.wish if o else None) == wish and (not o or all(o.was_wished(o.wish_in(lang)) for lang in Language))


def test_easter_is_right():
    assert [clock.easter(y) for y in (2025, 2026, 2027, 2028)] == [date(2025, 4, 20), date(2026, 4, 5), date(2027, 3, 28), date(2028, 4, 16)]


@pytest.mark.parametrize("hour, minute, words", [
    (1, 17, "past one at night"), (0, 10, "past midnight"), (23, 50, "almost midnight"), (4, 30, "past four in the morning"), (12, 0, "twelve in the afternoon"),
    (15, 45, "almost four in the evening"), (18, 30, "past six in the evening"), (22, 2, "ten at night"), (11, 50, "almost twelve in the afternoon")])
def test_the_hour_as_people_say_it(hour, minute, words):
    assert clock.spoken(datetime(2026, 12, 16, hour, minute, tzinfo=clock.LAGOS)) == words


def test_her_birthday_comes_before_everything(backend):
    p = backend.patients["p_amaka"].model_copy(update={"birthday": True})
    script = checkin_instructions(p, at=CHRISTMAS_DAY)
    assert "Happy birthday!" in second_turn(script) and "HER BIRTHDAY" in script


def test_days_are_counted_for_her(backend):
    p = backend.patients["p_amaka"].model_copy(update={"next_visit": date(2026, 12, 26), "due_date": date(2027, 1, 3)})
    script = checkin_instructions(p, at=CHRISTMAS_DAY)
    assert "Saturday 26 December (tomorrow)" in script and "03 January 2027 (in 9 days)" in script
    born = backend.patients["p_hauwa"].model_copy(update={"delivery_date": date(2026, 11, 25)})
    assert "HER BABY IS ONE MONTH OLD TODAY" in checkin_instructions(born, at=CHRISTMAS_DAY)


def test_nobody_is_wished_anything_in_an_emergency(backend):
    p = backend.patients["p_amaka"]
    family = family_alert_instructions(p.emergency_contact, p, "x", signs=["bleeding"], at=CHRISTMAS_NIGHT)
    assert "Christmas" not in family and '"Hello! This is CareLine' in family
    hers = emergency_instructions(p, at=CHRISTMAS_NIGHT)
    assert "never before you know that nobody is in danger" in hers and hers.index("Happy Christmas") > hers.index("IF IT IS NO EMERGENCY")


async def checked(backend, talk, *codes):
    c = CallController(backend, CallType.CHECKIN, backend.patients["p_amaka"], call_id="c1")
    c.talk = lambda: talk
    c.heard = [text for kind, text in talk if kind == "heard"]
    c._never_asked = lambda new, notes: []
    c._reminders = 99  # every question has been asked
    return c, await c.record_symptoms([SymptomReport(code=code, present=True, confidence=0.9) for code in codes])


async def test_the_wish_is_made_up_for_at_the_goodbye(backend, monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: CHRISTMAS_NIGHT)
    _, forgot = await checked(backend, [("said", "How are you?"), ("heard", "Fine.")], "missed_medicine")
    assert 'in your goodbye, wish her "Happy Christmas"' in forgot["say_to_patient"] and "sends her to bed" in forgot["say_to_patient"]
    _, done = await checked(backend, [("said", "Ah, Happy Christmas, Amaka!"), ("heard", "Thank you.")], "missed_medicine")
    assert "you have not said it yet" not in done["say_to_patient"]
    _, danger = await checked(backend, [("said", "Any blood?"), ("heard", "Yes, plenty.")], "vaginal_bleeding")
    assert danger["level"] == "red" and "Christmas" not in danger["say_to_patient"]


async def test_no_danger_sign_but_nobody_to_bring_her(backend):
    """25 December, 01:15: "I can't make it to the hospital, I will need someone to get me there." - "I can't send transport." """
    hers = "I can't make it to the hospital, please. I will need someone to get me there."
    c, out = await checked(backend, [("said", "Please head to the clinic today."), ("heard", hers)], "missed_medicine")
    assert out["level"] == "amber"
    say = (await c.get_help(False))["say_to_patient"]
    assert "can see now that they have no way to come" in say and "neighbour" in say and "No danger sign is recorded" not in say
    assert any(s.code == "other" and s.patient_words == hers for s in c.symptoms.values())  # that is what the nurses read
    assert "No danger sign is recorded" in (await c.get_help(True))["say_to_patient"]
