"""The waiver helper on a live league: this week's moves for one team.

Reads only what Sleeper says now: the league's settings and rosters, this week's and
next week's projections (each row carries the player's injury status as Sleeper had it
when it answered) and the season projections. The same engine as the backtest
(:class:`~ontheclock.waivers.helper.Helper`) ranks the moves, so what is shown is what
was measured. Read-only: it never submits a claim.

Every answer says how old its projections are: waiver news moves fast, and a move
read from day-old projections should look day-old.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal, Protocol

from ontheclock.adapters.sleeper.projections import (
    SleeperStatRow,
    league_points,
    league_table,
)
from ontheclock.adapters.sleeper.projections import position_of as row_position
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import ScoringSettings
from ontheclock.domain.nfl import normalize_team
from ontheclock.waivers import reserve
from ontheclock.waivers.addable import Add
from ontheclock.waivers.helper import UNCORRECTED_MIN_GAIN, Helper
from ontheclock.waivers.ir_slots import activate
from ontheclock.waivers.knowledge import PLAYED_LAST, RECOVERY_PER_WEEK, Outlook
from ontheclock.waivers.replay import NOT_ROSTER, Claim, SeatView, best_lineup, lineup_seats
from ontheclock.waivers.rules import IDP_SLOTS, over_limit
from ontheclock.waivers.season_end import (
    DEFAULT_PLAYOFF_TEAMS,
    DEFAULT_REGULAR_WEEKS,
    final_week,
    playoff_weeks,
)
from ontheclock.waivers.stats import GAMES_PER_SEASON
from ontheclock.waivers.strategies import top_free

if TYPE_CHECKING:
    from ontheclock.waivers.alerts import LiveAlert
    from ontheclock.waivers.elimination import GuillotineView
    from ontheclock.waivers.matchup import WeekLines

STATUS_CHANCE: Mapping[str, float] = {
    "out": 0.0,
    "ir": 0.0,
    "pup": 0.0,
    "sus": 0.0,
    "na": 0.0,
    "doubtful": 0.0,  # 1 of 265 played, 2021-2025 (issue #590)
    "questionable": 0.75,
}
"""Chance to play by Sleeper's injury status (lower case); anything else plays."""
QUESTIONABLE_SHARE = 0.63
"""What a Questionable player is worth this week of the number his platform shows for
him, until the inactive list is out. Neither ESPN nor Sleeper marks it down: ESPN leaves
it at 98% of his healthy number (issue #590), Sleeper at 97.5% (issue #739). He is worth
61% of a healthy player (2018-2023: played 70% of the time, scoring about 13% less when
he did). Measured in docs/WAIVERS.md."""
QUESTIONABLE_PLAYS = 0.72
"""The chance a Questionable player plays this week (for win odds)."""
INACTIVES_OUT = timedelta(minutes=90)
"""How long before kickoff the inactive list is out: from then the doubt is gone."""
RESERVE_RETURN = (0.07, 0.15, 0.24, 0.33, 0.40, 0.45, 0.49, 0.53, 0.56)
"""Share of players on injured reserve who really played 1, 2, ... weeks later (the
last number also for every week after), 2022-2024 (issue #459)."""
RULED_OUT_RETURN = (0.37, 0.61, 0.69, 0.72)
"""The same for players ruled out but not on reserve, 2020-2024 (issue #459)."""
RETURN_CHANCES: Mapping[str, tuple[float, ...]] = {
    "ir": RESERVE_RETURN,
    "pup": RESERVE_RETURN,
    "out": RULED_OUT_RETURN,
    "doubtful": RULED_OUT_RETURN,
    "sus": RULED_OUT_RETURN,
    "na": RULED_OUT_RETURN,
}
"""Chance to play a later week for a player who can't play this one, by status. It
covers exactly the statuses with chance 0 above. ``sus`` and ``na`` were not measured:
they are taken to come back as players ruled out do."""
RESERVE_STATUSES = frozenset({"ir", "pup"})
"""On reserve, where the games missed and the injury set the chance
(:mod:`ontheclock.waivers.reserve`)."""
HELPER = Helper()
PLAIN_HELPER = Helper(min_gain=UNCORRECTED_MIN_GAIN)
"""The helper on :class:`LiveKnowledge`."""
SMALL_MOVES_HELPER = Helper(min_gain=2.0, max_moves=4)
"""The owner's Sleeper leagues where the lower floor was tested (issue #724,
:mod:`ontheclock.waivers.small_moves`). :class:`Helper`'s own default stays."""
MOVES_SHOWN = 5
IDLE_WEEKS_AHEAD = 3
"""How far ahead a free player with nothing this week is judged."""
TRENDING_SHOWN = 5
"""How many of the players most added across Sleeper, and free in this league, are
shown with what each would be worth to this roster."""
DEFAULT_FINAL_WEEK = final_week(DEFAULT_REGULAR_WEEKS, playoff_weeks(DEFAULT_PLAYOFF_TEAMS))
MAX_SEATS = 40
"""Most starting seats a lineup may have: the lineup search grows with it, and real
leagues have well under 20."""


