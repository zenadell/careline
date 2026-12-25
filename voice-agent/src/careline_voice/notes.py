"""Her answers, written down by code when the AI does not do it.

The AI hands them over with record_symptoms. Sometimes it only says so: in the call of 23 December, 20:01, it said "let me write
that down" and then for two and a half minutes "let me try that again", and nothing she had told it was saved. So the code reads
the conversation too: what was asked, and what she said to it.

It decides nothing: like the AI, it only names symptoms, and the rules engine decides. And it is careful. A clear answer counts.
Whatever it does not understand is reported as "not sure", in her own words, and the rules engine never calls that fine. It knows
English and Pidgin; for a check-in in another language a nurse is asked to read the conversation."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from .prompts import Question
from .schema import Problem, SymptomCode


@dataclass(frozen=True)
class Sign:
    """How people talk about one symptom."""

    asked: str = ""  # a question with these words is about it. Empty: nobody asks, she says it
    told: str = ""  # with these words she says that she has it
    good: str = ""  # "Are your eyes CLEAR?", "Is the baby KICKING well?": after such a question, yes is good news
    fine: str = ""  # and with these words, that there is nothing
    severe: bool = False  # only a strong one counts: "a small headache" is another complaint


_NOT = r"(not|never|no|no dey|cannot|hardly|barely|\w+n['’]?t)"
_PAIN = r"(pain\w*|hurt\w*|ach(e|es|ing)|cramp\w*|pepper\w* me|burn(s|ing))"
_BELLY = r"(belly|belle|stomach|abdom\w*|tummy)"
_MOVES = r"(mov(e|es|ed|ing|ement|ements)|kick\w*|play(s|ed|ing)?|turn(s|ed|ing)?)"
_TAKES = r"(tak(e|es|en|ing)|took|swallow\w*)"
_FEEDS = r"(suck\w*|feed\w*|fed|eat\w*|drink\w*)"
SIGNS: dict[str, Sign] = {
    "severe_headache": Sign(r"\bhead", rf"head\s?ache|migraine|\bhead\b.*\b{_PAIN}|\b{_PAIN}.*\bhead\b", severe=True),
    "blurred_vision": Sign(
        r"\beyes?\b|vision|\bspots\b|blur", rf"\bblur\w*|\bdim\b|\bsee(ing)? (some |any )?(spots?|stars|flash\w*|double|two two)|"
        rf"\b{_NOT} (dey |really |very )*(see(ing)? (well|clear\w*|properly|anything)|clear)\b", good=r"\bclear\b", fine=r"\bclear(ly)?\b"),
    "swelling_face_hands": Sign(r"swell|swoll|puff", r"\b(swell\w*|swoll?en|swole|puff\w*)\b"),
    "vaginal_bleeding": Sign(r"\bblood|bleed", r"\bblood\w*|\bbleed\w*|\bspotting\b"),
    "heavy_bleeding_after_birth": Sign(r"\bblood|bleed|\bpads?\b", r"\b(heavy|plenty|clots?|soak\w*|too much|flow\w*)\b"),
    "fever": Sign(r"fever|\bhot\b|temperature", r"\bfever\w*|\bchills?\b|\bbody\b.*\bhot\b|\bhot\b.*\bbody\b|\bfeel\w* (\w+ )?hot\b"),
    "severe_abdominal_pain": Sign(rf"\b{_BELLY}\b", rf"\b{_BELLY}\b.*\b{_PAIN}|\b{_PAIN}.*\b{_BELLY}\b", severe=True),
    "reduced_fetal_movement": Sign(
        rf"\b{_MOVES}\b", rf"\b(less|few(er)?|weak\w*|reduced|slow\w*|rarely)\b|\bstopp?(ed|s)? {_MOVES}\b|"
        rf"\b{_NOT} (dey |really |so |as |been |(felt?|feel\w*|notic\w*) .*)*{_MOVES}\b|"
        r"\bnot (so |as |that |very )?(much|often|strong\w*|regular\w*|like before)\b", good=rf"\b{_MOVES}\b", fine=rf"\b({_MOVES}|danc\w*)\b"),
    "missed_medicine": Sign(
        r"tablet|medicine|\bdrugs?\b|\biron\b|folic|vitamin|supplement",
        rf"\b(stopped|finish\w*|forg[eo]t\w*|miss(ed|ing)?|skip\w*|ran out)\b|\b{_NOT} (dey |been |really )*({_TAKES}|have (them|any)|get)\b",
        good=rf"{_TAKES}|tablet|medicine", fine=rf"\b(every ?(day|morning|night)|daily|regular\w*|always|{_TAKES})\b"),
    "foul_smelling_discharge": Sign(r"smell|discharge", r"\b(smell\w*|stink\w*|odou?r|discharge)\b"),
    "baby_not_feeding": Sign(rf"\b({_FEEDS}|breast\w*)\b", rf"\b(refus\w*|weak\w*)\b|\b{_NOT} (dey |really |want to |wan )*{_FEEDS}\b",
                             good=rf"{_FEEDS}|breast", fine=rf"\b{_FEEDS}\b"),
    "baby_breathing_problem": Sign(r"\bbreath", rf"\b(fast|hard|difficult\w*|struggl\w*|noisy?|grunt\w*|{_NOT} (dey )?breath\w*)\b",
                                   good=r"\b(well|okay|fine|normal)\b"),
    "baby_fever": Sign(r"\b(hot|cold|fever|temperature)\b", r"\b(hot|cold|fever\w*)\b"),
    "baby_yellow_skin": Sign(r"yellow", r"\byellow\w*"),
    "feeling_very_sad": Sign(
        r"\bmood\b|\bmind\b|\bspirit\b|\bsad\b", r"\b(sad\w*|cry\w*|hopeless|depress\w*|lonely|alone|down|kill myself|(want to|wan) die)\b",
        good=r"\bmood\b|\bmind\b|\bspirit\b|okay|fine"),
    "convulsions": Sign(told=r"\bconvuls\w*|\bseizures?\b|\b(having|had|has|got|get|getting) (a )?fits?\b|\bjerking\b|\bshaking\b.*\bbody\b"),
    "fainting": Sign(told=r"\bfaint(ed|ing|s)?\b|\bcollaps\w*|\b(passed|blacked) out\b"),
    "difficulty_breathing": Sign(told=rf"\b({_NOT}|no fit|hard to|difficult\w* (to |in )?|struggl\w* to) (dey )?breath\w*|"
                                      r"\bshort(ness)? of breath\b|\bbreathless"),
    "water_broke": Sign(told=r"\bwaters? (has |have |don |just |bag )*(broke|broken|break|burst)\b|\bleak\w*\b.*\b(water|fluid)\b|"
                             r"\b(water|fluid)\b.*\bleak\w*"),
    "labour_pains": Sign(told=r"\bcontractions?\b|\blabou?r\b"),
    "painful_urination": Sign(told=rf"\b{_PAIN}.*\b(urin\w*|pee(ing)?|wee)\b|\b(urin\w*|pee(ing)?|wee)\b.*\b{_PAIN}"),
    "vomiting_persistent": Sign(told=r"\bvomit\w*|\bthrow\w* up\b"),
}


def _re(words: str) -> re.Pattern[str]:
    return re.compile(words, re.IGNORECASE)


# "Blood tonic" is what the iron tablets are called, and everybody's blood is tested at the clinic.
_NO_SIGN = _re(r"\bblood (pressure|tonic|test|group|sugar|level|sample)\w*|\b(took|take|test|check)\w* (my |the |some )?blood\b")
_TROUBLE = _re(rf"\b({_PAIN}|dizz\w+|itch\w*|weak(ness)?|sick|confus\w*|cough\w*|rash\w*|sore\w*|numb\w*|"
               r"(afraid|scared|worried)(?! (that )?you)|(can['’]?t|cannot|no fit) sleep)\b")
# "Blood? No." only repeats our word. "What do I do if I start bleeding?" is a question about something that has not happened.
_ECHO = _re(r"(?:^|(?<=[.!?]))\W*(?:[\w'’]+ ?){1,3}\?(?=\W*\w)")
_ASKS = _re(r"^\W*((and|so|but|please|nurse|sorry)\W+)*(what|how|why|which|is|are|can|could|should|will|would|do|does|"
            r"when (will|would|do|does|should|can))\b")
_NOT_YET = _re(r"\b(if|in case|suppose) (i|we|she|he|it|there|(the|my) \w+)('s|'m)? (\w+ )?(start|begin|see|get|have|has|notice|feel|am|is|are|"
               r"experience|bleed|faint|stop|comes?)\w*\b")
_WILL = _re(r"\b(will|would)\b")
_FIRST = r"^\W*((oh|ah|hm+|mm+|ehn?|well|i think|haha|god forbid)\W+)*"
_NO = _re(_FIRST + r"(no+|nope|nah|never|none|nothing|not( not)* (really|at all|yet|necessarily|exactly|one|that i)|at all|i no|e no|"
                   r"a['’]a|mba|rara|babu)\b")
_YES = _re(_FIRST + r"(yes+|yeah|yea|yep|yup|ya|sure|of course|very well|e dey|i dey|i do|it is|they are|ee|eh)\b")
_DENIES = _re(rf"\b({_NOT}|none|nothing|without|nor)\b")
_FINE = _re(r"\b(fine|okay|ok|good|great|normal|well|perfect|no problem|better|usual)\b")
_DOUBT = _re(r"\b(not sure|don['’]?t know|no know|maybe|perhaps|sometimes|kind of|sort of|not always)\b")
_A_LITTLE = _re(r"\b(a bit|little|small|only once)\b")
_NOT_VERY = _re(r"\bnot (very|that|so|too|really|quite) \w+")
_MILD = _re(r"\b(small|little|slight\w*|mild\w*|tiny|bit|sometimes|once|comes? and go(es)?|passed|gone|stopped)\b")
_STRONG = _re(rf"\b(very|strong|severe\w*|serious\w*|bad(ly)?|terribl\w*|unbearable|too much|well well|"
              rf"{_NOT} (dey )?(go|gone|stop\w*|pass\w*|leave))\b")
_DESCRIBES = _re(r"\b(small|little|slight\w*|bit|sometimes|once|twice|since|yesterday|today|last|week|days?|night|morning|very|strong|"
                 r"bad\w*|plenty)\b")
_CLAUSE = _re(r"[,.;:!?…—]+|\b(?:but|however|except|only that|though|although)\b")
_LEGS, _FACE = _re(r"\b(legs?|feet|foot|toes?|ankles?|knees?)\b"), _re(r"\b(face|hands?|fingers?|arms?|eyes?)\b")
_BABY = _re(r"\b(baby|pikin|child|newborn)\b")
_NOT_ANY_MORE = _re(rf"\bstopp?(ed|s)? {_MOVES}\b|\b{_NOT}\b.*\b(at all|again|since|any|today|moved|kicked)\b")
_FOLLOWS_UP = _re(r"\b(since when|how (long|strong|bad|often|many|much)|when did|has it|have (they|you) still|do you still|is (it|that)|"
                  r"did it|e don)\b")
_WHERE = _re(r"\bwhere (exactly )?(are|is|do|does) (you|she|he|they|your)\b|\b(where|wey) you dey\b|\blandmark\b|\bjunction\b|"
             r"\byour location\b|\bwhich (area|street|town|place|side)\b")
_WHAT_HAPPENED = _re(r"\bwhat('s| is| has)? (happen\w*|wrong|the (matter|problem))|\bwetin (happen|do)")
_ANY_ANSWER = _re(rf"{_DOUBT.pattern}|{_DESCRIBES.pattern}|{_TROUBLE.pattern}|{_LEGS.pattern}|{_FACE.pattern}|{_MILD.pattern}|"
                  rf"{_STRONG.pattern}|{_DENIES.pattern}|\b(not|well|clear\w*|much|some\w*|same|there|every\w*|it|i|e|dey|hmm+|erm+|eh+)\b")
_MUST_GO = _re(r"\bcall (me )?(back|later|again)|\bend (the|this) call|\b(have|need|got|want) to go\b(?! to)|"
               r"\bi('ll| will) be (right )?back\b|\b(can['’]?t|cannot|no fit) talk\b|\b(i['’]?m|am|i dey) busy\b")
_WAIT = _re(r"\bhold on\b|\b(one|a) (moment|minute|second)\b|\bwait\b")
_NUMBER = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30}
_IN_MINUTES = _re(rf"\b(\d+|{'|'.join(_NUMBER)}) (min|hour)")


@dataclass
class Notes:
    """In the form of our tools: see record_symptoms and record_location in agent.py."""

    problems: list[Problem] = field(default_factory=list)
    fine: list[SymptomCode] = field(default_factory=list)
    place: str = ""  # where they say they are
    can_go: bool | None = None  # after a danger sign: they can get to the hospital now

    def __bool__(self) -> bool:
        return bool(self.problems or self.fine or self.place) or self.can_go is not None


def take_notes(talk: Sequence[tuple[str, str]], questions: Sequence[Question] = ()) -> Notes:
    """`talk`: ("said" by CareLine or "heard" from her, the words), in the order it was spoken. `questions`: of her check-in; none on
    the emergency line."""
    problems: dict[str, Problem] = {}
    fine: dict[str, None] = {}
    asks = {c for q in questions for c in q.codes}
    place, topics, answers = "", [], 0
    for question, answer in _pairs(talk):
        if not answer:
            continue
        answers += len(answer.split()) > 1
        if _WHERE.search(question):
            if not _NO.search(answer) and not (_YES.search(answer) and len(answer.split()) < 3):
                place = answer
            continue
        follows_up = bool(topics and _FOLLOWS_UP.search(question))
        asked = [] if follows_up else _topics(question, asks)
        found = [r for code in asked for r in _judge(code, question, answer)]
        found += _by_herself(answer, asked, found, asks)
        if _WHAT_HAPPENED.search(question) and not found:
            found = [_problem("other", answer)]
        for r in found:
            if not isinstance(r, Problem):
                fine[r] = None
            elif topic(r) not in problems or r.sure and not problems[topic(r)].sure:
                problems[topic(r)] = r
        if follows_up:  # "Since when?" - "Since yesterday evening."
            _add_words(problems, topics, answer)
        topics = [r.code if isinstance(r, Problem) else r for r in found] or topics
    if questions and answers >= 3 and not problems and not fine:  # another language
        problems["other"] = _problem("other", "Please read the conversation: her answers were not understood", sure=False)
    return Notes(list(problems.values()), [c for c in fine if c not in problems], place)


def topic(p: Problem) -> str:
    """All that she says about her dizziness is one complaint, however she puts it."""
    if p.code != "other":
        return p.code
    trouble = _TROUBLE.search(p.words)
    return f"other:{trouble[1][:4].lower() if trouble else p.words[:40]}"


_CAN_YOU_GO = _re(r"\b(you|she|he|they|una|anybody|anyone|someone|somebody)\b[^?]*\b(go|get|come|reach|leave|leaving|travel|bring|take|carry|make it)\b"
                  r"[^?]*\?|\bhow (will|can) (you|she) get\b|"
                  r"\b(anybody|anyone|someone|somebody|who|una)\b[^?]*\b(with|near|around|beside) (you|her)\b[^?]*\?")
# "How do you expect me to get there right now?" (25 December, 08:06): that is a no.
_HOW_COULD_I = _re(r"\bhow (do|can|will|would|could|am|should|on earth|una|you)\b[^.?!]*\b(i|me|we)\b[^.?!]*\b(go|get|reach|move|waka|come|make it|walk)\b")
_NO_WAY = _re(r"\b(can['’]?t|cannot|can not|no fit|not able|unable|no way|won['’]?t|nobody|no ?one|no body|too weak|no (car|money|transport|"
              r"bike|means)|don['’]?t have (a |any )?(car|money|transport|means))\b")
_ON_MY_WAY = _re(r"\b(i|we) (can|fit|will|go go|dey go|dey come|dey leave)\b|\b(going|leaving|coming|on (my|our|the) way)\b|\bi['’]?ll\b|"
                 r"\b(husband|brother|sister|neighbou?r|somebody|someone) (will|can|is going to|go|fit) (take|bring|carry|drive)\b")


_WITH_YOU = _re(r"\b(with|near|around|beside) (you|her)\b")
_BRINGS = _re(r"\b(go|get|come|reach|leave|leaving|travel|bring|take|carry|drive|make it)\b")


# "Oh, you have to go?" - "Yeah." She wants to hang up. On 24 December, 18:43, the nurses read that she was coming, and nobody rang her husband.
_OFF_THE_PHONE = _re(r"\b(have|has|need|want|got|must|dey|wan|ready)( to)? (go|leave|run|dash|come off)\b(?! (to|there|with|and see|for)\b)")
_NO_PROBLEM = _re(r"\bno (problem|wahala|worries)\b[,.! ]*")


def can_go(talk: Sequence[tuple[str, str]]) -> bool | None:
    """Can they get to the hospital now? `talk`: since the danger sign. None: not answered, or not clearly."""
    out = None
    for question, answer in _pairs(talk):
        answer = _NO_PROBLEM.sub("", answer)
        if not answer or not _CAN_YOU_GO.search(_OFF_THE_PHONE.sub("", question)):
            continue
        if _NO_WAY.search(answer) or _NO.search(answer) or _HOW_COULD_I.search(answer):
            out = False
        elif _WITH_YOU.search(question) and not _BRINGS.search(question + answer):
            continue  # "Yes, my sister": she is not alone. If they can go is not answered yet
        elif _ON_MY_WAY.search(answer) or _YES.search(answer):
            out = True
    return out


@dataclass
class HowBad:
    """What they have said about one complaint, beyond that they have it. None: not said, or not clearly."""

    strong: bool | None = None
    still_there: bool | None = None
    since: str = ""


# How bad these are is asked before anything is decided about them (`ask_first` of the rules engine).
ASKED_ABOUT = ("severe_headache", "blurred_vision", "swelling_face_hands", "severe_abdominal_pain")
_OTHER_TROUBLE = _re(r"\b(dizz\w+|itch\w*|cough\w*|rash\w*|sick|sleep\w*|tired|weak\w*|fever|hot)\b")
_HARD = _re(rf"\b(very|so|too|really) (strong|bad|painful|much)\b|\b(strong|severe\w*|serious\w*|bad(ly)?|terribl\w*|unbearable|"
            rf"too much|well well|worse)\b|\b{_NOT} (even )?(work|sleep|stand|walk|cook|do anything|talk)\b")
_SOFT = _re(r"\b(small|little|slight\w*|mild\w*|tiny|bit|bearable)\b|\b(can|fit) (still )?(do|work|walk|cook|manage|bear)\b")
_STILL = _re(rf"\b(still|right now|as (we|i)( am|['’]m)? (speak\w*|talk\w*)|all (day|the time)|constant\w*|even now|now now|"
             rf"{_NOT} (gone|stopped|passed|going|stopping|stop|go))\b")
_OVER = _re(r"\b(gone|passed|past|stopped|cleared|finished|over|no more|not any ?more)\b|\bbetter now\b")
_BACK = _re(r"\b(again|came back|come back|back|and off)\b")
_SINCE = _re(r"\bsince (?:[\w'’]+ ?){1,4}|\b(?:for |about |almost |like )*(?:the (?:past|last) )?(?:\d+|a|an|one|two|three|four|five|six|few|some) "
             r"(?:(?:or|to) \w+ )?(?:minutes?|hours?|days?|weeks?)\b(?: ago)?|\b(?:yesterday|this|last)(?: (?:morning|night|evening|afternoon|week))?\b"
             r"(?<!this)(?<!last)|\btoday\b")
_CAN_SHE_STILL = _re(r"\b(can|are|do) you (still |even )*(able to )?(do|work\w*|walk\w*|talk\w*|manage|cook\w*|sleep\w*|stand)\b|\bcarry on\b")
_HOW_STRONG = _re(r"\b(strong|bad|severe|serious|too much|disturb\w*|stop(s|ping)? you|heavy)\b")
_IS_IT_OVER = _re(r"\b(gone|passed|stopped|(go|goes|went) away|cleared|better)\b")
_IS_IT_THERE = _re(r"\b(still|now|at the moment|as we speak)\b")


def how_bad(talk: Sequence[tuple[str, str]]) -> dict[str, HowBad]:
    """"It's strong", "it has passed", "since yesterday": put with the complaint it belongs to. The last word counts."""
    out: dict[str, HowBad] = {}
    before: list[str] = []
    for question, answer in _pairs(talk):
        asked = _topics(question, set())
        about = [c for c in asked if c in ASKED_ABOUT] if asked else before
        named: list[str] = []
        clear = not re.search(r"\bor\b", question)  # "Has it passed, or is it still strong?" - "Yes."
        yes, no = bool(_YES.search(answer)), bool(_NO.search(answer))
        subject = about
        for clause in _clauses(answer):
            if told := [c for c in ASKED_ABOUT if _re(SIGNS[c].told).search(clause)]:
                subject = told
                named += [c for c in told if c not in named]
            elif _OTHER_TROUBLE.search(clause):
                subject = []  # "but the dizziness has passed"
            for code in subject:
                _hear(out.setdefault(code, HowBad()), clause)
        for code in about if clear and yes != no else []:
            known, said = out.setdefault(code, HowBad()), " ".join(_clauses(answer))
            if _CAN_SHE_STILL.search(question):
                known.strong = no if not (_HARD.search(said) or _SOFT.search(said)) else known.strong
            elif _HOW_STRONG.search(question):
                known.strong = yes if not (_HARD.search(said) or _SOFT.search(said)) else known.strong
            elif _STILL.search(said) or _OVER.search(said):
                pass  # said in so many words
            elif _IS_IT_OVER.search(question):
                known.still_there = no
            elif _IS_IT_THERE.search(question):
                known.still_there = yes
        before = named or about or ([] if asked else before)
    return {c: h for c, h in out.items() if h != HowBad()}


def _hear(known: HowBad, clause: str) -> None:
    plain = _NOT_VERY.sub(" a little ", clause)
    if _HARD.search(plain):
        known.strong = True
    elif _SOFT.search(plain):
        known.strong = False
    if _STILL.search(clause):
        known.still_there = True
    elif _OVER.search(clause):
        known.still_there = None if _BACK.search(clause) else False
    since = _SINCE.search(clause)
    if since and (not known.since or "since" in clause.lower()):  # "yesterday, and again this morning": since yesterday
        known.since = since[0].strip()


def must_go(text: str) -> bool:
    return bool(_MUST_GO.search(text))


def call_back_in(text: str) -> int:
    """Minutes, as she said it. 0: she named no time."""
    if "half an hour" in text.lower():
        return 30
    if m := _IN_MINUTES.search(text):
        return (int(m[1]) if m[1].isdigit() else _NUMBER[m[1].lower()]) * (60 if m[2].lower() == "hour" else 1)
    return 24 * 60 if "tomorrow" in text.lower() else 0


def _pairs(talk: Sequence[tuple[str, str]]) -> list[tuple[str, str]]:
    """Each question with all she said until the next one. The AI is slow to notice that she goes on: "And... and when I press it..." """
    out: list[tuple[str, list[str]]] = [("", [])]
    for kind, text in talk:
        if kind == "heard":
            leaving = must_go(text) and not (_TROUBLE.search(text) or any(_says_so(s, text)[0] for s in SIGNS.values()))
            if (words := _NO_SIGN.sub("", text).strip(" .")) and words not in out[-1][1] and not leaving:
                out[-1][1].append(words)
        elif question := _question(text):
            out.append((question, []))
    return [(q, _ECHO.sub("", ". ".join(a)).strip()) for q, a in out]


def was_asked(code: str, said: str, asks: set[str]) -> bool:
    """CareLine asked about it in this turn. In the call of 24 December, 18:01, the AI handed over "no bleeding, no fever, no belly pain,
    the baby is fine", and had asked none of it: the nurses read it as her answers."""
    said = _NO_SIGN.sub("", said) if "?" in said else ""
    signs = [SIGNS[c] for c in {code, _SAME_QUESTION.get(code, code)} if c in SIGNS and _fits_her(c, asks, bool(_BABY.search(said)))]
    return any(_re(words).search(said) for sign in signs for words in (sign.asked, sign.told) if words)


