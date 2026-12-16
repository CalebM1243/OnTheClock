"""How well the roster-based odds of :mod:`ontheclock.playoffodds.moves` predict real
seasons, and whether the deltas of real roster moves point the right way.

Time-safe: the state after week ``w`` reads only the points and pairings of weeks
``1..w``, the rosters as they stood in week ``w``, the preseason projections and the
games played before week ``w + 1`` (:class:`~ontheclock.waivers.knowledge.Knowledge`,
``results`` news), and the NFL schedule (published before the season). The outcome is
who finished in the playoff places on the full regular-season record by the league's
own seeding rules, and who won the bracket on the real playoff points (the same
definition as :mod:`ontheclock.playoffodds.calibrate`).

Move check: for each team at week ``w``, its real roster changes before week ``w + 1``
(waiver pickups, free agents, trades) as one move. Teams the odds say gained should
then beat their week-``w`` odds more often than teams the odds say lost.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

import numpy as np

from ontheclock.backtest.season import champion, seeds
from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.playoffodds.calibrate import made_playoffs
from ontheclock.playoffodds.convert import NotASeasonError, games_of
from ontheclock.playoffodds.moves import (
    SIMULATIONS,
    TALENT_SCALE,
    LeagueState,
    Move,
    OddsPlayer,
    OddsRun,
    RosterChange,
    odds_delta,
    simulate_from_week,
)
from ontheclock.playoffodds.weekly import SeasonGames, odds_after
from ontheclock.sealed import in_tune_part, is_sealed
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.replay import ReplayError, lineup_seats
from ontheclock.waivers.stats import SeasonStats

__all__ = [
    "CHECK_WEEKS",
    "WIRE_RANK",
    "MovesCalibration",
    "calibrate_moves",
    "state_at",
    "title_winner",
]

CHECK_WEEKS = (4, 8, 12)
"""Played regular weeks the odds are checked after."""

WIRE_RANK = 3
"""A waiver pickup scores like the third-best free player at his position (the best
ones are claimed first by someone)."""

LIKELY_TO_PLAY = 0.5
"""A free player counts for the wire only if he is this likely to play next week."""

_WIRE_POSITIONS = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF)


def title_winner(games: SeasonGames) -> int:
    """Who won the bracket on the real playoff points, seeded by the full record."""
    fmt = games.fmt
    opponent = np.where(games.opponent == -2, -1, games.opponent)
    seeded = seeds(
        games.points,
        opponent,
        fmt.regular_weeks,
        median_game=fmt.median_game,
        divisions=fmt.divisions,
    )
    return champion(games.points, seeded, fmt)


@dataclass(frozen=True)
class _Season:
    season: LeagueSeason
    games: SeasonGames
    done: int
    ids: list[int]
    start: int


def _season(season: LeagueSeason) -> _Season:
    games, done, ids = games_of(season)
    start = int(season.settings.get("start_week") or 1)
    return _Season(season, games, done, ids, start)


def _rosters(season: LeagueSeason, week: int, ids: Sequence[int]) -> list[tuple[str, ...]]:
    """Each team's players in NFL week ``week`` (``()`` when not listed)."""
    found = next((w for w in season.weeks if w.week == week), None)
    by_team = {t.roster_id: t.players for t in found.teams} if found is not None else {}
    return [tuple(p for p in by_team.get(rid, ()) if p != "0") for rid in ids]


def _player(knowledge: Knowledge, player_id: str, now: int, weeks: int) -> OddsPlayer:
    return OddsPlayer(
        player_id=player_id,
        position=knowledge.stats.positions.get(player_id),
        per_game=knowledge.per_game(player_id, now),
        plays=tuple(knowledge.chance(player_id, now + k, now) for k in range(weeks)),
    )


def _wire(knowledge: Knowledge, taken: set[str], now: int) -> dict[Position, float]:
    best: dict[Position, list[float]] = {p: [] for p in _WIRE_POSITIONS}
    for player_id, position in knowledge.stats.positions.items():
        if position not in best or player_id in taken:
            continue
        if knowledge.chance(player_id, now, now) < LIKELY_TO_PLAY:
            continue
        best[position].append(knowledge.per_game(player_id, now))
    wire: dict[Position, float] = {}
    for position, rates in best.items():
        rates.sort(reverse=True)
        wire[position] = rates[WIRE_RANK - 1] if len(rates) >= WIRE_RANK else 0.0
    return wire


