"""The title odds of a league whose playoffs have started (issue #949), as a report.

:mod:`ontheclock.playoffodds.bracket` has the bracket and the odds of one; this joins
it to a league's real season: who is seeded where, which rounds are over, what each
team is expected to score. ``basis`` says where the expected points come from: ``points``
(the team's average so far, shrunk toward the league's: the page then says "from points so
far") or ``lineup`` (the lineup as set, on the site's numbers).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from ontheclock.backtest.season import seeds
from ontheclock.playoffodds.bracket import (
    SPREAD_SHARE,
    Field,
    Forecast,
    Parsed,
    field_from_seeds,
    field_from_sleeper,
    settle_round,
    title_odds,
    win_this_round,
)
from ontheclock.playoffodds.espn_bracket import EspnBracketGame, field_from_espn
from ontheclock.playoffodds.rounds import BracketRound, RoundClock, draw_rounds
from ontheclock.playoffodds.weekly import SeasonGames, _model

__all__ = [
    "BracketReport",
    "BracketTeam",
    "bracket_report",
    "espn_forecast",
    "points_forecast",
    "round_columns",
    "seed_order",
]

BASIS_POINTS = "points"
BASIS_LINEUP = "lineup"

STATE_IN = "in"
STATE_OUT = "out"
STATE_CHAMPION = "champion"


@dataclass(frozen=True)
class BracketTeam:
    team: int
    title: float
    """Chance of winning the title from here (1 for the champion, 0 once out)."""
    state: str
    """``in``, ``out`` or ``champion``."""
    out_round: str | None = None
    """The round the team lost in; ``None`` for a team that never made the bracket."""
    opponent: int | None = None
    """This round's opponent, ``None`` for a bye (or a team not playing)."""
    win_this: float | None = None
    """Chance to win this round's game (1 on a bye)."""
    projected: float | None = None
    """Points expected this round (a two-week round: both weeks)."""
    holes: tuple[str, ...] = ()
    """Empty or ruled-out spots in the lineup (lineup basis only)."""
    title_if_filled: float | None = None
    """The title chance with every hole filled from the bench (only when a team has one)."""


@dataclass(frozen=True)
class BracketReport:
    round: str
    """``quarterfinals``, ``semifinals``, ``final``, ``done`` or ``round N``."""
    week: int | None
    """The league week the round is being played (its first unplayed week), if running."""
    basis: str
    read_at: datetime
    teams: tuple[BracketTeam, ...]
    two_week: bool = False
    """The round lasts two weeks."""
    note: str | None = None
    """Why the numbers are what they are, when that isn't the usual (a read that failed)."""
    caveats: tuple[str, ...] = field(default_factory=tuple)
    final_week: int | None = None
    """The league week the final was played, once it is decided; ``None`` before, and for a
    final of several weeks."""
    rounds: tuple[BracketRound, ...] = ()
    """The bracket to draw: every round's games."""
    reseed: bool = False
    """The best seed left plays the worst each round: later pairings aren't fixed."""


@dataclass(frozen=True)
class _Calendar:
    """The playoff rounds against the league's weeks: what :func:`draw_rounds` asks."""

    games: SeasonGames
    ids: Sequence[int]
    done: int
    start: int
    rounds: int
    espn_weeks: Sequence[int] = ()
    """An ESPN league read from ESPN's own games: the weeks each playoff round lasts."""
    finished: int = 0
    week_scores: Mapping[tuple[int, int], float] = field(default_factory=dict)

    def _columns(self, r: int) -> range:
        counts = self.games.fmt.weeks_per_round
        start = self.games.fmt.regular_weeks + sum(counts[:r])
        return range(start, start + (counts[r] if r < len(counts) else 1))

    def weeks(self, r: int) -> tuple[int, ...]:
        if self.espn_weeks:
            first = _round_start(self.games.fmt.regular_weeks, self.espn_weeks, r)
            last = first + _weeks_of(self.espn_weeks, r)
            return tuple(range(self.start + first - 1, self.start + last - 1))
        return tuple(self.start + c for c in self._columns(r))

    def weeks_played(self, r: int) -> int:
        if self.espn_weeks and _weeks_of(self.espn_weeks, r) > 1:
            first = _round_start(self.games.fmt.regular_weeks, self.espn_weeks, r)
            return min(max(self.finished - first + 1, 0), _weeks_of(self.espn_weeks, r))
        return sum(1 for c in self._columns(r) if c < self.done)

    def points(self, team: int, r: int) -> float:
        if self.espn_weeks and _weeks_of(self.espn_weeks, r) > 1:
            first = _round_start(self.games.fmt.regular_weeks, self.espn_weeks, r)
            weeks = range(first, first + self.weeks_played(r))
            return sum(self.week_scores.get((team, w), 0.0) for w in weeks)
        row = self.ids.index(team)
        cols = [c for c in self._columns(r) if c < self.done]
        return float(np.nansum(self.games.points[row, cols]))

    def draw(
        self, parsed: Parsed, reseed: bool, chances: Mapping[int, float]
    ) -> tuple[BracketRound, ...]:
        seeded = seed_order(self.games, self.ids)
        clock = RoundClock(
            lambda r: _round_label(self.rounds, r), self.weeks, self.weeks_played, self.points
        )
        return draw_rounds(
            parsed,
            rounds=self.rounds,
            seed={t: i for i, t in enumerate(seeded)},
            reseed=reseed,
            clock=clock,
            chances=chances,
        )


