"""What a player's points of one week are made of: each stat the league pays for, how much
of it he had and what it paid ("84 receiving yards", 8.4). Pure, and shown only: the parts
are worked out from the same weekly stat row and the same table of points per stat as the
page's own number, which is never changed to fit them."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

OTHER = "Other scoring"
_SMALLEST = 0.005
"""A part that would print as 0.00 is left out."""


@dataclass(frozen=True)
class Part:
    what: str
    points: float


# Stat key -> (one of it, more of it), in the order the parts are listed.
_COUNTED: Mapping[str, tuple[str, str]] = {
    "pass_cmp": ("completion", "completions"),
    "pass_inc": ("incomplete pass", "incomplete passes"),
    "pass_att": ("pass thrown", "passes thrown"),
    "pass_yd": ("passing yard", "passing yards"),
    "pass_td": ("passing touchdown", "passing touchdowns"),
    "pass_2pt": ("two-point pass", "two-point passes"),
    "pass_int": ("interception lost", "interceptions lost"),
    "pass_sack": ("time sacked", "times sacked"),
    "pass_fd": ("passing first down", "passing first downs"),
    "rush_att": ("carry", "carries"),
    "rush_yd": ("rushing yard", "rushing yards"),
    "rush_td": ("rushing touchdown", "rushing touchdowns"),
    "rush_2pt": ("two-point run", "two-point runs"),
    "rush_fd": ("rushing first down", "rushing first downs"),
    "rec": ("catch", "catches"),
    "rec_yd": ("receiving yard", "receiving yards"),
    "rec_td": ("receiving touchdown", "receiving touchdowns"),
    "rec_2pt": ("two-point catch", "two-point catches"),
    "rec_fd": ("receiving first down", "receiving first downs"),
    "bonus_rec_te": ("tight end catch bonus", "tight end catch bonuses"),
    "bonus_rec_rb": ("running back catch bonus", "running back catch bonuses"),
    "bonus_rec_wr": ("receiver catch bonus", "receiver catch bonuses"),
    "fum": ("fumble", "fumbles"),
    "fum_lost": ("fumble lost", "fumbles lost"),
    "fum_rec_td": ("fumble return touchdown", "fumble return touchdowns"),
    "st_td": ("return touchdown", "return touchdowns"),
    "st_ff": ("forced fumble on a return", "forced fumbles on returns"),
    "st_fum_rec": ("return fumble recovered", "return fumbles recovered"),
    "kr_yd": ("kick return yard", "kick return yards"),
    "pr_yd": ("punt return yard", "punt return yards"),
    "fgm": ("field goal", "field goals"),
    "fgm_0_19": ("field goal under 20 yards", "field goals under 20 yards"),
    "fgm_20_29": ("field goal, 20-29 yards", "field goals, 20-29 yards"),
    "fgm_30_39": ("field goal, 30-39 yards", "field goals, 30-39 yards"),
    "fgm_40_49": ("field goal, 40-49 yards", "field goals, 40-49 yards"),
    "fgm_50p": ("field goal of 50 or more", "field goals of 50 or more"),
    "fgm_50_59": ("field goal, 50-59 yards", "field goals, 50-59 yards"),
    "fgm_60p": ("field goal of 60 or more", "field goals of 60 or more"),
    "fgm_yds": ("field goal yard", "field goal yards"),
    "fgmiss": ("field goal missed", "field goals missed"),
    "xpm": ("extra point", "extra points"),
    "xpmiss": ("extra point missed", "extra points missed"),
    "sack": ("sack", "sacks"),
    "int": ("interception", "interceptions"),
    "fum_rec": ("fumble recovered", "fumbles recovered"),
    "ff": ("forced fumble", "forced fumbles"),
    "safe": ("safety", "safeties"),
    "blk_kick": ("blocked kick", "blocked kicks"),
    "def_td": ("defensive touchdown", "defensive touchdowns"),
    "def_st_td": ("return touchdown", "return touchdowns"),
    "def_st_ff": ("forced fumble on a return", "forced fumbles on returns"),
    "def_st_fum_rec": ("return fumble recovered", "return fumbles recovered"),
    "def_kr_yd": ("kick return yard", "kick return yards"),
    "def_2pt": ("two-point return", "two-point returns"),
    "idp_tkl": ("tackle", "tackles"),
    "idp_tkl_solo": ("solo tackle", "solo tackles"),
    "idp_tkl_ast": ("assisted tackle", "assisted tackles"),
    "idp_tkl_loss": ("tackle for loss", "tackles for loss"),
    "idp_sack": ("sack", "sacks"),
    "idp_int": ("interception", "interceptions"),
    "idp_pass_def": ("pass defended", "passes defended"),
    "idp_ff": ("forced fumble", "forced fumbles"),
    "idp_fum_rec": ("fumble recovered", "fumbles recovered"),
    "idp_qb_hit": ("quarterback hit", "quarterback hits"),
    "idp_def_td": ("defensive touchdown", "defensive touchdowns"),
}
# Stat key -> what its one of it says; how many there were says nothing.
_REACHED: Mapping[str, str] = {
    "bonus_pass_yd_300": "300-yard passing bonus",
    "bonus_pass_yd_400": "400-yard passing bonus",
    "bonus_rush_yd_100": "100-yard rushing bonus",
    "bonus_rush_yd_200": "200-yard rushing bonus",
    "bonus_rec_yd_100": "100-yard receiving bonus",
    "bonus_rec_yd_200": "200-yard receiving bonus",
    "bonus_rush_rec_yd_100": "100-yard rushing and receiving bonus",
    "bonus_rush_rec_yd_200": "200-yard rushing and receiving bonus",
}
# Long plays: stat key -> (what, the yards it takes).
_LONG: Mapping[str, tuple[str, int]] = {
    "pass_cmp_40p": ("completion", 40),
    "pass_td_40p": ("passing touchdown", 40),
    "pass_td_50p": ("passing touchdown", 50),
    "rush_40p": ("run", 40),
    "rush_td_40p": ("rushing touchdown", 40),
    "rush_td_50p": ("rushing touchdown", 50),
    "rec_40p": ("catch", 40),
    "rec_td_40p": ("receiving touchdown", 40),
    "rec_td_50p": ("receiving touchdown", 50),
}


def _number(value: float) -> str:
    return str(round(value)) if value == round(value) else f"{value:g}"


def _what(key: str, count: float, stats: Mapping[str, float]) -> str | None:
    """The words for one paid stat; ``None``: it goes in :data:`OTHER`."""
    if key.startswith("pts_allow_") and "pts_allow" in stats:
        return f"Allowed {_number(stats['pts_allow'])} points"
    if key.startswith("yds_allow_") and "yds_allow" in stats:
        return f"Allowed {_number(stats['yds_allow'])} yards"
    if (bonus := _REACHED.get(key)) is not None:
        return bonus
    if (long := _LONG.get(key)) is not None:
        return f"{_number(count)} {long[0]} of {long[1]} yards or more"
    if (words := _COUNTED.get(key)) is not None:
        return f"{_number(count)} {words[0 if count == 1 else 1]}"
    return None


def _order(key: str) -> int:
    ranks = (*_COUNTED, *_LONG, *_REACHED)
    return ranks.index(key) if key in ranks else len(ranks)


def points_from(stats: Mapping[str, float], table: Mapping[str, float]) -> tuple[Part, ...]:
    """The parts of one week's ``stats`` under ``table`` (points per unit, by Sleeper's
    stat names). Stats nothing here names are added up in one part, :data:`OTHER`."""
    found: list[Part] = []
    other = 0.0
    for key in sorted(table, key=_order):
        count, pays = stats.get(key, 0.0), table[key]
        points = count * pays
        if not math.isfinite(points) or abs(points) < _SMALLEST:
            continue
        what = _what(key, count, stats)
        if what is None:
            other += points
        else:
            found.append(Part(what, round(points, 2)))
    if abs(other) >= _SMALLEST:
        found.append(Part(OTHER, round(other, 2)))
    return tuple(found)