@dataclass(frozen=True)
class LivePlayer:
    player_id: str
    name: str
    position: Position | None
    team: str | None
    injury: str | None
    this_week: float
    """Projected points this week in the league's scoring (0 if none)."""
    per_game: float
    """Season projection per game."""
    plays_next_week: bool | None = None
    """``False`` when his team has no game next week; ``None`` if not known."""
    bye_week: int | None = None
    """His team's bye this season, from the schedule; ``None`` if it wasn't read."""
    updated_at: datetime | None = None
    """When Sleeper last updated his projection for this week (``None`` if not
    given): how old the numbers behind a suggestion about him are."""
    status_changed: bool = False
    """ESPN leagues: ``injury`` is Sleeper's, and differs from the ESPN read."""
    averaged: bool = False
    """ESPN leagues: ``this_week`` is the average of ESPN's and Sleeper's numbers."""
    share: float = 1.0
    """The part of ``this_week`` to count: below 1 for a doubt the platform's number
    doesn't include. ``this_week`` stays what the platform shows."""
    plays: float = 1.0
    """With ``share`` below 1, the chance he plays (for win odds)."""
    rain: bool = False
    """Rain is forecast at his open-air game, so ``share`` counts him for less
    (:mod:`ontheclock.lineups.rain`)."""
    unmarked: bool = False
    """``this_week`` is a healthy player's number despite ``injury`` (neither platform
    marks a Questionable player down)."""
    doubt_settled: bool = False
    """Questionable, his number was read once the inactive list was out (so it is not
    marked down) and is above 0: the news alert no longer says to check the inactives."""
    sleeper_number: float | None = None
    """ESPN leagues, Questionable and ESPN at 0: Sleeper's number this week when above 0.
    ``this_week`` is that number too (marked down like any Questionable player's until
    the inactives are out); this keeps both numbers in view for the Lineup tab's note."""
    body_part: str | None = None
    """What he hurt, in Sleeper's words (``Knee - ACL``, ``Hamstring``); ``None`` if
    not known."""
    missed: int | None = None
    """Team games in a row he had missed before this week, where the player carries it
    (ESPN leagues); a Sleeper league reads it from its own stats."""

    @property
    def counted(self) -> float:
        """This week's points as the lineup, moves and trades count them."""
        return self.this_week * self.share

    @property
    def status(self) -> str:
        return (self.injury or "").strip().lower()

    @property
    def chance(self) -> float:
        return STATUS_CHANCE.get(self.status, 1.0)

    def no_game(self, week: int, now: int) -> bool:
        """Whether his team has no game in ``week``, a later one than ``now``. The
        schedule's bye decides; without it, only next week's is known."""
        if self.bye_week is not None:
            return week == self.bye_week
        return week == now + 1 and self.plays_next_week is False

    def return_chance(self, ahead: int, missed: int | None = None) -> float | None:
        """For a player who can't play this week, the chance he plays ``ahead`` (1 or
        more) weeks later; ``None`` for everyone else. ``missed``: team games in a row
        he had missed before this week (default: :attr:`missed`); on reserve without
        it, one table for everyone."""
        table = RETURN_CHANCES.get(self.status)
        if table is None:
            return None
        if self.status in RESERVE_STATUSES:
            if reserve.season_over(self.body_part):
                return 0.0
            games = self.missed if missed is None else missed
            if games is not None:
                return reserve.return_chance(self.body_part, ahead, games)
        return table[min(max(1, ahead), len(table)) - 1]


def with_doubt(
    player: LivePlayer, kickoff: datetime | None, read_at: datetime | None
) -> LivePlayer:
    """A Questionable player counts for less than the number his platform shows, unless
    that number was read once the inactive list was out (no known kickoff: it wasn't).
    ``read_at``: when the number was read, not when it is asked for."""
    if player.status != "questionable":
        return player
    if kickoff is not None and read_at is not None and read_at >= kickoff - INACTIVES_OUT:
        return replace(player, unmarked=True, doubt_settled=player.this_week > 0)
    return replace(player, unmarked=True, share=QUESTIONABLE_SHARE, plays=QUESTIONABLE_PLAYS)


def with_doubts(
    players: Mapping[str, LivePlayer], games: WeekLines | None, read_at: datetime | None
) -> dict[str, LivePlayer]:
    """:func:`with_doubt` for everyone, by his team's kickoff in ``games`` (``None``:
    the schedule couldn't be read)."""
    kickoffs = {} if games is None else {t: g.kickoff for t, g in games.games.items()}
    return {
        pid: with_doubt(p, None if p.team is None else kickoffs.get(p.team), read_at)
        for pid, p in players.items()
    }


class LiveOutlook(Outlook, Protocol):
    """A live league's :class:`~ontheclock.waivers.knowledge.Outlook`."""

    def healthy(self, players: Mapping[str, LivePlayer], player_id: str) -> LiveOutlook:
        """This outlook as if ``player_id`` had never been hurt: ``players`` has his
        status cleared."""
        ...


@dataclass(frozen=True)
class LiveKnowledge:
    """The live league's :class:`~ontheclock.waivers.knowledge.Outlook`."""

    week: int
    players: Mapping[str, LivePlayer]

    def per_game(self, player_id: str, week: int) -> float:
        player = self.players.get(player_id)
        return 0.0 if player is None else player.per_game

    def expected(self, player_id: str, week: int) -> float:
        player = self.players.get(player_id)
        # A questionable player's doubt is in ``counted`` (:func:`with_doubt`); one
        # who can't play is worth nothing whatever his number says.
        return 0.0 if player is None or player.chance == 0.0 else player.counted

    def outlook(self, player_id: str, week: int, now: int) -> float:
        player = self.players.get(player_id)
        if player is None:
            return 0.0
        if week <= now:
            return self.expected(player_id, now)
        if player.no_game(week, now):
            return 0.0
        chance = player.return_chance(week - now)
        if chance is None:
            chance = min(PLAYED_LAST, player.chance + RECOVERY_PER_WEEK * (week - now))
        return chance * player.per_game

    def healthy(self, players: Mapping[str, LivePlayer], player_id: str) -> LiveKnowledge:
        return replace(self, players=players)