def seed_order(games: SeasonGames, ids: Sequence[int]) -> list[int]:
    """The team ids in seed order after the regular season: wins, then points, with
    divisions and the median game as the league plays them."""
    fmt = games.fmt
    regular = fmt.regular_weeks
    points = np.nan_to_num(games.points[:, :regular])
    order = seeds(
        points,
        games.opponent[:regular],
        regular,
        median_game=fmt.median_game,
        divisions=fmt.divisions,
    )
    return [ids[i] for i in order]


def round_columns(field: Field, regular: int, r: int) -> range:
    counts = field.week_counts or (1,) * field.rounds
    start = regular + sum(counts[:r])
    return range(start, start + (counts[r] if r < len(counts) else 1))


def points_forecast(games: SeasonGames, ids: Sequence[int], field: Field, done: int) -> Forecast:
    """What each team is expected to score in each round, from its points so far.

    A round's mean is the team's shrunk average per week times the weeks (the points of a
    week already played instead); its variance, the weeks still to play times one weekly
    spread (:data:`SPREAD_SHARE` of the league's average) squared."""
    regular = games.fmt.regular_weeks
    known = np.nan_to_num(games.points[:, :regular])
    weekly, _ = _model(known)
    sigma2 = (SPREAD_SHARE * float(known.mean())) ** 2
    index = {team: i for i, team in enumerate(ids)}

    def forecast(team: int, r: int) -> tuple[float, float]:
        row = index[team]
        cols = round_columns(field, regular, r)
        played = [c for c in cols if c < done]
        scored = float(np.nansum(games.points[row, played])) if played else 0.0
        rest = len(cols) - len(played)
        return scored + rest * float(weekly[row]), rest * sigma2

    return forecast


def _round_start(regular: int, round_weeks: Sequence[int], r: int) -> int:
    """The first scoring week of playoff round ``r`` (a league whose regular matchup
    periods are one week each: the playoffs start the week after them)."""
    return regular + sum(_weeks_of(round_weeks, k) for k in range(r)) + 1


def espn_forecast(
    games: SeasonGames,
    ids: Sequence[int],
    field: Field,
    done: int,
    round_weeks: Sequence[int],
    *,
    finished: int = 0,
    week_scores: Mapping[tuple[int, int], float] | None = None,
) -> Forecast:
    """:func:`points_forecast` for an ESPN league whose matchup period can hold several
    scoring weeks (``round_weeks``: the weeks each playoff round lasts). ESPN scores a
    round as one column, so a round of several weeks is worked out here: the weeks
    already finished (``finished``: the last finished scoring week) count what the team
    scored (``week_scores``: (team, week) -> the starters' points), the rest one week's
    mean each, and the variance is one week's for each week still to play."""
    regular = games.fmt.regular_weeks
    known = np.nan_to_num(games.points[:, :regular])
    weekly, _ = _model(known)
    sigma2 = (SPREAD_SHARE * float(known.mean())) ** 2
    index = {team: i for i, team in enumerate(ids)}
    scores = week_scores or {}

    def forecast(team: int, r: int) -> tuple[float, float]:
        length = _weeks_of(round_weeks, r)
        first = _round_start(regular, round_weeks, r)
        played = min(max(finished - first + 1, 0), length)
        mean = float(weekly[index[team]])
        scored = sum(scores.get((team, w), mean) for w in range(first, first + played))
        rest = length - played
        return scored + rest * mean, rest * sigma2

    return forecast


