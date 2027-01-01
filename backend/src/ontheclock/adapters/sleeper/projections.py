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

In a projections payload ``pts_std`` is exactly ``STANDARD`` applied to the row, so
this is the same as scoring the stats outright. Starting from Sleeper's number keeps
it right for rows whose total is more than their stats show, which is the case for
defenses in the results payload (the stats endpoint has the same shape).

``pts_std`` also pays a player for some of his stats as a defender (:data:`DEFENDER_PAY`:
interceptions, fumble recoveries, forced fumbles), so a two-way player's projected total
is more than his offense. That pay is taken off the projections of quarterbacks, backs,
receivers, tight ends and kickers before the sum above.

**What the projections leave out** (seen in the payload, December 2026):

* Kickers are projected for field goals of 40 yards and more only. Their totals run
  30 to 45 points under a real season's.
* Defenses are projected for sacks, interceptions, fumble recoveries and blocked
  kicks. Points allowed and touchdowns are not in their totals at all.

Both shortfalls are about the same for every kicker and every defense, so value over
replacement within the position is little affected; raw kicker or defense points must
not be compared with other positions' or with real seasons.

**What the projections get wrong** (every season's payload, 2020 to 2026, against the
same seasons' results): first downs are projected as yards / 10, more than twice the
real number, and receptions are split by length in fixed shares (a tenth of everyone's
catches go 40 yards or more; really it is 1 to 3 in 100). Neither is in ``pts_std``, but
leagues that pay for them would rank players by the error, so both are replaced by real
rates (:func:`scorable_stats`). The same function drops a placeholder for defenses and
fills in the stats that are only a sum or difference of projected ones.

Weekly defense rows project punt return yards (``def_pr_yd``) at 38 to 61 a game
(111 to 115 in December 2026) against 13 to 17 real ones, 2020 to 2025: the number is punt
and kick returns added together (``pr_yd`` + ``def_kr_yd``, every projected row). A league that
pays for them read a defense at up to three times its worth. The row's own ``pr_yd``
(11 to 15 a game) averages what happened: within 10% of the real mean in five of the six
seasons, 33% under in 2023 (it is a forecast, not the result). It is paid
instead, or :data:`DEFENSE_PUNT_RETURN_YARDS` where the row has none. Kick return yards
(``def_kr_yd``) are left as they are: they track the season before (24 to 46 projected
against 25 to 99 real, 2023 to 2025: the kickoff rules changed twice), and 96 to 100
projected against 100 to 108 real in 2026.

What this cannot do is named in the result instead of guessed: a league rule for a
stat no projection has (a bonus for a 100-yard game, points per sack taken, points
allowed) moves nobody's points. Rules for individual defensive players (``idp_*``)
are never applied: those formats are not supported, and a table that lists them must
not pay a receiver for the tackles he is projected to make. Only a result that is shown
as one counts them (:func:`result_points`).
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime
from types import MappingProxyType
from typing import Annotated, Any

from pydantic import BeforeValidator, Field, TypeAdapter

from ontheclock.adapters.epoch import from_epoch_ms
from ontheclock.adapters.sleeper.schemas import LooseInt, OptionalSleeperId, SleeperId, SleeperModel
from ontheclock.domain.enums import Position
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.domain.nfl import normalize_position, team_code
from ontheclock.prediction.adp import ListedPlayer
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
        # Team defense. Sacks, interceptions, fumble recoveries and blocked kicks are
        # checked against projected totals. The rest is Sleeper's default league
        # settings: no projection has those stats, and real season totals for
        # defenses do not add up from their stat lines, so they could not be checked.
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

DEFENDER_PAY: Mapping[str, float] = MappingProxyType(
    {"idp_int": 2.0, "idp_fum_rec": 2.0, "idp_ff": 1.0}
)
"""What ``pts_std`` pays per unit of an individual defender's stats. Not part of
:data:`STANDARD`: no lineup slot here scores them."""

_UNPAID_ALLOWED = "pts_allow_14_20"
"""What :data:`STANDARD` pays for and the ``pts_std`` of a real game does not."""

_CHECKED_POSITIONS = frozenset({Position.QB, Position.RB, Position.WR, Position.TE, Position.K})
LONG_KICK = "fgm_50p"
_LONG_KICK_SPLIT = ("fgm_50_59", "fgm_60p")
"""Sleeper counts field goals of 50 yards and more under one key and, in results,
also split in two. A league can pay on either."""


def _is_amount(key: str) -> bool:
    """Whether a key of ``stats`` is an amount of something a league could pay for,
    and not a total (``pts_ppr``), a draft position (``adp_ppr``) or a rank. Points a
    defense allowed (``pts_allow_7_13``) are amounts. An individual defender's stats
    (``idp_tkl``) are not: see the module docstring."""
    if key.startswith("pts_"):
        return key.startswith("pts_allow")
    return not key.startswith(("adp_", "pos_adp_", "pos_rank_", "rank_", "idp_"))


_MAIN = frozenset(Position(code) for code in SEASON_POSITIONS)


# -------------------------------------------------------------------------- payload


def _amounts(value: Any) -> Any:
    """Keep the numbers of a stats table; drop nulls, text and anything not finite."""
    if not isinstance(value, dict):
        return {}
    amounts: dict[str, float] = {}
    for key, number in value.items():
        if not isinstance(key, str) or isinstance(number, bool):
            continue
        if not isinstance(number, (int, float)):
            continue
        try:
            amount = float(number)
        except OverflowError:  # a whole number too large to be a float
            continue
        if math.isfinite(amount):
            amounts[key] = amount
    return amounts


def _texts(value: Any) -> Any:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(item for item in value if isinstance(item, str))


def _text_or_none(value: Any) -> Any:
    return value if isinstance(value, str) else None


LooseText = Annotated[str | None, BeforeValidator(_text_or_none)]


class SleeperStatMetadata(SleeperModel):
    rookie_year: LooseText = None


def _mapping_or_none(value: Any) -> Any:
    return value if isinstance(value, dict) else None


class SleeperStatPlayer(SleeperModel):
    first_name: LooseText = None
    last_name: LooseText = None
    position: LooseText = None
    fantasy_positions: Annotated[tuple[str, ...], BeforeValidator(_texts)] = ()
    team: LooseText = None
    injury_status: LooseText = None
    """In weekly projections: the status when Sleeper answered (``Questionable``,
    ``Out``, ``IR`` ...); nothing for a healthy player."""
    injury_body_part: LooseText = None
    """What he hurt (``Knee - ACL``, ``Hamstring``, ``Undisclosed``), in weekly
    projections."""
    news_updated: LooseInt = None
    """When news about him last changed (epoch milliseconds), in weekly projections."""
    years_exp: LooseInt = None
    """Seasons in the league before the one being played when the row was read."""
    metadata: Annotated[SleeperStatMetadata | None, BeforeValidator(_mapping_or_none)] = None


class SleeperStatRow(SleeperModel):
    """One player's row of a projections (or stats) payload."""

    player_id: SleeperId = Field(min_length=1, max_length=40)
    stats: Annotated[dict[str, float], BeforeValidator(_amounts)] = Field(default_factory=dict)
    player: SleeperStatPlayer | None = None
    team: LooseText = None
    """The row's own team: in weekly stats the one he had that week, while
    ``player.team`` is his team when the payload was read."""
    company: LooseText = None
    """Who supplied the numbers to Sleeper."""
    category: LooseText = None
    """``proj`` for projections, ``stat`` for results."""
    season: OptionalSleeperId = None
    week: LooseInt = None
    """``None`` for a whole season."""
    updated_at: LooseInt = None
    """Epoch milliseconds."""


def rookie_season(row: SleeperStatRow) -> int | None:
    """The player's rookie season: the list's ``rookie_year``, else the row's season
    less his years in the league. ``None`` when neither is given.

    ``years_exp`` counts to the season being played when the row was read, so the
    fallback is exact for the season's own projections (what live advice reads) and
    can be a year or more off for an old payload read later."""
    player = row.player
    if player is None:
        return None
    year = player.metadata.rookie_year if player.metadata is not None else None
    # Sleeper gives "0" for some first-year players: not a season, so not given.
    if year is not None and year.strip().isdecimal() and int(year) > 0:
        return int(year)
    if player.years_exp is not None and player.years_exp >= 0 and row.season is not None:
        try:
            return int(row.season) - player.years_exp
        except ValueError:
            return None
    return None


STAT_ROWS: TypeAdapter[list[SleeperStatRow]] = TypeAdapter(list[SleeperStatRow])


def share_field_sets(rows: list[SleeperStatRow]) -> list[SleeperStatRow]:
    """Make rows that were given the same fields share one record of which fields those
    were. Every parsed model keeps its own ``set`` of them (about 89,000 sets, 43 MB,
    for a season's rows), and rows are read-only here, so one set per distinct
    combination does the same job. Nothing reads ``model_fields_set`` or
    ``exclude_unset``; do not share a set for a model that is assigned to later. Returns
    ``rows`` itself."""
    shared: dict[frozenset[str], set[str]] = {}

    def one(model: SleeperModel) -> None:
        key = frozenset(model.__pydantic_fields_set__)
        # frozen models refuse attribute assignment, so write the slot directly
        object.__setattr__(model, "__pydantic_fields_set__", shared.setdefault(key, set(key)))

    for row in rows:
        one(row)
        if row.player is not None:
            one(row.player)
            if row.player.metadata is not None:
                one(row.player.metadata)
    return rows


# ----------------------------------------------------------- the draft room's list

NOT_LISTED = 999.0
"""What the payload gives as the draft position of a player nobody drafts."""

LIST_FIELDS: dict[str, str] = {
    "ppr": "adp_ppr",
    "half": "adp_half_ppr",
    "std": "adp_std",
    "ppr-sf": "adp_2qb",
    "half-sf": "adp_2qb",
    "std-sf": "adp_2qb",
}
"""The payload's draft-position field per scoring format (the buckets of
:func:`ontheclock.prediction.corpus.scoring_bucket`). Every row carries the platform's
current draft positions, whichever season the payload is for. They are the order a
Sleeper draft room lists the players in for that format, and so the order its autopick
drafts in: in two real mock drafts (December 2026) 85% of the computer's picks other
than kickers and defenses were among the first five still on the list."""


def listed_places(rows: Iterable[SleeperStatRow], field: str) -> dict[str, float]:
    """Each player's place on the platform's list ``field`` (lower is earlier), by
    player id, for the players the list places at all."""
    places: dict[str, float] = {}
    for row in rows:
        value = row.stats.get(field)
        if value is not None and 0 < value < NOT_LISTED:
            places[row.player_id] = value
    return places


def listed_players(rows: Iterable[SleeperStatRow], field: str) -> list[ListedPlayer]:
    """The players the platform's list ``field`` places, with their place, name,
    position and NFL team (the same players as :func:`listed_places`)."""
    players: list[ListedPlayer] = []
    seen: set[str] = set()
    for row in rows:
        value = row.stats.get(field)
        if value is None or not 0 < value < NOT_LISTED or row.player_id in seen:
            continue
        seen.add(row.player_id)
        team = row.player.team if row.player is not None else None
        players.append(
            ListedPlayer(
                player_id=row.player_id,
                place=value,
                name=player_name(row),
                position=position_of(row),
                nfl_team=team_code(team),
            )
        )
    return players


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


def _long_kick_rate(table: Mapping[str, float]) -> float | None:
    """What a field goal of 50 yards or more pays in a league that only lists the
    split keys (``fgm_50_59``, ``fgm_60p``) and not ``fgm_50p``: the 50-to-59 rate.
    ``None`` for a league that lists ``fgm_50p`` or neither."""
    if LONG_KICK in table:
        return None
    return table.get(_LONG_KICK_SPLIT[0])


FIRST_DOWNS_PER_PASS_YARD = 0.0421
"""This and the rates below: all of 2020 to 2024's results, by position."""
FIRST_DOWNS_PER_CARRY: Mapping[Position, float] = MappingProxyType(
    {Position.QB: 0.30, Position.RB: 0.194}
)
"""Passers and backs; carries tell more than yards for them."""
FIRST_DOWNS_PER_RUSH_YARD = 0.047
"""Everyone else (receivers and tight ends rarely carry)."""
FIRST_DOWNS_PER_REC_YARD: Mapping[Position, float] = MappingProxyType(
    {Position.RB: 0.0402, Position.WR: 0.0418, Position.TE: 0.0441}
)

DEFENSE_PUNT_RETURN_YARDS = 15.2
"""A defense's punt return yards in a game when its projection row has no ``pr_yd``:
the mean of real results, every defense and week of 2020 to 2024 (13.4, 14.2, 15.5,
17.2, 15.8 a game by season)."""

RECEPTION_BANDS = ("rec_0_4", "rec_5_9", "rec_10_19", "rec_20_29", "rec_30_39", "rec_40p")
RECEPTION_SHARES: Mapping[Position, tuple[float, ...]] = MappingProxyType(
    {
        Position.RB: (0.300, 0.361, 0.210, 0.039, 0.012, 0.007),
        Position.WR: (0.146, 0.334, 0.330, 0.104, 0.037, 0.033),
        Position.TE: (0.181, 0.378, 0.306, 0.088, 0.021, 0.010),
    }
)
"""Share of a player's catches in each of :data:`RECEPTION_BANDS`."""

_FIRST_DOWN_BONUS: Mapping[Position, str] = MappingProxyType(
    {
        Position.QB: "bonus_fd_qb",
        Position.RB: "bonus_fd_rb",
        Position.WR: "bonus_fd_wr",
        Position.TE: "bonus_fd_te",
    }
)


def scorable_stats(row: SleeperStatRow) -> Mapping[str, float]:
    """The row's stats as a league should be paid for them. Results are returned as
    they are; projections are corrected (see the module docstring)."""
    if row.category != "proj":
        return row.stats
    stats = dict(row.stats)
    # A 1 on every defense, whatever its yards: not a forecast of anything.
    stats.pop("yds_allow_0_100", None)
    if row.week is None:
        stats.pop("pts_allow_0", None)  # the same placeholder, in season payloads
    position = position_of(row)
    if position is Position.DEF and row.week is not None:
        # ``def_pr_yd`` is punt plus kick returns added together (``pr_yd`` +
        # ``def_kr_yd``, every projected row 2020 to 2025): four times a defense's real
        # punt return yards. ``pr_yd`` is the punt part, and is a player's key, not a
        # defense's, so it is taken off the row: a league paying both keys would pay twice.
        punt = stats.pop("pr_yd", DEFENSE_PUNT_RETURN_YARDS)
        if "def_pr_yd" in stats:
            stats["def_pr_yd"] = punt
    if "pass_fd" in stats:
        stats["pass_fd"] = FIRST_DOWNS_PER_PASS_YARD * stats.get("pass_yd", 0.0)
    if "rush_fd" in stats:
        per_carry = FIRST_DOWNS_PER_CARRY.get(position) if position is not None else None
        if per_carry is not None and "rush_att" in stats:
            stats["rush_fd"] = per_carry * stats["rush_att"]
        else:
            stats["rush_fd"] = FIRST_DOWNS_PER_RUSH_YARD * stats.get("rush_yd", 0.0)
    receiver = position if position is not None and position in RECEPTION_SHARES else Position.WR
    if "rec_fd" in stats:
        stats["rec_fd"] = FIRST_DOWNS_PER_REC_YARD[receiver] * stats.get("rec_yd", 0.0)
    for band, share in zip(RECEPTION_BANDS, RECEPTION_SHARES[receiver], strict=True):
        if band in stats:
            stats[band] = share * stats.get("rec", 0.0)
    if "pass_att" in stats and "pass_cmp" in stats:
        stats["pass_inc"] = stats["pass_att"] - stats["pass_cmp"]
    bonus = _FIRST_DOWN_BONUS.get(position) if position is not None else None
    if bonus is not None:
        # Sleeper's "first down, by position": a passer's throws and runs, else runs
        # and catches.
        parts = ("pass_fd", "rush_fd") if position is Position.QB else ("rush_fd", "rec_fd")
        if any(part in stats for part in parts):
            stats[bonus] = math.fsum(stats.get(part, 0.0) for part in parts)
    return stats


def standard_points(row: SleeperStatRow) -> float | None:
    """The row's ``pts_std``, less what it pays a projected offensive player or kicker
    for stats as a defender. Results, defenses and rows with no lineup position keep
    Sleeper's number."""
    standard = row.stats.get("pts_std")
    if standard is None or row.category != "proj" or position_of(row) not in _CHECKED_POSITIONS:
        return standard
    return standard - math.fsum(
        pays * row.stats.get(key, 0.0) for key, pays in DEFENDER_PAY.items()
    )


def league_points(row: SleeperStatRow, table: Mapping[str, float]) -> float | None:
    """The row's season points in the league's scoring; ``None`` for a player Sleeper
    has no projection for (no ``pts_std``)."""
    standard = standard_points(row)
    if standard is None:
        return None
    return _points(standard, scorable_stats(row), _differences(table), _long_kick_rate(table))


def result_points(row: SleeperStatRow, table: Mapping[str, float]) -> float | None:
    """What a player's week really counted for in the league: :func:`league_points` plus
    :func:`unpaid_points`. For showing results only; no advice reads it."""
    points = league_points(row, table)
    return None if points is None else points + unpaid_points(row, table)


def unpaid_points(row: SleeperStatRow, table: Mapping[str, float]) -> float:
    """What the league paid for a result that :func:`league_points` leaves out (or, below
    nothing, what it has too much); 0 for a projection.

    Sleeper adds up a league's own score from the stats, and so does :func:`_paid`.
    :func:`league_points` starts from ``pts_std``, which differs for a real game:

    * It pays a defense 0 for :data:`_UNPAID_ALLOWED`, where :data:`STANDARD` pays 1.
    * It has none of an individual defender's stats (``idp_*``), which a league that lists
      them pays to everyone who has them, a running back's tackle too.
    * It isn't always worked out again when a stat is corrected after the game: three
      games of 2025, one of them a receiver's recovered fumble for a touchdown."""
    if row.category == "proj":
        return 0.0
    points = league_points(row, table)
    return _paid(row.stats, table, _long_kick_rate(table)) - (0.0 if points is None else points)


def _paid(stats: Mapping[str, float], table: Mapping[str, float], long_kick: float | None) -> float:
    """A result's points: each stat times what the league pays for it."""
    points = math.fsum(
        table[key] * amount
        for key, amount in stats.items()
        if key in table and (_is_amount(key) or key.startswith("idp_"))
    )
    if long_kick is not None and not any(key in stats for key in _LONG_KICK_SPLIT):
        points += long_kick * stats.get(LONG_KICK, 0.0)
    return points


def played_scorer(table: Mapping[str, float]) -> Callable[[Mapping[str, float]], float]:
    """:func:`result_points` for stats held without their row (a finished season kept
    packed): the same number."""
    long_kick = _long_kick_rate(table)
    return lambda stats: _paid(stats, table, long_kick)


def _points(
    standard: float,
    stats: Mapping[str, float],
    differences: Mapping[str, float],
    long_kick: float | None,
) -> float:
    points = standard + math.fsum(
        difference * stats[key] for key, difference in differences.items() if key in stats
    )
    if (
        long_kick is not None
        and LONG_KICK in stats
        and not any(key in stats for key in _LONG_KICK_SPLIT)
    ):
        # Projections count long field goals under the one key only. (A row that has
        # the split counts was paid for them above.)
        points += long_kick * stats[LONG_KICK]
    return points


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


def _injury_of(row: SleeperStatRow) -> str | None:
    status = row.player.injury_status if row.player is not None else None
    status = status.strip()[:40] if status else None
    return status or None


def player_name(row: SleeperStatRow) -> str:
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
    long_kick = _long_kick_rate(table)
    seen_stats: set[str] = set()
    baselines: dict[str, Baseline] = {}
    left_out: Counter[str] = Counter()
    without = 0
    for row in rows:
        stats = scorable_stats(row)
        seen_stats.update(stats)
        standard = standard_points(row)
        if standard is None:
            without += 1
            continue
        key = f"sleeper:{row.player_id}"
        if key in baselines:
            left_out["listed twice"] += 1
            continue
        points = _points(standard, stats, differences, long_kick)
        if not abs(points) <= MAX_POINTS:
            left_out["points out of range"] += 1
            continue
        baselines[key] = Baseline(
            player_id=key,
            name=player_name(row),
            position=position_of(row),
            points=points,
            nfl_team=team_code(row.player.team) if row.player is not None else None,
            injury=_injury_of(row),
        )
    updated = [row.updated_at for row in rows if row.updated_at]
    return ProjectionBoard(
        season=_most_common(row.season for row in rows),
        source=_most_common(row.company for row in rows),
        as_of=from_epoch_ms(max(updated)) if updated else None,
        baselines=tuple(sorted(baselines.values(), key=lambda one: (-one.points, one.player_id))),
        rows=len(rows),
        without_projection=without,
        left_out=dict(left_out),
        rules_not_applied={
            key: table[key]
            for key in sorted(differences)
            if key not in seen_stats
            and key in table
            and not _paid_as_long_kick(key, table, long_kick, seen_stats)
        },
        standard_stats_unpaid=tuple(sorted(key for key in STANDARD if key not in table)),
    )


def _paid_as_long_kick(
    key: str, table: Mapping[str, float], long_kick: float | None, seen_stats: set[str]
) -> bool:
    """Whether a split long-kick rule was applied after all, through ``fgm_50p``: the
    50-to-59 rule always, the 60-and-over rule only if it pays the same."""
    if long_kick is None or LONG_KICK not in seen_stats or key not in _LONG_KICK_SPLIT:
        return False
    return table[key] == long_kick


def _most_common(values: Iterable[str | None]) -> str | None:
    counts = Counter(value for value in values if value)
    return counts.most_common(1)[0][0] if counts else None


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
    same shape). Defenses are counted for projections only: a real season's defense
    total does not add up from its row.

    This is the evidence the table rests on. If Sleeper changes what standard scoring
    means, the share drops and league points would be off by the same amounts.
    """
    by_position: dict[Position, list[int]] = {}
    worst = 0.0
    for row in rows:
        standard = row.stats.get("pts_std")
        position = position_of(row)
        if standard is None or position is None:
            continue
        if position not in _CHECKED_POSITIONS and not (
            position is Position.DEF and row.category == "proj"
        ):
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