def with_byes(
    players: Mapping[str, LivePlayer], byes: Mapping[str, int] | None
) -> dict[str, LivePlayer]:
    """``players`` with their team's bye week; unchanged when ``byes`` is ``None``."""
    if byes is None:
        return dict(players)
    return {
        pid: player if player.team is None else replace(player, bye_week=byes.get(player.team))
        for pid, player in players.items()
    }


def live_players(
    this_week: Sequence[SleeperStatRow],
    next_week: Sequence[SleeperStatRow] | None,
    season: Sequence[SleeperStatRow],
    scoring: ScoringSettings,
) -> dict[str, LivePlayer]:
    """Everyone this week's projections list, in the league's scoring."""
    table = league_table(scoring)
    per_game = {
        row.player_id: (pts or 0.0) / GAMES_PER_SEASON
        for row in season
        if (pts := league_points(row, table)) is not None
    }
    next_teams = None if next_week is None else {_team(r) for r in next_week} - {None}
    players: dict[str, LivePlayer] = {}
    for row in this_week:
        if row.player_id in players or row.player is None:
            continue
        p = row.player
        team = _team(row)
        players[row.player_id] = LivePlayer(
            player_id=row.player_id,
            name=" ".join(x for x in (p.first_name, p.last_name) if x) or row.player_id,
            position=row_position(row),
            team=team,
            injury=p.injury_status,
            this_week=league_points(row, table) or 0.0,
            per_game=per_game.get(row.player_id, 0.0),
            plays_next_week=None if next_teams is None or team is None else team in next_teams,
            updated_at=_updated(row.updated_at),
            body_part=p.injury_body_part,
        )
    return players


LATEST_STAMP_MS = 32_503_680_000_000
"""Year 3000 in epoch milliseconds: a later (or negative) stamp is not a time."""


def _updated(stamp_ms: int | None) -> datetime | None:
    if stamp_ms is None or not 0 < stamp_ms < LATEST_STAMP_MS:
        return None
    return datetime.fromtimestamp(stamp_ms / 1000, UTC)


def _team(row: SleeperStatRow) -> str | None:
    if row.player is not None and row.player.position == "DEF":
        return normalize_team(row.player_id)
    return normalize_team(row.player.team if row.player is not None else None)


@dataclass(frozen=True)
class AfterKickoff:
    """A live outlook once some of this week's games have started: a player in
    ``started`` can score nothing more this week. Later weeks are unchanged."""

    inner: LiveOutlook
    week: int
    started: frozenset[str]

    def per_game(self, player_id: str, week: int) -> float:
        return self.inner.per_game(player_id, week)

    def expected(self, player_id: str, week: int) -> float:
        return 0.0 if player_id in self.started else self.inner.expected(player_id, week)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        if week <= self.week and player_id in self.started:
            return 0.0
        return self.inner.outlook(player_id, week, now)

    def healthy(self, players: Mapping[str, LivePlayer], player_id: str) -> AfterKickoff:
        return replace(self, inner=self.inner.healthy(players, player_id))


def _after_kickoff(outlook: LiveOutlook, week: int, started: frozenset[str]) -> LiveOutlook:
    return AfterKickoff(outlook, week, started) if started else outlook


@dataclass(frozen=True)
class LiveMove:
    add: LivePlayer
    drop: LivePlayer | None
    gain: float
    """Expected points added over the next weeks (this week counting most)."""
    bid: int | None
    """Suggested FAAB bid; ``None`` in a waiver-order league."""
    over_limit: int | None = None
    """The league's limit at ``add``'s position, when the move would go over it."""
    to_ir: LivePlayer | None = None
    """Who to move to an open IR slot for him, in place of a drop."""
    weeks_left: int | None = None
    """Set for a late guillotine bid: ``gain`` is then over this many weeks, all that
    are left, and each move assumes those above it were won."""
    from_next_week: bool = False
    """His game this week has started: the gain is all from later weeks."""
    after: tuple[LivePlayer, ...] = ()
    """The players of the moves above this one that it only makes sense after: done alone
    on today's roster it would gain less than the floor (issue #941). Empty for a move
    that stands on its own."""
    drop_starts: bool = False
    """Set with ``after``: the player dropped is in this week's best lineup."""


@dataclass(frozen=True)
class IrReturn:
    """A player in an IR slot who may not stay there: he has to come out (both
    platforms stop the team adding anyone until he does)."""

    player: LivePlayer
    drop: LivePlayer | None
    """Who to cut for him when the roster is full (the one it misses least)."""
    to_ir: LivePlayer | None = None
    """Or who takes the IR slot, so that nobody is cut."""
    no_room: bool = False
    """The roster is full and nobody on it may be dropped."""


@dataclass(frozen=True)
class Trend:
    """A player managers across Sleeper are adding fast (often the first sign of
    news: an injury ahead of him, a new role) who is free in this league."""

    player: LivePlayer
    adds: int
    """Adds across Sleeper leagues in the last day."""
    gain: float
    """What adding him (with ``drop``) is worth to this roster, as for a move; may be
    small or below 0 when he doesn't fit."""
    drop: LivePlayer | None
    worth_claim: bool = False
    """Whether the gain clears the helper's floor for a move (``Helper.floor``)."""
    to_ir: LivePlayer | None = None
    """As for a move: who goes to IR in place of a drop."""
    over_limit: int | None = None
    """As for a move."""


