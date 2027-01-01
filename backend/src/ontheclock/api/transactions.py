"""The season transaction report card (docs/TRANSACTIONS.md). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/transactions``: a Sleeper league, read by
  the server.
* ``POST /api/v1/espn/leagues/{league_id}/transactions``: an ESPN league from the
  history the extension read with the person's login; the card is kept (in memory) so
  the League page can show it (``GET`` the same path).
"""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request
from pydantic import Field
from pydantic.config import JsonDict

from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.api import last_season, playoff_odds
from ontheclock.api.espn import _body, _parse
from ontheclock.api.league_names import own_team
from ontheclock.api.listed import listed_players
from ontheclock.api.look_back import history_is_current
from ontheclock.api.my_team import MyUser
from ontheclock.api.playoff_odds import (
    espn_champion,
    espn_report_and_inputs,
    get_champion_store_of,
    keep_espn_odds,
)
from ontheclock.api.powerrank import get_store_of as get_power_store_of
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_account, _caller_key, get_espn_news, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.keep_seconds import SEASON_OVER_SECONDS, WEEK_SECONDS
from ontheclock.league_copies import Apply, Copy, Kind, keep_copy, restored
from ontheclock.luck.compute import LuckTable, luck_of
from ontheclock.luck.injuries import InjuryBase
from ontheclock.playoffodds.champions import Titled
from ontheclock.playoffodds.espn_title import EspnTitleInputs
from ontheclock.playoffodds.service import OddsReport, OddsService
from ontheclock.powerrank.espn import weeks_from_espn
from ontheclock.powerrank.service import LeagueWeeks
from ontheclock.rewind.espn import EspnDraft, draft_of
from ontheclock.story.facts import story_of
from ontheclock.trades.store import get_trade_store_of
from ontheclock.trades.tendency import Event
from ontheclock.transactions.activity import UNKNOWN_PLAYER, Activity, espn_moves
from ontheclock.transactions.all_league import AllLeague, AllPlayer, all_league_of
from ontheclock.transactions.built import built_of
from ontheclock.transactions.draft import DraftCard, grade_draft
from ontheclock.transactions.espn import (
    EspnHistorySnapshot,
    espn_about,
    espn_by_record,
    espn_draft_names,
    espn_draft_picks,
    espn_finished_through,
    espn_input,
    espn_matchup_weeks,
    espn_other_positions,
    espn_schedule,
    espn_sleeper_ids,
    espn_story_schedule,
    espn_teams,
    kept_for_the_winter,
    last_week_in,
    league_last_week,
    league_name,
    regular_last_week,
    sent_team,
    team_names,
    tendency_events,
    without_later_weeks,
)
from ontheclock.transactions.espn_changes import ChangeStore, Read, next_read, read_of
from ontheclock.transactions.grade import Move, SeasonData, grade_season
from ontheclock.transactions.player_path import PlayerPath, paths_of
from ontheclock.transactions.regret import RegretCard, RegretPlayer, regret_of
from ontheclock.transactions.report import Card, CardPlayer, card_of, counted_trades
from ontheclock.transactions.season_gap import GapTeam, gap_of
from ontheclock.transactions.service import TransactionService, TransactionsNotReadyError
from ontheclock.transactions.store import CardStore
from ontheclock.transactions.whatif import DEFAULT_REGULAR_WEEKS, WhatIf, whatif_of
from ontheclock.usage.features import UPLOAD, Feature, counts_as, not_counted