def parse_bracket(
    games: SeasonGames,
    ids: Sequence[int],
    done: int,
    *,
    raw: object | None,
    reseed: bool,
    espn: Sequence[EspnBracketGame] = (),
    round_weeks: Sequence[int] = (),
    finished: int = 0,
) -> tuple[Parsed, bool]:
    """The bracket as the league is playing it: from Sleeper's own answer when it makes
    sense (or ESPN's own games, ``espn``, when the extension sent them), else rebuilt from
    the seeds and the playoff weeks played. The flag says it was rebuilt."""
    fmt = games.fmt
    seeded = seed_order(games, ids)
    seed = {t: i for i, t in enumerate(seeded)}
    counts = fmt.weeks_per_round
    parsed: Parsed | None = None
    if espn:
        try:
            parsed = field_from_espn(
                espn,
                seeded=seeded,
                playoff_teams=fmt.playoff_teams,
                regular_weeks=fmt.regular_weeks,
                reseed=reseed,
            )
        except ValueError:
            parsed = None  # not a bracket we understand: rebuild it
    elif raw is not None:
        try:
            parsed = field_from_sleeper(raw, seed=seed, reseed=reseed, week_counts=counts)
        except ValueError:
            parsed = None  # not a bracket we understand: rebuild it
    if parsed is not None:
        # A round that is over but that the platform has not decided yet: settle it from
        # the points, keeping the platform's own pairings. (Not for an ESPN round of
        # several weeks: its column may hold a week still being played.)
        while (
            (live := parsed.field) is not None
            and (
                not espn or finished >= _round_end(fmt.regular_weeks, round_weeks, live.round_index)
            )
            and _round_is_over(live, fmt.regular_weeks, counts, done)
        ):
            cols = round_columns(live, fmt.regular_weeks, live.round_index)
            parsed = settle_round(
                parsed,
                {
                    t: float(np.nansum(games.points[i, cols.start : cols.stop]))
                    for i, t in enumerate(ids)
                },
            )
        return parsed, False
    results: list[Mapping[int, float]] = []
    col = fmt.regular_weeks
    for length in counts:
        if col + length > done:
            break
        results.append(
            {
                team: float(np.nansum(games.points[i, col : col + length]))
                for i, team in enumerate(ids)
            }
        )
        col += length
    parsed = field_from_seeds(
        seeded,
        playoff_teams=fmt.playoff_teams,
        week_counts=counts,
        reseed=reseed,
        results=results,
    )
    return parsed, True


def _round_end(regular: int, round_weeks: Sequence[int], r: int) -> int:
    """The last scoring week of playoff round ``r``."""
    return _round_start(regular, round_weeks, r) + _weeks_of(round_weeks, r) - 1


def _weeks_of(round_weeks: Sequence[int], r: int) -> int:
    return round_weeks[r] if 0 <= r < len(round_weeks) else 1


def _round_is_over(field: Field, regular: int, counts: Sequence[int], done: int) -> bool:
    """The round Sleeper still shows as undecided has been played: its points are final
    but the bracket has not caught up, so the games are settled from the points instead."""
    if field.round_index >= len(counts):
        return False
    return regular + sum(counts[: field.round_index + 1]) <= done


def _round_label(rounds: int, index: int) -> str:
    left = rounds - index
    return {1: "final", 2: "semifinals", 3: "quarterfinals"}.get(left, f"round {index + 1}")