def asks_something_else(said: str) -> bool:
    """A question that is about no symptom the code knows, and no "how long?" or "is it gone now?" either: an answer to it can be about
    anything."""
    q = _question(said)
    return bool(q) and not _topics(q, set()) and not any(p.search(q) for p in (
        _FOLLOWS_UP, _CAN_SHE_STILL, _IS_IT_OVER, _IS_IT_THERE, _HOW_STRONG, _CAN_YOU_GO, _WHERE))


def _question(said: str) -> str:
    """The last question in it. "Is this Amaka?" and "how are you?" are about no symptom, and find none."""
    return next((s.strip() for s in reversed(re.findall(r"[^.!?…]+[.!?…]*", said)) if "?" in s), "")


def sounds_bad(words: str) -> bool:
    return bool(_HARD.search(words)) and not is_mild(words)


def asked_about(said: str) -> list[str]:
    """Which symptoms the last question in it is about."""
    return _topics(_question(said), set())


# One question covers both.
_SAME_QUESTION = {"no_fetal_movement": "reduced_fetal_movement", "swelling_legs_feet": "swelling_face_hands"}


def _fits_her(code: str, asks: set[str], baby: bool) -> bool:
    """The same words mean something else once she has given birth."""
    if code.startswith("baby_"):
        return baby and (not asks or code in asks)
    if code == "vaginal_bleeding":
        return "heavy_bleeding_after_birth" not in asks
    return code != "heavy_bleeding_after_birth" or code in asks