router = APIRouter(
    prefix="/api/v1",
    tags=["transactions"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
MAX_HISTORY_BYTES = 1_500_000
BODY_SECONDS = 15.0
"""How long a client may take to send a history: the grading slot is held meanwhile."""


OMITTED_WHEN_OFF: JsonDict = {"x-omitted": True}
"""Marks a field left out of the answer for a league without the setting it describes, so
that such a league's answer does not change (``gen-api.mjs`` types it as optional)."""


class CardPlayerOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    """NFL team letters; None for a player no longer listed (and everyone on ESPN)."""


class CardSideOut(DomainModel):
    team: int
    gets: list[str]
    gives: list[str]
    gain: float
    """Starting-lineup points this side gained from the move over the weeks counted
    (negative: lost), against the same team had the move never happened."""
    weeks: int
    gets_players: list[CardPlayerOut]
    gives_players: list[CardPlayerOut]
    """The same players as gets and gives, with what a page needs to draw them."""
    first_week: int | None
    trail: list[float]
    """Running total of the gain after each week counted from first_week on (for the chart)."""
    trail_weeks: list[int]
    """The week of each trail value: a week not counted (team missing) is skipped."""


class CardMoveOut(DomainModel):
    kind: Literal["trade", "waiver", "free_agent"]
    week: int
    sides: list[CardSideOut]
    winner: int | None
    swing: float
    picks: int = Field(default=0, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF)
    """How many draft picks changed hands too (not in the points)."""
    money: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    """Waiver money changed hands too."""
    unrated: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    """Only players we don't rate changed teams (defenders): the trade has no grade."""
    left_out: list[str] = Field(
        default_factory=list, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    """Players we don't rate in a trade that also moved players we do: the trade has no
    winner and adds to no total."""


class CardTeamOut(DomainModel):
    team: int
    trades: float
    waivers: float
    total: float
    moves: int


class WhatIfSideOut(DomainModel):
    team: int
    gets: list[str]
    gives: list[str]


class WhatIfTradeOut(DomainModel):
    week: int
    sides: list[WhatIfSideOut]
    picks: int = Field(default=0, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF)
    """How many draft picks changed hands too."""
    money: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    """Waiver money changed hands too."""


class WhatIfGameOut(DomainModel):
    week: int
    home: int
    away: int
    home_score: float
    away_score: float


class WhatIfCellOut(DomainModel):
    """One team's week touched by trades. ``effects[mask]``: points added to the team's
    real score when the trades whose bit is set in ``mask`` (bit i is ``trades[i]``,
    an index into the what-if's trade list) are undone."""

    team: int
    week: int
    trades: list[int]
    effects: list[float]
    extra_trades: list[int] = Field(default_factory=list)
    """With more than five trades in play: the rest, each added on its own."""
    extra_effects: list[float] = Field(default_factory=list)
    """Points added for each extra trade switched off (same order as ``extra_trades``)."""


class WhatIfByeOut(DomainModel):
    week: int
    team: int
    score: float


class WhatIfMedianOut(DomainModel):
    """The league also plays the weekly median: in each of ``weeks``, every team gets a
    second result against the median of all teams' scores that week (the games'
    and the ``byes``')."""

    weeks: list[int]
    byes: list[WhatIfByeOut]


class WhatIfOut(DomainModel):
    """Everything the page needs to replay the head-to-head season with any set of the
    league's trades switched off, without asking again (docs/TRANSACTIONS.md)."""

    teams: list[int]
    trades: list[WhatIfTradeOut]
    games: list[WhatIfGameOut]
    cells: list[WhatIfCellOut]
    regular_weeks: int
    playoff_teams: int | None
    median: WhatIfMedianOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED_WHEN_OFF
    )

    @classmethod
    def of(cls, w: WhatIf, extras: Sequence[tuple[int, bool]] = ()) -> WhatIfOut:
        """``extras``: the draft picks and the waiver money of each trade, when known."""
        extras = extras or [(0, False)] * len(w.trades)
        return cls(
            teams=list(w.teams),
            trades=[
                WhatIfTradeOut(
                    week=t.week,
                    sides=[
                        WhatIfSideOut(team=s.team, gets=list(s.gets), gives=list(s.gives))
                        for s in t.sides
                    ],
                    picks=picks,
                    money=money,
                )
                for t, (picks, money) in zip(w.trades, extras, strict=True)
            ],
            games=[
                WhatIfGameOut(week=g.week, home=g.home, away=g.away,
                              home_score=g.home_score, away_score=g.away_score)
                for g in w.games
            ],
            cells=[
                WhatIfCellOut(team=c.team, week=c.week, trades=list(c.trades),
                              effects=list(c.effects), extra_trades=list(c.extra_trades),
                              extra_effects=list(c.extra_effects))
                for c in w.cells
            ],
            regular_weeks=w.regular_weeks,
            playoff_teams=w.playoff_teams,
            median=None
            if w.median is None
            else WhatIfMedianOut(
                weeks=list(w.median.weeks),
                byes=[
                    WhatIfByeOut(week=b.week, team=b.team, score=b.score) for b in w.median.byes
                ],
            ),
        )  # fmt: skip


class LuckTeamOut(DomainModel):
    team: int
    wins: int
    losses: int
    ties: int
    all_play_wins: int
    all_play_losses: int
    all_play_ties: int
    expected_wins: float
    luck: float
    """Real wins (a tie is half) minus expected wins; luckiest team first in the list."""
    points_for: float
    points_against: float
    by_week: list[float]
    """Cumulative luck after each week in :attr:`LuckOut.weeks`."""


class LuckOut(DomainModel):
    """Schedule luck: each team's real record against what its scores earn against every
    team every week (docs/LUCK.md)."""

    weeks: list[int]
    teams: list[LuckTeamOut]
    median_game: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    """The records and expected wins include a game against each week's median."""
    standings_differ: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    """Records, points and luck are the platform's standings, which its weekly scores
    don't add up to; ``byWeek`` is empty."""

    @classmethod
    def of(cls, table: LuckTable) -> LuckOut:
        return cls(
            weeks=list(table.weeks),
            median_game=table.median_game,
            standings_differ=table.standings_differ,
            teams=[
                LuckTeamOut(
                    team=t.team, wins=t.wins, losses=t.losses, ties=t.ties,
                    all_play_wins=t.all_play_wins, all_play_losses=t.all_play_losses,
                    all_play_ties=t.all_play_ties, expected_wins=t.expected_wins,
                    luck=t.luck, points_for=t.points_for, points_against=t.points_against,
                    by_week=list(t.by_week),
                )
                for t in table.teams
            ],
        )  # fmt: skip


class DropRegretOut(DomainModel):
    player: str
    points: float
    """Points he scored for other teams after being dropped."""


class ManagerProfileOut(DomainModel):
    team: int
    trades: int
    trade_net: float
    """Lineup points the team's trades added (negative: cost) over the weeks counted."""
    pickups: int
    pickup_hits: int
    """Waiver and free-agent adds that added lineup points."""
    hit_rate: float | None
    drop_regret: DropRegretOut | None
    lineup_efficiency: float | None
    """Points started over the best lineup the roster allowed; ``None`` if unknown."""
    bench_points: float
    """Points left on the bench against the best lineup."""
    weeks: int
    badges: list[str]


class RegretWeekOut(DomainModel):
    week: int
    actual: float
    best: float
    regret: float
    opponent: int | None
    lost_win: bool


class RegretManOut(CardPlayerOut):
    points: float
    """What he scored in the weeks this team started him."""
    starts: int


class AllPlayerOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    fantasy_team: int
    points: float
    weeks: int
    slot: str | None

    @classmethod
    def of(cls, player: AllPlayer) -> AllPlayerOut:
        return cls(**dataclasses.asdict(player))


class AllLeagueOut(DomainModel):
    first: list[AllPlayerOut]
    second: list[AllPlayerOut]
    pickup: AllPlayerOut | None
    benched: AllPlayerOut | None
    """The most points a team left one player on its bench."""
    weeks: int
    over: bool

    @classmethod
    def of(cls, found: AllLeague) -> AllLeagueOut:
        def one(player: AllPlayer | None) -> AllPlayerOut | None:
            return None if player is None else AllPlayerOut.of(player)

        return cls(
            first=[AllPlayerOut.of(p) for p in found.first],
            second=[AllPlayerOut.of(p) for p in found.second],
            pickup=one(found.pickup),
            benched=one(found.benched),
            weeks=found.weeks,
            over=found.over,
        )


class RegretTeamOut(DomainModel):
    team: int
    regret: float
    """Points left on the bench over the season."""
    actual: float
    best: float
    wins_lost: int
    weeks: list[RegretWeekOut]
    best_man: RegretManOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED_WHEN_OFF
    )


class RegretPlayerOut(CardPlayerOut):
    points: float


class RegretBlunderOut(DomainModel):
    team: int
    week: int
    regret: float
    benched: list[str]
    """Best-lineup players who sat, with their points."""
    started: list[str]
    """Started players who were not in the best lineup, with their points."""
    lost_win: bool
    benched_players: list[RegretPlayerOut] = Field(
        default_factory=list, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    started_players: list[RegretPlayerOut] = Field(
        default_factory=list, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    """The same players as benched and started, with what a page needs to draw them."""


class RegretOut(DomainModel):
    """Each team's real starting lineup against its best lineup in hindsight."""

    teams: list[RegretTeamOut]
    """Most points left on the bench first."""
    blunders: list[RegretBlunderOut]
    weeks: int
    opponents_known: bool
    """False when the schedule was not read: no lost wins are counted."""
    best_ball: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    """Sleeper best ball: the lineup sets itself, so there is no regret to show."""

    @classmethod
    def of(cls, r: RegretCard) -> RegretOut:
        return cls(
            teams=[
                RegretTeamOut(
                    team=t.team,
                    regret=round(t.regret, 1),
                    actual=round(t.actual, 1),
                    best=round(t.best, 1),
                    wins_lost=t.wins_lost,
                    best_man=None
                    if t.best_man is None
                    else RegretManOut(**dataclasses.asdict(t.best_man)),
                    weeks=[
                        RegretWeekOut(
                            week=w.week, actual=round(w.actual, 2), best=round(w.best, 2),
                            regret=round(w.regret, 1), opponent=w.opponent, lost_win=w.lost_win,
                        )
                        for w in t.weeks
                    ],
                )
                for t in r.teams
            ],
            blunders=[
                RegretBlunderOut(
                    team=b.team, week=b.week, regret=b.regret, benched=list(b.benched),
                    started=list(b.started), lost_win=b.lost_win,
                    benched_players=_regret_players(b.benched_players),
                    started_players=_regret_players(b.started_players),
                )
                for b in r.blunders
            ],
            weeks=r.weeks,
            opponents_known=r.opponents_known,
            best_ball=r.best_ball,
        )  # fmt: skip


def _regret_players(players: tuple[RegretPlayer, ...]) -> list[RegretPlayerOut]:
    return [
        RegretPlayerOut(
            player_id=p.player_id, name=p.name, position=p.position, team=p.team, points=p.points
        )
        for p in players
    ]


def _card_players(players: tuple[CardPlayer, ...]) -> list[CardPlayerOut]:
    return [
        CardPlayerOut(player_id=p.player_id, name=p.name, position=p.position, team=p.team)
        for p in players
    ]


class GapPlayerOut(DomainModel):
    name: str
    points: float


class GapTeamOut(DomainModel):
    """A team's best lineups (hindsight) by how each player came, and what it started."""

    team: int
    started: float
    could: dict[str, float]
    """Source (drafted, kept, added, traded, before) -> points."""
    best: dict[str, GapPlayerOut]

    @classmethod
    def of(cls, t: GapTeam) -> GapTeamOut:
        return cls(
            team=t.team,
            started=t.started,
            could=dict(t.could),
            best={k: GapPlayerOut(name=p.name, points=p.points) for k, p in t.best.items()},
        )


class TransactionCard(DomainModel):
    moves: list[CardMoveOut]
    """Biggest swing first."""
    teams: list[CardTeamOut]
    weeks_graded: int
    ungraded_trades: int = Field(
        default=0, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    """Completed trades with no grade: for draft picks or money only, or between three
    teams or more."""
    profiles: list[ManagerProfileOut] = Field(default_factory=list)
    team_names: dict[str, str] = Field(default_factory=dict)
    """Team number (as text) to the name the platform shows; missing = "Team N"."""
    trades_closed: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    """Trades are off or past their deadline: no page then says to find one."""
    read_at: datetime | None = None
    season: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED_WHEN_OFF
    )
    """The NFL season graded."""
    luck: LuckOut | None = None
    """Schedule luck of the regular season; absent when the schedule is not known."""
    whatif: WhatIfOut | None = None
    """The standings with and without each trade; absent when the league has no trades
    or its schedule is not known."""
    regret: RegretOut | None = None
    """Points each team left on its bench (the "Lineup regret" tab)."""
    all_league: AllLeagueOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED_WHEN_OFF
    )
    """The best starter at every spot this regular season (the "All-league team" page)."""
    gap: list[GapTeamOut] | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED_WHEN_OFF
    )
    """What each team could have started, by source (the Off-season tab's card)."""
    mine: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED_WHEN_OFF
    )
    """The asking person's team; left out when it isn't known. Never part of the kept card,
    which everyone in the league shares."""

    @classmethod
    def of(
        cls, card: Card, read_at: datetime | None = None, mine: int | None = None
    ) -> TransactionCard:
        return cls(
            moves=[
                CardMoveOut(
                    kind=m.kind.value,
                    week=m.week,
                    sides=[
                        CardSideOut(team=s.team, gets=list(s.gets), gives=list(s.gives),
                                    gain=s.gain, weeks=s.weeks,
                                    gets_players=_card_players(s.gets_players),
                                    gives_players=_card_players(s.gives_players),
                                    first_week=s.first_week, trail=list(s.trail),
                                    trail_weeks=list(s.trail_weeks))
                        for s in m.sides
                    ],
                    winner=m.winner,
                    swing=m.swing,
                    picks=m.picks,
                    unrated=m.unrated,
                    left_out=list(m.left_out),
                    money=m.money,
                )
                for m in card.moves
            ],
            teams=[
                CardTeamOut(team=t.team, trades=round(t.trades, 1), waivers=round(t.waivers, 1),
                            total=round(t.total, 1), moves=t.moves)
                for t in card.teams
            ],
            weeks_graded=card.weeks_graded,
            ungraded_trades=card.ungraded_trades,
            profiles=[
                ManagerProfileOut(
                    team=p.team, trades=p.trades, trade_net=p.trade_net, pickups=p.pickups,
                    pickup_hits=p.pickup_hits,
                    hit_rate=None if p.hit_rate is None else round(p.hit_rate, 3),
                    drop_regret=None if p.drop_regret is None else DropRegretOut(
                        player=p.drop_regret.player, points=p.drop_regret.points),
                    lineup_efficiency=None if p.lineup_efficiency is None
                    else round(p.lineup_efficiency, 3),
                    bench_points=p.bench_points, weeks=p.weeks, badges=list(p.badges),
                )
                for p in card.profiles
            ],
            trades_closed=card.trades_closed,
            team_names={str(k): v for k, v in card.team_names.items()},
            read_at=read_at,
            season=card.season,
            luck=None if card.luck is None else LuckOut.of(card.luck),
            whatif=None if card.whatif is None
            else WhatIfOut.of(card.whatif, card.whatif_extras),
            regret=None if card.regret is None else RegretOut.of(card.regret),
            all_league=None if card.all_league is None else AllLeagueOut.of(card.all_league),
            gap=None if card.gap is None else [GapTeamOut.of(t) for t in card.gap],
            mine=mine,
        )  # fmt: skip


