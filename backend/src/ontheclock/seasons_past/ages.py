"""How old the best players have been (issue #2881): the best 12 and 24 at each position of
every season in :mod:`.build`'s files, by age on 1 September, and how many of the best 24
at an age were there again the season after. A count of the past; no advice reads it."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache

from ontheclock.adapters.sleeper.projections import league_table, played_scorer
from ontheclock.domain.models import ScoringSettings
from ontheclock.seasons_past.leaders import Season, every_season

POSITIONS = ("QB", "RB", "WR", "TE")
FIRST_CUT = 12
SECOND_CUT = 24
NAMED = 3


@dataclass(frozen=True, slots=True)
class Aged:
    season: Season
    age: int
    rank: int
    again: bool | None
    """Among the best 24 the season after too; ``None``: that season isn't over."""


def best_of(seasons: Mapping[int, Sequence[Season]], position: str, per_catch: float) -> list[Aged]:
    """Every season's best :data:`SECOND_CUT` at ``position``, those with no birth date left
    out."""
    scoring = ScoringSettings(points_per_reception=per_catch, passing_td_points=4.0)
    score = played_scorer(league_table(scoring))
    ranked = {
        year: sorted(
            (s for s in held if s.position == position),
            key=lambda s: (-score(s.stats), s.name, s.player_id),
        )[:SECOND_CUT]
        for year, held in seasons.items()
    }
    there = {year: {s.player_id for s in best} for year, best in ranked.items()}
    out = []
    for year in sorted(ranked):
        following = there.get(year + 1)
        for place, season in enumerate(ranked[year], start=1):
            if season.age is None:
                continue
            again = None if following is None else season.player_id in following
            out.append(Aged(season, season.age, place, again))
    return out


@cache
def held(position: str, per_catch: float) -> Sequence[Aged]:
    """:func:`best_of` the shipped files, worked out once: they only change with the server."""
    return tuple(best_of(every_season(), position, per_catch))


@dataclass(frozen=True, slots=True)
class Bar:
    age: int
    top12: int
    top24: int
    again: int
    """Of :attr:`of`, those among the best 24 the season after."""
    of: int
    """The seasons of this age whose next season is over."""


def bars(found: Sequence[Aged]) -> list[Bar]:
    """One bar an age, youngest first, with no gap between the ages."""
    if not found:
        return []
    ages = range(min(a.age for a in found), max(a.age for a in found) + 1)
    by_age = {age: [a for a in found if a.age == age] for age in ages}
    return [
        Bar(
            age,
            sum(a.rank <= FIRST_CUT for a in here),
            len(here),
            sum(a.again is True for a in here),
            sum(a.again is not None for a in here),
        )
        for age, here in by_age.items()
    ]


def extremes(found: Sequence[Aged]) -> tuple[list[Aged], list[Aged]]:
    """The oldest and youngest of the best :data:`FIRST_CUT`, a player once: his oldest
    season among the oldest, his youngest among the youngest."""
    top = [a for a in found if a.rank <= FIRST_CUT]

    def first(ordered: list[Aged]) -> list[Aged]:
        out: dict[str, Aged] = {}
        for one in ordered:
            out.setdefault(one.season.player_id, one)
        return list(out.values())[:NAMED]

    def born(one: Aged) -> int:
        """Days lived by that 1 September, to order two of one age."""
        assert one.season.born is not None  # noqa: S101 - best_of leaves the others out
        return one.season.year * 366 - one.season.born.toordinal()

    return (
        first(sorted(top, key=lambda a: (-born(a), a.season.name))),
        first(sorted(top, key=lambda a: (born(a), a.season.name))),
    )


def unborn(seasons: Mapping[int, Sequence[Season]]) -> int:
    """Players in the files with no birth date."""
    return len({s.player_id for held_ in seasons.values() for s in held_ if s.born is None})
