"""Who gave more or less than his usual pick in a season (issue #2183). Pure: the caller
brings the platform's list and each week's real stats; no league is read.

**Gave.** A player's points over the weeks counted, less what the best player no team needed
at his position scored (see :data:`STARTERS`), never below 0. Without that a quarterback
taken late would beat any running back taken there, only because quarterbacks score more.

**Against his pick.** Players are ranked by average pick, and a smooth line is drawn through
what every one of those picks gave: the same line the League page draws through a league's own
draft (:func:`ontheclock.transactions.draft.slot_curve`). ``over`` is what he gave less the
line at his pick."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from ontheclock.adapters.sleeper.projections import NOT_LISTED, SleeperStatRow
from ontheclock.board.shown_picks import Ours, ShownPicks
from ontheclock.transactions.draft import slot_curve

SCORING_FIELDS = {
    "ppr": ("pts_ppr", "adp_ppr"),
    "half": ("pts_half_ppr", "adp_half_ppr"),
    "std": ("pts_std", "adp_std"),
}
"""The points and the average pick of each scoring, as Sleeper names them."""

STARTERS: Mapping[str, float] = {"QB": 1, "RB": 2.5, "WR": 2.5, "TE": 1, "K": 1, "DEF": 1}
"""Players of a position one team starts, a flex spot shared by backs and receivers."""

ROUNDS = 15
UNDRAFTED_SHOWN = 30


@dataclass
class Tally:
    """One player's season so far, kept once for every scoring and league size."""

    name: str
    position: str
    team: str | None = None
    adp: dict[str, float] = field(default_factory=dict)
    """Scoring -> average pick."""
    points: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    """Scoring -> points over the weeks counted."""
    played: set[int] = field(default_factory=set)


@dataclass(frozen=True)
class Season:
    weeks: int
    players: Mapping[str, Tally]
    team_weeks: Mapping[str, frozenset[int]]
    """The weeks each NFL team played: a week it didn't is its bye."""


@dataclass(frozen=True)
class Value:
    player_id: str
    name: str
    position: str
    team: str | None
    pick: float | None
    """Average pick, when inside the first :data:`ROUNDS` rounds."""
    round: int | None
    picked_rank: int | None
    """His place at his position by average pick."""
    finished_rank: int
    """His place at his position by points."""
    points: float
    gave: float
    over: float
    missed: int


def _name(row: SleeperStatRow) -> str:
    player = row.player
    if player is None:
        return ""
    return " ".join(part for part in (player.first_name, player.last_name) if part)


def _tally(players: dict[str, Tally], row: SleeperStatRow) -> Tally | None:
    """The row's player, known from here on; None for a position that isn't counted."""
    found = players.get(row.player_id)
    if found is not None:
        return found
    position = None if row.player is None else row.player.position
    name = _name(row)
    if position is None or position not in STARTERS or not name:
        return None
    team = row.team or (None if row.player is None else row.player.team)
    players[row.player_id] = made = Tally(name, position, team)
    return made


def with_their_picks(season: Season, picks: ShownPicks, year: int) -> Season:
    """``season`` with Fantasy Football Calculator's average picks of that year in place of
    Sleeper's (#2918). Blocks on a read."""
    ours = [Ours(pid, t.name, t.position, t.team) for pid, t in season.players.items()]
    found = {
        scoring: picks.places(str(year), listed, ours)
        for scoring, (_, listed) in SCORING_FIELDS.items()
    }
    players = {
        pid: replace(t, adp={s: at[pid] for s, at in found.items() if pid in at})
        for pid, t in season.players.items()
    }
    return replace(season, players=players)