def get_service(request: Request) -> TransactionService:
    return get_service_of(request.app)


def get_service_of(app: FastAPI) -> TransactionService:
    service: TransactionService | None = getattr(app.state, "transactions", None)
    if service is None:
        service = TransactionService(app.state.sleeper_client, listed=lambda: listed_players(app))
        app.state.transactions = service
    return service


HISTORIES_READ_AT_ONCE = 20


def _reading(app: FastAPI) -> set[str]:
    reading: set[str] | None = getattr(app.state, "history_reading", None)
    if reading is None:
        reading = app.state.history_reading = set()
    return reading


def grading_slot(app: FastAPI) -> asyncio.Semaphore:
    slot: asyncio.Semaphore | None = getattr(app.state, "grading_slot", None)
    if slot is None:
        slot = asyncio.Semaphore(1)
        app.state.grading_slot = slot
    return slot


def get_card_store_of(app: FastAPI) -> CardStore:
    store: CardStore | None = getattr(app.state, "espn_transactions", None)
    if store is None:
        store = CardStore()
        app.state.espn_transactions = store
    return store


def get_card_store(request: Request) -> CardStore:
    return get_card_store_of(request.app)


async def sleeper_team(odds: OddsService, card: Card, user: str | None) -> int | None:
    """The roster of ``user``, from the rosters the report card already read. The name is
    looked up once and kept, as for playoff odds; a failed lookup only leaves it out."""
    if not user:
        return None
    try:
        owner = await odds.user_id(user)
    except (UnexpectedPayloadError, PlatformUnavailableError):
        return None
    return None if owner is None else card.owners.get(owner)