@dataclass(frozen=True)
class Trending:
    """The players most added across Sleeper as read at ``read_at``."""

    adds: Mapping[str, int]
    read_at: datetime | None


@dataclass(frozen=True)
class StreamPool:
    """What a defense stream is picked from (:mod:`ontheclock.waivers.matchup`): the
    lineup's DEF spots, the team's defenses and the free ones."""

    spots: int
    full: bool
    """Whether the roster has no open spot (an add then needs a drop)."""
    mine: tuple[LivePlayer, ...]
    free: tuple[LivePlayer, ...]
    frozen: frozenset[str] = frozenset()
    """Players who may not be dropped now."""


LockHold = Literal["", "ir", "drops", "open"]


@dataclass(frozen=True)
class LiveAdvice:
    week: int
    starters: tuple[str, ...]
    roster: tuple[LivePlayer, ...]
    moves: tuple[LiveMove, ...]
    budget_left: int | None
    projections_at: datetime | None
    trending: tuple[Trend, ...] = ()
    trending_at: datetime | None = None
    news_window: str | None = None
    """``waiver run`` or ``game day`` when the news moves fast (see
    :mod:`ontheclock.waivers.news`), else ``None``."""
    refresh_seconds: int | None = None
    """How old this week's projections may get before the next ask reads them again
    (``None`` when the server doesn't read them, as for ESPN)."""
    alerts: tuple[LiveAlert, ...] = ()
    """News that changes a player's value (:class:`~ontheclock.waivers.alerts.LiveAlert`):
    biggest first."""
    ir_returns: tuple[IrReturn, ...] = ()
    """To do before any move, in order."""
    season: int | None = None
    """The NFL season ``week`` belongs to (``None``: not known, nothing is streamed)."""
    stream_pool: StreamPool | None = None
    injuries_at: datetime | None = None
    """ESPN leagues: when the injury news used here was read from Sleeper; ``None``
    when the statuses are ESPN's own."""
    guillotine: GuillotineView | None = None
    """Set for a Sleeper guillotine league (ESPN's is kept beside its advice)."""
    lock_hold: LockHold = ""
    """Why there is no move when ESPN's locked roster spots are the reason: ``ir`` (a
    player who must leave injured reserve can't yet), ``drops`` (an add would help, but
    nobody it could drop is unlocked)."""
    addable: Mapping[str, Add] = field(default_factory=dict)
    """For each free player, whether he can be added now or only claimed
    (:mod:`ontheclock.waivers.addable`)."""
    has_defenders: bool = False
    """The league starts individual defensive players: the page says they are never
    suggested as drops."""
    weekly_source: str = "sleeper"
    """Where this week's numbers came from: ``sleeper``, or the stand-in's ``own``
    forecast or season estimate (``form``), see :mod:`ontheclock.waivers.stand_in`."""
    small_moves: bool = False
    """The moves come from the helper with the lower floor (:data:`SMALL_MOVES_HELPER`)."""
    wednesday_forecast: bool = False
    """... and are valued with the Wednesday forecast."""
    claim_place: int | None = None
    """Your place in the claim order, 1 first, in a league without waiver money."""
    started: frozenset[str] = frozenset()
    """Whose game this week has started (the roster table marks them)."""


def with_unlisted(
    players: Mapping[str, LivePlayer],
    unlisted: Mapping[str, LivePlayer],
    roster: Sequence[str],
) -> dict[str, LivePlayer]:
    """``players``, with the team's own who are missing from this week's list filled in
    from their season rows: 0 this week and their per-game value later, so a star on a
    bye isn't taken for worthless. Nobody else is added (they'd be offered as adds)."""
    return {
        **players,
        **{
            p: replace(unlisted[p], this_week=0.0)
            for p in roster
            if p in unlisted and p not in players
        },
    }


@dataclass(frozen=True)
class Prepared:
    """What :func:`advise` works out first, before it picks any move: the seat view the
    helper values moves on, and the inputs it was built from. Shared with the swap and
    player answers (:mod:`ontheclock.waivers.swap`), so they value a roster the way the
    waiver page does."""

    addable: Mapping[str, Add]
    seats: tuple[RosterSlot, ...]
    unlisted: Mapping[str, LivePlayer]
    players: Mapping[str, LivePlayer]
    knowledge: LiveOutlook
    helper: Helper
    started: frozenset[str]
    locked: Mapping[str, RosterSlot]
    positions: Mapping[str, Position]
    view: SeatView
    ir_returns: tuple[IrReturn, ...]
    movable: Sequence[str]
    stash: Sequence[str]
    ahead: frozenset[str]
    before: SeatView
    """The view before players moved out of IR were activated."""
    later: frozenset[str]
    """Free players whose points only start next week, with the ones who have played."""
    frozen: frozenset[str]
    """Who may not be dropped or moved (``frozen`` and ``bench_locked``)."""
    bench_locked: frozenset[str]
    """The bench players only a claim may drop (not those worth keeping)."""


