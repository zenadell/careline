"""The nearest CareLine hospital to where she is. Plain code on this computer: where a patient is never goes to a map service.

Where she is comes from, in this order: what she says ("I dey Nsukka, near the market"), the position of her phone if she shares
it, and her registered home. Towns are good to a few kilometres, which is enough to choose between hospitals."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from math import asin, cos, radians, sin, sqrt

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Hospital

Spot = tuple[float, float]
TOO_FAR = 45.0  # km. Further than that, "the nearest hospital around you" is the better advice
HER_OWN = 6.0  # km that her own clinic may be further away: it knows her and has her file
GPS_IS_GOOD = 3000.0  # metres

TOWNS: dict[str, Spot] = {
    "abakaliki": (6.325, 8.114), "abeokuta": (7.150, 3.350), "abuja": (9.058, 7.490), "ado ekiti": (7.621, 5.221),
    "akure": (7.253, 5.193), "asaba": (6.198, 6.728), "awka": (6.210, 7.070), "bauchi": (10.310, 9.843),
    "benin city": (6.335, 5.603), "birnin kebbi": (12.454, 4.198), "calabar": (4.958, 8.327), "damaturu": (11.747, 11.961),
    "dutse": (11.756, 9.339), "enugu": (6.452, 7.510), "gombe": (10.290, 11.170), "gusau": (12.170, 6.664),
    "ibadan": (7.388, 3.896), "ikeja": (6.601, 3.351), "ilorin": (8.497, 4.542), "jalingo": (8.893, 11.360),
    "jos": (9.896, 8.858), "kaduna": (10.523, 7.441), "kano": (12.002, 8.592), "katsina": (12.989, 7.601),
    "lafia": (8.494, 8.515), "lagos": (6.524, 3.379), "lokoja": (7.802, 6.733), "maiduguri": (11.833, 13.151),
    "makurdi": (7.734, 8.512), "minna": (9.614, 6.557), "osogbo": (7.771, 4.557), "owerri": (5.485, 7.035),
    "port harcourt": (4.816, 7.050), "sokoto": (13.060, 5.240), "umuahia": (5.525, 7.494), "uyo": (5.037, 7.912),
    "yenagoa": (4.925, 6.264), "yola": (9.208, 12.481),
    "aba": (5.107, 7.367), "abakpa": (6.483, 7.527), "agbor": (6.254, 6.194), "awgu": (6.072, 7.477), "badagry": (6.415, 2.881),
    "bida": (9.083, 6.010), "bodija": (7.421, 3.906), "bonny": (4.451, 7.171), "egbema": (5.550, 6.770), "eket": (4.642, 7.924),
    "emene": (6.475, 7.590), "epe": (6.584, 3.983), "funtua": (11.523, 7.308), "gboko": (7.325, 9.002), "gwagwalada": (8.943, 7.083),
    "gwarinpa": (9.108, 7.402), "ife": (7.482, 4.560), "igbo eze": (6.990, 7.460), "ijebu ode": (6.816, 3.917),
    "ikorodu": (6.616, 3.508), "ikot ekpene": (5.182, 7.715), "ikoyi": (6.454, 3.435), "ilesa": (7.628, 4.741),
    "iseyin": (7.970, 3.592), "kubwa": (9.156, 7.327), "lekki": (6.470, 3.585), "lugbe": (8.975, 7.380),
    "mararaba": (9.026, 7.600), "mubi": (10.268, 13.264), "nnewi": (6.020, 6.914), "nsukka": (6.857, 7.396),
    "nyanya": (9.024, 7.571), "obiagu": (6.450, 7.500), "offa": (8.148, 4.720), "ogbomosho": (8.133, 4.250),
    "oji river": (6.268, 7.270), "okigwe": (5.829, 7.350), "ondo": (7.100, 4.840), "onitsha": (6.146, 6.785),
    "orlu": (5.796, 7.035), "oshodi": (6.555, 3.343), "ota": (6.689, 3.232), "otukpo": (7.193, 8.139), "oyo": (7.850, 3.931),
    "potiskum": (11.709, 11.069), "sagamu": (6.833, 3.650), "sapele": (5.894, 5.677), "suleja": (9.181, 7.179),
    "surulere": (6.500, 3.353), "udi": (6.317, 7.420), "ugep": (5.809, 8.081), "ughelli": (5.490, 6.005),
    "victoria island": (6.428, 3.421), "warri": (5.517, 5.750), "wukari": (7.870, 9.779), "wuse": (9.076, 7.470),
    "yaba": (6.509, 3.378), "zaria": (11.085, 7.720),
}
# Words in a hospital's name or address that say nothing about where it is.
_COMMON = {"health", "centre", "center", "primary", "hospital", "clinic", "general", "teaching", "private", "maternity", "home", "road",
           "street", "avenue", "close", "junction", "state", "local", "government", "awaiting", "approval", "cottage", "medical",
           "north", "south", "east", "west", "central", "opposite", "near", "behind", "beside", "market", "church", "the", "and", "of",
           "demo", "community", "comprehensive", "specialist", "new", "old"}


@dataclass(frozen=True)
class Destination:
    hospital: Hospital | None  # None: no CareLine hospital near her, or nobody knows where she is
    own: bool = False
    km: float | None = None


def km(a: Spot, b: Spot) -> float:
    la1, lo1, la2, lo2 = map(radians, (*a, *b))
    return 12742 * asin(sqrt(sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2))


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z]+", text.lower().replace("-", " "))


def _has(name: list[str], said: list[str]) -> bool:
    """ "Suka" and "Nsuka" are Nsukka too. A short name must be exact."""
    def same(a: str, b: str) -> bool:
        return a == b or len(a) >= 5 and len(b) >= 4 and SequenceMatcher(None, a, b).ratio() >= 0.8
    return any(all(map(same, name, said[i:i + len(name)])) for i in range(len(said) - len(name) + 1))


def spot_of(place: str, hospitals: list[Hospital]) -> Spot | None:
    """Where the words are on the map. The part of a town that a hospital stands in says more than the town."""
    said = _words(place)
    towns = [t for t in TOWNS if _has(t.split(), said)]
    for h in hospitals:
        area = {w for w in _words(f"{h.name} {h.address}") if len(w) > 3 and w not in _COMMON} - set(TOWNS) - set(_words(h.state))
        if h.latitude is not None and any(_has([w], said) for w in area):
            return h.latitude, h.longitude
    if not towns:
        return None
    return TOWNS[max(towns, key=lambda t: (t not in ("lagos", "enugu", "ibadan", "abuja", "kano", "oyo", "ondo"), len(t)))]


def _gps(raw: str | None) -> Spot | None:
    if not raw:
        return None
    at = json.loads(raw)
    return (at["lat"], at["lng"]) if at.get("accuracy", 0) <= GPS_IS_GOOD else None


async def _on_the_map(db: AsyncSession) -> list[Hospital]:
    return [h for h in (await db.execute(select(Hospital).where(Hospital.status == "approved"))).scalars()
            if h.latitude is not None and h.longitude is not None]


async def next_nearest(db: AsyncSession, home: Hospital, but: set, *, place: str = "", gps: str | None = None) -> Hospital | None:
    """The nearest one that has not been asked yet. Where she is, or else where her own clinic is."""
    hospitals = await _on_the_map(db)
    spot = _gps(gps) or spot_of(place, hospitals) or ((home.latitude, home.longitude) if home.latitude is not None else None)
    near = sorted((km(spot, (h.latitude, h.longitude)), h.name, h) for h in hospitals if h.id not in but) if spot else []
    return near[0][2] if near and near[0][0] <= TOO_FAR else None


async def nearest(db: AsyncSession, home: Hospital | None, *, place: str = "", at_home: bool = False,
                  gps: str | None = None) -> Destination:
    """`home`: the clinic she is registered with. At home, or with nothing known, that is where she goes."""
    here = _gps(gps)
    if home and (at_home or not place and here is None):
        return Destination(home, own=True)
    hospitals = await _on_the_map(db)
    said = spot_of(place, hospitals)
    if said and here and km(said, here) < TOO_FAR:
        said = None  # her phone knows it better
    spot = said or here
    if spot is None:
        return Destination(None)
    far = sorted(((km(spot, (h.latitude, h.longitude)), h) for h in hospitals), key=lambda x: x[0])
    if not far or far[0][0] > TOO_FAR:
        return Destination(None)
    away, best = far[0]
    for d, h in far:
        if home and h.id == home.id and d <= away + HER_OWN:
            away, best = d, h
    return Destination(best, own=bool(home and best.id == home.id), km=round(away, 1))
