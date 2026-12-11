"""Sleeper's season projections as baselines in a league's own scoring.

Sleeper's apps show a season projection for every player (supplied to it by a stats
company; the payload names which). The same numbers are served, read-only and without
a login, from ``api.sleeper.com``. That endpoint is **not in Sleeper's published API**:
it can change or go away without notice, which is why everything read from it is
checked here and why the rest of the code only ever sees
:class:`~ontheclock.valuation.value.Baseline`.

One row per player: ``player_id``, a ``player`` block (name, position, team), and
``stats``, a flat table of projected season totals whose keys are the keys of a
league's ``scoring_settings`` (``pass_yd``, ``rec``, ``bonus_rec_te``...). Rows of
players with a projection also carry Sleeper's own totals for three standard scorings
(``pts_std``, ``pts_half_ppr``, ``pts_ppr``).

**Points in a league's scoring** start from Sleeper's ``pts_std`` and add, for every
stat the row has, the difference between what the league pays for it and what
standard scoring pays::

    points = pts_std + sum((league[key] - STANDARD[key]) x stats[key])

For quarterbacks, backs, receivers, tight ends and kickers this is the same as
scoring the stats outright, because ``pts_std`` is exactly ``STANDARD`` applied to the
row. Starting from Sleeper's number matters for defenses: their rows leave out the
points-allowed part of the projection, so their total cannot be rebuilt from the
stats, only adjusted.

What this cannot do is named in the result instead of guessed: a league rule for a
stat no projection has (a bonus for a 100-yard game, points per sack taken) moves
nobody's points.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Annotated, Any

from pydantic import BeforeValidator, Field, TypeAdapter

from ontheclock.adapters.sleeper.schemas import LooseInt, OptionalSleeperId, SleeperId, SleeperModel
from ontheclock.domain.enums import Position
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.domain.nfl import normalize_position
from ontheclock.valuation.value import MAX_POINTS, Baseline

SEASON_POSITIONS: tuple[str, ...] = ("QB", "RB", "WR", "TE", "K", "DEF")
"""The positions asked for. Individual defensive players are left out with the formats
that use them."""

MAX_ROWS = 20_000
"""Sleeper lists about 3,300 players; a payload several times that is not this one."""

STANDARD: Mapping[str, float] = MappingProxyType(
    {
        # Offense and kicking: checked against Sleeper's own season totals (see
        # ``standard_check``).
        "pass_yd": 0.04,
        "pass_td": 4.0,
        "pass_2pt": 2.0,
        "pass_int": -1.0,
        "rush_yd": 0.1,
        "rush_td": 6.0,
        "rush_2pt": 2.0,
        "rec_yd": 0.1,
        "rec_td": 6.0,
        "rec_2pt": 2.0,
        "fum_lost": -2.0,
        "fum_rec_td": 6.0,
        "st_td": 6.0,
        "st_ff": 1.0,
        "st_fum_rec": 1.0,
        "xpm": 1.0,
        "xpmiss": -1.0,
        "fgm_0_19": 3.0,
        "fgm_20_29": 3.0,
        "fgm_30_39": 3.0,
        "fgm_40_49": 4.0,
        "fgm_50p": 5.0,
        "fgmiss": -1.0,
        # Team defense: Sleeper's default league settings. Season totals for defenses
        # do not add up from their stat lines, so these could not be checked the same
        # way; they only matter for a league that changed its defense scoring.
        "sack": 1.0,
        "int": 2.0,
        "fum_rec": 2.0,
        "def_td": 6.0,
        "def_st_td": 6.0,
        "safe": 2.0,
        "blk_kick": 2.0,
        "ff": 1.0,
        "def_st_ff": 1.0,
        "def_st_fum_rec": 1.0,
        "pts_allow_0": 10.0,
        "pts_allow_1_6": 7.0,
        "pts_allow_7_13": 4.0,
        "pts_allow_14_20": 1.0,
        "pts_allow_21_27": 0.0,
        "pts_allow_28_34": -1.0,
        "pts_allow_35p": -4.0,
    }
)
"""What ``pts_std`` pays per unit of each stat. Anything not listed pays nothing
(receptions included: that is what makes it standard)."""

_CHECKED_POSITIONS = frozenset({Position.QB, Position.RB, Position.WR, Position.TE, Position.K})


def _is_amount(key: str) -> bool:
    """Whether a key of ``stats`` is an amount of something a league could pay for,
    and not a total (``pts_ppr``), a draft position (``adp_ppr``) or a rank. Points a
    defense allowed (``pts_allow_7_13``) are amounts."""
    if key.startswith("pts_"):
        return key.startswith("pts_allow")
    return not key.startswith(("adp_", "pos_adp_", "pos_rank_", "rank_"))


_MAIN = frozenset(Position(code) for code in SEASON_POSITIONS)


# -------------------------------------------------------------------------- payload


def _amounts(value: Any) -> Any:
    """Keep the numbers of a stats table; drop nulls, text and anything not finite."""
    if not isinstance(value, dict):
        return {}
    return {
        key: float(number)
        for key, number in value.items()
        if isinstance(key, str)
        and isinstance(number, (int, float))
        and not isinstance(number, bool)
        and math.isfinite(number)
    }


def _texts(value: Any) -> Any:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(item for item in value if isinstance(item, str))


def _text_or_none(value: Any) -> Any:
    return value if isinstance(value, str) else None


LooseText = Annotated[str | None, BeforeValidator(_text_or_none)]


class SleeperStatPlayer(SleeperModel):
    first_name: LooseText = None
    last_name: LooseText = None
    position: LooseText = None
    fantasy_positions: Annotated[tuple[str, ...], BeforeValidator(_texts)] = ()
    team: LooseText = None


class SleeperStatRow(SleeperModel):
    """One player's row of a projections (or stats) payload."""

    player_id: SleeperId = Field(min_length=1, max_length=40)
    stats: Annotated[dict[str, float], BeforeValidator(_amounts)] = Field(default_factory=dict)
    player: SleeperStatPlayer | None = None
    company: LooseText = None
    """Who supplied the numbers to Sleeper."""
    category: LooseText = None
    """``proj`` for projections, ``stat`` for results."""
    season: OptionalSleeperId = None
    week: LooseInt = None
    """``None`` for a whole season."""
    updated_at: LooseInt = None
    """Epoch milliseconds."""


