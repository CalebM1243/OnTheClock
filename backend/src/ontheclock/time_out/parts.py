"""The injured body part, from the words of an injury report or of Sleeper."""

from __future__ import annotations

import re
from collections.abc import Mapping

LABELS: Mapping[str, str] = {
    "achilles": "Achilles",
    "ankle": "Ankle",
    "back": "Back",
    "biceps": "Biceps",
    "calf": "Calf",
    "chest": "Chest",
    "collarbone": "Collarbone",
    "concussion": "Concussion",
    "elbow": "Elbow",
    "finger": "Finger",
    "foot": "Foot",
    "forearm": "Forearm",
    "groin": "Groin",
    "hamstring": "Hamstring",
    "hand": "Hand",
    "heel": "Heel",
    "hip": "Hip",
    "knee": "Knee",
    "neck": "Neck",
    "oblique": "Oblique",
    "pectoral": "Pectoral",
    "quad": "Quad",
    "ribs": "Ribs",
    "shoulder": "Shoulder",
    "thigh": "Thigh",
    "thumb": "Thumb",
    "toe": "Toe",
    "wrist": "Wrist",
}
"""Everything else (illness, rest, "not injury related", personal) is left out."""
_ALSO = {
    "feet": "foot",
    "hamstrings": "hamstring",
    "hips": "hip",
    "quadricep": "quad",
    "quadriceps": "quad",
    "rib": "ribs",
}


def part_of(words: str | None) -> str | None:
    """A key of :data:`LABELS` for ``"Right Hamstring"`` and the like; ``None`` for what
    isn't an injury to a part of the body. Two parts at once count as the first."""
    split = [w for w in re.split(r"[ ,/()-]+", (words or "").strip().lower()) if w]
    if split and split[0] in ("left", "right"):
        split = split[1:]
    if not split:
        return None
    found = _ALSO.get(split[0], split[0])
    return found if found in LABELS else None