def bracket_report(
    games: SeasonGames,
    ids: Sequence[int],
    done: int,
    *,
    start: int,
    now: datetime,
    raw: object | None = None,
    reseed: bool = False,
    forecast_of: Callable[[Field], Forecast] | None = None,
    basis: str = BASIS_POINTS,
    note: str | None = None,
    extra_caveats: tuple[str, ...] = (),
    holes: Mapping[int, tuple[str, ...]] | None = None,
    filled_of: Callable[[Field], Forecast] | None = None,
    espn: Sequence[EspnBracketGame] = (),
    round_weeks: Sequence[int] = (),
    finished: int = 0,
    week_scores: Mapping[tuple[int, int], float] | None = None,
) -> BracketReport:
    """The report for a league whose regular season is over (``done``: weeks played, from
    ``start``, the weeks of the playoffs so far included)."""
    parsed, rebuilt = parse_bracket(
        games,
        ids,
        done,
        raw=raw,
        reseed=reseed,
        espn=espn,
        round_weeks=round_weeks,
        finished=finished,
    )
    fmt = games.fmt
    rounds_total = fmt.rounds
    told = note is not None and any(  # the note already says it
        words in note for words in ("rebuilt from the seeds", "follows the seeds")
    )
    caveats = (("rebuilt from the seeds",) if rebuilt and not told else ()) + extra_caveats
    calendar = _Calendar(
        games,
        ids,
        done,
        start,
        rounds_total,
        round_weeks if espn and not rebuilt else (),
        finished,
        week_scores or {},
    )
    in_bracket = set(parsed.out)
    if parsed.field is None:
        champion = parsed.champion
        teams = [
            BracketTeam(
                t,
                1.0 if t == champion else 0.0,
                STATE_CHAMPION if t == champion else STATE_OUT,
                None if t not in in_bracket else _round_label(rounds_total, parsed.out[t]),
            )
            for t in ids
        ]
        teams.sort(key=lambda t: (-t.title, t.team))
        lengths = round_weeks or fmt.weeks_per_round
        last = rounds_total - 1
        final_week = start + _round_end(fmt.regular_weeks, lengths, last) - 1
        return BracketReport(
            "done", None, basis, now, tuple(teams), note=note, caveats=caveats,
            final_week=final_week if _weeks_of(lengths, last) == 1 else None,
            rounds=calendar.draw(parsed, reseed, {}), reseed=reseed,
        )  # fmt: skip
    field_now = parsed.field
    if forecast_of is None and espn and not rebuilt:
        forecast_of = lambda f: espn_forecast(  # noqa: E731
            games, ids, f, done, round_weeks, finished=finished, week_scores=week_scores
        )
    forecast = (forecast_of or (lambda f: points_forecast(games, ids, f, done)))(field_now)
    odds = title_odds(field_now, forecast)
    this = win_this_round(field_now, forecast)
    r = field_now.round_index
    cols = round_columns(field_now, fmt.regular_weeks, r)
    played = [c for c in cols if c < done]
    week = start + (played[-1] + 1 if played else cols[0])
    from_espn = bool(espn) and not rebuilt
    long_round = from_espn and _weeks_of(round_weeks, r) > 1
    if from_espn:  # ESPN's rounds are counted in scoring weeks: the first one still to play
        first = _round_start(fmt.regular_weeks, round_weeks, r)
        week = first + min(max(finished - first + 1, 0), _weeks_of(round_weeks, r) - 1)
    teams = []
    # With any gap in a lineup still in, every team's chance if every gap were filled.
    in_gap = any(t in odds for t in (holes or {}))
    if_filled = title_odds(field_now, filled_of(field_now)) if in_gap and filled_of else None
    for t in ids:
        if t in odds:
            opponent, win = this.get(t, (None, None))
            gaps = (holes or {}).get(t, ())
            title_if = None if if_filled is None else if_filled.get(t)
            teams.append(
                BracketTeam(
                    t, odds[t], STATE_IN, None, opponent, win, round(forecast(t, r)[0], 1),
                    gaps, title_if,
                )
            )  # fmt: skip
        else:
            out = parsed.out.get(t)
            teams.append(
                BracketTeam(
                    t, 0.0, STATE_OUT, None if out is None else _round_label(rounds_total, out)
                )
            )
    teams.sort(key=lambda t: (-t.title, t.team))
    return BracketReport(
        _round_label(field_now.rounds, r),
        week,
        basis,
        now,
        tuple(teams),
        two_week=len(cols) > 1 or long_round,
        note=note,
        caveats=caveats,
        rounds=calendar.draw(parsed, reseed, {t: win for t, (_, win) in this.items()}),
        reseed=reseed,
    )