@router.get(
    "/sleeper/leagues/{league_id}/transactions",
    response_model=TransactionCard,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.REPORT_CARDS)
async def sleeper_transactions(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[TransactionService, Depends(get_service)],
    odds: Annotated[OddsService, Depends(playoff_odds.get_service)],
    user: MyUser = None,
) -> TransactionCard:
    try:
        card = await service.report(league_id)
        return _marked(
            TransactionCard.of(card, datetime.now(UTC)), await sleeper_team(odds, card, user)
        )
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TransactionsNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


EspnLeagueId = Annotated[str, Path(pattern=r"^\d{1,12}$")]


def _closed(request: Request, league_id: str, card: TransactionCard) -> TransactionCard:
    """The card with whether the trade deadline has passed, from the person's waivers
    read."""
    league = get_trade_store_of(request.app).get(_caller_key(request), league_id)
    ends = None if league is None else league.deadline_at
    if ends is None or datetime.now(UTC) <= ends:
        return card
    return card.model_copy(update={"trades_closed": True})


def _marked(card: TransactionCard, team: int | None) -> TransactionCard:
    """The card with whose team is the person's, when that team is in it. ``card.teams`` has
    only teams with a trade or pickup, so the season's other parts are looked at too."""
    in_it = {t.team for t in card.teams}
    if card.luck is not None:
        in_it.update(t.team for t in card.luck.teams)
    if card.regret is not None:
        in_it.update(t.team for t in card.regret.teams)
    if card.whatif is not None:
        in_it.update(card.whatif.teams)
    return card.model_copy(update={"mine": team if team in in_it else None})


