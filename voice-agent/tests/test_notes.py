"""What the code understands when the AI does not hand over her answers itself. Wrong the careful way is allowed, "fine" when she is
not is never allowed."""

from pathlib import Path

import pytest

from careline_voice import triage_stub
from careline_voice.backend import LocalBackend
from careline_voice.notes import call_back_in, must_go, take_notes
from careline_voice.prompts import checkin_questions
from careline_voice.schema import reports

DATA = Path(__file__).resolve().parents[1] / "data" / "demo_patients.json"
HEAD, EYES, SWELL = "Any headache these days?", "Are your eyes clear, or is anything blurry?", "Any swelling in your face, hands or legs?"
BLOOD, FEVER, BELLY = "Have you seen any blood in your pants?", "Any fever?", "Any strong belly pain?"
KICKS, TABLETS = "Is the baby kicking well?", "Are you taking your clinic tablets, like the iron and folic acid?"


@pytest.fixture
def ask(tmp_path):
    b = LocalBackend(DATA, tmp_path)

    def notes(*talk, who="p_amaka"):
        lines = [("said" if i % 2 == 0 else "heard", t) for i, t in enumerate(talk)]
        return take_notes(lines, checkin_questions(b.patients[who]) if who else ())
    return notes


def short(notes) -> dict[str, str]:
    return {c: "no" for c in notes.fine} | {p.code: "yes" if p.sure else "unsure" for p in notes.problems}


def level(notes) -> str:
    return triage_stub.score(reports(notes.problems, notes.fine)).level.value


@pytest.mark.parametrize("question, answer, expected", [
    # nothing wrong
    (HEAD, "No, not at all.", {"severe_headache": "no"}),
    (HEAD, "Not really. I don't have any headache.", {"severe_headache": "no"}),
    (HEAD, "My head is completely fine.", {"severe_headache": "no"}),
    ("Head dey pain you?", "No o, nothing do me.", {"severe_headache": "no"}),
    (EYES, "They are clear.", {"blurred_vision": "no"}),
    (EYES, "Very clear, no problem.", {"blurred_vision": "no"}),
    (EYES, "No, nothing is blurry.", {"blurred_vision": "no"}),
    (SWELL, "Nope, no swelling.", {"swelling_face_hands": "no"}),
    (BLOOD, "No, I haven't seen any.", {"vaginal_bleeding": "no"}),
    (BLOOD, "God forbid, no blood.", {"vaginal_bleeding": "no"}),
    ("You see any blood for your pant?", "I no see any blood.", {"vaginal_bleeding": "no"}),
    (FEVER, "No fever, only this heat.", {"fever": "no"}),
    (BELLY, "No, my belly is fine.", {"severe_abdominal_pain": "no"}),
    (KICKS, "Yes, all night! I can't even sleep!", {"reduced_fetal_movement": "no"}),
    (KICKS, "It's moving as well as usual.", {"reduced_fetal_movement": "no"}),
    ("Baby dey kick well?", "Yes o, e dey kick well well.", {"reduced_fetal_movement": "no"}),
    (TABLETS, "Yes, every day.", {"missed_medicine": "no"}),
    (TABLETS, "I dey take am.", {"missed_medicine": "no"}),
    # something is
    (HEAD, "Yes, a very bad one since yesterday.", {"severe_headache": "yes"}),
    (HEAD, "Yes, and it won't stop.", {"severe_headache": "yes"}),
    ("Head dey pain you?", "Yes o, my head dey pain me well well.", {"severe_headache": "yes"}),
    (HEAD, "Just a small one, it comes and goes.", {"severe_headache": "no", "other": "yes"}),
    (HEAD, "No, just a small one.", {"severe_headache": "no", "other": "yes"}),
    (EYES, "It's kind of blurry.", {"blurred_vision": "yes"}),
    (EYES, "I can't see well these days.", {"blurred_vision": "yes"}),
    ("Your eye dey clear, or e dey blur?", "E dey blur small.", {"blurred_vision": "yes"}),
    (SWELL, "Yes, my legs.", {"swelling_face_hands": "no", "swelling_legs_feet": "yes"}),
    (SWELL, "My face is swollen this morning.", {"swelling_face_hands": "yes"}),
    (SWELL, "Yes.", {"swelling_face_hands": "unsure"}),
    (BLOOD, "Yes, small blood this morning.", {"vaginal_bleeding": "yes"}),
    (BLOOD, "A little, yesterday.", {"vaginal_bleeding": "yes"}),
    (FEVER, "Yeah, a little bit.", {"fever": "yes"}),
    (BELLY, "Yes! It is too much!", {"severe_abdominal_pain": "yes"}),
    (BELLY, "Not very strong, but sometimes I feel pain in my belly.", {"severe_abdominal_pain": "no", "other": "yes"}),
    (KICKS, "Only a few times, not like before.", {"reduced_fetal_movement": "yes"}),
    (KICKS, "Not as much as before.", {"reduced_fetal_movement": "yes"}),
    (KICKS, "The baby has stopped moving.", {"no_fetal_movement": "yes"}),
    (KICKS, "No, it has not moved since yesterday.", {"no_fetal_movement": "yes"}),
    ("Baby dey kick well?", "E no dey kick again o.", {"no_fetal_movement": "yes"}),
    (TABLETS, "I don't take them, they make me vomit.", {"missed_medicine": "yes", "vomiting_persistent": "yes"}),
    (TABLETS, "They finished last week.", {"missed_medicine": "yes"}),
    # what nobody asked about
    (HEAD, "No headache, but my eyes are blurry.", {"severe_headache": "no", "blurred_vision": "yes"}),
    (FEVER, "No. But this morning I fainted in the market.", {"fever": "no", "fainting": "yes"}),
    (FEVER, "No, but water broke last night.", {"fever": "no", "water_broke": "yes"}),
    (HEAD, "No, I was just a bit dizzy.", {"severe_headache": "no", "other": "yes"}),
    ("How are you today?", "Not good, I'm bleeding.", {"vaginal_bleeding": "yes"}),
    ("How are you today?", "I haven't felt the baby move since yesterday.", {"no_fetal_movement": "yes"}),
    ("Do you have any question for the nurse?", "No, they took my blood last week. I take the blood tonic.", {}),
    # not understood: never "fine"
    (EYES, "Yes.", {"blurred_vision": "unsure"}),
    (EYES, "How do you mean?", {"blurred_vision": "unsure"}),
    (TABLETS, "What tablets?", {"missed_medicine": "unsure"}),
    (KICKS, "Hmm.", {"reduced_fetal_movement": "unsure"}),
    (KICKS, "It kicks sometimes.", {"reduced_fetal_movement": "unsure"}),
    (BLOOD, "Not one that I can think of. I'm not sure.", {"vaginal_bleeding": "unsure"}),
    (FEVER, "Yes, but I'm fine now.", {"fever": "unsure"}),
    ("Any headache, or is your head fine today?", "Yes.", {"severe_headache": "unsure"}),
    # no answer at all, and small talk
    (EYES, "Sorry, let me end the call. I'll be back.", {}),
    ("Is this Amaka?", "Yes, this is Amaka.", {}),
    ("And this baby, is it letting you sleep at all?", "Haha, small small!", {}),
])
def test_one_answer(ask, question, answer, expected):
    assert short(ask(question, answer)) == expected