def tally_season(
    listed: Iterable[SleeperStatRow], weeks: Sequence[Sequence[SleeperStatRow]]
) -> Season:
    """``listed``: the season's list, for the average picks. ``weeks``: each counted week's
    stats, week 1 first."""
    players: dict[str, Tally] = {}
    for row in listed:
        for scoring, (_, adp) in SCORING_FIELDS.items():
            place = row.stats.get(adp)
            if place is None or not 0 < place < NOT_LISTED:
                continue
            tally = _tally(players, row)
            if tally is not None:
                tally.adp[scoring] = place
    team_weeks: dict[str, set[int]] = defaultdict(set)
    for week, rows in enumerate(weeks, start=1):
        for row in rows:
            tally = _tally(players, row)
            if tally is None:
                continue
            if row.team:
                tally.team = row.team
            for scoring, (points, _) in SCORING_FIELDS.items():
                tally.points[scoring] += row.stats.get(points, 0.0)
            if row.stats.get("gp", 0.0) >= 1:
                tally.played.add(week)
                if row.team:
                    team_weeks[row.team].add(week)
    return Season(len(weeks), players, {t: frozenset(w) for t, w in team_weeks.items()})


def _ranks(season: Season, ids: Iterable[str]) -> dict[str, int]:
    """Each id's place at its position, in the order given."""
    seen: dict[str, int] = defaultdict(int)
    out = {}
    for player_id in ids:
        position = season.players[player_id].position
        seen[position] += 1
        out[player_id] = seen[position]
    return out


def _replacement(season: Season, scoring: str, teams: int) -> dict[str, float]:
    """The points of the best player at each position that no team needed to start."""
    by_position: dict[str, list[float]] = defaultdict(list)
    for tally in season.players.values():
        by_position[tally.position].append(tally.points.get(scoring, 0.0))
    out = {}
    for position, starters in STARTERS.items():
        scores = sorted(by_position[position], reverse=True)
        first_left = round(starters * teams)
        out[position] = scores[first_left] if first_left < len(scores) else 0.0
    return out


def season_values(season: Season, scoring: str, teams: int) -> list[Value]:
    """Everybody picked in the first :data:`ROUNDS` rounds, earliest first, then the best
    :data:`UNDRAFTED_SHOWN` who weren't. Empty before a week has been played."""
    if season.weeks == 0:
        return []
    players = season.players
    last_pick = teams * ROUNDS
    drafted = sorted(
        (pid for pid, t in players.items() if t.adp.get(scoring, NOT_LISTED) <= last_pick),
        key=lambda pid: (players[pid].adp[scoring], pid),
    )
    points = {pid: t.points.get(scoring, 0.0) for pid, t in players.items()}
    floor = _replacement(season, scoring, teams)
    gave = {pid: max(0.0, points[pid] - floor[t.position]) for pid, t in players.items()}
    curve = dict(
        slot_curve(
            [(slot, gave[pid]) for slot, pid in enumerate(drafted, start=1)],
            teams,
            len(drafted),
        )
    )
    taken = set(drafted)
    others = sorted(
        (pid for pid in players if pid not in taken and gave[pid] > 0),
        key=lambda pid: (-gave[pid], -points[pid], pid),
    )[:UNDRAFTED_SHOWN]
    picked_rank = _ranks(season, drafted)
    finished = _ranks(season, sorted(players, key=lambda pid: (-points[pid], pid)))
    slots = {pid: slot for slot, pid in enumerate(drafted, start=1)}
    out = []
    for pid in [*drafted, *others]:
        tally, slot = players[pid], slots.get(pid)
        expected = curve.get(slot if slot is not None else len(drafted), 0.0)
        theirs = season.team_weeks.get(tally.team or "")
        games = len(theirs) if theirs is not None else season.weeks
        out.append(
            Value(
                pid,
                tally.name,
                tally.position,
                tally.team,
                tally.adp[scoring] if slot is not None else None,
                None if slot is None else (slot - 1) // teams + 1,
                picked_rank.get(pid),
                finished[pid],
                round(points[pid], 1),
                round(gave[pid], 1),
                round(gave[pid] - expected, 1),
                max(0, games - len(tally.played)),
            )
        )
    return out