def state_at(
    season: LeagueSeason,
    knowledge: Knowledge,
    played: int,
    *,
    rosters: Sequence[tuple[str, ...]] | None = None,
) -> LeagueState:
    """The league after ``played`` weeks, from what was known then. ``rosters``: the
    teams' players to use (default: as they stood in the last played week)."""
    found = _season(season)
    if not 1 <= played <= found.done or played >= found.games.fmt.weeks:
        raise NotASeasonError(f"week {played} has not been played or ends the season")
    fmt = found.games.fmt
    now = found.start + played
    last = found.start + played - 1
    held = list(rosters) if rosters is not None else _rosters(season, last, found.ids)
    if len(held) != len(found.ids):
        raise ValueError("rosters need one entry per team")
    remaining = fmt.weeks - played
    teams = tuple(tuple(_player(knowledge, p, now, remaining) for p in team) for team in held)
    taken = {p for team in held for p in team}
    try:
        slots = lineup_seats(season.roster_positions)
    except ReplayError as exc:
        raise NotASeasonError(str(exc)) from None
    return LeagueState(
        fmt=fmt,
        played=played,
        points=found.games.points[:, :played].copy(),
        opponent=found.games.opponent.copy(),
        rosters=teams,
        slots=slots,
        wire=_wire(knowledge, taken, now),
    )


def _slope(predicted: Sequence[float], outcome: Sequence[float]) -> float:
    """Least-squares slope of outcome on prediction (1: calibrated spread)."""
    x = np.asarray(predicted)
    y = np.asarray(outcome)
    if len(x) < 2 or float(x.var()) == 0.0:
        return float("nan")
    return float(np.cov(x, y, bias=True)[0, 1] / x.var())


@dataclass
class _Scores:
    predicted: list[float] = field(default_factory=list)
    outcome: list[float] = field(default_factory=list)

    def add(self, predicted: float, outcome: bool) -> None:
        self.predicted.append(predicted)
        self.outcome.append(1.0 if outcome else 0.0)

    @property
    def brier(self) -> float:
        p, o = np.asarray(self.predicted), np.asarray(self.outcome)
        return float(((p - o) ** 2).mean()) if len(p) else float("nan")

    @property
    def slope(self) -> float:
        return _slope(self.predicted, self.outcome)


@dataclass
class MovesCalibration:
    seasons: int = 0
    skipped: dict[str, int] = field(default_factory=dict)
    roster: dict[tuple[str, int], _Scores] = field(default_factory=dict)
    """(``playoffs`` or ``title``, week) -> the roster-based odds' scores."""
    points: dict[tuple[str, int], _Scores] = field(default_factory=dict)
    """The same for the points-only odds of :mod:`ontheclock.playoffodds.weekly`."""
    naive: dict[tuple[str, int], _Scores] = field(default_factory=dict)
    """The same for the field's share (playoff teams / teams; 1 / teams)."""
    gained: list[float] = field(default_factory=list)
    """Outcome less week-``w`` playoff odds, for teams whose real moves the odds say
    raised their playoff odds by at least 1 point."""
    lost: list[float] = field(default_factory=list)
    """... and lowered them by at least 1 point."""
    deltas: list[tuple[float, float]] = field(default_factory=list)
    """(predicted change in playoff odds, outcome less week-``w`` odds) per team-week
    with a real move."""
    title_deltas: list[tuple[float, float]] = field(default_factory=list)
    """The same as :attr:`deltas` for title odds (won the title or not)."""
    paired: list[tuple[float, float]] = field(default_factory=list)
    """(squared error of the odds before the move, after it) per team-week with a real
    move: the odds after should be the better guess if the deltas carry information."""

    def _add(
        self, table: dict[tuple[str, int], _Scores], kind: str, week: int, p: float, won: bool
    ) -> None:
        table.setdefault((kind, week), _Scores()).add(p, won)

    def report(self) -> str:
        lines = [f"{self.seasons} seasons; skipped {dict(sorted(self.skipped.items()))}"]
        lines.append(
            "odds     week  team-weeks  Brier roster  Brier points  Brier naive  slope roster"
        )
        for kind, week in sorted(self.roster):
            r, p, n = (t[(kind, week)] for t in (self.roster, self.points, self.naive))
            lines.append(
                f"{kind:<8} {week:>4}  {len(r.predicted):>10}  {r.brier:12.4f}  {p.brier:12.4f}"
                f"  {n.brier:11.4f}  {r.slope:12.2f}"
            )
        for kind in ("playoffs", "title"):
            r_all, p_all, n_all = _Scores(), _Scores(), _Scores()
            for (k, _), s in self.roster.items():
                if k == kind:
                    r_all.predicted += s.predicted
                    r_all.outcome += s.outcome
            for (k, _), s in self.points.items():
                if k == kind:
                    p_all.predicted += s.predicted
                    p_all.outcome += s.outcome
            for (k, _), s in self.naive.items():
                if k == kind:
                    n_all.predicted += s.predicted
                    n_all.outcome += s.outcome
            if r_all.predicted:
                lines.append(
                    f"{kind:<8}  all  {len(r_all.predicted):>10}  {r_all.brier:12.4f}"
                    f"  {p_all.brier:12.4f}  {n_all.brier:11.4f}  {r_all.slope:12.2f}"
                )
        lines.append(
            f"moves: {len(self.deltas)} team-weeks with a real move; "
            f"said to gain >=1 pt: {len(self.gained)} (outcome - odds "
            f"{_mean(self.gained):+.3f}), said to lose >=1 pt: {len(self.lost)} "
            f"({_mean(self.lost):+.3f}); slope of (outcome - odds) on predicted change "
            f"{_slope([d for d, _ in self.deltas], [r for _, r in self.deltas]):.2f}"
        )
        if self.title_deltas:
            title = _slope([d for d, _ in self.title_deltas], [r for _, r in self.title_deltas])
            lines.append(
                f"moves: slope of (won the title - odds) on the predicted title change {title:.2f}"
            )
        if self.paired:
            diff = np.array([after - before for before, after in self.paired])
            half = 1.96 * float(diff.std(ddof=1)) / np.sqrt(len(diff)) if len(diff) > 1 else 0.0
            before = _mean([b for b, _ in self.paired])
            after = _mean([a for _, a in self.paired])
            lines.append(
                f"moves: Brier of the odds before the move {before:.4f},"
                f" after {after:.4f} (after - before"
                f" {float(diff.mean()):+.5f}, 95% CI {float(diff.mean()) - half:+.5f} to"
                f" {float(diff.mean()) + half:+.5f}; below 0 = the deltas help)"
            )
        return "\n".join(lines)


