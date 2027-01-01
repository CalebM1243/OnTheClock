"""The report card for an ESPN league, from the history the extension reads in the
person's browser (ESPN needs their own login for a private league).

The extension sends who was on each team each week and what they scored, and the
completed trades, waiver claims and free-agent adds. No account ids or team or manager
names: teams are numbers, players are ESPN's public ids and names.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import Field, model_validator

from ontheclock.adapters.espn.mapping import POSITIONS, defense_team
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.domain.enums import Position
from ontheclock.domain.models import MAX_DIVISION_ID, ExtensionModel
from ontheclock.trades.tendency import Event
from ontheclock.transactions.draft import DraftPick
from ontheclock.transactions.grade import Move, MoveKind, SeasonData, Side
from ontheclock.transactions.season import replacement_level
from ontheclock.transactions.whatif import DEFAULT_REGULAR_WEEKS, Game, Schedule
from ontheclock.waivers.espn import roster_positions
from ontheclock.waivers.live import MAX_SEATS
from ontheclock.waivers.replay import lineup_seats
from ontheclock.waivers.season_end import (
    DEFAULT_PLAYOFF_TEAMS,
    LAST_NFL_WEEK,
    playoff_weeks,
)

MAX_TEAMS = 32
MAX_WEEKS = 22
MAX_ROSTER = 60
MAX_MOVES = 800
"""A real season has a few hundred moves in a big league (the cap keeps one request's
grading time bounded)."""
MAX_PLAYERS = 4000
MAX_MOVE_PLAYERS = 30
MAX_DRAFT_PICKS = 600
Points = Annotated[float, Field(ge=-100, le=1000, allow_inf_nan=False)]
PlayerId = Annotated[int, Field(ge=-100_000_000, le=100_000_000)]
"""ESPN numbers team defenses with negative ids (Denver D/ST is -16007)."""


class HistoryTeamWeek(ExtensionModel):
    id: Annotated[int, Field(ge=0, le=1000)]
    players: Annotated[list[PlayerId], Field(max_length=MAX_ROSTER)]
    """Everyone on the roster that week (lineup, bench and IR)."""
    starters: Annotated[list[PlayerId], Field(max_length=MAX_ROSTER)]
    points: Annotated[dict[str, Points], Field(max_length=MAX_ROSTER)]
    """Player id -> points that week in the league's scoring."""


class HistoryWeek(ExtensionModel):
    week: Annotated[int, Field(ge=1, le=MAX_WEEKS)]
    teams: Annotated[list[HistoryTeamWeek], Field(max_length=MAX_TEAMS)]


MAX_TIME_MS = 10**13
"""Late 2286: a time past it is not one."""


class HistorySide(ExtensionModel):
    team: Annotated[int, Field(ge=0, le=1000)]
    gets: Annotated[list[PlayerId], Field(max_length=MAX_MOVE_PLAYERS)]
    gives: Annotated[list[PlayerId], Field(max_length=MAX_MOVE_PLAYERS)]


class HistoryMove(ExtensionModel):
    kind: Literal["trade", "waiver", "free_agent"]
    week: Annotated[int, Field(ge=0, le=MAX_WEEKS)]
    sides: Annotated[list[HistorySide], Field(min_length=1, max_length=2)]
    at: Annotated[int, Field(ge=0, le=MAX_TIME_MS)] | None = None
    """When ESPN says it went through, in Unix milliseconds (absent from older
    extensions, and for a trade worked out from the rosters)."""

    @model_validator(mode="after")
    def _sides(self) -> HistoryMove:
        if (self.kind == "trade") != (len(self.sides) == 2):
            raise ValueError("a trade has two sides, any other move one")
        return self


class HistoryPlayer(ExtensionModel):
    id: PlayerId
    full_name: Annotated[str, Field(max_length=80)]
    default_position_id: int


class HistoryTeam(ExtensionModel):
    id: Annotated[int, Field(ge=0, le=1000)]
    name: Annotated[str, Field(max_length=60)]
    division: Annotated[int, Field(ge=0, le=MAX_DIVISION_ID)] | None = None
    """ESPN's division number (absent: none, or an older extension)."""