def _mine(request: Request, league_id: str, card: TransactionCard) -> TransactionCard:
    """The card with what the person's waivers read adds: their own ESPN team, and whether
    the trade deadline has passed."""
    mine = _marked(card, own_team(request.app, _caller_key(request), league_id))
    return _closed(request, league_id, mine)


@router.post(
    "/espn/leagues/{league_id}/transactions",
    response_model=TransactionCard,
    # The saved history comes back first (after a restart), so that a shorter read is
    # compared with it. Before the route takes the grading slot, which the restore uses.
    dependencies=[restored(Kind.HISTORY, Kind.SCORES)],
)
@not_counted(UPLOAD)
async def espn_transactions_from_history(
    request: Request,
    league_id: EspnLeagueId,
) -> TransactionCard:
    # One history is held and graded at a time: a second is turned away before its body
    # is read, so queued requests can't pile up in memory.
    # One upload an account is read at a time, and HISTORIES_READ_AT_ONCE in all (each at
    # most MAX_HISTORY_BYTES). Grading follows, one at a time.
    reading = _reading(request.app)
    caller = _caller_key(request)
    if caller in reading or len(reading) >= HISTORIES_READ_AT_ONCE:
        raise HTTPException(
            status_code=429,
            detail="Another league is being graded. Try again in a few seconds.",
            headers={"Retry-After": "10"},
        )
    reading.add(caller)
    try:
        try:
            async with asyncio.timeout(BODY_SECONDS):
                raw = await _body(request, MAX_HISTORY_BYTES)
        except TimeoutError:
            raise HTTPException(status_code=408, detail="the history came too slowly") from None
        async with grading_slot(request.app):
            snapshot = _parse(EspnHistorySnapshot, raw)
            read_at = datetime.now(UTC)
            index = await _player_index(request.app)
            graded = await _grade(snapshot, read_at, index)
    finally:
        reading.discard(caller)
    newer = get_card_store_of(request.app).get(_caller_key(request), league_id)
    if newer is not None and newer.season > graded.season:
        # Last season's page changes nothing once this season's history is here (#1267).
        return _mine(request, league_id, TransactionCard.of(newer.card, newer.read_at))
    if _shorter_than_kept(request.app, _caller_key(request), league_id, graded):
        # A read with fewer weeks never replaces a fuller one of the same season (#960).
        return _mine(request, league_id, TransactionCard.of(graded.card, read_at))
    _keep_history_reads(request.app, _caller_key(request), league_id, graded, read_at)
    scores = _keep_scores(request.app, _caller_key(request), league_id, snapshot, read_at)
    kind = Kind.HISTORY_OVER if graded.over else Kind.HISTORY
    await keep_copy(request, league_id, kind, raw, read_at)
    if scores is not None:
        payload = scores.model_dump_json().encode()
        await keep_copy(request, league_id, Kind.SCORES, payload, read_at)
    if graded.over:
        await last_season.keep_last_season(request, league_id)
    await forget_if_deleted(request.app, _caller_account(request))
    return _mine(request, league_id, TransactionCard.of(graded.card, read_at))


