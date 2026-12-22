"""Schedule luck from a season's finished games (docs/LUCK.md).

A team's *all-play* record is its record had it played every other team every week:
in a week with ``n`` teams it beats the teams that scored less, loses to those that
scored more and ties equals. Its *expected wins* are its all-play wins (a tie is half a
win) divided by ``n - 1`` each week, summed. *Luck* is real wins minus expected wins:
positive means the schedule handed it more wins than its scores earned.

In a league that also plays the weekly median, that result is added to the real record
and to the expected wins alike: it depends on the team's own score and not on the
schedule, so luck is the same with or without it.

Platform-free: a platform's reader turns its matchups into :class:`Game` and the
numbers are the same whatever the league.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from ontheclock.transactions.whatif import Game, Schedule

TIE_MARGIN = 1e-9
"""Scores closer than this are a tie (floating-point noise, not a real difference)."""


@dataclass(frozen=True)
class TeamLuck:
    team: int
    wins: int
    losses: int
    ties: int
    all_play_wins: int
    all_play_losses: int
    all_play_ties: int
    expected_wins: float
    luck: float
    """Real wins (a tie is half) minus expected wins."""
    points_for: float
    points_against: float
    by_week: tuple[float, ...]
    """Cumulative luck after each of the league's weeks, in week order."""


@dataclass(frozen=True)
class LuckTable:
    weeks: tuple[int, ...]
    teams: tuple[TeamLuck, ...]
    """Luckiest first."""
    median_game: bool = False
    """The records include a game against each week's median."""
    standings_differ: bool = False
    """The platform's standings hold other results than its weekly scores give: the
    records, points and luck are the standings', and there is no week-by-week series."""


@dataclass(frozen=True)
class Standing:
    """A team's record and points as the platform's own standings hold them."""

    wins: int
    losses: int
    ties: int
    points_for: float | None = None
    points_against: float | None = None


class LuckInputError(ValueError):
    """The games can't be a season (a team playing twice in a week, itself, ...)."""


def luck_of(
    schedule: Schedule, standings: Mapping[int, Standing] | None = None
) -> LuckTable | None:
    """The regular season's luck table, or ``None`` when no game was played.

    With ``standings`` the table says what they say: a week they don't count yet (still
    being played) is left out, and where they disagree with the weekly scores they win.
    Sleeper scores past weeks again under today's settings, so a league that changed
    its scoring mid-season has weekly scores its results did not come from."""
    games = [g for g in schedule.games if g.week <= schedule.regular_weeks]
    if not games:
        return None
    medians = schedule.median_scores if schedule.median_game else None
    try:
        table = luck_table(games, medians)
    except LuckInputError:
        return None  # an odd schedule (a team twice in a week): no luck table, not a failed card
    if not standings:
        return table
    if _same_games(table, standings):
        return _as_standings(table, standings)
    earlier = [g for g in games if g.week < table.weeks[-1]]
    if earlier:
        shorter = luck_table(earlier, medians)
        if _same_games(shorter, standings):
            return _as_standings(shorter, standings)
    return table  # the standings count something else: nothing to hold the table to


def _same_games(table: LuckTable, standings: Mapping[int, Standing]) -> bool:
    """Whether the standings count as many results for every team as the table does."""
    return all(
        (s := standings.get(t.team)) is not None
        and s.wins + s.losses + s.ties == t.wins + t.losses + t.ties
        for t in table.teams
    )


def _as_standings(table: LuckTable, standings: Mapping[int, Standing]) -> LuckTable:
    differ = any(
        (t.wins, t.losses, t.ties)
        != (standings[t.team].wins, standings[t.team].losses, standings[t.team].ties)
        for t in table.teams
    )
    teams = []
    for t in table.teams:
        s = standings[t.team]
        # A median result is in both the record and the expected wins, so luck moves by
        # exactly what the record does.
        more = s.wins - t.wins + (s.ties - t.ties) / 2
        teams.append(
            replace(
                t,
                wins=s.wins,
                losses=s.losses,
                ties=s.ties,
                luck=round(t.luck + more, 2),
                points_for=t.points_for if s.points_for is None else round(s.points_for, 1),
                points_against=(
                    t.points_against if s.points_against is None else round(s.points_against, 1)
                ),
                by_week=() if differ else t.by_week,
            )
        )
    teams.sort(key=lambda t: (-t.luck, t.team))
    return replace(table, teams=tuple(teams), standings_differ=differ)