def prepare(
    *,
    week: int,
    roster_positions: Sequence[str],
    roster: Sequence[str],
    rostered: frozenset[str],
    players: Mapping[str, LivePlayer],
    budget_left: int | None,
    knowledge: LiveOutlook | None = None,
    helper: Helper | None = None,
    season_end: int = DEFAULT_FINAL_WEEK,
    position_limits: Mapping[Position, int] | None = None,
    returning: Sequence[str] = (),
    stash: Sequence[str] = (),
    open_ir: int = 0,
    budget_total: int | None = None,
    started: frozenset[str] = frozenset(),
    locked: Mapping[str, RosterSlot] | None = None,
    addable: Mapping[str, Add] | None = None,
    add_now_first: bool = False,
    frozen: frozenset[str] = frozenset(),
    leave_out: frozenset[Position] = frozenset(),
    unlisted: Mapping[str, LivePlayer] | None = None,
    bench_locked: frozenset[str] = frozenset(),
    claims_after: bool = False,
    keep: frozenset[str] = frozenset(),
) -> Prepared:
    """The first part of :func:`advise` (same arguments, same meaning)."""
    addable, frozen, bench_locked = dict(addable or {}), frozen | bench_locked, bench_locked - keep
    seats = lineup_seats(roster_positions)
    unlisted = unlisted or {}
    players = with_unlisted(players, unlisted, [*roster, *returning])
    if knowledge is None:
        knowledge = LiveKnowledge(week, players)
    if helper is None:
        helper = PLAIN_HELPER if isinstance(knowledge, LiveKnowledge) else HELPER
    waiting = frozenset(p for p, state in addable.items() if state in (Add.CLAIM, Add.NO))
    if add_now_first:
        # A claim runs after today's games, so it is worth nothing this week.
        started = started | (waiting - frozenset(roster))
    before_kickoff = knowledge
    if started:
        knowledge = AfterKickoff(knowledge, week, started)
    locked = dict(locked or {})
    positions = {p: pl.position for p, pl in players.items() if pl.position is not None}
    cap = sum(1 for p in roster_positions if p not in NOT_ROSTER)
    view = SeatView(
        week=week,
        # Every week left: moves count only the first ``horizon`` of them, but what a
        # player is worth to hold (a star who is hurt or on a bye) counts them all.
        remaining=tuple(range(week, season_end + 1)),
        roster=frozenset(roster),
        free=frozenset(p for p, pl in players.items() if pl.position not in leave_out) - rostered,
        budget=budget_left,
        roster_cap=cap,
        seats=seats,
        positions=positions,
        knowledge=knowledge,
        position_limits=position_limits or {},
        budget_total=budget_total,
        locked=locked,
        frozen=frozen | keep,
    )
    view, later = _with_looks(view, players, started, before_kickoff, helper)
    # A locked player can't be moved, in or out of injured reserve.
    movable = [p for p in returning if p not in frozen]
    stash = [p for p in stash if p not in frozen]
    before = view
    view, ir_returns = _activate(view, movable, stash, open_ir, players, helper)
    ahead = waiting if add_now_first or (claims_after and bench_locked) else frozenset[str]()
    return Prepared(
        addable, seats, unlisted, players, knowledge, helper, started, locked, positions,
        view, ir_returns, movable, stash, ahead, before, later, frozen, bench_locked,
    )  # fmt: skip


PREPARE_KEYS = frozenset(
    {
        "week", "roster_positions", "roster", "rostered", "players", "budget_left", "knowledge",
        "helper", "season_end", "position_limits", "returning", "stash", "open_ir",
        "budget_total", "started", "locked", "addable", "add_now_first", "frozen", "leave_out",
        "unlisted", "bench_locked", "claims_after", "keep",
    }
)  # fmt: skip
"""The arguments of :func:`advise` that :func:`prepare` takes."""


def prepare_from(inputs: Mapping[str, Any]) -> Prepared:
    """:func:`prepare` on the arguments one would give :func:`advise`."""
    return prepare(**{k: v for k, v in inputs.items() if k in PREPARE_KEYS})


