"""This week's lineup advice with win odds (docs/LINEUP.md). Read-only: it never changes
a lineup.

* ``GET /api/v1/sleeper/leagues/{league_id}/lineup?user=``: a live Sleeper league.
* ``GET /api/v1/espn/leagues/{league_id}/lineup``: the ESPN league the extension last
  sent.
* ``GET .../lineup/matchup`` for both: my set lineup and the opponent's, slot by slot. It
  shows the week the lineup already read and adds no number and no advice of its own.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from functools import partial
from typing import Annotated, Literal, cast

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from pydantic import Field
from pydantic.config import JsonDict

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.adapters.hrrr import Hrrr
from ontheclock.alerts_push import kept_messages
from ontheclock.alerts_push.store import PushStore
from ontheclock.api.advice_record import keep_after
from ontheclock.api.chance_line import chance_after
from ontheclock.api.espn_count import counted, espn_lined, espn_scorer
from ontheclock.api.listed import DEFENDER, listed_players, with_names
from ontheclock.api.meets import MeetsOut, meets_field, meets_of, with_meets
from ontheclock.api.moments import MomentOut, moments_of
from ontheclock.api.need import espn_games, needed, sleeper_games
from ontheclock.api.over_roster import OverRosterOut, over_roster_out
from ontheclock.api.security import Caller, limit_client, require_token
from ontheclock.api.stat_lines import lined
from ontheclock.api.trades import EspnId, SleeperId, SleeperUser
from ontheclock.api.waivers import (
    _caller_key,
    counted_if_less,
    current_league,
    espn_notes,
    get_espn_store_of,
    get_game_lines,
    get_waivers,
    league_place,
    news_notes,
    no_espn_read,
)
from ontheclock.domain.models import DomainModel
from ontheclock.features import GAME_CLOCK, STAND_IN, Features, feature_on
from ontheclock.league_copies import Kind, restored
from ontheclock.lineups.advice import (
    DEFENDER_SEATS,
    Advice,
    Swap,
    advise,
    doesnt_rate_defenders,
    out_defenders,
    set_seats,
)
from ontheclock.lineups.around import TeamScore, around_league
from ontheclock.lineups.espn import get_lineup_store_of
from ontheclock.lineups.espn_count import Count
from ontheclock.lineups.game_clock import GAME_MINUTES, Clock, GameClock, minutes_left
from ontheclock.lineups.game_ends import as_told
from ontheclock.lineups.league import MAX_PLAYERS_SHOWN, LineupWeek
from ontheclock.lineups.live import live_week
from ontheclock.lineups.moments import Stats
from ontheclock.lineups.odds import Spread, player_spread, spread_range
from ontheclock.lineups.playoffs import with_espn_playoffs
from ontheclock.lineups.rain import PLACES, rained
from ontheclock.lineups.side_by_side import Side, of_team, side_by_side
from ontheclock.lineups.sleeper import LineupService
from ontheclock.lineups.subs import auto_subs
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.defenders import SITS_OUT
from ontheclock.waivers.matchup import GameLines, WeekLines
from ontheclock.waivers.resting import LAST_WEEK, settled_notes
from ontheclock.waivers.service import LeagueNotReadyError

OMITTED: JsonDict = {"x-omitted": True}
"""Marks a field the server leaves out of the answer (``exclude_if``): ``gen-api.mjs`` types it
as optional and never null, so a page test can't spell out ``null`` for a key that never comes."""