STAT_ROWS: TypeAdapter[list[SleeperStatRow]] = TypeAdapter(list[SleeperStatRow])


# ------------------------------------------------------------------------- scoring


def league_table(scoring: ScoringSettings) -> dict[str, float]:
    """What the league pays per unit of each stat, by Sleeper's keys.

    A league's own table is taken as it is: a stat it does not list pays nothing. A
    draft with no league (a mock) only has a label, so it gets standard scoring with
    the label's points per reception.
    """
    if scoring.raw:
        return {key: value for key, value in scoring.raw.items() if math.isfinite(value)}
    table = dict(STANDARD)
    table["pass_td"] = scoring.passing_td_points
    if scoring.points_per_reception:
        table["rec"] = scoring.points_per_reception
    if scoring.te_reception_bonus:
        table["bonus_rec_te"] = scoring.te_reception_bonus
    return table


def _differences(table: Mapping[str, float]) -> dict[str, float]:
    """Per stat, what the league pays over (or under) standard scoring; only those
    that differ."""
    return {
        key: difference
        for key in table.keys() | STANDARD.keys()
        if _is_amount(key) and (difference := table.get(key, 0.0) - STANDARD.get(key, 0.0)) != 0.0
    }


def league_points(row: SleeperStatRow, table: Mapping[str, float]) -> float | None:
    """The row's season points in the league's scoring; ``None`` for a player Sleeper
    has no projection for (no ``pts_std``)."""
    standard = row.stats.get("pts_std")
    if standard is None:
        return None
    return _points(standard, row.stats, _differences(table))


def _points(standard: float, stats: Mapping[str, float], differences: Mapping[str, float]) -> float:
    return standard + math.fsum(
        difference * stats[key] for key, difference in differences.items() if key in stats
    )


def position_of(row: SleeperStatRow) -> Position | None:
    """The position the player fills in a fantasy lineup: his listed position if it is
    one of the six a standard lineup has, else the first of his fantasy positions that
    is (a cornerback who also plays receiver is a receiver here)."""
    player = row.player
    if player is None:
        return None
    listed = [normalize_position(code) for code in (player.position, *player.fantasy_positions)]
    for position in listed:
        if position in _MAIN:
            return position
    return next((position for position in listed if position is not None), None)


def _name(row: SleeperStatRow) -> str:
    player = row.player
    if player is None:
        return row.player_id
    name = " ".join(part.strip() for part in (player.first_name, player.last_name) if part)
    return name.strip()[:120] or row.player_id