def advise(
    *,
    week: int,
    roster_positions: Sequence[str],
    roster: Sequence[str],
    rostered: frozenset[str],
    players: Mapping[str, LivePlayer],
    budget_left: int | None,
    projections_at: datetime | None,
    trending: Trending | None = None,
    helper: Helper | None = None,
    last_week: int | None = None,
    season: int | None = None,
    unlisted: Mapping[str, LivePlayer] | None = None,
    knowledge: LiveOutlook | None = None,
    season_end: int = DEFAULT_FINAL_WEEK,
    position_limits: Mapping[Position, int] | None = None,
    returning: Sequence[str] = (),
    stash: Sequence[str] = (),
    open_ir: int = 0,
    budget_total: int | None = None,
    started: frozenset[str] = frozenset(),
    locked: Mapping[str, RosterSlot] | None = None,
    addable: Mapping[str, Add] | None = None,
    add_now_first: bool = False,
    lineup: LiveOutlook | None = None,
    frozen: frozenset[str] = frozenset(),
    leave_out: frozenset[Position] = frozenset(),
    set_lineup: frozenset[str] | None = None,
    bench_locked: frozenset[str] = frozenset(),
    claims_after: bool = False,
    min_bid: int = 0,
    keep: frozenset[str] = frozenset(),
) -> LiveAdvice:
    """This week's lineup and best moves for a team. ``rostered``: every player on any
    team in the league (never offered). ``last_week``: the league's last regular-season
    week (``None``: the platforms' default, 14). ``unlisted``: season rows for players
    this week's projections may leave out (a bye); the team's own are filled in from
    them (:func:`with_unlisted`), and the stream still knows the team's defense.
    ``position_limits``: the league's (Sleeper).
    ``season_end``: the last week of the fantasy season, playoffs included; no move is
    valued on a week after it. ``knowledge``: what each player is expected to score,
    built from ``players`` already filled in by :func:`with_unlisted`, or it won't know
    them (``None``: :class:`LiveKnowledge`). ``helper`` (``None``): :data:`HELPER`, or
    :data:`PLAIN_HELPER` on :class:`LiveKnowledge`.

    ``roster``: the players outside IR. ``returning``: players in an IR slot who may
    no longer be there; they are counted as on the roster again. ``stash``: players of
    ``roster`` who may go to IR, and ``open_ir`` the IR slots empty now.
    ``budget_total``: the league's full FAAB budget, which sets the size of bids
    (``None``: $100). ``addable``: who can be added now or only claimed; with
    ``add_now_first`` (Sunday before the games) the moves that can be made now are
    picked from those alone and listed first. ``lineup``: what this week's starters are
    picked from, when not ``knowledge`` (the Wednesday forecast values moves; it doesn't
    set the lineup). ``frozen``: players who may not be dropped or moved now.
    ``set_lineup``: who the person has set to start (``None``: not known), sent with each
    injury alert. ``bench_locked``: bench players the platform won't let go until this
    week's games are over (Sleeper's ``bench_lock``): frozen like the others, except that
    a claim, which runs after the games, may still drop them. ``claims_after``: Sunday's
    games have started, so claims are picked that way even with no game left today.
    ``min_bid``: the league's smallest bid; a claim is never suggested under it, nor when
    the money left (after the claims listed above it) is under it.
    ``keep``: players worth keeping for later seasons: never a drop, though they may go
    to injured reserve.
    ``leave_out``: positions nobody is added from, left out of the free players before
    any move is picked (the late Sunday and Monday looks leave out kickers and
    defenses); a player already on the team is unaffected."""
    prep = prepare(
        week=week,
        roster_positions=roster_positions,
        roster=roster,
        rostered=rostered,
        players=players,
        budget_left=budget_left,
        knowledge=knowledge,
        helper=helper,
        season_end=season_end,
        position_limits=position_limits,
        returning=returning,
        stash=stash,
        open_ir=open_ir,
        budget_total=budget_total,
        started=started,
        locked=locked,
        addable=addable,
        add_now_first=add_now_first,
        frozen=frozen,
        leave_out=leave_out,
        unlisted=unlisted,
        bench_locked=bench_locked,
        claims_after=claims_after,
        keep=keep,
    )
    addable, seats, unlisted, players = prep.addable, prep.seats, prep.unlisted, prep.players
    knowledge, helper, started, locked = prep.knowledge, prep.helper, prep.started, prep.locked
    positions, view, ir_returns, movable = prep.positions, prep.view, prep.ir_returns, prep.movable
    stash, ahead, later = prep.stash, prep.ahead, prep.later
    frozen, bench_locked = prep.frozen, prep.bench_locked
    moves = _at_least(
        _moves(view, players, budget_left, helper, later, ahead, bench_locked),
        budget_left, min_bid, addable,
    )  # fmt: skip
    stuck = len(movable) < len(returning)
    lock_hold: LockHold = ""
    if stuck:
        # Nobody can be added until he is out of injured reserve.
        moves, lock_hold = (), "ir"
    elif frozen and not moves:
        unlocked = replace(view, frozen=keep)
        if _moves(unlocked, players, budget_left, helper, later, ahead, bench_locked):
            # Someone who can't score this week and isn't locked can still make way by hand.
            idle = any(knowledge.outlook(p, week, week) <= 0 for p in view.roster - frozen - keep)
            lock_hold = "open" if idle else "drops"
    listed = [*roster, *returning]
    # The outlook that sets this week's starters has the same rule: who has played is
    # worth 0 (issue #828).
    today = knowledge if lineup is None else _after_kickoff(lineup, week, started)
    worth = {p: today.expected(p, week) for p in listed}
    # Locked starters stay. Anyone else who has played is expected 0, so is never picked.
    able = sorted(view.roster - set(locked))
    starters = [*locked, *best_lineup(view.open_seats(), able, positions, worth)]
    moves = tuple(
        replace(m, drop_starts=m.drop is not None and m.drop.player_id in starters)
        if m.after
        else m
        for m in moves
    )
    # (imported here: it builds on this module's types)
    from ontheclock.waivers.counted import counted

    moves = counted(moves, view, helper.horizon)
    ordered = sorted(listed, key=lambda p: (-worth.get(p, 0.0), p))
    if started:
        # Played players are worth 0 to the lineup, so the table would read as random:
        # order by the number each is shown with.
        ordered = sorted(listed, key=lambda p: (-_shown(players, p), p))
    known = tuple(_known(players, p) for p in ordered)
    trends = () if trending is None else _trends(view, trending, players, helper)
    from ontheclock.waivers.alerts import (
        DEFAULT_LAST_REGULAR_WEEK,
        injury_alerts,
        ranked,
        rising_alerts,
    )

    end = DEFAULT_LAST_REGULAR_WEEK if last_week is None else last_week
    # (imported here: alerts reads this module's types)

    alerts = ranked(
        [
            *injury_alerts(
                view=view,
                players=players,
                moves=moves,
                helper=helper,
                last_week=end,
                started=started,
                set_lineup=set_lineup,
            ),
            *rising_alerts(view=view, trends=trends, helper=helper, last_week=end),
        ]
    )
    pool = None if stuck else _stream_pool(roster_positions, view, players, unlisted, min_bid)
    return LiveAdvice(
        week, tuple(starters), known, moves, budget_left, projections_at, trends,
        None if trending is None else trending.read_at, alerts=alerts, season=season,
        ir_returns=ir_returns,
        stream_pool=pool,
        lock_hold=lock_hold,
        has_defenders=not IDP_SLOTS.isdisjoint(seats),
        addable=addable,
        started=started & frozenset(listed),
    )  # fmt: skip