def _topics(question: str, asks: set[str]) -> list[str]:
    baby = bool(_BABY.search(question))
    out = [c for c, sign in SIGNS.items() if sign.asked and _fits_her(c, asks, baby) and _re(sign.asked).search(question)]
    # "Does the baby's skin or eyes look yellow?" is not about her own eyes.
    return [c for c in out if c.startswith("baby_")] or out


def _clauses(text: str) -> list[str]:
    return [c.strip() for c in _CLAUSE.split(text) if c and c.strip()]


# "I'm too weak to move" was written down as "the baby moves less", and is about herself. "I feel weak movements" is not.
_HERSELF = _re(rf"\b(i['’]?m|i am|i feel|i dey|i was|i get|(mak|gett?)\w* me|my (body|legs?|hands?|head|waist|back)( \w+)?)"
               rf"( (?!the\b|baby\b|him\b|it\b|he\b|she\b|her\b)[\w'’]+){{0,2}} (weak\w*|slow\w*)(?! (movement|kick)\w*)( (to|and) \w+)?|"
               rf"\b(weak|tired|sick) to \w+|\bi( \w+)? {_NOT} (even |really |dey |fit )*(move|turn|play)\b")
_ABOUT_THE_BABY = ("reduced_fetal_movement", "baby_not_feeding")