router = APIRouter(
    prefix="/api/v1",
    tags=["lineup"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
ADVICE_SECONDS = 30.0
"""The longest the advice may take before the client is told to try again."""
MAX_AT_ONCE = 2
CLOCK_READ = timedelta(minutes=5)
"""The oldest an ESPN read may be for a game clock to stand beside its points."""
CLOCK_WEEK = timedelta(days=7)
"""A week is being played until this long after its last kickoff."""


class PlayerGameOut(DomainModel):
    """His club's real game, to show: no number in the advice reads it."""

    opponent: str
    points: int
    """His club's score."""
    against: int
    state: Literal["on", "over"]
    time: str | None
    """While it is on: "Q3 4:12", "Half" or "OT 6:20"."""
    as_of: datetime
    """When the score was read."""


class DriveOut(DomainModel):
    """His club has the ball in the game being played."""

    red_zone: bool
    """It is inside the other side's 20."""
    as_of: datetime
    """When that was read."""


_SCORERS = frozenset({"QB", "RB", "WR", "TE", "K"})
"""Who is on the field with his club's ball; a defense never is."""


def drive_of(
    position: str | None,
    team: str | None,
    clocks: Mapping[str, Clock] | None,
    injury: str | None = None,
) -> DriveOut | None:
    clock = (clocks or {}).get(team or "")
    if clock is None or not clock.ball or position not in _SCORERS or injury in SITS_OUT:
        return None
    return DriveOut(red_zone=clock.red_zone, as_of=clock.as_of)


class LineupPlayerOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    injury: str | None
    projected: float
    low: float
    """1 in 10 weeks he scores less than this."""
    high: float
    """1 in 10 weeks he scores more than this."""
    counted: float | None = None
    """What the advice counts him for where that isn't ``projected``."""
    rain: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """Rain is forecast at his open-air game, so ``counted`` is lower (docs/LINEUP.md)."""
    locked: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """His game has started, so he can't be moved."""
    scored: float | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """What he has scored; ``projected`` and the range then are for his final score."""
    before: float | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """His projection before his game; left out, like ``scored``, until his game counts."""
    kickoff: datetime | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """When his game starts and he can no longer be moved; left out once it has, and when
    the week's schedule isn't known."""
    unrated: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """A defender we have no numbers for: ``projected`` is only what he has scored so far,
    and there is no range."""
    finished: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """``unrated`` only: his club's game is over (the others' ranges say that)."""
    game: PlayerGameOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Once his game has started, and only while the score could be read just now."""
    line: str | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """What he has done in his game, in words ("6 rec, 84 yds, 1 TD"); a Sleeper league's
    player with points, while the week's stats can be read
    (:mod:`ontheclock.lineups.stat_lines`)."""
    drive: DriveOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Set while his club has the ball."""
    meets: MeetsOut | None = meets_field()
    """Whom he plays in the week shown."""
    taxi: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """In ``reserve``: on the taxi squad, not injured reserve."""


class LineupMoveOut(DomainModel):
    player: LineupPlayerOut
    slot: str


class LineupSwapOut(DomainModel):
    start: LineupPlayerOut | None
    sit: LineupPlayerOut | None
    points_change: float
    odds_change: float | None
    """Change in the chance to win (in a guillotine league, to survive the week);
    0.01 is one point. ``None`` without odds."""
    moves: list[LineupMoveOut]
    """Starters who must change slot to make room."""


class LineupHoleOut(DomainModel):
    slot: str
    player: LineupPlayerOut | None
    reason: str
    fix: LineupSwapOut | None
    on_bye: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """His club is known to be on its bye this week, so a locked drop doesn't hold him."""


def _on_bye(week: LineupWeek, player_id: str | None) -> bool:
    known = week.players.get(player_id or "") or week.defenders.get(player_id or "")
    return known is not None and known.bye_week == week.week


class LineupUpsideOut(DomainModel):
    swap: LineupSwapOut
    kind: Literal["more upside", "safer"]


class LineupSeatOut(DomainModel):
    slot: str
    player: LineupPlayerOut | None


class LineupRiskOut(DomainModel):
    team: str
    chance_out: float
    """Chance this team has the week's lowest score."""
    mine: bool
    team_id: str
    points: float | None
    """Scored so far; ``None`` before the games, or when not known."""
    projected: float
    """The expected final score, the one the chance is worked out from."""
    left: int | None
    """Starters with some of their game still to come; ``None`` when not known for sure."""


class AutoSubOut(DomainModel):
    starter: LineupPlayerOut
    sub: LineupPlayerOut
    before: datetime
    """The starter's kickoff: name the sub in Sleeper's app before it."""


class LineupSurviveOut(DomainModel):
    """A guillotine league: the week's lowest score is out."""

    teams_left: int
    chance_set: float
    """Chance to survive with the lineup as set now."""
    chance_best: float
    """Chance to survive with the lineup below."""
    chance_if_they_fix: float | None
    """Chance with the lineup below if the other teams fill their holes."""
    teams: list[LineupRiskOut]
    """Every living team, highest risk first."""
    last_week: bool
    """This week decides the league."""


class LineupNameOut(DomainModel):
    """A player by name, as much as a line of text needs."""

    name: str
    position: str | None
    player_id: str | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    team: str | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    scored: float | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """What he has scored in this week's game; left out before it."""
    drive: DriveOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    reached: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Only for the one player left in the matchup: in how many of his ``games`` this season
    he scored what his side still needs (:mod:`ontheclock.lineups.need`)."""
    games: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )


class LineupLiveOut(DomainModel):
    """Where the week stands once games have started."""

    points: float
    opponent_points: float | None
    left: int
    """Players of the lineup below with some of their game left."""
    opponent_left: int | None
    left_names: list[LineupNameOut] | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The players ``left`` counts."""
    opponent_left_names: list[LineupNameOut] | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The players ``opponent_left`` counts; left out without that count."""
    minutes_left: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Minutes of play the players ``left`` counts still have between them, from the real
    game clocks: 60 for a game still to start. Left out when a clock isn't known."""
    opponent_minutes_left: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The same for ``opponent_left``."""
    counted_since: datetime | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """An ESPN league: the scores of games on since this read of ESPN are our own count
    from the week's live stats (:mod:`ontheclock.lineups.espn_count`). Left out when the
    scores are the platform's own."""
    rough: bool
    """A game is in progress, so the odds are rough."""
    unscored: bool = False
    """A starter's game began after the ESPN visit: its scores aren't counted."""
    ended: bool = False
    """A starter's game was on at the ESPN visit and is over now: its score stops mid-game."""
    known: bool = True
    """Some score in ``points`` is real."""
    as_of: datetime | None = None
    """With ``unscored``: when the scores were read."""


class TeamScoreOut(DomainModel):
    team_id: str
    name: str
    points: float | None
    left: int | None
    """Starters with some of their game left, where all of them are known."""
    projected: float | None = None
    """Where its score is headed, for a team in a game whose win odds can be told."""
    chance: float | None = None
    """Its chance to win that game, with the lineups as they are set."""
    last: LineupNameOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The one starter with some of his game left, for Sunday on the TV."""
    near: LineupNameOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """A starter of this team near the goal line, for Sunday on the TV."""


class LeagueGameOut(DomainModel):
    first: TeamScoreOut
    second: TeamScoreOut


class AroundOut(DomainModel):
    """The league's games this week: their scores once the first NFL game has kicked off,
    and their forecasts alone before it."""

    games: list[LeagueGameOut]
    """My game first, and I am its first side."""
    ranked: list[TeamScoreOut]
    """Teams whose opponent isn't known or who have none (guillotine), best score first."""
    idle: list[str]
    """Names of the teams without a game this week."""
    as_of: datetime | None = None
    """ESPN: when the scores were read."""
    before: bool = False
    """No game of the week has kicked off: ``games`` hold forecasts and no scores."""


AVERAGED_NOTE = "This week: average of Sleeper's and ESPN's projections."


def _doubt_notes(week: LineupWeek) -> list[str]:
    """A line for each of my Questionable players ESPN has at 0 whom Sleeper projects
    (issue #932): counted at the Questionable share of Sleeper's number until the
    inactive list is out, so the two numbers are in view."""
    return [
        f"{p.name}: Questionable, ESPN projects 0, Sleeper {p.sleeper_number:.1f}. "
        f"Counted at {p.share:.0%} of Sleeper's number until the inactives are out."
        for pid in week.mine.active
        if (p := week.players.get(pid)) is not None
        and p.status == "questionable"
        and p.sleeper_number
    ]


class LineupPlayoffsOut(DomainModel):
    round: str
    """``quarterfinals``, ``semifinals``, ``final`` or ``round N``."""
    state: Literal["in", "bye", "out"]
    last_week: bool
    """The league's final is this week."""


class LineupKnockedOut(DomainModel):
    """My team is out of a guillotine league."""

    week: int | None
    """The week it went out; ``None`` when the platform didn't say."""


class LineupOut(DomainModel):
    week: int
    team: str
    opponent: str | None
    team_id: str = Field(default="", exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    opponent_id: str = Field(default="", exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """The platform's team numbers, so each team wears the same disc on every page."""
    no_odds: str | None
    notes: list[str]
    missed_alert_at: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """When an alert that no phone took was last composed, if that was lately."""
    starters_known: bool
    odds_set: float | None
    """Chance to win with the lineup as set now."""
    odds_best: float | None
    """Chance to win with the lineup below."""
    odds_if_they_fix: float | None
    """Chance with the lineup below if the opponent fills their holes."""
    points_set: float
    points_best: float
    opponent_points: float | None
    holes: list[LineupHoleOut]
    changes: list[LineupSwapOut]
    over_roster: OverRosterOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The team holds too many players: do this first."""
    upside: LineupUpsideOut | None
    close_calls: list[LineupSwapOut]
    best: list[LineupSeatOut]
    set_seats: list[LineupSeatOut] = Field(
        default_factory=list, exclude_if=lambda v: not v, json_schema_extra=OMITTED
    )
    """My lineup as it is set, when it isn't ``best``. The two can differ by a swap too
    small to be in ``changes``."""
    bench: list[LineupPlayerOut] = Field(
        default_factory=list, exclude_if=lambda v: not v, json_schema_extra=OMITTED
    )
    """Everyone who could start and isn't in ``best``, most points first."""
    reserve: list[LineupPlayerOut] = Field(
        default_factory=list, exclude_if=lambda v: not v, json_schema_extra=OMITTED
    )
    """My injured reserve and taxi squad, most points first."""
    best_ball: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """A best ball league: the platform counts the best lineup, so none is ever "set"."""
    fine: bool
    """The set lineup is worth keeping: the best one adds too few points to act on."""
    projections_at: datetime | None
    weekly_source: str = "sleeper"
    """As for waiver advice: where this week's numbers came from."""
    survive: LineupSurviveOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Guillotine leagues with my team still in; left out of every other answer."""
    knocked_out: LineupKnockedOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Guillotine leagues with my team out; left out of every other answer."""
    live: LineupLiveOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Once games have started and their scores are counted."""
    auto_subs: list[AutoSubOut] = Field(
        default_factory=list, exclude_if=lambda v: not v, json_schema_extra=OMITTED
    )
    """Sleeper leagues with auto-subs on: whom to name for a Questionable starter; left out
    when there is no one to name and in every other league."""
    around: AroundOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The league's other scores; left out before the week's first kickoff."""
    rain_pending: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """The rain forecast was still being read, so this answer has no rain in it; ask again
    in a few seconds."""
    playoffs: LineupPlayoffsOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """From the league's first playoff week, when its bracket says where this team stands."""


"""What a player who isn't in the week's players is called in a defender seat, and on the
bench of a league whose defenders we don't rate."""


def player_out(
    week: LineupWeek,
    player_id: str | None,
    kickoffs: Mapping[str, datetime] | None = None,
    slot: str | None = None,
    clocks: Mapping[str, Clock] | None = None,
    drives: Mapping[str, Clock] | None = None,
) -> LineupPlayerOut | None:
    """``slot``: the seat he is in, where he has one."""
    if player_id is None:
        return None
    known = week.players.get(player_id)
    if known is None:
        # A defender we don't rate has no name here, only his points. Before his game (and
        # for one who has none yet) the platform says 0, which isn't a score to show.
        so_far = 0.0 if week.live is None else round(week.live.points.get(player_id, 0.0), 2)
        defends = doesnt_rate_defenders(week) if slot is None else slot in DEFENDER_SEATS
        # Where Sleeper says who he is (:attr:`LineupWeek.defenders`), so are his club, his
        # status and his game, and from kickoff on a 0 is his score.
        who = week.defenders.get(player_id) if defends else None
        team = None if who is None else who.team
        live = week.live
        begun = team is not None and live is not None and player_id in live.share
        return LineupPlayerOut(
            player_id=player_id,
            name=(DEFENDER if defends else player_id) if who is None else who.name,
            unrated=defends,
            locked=week.live is not None and player_id in week.live.started,
            position=None if who is None else who.position, team=team,
            injury=None if who is None else who.injury,
            finished=defends and live is not None and player_id in live.finished,
            kickoff=None if team is None else (kickoffs or {}).get(team),
            projected=round(so_far, 1), low=round(so_far, 1), high=round(so_far, 1),
            scored=so_far if begun else so_far or None,
        )  # fmt: skip
    points = 0.0 if known.chance == 0.0 else max(known.this_week, 0.0)
    spread = player_spread(known.position, points)
    live, scored, before = week.live, None, None
    if live is not None and (share := live.share.get(player_id)) is not None:
        scored = live.points.get(player_id, 0.0)
        before = round(points, 1)
        spread = Spread(spread.mean * share, spread.variance * share)
        points = spread.mean
    low, high = spread_range(known.position, spread)
    if scored is not None:
        points, low, high = points + scored, low + scored, high + scored
    elif known.plays < 0.9:  # more than 1 week in 10 he doesn't play
        low = 0.0
    return LineupPlayerOut(
        player_id=player_id,
        name=known.name,
        position=None if known.position is None else known.position.value,
        team=known.team,
        injury=known.injury,
        projected=round(points, 1),
        low=round(low, 1),
        high=round(high, 1),
        counted=None if scored is not None else counted_if_less(known),
        rain=known.rain and scored is None,
        locked=live is not None and player_id in live.started,
        scored=None if scored is None else round(scored, 2),
        before=before,
        kickoff=None if known.team is None else (kickoffs or {}).get(known.team),
        drive=drive_of(
            None if known.position is None else known.position.value,
            known.team,
            drives,
            known.injury,
        ),
        game=game_out(
            (clocks or {}).get(known.team or ""),
            scored is not None or (live is not None and player_id in live.started),
        ),
    )


def game_out(clock: Clock | None, started: bool) -> PlayerGameOut | None:
    if clock is None or not started:
        return None
    fields = asdict(clock)
    # Who has the ball goes beside the score, not in it (:class:`DriveOut`): it is shown
    # where an older read's score is not.
    del fields["ball"], fields["red_zone"]
    return PlayerGameOut(**fields)


def side_minutes(
    players: Sequence[LineupPlayerOut | None], clocks: Mapping[str, Clock]
) -> int | None:
    """Minutes of play left between ``players``, who all have some of their game left: 60
    for a game still to start, else what its real clock says. ``None`` when one of them is
    unknown or has a game on with no clock read: a total that leaves him out would be wrong."""
    total = 0.0
    for player in players:
        if player is None:
            return None
        clock = clocks.get(player.team or "")
        left = (
            GAME_MINUTES
            if player.kickoff is not None
            else None
            if clock is None
            else minutes_left(clock)
        )
        if left is None:
            return None
        total += left
    return round(total)


def unseated(
    week: LineupWeek,
    best: Sequence[tuple[str, str | None]],
    player: Callable[[str], LineupPlayerOut | None],
) -> tuple[list[LineupPlayerOut], list[LineupPlayerOut]]:
    """My bench and my reserve: everyone on the team who has no seat in ``best``, once,
    most points first. Nothing for a team that is out, which has no seats either."""
    if week.out:
        return [], []
    mine = week.mine
    taken = {p for _, p in best if p is not None}
    taxi = set(mine.taxi)

    def rows(ids: Sequence[str]) -> list[LineupPlayerOut]:
        left = sorted(set(ids) - taken)[:MAX_PLAYERS_SHOWN]
        taken.update(left)
        found = [row for i in left if (row := player(i)) is not None]
        return sorted(found, key=lambda row: (-row.projected, row.player_id))

    bench = rows(mine.active)
    reserve = [
        row.model_copy(update={"taxi": True}) if row.player_id in taxi else row
        for row in rows([*mine.ir, *mine.taxi])
    ]
    return bench, reserve


def lineup_out(
    week: LineupWeek,
    kickoffs: Mapping[str, datetime] | None = None,
    clocks: Mapping[str, Clock] | None = None,
    drives: Mapping[str, Clock] | None = None,
) -> LineupOut:
    """``kickoffs``: the games still to start, by NFL team. ``clocks``: the real games'
    scores, by NFL team (:mod:`ontheclock.lineups.game_clock`)."""
    advice: Advice = advise(week)

    player = partial(player_out, week, kickoffs=kickoffs, clocks=clocks, drives=drives)

    def odds(value: float | None) -> float | None:
        return None if value is None else round(value, 4)

    def swap(s: Swap) -> LineupSwapOut:
        return LineupSwapOut(
            start=player(s.start),
            sit=player(s.sit),
            points_change=round(s.points, 1),
            odds_change=odds(s.odds),
            moves=[
                LineupMoveOut(player=moved, slot=slot)
                for p, slot in s.moves
                if (moved := player(p)) is not None
            ],
        )

    upside = None
    if advice.upside is not None:
        kind: Literal["more upside", "safer"] = (
            "safer" if advice.upside.kind == "safer" else "more upside"
        )
        upside = LineupUpsideOut(swap=swap(advice.upside.swap), kind=kind)
    survive = None
    if advice.survive is not None:
        found = advice.survive
        survive = LineupSurviveOut(
            teams_left=found.teams_left,
            chance_set=round(found.chance_set, 4),
            chance_best=round(found.chance_best, 4),
            chance_if_they_fix=odds(found.chance_if_they_fix),
            teams=[
                LineupRiskOut(
                    team=r.team,
                    chance_out=round(r.chance_out, 4),
                    mine=r.mine,
                    team_id=r.team_id,
                    points=None if r.points is None else round(r.points, 2),
                    projected=round(r.projected, 1),
                    left=r.left,
                )
                for r in found.teams
            ],
            last_week=found.last_week,
        )
    board = None
    if advice.scoreboard is not None:
        at = advice.scoreboard

        def names(ids: tuple[str, ...]) -> list[LineupNameOut]:
            found = (player(p) for p in ids)
            return [
                LineupNameOut(
                    name=p.name,
                    position=p.position,
                    player_id=p.player_id,
                    team=p.team,
                    scored=p.scored,
                    drive=p.drive,
                )
                for p in found
                if p
            ]

        board = LineupLiveOut(
            points=round(at.points, 2),
            opponent_points=(None if at.opponent_points is None else round(at.opponent_points, 2)),
            left=at.left,
            opponent_left=at.opponent_left,
            left_names=names(at.left_ids),
            opponent_left_names=None if at.opponent_left is None else names(at.opponent_left_ids),
            minutes_left=side_minutes([player(p) for p in at.left_ids], clocks or {}),
            opponent_minutes_left=None
            if at.opponent_left is None
            else side_minutes([player(p) for p in at.opponent_left_ids], clocks or {}),
            rough=at.rough,
            unscored=at.unscored,
            ended=at.ended,
            known=at.known,
            as_of=at.as_of,
        )
    pairs = []
    for pair in auto_subs(week, advice.after, kickoffs or {}):
        starter, sub = player(pair.starter), player(pair.sub)
        if starter is not None and sub is not None:
            pairs.append(AutoSubOut(starter=starter, sub=sub, before=pair.before))
    held = set_seats(week) or []
    if {p for _, p in held} == {p for _, p in advice.best}:
        held = []
    bench, reserve = unseated(week, advice.best, player)
    return LineupOut(
        over_roster=over_roster_out(week.over),
        auto_subs=pairs,
        live=board,
        survive=survive,
        knocked_out=LineupKnockedOut(week=week.out_week) if week.out else None,
        week=week.week,
        team=week.mine.label,
        opponent=None if week.opponent is None else week.opponent.label,
        team_id=week.mine.team_id,
        opponent_id="" if week.opponent is None else week.opponent.team_id,
        no_odds=week.no_odds,
        notes=[
            *advice.notes,
            *([AVERAGED_NOTE] if week.averaged else []),
            *_doubt_notes(week),
        ],
        starters_known=advice.starters_known,
        odds_set=odds(advice.odds_set),
        odds_best=odds(advice.odds_best),
        odds_if_they_fix=odds(advice.odds_if_they_fix),
        points_set=round(advice.points_set, 1),
        points_best=round(advice.points_best, 1),
        opponent_points=(
            None if advice.opponent_points is None else round(advice.opponent_points, 1)
        ),
        holes=[
            LineupHoleOut(
                slot=h.slot,
                player=player(h.player),
                reason=h.reason,
                on_bye=_on_bye(week, h.player),
                fix=None if h.fix is None else swap(h.fix),
            )
            for h in advice.holes
        ]
        + [
            LineupHoleOut(
                slot=slot,
                player=player(player_id),
                reason=reason,
                on_bye=_on_bye(week, player_id),
                fix=None,
            )
            for slot, player_id, reason in out_defenders(week)
        ],
        changes=[swap(s) for s in advice.changes],
        upside=upside,
        close_calls=[swap(s) for s in advice.close_calls],
        best=[LineupSeatOut(slot=slot, player=player(p, slot=slot)) for slot, p in advice.best],
        set_seats=[LineupSeatOut(slot=slot, player=player(p, slot=slot)) for slot, p in held],
        fine=advice.fine and not out_defenders(week),
        bench=bench,
        reserve=reserve,
        best_ball=week.best_ball,
        projections_at=week.projections_at,
        weekly_source=week.weekly_source,
        rain_pending=week.rain_pending,
        playoffs=None
        if week.playoffs is None
        else LineupPlayoffsOut(
            round=week.playoffs.round,
            state=week.playoffs.state,
            last_week=week.playoffs.last_week,
        ),
    )


class MatchupSideOut(DomainModel):
    name: str
    team_id: str
    shown: Literal["set", "best", "assumed"]
    """``set``: the lineup the team has set. ``best``: a best ball league, where the best one
    counts by itself. ``assumed``: the set one wasn't sent, so this is the best."""
    projected: float
    scored: float | None
    """Points so far; ``None`` before the first kickoff, or without scores."""
    bench: list[LineupPlayerOut]


class MatchupSeatOut(DomainModel):
    slot: str
    mine: LineupPlayerOut | None
    theirs: LineupPlayerOut | None


class MatchupOut(DomainModel):
    """Both lineups of this week's matchup, slot by slot."""

    week: int
    mine: MatchupSideOut
    theirs: MatchupSideOut
    seats: list[MatchupSeatOut]
    current: bool
    """The scores are as of now, not of an older ESPN read."""
    moments: list[MomentOut] | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """My own game, once somebody has points: what just changed for a starter, newest
    first. An ESPN league only where its scores are our running count."""
    moments_since: datetime | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Since when changes have been watched for."""


NO_MATCHUP = "There is no opponent to compare lineups with this week."


def matchup_out(
    week: LineupWeek,
    kickoffs: Mapping[str, datetime] | None = None,
    drives: Mapping[str, Clock] | None = None,
) -> MatchupOut | None:
    """``kickoffs`` as in :func:`lineup_out`; ``None`` without an opponent."""
    sides = side_by_side(week)
    if sides is None:
        return None
    player = partial(player_out, week, kickoffs=kickoffs, drives=drives)

    def side(s: Side) -> MatchupSideOut:
        return MatchupSideOut(
            name=s.team.label,
            team_id=s.team.team_id,
            shown=s.shown,
            projected=round(s.projected, 1),
            scored=None if s.scored is None else round(s.scored, 2),
            bench=[p for i in s.bench if (p := player(i)) is not None],
        )

    live = week.live
    return MatchupOut(
        week=week.week,
        mine=side(sides.mine),
        theirs=side(sides.theirs),
        seats=[
            MatchupSeatOut(
                slot=slot, mine=player(mine, slot=slot), theirs=player(theirs, slot=slot)
            )
            for slot, mine, theirs in zip(
                sides.slots, sides.mine.seats, sides.theirs.seats, strict=True
            )
        ],
        current=live is None or not (live.unscored or live.ended),
    )


def hrrr_of(app: FastAPI) -> Hrrr | None:
    """The shared forecast read; ``None`` when the rain rule is switched off (``rain``)."""
    if not getattr(getattr(app.state, "settings", None), "rain", True):
        return None
    forecast: Hrrr | None = getattr(app.state, "hrrr", None)
    if forecast is None:
        forecast = Hrrr(PLACES)
        app.state.hrrr = forecast
    return forecast


def game_clock_of(app: FastAPI) -> GameClock:
    clock: GameClock | None = getattr(app.state, "game_clock", None)
    if clock is None:
        # The client is looked up at each read, as for the game lines.
        async def feed(season: int, week: int) -> object:
            return await app.state.sleeper_client.get_raw_scores(season, week)

        clock = GameClock(feed)
        app.state.game_clock = clock
    return clock


def _being_played(games: WeekLines | None, now: datetime) -> bool:
    return games is not None and any(
        now - CLOCK_WEEK < game.kickoff <= now for game in games.games.values()
    )


async def games_told(
    app: FastAPI, games: WeekLines | None, week: LineupWeek, now: datetime
) -> WeekLines | None:
    """``games`` for judging what is left of each, by what the scores feed says of it."""
    if not _being_played(games, now):
        return games
    told = await game_clock_of(app).told(week.season, week.week)
    return as_told(games, told, now, week.scored_at)


async def shown_clocks(
    request: Request, season: int, week: int, read_at: datetime | None, now: datetime
) -> dict[str, Clock]:
    """The real scores to show, by NFL team. ``read_at``: when the points beside them were
    read (``None``: just now). An ESPN read older than :data:`CLOCK_READ` shows no game
    still on: its points are from an earlier moment. The game clock is read for the week
    being played: one whose schedule is here and in which a game has kicked off."""
    if not feature_on(request, GAME_CLOCK):
        return {}
    if not _being_played(await get_game_lines(request).week(season, week), now):
        return {}
    clocks = await game_clock_of(request.app).week(season, week)
    if read_at is None or now - read_at <= CLOCK_READ:
        return clocks
    return {team: clock for team, clock in clocks.items() if clock.state == "over"}


async def _drives(request: Request, week: LineupWeek, now: datetime) -> dict[str, Clock]:
    """Who has the ball now. Its own, newer read than the points beside it is fine: an ESPN
    league's older scores don't make this older."""
    live = week.live
    if live is None or not (live.started or live.share):
        return {}
    return await shown_clocks(request, week.season, week.week, None, now)


async def _clocks(request: Request, week: LineupWeek, now: datetime) -> dict[str, Clock]:
    """:func:`shown_clocks`, asked for only once a player's game has started."""
    live = week.live
    if live is None or not (live.started or live.share):
        return {}
    return await shown_clocks(request, week.season, week.week, week.scored_at, now)


def _slot(app: FastAPI) -> asyncio.Semaphore:
    slot: asyncio.Semaphore | None = getattr(app.state, "lineup_slot", None)
    if slot is None:
        slot = asyncio.Semaphore(MAX_AT_ONCE)
        app.state.lineup_slot = slot
    return slot


def _only(names: list[LineupNameOut] | None) -> LineupNameOut | None:
    return names[0] if names is not None and len(names) == 1 else None


def _named(week: LineupWeek, player_id: str | None) -> LineupNameOut | None:
    player = None if player_id is None else week.players.get(player_id)
    if player is None:
        return None
    position = None if player.position is None else player.position.value
    return LineupNameOut(name=player.name, position=position, player_id=player_id, team=player.team)


def _near(
    week: LineupWeek, starters: Sequence[str], drives: Mapping[str, Clock]
) -> LineupNameOut | None:
    """The first of ``starters`` with the ball inside the 20."""
    for player_id in starters:
        player = week.players.get(player_id)
        if player is None:
            continue
        position = None if player.position is None else player.position.value
        drive = drive_of(position, player.team, drives, player.injury)
        name = _named(week, player_id)
        if drive is not None and drive.red_zone and name is not None:
            return name.model_copy(update={"drive": drive})
    return None


def around_out(
    week: LineupWeek,
    games: WeekLines | None,
    now: datetime,
    out: LineupOut,
    drives: Mapping[str, Clock] | None = None,
) -> AroundOut | None:
    found = around_league(week, games, now)
    if found is None:
        return None
    live = out.live
    listed = week.around
    teams = [] if listed is None else [*(t for two in listed.games for t in two), *listed.ranked]
    starters = {t.team_id: t.starters or () for t in teams}

    def side(team: TeamScore) -> TeamScoreOut:
        return TeamScoreOut(
            team_id=team.team_id, name=team.name, points=team.points, left=team.left,
            projected=team.projected, chance=team.chance, last=_named(week, team.last),
            near=_near(week, starters.get(team.team_id, ()), drives or {}),
        )  # fmt: skip

    pairs = [LeagueGameOut(first=side(a), second=side(b)) for a, b in found.games]
    if live is not None and live.known and pairs and pairs[0].first.team_id == week.mine.team_id:
        # My own game says what the matchup card above it says.
        ours, theirs = pairs[0].first, pairs[0].second
        pairs[0] = LeagueGameOut(
            first=ours.model_copy(
                update={
                    "points": live.points,
                    "left": live.left,
                    "last": _only(live.left_names),
                }
            ),
            second=theirs.model_copy(
                update={
                    "points": live.opponent_points,
                    "left": live.opponent_left,
                    "last": _only(live.opponent_left_names),
                }
            ),
        )
    if pairs and pairs[0].first.team_id == week.mine.team_id:
        # Its forecast is the matchup card's too, or none where that card has no odds.
        ours, theirs = pairs[0].first, pairs[0].second
        odds = out.odds_set if out.opponent_points is not None else None
        told = {"projected": None, "chance": None}
        pairs[0] = LeagueGameOut(
            first=ours.model_copy(
                update=told if odds is None else {"projected": out.points_set, "chance": odds}
            ),
            second=theirs.model_copy(
                update=told
                if odds is None
                else {"projected": out.opponent_points, "chance": round(1.0 - odds, 4)}
            ),
        )
    return AroundOut(
        games=pairs, ranked=[side(t) for t in found.ranked], idle=list(found.idle),
        as_of=found.as_of, before=found.before,
    )  # fmt: skip


async def _rested(out: LineupOut, week: LineupWeek, lines: GameLines) -> LineupOut:
    """In week 18, a note for each of my players' clubs whose seed is settled."""
    if week.week != LAST_WEEK or week.out:
        return out
    clubs = await lines.settled_clubs(week.season)
    if clubs is None:
        return out
    teams = {known.team for p in week.mine.active if (known := week.players.get(p))}
    return out.model_copy(update={"notes": [*out.notes, *settled_notes(clubs, teams)]})


@dataclass(frozen=True)
class _Now:
    """A league's week with what this week's games say at this moment."""

    week: LineupWeek
    lines: GameLines
    ahead: Mapping[str, datetime]
    """The games still to start, by NFL team."""
    games: WeekLines | None
    """For judging what is left of each game; its times are not for showing."""
    at: datetime


async def _now(request: Request, week: LineupWeek) -> _Now:
    lines = get_game_lines(request)
    games, now = await lines.week(week.season, week.week), lines.now()
    told = await games_told(request.app, games, week, now)
    week = live_week(week, told, now)
    week = await rained(week, games, hrrr_of(request.app), now)
    # Times as they are listed. A postponed game's old one is not to be shown.
    off = () if told is None else [t for t, g in told.games.items() if g.postponed]
    listed = {} if games is None else games.games
    ahead = {t: g.kickoff for t, g in listed.items() if g.kickoff > now and t not in off}
    return _Now(week, lines, ahead, told, now)


async def _worked_out[T](app: FastAPI, work: Callable[[], T]) -> T:
    """``work`` in a thread, a few at once and never for longer than the advice may take."""
    async with _slot(app):
        try:
            return await asyncio.wait_for(asyncio.to_thread(work), ADVICE_SECONDS)
        except TimeoutError as exc:
            raise HTTPException(status_code=503, detail="The advice took too long") from exc


async def _answer(
    request: Request, week: LineupWeek, listed: Mapping[str, SleeperPlayer]
) -> LineupOut:
    """``listed``: who names a player the week has only by his number. Sleeper's list for a
    Sleeper league, nobody for ESPN, whose numbers are other people's there."""
    now = await _now(request, week)
    clocks = await _clocks(request, now.week, now.lines.now())
    drives = await _drives(request, now.week, now.lines.now())
    out = await _worked_out(
        request.app, partial(lineup_out, now.week, now.ahead, clocks, drives=drives)
    )
    out = out.model_copy(update={"around": around_out(now.week, now.games, now.at, out, drives)})
    out = with_names(out, listed)
    out = with_meets(out, meets_of(now.games))
    return await _rested(out, now.week, now.lines)


async def _missed(request: Request, out: LineupOut) -> LineupOut:
    """``out`` saying an alert didn't reach a phone, when one didn't."""
    caller = getattr(request.state, "caller", None)
    store: PushStore | None = getattr(request.app.state, "alerts_store", None)
    if store is None or not isinstance(caller, Caller) or caller.account is None:
        return out
    at = await asyncio.to_thread(kept_messages.missed_at, store, caller.account.id, time.time())
    return out if at is None else out.model_copy(update={"missed_alert_at": at})


OtherTeam = Annotated[str | None, Query(pattern=r"^[0-9]{1,4}$")]
"""Another team of the league, by its number: the answer is that team's game."""
NO_SUCH_TEAM = "That team isn't in this league."


def _game_of(week: LineupWeek, team: str | None) -> LineupWeek:
    found = week if team is None else of_team(week, team)
    if found is None:
        raise HTTPException(status_code=404, detail=NO_SUCH_TEAM)
    return found


async def _matchup(
    request: Request, week: LineupWeek, listed: Mapping[str, SleeperPlayer]
) -> MatchupOut:
    now = await _now(request, week)
    drives = await _drives(request, now.week, now.lines.now())
    out = await _worked_out(request.app, partial(matchup_out, now.week, now.ahead, drives=drives))
    if out is None:
        raise HTTPException(status_code=409, detail=NO_MATCHUP)
    return with_meets(with_names(out, listed), meets_of(now.games))


async def _with_moments(
    request: Request, out: MatchupOut, week: LineupWeek, count: Count | None = None
) -> MatchupOut:
    """``out`` with "Just now". A Sleeper league scores by its own settings; an ESPN one
    only with our running count, and by the rules that count uses."""
    starters: dict[str, tuple[str, Literal["mine", "theirs"]]] = {}
    for seat in out.seats:
        for player, side in ((seat.mine, "mine"), (seat.theirs, "theirs")):
            if player is None:
                continue
            key = player.player_id if count is None else count.sleeper_ids.get(player.player_id)
            if key is not None:
                starters[key] = (player.player_id, cast(Literal["mine", "theirs"], side))
    score = _scorer(request, week, count, starters)
    if score is None:
        return out
    found = await moments_of(request, week.season, week.week, starters, score, out)
    if found is None:
        return out
    return out.model_copy(update={"moments": found[0], "moments_since": found[1]})


def _scorer(
    request: Request,
    week: LineupWeek,
    count: Count | None,
    starters: Mapping[str, tuple[str, str]],
) -> Callable[[str], Callable[[Stats], float]] | None:
    if count is None:
        scoring = week.scoring
        if not scoring:
            return None
        return lambda _: lambda stats: sum(scoring.get(k, 0.0) * v for k, v in stats.items())
    return espn_scorer(request, week, {k: v[0] for k, v in starters.items()})


def get_lineups(request: Request) -> LineupService:
    service: LineupService | None = getattr(request.app.state, "lineups", None)
    if service is None:
        service = LineupService(
            get_waivers(request), espn_for_all=request.app.state.settings.signup != "open"
        )
        request.app.state.lineups = service
    return service


def _is_operator(request: Request) -> bool:
    """Whether the caller is the server's operator (issue #1112): once sign-up is open,
    ESPN's number in Sleeper lineups is theirs alone."""
    caller = getattr(request.state, "caller", None)
    features: Features = request.app.state.features
    return isinstance(caller, Caller) and features.is_owner(caller.account)


async def _sleeper_week(
    request: Request, league_id: str, user: str, service: LineupService, fresh: bool = False
) -> LineupWeek:
    owner = feature_on(request, STAND_IN)
    try:
        return await asyncio.wait_for(
            service.week(league_id, user, owner=owner, operator=_is_operator(request), fresh=fresh),
            ADVICE_SECONDS,
        )
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LeagueNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except (PlatformUnavailableError, TimeoutError) as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


async def _espn_week(request: Request, league_id: str) -> LineupWeek:
    """The caller's own read of the league; nobody else's is looked at."""
    await current_league(request, league_id)  # today's injury news, or 409
    week = get_lineup_store_of(request.app).get(_caller_key(request), league_id)
    if week is None:
        raise await no_espn_read(request, league_id)
    return week


async def sleeper_advice(
    request: Request, league_id: str, user: str, service: LineupService, refresh: bool = False
) -> tuple[LineupWeek, LineupOut]:
    """The Lineup answer of a Sleeper-shaped league, with the week it was worked out from
    (Yahoo's leagues are answered the same way, and nothing of theirs is kept)."""
    week = await _sleeper_week(request, league_id, user, service, fresh=refresh)
    out = await _answer(request, week, listed_players(request.app))
    out = await _missed(request, await lined(request, out, week.season, week.week))
    notes = news_notes(service.waivers, week.season, week.week)
    if notes:
        out = out.model_copy(update={"notes": [*notes, *out.notes]})
    return week, out


async def espn_counted_points(
    request: Request, league_id: str, player_id: str, week: int
) -> float | None:
    """What the Lineup page counts for him in ``week`` where ESPN was last read before
    his game ended (:mod:`ontheclock.lineups.espn_count`), for the pages that show one
    player's points; ``None``: the read's own number stands."""
    caller = _caller_key(request)
    held = get_lineup_store_of(request.app).get(caller, league_id)
    if held is None or held.week != week:
        return None
    _, count = await counted(request, held, caller, league_id, get_game_lines(request))
    return None if count is None else count.points.get(player_id)


@router.get(
    "/sleeper/leagues/{league_id}/lineup",
    response_model=LineupOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.LINEUP)
async def sleeper_lineup(
    request: Request,
    league_id: SleeperId,
    user: SleeperUser,
    service: Annotated[LineupService, Depends(get_lineups)],
    background: BackgroundTasks,
    refresh: bool = False,
) -> LineupOut:
    week, out = await sleeper_advice(request, league_id, user, service, refresh)
    out = await needed(out, sleeper_games(get_waivers(request), league_id))
    keep_after(request, background, "sleeper", league_id, week, out, user)
    chance_after(request, background, "sleeper", league_id, week, out, user)
    return out


@router.get(
    "/sleeper/leagues/{league_id}/lineup/matchup",
    response_model=MatchupOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.LINEUP)
async def sleeper_matchup(
    request: Request,
    league_id: SleeperId,
    user: SleeperUser,
    service: Annotated[LineupService, Depends(get_lineups)],
    team: OtherTeam = None,
) -> MatchupOut:
    week = _game_of(await _sleeper_week(request, league_id, user, service), team)
    out = await _matchup(request, week, listed_players(request.app))
    out = await lined(request, out, week.season, week.week)
    return out if team is not None else await _with_moments(request, out, week)


@router.get(
    "/espn/leagues/{league_id}/lineup",
    response_model=LineupOut,
    dependencies=[restored(Kind.WAIVERS, Kind.HISTORY)],
)
@counts_as(Feature.LINEUP)
async def espn_lineup(
    request: Request, league_id: EspnId, background: BackgroundTasks
) -> LineupOut:
    await current_league(request, league_id)  # today's injury news, or 409
    caller = _caller_key(request)
    week = get_lineup_store_of(request.app).get(caller, league_id)
    if week is None:
        raise await no_espn_read(request, league_id)
    brackets = getattr(request.app.state, "espn_playoff_odds", None)
    if brackets is not None:
        week = with_espn_playoffs(week, brackets.get(caller, league_id))
    week, count = await counted(request, week, caller, league_id, get_game_lines(request))
    out = await _answer(request, week, {})
    if count is not None and out.live is not None:
        out = out.model_copy(
            update={"live": out.live.model_copy(update={"counted_since": count.since})}
        )
    out = await _missed(request, await espn_lined(request, out, week, count))
    out = await needed(out, espn_games(request, get_waivers(request), league_id))
    keep_after(request, background, "espn", league_id, week, out)
    chance_after(request, background, "espn", league_id, week, out)
    kept = get_espn_store_of(request.app).get(caller, league_id)
    notes = [] if kept is None else espn_notes(request.app, caller, kept)
    return out.model_copy(update={"notes": [*notes, *out.notes]}) if notes else out


@router.get(
    "/espn/leagues/{league_id}/lineup/matchup",
    response_model=MatchupOut,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.LINEUP)
async def espn_matchup(request: Request, league_id: EspnId, team: OtherTeam = None) -> MatchupOut:
    week = _game_of(await _espn_week(request, league_id), team)
    week, count = await counted(
        request, week, _caller_key(request), league_id, get_game_lines(request)
    )
    out = await espn_lined(request, await _matchup(request, week, {}), week, count)
    if team is not None or count is None:
        return out
    return await _with_moments(request, out, week, count)