def _with_looks(
    view: SeatView,
    players: Mapping[str, LivePlayer],
    started: frozenset[str],
    before_kickoff: LiveOutlook,
    helper: Helper,
) -> tuple[SeatView, frozenset[str]]:
    """``view`` with the free players ranking by this week would never look at, and
    those whose points (with the played ones) only start next week."""
    if started:
        # A free agent who has played scores nothing more this week, so ranking by
        # this week would never look at him; the best of them may still be a claim.
        gone = replace(view, free=view.free & started, knowledge=before_kickoff)
        view = replace(view, played=tuple(top_free(gone, helper.candidates_per_position)))
    # Nor would it look at one whose team is off this week, however good he is after it.
    off = _team_off(players, view.week)
    idle = _idle(replace(view, knowledge=before_kickoff), off - started, helper)
    return replace(view, played=(*view.played, *idle)), started | frozenset(idle)


def _team_off(players: Mapping[str, LivePlayer], week: int) -> frozenset[str]:
    """The players whose team has no game in ``week``: its bye, or, where the schedule
    wasn't read, a team nobody is expected to score for. Never one without a team."""
    playing = {p.team for p in players.values() if p.this_week > 0}
    return frozenset(
        pid
        for pid, p in players.items()
        if p.team is not None
        and (p.team not in playing if p.bye_week is None else p.bye_week == week)
    )


def _idle(view: SeatView, off: frozenset[str], helper: Helper) -> tuple[str, ...]:
    """The free players who can play and whose team is off this week (``off``) but who
    may still be worth a claim, judged by this week and the next
    :data:`IDLE_WEEKS_AHEAD`: at each position the best few, and only those worth more
    over those weeks than the weakest of the players with points this week who are
    looked at anyway (each one looked at costs time)."""
    weeks = view.remaining[1 : IDLE_WEEKS_AHEAD + 1]  # none once the season is over
    if not weeks:
        return ()

    def total(pid: str) -> float:
        later = sum(view.knowledge.outlook(pid, w, view.week) for w in weeks)
        return view.knowledge.expected(pid, view.week) + later

    bar: dict[Position, list[float]] = {}
    for pid in top_free(view, helper.candidates_per_position):
        bar.setdefault(view.positions[pid], []).append(total(pid))
    startable: set[Position] = set().union(*(slot.eligible for slot in view.seats))
    by_position: dict[Position, list[tuple[float, str]]] = {}
    for pid in view.free & off:
        position = view.positions.get(pid)
        if position not in startable or view.knowledge.expected(pid, view.week) > 0:
            continue
        worth = total(pid)
        others = bar.get(position, [])
        least = min(others) if len(others) >= helper.candidates_per_position else 0.0
        if worth > least:
            by_position.setdefault(position, []).append((worth, pid))
    return tuple(
        pid
        for entries in by_position.values()
        for _, pid in sorted(entries, key=lambda e: (-e[0], e[1]))[: helper.candidates_per_position]
    )


def _shown(players: Mapping[str, LivePlayer], pid: str) -> float:
    """The number the roster table shows for ``pid`` (0 for one ruled out)."""
    p = players.get(pid)
    if p is None or p.chance == 0.0:
        return 0.0
    return round(p.counted, 1)


def _activate(
    view: SeatView,
    returning: Sequence[str],
    stash: Sequence[str],
    open_ir: int,
    players: Mapping[str, LivePlayer],
    helper: Helper,
) -> tuple[SeatView, tuple[IrReturn, ...]]:
    """:func:`~ontheclock.waivers.ir_slots.activate` on this week's numbers, with the
    players the page shows."""
    view, done = activate(
        view,
        returning,
        stash,
        open_ir,
        lambda p: view.knowledge.expected(p, view.week) == 0.0,
        helper.cheapest_drop,
    )
    return view, tuple(
        IrReturn(
            _known(players, a.player),
            None if a.drop is None else _known(players, a.drop),
            None if a.to_ir is None else _known(players, a.to_ir),
            no_room=a.no_room,
        )
        for a in done
    )


def _stream_pool(
    roster_positions: Sequence[str],
    view: SeatView,
    players: Mapping[str, LivePlayer],
    unlisted: Mapping[str, LivePlayer],
    min_bid: int,
) -> StreamPool:
    from ontheclock.waivers.spot_pool import SpotPool  # (imported here: it reads StreamPool)

    mine = (players.get(p) or unlisted.get(p) for p in sorted(view.roster))
    spots = view.roster_cap - len(view.roster)
    return SpotPool(
        sum(1 for s in roster_positions if s == Position.DEF.value),
        spots <= 0,
        tuple(p for p in mine if p is not None and p.position is Position.DEF),
        tuple(players[p] for p in sorted(view.free) if players[p].position is Position.DEF),
        view.frozen,
        open_spots=max(0, spots),
        min_bid=min_bid,
    )