def get_change_store_of(app: FastAPI) -> ChangeStore:
    store: ChangeStore | None = getattr(app.state, "espn_changes", None)
    if store is None:
        store = app.state.espn_changes = ChangeStore()
    return store


def _keep_scores(
    app: FastAPI,
    caller: str,
    league_id: str,
    snapshot: EspnHistorySnapshot,
    read_at: datetime,
) -> Read | None:
    """Compare this read's finished weeks with the last one's and keep both (#2270)."""
    store = get_change_store_of(app)
    new = next_read(store.get(caller, league_id), read_of(without_later_weeks(snapshot), read_at))
    if new is not None:
        store.put(caller, league_id, new)
    return new


async def restore_scores(app: FastAPI, caller: str, copy: Copy, age: float) -> Apply:
    read = Read.model_validate_json(copy.payload)
    return lambda: get_change_store_of(app).put(caller, copy.league_id, read, age)


@dataclasses.dataclass(frozen=True)
class _Graded:
    season: int
    card: Card
    drafted: DraftCard | None
    weeks: LeagueWeeks
    odds: OddsReport | None
    over: bool = False
    """Every week but the league's last is in the history: it is kept for months."""
    events: Sequence[Event] = ()
    """Trades and moves by team number (who tends to trade)."""
    activity: tuple[Activity, ...] = ()
    """The newest moves, for "Lately"."""
    activity_read_at: datetime | None = None
    """When the extension read ESPN for them (never later than the upload)."""
    last_week: int = 0
    """The newest week in the history."""
    final_week: int = 0
    """The league's own last week (what "season ended after week N" says)."""
    keepers: int | None = None
    """How many players each team keeps."""
    espn_last_week: int | None = None
    """ESPN's word for the last week, when the extension sent it."""
    odds_inputs: EspnTitleInputs | None = None
    """What the title odds need to be worked out again on this week's lineups."""
    champion: Titled | None = None
    """Who won the title, once ESPN has decided the final."""
    picks: EspnDraft | None = None
    """The draft itself, for rewinding it (#2263)."""
    name: str | None = None
    """The league's own name."""
    team: int | None = None
    """The person's own team."""
    teams: int | None = None
    """How many teams the league has."""
    data: SeasonData | None = None
    """Each week's rosters and points."""