def _without_herself(code: str, answer: str) -> str:
    return _HERSELF.sub(" ", answer).strip(" .,;") if code in _ABOUT_THE_BABY else answer


def _says_so(sign: Sign, answer: str) -> tuple[str, bool]:
    """Her words from where she says that she has it, and whether she says that she does not: "no blood", "I have not seen any
    blood"."""
    denied = False
    for clause in _clauses(answer):
        if _only_asks(clause):
            continue
        for m in _re(sign.told).finditer(clause):
            if re.match(rf"{_NOT}\b", m[0], re.IGNORECASE) or not _DENIES.search(clause[:m.start()]):
                return answer[answer.index(clause):], False
            denied = True
    return "", denied


def _only_asks(clause: str) -> bool:
    return bool(_NOT_YET.search(clause) or _ASKS.search(clause) and _WILL.search(clause))


def _problem(code: str, words: str, sure: bool = True, most: int = 16) -> Problem:
    out = words.strip(" .,!?").split()
    return Problem(code=code, words=" ".join(out[:most]) + ("..." if len(out) > most else ""), sure=sure)


def is_mild(text: str) -> bool:
    rest = _NOT_VERY.sub("", text)
    return not _STRONG.search(rest) and (rest != text or bool(_MILD.search(rest)))


_HER_BODY = ("severe_headache", "blurred_vision", "severe_abdominal_pain", "vaginal_bleeding", "fever", "swelling_face_hands", "missed_medicine")