def _trends(
    view: SeatView, trending: Trending, players: Mapping[str, LivePlayer], helper: Helper
) -> tuple[Trend, ...]:
    """The most added players who are free here (and projected), most added first."""
    hot = sorted(
        (p for p in trending.adds if p in view.free and p in players),
        key=lambda p: (-trending.adds[p], p),
    )[:TRENDING_SHOWN]
    out = []
    for player in hot:
        gain, drop = helper.add_value(view, player)
        to_ir = None if drop else helper.ir_room(view)
        out.append(
            Trend(
                players[player],
                trending.adds[player],
                gain,
                _known(players, drop) if drop else None,
                worth_claim=gain >= helper.floor(view, player),
                over_limit=over_limit(view, view.roster - {to_ir or ""}, player, drop),
                to_ir=_known(players, to_ir) if to_ir else None,
            )
        )
    return tuple(out)


def trending_adds(raw: object) -> dict[str, int]:
    """Sleeper's trending list (``[{"player_id", "count"}]``) as id -> adds; anything
    else in it is skipped."""
    adds: dict[str, int] = {}
    if not isinstance(raw, list):
        return adds
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        pid, count = entry.get("player_id"), entry.get("count")
        if isinstance(pid, str) and type(count) is int and count >= 0:
            adds[pid] = count
    return adds


def _moves(
    view: SeatView,
    players: Mapping[str, LivePlayer],
    budget_left: int | None,
    helper: Helper,
    started: frozenset[str],
    waiting: frozenset[str],
    bench_locked: frozenset[str],
) -> tuple[LiveMove, ...]:
    """The helper's claims, each checked against the roster the ones before it leave.
    The helper with the lower floor keeps its own limit: more was not tested."""
    roster = set(view.roster)
    out: list[LiveMove] = []
    claims = _claims(view, helper, waiting, bench_locked)
    needs = helper.depends_on(view, claims) if len(claims) > 1 else [()] * len(claims)
    for claim, earlier in zip(claims, needs, strict=True):
        roster.discard(claim.to_ir or "")
        limit = over_limit(view, roster, claim.add, claim.drop)
        move = _move(claim, players, budget_left, limit, started)
        out.append(replace(move, after=tuple(out[j].add for j in earlier)))
        roster.add(claim.add)
        roster.discard(claim.drop or "")
    return tuple(out)


def _at_least(
    moves: tuple[LiveMove, ...],
    money: int | None,
    min_bid: int,
    addable: Mapping[str, Add],
) -> tuple[LiveMove, ...]:
    """``moves`` with no claim under the league's ``min_bid``. Each claim assumes those
    above it are won, so the bids together stay within ``money``; a claim there is no
    longer the minimum for is left out, with any move that only makes sense after it. A
    player who can be added now costs nothing and stays."""
    if not min_bid or money is None:
        return moves
    out: list[LiveMove] = []
    gone: set[str] = set()
    for move in moves:
        now = addable.get(move.add.player_id) == Add.NOW
        needs = {p.player_id for p in move.after}
        if move.drop is not None:
            needs.add(move.drop.player_id)
        if needs & gone or (not now and money < min_bid):
            gone.add(move.add.player_id)
            continue
        if not now:
            bid = min(max(move.bid or 0, min_bid), money)
            money -= bid
            move = replace(move, bid=bid)
        out.append(move)
    return tuple(out)


def _claims(
    view: SeatView, helper: Helper, waiting: frozenset[str], bench_locked: frozenset[str]
) -> list[Claim]:
    """Up to :data:`MOVES_SHOWN` of the helper's claims (the helper with the lower floor
    keeps its own limit: more was not tested). With players in ``waiting``
    (they can't be added now), the helper first runs without them, so that what can be
    done at once comes first; then on the roster that leaves, with everyone. With players
    in ``bench_locked`` the second run is for those in ``waiting`` alone: their claims
    run after the games, so they may drop them."""
    shown = helper.max_moves if helper == SMALL_MOVES_HELPER else MOVES_SHOWN
    helper = replace(helper, max_moves=shown)
    if not waiting & view.free:
        return list(helper.claims(view))
    now = replace(
        view, free=view.free - waiting, played=tuple(p for p in view.played if p not in waiting)
    )
    first = list(helper.claims(now))
    roster = set(view.roster)
    for claim in first:
        roster.discard(claim.to_ir or "")
        roster.discard(claim.drop or "")
        roster.add(claim.add)
    added = {c.add for c in first}
    moved = {c.to_ir for c in first}
    rest = replace(
        view,
        roster=frozenset(roster),
        free=view.free - added if not bench_locked else (view.free & waiting) - added,
        frozen=view.frozen - bench_locked,
        played=tuple(p for p in view.played if p not in added),
        stash=tuple(p for p in view.stash if p not in moved),
    )
    return [*first, *replace(helper, max_moves=shown - len(first)).claims(rest)]


def _move(
    claim: Claim,
    players: Mapping[str, LivePlayer],
    budget_left: int | None,
    limit: int | None,
    started: frozenset[str],
) -> LiveMove:
    return LiveMove(
        add=players[claim.add],
        drop=_known(players, claim.drop) if claim.drop else None,
        gain=claim.gain,
        bid=None if budget_left is None else claim.bid,
        to_ir=_known(players, claim.to_ir) if claim.to_ir else None,
        from_next_week=claim.add in started,
        over_limit=limit,
    )


def _known(players: Mapping[str, LivePlayer], player_id: str) -> LivePlayer:
    """The player, or a stand-in for one this week's projections don't list (a
    player out for the season, or one without a team): he projects nothing."""
    return players.get(player_id) or LivePlayer(player_id, player_id, None, None, None, 0.0, 0.0)