def _mean(values: Sequence[float]) -> float:
    return float(np.mean(values)) if values else float("nan")


def calibrate_moves(
    seasons: Iterable[LeagueSeason],
    stats_for: Callable[[LeagueSeason], SeasonStats],
    *,
    part: str | None = None,
    weeks: Sequence[int] = CHECK_WEEKS,
    sims: int = SIMULATIONS,
    talent: float = TALENT_SCALE,
    moves: bool = True,
) -> MovesCalibration:
    """Score the odds after each of ``weeks`` on every complete season (``part``: only
    the tune or test half of the leagues; the sealed ones never)."""
    if part not in (None, "tune", "test"):
        raise ValueError("part must be tune or test")
    result = MovesCalibration()

    def skip(reason: str) -> None:
        result.skipped[reason] = result.skipped.get(reason, 0) + 1

    for season in seasons:
        key = _Key(season.league_hash)
        if is_sealed(key):
            skip("sealed")
            continue
        if part is not None and in_tune_part(key) != (part == "tune"):
            skip("other part")
            continue
        if season.best_ball:
            skip("best ball")
            continue
        try:
            found = _season(season)
            stats = stats_for(season)
        except (NotASeasonError, ValueError):
            skip("not a season")
            continue
        fmt = found.games.fmt
        if found.done < fmt.weeks:
            skip("not complete")
            continue
        made = made_playoffs(found.games)
        winner = title_winner(found.games)
        knowledge = Knowledge(stats)
        result.seasons += 1
        teams = found.games.teams
        for week in weeks:
            if week >= fmt.regular_weeks:
                continue
            try:
                state = state_at(season, knowledge, week)
            except (NotASeasonError, ValueError):
                skip("no state")
                continue
            run = simulate_from_week(state, sims=sims, talent=talent)
            simple = odds_after(found.games, week)
            for t in range(teams):
                result._add(result.roster, "playoffs", week, float(run.playoffs[t]), made[t])
                result._add(result.roster, "title", week, float(run.titles[t]), winner == t)
                result._add(result.points, "playoffs", week, simple[t].playoffs, made[t])
                result._add(result.points, "title", week, simple[t].title, winner == t)
                result._add(result.naive, "playoffs", week, fmt.playoff_teams / teams, made[t])
                result._add(result.naive, "title", week, 1 / teams, winner == t)
            if moves:
                _check_moves(
                    result, season, found, knowledge, state, run, week, made, winner, talent
                )
    return result


def _check_moves(
    result: MovesCalibration,
    season: LeagueSeason,
    found: _Season,
    knowledge: Knowledge,
    state: LeagueState,
    run: OddsRun,
    week: int,
    made: Sequence[bool],
    winner: int,
    talent: float,
) -> None:
    now = found.start + week
    before = _rosters(season, now - 1, found.ids)
    after = _rosters(season, now, found.ids)
    remaining = state.remaining
    for t, (old, new) in enumerate(zip(before, after, strict=True)):
        if not old or not new or set(old) == set(new):
            continue
        drop = tuple(p for p in old if p not in set(new))
        add = tuple(_player(knowledge, p, now, remaining) for p in new if p not in set(old))
        delta = odds_delta(
            state,
            Move((RosterChange(t, add, drop),)),
            base=run,
            talent=talent,
        ).teams[t]
        change = delta.playoffs_change
        residual = (1.0 if made[t] else 0.0) - delta.playoffs[0]
        result.deltas.append((change, residual))
        won = 1.0 if winner == t else 0.0
        result.title_deltas.append((delta.title_change, won - delta.title[0]))
        outcome = 1.0 if made[t] else 0.0
        result.paired.append(
            ((delta.playoffs[0] - outcome) ** 2, (delta.playoffs[1] - outcome) ** 2)
        )
        if change >= 0.01:
            result.gained.append(residual)
        elif change <= -0.01:
            result.lost.append(residual)


@dataclass(frozen=True)
class _Key:
    """Adapts a season to the sealed split's interface (keyed by the league's hash)."""

    draft_hash: str