async def _player_index(app: FastAPI) -> SleeperIndex | None:
    """Sleeper's players, for ESPN players' NFL teams; ``None``: not to be had now."""
    news = get_espn_news(app)
    return None if news is None else await news.player_index()


def _espn_read_at(snapshot: EspnHistorySnapshot, uploaded: datetime) -> datetime | None:
    """When ESPN was read, as the extension says, but never later than the upload."""
    if snapshot.read_at is None:
        return None
    said = min(snapshot.read_at / 1000, uploaded.timestamp())
    return datetime.fromtimestamp(said, UTC)


def _as_player(
    names: Mapping[str, str], about: Callable[[str], tuple[str | None, str | None]]
) -> Callable[[str], CardPlayer]:
    return lambda player: CardPlayer(player, names.get(player, UNKNOWN_PLAYER), *about(player))


async def _grade(
    snapshot: EspnHistorySnapshot, read_at: datetime, index: SleeperIndex | None
) -> _Graded:
    """Everything the League page shows from a history. One at a time: the caller
    holds the grading slot."""
    snapshot = without_later_weeks(snapshot)
    try:
        data, moves, names = espn_input(snapshot)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="unusable league history") from exc
    if not data.rosters:
        raise HTTPException(status_code=409, detail="no week has been played yet")
    report = await asyncio.to_thread(grade_season, data, moves)
    schedule = espn_schedule(snapshot)
    teams = espn_teams(snapshot, index)
    about = espn_about(snapshot, teams)
    matchups = espn_matchup_weeks(snapshot)
    whatif = await asyncio.to_thread(
        whatif_of, data, counted_trades(moves, data), schedule, names, matchups
    )
    regret = await asyncio.to_thread(regret_of, data, names, schedule, matchups, about)
    stars = await asyncio.to_thread(all_league_of, data, moves, names, schedule, matchups, about)
    drafted = await asyncio.to_thread(
        grade_draft,
        data,
        espn_draft_picks(snapshot),
        espn_draft_names(snapshot, names),
        auction=snapshot.draft_auction,
        others=espn_other_positions(snapshot),
    )
    if drafted is not None:
        picked = {p.player: teams[p.player] for p in drafted.picks if p.player in teams}
        drafted = dataclasses.replace(drafted, clubs=picked)
    # The recap is about one NFL week, so it has its own schedule by week (``None``: some
    # matchups are too long for it).
    told = espn_story_schedule(snapshot, data)
    story = (
        None
        if told is None
        else await asyncio.to_thread(
            story_of,
            data,
            told.schedule,
            names,
            team_names(snapshot),
            season=snapshot.season,
            finished_through=espn_finished_through(snapshot),
            upcoming=told.upcoming,
            long_matchups=told.long_matchups,
            official=told.official,
            by_record=espn_by_record(snapshot),
            nfl_teams=teams,
        )
    )
    built = await asyncio.to_thread(
        built_of,
        data,
        moves,
        espn_draft_picks(snapshot),
        last_week=schedule.regular_weeks,
        dynasty=False,
        names=names,
        about=about,
    )
    gap = await asyncio.to_thread(
        gap_of,
        data,
        moves,
        espn_draft_picks(snapshot),
        last_week=schedule.regular_weeks,
        dynasty=False,
        names=names,
        about=about,
    )
    card = card_of(
        report,
        names,
        len(data.rosters),
        team_names(snapshot),
        data,
        about,
        whatif=whatif,
        luck=luck_of(schedule),
        regret=regret,
        all_league=stars,
        story=story,
        season=snapshot.season,
        built=built,
        gap=gap,
    )
    regular = regular_last_week(snapshot) or DEFAULT_REGULAR_WEEKS
    counted = tuple(w for w in data.weeks if w <= regular)
    card = dataclasses.replace(card, injuries=InjuryBase(data, counted, names))
    if told is not None:  # "how last week ended" adds up both weeks of a long matchup
        card = dataclasses.replace(card, long_matchups=told.long_matchups)
    card = dataclasses.replace(
        card, paths=await asyncio.to_thread(_espn_paths, snapshot, data, moves, index)
    )
    odds, odds_inputs = await asyncio.to_thread(espn_report_and_inputs, snapshot, read_at)
    champion = await asyncio.to_thread(espn_champion, snapshot)
    return _Graded(
        snapshot.season,
        card,
        drafted,
        weeks_from_espn(snapshot),
        odds,
        kept_for_the_winter(snapshot, read_at),
        odds_inputs=odds_inputs,
        champion=champion,
        picks=draft_of(snapshot),
        events=tendency_events(snapshot),
        activity=espn_moves([*snapshot.moves, *snapshot.running], _as_player(names, about)),
        activity_read_at=_espn_read_at(snapshot, read_at),
        last_week=last_week_in(snapshot),
        final_week=league_last_week(snapshot),
        name=league_name(snapshot),
        team=sent_team(snapshot),
        teams=len({t.id for week in snapshot.weeks for t in week.teams}),
        keepers=snapshot.keeper_count,
        espn_last_week=snapshot.final_scoring_period,
        data=data,
    )


