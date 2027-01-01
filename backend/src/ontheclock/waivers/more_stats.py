"""The "More" numbers of the stats table (issue #3122): first downs, drops and the like,
rates worked out from sums, and a player's share of his club's throws and carries. Pure.

Sleeper's ``rec_air_yd`` counts the yards in the air of *caught* passes only (receiving
yards less yards after the catch), so it gives the depth of a catch, not of a throw. Its
first downs leave touchdowns out; the NFL counts them, so they are added back."""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Mapping, Sequence

COUNTS = (
    "rec_first_downs",
    "rush_first_downs",
    "drops",
    "broken_tackles",
    "after_contact",
    "sacks",
)
"""Those a game's average divides; a rate or a share it leaves alone."""
ENOUGH = {"targets": 20, "carries": 30, "passes": 50}
"""Tries in a season a rate needs before it is ranked; fewer weeks need fewer."""
_TRIES = {"targets": "rec_tgt", "carries": "rush_att", "passes": "pass_att"}
_SEASON_WEEKS = 17


def _sum(games: Sequence[Mapping[str, float]], key: str) -> float | None:
    found = [v for stats in games if (v := stats.get(key)) is not None and math.isfinite(v)]
    return sum(found) if found else None


def _rate(top: float | None, bottom: float | None, scale: float = 1.0) -> float | None:
    if top is None or not bottom:
        return None
    return round(scale * top / bottom, 1)


def more_numbers(
    games: Sequence[Mapping[str, float]], present: Collection[str]
) -> dict[str, float | None]:
    """The numbers over ``games`` (or one season's totals). ``present``: the stats anybody
    has in them, so that "none" (0) is told from "not kept" (``None``)."""
    tries = {key: _sum(games, key) for key in ("rec_tgt", "rec", "rush_att", "pass_att")}

    def of(key: str, base: str) -> float | None:
        found = _sum(games, key)
        if found is None and key in present and tries[base] is not None:
            return 0.0
        return found

    def first_downs(key: str, scores: str, base: str) -> float | None:
        found = of(key, base)
        return None if found is None else found + (_sum(games, scores) or 0.0)

    catches, thrown, carries = tries["rec"], tries["pass_att"], tries["rush_att"]
    return {
        "rec_first_downs": first_downs("rec_fd", "rec_td", "rec_tgt"),
        "rush_first_downs": first_downs("rush_fd", "rush_td", "rush_att"),
        "drops": of("rec_drop", "rec_tgt"),
        "broken_tackles": of("rush_btkl", "rush_att"),
        "after_contact": of("rush_yac", "rush_att"),
        "sacks": of("pass_sack", "pass_att"),
        "catch_depth": _rate(of("rec_air_yd", "rec"), catches),
        "yac_catch": _rate(of("rec_yar", "rec"), catches),
        "yards_target": _rate(of("rec_yd", "rec_tgt"), tries["rec_tgt"]),
        "yards_carry": _rate(of("rush_yd", "rush_att"), carries),
        "yards_attempt": _rate(of("pass_yd", "pass_att"), thrown),
        "completion_rate": _rate(of("pass_cmp", "pass_att"), thrown, 100.0),
        "td_rate": _rate(of("pass_td", "pass_att"), thrown, 100.0),
        "int_rate": _rate(of("pass_int", "pass_att"), thrown, 100.0),
        "target_share": None,
        "carry_share": None,
    }


def too_few(games: Sequence[Mapping[str, float]], weeks: int) -> tuple[str, ...]:
    """Which kinds of tries are too few, over ``weeks`` weeks, for their rates to count."""
    part = min(weeks, _SEASON_WEEKS) / _SEASON_WEEKS
    return tuple(
        name for name, least in ENOUGH.items() if (_sum(games, _TRIES[name]) or 0.0) < least * part
    )


Club = tuple[int, str]
"""A week and a club."""


def club_totals(
    rows: Iterable[tuple[Club, Mapping[str, float]]],
) -> dict[Club, tuple[float, float]]:
    """Each club's throws to somebody and carries in each week, over every player's row."""
    found: dict[Club, tuple[float, float]] = {}
    for club, stats in rows:
        targets, carries = found.get(club, (0.0, 0.0))
        found[club] = (targets + stats.get("rec_tgt", 0.0), carries + stats.get("rush_att", 0.0))
    return found


def _played(stats: Mapping[str, float]) -> bool:
    return stats.get("gp", 0.0) >= 1.0 or "rec_tgt" in stats or "rush_att" in stats


def shares(
    games: Iterable[tuple[Club, Mapping[str, float]]],
    totals: Mapping[Club, tuple[float, float]],
) -> dict[str, float | None]:
    """His part of the throws and carries of the clubs he played for, in the weeks he
    played for them: 0 to 100."""
    mine = [0.0, 0.0]
    theirs = [0.0, 0.0]
    seen = [False, False]
    for club, stats in games:
        if not _played(stats):
            continue
        for at, key in enumerate(("rec_tgt", "rush_att")):
            theirs[at] += totals.get(club, (0.0, 0.0))[at]
            if key in stats:
                mine[at] += stats[key]
                seen[at] = True
    return {
        name: _rate(mine[at], theirs[at], 100.0) if seen[at] else None
        for at, name in enumerate(("target_share", "carry_share"))
    }
