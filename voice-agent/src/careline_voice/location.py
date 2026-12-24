"""Location layer 2 from the plan: match what the caller says against the
registered address and landmark. Plain code, no AI."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

# Words that carry no location information in English or Pidgin.
_STOP = {
    "the", "a", "an", "at", "by", "near", "opposite", "close", "to", "beside", "behind",
    "in", "on", "of", "and", "my", "i", "am", "dey", "de", "for", "na", "side", "house",
    "street", "road", "junction", "area", "there", "here", "around", "front", "back",
    "we", "us", "our", "me", "now", "inside", "just", "no", "far", "from",
}

MATCH_THRESHOLD = 0.5
# "At home", "I dey my house". Not "at my sister's house", and not "I'm not at home".
_HOME = re.compile(r"\b(at|for|in|dey) (my |our |the )?(home|house)\b|^\W*(yes\W+)?(my |our )?(home|house)\b", re.IGNORECASE)
_AWAY = re.compile(r"\b(not|no|never|left|far|outside|isn['’]?t)\b", re.IGNORECASE)


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if w not in _STOP and len(w) > 1}


def _fuzzy_overlap(said: set[str], known: set[str]) -> float:
    """Share of known words that the caller said (allowing small spelling slips)."""
    if not known:
        return 0.0
    hits = 0
    for k in known:
        if k in said or any(SequenceMatcher(None, k, s).ratio() >= 0.8 for s in said):
            hits += 1
    return hits / len(known)


def match_location(said: str, address: str, landmark: str) -> tuple[bool, float]:
    """Return (matches_registered_place, score 0..1)."""
    if _HOME.search(said) and not _AWAY.search(said):
        return True, 1.0
    said_t = _tokens(said)
    if not said_t:
        return False, 0.0
    scores = [_fuzzy_overlap(said_t, _tokens(x)) for x in (landmark, address) if x]
    best = max(scores, default=0.0)
    return best >= MATCH_THRESHOLD, round(best, 2)
