"""What a person knows without thinking: how late it is, what day it is, and what is being celebrated.

Worked out here and handed to the AI. On Christmas night, at 01:10, it said "good morning", asked about the heat, and went straight on to
the symptoms: it had been told the time, but not what somebody who cares makes of it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .schema import Language, Patient, Programme

LAGOS = ZoneInfo("Africa/Lagos")


def now() -> datetime:
    """The time where the patients live, wherever this runs. Everything that needs the time asks here."""
    return datetime.now(LAGOS)


# --- the hour -----------------------------------------------------------------------------------------------------------------


def is_night(at: datetime) -> bool:
    """When a pregnant woman should be sleeping, and it is worth asking why she is not."""
    return at.hour >= 22 or at.hour < 5


def part_of_day(at: datetime) -> str:
    return "night" if is_night(at) else "morning" if at.hour < 12 else "afternoon" if at.hour < 16 else "evening"


def hello(at: datetime) -> str:
    """At one at night nobody says "good morning"."""
    return "Hello" if is_night(at) else f"Hello, good {part_of_day(at)}"


_HOURS = "midnight one two three four five six seven eight nine ten eleven twelve".split()


def spoken(at: datetime) -> str:
    """As people say it: "past one at night", "almost midnight"."""
    almost = at.minute >= 45
    hour = (at.hour + almost) % 24
    word = _HOURS[hour] if hour <= 12 else _HOURS[hour - 12]
    when = "" if hour == 0 else " at night" if hour >= 21 or hour < 4 else " in the morning" if hour < 12 else \
        " in the afternoon" if hour < 16 else " in the evening"
    return f"{'almost ' if almost else '' if at.minute < 5 else 'past '}{word}{when}"


# --- the day ------------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Occasion:
    name: str
    wish: str
    sounds: str  # how it is recognised that she has said it, in any of her languages
    talk: str = ""  # what a friend would ask about it
    enjoy: str = ""  # for the goodbye
    own: dict[Language, str] = field(default_factory=dict)  # the wish in her other languages

    def wish_in(self, lang: Language) -> str:
        return self.own.get(lang, self.wish)

    def was_wished(self, said: str) -> bool:
        return re.search(self.sounds, said, re.IGNORECASE) is not None


_XMAS = {Language.PIDGIN: "Happy Christmas o", Language.YORUBA: "Ẹ kú ọdún Kérésìmesì", Language.HAUSA: "Barka da Kirsimeti",
         Language.IGBO: "Ekeresimesi ọma"}
_NEW_YEAR = {Language.PIDGIN: "Happy New Year o", Language.YORUBA: "Ẹ kú ọdún tuntun", Language.HAUSA: "Barka da sabuwar shekara",
             Language.IGBO: "Afọ ọhụrụ ọma"}
_SALLAH = {Language.PIDGIN: "Happy Sallah o", Language.YORUBA: "Ẹ kú ọdún", Language.HAUSA: "Barka da Sallah"}
_CHRISTMAS_SOUNDS = r"christmas|k[eé]r[eé]s|kirsimeti|ekeresimesi|\bseason\b"
_YEAR_SOUNDS = r"new year|ọdún tuntun|sabuwar shekara|afọ ọhụrụ|\bseason\b"

# (month, day) of the first and the last day
FIXED: list[tuple[tuple[int, int], tuple[int, int], Occasion]] = [
    ((1, 1), (1, 1), Occasion("New Year's Day", "Happy New Year", _YEAR_SOUNDS, "how she went into the new year", "enjoy the first day of the year", _NEW_YEAR)),
    ((1, 2), (1, 7), Occasion("the first week of the new year", "Happy New Year", _YEAR_SOUNDS, "how the new year has begun for her", "", _NEW_YEAR)),
    ((2, 14), (2, 14), Occasion("Valentine's Day", "Happy Valentine's Day", r"valentine", "something sweet she has treated herself to")),
    ((3, 8), (3, 8), Occasion("International Women's Day", "Happy Women's Day", r"wom[ae]n['’]?s day", "what she does for herself today", "enjoy your day")),
    ((5, 1), (5, 1), Occasion("Workers' Day", "Happy Workers' Day", r"workers?['’]? day", "if she gets some rest today", "enjoy your free day")),
    ((5, 27), (5, 27), Occasion("Children's Day", "Happy Children's Day", r"children['’]?s day", "her children, or this little one")),
    ((6, 12), (6, 12), Occasion("Democracy Day", "Happy Democracy Day", r"democracy day", "if she gets some rest today", "enjoy your free day")),
    ((10, 1), (10, 1), Occasion("Independence Day", "Happy Independence Day", r"independence", "how she spends the day", "enjoy your free day")),
    ((12, 24), (12, 24), Occasion("Christmas Eve", "Merry Christmas in advance", _CHRISTMAS_SOUNDS, "what is ready for tomorrow, and who does the cooking",
                                  "enjoy your Christmas", {Language.HAUSA: "Barka da Kirsimeti"})),
    ((12, 25), (12, 25), Occasion("Christmas Day", "Happy Christmas", _CHRISTMAS_SOUNDS, "how her Christmas is: who is around her, what is cooking",
                                  "enjoy your Christmas", _XMAS)),
    ((12, 26), (12, 26), Occasion("Boxing Day", "Happy Boxing Day", r"boxing|" + _CHRISTMAS_SOUNDS, "how her Christmas was, and if any food is left",
                                  "enjoy your Boxing Day")),
    ((12, 27), (12, 30), Occasion("the days between Christmas and New Year", "Compliments of the season", _CHRISTMAS_SOUNDS + r"|compliments",
                                  "how her Christmas was")),
    ((12, 31), (12, 31), Occasion("New Year's Eve", "Happy New Year in advance", _YEAR_SOUNDS, "how she goes into the new year", "enjoy your New Year")),
]
_EASTER = Occasion("Easter", "Happy Easter", r"easter|àjíǹde", "how her Easter is: who is around her, what is cooking", "enjoy your Easter",
                   {Language.PIDGIN: "Happy Easter o", Language.YORUBA: "Ẹ kú ọdún Àjíǹde"})
_AROUND_EASTER = {  # days from Easter Sunday
    -21: Occasion("Mothering Sunday", "Happy Mother's Day", r"mother['’]?s day|mothering", "who spoils her today", "enjoy your Mother's Day"),
    -2: Occasion("Good Friday", "A blessed Good Friday", r"good friday"),
    0: _EASTER, 1: _EASTER,
}
_EID = Occasion("Eid (Sallah)", "Happy Sallah", r"sallah|\beid\b|ẹ kú ọdún", "how her Sallah is: who is around her, what is cooking", "enjoy your Sallah", _SALLAH)
# They depend on the moon, so these are the later of the expected days: a day late is kind, a day early is wrong. To be added to every year.
SALLAH = [date(2027, 3, 10), date(2027, 5, 17), date(2028, 2, 27), date(2028, 5, 5)]
_BIRTHDAY = Occasion("HER BIRTHDAY", "Happy birthday", r"birthday", "how she celebrates", "enjoy your birthday",
                     {Language.PIDGIN: "Happy birthday o", Language.YORUBA: "Ẹ kú ọjọ́ ìbí", Language.HAUSA: "Barka da ranar haihuwa",
                      Language.IGBO: "Ụbọchị ọmụmụ ọma"})


def easter(year: int) -> date:
    """Easter Sunday (the anonymous Gregorian rule)."""
    a, b, c = year % 19, year // 100, year % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return date(year, f // 31, f % 31 + 1)


def occasion(day: date, p: Patient | None = None) -> Occasion | None:
    """What a friend would wish her today."""
    if p and p.birthday:
        return _BIRTHDAY
    if day in SALLAH or day - timedelta(days=1) in SALLAH:
        return _EID
    if found := _AROUND_EASTER.get((day - easter(day.year)).days):
        return found
    return next((o for first, last, o in FIXED if first <= (day.month, day.day) <= last), None)


def season(day: date) -> str:
    if day.month in (12, 1, 2):
        return "harmattan: dry and dusty, cool at night, hot in the afternoon"
    return "the hot season" if day.month == 3 else "the rains are over, and it is getting dry" if day.month == 11 else "the rainy season"


def days_until(day: date, today: date) -> str:
    """Said here, so that the AI never counts days."""
    n = (day - today).days
    return "today" if n == 0 else "tomorrow" if n == 1 else f"in {n} days" if 1 < n < 14 else ""


def baby_turns(p: Patient, today: date) -> str:
    """"one month": her baby is exactly that old today."""
    if p.programme != Programme.POSTNATAL or not p.delivery_date:
        return ""
    if (today - p.delivery_date).days == 7:
        return "one week"
    months = (today.year - p.delivery_date.year) * 12 + today.month - p.delivery_date.month
    if today.day != p.delivery_date.day or not 0 < months <= 12:
        return ""
    return "one year" if months == 12 else f"{_HOURS[months]} month{'s' * (months > 1)}"


# --- what she makes of it ---------------------------------------------------------------------------------------------------------

_SMALL_TALK = {
    "morning": "how she slept, what she had for breakfast, the baby", "afternoon": "her lunch, if she gets a little rest, the baby",
    "evening": "how her day was, what is for dinner, her tired feet, the baby", "night": "the baby",
}
# Her first real sentence of a call at night. The model says such lines word for word, so this is where it has to be.
STILL_AWAKE = [
    "But it's {clock}, and you're still awake! What is keeping you up?",
    "Ah-ah, still awake, and it's {clock}? Tell me, what is keeping you up?",
    "But look at the time, it's {clock}! Why are you not sleeping?",
]
STILL_AWAKE_IN = {
    Language.PIDGIN: "But na {clock} be this, and you never sleep! Wetin dey keep you awake?",
    Language.YORUBA: "Ilẹ̀ ti ṣú gan-an, o ò tíì sùn! Kí ló dé?",
    Language.HAUSA: "Amma dare ya yi, ba ki yi barci ba! Me ya hana ki barci?",
    Language.IGBO: "Mana abalị agaala, ị rahụbeghị ụra! Gịnị mere?",
}

_NIGHT = """\
- IT IS NIGHT, and a mother needs her sleep. You are the one who notices that she is still awake, and who wants to know why. Ask it before \
anything about her health, and STAY WITH HER ANSWER as with any problem, one short question per turn: what is it, is it only tonight or every \
night. If it is something her nurse should know (pain, worry, nights without sleep), it also goes into record_symptoms, as "other" in her words. If \
she is only up for something nice, be happy with her. Never scold her.
- If YOU woke her up: say sorry at once, and ask if you should call in the morning instead. If yes: "Go back to sleep! I'll call you in the morning. \
Good night, bye bye!", and finish_call in the same turn (caller_must_go).
- At this hour your voice is softer and quieter, and you keep it short. Your goodbye sends her to bed."""


def right_now(at: datetime, p: Patient, called_back: bool = False) -> str:
    """For a check-in: she lives in the same day as the mother does."""
    o, night = occasion(at.date(), p), is_night(at)
    wrong = '"good morning" at night' if night else '"good night" by day' if at.hour < 16 else '"good morning" in the evening'
    lines = [f"RIGHT NOW it is {spoken(at)} ({at:%H:%M}), on {at:%A %d %B %Y}. You live in the same day as she does, and what you say fits it: never "
             f"{wrong}. The season is {season(at.date())}."]
    if o:
        lines.append(f'- TODAY IS {o.name}. A friend does not forget that: wish her "{o.wish}" in her language, with real joy, '
                     + ("in your second turn" if called_back else "the moment you know that it is her")
                     + ", once. If she is in pain or in danger, that comes first and the wish waits for the goodbye. "
                     + ("" if p.birthday else "Not everybody celebrates it: if she says that she does not, that is just as good. Never ask about her religion."))
    if night and not called_back:
        lines.append(_NIGHT)
    if turns := baby_turns(p, at.date()):
        lines.append(f"- HER BABY IS {turns.upper()} OLD TODAY. Be happy about it with her.")
    return "\n".join(line.rstrip() for line in lines)


def small_talk(at: datetime, p: Patient) -> str:
    """What her one friendly question can be about."""
    o = occasion(at.date(), p)
    return o.talk if o and o.talk else _SMALL_TALK[part_of_day(at)]


def goodbyes(at: datetime, p: Patient) -> list[str]:
    o = occasion(at.date(), p)
    if is_night(at):
        return ["Okay {name}, now try and sleep, you and that baby. Good night, bye bye!",
                "Alright {name}, close those eyes now! Good night, bye bye!",
                "Okay {name}, go and rest, and greet that baby for me. Good night, bye bye!"]
    if o and o.enjoy:
        return [f"Okay {{name}}, {o.enjoy}, and greet that baby for me. Bye bye!", f"Alright {{name}}, {o.enjoy}, you and that baby! Bye bye!"]
    return []
