"""What CareLine does for a woman in danger until somebody is with her: one small thing in each turn, in this order.

It treats nothing and names no disease. It keeps her safe, finds out what the nurse needs to know, and gets a person to her side.

Where it comes from:
- The waters have broken (a pad and no tampon; tell the midwife if they smell, are coloured or bloody; the baby moves less):
  nhs.uk, "Signs that labour has begun".
- A cord that can be felt or seen (do not touch it or push it back, knees and elbows on the floor, nothing to eat or drink):
  Royal College of Obstetricians and Gynaecologists, "Umbilical cord prolapse in late pregnancy".
- A fit (cushion the head, nothing in the mouth, on the side when it has stopped, note the time, stay): nhs.uk, "What to do if
  someone has a seizure (fit)".
- Heavy bleeding (lie down, legs raised, keep warm): St John Ambulance, "Severe bleeding".
- Sitting up when breathing is hard, lying down when faint, a newborn skin to skin: general first aid.
A CLINICIAN HAS TO APPROVE THIS LIST before real patients hear it, like the rules of the rules engine (docs)."""

from __future__ import annotations

from collections.abc import Iterable

_WATER = (
    "ask if they can feel or see anything coming out down there, like a cord. ONLY if yes: they must not touch it or push it back, and go down on "
    "their knees and elbows on the floor at once, head low and bottom up, stay like that, and eat and drink nothing",
    "ask what the water looks like: clear, or green, brown or bloody, and if it smells bad",
    "ask if pains come and go, how many minutes apart, and if they feel that they want to push",
    "ask if the baby is moving as usual",
    "they put on a clean pad or a clean folded cloth, never a tampon, and put nothing inside",
    "they lie down on their left side and do not walk around",
)
_BLEEDING = (
    "they lie down now, with their legs raised on a pillow, and keep warm",
    "ask how much it is: how many pads or cloths are soaked since it began, and if it is still running",
    "they use a clean pad or cloth, put nothing inside, and keep the used ones to show the nurse",
    "ask if they feel faint, cold or very thirsty",
)
_FIT = (
    "ask if the shaking has stopped, and if she is awake now",
    "whoever is with her: hard things away from her, something soft under her head, never hold her down, and nothing in her mouth",
    "as soon as the shaking has stopped, they turn her on her left side, and nobody leaves her alone",
    "ask how long it lasted, and if it was the first one",
)
_HEAD = (
    "they lie down on their left side, in a quiet place without strong light, and do not get up alone",
    "ask if anything has changed since it began: the eyes, or a pain under the ribs",
    "somebody has to be with them. If they ever shake or do not answer: on the left side, and nothing in the mouth",
)
_BREATH = (
    "they sit up straight, lean a little forward, and open tight clothes and a window",
    "ask if their lips or fingers look blue or grey, and if there is pain in the chest",
    "breathe slowly together with them: in, and slowly out",
)
_FAINT = ("they lie down on their left side and do not stand up alone", "ask if they hit anything when they fell, and if there is any blood")
_BELLY = (
    "they lie down on their left side, in the way that hurts least",
    "ask if the pain comes and goes or stays, if there is any blood, and if they feel that they want to push",
    "ask if the baby is moving as usual",
)
_BABY_QUIET = ("they lie down on their left side with a hand on the belly, and tell you when they feel the baby",
               "ask when they last felt the baby move, and if there is any blood, water or pain")
_FEVER = ("they drink clean water in small sips, wear something light, and lie down", "ask if they shiver, and since when they are hot")
_NEWBORN = (
    "the baby lies on the mother's bare chest, skin on skin, both covered with a cloth, the baby's head too",
    "ask if the baby is breathing easily, and what colour the lips are",
    "ask if the baby wakes up when they rub the feet, and when it last drank",
)
_BY_SIGN: tuple[tuple[frozenset[str], tuple[str, ...]], ...] = (
    (frozenset({"convulsions"}), _FIT),
    (frozenset({"water_broke"}), _WATER),
    (frozenset({"vaginal_bleeding", "heavy_bleeding_after_birth"}), _BLEEDING),
    (frozenset({"difficulty_breathing"}), _BREATH),
    (frozenset({"fainting"}), _FAINT),
    (frozenset({"severe_abdominal_pain", "labour_pains"}), _BELLY),
    (frozenset({"severe_headache", "blurred_vision", "swelling_face_hands"}), _HEAD),
    (frozenset({"no_fetal_movement", "reduced_fetal_movement"}), _BABY_QUIET),
    (frozenset({"fever", "foul_smelling_discharge"}), _FEVER),
)
# A person at her side is worth more than anything we can say. To stay with her, not to send her off with a stranger.
SOMEBODY = ("ask who is near enough to hear them. If nobody is in the room, they call out loud, or knock on the wall, for a neighbour to come and stay "
            "with them")
AT_HOME = ("the door is open, so that whoever comes can get in, and the clinic card and a charger lie next to the phone",)
AND_THEN = ("ask how they feel now, compared with the start of the call", "say one calm, kind thing about how well they are doing")


def care_for(codes: Iterable[str]) -> list[str]:
    """In the order in which it is done. The first thing for her worst sign, then somebody at her side, then the rest."""
    have = set(codes)
    lists = [steps for signs, steps in _BY_SIGN if signs & have]
    if any(c.startswith("baby_") for c in have):
        lists.insert(0, _NEWBORN)
    first, rest = [s[0] for s in lists], [step for s in lists for step in s[1:]]
    return list(dict.fromkeys([*first, SOMEBODY, *rest, *AT_HOME]))