@pytest.mark.parametrize("question, answer, expected", [
    ("Is the bleeding heavy, does it soak your pads?", "No, it's small.", {"heavy_bleeding_after_birth": "no"}),
    ("Is the bleeding heavy, does it soak your pads?", "Yes, three pads since morning.", {"heavy_bleeding_after_birth": "yes"}),
    ("Is the baby sucking well?", "Yes, very well.", {"baby_not_feeding": "no"}),
    ("Is the baby sucking well?", "No, she refuses the breast.", {"baby_not_feeding": "yes"}),
    ("Does the baby's body feel hot, or cold?", "No, it's normal.", {"baby_fever": "no"}),
    ("Does the baby's body feel hot, or cold?", "Very hot since last night.", {"baby_fever": "yes"}),
    ("Is the baby breathing well?", "Yes.", {"baby_breathing_problem": "no"}),
    ("Is the baby breathing well?", "It breathes very fast.", {"baby_breathing_problem": "yes"}),
    ("Does the baby's skin or eyes look yellow?", "A bit yellow, yes.", {"baby_yellow_skin": "yes"}),
    ("And you, how is your mood?", "I'm okay.", {"feeling_very_sad": "no"}),
    ("And you, how is your mood?", "I just cry all day.", {"feeling_very_sad": "yes"}),
])
def test_after_the_birth(ask, question, answer, expected):
    assert short(ask(question, answer, who="p_hauwa")) == expected


def test_the_call_in_which_nothing_was_saved(ask):
    """23 December, 20:01, shortened. She had told us all this, and the nurse got an empty report."""
    notes = ask(
        "Aww, Amaka! How are you today?", "I'm doing great. The baby is doing great as well.",
        "So sweet! Do you have any headache these days?", "Not necessarily headache. I was kind of feeling a little bit dizzy last night.",
        "Ah, dizzy? Eiya, sorry. Has it passed now, or do you still feel it?", "It's past now. I'm not feeling it anymore.",
        "Are your eyes clear these days, or do you see any spots?", "It's kind of blurry. It's not very clear as usual, so I don't know.",
        "Okay, and since when have you noticed that blurriness?", "I noticed it about a week ago.",
        "Do you have any swelling in your face, hands, or legs?", "Yes, just on my toes. One of my toes is kind of itchy and a little bit painful.",
        "Oh no, your poor toes! Since when have you noticed them swelling and itching?", "Since yesterday evening.",
        "Have you seen any blood in your pants?", "No, I didn't see any.",
        "Is your body hot these days?", "Yeah, a little bit.",
        "Any strong pain in your belly these days?", "Yes, not very strong, but sometimes I feel pain in my abdomen.",
        "Is the baby moving as well as usual?", "Yes, it's moving as well as usual.",
        "Are you taking your clinic tablets, like the iron and folic acid?", "Yes, I am. I've been taking it every day.",
        "Yay! Look at you, well done! Let me write that down.")
    assert short(notes) == {
        "severe_headache": "no", "other": "yes", "blurred_vision": "yes", "swelling_face_hands": "no", "swelling_legs_feet": "yes",
        "vaginal_bleeding": "no", "fever": "yes", "severe_abdominal_pain": "no", "reduced_fetal_movement": "no", "missed_medicine": "no"}
    words = {p.code: p.words for p in notes.problems}
    assert "week ago" in words["blurred_vision"] and "yesterday evening" in words["swelling_legs_feet"]
    assert [p.words for p in notes.problems if p.code == "other"][1].startswith("Yes, not very strong")
    assert level(notes) == "amber"