def _espn_paths(
    snapshot: EspnHistorySnapshot,
    data: SeasonData,
    moves: list[Move],
    index: SleeperIndex | None,
) -> dict[str, PlayerPath]:
    """The players' ways, by Sleeper's numbers, which the player view asks with."""
    ids = espn_sleeper_ids(snapshot, index)
    picks = espn_draft_picks(snapshot)
    paths = paths_of(data, moves, picks, auction=snapshot.draft_auction)
    return {ids[p]: path for p, path in paths.items() if p in ids}


def _shorter_than_kept(app: FastAPI, caller: str, league_id: str, graded: _Graded) -> bool:
    kept = get_card_store_of(app).get(caller, league_id)
    if kept is None or kept.season != graded.season:
        return False
    # A kept card with weeks past the league's last one is wrong, not fuller (#1312).
    if graded.espn_last_week is not None and kept.last_week > graded.espn_last_week:
        return False
    return kept.last_week > graded.last_week


def _keep_history_reads(
    app: FastAPI,
    caller: str,
    league_id: str,
    graded: _Graded,
    read_at: datetime,
    age: float = 0.0,
) -> None:
    keep = SEASON_OVER_SECONDS if graded.over else WEEK_SECONDS
    get_card_store_of(app).put(
        caller,
        league_id,
        graded.season,
        graded.card,
        read_at,
        graded.drafted,
        age=age,
        keep=keep,
        last_week=graded.last_week,
        activity=graded.activity,
        activity_read_at=graded.activity_read_at,
        picks=graded.picks,
        season_data=graded.data,
    )
    # The power rankings tab reads the same upload (only team points per week are kept).
    get_power_store_of(app).put(
        caller,
        league_id,
        graded.season,
        graded.weeks,
        read_at,
        age=age,
        keep=keep,
        final_week=graded.final_week,
        name=graded.name,
        team=graded.team,
        teams=graded.teams,
        keepers=graded.keepers,
    )
    keep_espn_odds(
        app, caller, league_id, graded.season, graded.odds, age=age, keep=keep,
        inputs=graded.odds_inputs,
    )  # fmt: skip
    get_trade_store_of(app).keep_events(caller, league_id, graded.season, graded.events, age=age)
    if graded.champion is not None:
        mine = None if graded.team is None else graded.champion.team == graded.team
        champion = dataclasses.replace(graded.champion, mine=mine)
        get_champion_store_of(app).put(caller, league_id, champion)


async def restore_history(app: FastAPI, caller: str, copy: Copy, age: float) -> Apply:
    snapshot = EspnHistorySnapshot.model_validate_json(copy.payload)
    async with grading_slot(app):
        graded = await _grade(snapshot, copy.read_at, await _player_index(app))
    return lambda: _keep_history_reads(app, caller, copy.league_id, graded, copy.read_at, age)


@router.get(
    "/espn/leagues/{league_id}/transactions",
    response_model=TransactionCard,
    dependencies=[restored(Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.REPORT_CARDS)
def espn_transactions_kept(
    request: Request,
    league_id: EspnLeagueId,
    store: Annotated[CardStore, Depends(get_card_store)],
) -> TransactionCard:
    kept = store.get(_caller_key(request), league_id)
    if not history_is_current(request, league_id, None if kept is None else kept.season):
        kept = None
    if kept is None:
        raise HTTPException(
            status_code=404,
            detail="No ESPN read of this league's moves yet: open it on ESPN with the extension.",
        )
    return _mine(request, league_id, TransactionCard.of(kept.card, kept.read_at))