def _about_something_else(code: str, answer: str) -> bool:
    """"Does your head pain you?" - "My eyes is clear. It's very clear." On 24 December, 18:50, that "very" was a severe headache."""
    first = next(iter(_clauses(answer)), "")
    return not _re(SIGNS[code].asked).search(answer) and any(
        _re(SIGNS[c].asked).search(first) for c in _HER_BODY if c != code and SIGNS[c].asked != SIGNS[code].asked)


def _judge(code: str, question: str, answer: str) -> list[Problem | str]:
    """What her answer says about the symptom she was asked about: a problem, or the code of something that is fine."""
    if not (answer := _without_herself(code, answer)):
        return []
    sign, clauses = SIGNS[code], _clauses(answer)
    words, denied = _says_so(sign, answer)
    unsure = [_problem(code, answer, sure=False)]
    if answer.endswith("?") and len(answer.split()) < 4:
        return unsure  # "Blood?"
    if words:
        return _exactly(code, answer, words)
    no, yes = any(_NO.search(c) for c in clauses[:3]), bool(_YES.search(answer))
    good = bool(sign.good and _re(sign.good).search(question))
    either_or = bool(re.search(r"\bor\b", question) and _re(sign.told).search(question) and (good or _FINE.search(question)))
    fine = denied or any(_FINE.search(c) or sign.fine and _re(sign.fine).search(c) for c in clauses if not _DENIES.search(c))
    if _MUST_GO.search(answer) or _WAIT.search(answer) and not (yes or no or fine):
        return []  # that was no answer
    if not (yes or no) and _about_something_else(code, answer):
        return []  # nor was that. What she says about the other thing is noted all the same
    if not fine and (either_or and len(clauses) == 1 or answer.endswith("?") and len(answer.split()) < 5):
        return unsure  # "Clear, or blurry?" - "Yes."
    if len(answer.split()) <= 3 and not (yes or no or fine or _ANY_ANSWER.search(answer) or _re(sign.asked or sign.told).search(answer)):
        return []  # "First round": the television, or somebody next to her. She is asked again
    if fine or (yes if good else no):
        if yes and not (good or either_or or denied):
            return unsure  # "Any fever?" - "Yes, but I'm fine now."
        if _TROUBLE.search(answer) or code == "heavy_bleeding_after_birth" and not _DOUBT.search(answer):
            return [code]  # "a bit dizzy" is no doubt about the headache, and "it's small" none about heavy bleeding
        if sign.severe and _A_LITTLE.search(answer):
            return [code, _problem("other", answer)]
        return unsure if _DOUBT.search(answer) or _A_LITTLE.search(answer) else [code]
    where = code == "swelling_face_hands" and bool(_LEGS.search(answer) or _FACE.search(answer))
    if not (no if good else yes or where or _DESCRIBES.search(answer)):
        return unsure
    if code == "swelling_face_hands" and _LEGS.search(question) and not where:
        return unsure
    return _exactly(code, answer, answer)