def test_danger_signs_are_red(ask):
    for talk in (
        [HEAD, "Yes, a strong headache since yesterday.", EYES, "They are blurry."],
        ["How body?", "My head dey pain me since yesterday and my eye dey blur."],
        [BLOOD, "Yes, there is blood."],
        [KICKS, "The baby has stopped moving."],
    ):
        assert level(ask(*talk)) == "red", talk


def test_the_emergency_line(ask):
    talk = ("This is CareLine, I'm here to help you. What happened?", "My wife is bleeding, please help!",
            "I'm so sorry. Where exactly are you now?", "Near the Catholic church, Abakpa junction.")
    notes = ask(*talk, who=None)
    assert short(notes) == {"vaginal_bleeding": "yes"} and notes.place == "Near the Catholic church, Abakpa junction"
    notes = ask("What happened?", "She fell from the stairs.", who=None)
    assert short(notes) == {"other": "yes"} and notes.problems[0].words == "She fell from the stairs"


ANY = "Do you have any question for the nurse?"


@pytest.mark.parametrize("question, answer, expected", [
    ("Have you seen any blood?", "Blood? No.", {"vaginal_bleeding": "no"}),
    ("Have you seen any blood?", "Bleeding? Ah, God forbid, no.", {"vaginal_bleeding": "no"}),
    ("Have you seen any blood?", "Blood? Yes, this morning.", {"vaginal_bleeding": "yes"}),
    ("Have you seen any blood?", "Blood?", {"vaginal_bleeding": "unsure"}),
    ("Any fever these days?", "Fever? No o.", {"fever": "no"}),
    (ANY, "What should I do if I start bleeding?", {}),
    (ANY, "What if I see blood?", {}),
    (ANY, "If I have a fever, can I take paracetamol?", {}),
    (ANY, "When will labour start?", {}),
    (ANY, "I'm bleeding, what should I do?", {"vaginal_bleeding": "yes"}),
    (ANY, "If I press my belly it pains me badly, what should I do?", {"severe_abdominal_pain": "yes"}),
    (ANY, "Is it normal to have swelling?", {"swelling_face_hands": "unsure"}),
    ("How are you today?", "I'm fine, I was worried you will not call.", {}),
])
def test_a_repeated_word_or_a_question_is_no_danger_sign(ask, question, answer, expected):
    """"Blood? No." once counted as bleeding: the whole family would have been called."""
    assert short(ask(question, answer)) == expected


@pytest.mark.parametrize("answer, problems, fine", [
    ("My eyes is clear. It's very clear.", [], []),  # 24 December, 18:50: it was written down as a severe headache
    ("My eyes are very blurry.", ["blurred_vision"], []),  # with a headache nobody had, this was a red alert
    ("My body is very hot.", ["fever"], []),
    ("No, my eyes are very clear.", [], ["severe_headache"]),
    ("Very strong.", ["severe_headache"], []),
    ("Since yesterday, and my body is hot.", ["severe_headache", "fever"], []),
])
def test_an_answer_about_something_else(answer, problems, fine):
    notes = take_notes([("said", "Tell me now, head dey pain you?"), ("heard", answer)])
    assert ([p.code for p in notes.problems], notes.fine) == (problems, fine)


def test_a_newborn_on_the_emergency_line(ask):
    assert short(ask("What happened?", "My baby is not breathing!", who=None))["baby_breathing_problem"] == "yes"
    assert "baby_convulsions" in short(ask("What happened?", "The baby is convulsing.", who=None))


def test_a_language_it_does_not_know_goes_to_a_nurse(ask):
    notes = ask("Kan ki na ciwo?", "A'a, lafiya lau.", "Idanunki fa?", "Suna da kyau sosai.", "Jaririn yana motsi?", "Eh, yana motsi sosai.")
    assert set(short(notes).values()) == {"unsure"} and "read the conversation" in notes.problems[0].words


@pytest.mark.parametrize("she_says, minutes", [
    ("Call me back in 5 minutes.", 5), ("Please call back in one hour", 60), ("I have to go, call me in half an hour.", 30),
    ("Sorry, let me end the call. I'll be back.", 0), ("I'm busy, call me tomorrow", 24 * 60), ("I can't talk now", 0),
])
def test_she_has_to_go(she_says, minutes):
    assert must_go(she_says) and call_back_in(she_says) == minutes


def test_she_does_not_have_to_go():
    assert not must_go("No, that's all.") and not must_go("My husband went back to the farm.")
