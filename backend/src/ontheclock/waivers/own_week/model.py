"""The linear forecast from its constants, one player at a time.

``constants.json`` holds the frozen fit (seasons through 2024) and no player data. The
feature names are those of the research code, so the two can be checked line by line.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

POSITIONS = ("QB", "RB", "WR", "TE")

#: Sleeper injury tags that mean the player will not play.
SITTING = frozenset({"out", "ir", "pup", "sus", "suspended", "na", "dnr"})

Features = Mapping[str, float | None]


@cache
def constants() -> dict[str, Any]:
    path = Path(__file__).with_name("constants.json")
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def predict(position: str, r: Features) -> float:
    """PPR points if he plays. ``rk`` is the preseason rank at his position (``None``:
    unranked); a missing or ``None`` feature takes its neutral value."""
    fitted = constants()[position]

    def z(key: str, default: float = 0.0) -> float:
        value = r.get(key)
        return default if value is None else float(value)

    k = z("rk", 999.0)
    x = math.log(min(k, 160) + 2)
    a = fitted["curve"]
    c = max(0.0, a[0] + a[1] * x + a[2] * x * x + a[3] * (k >= 900))
    weight = z("w")
    s = weight / (weight + 3)
    e, u = z("e_p"), z("e_x")
    hl = float(z("ln") >= 4)
    lvl = s * (0.4 * e + 0.6 * u) + (1 - s) * c if weight > 0 else c
    implied = z("imp", 22.5)
    dimp = implied - z("timp", 22.5)
    i = implied - 22.5
    wx = max(0.0, z("wind", 8.0) - 10)
    cold = max(0.0, 35 - z("temp", 60.0))
    st = float(z("streak") > 0)
    qbd = z("qbq") - z("qbh")
    features = {
        "c": c,
        "c(1-k)": c * (1 - s),
        "ke": s * e,
        "kx": s * u,
        "k": s,
        "last": z("l_x") * s,
        "rx": s * z("r_x"),
        "ly": (1 - s) * z("ly_p") * hl,
        "lx": (1 - s) * z("ly_x") * hl,
        "hl": (1 - s) * hl,
        "c_x": z("c_x"),
        "c_p": z("c_p"),
        "snap": s * z("e_snap"),
        "lsnap": s * z("l_snap"),
        "tsh": s * z("e_tsh"),
        "ltsh": s * z("l_tsh"),
        "csh": s * z("e_csh"),
        "lcsh": s * z("l_csh"),
        "imp": i,
        "impL": i * lvl / 10,
        "dimpL": dimp * lvl / 10,
        "spr": z("spread"),
        "sprL": z("spread") * lvl / 10,
        "home": z("home"),
        "dpa": z("dpa"),
        "dxa": z("dxa"),
        "dpaL": z("dpa") * lvl / 10,
        "wind": wx,
        "windL": wx * lvl / 10,
        "cold": cold,
        "q": z("q"),
        "qL": z("q") * lvl,
        "dnpL": z("dnp") * lvl,
        "limL": z("lim") * lvl,
        "st": st,
        "stL": st * lvl,
        "st3L": (z("streak") >= 3) * lvl,
        "vt": z("v_tsh"),
        "vc": z("v_csh"),
        "pvt": z("pv_tsh"),
        "pvc": z("pv_csh"),
        "vtL": z("v_tsh") * lvl,
        "pvtL": z("pv_tsh") * lvl,
        "pvcL": z("pv_csh") * lvl,
        "bt": z("b_tsh"),
        "bc": z("b_csh"),
        "pbt": z("pb_tsh"),
        "pbc": z("pb_csh"),
        "pbcL": z("pb_csh") * lvl,
        "pbtL": z("pb_tsh") * lvl,
        "qbd": qbd,
        "qbdL": qbd * lvl,
        "qb1": z("isqb1"),
        "qb1L": z("isqb1") * lvl,
        "moved": z("moved"),
        "movedL": z("moved") * lvl,
        "rook": float(r.get("exp") == 0),
        "age": max(0.0, z("age", 26.0) - 26),
        "lvl2": lvl**2 / 20,
    }
    total: float = fitted["intercept"] + sum(
        v * features[name] for name, v in fitted["coef"].items()
    )
    return max(0.0, total)


def chance_to_play(r: Features, *, full: bool, tag: str | None = None) -> float:
    """From this week's injury report (``q``, ``dnp``, ``out``; ``full`` practice) and,
    for a player who has missed games, how many in a row. ``tag``: Sleeper's injury tag."""
    table: dict[str, float] = constants()["chance"]
    streak = r.get("streak") or 0
    if r.get("out") or (tag or "").strip().lower() in SITTING:
        return 0.0
    if r.get("q"):
        key = "Q none" if r.get("dnp") else "Q full" if full else "Q limited"
    elif streak >= 3:
        key = "missed 3+"
    elif streak >= 1:
        key = "missed 1-2"
    else:
        key = "clear"
    return table[key]


def league_points(points_ppr: float, form_league: float, form_ppr: float) -> float:
    """A PPR number in another scoring: scaled by the player's ``FORM`` in league scoring
    over his ``FORM`` in PPR, kept between 0.5 and 2, as tested."""
    if form_ppr <= 0 or not math.isfinite(form_league) or not math.isfinite(form_ppr):
        return points_ppr
    return points_ppr * min(2.0, max(0.5, form_league / form_ppr))