class HistoryPick(ExtensionModel):
    pick: Annotated[int, Field(ge=1, le=1000)]
    """Overall pick number."""
    round: Annotated[int, Field(ge=1, le=100)]
    team: Annotated[int, Field(ge=0, le=1000)]
    player: PlayerId
    amount: Annotated[int, Field(ge=0, le=100_000)] | None = None
    """Auction price."""
    keeper: bool = False


class HistoryPairing(ExtensionModel):
    week: Annotated[int, Field(ge=1, le=MAX_WEEKS)]
    home: Annotated[int, Field(ge=0, le=1000)]
    away: Annotated[int, Field(ge=0, le=1000)]


class HistoryBracketGame(ExtensionModel):
    """One game of the league's winners bracket (never a consolation game)."""

    week: Annotated[int, Field(ge=1, le=MAX_WEEKS)]
    """ESPN's matchup period."""
    home: Annotated[int, Field(ge=0, le=1000)]
    away: Annotated[int, Field(ge=0, le=1000)] | None = None
    """Absent: a bye."""
    winner: Literal["HOME", "AWAY", "UNDECIDED"] = "UNDECIDED"


class HistoryGame(HistoryPairing):
    home_score: Points
    away_score: Points


class EspnHistorySnapshot(ExtensionModel):
    season: Annotated[int, Field(ge=2000, le=2100)]
    lineup_slot_counts: Annotated[
        dict[int, Annotated[int, Field(ge=0, le=20)]], Field(max_length=40)
    ]
    weeks: Annotated[list[HistoryWeek], Field(min_length=1, max_length=MAX_WEEKS)]
    moves: Annotated[list[HistoryMove], Field(max_length=MAX_MOVES)]
    players: Annotated[list[HistoryPlayer], Field(max_length=MAX_PLAYERS)]
    running: Annotated[list[HistoryMove], Field(max_length=MAX_MOVES)] = Field(default_factory=list)
    """The moves of the week under way, for "Lately" alone: nothing is graded from them
    (absent from older extensions)."""
    read_at: Annotated[int, Field(ge=0, le=MAX_TIME_MS)] | None = None
    """When the extension read this from ESPN, in Unix milliseconds. It sends a kept
    read again for hours, so the upload's own time says nothing about that."""
    draft: Annotated[list[HistoryPick], Field(max_length=MAX_DRAFT_PICKS)] = Field(
        default_factory=list
    )
    """The league's draft (empty when ESPN gave none or it is not finished)."""
    draft_auction: bool = False
    keeper_count: Annotated[int, Field(ge=0, le=100)] | None = None
    """How many players each team keeps (absent from older extensions)."""
    games: Annotated[list[HistoryGame], Field(max_length=MAX_WEEKS * MAX_TEAMS // 2)] = Field(
        default_factory=list
    )
    """Head-to-head games so far (absent from older extensions: no what-if standings)."""
    pairings: Annotated[list[HistoryPairing], Field(max_length=MAX_WEEKS * MAX_TEAMS // 2)] = Field(
        default_factory=list
    )
    """Who plays whom in regular weeks not finished yet, no scores (absent from older
    extensions: the playoff odds draw those opponents at random)."""
    bracket: Annotated[list[HistoryBracketGame], Field(max_length=MAX_TEAMS * 4)] = Field(
        default_factory=list
    )
    """The winners bracket as ESPN plays it, so far (absent from older extensions: the
    bracket is rebuilt from the seeds)."""
    playoff_reseed: bool | None = None
    playoff_round_weeks: Annotated[list[Annotated[int, Field(ge=1, le=4)]], Field(max_length=8)] = (
        Field(default_factory=list)
    )
    """Scoring weeks in each playoff matchup period, first round first."""
    regular_weeks: Annotated[int, Field(ge=1, le=MAX_WEEKS)] | None = None
    playoff_teams: Annotated[int, Field(ge=1, le=MAX_TEAMS)] | None = None
    matchup_weeks: Annotated[
        dict[
            Annotated[int, Field(ge=1, le=MAX_WEEKS)],
            Annotated[
                list[Annotated[int, Field(ge=1, le=LAST_NFL_WEEK)]],
                Field(min_length=1, max_length=4),
            ],
        ],
        Field(max_length=MAX_WEEKS),
    ] = Field(default_factory=dict)
    """The NFL weeks of each matchup period, sent only when some matchup is longer than
    a week (``week`` of a game, and ``regular_weeks``, count matchup periods)."""
    median_game: bool = False
    """Each week every team in the top half of the scoring gets one more win."""
    teams: Annotated[list[HistoryTeam], Field(max_length=MAX_TEAMS)] = Field(default_factory=list)
    """Team names as ESPN shows them (older extensions send none: "Team 3")."""
    final_scoring_period: Annotated[int, Field(ge=1, le=25)] | None = None
    """The league's last week as ESPN names it (older extensions send none)."""
    league_name: Annotated[str, Field(max_length=400)] | None = None
    """The league's own name, for after the season, when this read is all that is kept
    (older extensions send none). Other people's text: cut by :func:`league_name`, shown
    as text only, never logged."""
    team_id: Annotated[int, Field(ge=0, le=1000)] | None = None
    """The person's own team this season (older extensions send none)."""

    @model_validator(mode="after")
    def _seats(self) -> EspnHistorySnapshot:
        starting = [p for p in roster_positions(self.lineup_slot_counts) if p not in ("BN", "IR")]
        if not 1 <= len(starting) <= MAX_SEATS:
            raise ValueError(f"1 to {MAX_SEATS} starting seats")
        return self

    @model_validator(mode="after")
    def _one_matchup_a_week(self) -> EspnHistorySnapshot:
        weeks = [week for span in self.matchup_weeks.values() for week in span]
        if len(weeks) != len(set(weeks)):
            raise ValueError("a week is in two matchups")
        return self


def regular_last_week(snapshot: EspnHistorySnapshot) -> int | None:
    """The NFL week the regular season ends with (``None``: the league didn't say)."""
    regular = snapshot.regular_weeks
    if regular is None:
        return None
    return max(snapshot.matchup_weeks.get(regular, [regular]))


def league_last_week(snapshot: EspnHistorySnapshot) -> int:
    """The league's last week: its regular season plus the playoff rounds its size gives
    (capped at the NFL's last week)."""
    teams = len(snapshot.teams) or snapshot.playoff_teams or 2
    playoffs = playoff_weeks(min(snapshot.playoff_teams or DEFAULT_PLAYOFF_TEAMS, teams))
    return min(LAST_NFL_WEEK, (regular_last_week(snapshot) or DEFAULT_REGULAR_WEEKS) + playoffs)


def without_later_weeks(snapshot: EspnHistorySnapshot) -> EspnHistorySnapshot:
    """The history without weeks past the last one ESPN names (issue #1312): ESPN's week
    counter stands past it all winter, and nobody played for those weeks."""
    last = snapshot.final_scoring_period
    if last is None:
        return snapshot
    return snapshot.model_copy(
        update={
            "weeks": [w for w in snapshot.weeks if w.week <= last],
            "moves": [m for m in snapshot.moves if m.week <= last],
            "running": [m for m in snapshot.running if m.week <= last],
            "games": [g for g in snapshot.games if g.week <= last],
            "pairings": [p for p in snapshot.pairings if p.week <= last],
        }
    )


def last_week_in(snapshot: EspnHistorySnapshot) -> int:
    """The newest week in the history."""
    return max(w.week for w in snapshot.weeks)


def season_is_over(snapshot: EspnHistorySnapshot, read_at: datetime) -> bool:
    """Whether the league's whole season is in this history (issue #813): its last week
    (the regular season and the playoff rounds the league's size gives) has been played,
    or the NFL's regular season is over (the middle of January)."""
    if last_week_in(snapshot) >= league_last_week(snapshot):
        return True
    return read_at >= datetime(snapshot.season + 1, 1, 12, tzinfo=UTC)


def kept_for_the_winter(snapshot: EspnHistorySnapshot, read_at: datetime) -> bool:
    """Whether a history is kept for months (issue #960): every week but the league's
    last is in it (the last visit is in the final week, when the final is not on ESPN yet
    and the extension may never read again), or the season is over."""
    if last_week_in(snapshot) >= league_last_week(snapshot) - 1:
        return True
    return season_is_over(snapshot, read_at)


def espn_teams(snapshot: EspnHistorySnapshot, index: SleeperIndex | None) -> dict[str, str]:
    """Each rostered or drafted player's NFL team today, by ESPN id. ESPN's history names
    none: a defense's comes from its number, anyone else's from Sleeper's player list.
    No sure match, or no list (``index`` is ``None``): no entry."""
    if index is None:
        return {}
    listed = {p.id: p for p in snapshot.players}
    teams: dict[str, str] = {}
    for espn_id in listed.keys() | {p.player for p in snapshot.draft}:
        team = defense_team(espn_id)
        if team is None:
            found = index.by_espn_id(espn_id)
            # As the waiver pages fall back: a name only one player of his position has.
            player = listed.get(espn_id)
            position = None if player is None else POSITIONS.get(player.default_position_id)
            if found is None and player is not None and position is not None:
                found = index.by_name(player.full_name, position, None)
            team = None if found is None else found.team
        if team is not None:
            teams[str(espn_id)] = team
    return teams


def espn_sleeper_ids(snapshot: EspnHistorySnapshot, index: SleeperIndex | None) -> dict[str, str]:
    """Sleeper's number for each player of the history, by ESPN id (a defense's is its
    club). No sure match, or no list: no entry."""
    if index is None:
        return {}
    found: dict[str, str] = {}
    for player in snapshot.players:
        club = defense_team(player.id)
        if club is not None:
            found[str(player.id)] = club
            continue
        match = index.by_espn_id(player.id)
        position = POSITIONS.get(player.default_position_id)
        if match is None and position is not None:
            match = index.by_name(player.full_name, position, None)
        if match is not None:
            found[str(player.id)] = match.player_id
    return found


def espn_about(
    snapshot: EspnHistorySnapshot, teams: Mapping[str, str]
) -> Callable[[str], tuple[str | None, str | None]]:
    """Each player's position and NFL team for the card (``teams``: :func:`espn_teams`)."""
    positions = {
        str(p.id): POSITIONS[p.default_position_id]
        for p in snapshot.players
        if p.default_position_id in POSITIONS
    }
    return lambda player: (positions.get(player), teams.get(player))


def espn_finished_through(snapshot: EspnHistorySnapshot) -> int:
    """The last week of the history that is over: the extension reads the weeks before
    ESPN's current one (``period - 1``), so every week in it is finished."""
    return last_week_in(snapshot)


def espn_by_record(snapshot: EspnHistorySnapshot) -> bool:
    """Whether the history says that all teams share one division, so that the record alone
    decides the playoffs. An extension that sends no divisions leaves it open."""
    divisions = {t.division for t in snapshot.teams}
    return len(divisions) == 1 and None not in divisions


def espn_pairings(snapshot: EspnHistorySnapshot) -> dict[int, list[tuple[int, int]]]:
    """Who plays whom, by week: the games read (the newest week's are still to finish)
    and the regular weeks not started."""
    out: dict[int, list[tuple[int, int]]] = {}
    for p in (*snapshot.games, *snapshot.pairings):
        pair = (p.home, p.away)
        week = out.setdefault(p.week, [])
        if pair not in week and p.home != p.away:
            week.append(pair)
    return out


def team_names(snapshot: EspnHistorySnapshot) -> dict[int, str]:
    return {t.id: t.name.strip() for t in snapshot.teams if t.name.strip()}


MAX_LEAGUE_NAME = 100


def league_name(snapshot: EspnHistorySnapshot) -> str | None:
    return (snapshot.league_name or "").strip()[:MAX_LEAGUE_NAME].strip() or None


def sent_team(snapshot: EspnHistorySnapshot) -> int | None:
    """The person's own team, when it is one of the teams in this history: a wrong team is
    worse than none."""
    teams = {t.id for week in snapshot.weeks for t in week.teams}
    return snapshot.team_id if snapshot.team_id in teams else None


def espn_input(
    snapshot: EspnHistorySnapshot,
) -> tuple[SeasonData, list[Move], dict[str, str]]:
    positions: dict[str, Position] = {}
    names: dict[str, str] = {}
    for player in snapshot.players:
        names[str(player.id)] = player.full_name or str(player.id)
        position = POSITIONS.get(player.default_position_id)
        if position is not None:
            positions[str(player.id)] = position
    rosters: dict[int, dict[int, frozenset[str]]] = {}
    points: dict[int, dict[str, float]] = {}
    replacement: dict[int, dict[Position, float]] = {}
    starters: dict[int, dict[int, frozenset[str]]] = {}
    for week in sorted(snapshot.weeks, key=lambda w: w.week):
        played = [t for t in week.teams if t.starters]
        if not played:
            continue
        rosters[week.week] = {t.id: frozenset(str(p) for p in t.players) for t in played}
        points[week.week] = {p: v for t in played for p, v in t.points.items()}
        starters[week.week] = {t.id: frozenset(str(p) for p in t.starters) for t in played}
        replacement[week.week] = replacement_level(
            ((set(str(p) for p in t.starters), t.points) for t in played), positions
        )
    seats = lineup_seats(roster_positions(snapshot.lineup_slot_counts))
    data = SeasonData(seats, positions, rosters, points, replacement, starters)
    moves = [
        Move(
            MoveKind(m.kind),
            m.week,
            tuple(
                Side(s.team, frozenset(str(p) for p in s.gets), frozenset(str(p) for p in s.gives))
                for s in m.sides
            ),
        )
        for m in snapshot.moves
    ]
    return data, moves, names


NEVER_ROSTERED = "Dropped before week 1"
"""A drafted player on no team's roster in any week sent: ESPN's draft gives only his
id, and names come from the weekly rosters."""


def espn_draft_names(snapshot: EspnHistorySnapshot, names: dict[str, str]) -> dict[str, str]:
    """Player names for the draft card: drafted players never on a roster get a label."""
    return {**{str(p.player): NEVER_ROSTERED for p in snapshot.draft}, **names}


def espn_other_positions(snapshot: EspnHistorySnapshot) -> frozenset[str]:
    """The players ESPN lists at a position we have no name for (a punter). One it doesn't
    list at all, cut before week 1, is not among them."""
    return frozenset(str(p.id) for p in snapshot.players if p.default_position_id not in POSITIONS)


def espn_draft_picks(snapshot: EspnHistorySnapshot) -> list[DraftPick]:
    return [
        DraftPick(p.pick, p.round, p.team, str(p.player), p.amount, p.keeper)
        for p in snapshot.draft
    ]


def espn_matchup_weeks(snapshot: EspnHistorySnapshot) -> dict[int, tuple[int, ...]]:
    """Each matchup period's NFL weeks (empty: every matchup is its week)."""
    return {m: tuple(sorted(w)) for m, w in snapshot.matchup_weeks.items()}


def espn_schedule(snapshot: EspnHistorySnapshot) -> Schedule:
    # ESPN also lists the week being played, and an older extension sends its score so
    # far. A matchup counts once its last week is in the history.
    held = last_week_in(snapshot)
    spans = espn_matchup_weeks(snapshot)
    games = tuple(
        Game(g.week, g.home, g.away, g.home_score, g.away_score)
        for g in snapshot.games
        if max(spans.get(g.week, (g.week,))) <= held
        and not (g.home_score == 0 and g.away_score == 0)
    )
    return Schedule(
        games,
        snapshot.regular_weeks or DEFAULT_REGULAR_WEEKS,
        snapshot.playoff_teams,
        snapshot.median_game,
        _median_scores(snapshot, games) if snapshot.median_game else {},
    )


@dataclass(frozen=True)
class StorySchedule:
    """The season by NFL week, for the Week recap (ESPN counts by matchup period)."""

    schedule: Schedule
    long_matchups: Mapping[int, tuple[int, int]]
    """Each week of a two-week matchup, with both of its weeks."""
    upcoming: Mapping[int, Sequence[tuple[int, int]]]
    official: Mapping[tuple[int, int], float]
    """(week, team) -> ESPN's total of both weeks, for a matchup whose lineups don't add up
    to it (a correction by hand): that total decides it, and neither week is judged."""


TOTAL_TOLERANCE = 0.1
"""How far two weeks of starters' points may stand from ESPN's total and still be it."""


def espn_story_schedule(snapshot: EspnHistorySnapshot, data: SeasonData) -> StorySchedule | None:
    """The schedule the recap is told from; ``None``: a regular-season matchup lasts more
    than a week, or a playoff one more than two, which the recap can't tell. ESPN's total
    of a two-week matchup is split by what each week's starters scored (``data``)."""
    base = espn_schedule(snapshot)
    spans = espn_matchup_weeks(snapshot)
    if not spans:
        return StorySchedule(base, {}, espn_pairings(snapshot), {})
    regular = base.regular_weeks
    if any(len(weeks) > (1 if period <= regular else 2) for period, weeks in spans.items()):
        return None
    held = last_week_in(snapshot)
    games = [g for g in base.games if g.week <= regular]
    official: dict[tuple[int, int], float] = {}
    for game in snapshot.games:
        if game.week > regular:
            games.extend(_weekly_games(game, spans.get(game.week, (game.week,)), data, official))
    upcoming = {
        week: pairs
        for period, pairs in espn_pairings(snapshot).items()
        for week in spans.get(period, (period,))
    }
    return StorySchedule(
        replace(
            base,
            games=tuple(g for g in games if g.week <= held),
            median_scores={w: s for w, s in base.median_scores.items() if w <= regular},
        ),
        {w: (weeks[0], weeks[1]) for weeks in spans.values() if len(weeks) == 2 for w in weeks},
        upcoming,
        official,
    )


def _weekly_games(
    game: HistoryGame,
    weeks: Sequence[int],
    data: SeasonData,
    official: dict[tuple[int, int], float],
) -> list[Game]:
    """One ESPN playoff game as a game for each of its weeks that has both lineups; a
    matchup of one week keeps ESPN's own totals. Adds to ``official`` where the two weeks
    don't add up to them."""
    if len(weeks) == 1:
        if game.home_score == 0 and game.away_score == 0:
            return []
        return [Game(weeks[0], game.home, game.away, game.home_score, game.away_score)]
    totals = {game.home: game.home_score, game.away: game.away_score}
    games = []
    for week in weeks:
        lineups = data.starters.get(week, {})
        if not totals.keys() <= lineups.keys():
            continue
        points = data.points.get(week, {})
        home, away = (round(sum(points.get(p, 0.0) for p in lineups[team]), 2) for team in totals)
        games.append(Game(week, game.home, game.away, home, away))
    if len(games) == 2 and any(totals.values()):
        first, second = games
        summed = {
            game.home: first.home_score + second.home_score,
            game.away: first.away_score + second.away_score,
        }
        if any(abs(summed[t] - totals[t]) > TOTAL_TOLERANCE + 1e-9 for t in totals):
            official.update({(w, t): total for w in weeks for t, total in totals.items()})
    return games


def _median_scores(
    snapshot: EspnHistorySnapshot, games: tuple[Game, ...]
) -> dict[int, dict[int, float]]:
    """Every team's score in each week with games, for the weeks in which all of them
    have one (a median never comes from part of the league). A team with a game scores
    what ESPN lists for it; one with a bye, what its starters scored."""
    league = {t.id for week in snapshot.weeks for t in week.teams}
    lineups = {
        week.week: {
            t.id: sum(t.points.get(str(p), 0.0) for p in t.starters)
            for t in week.teams
            if t.starters
        }
        for week in snapshot.weeks
    }
    out: dict[int, dict[int, float]] = {}
    for week in sorted({g.week for g in games}):
        listed = {
            team: score
            for g in games
            if g.week == week
            for team, score in ((g.home, g.home_score), (g.away, g.away_score))
        }
        span = [lineups.get(w, {}) for w in snapshot.matchup_weeks.get(week, [week])]
        byes = {
            team: round(sum(scores[team] for scores in span), 2)
            for team in league
            if all(team in scores for scores in span)
        }
        scores = {**byes, **listed}
        if league <= scores.keys():
            out[week] = scores
    return out


def tendency_events(snapshot: EspnHistorySnapshot) -> list[Event]:
    """The trades and moves of the history by team number, for who tends to trade
    (:mod:`ontheclock.trades.tendency`): nothing else of the history is kept."""
    return [
        Event(
            "trade" if move.kind == "trade" else "move",
            move.week,
            tuple(sorted({str(side.team) for side in move.sides})),
        )
        for move in snapshot.moves
    ]