def luck_table(
    games: Iterable[Game], median_scores: Mapping[int, Mapping[int, float]] | None = None
) -> LuckTable:
    """``median_scores``: for a league that plays the median, every team's score in each
    week that counts; ``None`` for one that does not."""
    by_week: dict[int, list[Game]] = defaultdict(list)
    for game in games:
        if game.home == game.away:
            raise LuckInputError("a team can't play itself")
        by_week[game.week].append(game)
    weeks = tuple(sorted(by_week))
    totals: dict[int, _Totals] = defaultdict(_Totals)
    for week in weeks:
        scores = _scores(by_week[week])
        for game in by_week[week]:
            _record(totals, game)
        _all_play(totals, scores, week)
        if median_scores is not None and week in median_scores:
            _median_game(totals, median_scores[week])
    teams = tuple(
        sorted(
            (_team(team, t, weeks) for team, t in totals.items()),
            key=lambda t: (-t.luck, t.team),
        )
    )
    return LuckTable(weeks, teams, median_scores is not None)


class _Totals:
    def __init__(self) -> None:
        self.wins = self.losses = self.ties = 0
        self.ap_wins = self.ap_losses = self.ap_ties = 0
        self.expected = 0.0
        self.median_wins = self.median_losses = self.median_ties = 0
        self.points_for = self.points_against = 0.0
        self.luck_by_week: dict[int, float] = {}
        self.real_by_week: dict[int, float] = {}


def _scores(games: list[Game]) -> dict[int, float]:
    scores: dict[int, float] = {}
    for game in games:
        for team, score in ((game.home, game.home_score), (game.away, game.away_score)):
            if team in scores:
                raise LuckInputError("a team played twice in one week")
            scores[team] = score
    return scores


def _record(totals: dict[int, _Totals], game: Game) -> None:
    home, away = totals[game.home], totals[game.away]
    home.points_for += game.home_score
    home.points_against += game.away_score
    away.points_for += game.away_score
    away.points_against += game.home_score
    margin = game.home_score - game.away_score
    gain = {game.home: 0.5, game.away: 0.5}
    if margin > TIE_MARGIN:
        home.wins, away.losses = home.wins + 1, away.losses + 1
        gain = {game.home: 1.0, game.away: 0.0}
    elif margin < -TIE_MARGIN:
        away.wins, home.losses = away.wins + 1, home.losses + 1
        gain = {game.home: 0.0, game.away: 1.0}
    else:
        home.ties, away.ties = home.ties + 1, away.ties + 1
    for team, value in gain.items():
        totals[team].real_by_week[game.week] = value


def _all_play(totals: dict[int, _Totals], scores: dict[int, float], week: int) -> None:
    others = len(scores) - 1
    if others < 1:
        return
    for team, score in scores.items():
        t = totals[team]
        wins = sum(1 for o, s in scores.items() if o != team and score - s > TIE_MARGIN)
        losses = sum(1 for o, s in scores.items() if o != team and s - score > TIE_MARGIN)
        ties = others - wins - losses
        t.ap_wins, t.ap_losses, t.ap_ties = t.ap_wins + wins, t.ap_losses + losses, t.ap_ties + ties
        expected = (wins + ties / 2) / others
        t.expected += expected
        t.luck_by_week[week] = t.real_by_week.get(week, 0.0) - expected


def _median_game(totals: dict[int, _Totals], scores: Mapping[int, float]) -> None:
    middle = statistics.median(scores.values())
    for team, score in scores.items():
        t = totals[team]
        if score - middle > TIE_MARGIN:
            t.median_wins += 1
        elif middle - score > TIE_MARGIN:
            t.median_losses += 1
        else:
            t.median_ties += 1


def _team(team: int, t: _Totals, weeks: tuple[int, ...]) -> TeamLuck:
    running = 0.0
    series: list[float] = []
    for week in weeks:
        running += t.luck_by_week.get(week, 0.0)
        series.append(round(running, 3))
    real = t.wins + t.ties / 2
    return TeamLuck(
        team=team,
        wins=t.wins + t.median_wins,
        losses=t.losses + t.median_losses,
        ties=t.ties + t.median_ties,
        all_play_wins=t.ap_wins,
        all_play_losses=t.ap_losses,
        all_play_ties=t.ap_ties,
        expected_wins=round(t.expected + t.median_wins + t.median_ties / 2, 2),
        luck=round(real - t.expected, 2),
        points_for=round(t.points_for, 1),
        points_against=round(t.points_against, 1),
        by_week=tuple(series),
    )