def _exactly(code: str, answer: str, words: str) -> list[Problem | str]:
    """Which of our codes it really is."""
    sure = not _ASKS.search(words)  # "Is it normal to have swelling?"
    if code == "swelling_face_hands" and _LEGS.search(answer) and not _FACE.search(answer):
        return [code, _problem("swelling_legs_feet", words, sure)]
    if SIGNS[code].severe and is_mild(answer):
        return [code, _problem("other", answer)]
    if code == "reduced_fetal_movement" and _NOT_ANY_MORE.search(answer):
        code = "no_fetal_movement"
    if code == "convulsions" and _BABY.search(answer):
        code = "baby_convulsions"
    return [_problem(code, words, sure)]


def _by_herself(text: str, asked: list[str], found: list[Problem | str], asks: set[str]) -> list[Problem]:
    """What she says without being asked: "No headache, but my eyes are blurry"."""
    out, baby, problems = [], bool(_BABY.search(text)), [r for r in found if isinstance(r, Problem)]
    judged = {*asked, *(p.code for p in problems)}
    for code, sign in SIGNS.items():
        said = _without_herself(code, text)
        if code not in judged and _fits_her(code, asks, baby) and (not sign.asked or _re(sign.asked).search(said)):
            if words := _says_so(sign, said)[0]:
                out += [p for p in _exactly(code, said, words) if isinstance(p, Problem) and p.code not in judged]
    if out or any(p.sure for p in problems):
        return out
    return [_problem("other", c) for c in _clauses(text) if (m := _TROUBLE.search(c)) and not _only_asks(c) and not _DENIES.search(c[:m.start()])][:1]


def _add_words(problems: dict[str, Problem], topics: list[str], text: str) -> None:
    """To what she last complained of."""
    last = next((key for key, p in reversed(problems.items()) if p.code in topics), None)
    if last and (more := _problem("other", text, most=8).words).lower() not in problems[last].words.lower():
        problems[last] = problems[last].model_copy(update={"words": f"{problems[last].words}; {more}"})