class ProjectionBoard(DomainModel):
    """Baselines for one league from one projections payload, and what to know about
    them."""

    season: str | None
    source: str | None
    """The company behind the numbers, as the payload names it."""
    as_of: datetime | None
    """When the newest row was last updated."""
    baselines: tuple[Baseline, ...]
    """Best first."""
    rows: int
    without_projection: int
    """Rows of players Sleeper projects nothing for (most of the league's depth)."""
    left_out: dict[str, int] = Field(default_factory=dict)
    """Other rows that gave no baseline, by reason."""
    rules_not_applied: dict[str, float] = Field(default_factory=dict)
    """League rules that differ from standard scoring but that no projection has the
    stat for (key and what the league pays). Nobody's points include them."""
    standard_stats_unpaid: tuple[str, ...] = ()
    """Stats standard scoring pays for that the league's table does not list at all.
    They are counted as paying nothing, which is right for a league that turned them
    off and wrong if its table was cut short."""


def season_baselines(rows: Sequence[SleeperStatRow], scoring: ScoringSettings) -> ProjectionBoard:
    """Baselines in ``scoring`` for every player the season payload projects.

    Raises ``ValueError`` for rows of a single week: those are not season totals.
    """
    if len(rows) > MAX_ROWS:
        raise ValueError(f"more than {MAX_ROWS} projection rows")
    if any(row.week is not None for row in rows):
        raise ValueError("these are weekly rows, not a season's")
    table = league_table(scoring)
    differences = _differences(table)
    seen_stats: set[str] = set()
    baselines: dict[str, Baseline] = {}
    left_out: Counter[str] = Counter()
    without = 0
    for row in rows:
        seen_stats.update(row.stats)
        standard = row.stats.get("pts_std")
        if standard is None:
            without += 1
            continue
        key = f"sleeper:{row.player_id}"
        if key in baselines:
            left_out["listed twice"] += 1
            continue
        points = _points(standard, row.stats, differences)
        if not abs(points) <= MAX_POINTS:
            left_out["points out of range"] += 1
            continue
        baselines[key] = Baseline(
            player_id=key, name=_name(row), position=position_of(row), points=points
        )
    updated = [row.updated_at for row in rows if row.updated_at]
    return ProjectionBoard(
        season=_most_common(row.season for row in rows),
        source=_most_common(row.company for row in rows),
        as_of=_from_ms(max(updated)) if updated else None,
        baselines=tuple(sorted(baselines.values(), key=lambda one: (-one.points, one.player_id))),
        rows=len(rows),
        without_projection=without,
        left_out=dict(left_out),
        rules_not_applied={
            key: table.get(key, 0.0)
            for key in sorted(differences)
            if key not in seen_stats and key in table
        },
        standard_stats_unpaid=tuple(sorted(key for key in STANDARD if key not in table)),
    )


def _most_common(values: Iterable[str | None]) -> str | None:
    counts = Counter(value for value in values if value)
    return counts.most_common(1)[0][0] if counts else None


def _from_ms(value: int) -> datetime | None:
    try:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


# --------------------------------------------------------------------------- check


class StandardCheck(DomainModel):
    """How well :data:`STANDARD` explains Sleeper's own ``pts_std`` in a payload."""

    rows: int
    """Rows with a ``pts_std``, at the positions that can be checked."""
    exact: int
    """Of those, rows whose stats score to ``pts_std`` within ``tolerance``."""
    by_position: dict[Position, tuple[int, int]]
    """Per position: (rows, exact)."""
    worst: float
    """The largest gap, in points."""

    @property
    def share(self) -> float:
        return self.exact / self.rows if self.rows else 0.0


def standard_check(rows: Iterable[SleeperStatRow], tolerance: float = 0.06) -> StandardCheck:
    """Score every row's stats with :data:`STANDARD` and compare with the ``pts_std``
    Sleeper gives. Works on projections and on results (the stats endpoint has the
    same shape). Defenses are not counted: their totals do not come from their rows.

    This is the evidence the table rests on. If Sleeper changes what standard scoring
    means, the share drops and league points would be off by the same amounts.
    """
    by_position: dict[Position, list[int]] = {}
    worst = 0.0
    for row in rows:
        standard = row.stats.get("pts_std")
        position = position_of(row)
        if standard is None or position not in _CHECKED_POSITIONS:
            continue
        scored = math.fsum(
            pays * row.stats[key] for key, pays in STANDARD.items() if key in row.stats
        )
        gap = abs(standard - scored)
        worst = max(worst, gap)
        counts = by_position.setdefault(position, [0, 0])
        counts[0] += 1
        counts[1] += gap <= tolerance
    return StandardCheck(
        rows=sum(counts[0] for counts in by_position.values()),
        exact=sum(counts[1] for counts in by_position.values()),
        by_position={
            position: (counts[0], counts[1]) for position, counts in sorted(by_position.items())
        },
        worst=worst,
    )
