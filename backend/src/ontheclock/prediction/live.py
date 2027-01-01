"""Live availability: from the draft engine's state to "who will still be there?".

:class:`LivePredictor` holds a fitted pick model and an ADP table. For a manager in a
live draft it

1. rebuilds the prediction state from the engine (rosters, streaks, who is gone),
   replaying every pick made so far and updating each opponent's draft-style
   probabilities after each of their picks, exactly as training and evaluation do on
   corpus drafts (:func:`ontheclock.prediction.training.replay`): kept players are off
   the board and on their team's roster from the start, and a keeper's slot is nobody's
   decision;
2. simulates the picks until that manager's next turn, and on to the turn after it;
3. reports, for every player still on the board, the chance they are available at each
   of those two picks.

When the manager is on the clock, "next" is right now (everyone on the board is
available) and the useful number is the one for the pick after: who can wait a round.
The simulation skips the manager's own picks, so each number reads "if I don't take
him". Because we don't know yet who the manager will take, that pick is left out of the
simulated draft altogether: it removes nobody, and it does not count towards the recent
run of positions that the teams picking after it react to. The effect on the pick after
next is small (one pick among a round's worth).

It does no I/O and every loop is bounded by the size of the draft, so it can't hang.
Auctions have no pick order and are refused (:class:`PredictionUnavailableError`).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import Field

from ontheclock.domain.enums import DraftType, LeagueKind, Position, Presence
from ontheclock.domain.models import DomainModel, DraftContext, DraftPick, PlayerRef
from ontheclock.engine.state import DraftEngine
from ontheclock.prediction.adp import AdpTable, RoomList, fill_from_list
from ontheclock.prediction.calibration import AvailabilityCalibration
from ontheclock.prediction.corpus import scoring_bucket
from ontheclock.prediction.cpu_seats import model_for_room
from ontheclock.prediction.dataset import (
    IDP_SLOTS,
    MAX_TEAMS,
    MIN_TEAMS,
    AdpBook,
    scoring_in_range,
)
from ontheclock.prediction.leans import Lean, lean_offset
from ontheclock.prediction.models import LogitMixture, PickModel, load_model
from ontheclock.prediction.pipeline import trained_max_rounds, trained_team_range
from ontheclock.prediction.priors import HistoryReport, Starts
from ontheclock.prediction.room import Apart, live_features, shared_beliefs, stand_apart
from ontheclock.prediction.simulate import (
    MAX_RUNS,
    SimulationStopped,
    simulate_availability,
    simulate_room,
)
from ontheclock.prediction.state import BatchState, DraftSpec, limits_kept, lineup_need
from ontheclock.prediction.universe import (
    POSITION_GROUPS,
    G,
    Universe,
    group_of,
    universe_size_for,
)

Array = NDArray[np.float64]

log = logging.getLogger(__name__)


class PredictionUnavailableError(Exception):
    """This draft can't be predicted (yet): the message says why."""


# ------------------------------------------------------------------- report models


class PlayerOdds(DomainModel):
    player_id: str
    """The platform's player id."""
    name: str
    position: Position | None
    nfl_team: str | None = None
    """As the ADP table last saw it: only for showing."""
    adp: float
    """Expected overall pick in this league (ADP scaled to its number of teams). In a report
    whose ``picks_from`` is ``ffc``: his place on that list, 0 when he isn't on it (a number,
    since an installed extension refuses a report without one)."""
    p_next: float = Field(ge=0, le=1)
    """Chance the player is still available at the manager's next pick."""
    p_following: float | None = Field(default=None, ge=0, le=1)
    """Chance they are still available at the pick after that, if nobody on this team
    takes them first. ``None`` if the manager has no such pick."""
    p_after: float | None = Field(default=None, ge=0, le=1)
    """The same for the manager's pick after the following one (their third from
    now). A snake draft's waits between a team's turns alternate, and at either end of
    the order one of them is no wait at all, so the wait to the following pick says
    little about the one after it. ``None`` if the manager has no such pick."""


class LikelyPick(DomainModel):
    player_id: str
    name: str
    position: Position | None
    nfl_team: str | None = None
    probability: float = Field(ge=0, le=1)


UPCOMING_LIKELY = 3
"""Likeliest players listed per upcoming pick."""


@dataclass(frozen=True)
class ClockOdds:
    """What was to be expected of the pick on the clock, from the picks before it."""

    chances: Mapping[str, float]
    """Player id (as the average-pick table has it) -> chance, likeliest first."""
    by_average_pick: tuple[str, ...]
    """The next :data:`UPCOMING_LIKELY` players by average pick who fit the team."""


class UpcomingPickOutlook(DomainModel):
    """One of the other teams' picks before the manager's next turn, and who it is
    likely to take."""

    pick_no: int = Field(ge=1)
    manager_id: str
    team_slot: int = Field(ge=1)
    """The draft slot of the team making the pick: its own column on the board. For a
    traded pick that is the new owner's slot, not the column the pick sits in."""
    likely: tuple[LikelyPick, ...] = Field(default=(), max_length=UPCOMING_LIKELY)
    """Likeliest first: the share of simulated drafts in which this pick took him,
    so each counts what the picks before it may already have taken."""


class OpponentOutlook(DomainModel):
    manager_id: str
    picks_before_next: int
    """How many picks this team makes before the manager's next pick."""
    style_probabilities: tuple[float, ...]
    """Probability that each draft style makes this team's next pick (empty for models
    without styles)."""
    autopick_probability: float | None = None
    """Chance this team's next pick is made off the list, if the model has that style.
    With switching rates it moves pick by pick: a manager who walks away mid-draft
    shows up within a pick or two, and so does one who comes back."""
    presence: Presence = Presence.AUTO
    """What the user said about this team (see :class:`Presence`). Anything but
    ``auto`` overrides the model's reading: the probabilities above then show the
    user's word, not the picks."""


class AvailabilityReport(DomainModel):
    draft_id: str
    engine_version: int
    manager_id: str
    model_name: str
    adp_key: str
    room_list_used: bool = False
    """True if the autopick style ranked the players by the draft room's own list
    (the one the platform's autopick drafts from) instead of by the ADP table."""
    runs: int
    on_the_clock: bool
    """True if it is this manager's turn right now."""
    next_pick_no: int | None
    following_pick_no: int | None
    picks_before_next: int
    picks_before_following: int | None
    after_pick_no: int | None = None
    """The manager's pick after the following one, if there is one."""
    picks_before_after: int | None = None
    players: tuple[PlayerOdds, ...]
    """Every player still on the board that the ADP table knows, best ADP first."""
    opponents: tuple[OpponentOutlook, ...]
    current_pick_likely: tuple[LikelyPick, ...] = ()
    """The likeliest picks for the team on the clock right now (empty if that is this
    manager, or the draft is over)."""
    upcoming_picks: tuple[UpcomingPickOutlook, ...] = ()
    """Every other team's pick before this manager's next turn, in order. On this
    manager's own turn: the picks between it and the one after, counted as if the
    manager takes nobody (after two turns in a row, the picks that follow both).
    Empty when there is none to count."""
    unknown_players_drafted: int = 0
    """Picks so far of players the ADP table doesn't know (they still fill rosters)."""
    players_from_list: int = 0
    """Players predicted with a place taken from the draft room's list because the ADP
    table doesn't have them (next season's rookies, for a draft that stands in last
    season's table; see :func:`~ontheclock.prediction.adp.fill_from_list`)."""
    position_limits: dict[Position, int] = Field(default_factory=dict)
    """The position limits this prediction held every team to: a team that has this
    many players of a position is given no chance of taking another. Empty when the
    draft enforces none. A limit the draft itself has broken is not listed and not
    applied."""
    odds_corrected: bool = False
    """True if the odds went through the model's availability correction (fitted on
    real drafts, see ``prediction/calibration.py``); False means they are the raw
    share of simulated drafts."""
    history: HistoryReport | None = None
    """Which past drafts set the managers' starting styles, if any were looked up."""
    marks_waiting: bool = False
    """True when the account's autopick marks have no simulation of their own yet (the
    server runs only a few different sets per draft at once): these are the shared
    odds, without them, until a place is free. Never set by the predictor itself."""
    picks_from: Literal["sleeper", "ffc"] = Field(
        default="sleeper",
        exclude_if=lambda v: v == "sleeper",
        json_schema_extra={"x-omitted": True},
    )
    """Whose average picks ``players`` holds (#2918); left out for Sleeper's. Never set by
    the predictor itself."""


# ------------------------------------------------------------------------- loading


TEAM_RANGE = (MIN_TEAMS, MAX_TEAMS)


AUCTION_NOT_PREDICTED = "auction drafts are not predicted yet"


LIVE_MAX_ROUNDS = 30
"""The deepest board predicted live, deeper than the boards the models are trained on
(:data:`~ontheclock.prediction.dataset.MAX_ROUNDS`).

Boards of 23 rounds or more draft differently enough to stay out of ADP and training, but
the served model still predicts them, a little worse than ordinary ones. Chance a player lasts
to the team's following pick, model trained on 2024, ADP from boards of up to 22 rounds
(2025 and 2026 Brier): superflex with no kicker or defense, 23-30 rounds 0.121 and 0.141,
14-22 rounds 0.117 and 0.124. Even so, with these odds the advice gained 70 points a season over
advice without them on 288 held-back deep drafts in best-ball scoring, and 83 with weekly
lineups and a waiver wire (issue #511). Deeper than 30 is not measured: the replay stops
there."""


def live_max_rounds(trained: int | None) -> int | None:
    """The deepest board to predict for models trained on boards of up to ``trained``
    rounds: at least :data:`LIVE_MAX_ROUNDS` (``None``: no limit)."""
    return None if trained is None else max(trained, LIVE_MAX_ROUNDS)


def check_predictable(
    context: DraftContext,
    *,
    max_rounds: int | None = LIVE_MAX_ROUNDS,
    team_range: tuple[int, int] | None = TEAM_RANGE,
) -> None:
    """Raise :class:`PredictionUnavailableError` if this draft can't be predicted.
    ``max_rounds`` is the deepest board to predict (see :func:`live_max_rounds`) and
    ``team_range`` the smallest and largest league the models were fitted on (``None``:
    no limit)."""
    if context.settings.draft_type is DraftType.AUCTION:
        raise PredictionUnavailableError(AUCTION_NOT_PREDICTED)
    # The models were fitted on redraft and keeper drafts of offensive players. For
    # anything else they would give confident numbers about a draft they know nothing
    # of, so say so instead (the same rules as the training corpus).
    label = (context.scoring.platform_label or "").lower()
    if context.league_kind is LeagueKind.DYNASTY or "dynasty" in label:
        raise PredictionUnavailableError("dynasty drafts are not predicted yet")
    if "idp" in label or any(context.roster.slots.get(slot) for slot in IDP_SLOTS):
        raise PredictionUnavailableError("IDP drafts are not predicted yet")
    teams = context.settings.teams
    if team_range is not None and not team_range[0] <= teams <= team_range[1]:
        raise PredictionUnavailableError(
            f"drafts with {teams} teams are not predicted yet "
            f"(the models were fitted on {team_range[0]} to {team_range[1]})"
        )
    rounds = context.settings.rounds
    if max_rounds is not None and rounds > max_rounds:
        # Only as deep as the predictions were measured (LIVE_MAX_ROUNDS).
        raise PredictionUnavailableError(
            f"drafts of more than {max_rounds} rounds are not predicted yet (this one has {rounds})"
        )
    scoring = context.scoring
    if not scoring_in_range(scoring.points_per_reception, scoring.te_reception_bonus):
        raise PredictionUnavailableError("this league's reception scoring is out of range")
    slots = set(context.slot_to_manager_id)
    if slots and slots != set(range(1, context.settings.teams + 1)):
        raise PredictionUnavailableError("not every draft slot has a team yet")
    if not context.has_pick_order:
        raise PredictionUnavailableError("the draft order has not been set")
    # A traded pick can belong to a team that has no column on the board (it left the
    # league, or the league has more teams than the draft). We have no roster to predict
    # for it, so say so instead of failing halfway through.
    drafting = set(context.slot_to_manager_id.values())
    for pick_no in range(1, context.settings.total_picks + 1):
        owner = context.owner_of_pick(pick_no)
        if owner not in drafting:
            raise PredictionUnavailableError(
                f"pick {pick_no} belongs to a team with no draft slot ({owner})"
            )


def adp_for(book: AdpBook, context: DraftContext) -> AdpTable:
    """The ADP table for a live draft: its season and scoring format, everything known
    so far.

    A draft held before anyone has drafted for its season (a mock draft in December
    for next year) has no table of its own. It gets the latest earlier season's, in
    its scoring format: last season's draft positions are the best guide there is to
    where players go, and the table's ``key`` (shown in every report as ``adp_key``)
    says which season it is. At most :data:`MAX_SEASONS_BACK` seasons old, and never
    a later season's: that would be the future."""
    bucket = scoring_bucket(context.scoring.points_per_reception, context.roster.is_superflex)
    table = book.lookup(context.season, bucket)
    if table is None or not table.entries:
        table = _latest_earlier(book, context.season, bucket)
    if table is None or not table.entries:
        have = sorted(key for key in book.tables if "@" not in key)
        raise PredictionUnavailableError(
            f"no ADP for the {context.season} season, scoring {bucket} "
            f"(have: {', '.join(have) or 'none'})"
        )
    return table


MAX_SEASONS_BACK = 2
"""How old a stand-in ADP table may be: a draft for next season, on models fitted
before this season's drafts were in the corpus, is two back. Older than that and the
table is about other players' careers."""


def _latest_earlier(book: AdpBook, season: str, bucket: str) -> AdpTable | None:
    """The whole-season table of the latest season before ``season`` that has one
    with players in it, for ``bucket`` (or that season's table for every format)."""
    if not season.isdecimal():
        return None
    earlier = sorted(
        {
            int(key.split("/", 1)[0])
            for key in book.tables
            if "@" not in key and key.split("/", 1)[0].isdecimal()
        },
        reverse=True,
    )
    for year in earlier:
        if not 0 < int(season) - year <= MAX_SEASONS_BACK:
            continue
        table = book.lookup(str(year), bucket)
        if table is not None and table.entries:
            return table
    return None


REFRESH_STAND_IN = 1.0
"""How far a stand-in table (an earlier season's, see :func:`adp_for`) moves to the
room's list: all the way. Measured on 240 real 2025 drafts predicted with the 2024
table (docs/ROOM_LIST_ADP.md)."""
REFRESH_SAME_SEASON = 0.5
"""How far the draft's own season's table moves to the room's list: half way (the
same measurement, with the 2025 table as it stood the week before each draft)."""


def _is_stand_in(table: AdpTable, season: str | None) -> bool:
    """True if ``table`` is an earlier season's than ``season`` (its key starts with
    the season it covers, e.g. ``2026/ppr``)."""
    if season is None:
        return False
    return table.key.split("/", 1)[0].split("@", 1)[0] != season


def load_predictor(
    models_dir: Path,
    context: DraftContext,
    *,
    model: str = "archetypes",
    runs: int = 5000,
) -> LivePredictor:
    """A predictor for ``context`` from what ``ontheclock predict train --out`` wrote:
    ``<model>.json``, ``adp.json`` and, for the deepest board and the league sizes
    trained on, ``report.json``."""
    max_rounds = live_max_rounds(trained_max_rounds(models_dir))
    team_range = trained_team_range(models_dir)
    check_predictable(context, max_rounds=max_rounds, team_range=team_range)
    model_path = models_dir / f"{model}.json"
    if not model_path.is_file():
        raise PredictionUnavailableError(f"missing {model_path}")
    book = load_book(models_dir)
    return LivePredictor(
        load_model(model_path),
        adp_for(book, context),
        runs=runs,
        max_rounds=max_rounds,
        team_range=team_range,
    )


def load_book(models_dir: Path) -> AdpBook:
    """The ADP tables ``ontheclock predict train --out`` wrote (one per season and
    scoring format)."""
    adp_path = models_dir / "adp.json"
    if not adp_path.is_file():
        raise PredictionUnavailableError(f"missing {adp_path}")
    return AdpBook.from_dict(json.loads(adp_path.read_text()))


# ----------------------------------------------------------------------- predictor


@dataclass(frozen=True)
class LiveState:
    """A live draft as the models see it, rebuilt from the engine."""

    universe: Universe
    spec: DraftSpec
    teams: dict[str, int]
    """Manager id -> 0-based team index (the board column)."""
    state: BatchState
    """After every pick made so far."""
    log_posteriors: dict[int, Array]
    """Team index -> the model's belief about the team given its picks (see
    :meth:`LogitMixture.start`; empty for models without styles)."""
    unknown_players_drafted: int
    model: PickModel
    """The model as it reads this room: the predictor's own, or in a room with
    computer seats that model with the computer's style
    (:func:`~ontheclock.prediction.cpu_seats.model_for_room`)."""
    starts: dict[int, Array] = field(default_factory=dict)
    """Team index -> the belief it started from."""
    apart: dict[int, Apart] = field(default_factory=dict)
    """Team index -> how its past drafts set it apart from the room (teams that started
    from past drafts, for a model that shares beliefs across the room)."""
    offsets: dict[int, NDArray[np.float32]] = field(default_factory=dict)
    """Team index -> its per-player "own guys" offsets (:mod:`ontheclock.prediction.leans`),
    for the teams whose manager has earlier drafts this season; empty for a model
    without lean weights."""

    def beliefs(self) -> Mapping[int, Array]:
        """:attr:`log_posteriors` as they are turned into pick odds: shared across the
        room for a model that does that (see :mod:`ontheclock.prediction.room`)."""
        if not isinstance(self.model, LogitMixture):
            return self.log_posteriors
        return shared_beliefs(self.model, self.log_posteriors, self.starts, self.apart)


@dataclass(frozen=True)
class _Basis:
    """What a :class:`LiveState` was rebuilt from, apart from the picks: the state may
    be carried forward only while all of it is as it was."""

    model: PickModel = field(compare=False)
    """Compared as the same object or not (its arrays can't be compared with ``==``)."""
    adp: AdpTable
    max_rounds: int | None
    team_range: tuple[int, int] | None
    context: DraftContext
    priors: dict[str, bytes]
    same_league: frozenset[str] | None
    """Whose priors are from this league's own past drafts; ``None``: not said."""
    leans: dict[str, object] | None
    """Each manager's earlier-drafts lean, by manager id; ``None``: none."""
    room_list: object
    before: tuple[tuple[str, str, Position | None], ...]
    """Kept players: (team, player, position), from before the draft or its board."""


_PickKey = tuple[int, str, str, Position | None, bool | None]
"""Everything a replay reads of one pick (a keeper pick is in ``_Basis.before`` too)."""


@dataclass(frozen=True)
class _Held:
    basis: _Basis
    picks: tuple[_PickKey, ...]
    live: LiveState


def _lean_offsets(
    model: PickModel, leans: Mapping[str, Lean], teams: Mapping[str, int], universe: Universe
) -> dict[int, NDArray[np.float32]]:
    """Team index -> its manager's per-player offsets, for the managers that have a lean
    and a model that carries weights for it (none otherwise)."""
    if not isinstance(model, LogitMixture) or model.leans is None:
        return {}
    found: dict[int, NDArray[np.float32]] = {}
    for manager_id, lean in leans.items():
        offset = lean_offset(model.leans, lean, universe)
        if offset is not None and manager_id in teams:
            found[teams[manager_id]] = offset
    return found


def _packed(limits: NDArray[np.int64] | None) -> bytes | None:
    """Position limits as something to compare."""
    return None if limits is None else limits.tobytes()


class RebuildMemo:
    """One draft's last rebuilt state, so that the next prediction only replays the
    picks made since (:meth:`LivePredictor.predict`). The caller owns it, one per draft,
    and drops it with the draft. What it holds is never changed, only replaced whole,
    so predictions on several threads may share it."""

    __slots__ = ("_held",)

    def __init__(self) -> None:
        self._held: _Held | None = None


class LivePredictor:
    """Availability for live drafts from one fitted model and one ADP table."""

    def __init__(
        self,
        model: PickModel,
        adp: AdpTable,
        *,
        runs: int = 5000,
        likely_picks: int = 8,
        player_id_of: Callable[[PlayerRef], str] = lambda player: player.platform_id,
        max_rounds: int | None = LIVE_MAX_ROUNDS,
        team_range: tuple[int, int] | None = TEAM_RANGE,
    ) -> None:
        """``player_id_of`` maps a pick's player to the id used in the ADP table (for
        Sleeper they are the same id). ``max_rounds`` and ``team_range`` as in
        :func:`check_predictable`."""
        if not 1 <= runs <= MAX_RUNS:
            raise ValueError(f"runs must be in 1..{MAX_RUNS}")
        if not adp.entries:
            raise ValueError("the ADP table is empty")
        self.model = model
        self.adp = adp
        self._known = frozenset(e.player_id for e in adp.entries)
        self.runs = runs
        self.likely_picks = likely_picks
        self.max_rounds = max_rounds
        self.team_range = team_range
        self._player_id_of = player_id_of

    # ------------------------------------------------------------------ set-up

    def table_for(
        self, room_list: Mapping[str, float] | None = None, season: str | None = None
    ) -> AdpTable:
        """The ADP table brought up to date by the room's list (see
        :func:`~ontheclock.prediction.adp.fill_from_list`): the players it lacks are
        added (next season's rookies, for a draft that stands in last season's table),
        and every player's ADP moves towards the list's order, all the way for a
        stand-in table from an earlier season than the draft's ``season``
        (:data:`REFRESH_STAND_IN`), part of the way for the season's own
        (:data:`REFRESH_SAME_SEASON`). With a stand-in table, players the list doesn't
        place also move behind the ones it does. Only a :class:`RoomList` names its
        players; with anything else, the table as it is."""
        if not isinstance(room_list, RoomList) or not room_list.players:
            return self.adp
        stand_in = _is_stand_in(self.adp, season)
        # Worked out at every prediction: a few milliseconds at most on 1,500 players.
        return fill_from_list(
            self.adp,
            room_list.players,
            refresh=REFRESH_STAND_IN if stand_in else REFRESH_SAME_SEASON,
            unlisted_last=stand_in,
        )

    def _universe(
        self, context: DraftContext, room_list: Mapping[str, float] | None = None
    ) -> Universe:
        table = self.table_for(room_list, context.season)
        size = universe_size_for(context.settings.total_picks, len(table.entries))
        universe = Universe.from_adp(table, size=size)
        return universe.with_list(room_list) if room_list else universe

    @staticmethod
    def _teams(context: DraftContext) -> dict[str, int]:
        """Manager id -> 0-based team index (the board column)."""
        return {manager_id: slot - 1 for slot, manager_id in context.slot_to_manager_id.items()}

    def _spec(self, context: DraftContext, teams: Mapping[str, int]) -> DraftSpec:
        settings = context.settings
        order = [teams[context.owner_of_pick(n)] for n in range(1, settings.total_picks + 1)]
        return DraftSpec.build(
            teams=settings.teams,
            rounds=settings.rounds,
            roster_slots=context.roster.slots,
            draft_type=settings.draft_type,
            reversal_round=settings.reversal_round,
            order=order,
            position_limits=context.roster.position_limits,
        )

    def _drafted(self, engine: DraftEngine, teams: Mapping[str, int]) -> NDArray[np.int64]:
        """(teams, G) how many players of each position group every team has drafted,
        counted the way :meth:`rebuild` replays the picks. Kept players are not counted
        towards a limit (see :meth:`BatchState.open_to`)."""
        counts = np.zeros((len(teams), G), dtype=np.int64)
        for pick in engine.picks:
            owner = teams.get(pick.manager.platform_id)
            if owner is not None and not pick.is_keeper:
                counts[owner, group_of(pick.player.position)] += 1
        return counts

    def rebuild(
        self,
        engine: DraftEngine,
        priors: Mapping[str, Array] | None = None,
        room_list: Mapping[str, float] | None = None,
    ) -> LiveState:
        """The prediction state after every pick so far, and each team's style
        probabilities given its picks. ``priors`` and ``room_list`` as in
        :meth:`predict`."""
        context = engine.context
        check_predictable(context, max_rounds=self.max_rounds, team_range=self.team_range)
        teams = self._teams(context)
        universe = self._universe(context, room_list)
        spec = self._spec(context, teams)
        if spec.limits is not None:
            # A limit some team is already over is not one the draft room enforces.
            kept = limits_kept(spec.limits, self._drafted(engine, teams))
            if kept is not spec.limits:
                spec = replace(spec, limits=kept)
                log.debug(
                    "draft %s has gone past its own position limits; still applying %s",
                    context.draft_id,
                    {position.value: n for position, n in spec.position_limits.items()},
                )
        same_league = priors.same_league if isinstance(priors, Starts) else None
        leans = priors.leans if isinstance(priors, Starts) else {}
        priors = priors or {}
        model = model_for_room(self.model, context)
        state = BatchState(spec, universe.size)
        posteriors: dict[int, Array] = {}
        bases: dict[int, Array] = {}
        if isinstance(model, LogitMixture):
            features = live_features(context)
            for manager_id, team in teams.items():
                # A seat the platform says no account holds starts as such seats do.
                empty = context.manager(manager_id).has_account is False
                base = model.shares_for(empty_seat=empty, format_features=features)
                prior = np.asarray(priors.get(manager_id, base), dtype=np.float64)
                if prior.shape != model.log_prior.shape:
                    raise ValueError(f"prior for {manager_id!r} has the wrong number of styles")
                posteriors[team] = model.start(prior)
                if manager_id in priors:
                    bases[team] = model.start(base)
        starts = dict(posteriors)
        apart: dict[int, Apart] = {}
        if isinstance(model, LogitMixture) and same_league is not None:
            league = {teams[m] for m in same_league if m in teams}
            apart = stand_apart(model, starts, bases, league)
        offsets = _lean_offsets(model, leans, teams, universe)
        unknown = 0
        # Keepers first, whether they sit on a roster or on the board as a keeper pick.
        for team_state in engine.snapshot().teams:
            for entry in team_state.entries:
                if not entry.is_keeper:
                    continue
                index = universe.index.get(self._player_id_of(entry.player), -1)
                owner = teams.get(team_state.manager_id)
                if owner is None:  # kept by a team that has no draft slot: just gone
                    if index >= 0:
                        state.available[:, index] = False
                    continue
                # The engine may not know a kept player's position; the ADP table does.
                group = (
                    int(universe.group[index]) if index >= 0 else group_of(entry.player.position)
                )
                state.seed_roster(owner, index, group)
        for pick in engine.picks:
            unknown += self._record(model, universe, state, teams, posteriors, pick, offsets)
        return LiveState(
            universe, spec, teams, state, posteriors, unknown, model, starts, apart, offsets
        )

    def _remembered(
        self,
        engine: DraftEngine,
        priors: Mapping[str, Array] | None,
        room_list: Mapping[str, float] | None,
        memo: RebuildMemo,
    ) -> LiveState:
        """:meth:`rebuild`, carrying ``memo``'s state forward when nothing it was built
        from has changed and no earlier pick has."""
        basis = self._basis(engine, priors, room_list)
        picks = engine.picks
        keys = tuple(
            (
                pick.pick_no,
                pick.manager.platform_id,
                self._player_id_of(pick.player),
                pick.player.position,
                _account_known(pick),
            )
            for pick in picks
        )
        held = memo._held
        live: LiveState | None = None
        if (
            held is not None
            and held.basis.model is basis.model
            and held.basis == basis
            and keys[: len(held.picks)] == held.picks
        ):
            live = held.live
            # A limit broken by the new picks changes what the earlier ones meant.
            limits = self._spec(engine.context, live.teams).limits
            if limits is not None:
                limits = limits_kept(limits, self._drafted(engine, live.teams))
            if _packed(limits) != _packed(live.spec.limits):
                live = None
            elif len(picks) > len(held.picks):
                live = self.advance(live, picks[len(held.picks) :])
        if live is None:
            live = self.rebuild(engine, priors, room_list)
        memo._held = _Held(basis, keys, live)
        return live

    def _basis(
        self,
        engine: DraftEngine,
        priors: Mapping[str, Array] | None,
        room_list: Mapping[str, float] | None,
    ) -> _Basis:
        listed: object = None
        if isinstance(room_list, RoomList) and room_list:
            listed = room_list.players  # (the places follow from the players)
        elif room_list:
            listed = dict(room_list)
        return _Basis(
            model=self.model,
            adp=self.adp,
            max_rounds=self.max_rounds,
            team_range=self.team_range,
            context=engine.context,
            priors={
                manager_id: np.asarray(prior, dtype=np.float64).tobytes()
                for manager_id, prior in (priors or {}).items()
            },
            same_league=priors.same_league if isinstance(priors, Starts) else None,
            leans=dict(priors.leans) if isinstance(priors, Starts) else None,
            room_list=listed,
            before=tuple(
                (team.manager_id, self._player_id_of(entry.player), entry.player.position)
                for team in engine.snapshot().teams
                for entry in team.entries
                if entry.is_keeper
            ),
        )

    def advance(self, live: LiveState, picks: Iterable[DraftPick]) -> LiveState:
        """``live`` after ``picks`` as well: the picks made since it was rebuilt, in
        order. The same as :meth:`rebuild` on the later engine, without replaying the
        whole draft, for a caller that sees every pick (a simulated draft). It does not
        look at position limits again (see :meth:`rebuild`). ``live`` is not changed."""
        state = live.state.copy()
        posteriors = dict(live.log_posteriors)
        unknown = live.unknown_players_drafted
        for pick in picks:
            unknown += self._record(
                live.model, live.universe, state, live.teams, posteriors, pick, live.offsets
            )
        return replace(
            live, state=state, log_posteriors=posteriors, unknown_players_drafted=unknown
        )

    def _record(
        self,
        model: PickModel,
        universe: Universe,
        state: BatchState,
        teams: Mapping[str, int],
        posteriors: dict[int, Array],
        pick: DraftPick,
        offsets: Mapping[int, NDArray[np.float32]] | None = None,
    ) -> int:
        """Apply one pick to ``state`` and ``posteriors``; 1 if its player is not in the
        universe, else 0. Kept players are placed by :meth:`rebuild` instead."""
        if pick.is_keeper:
            return 0
        index = universe.index.get(self._player_id_of(pick.player), -1)
        if index >= 0 and not state.available[0, index]:
            index = -1  # kept or drafted twice (the engine records the anomaly)
        owner = teams.get(pick.manager.platform_id)
        if owner is None:  # a pick by a team that isn't in the draft: just remove him
            if index >= 0:
                state.available[:, index] = False
            return 0
        if index >= 0 and isinstance(model, LogitMixture):
            per_style = model.component_log_probs(
                universe,
                state,
                owner,
                pick.pick_no,
                None if offsets is None else offsets.get(owner),
            )
            posteriors[owner] = model.update(
                posteriors[owner], per_style[:, 0, index], account_known=_account_known(pick)
            )
        state.apply(owner, index, group_of(pick.player.position))
        return int(index < 0)

    # ----------------------------------------------------------------- predict

    def clock_odds(
        self,
        engine: DraftEngine,
        *,
        manager_id: str | None = None,
        priors: Mapping[str, Array] | None = None,
        room_list: Mapping[str, float] | None = None,
        memo: RebuildMemo | None = None,
    ) -> ClockOdds | None:
        """The odds of every player for the pick on the clock, whoever makes it (the
        numbers behind ``current_pick_likely``), and the next players by average pick
        who fit that team. Only the picks in ``engine`` are read. ``manager_id``: who
        makes it, when that is known better than from the order. ``None`` when nobody is
        on the clock. The other arguments are :meth:`predict`'s."""
        current = engine.on_the_clock()
        live = (
            self.rebuild(engine, priors, room_list)
            if memo is None
            else self._remembered(engine, priors, room_list, memo)
        )
        owner = manager_id if manager_id is not None or current is None else current.manager_id
        if current is None or owner not in live.teams:
            return None
        team, universe = live.teams[owner], live.universe
        if isinstance(live.model, LogitMixture):
            log_p = live.model.log_probs(
                universe,
                live.state,
                team,
                current.pick_no,
                log_posterior=self._held(live.model, live.beliefs(), {})[team],
                lean=live.offsets.get(team),
            )
        else:
            log_p = live.model.log_probs(universe, live.state, team, current.pick_no)
        log_p = np.asarray(log_p).reshape(-1)
        order = np.argsort(-log_p, kind="stable")
        # The universe is in order of average pick.
        fits = np.flatnonzero(_fitting(live, team))[:UPCOMING_LIKELY]
        return ClockOdds(
            chances={
                universe.player_ids[j]: float(np.exp(log_p[j])) for j in order if log_p[j] > -np.inf
            },
            by_average_pick=tuple(universe.player_ids[j] for j in fits),
        )

    def predict(
        self,
        engine: DraftEngine,
        manager_id: str,
        *,
        rng: np.random.Generator | None = None,
        priors: Mapping[str, Array] | None = None,
        history: HistoryReport | None = None,
        stop: Callable[[], bool] | None = None,
        presence: Mapping[str, Presence] | None = None,
        room_list: Mapping[str, float] | None = None,
        memo: RebuildMemo | None = None,
    ) -> AvailabilityReport:
        """Availability for ``manager_id`` at their next three picks.

        ``room_list``: the draft room's own list, the one its autopick drafts from, as
        each player's place on it by the id the ADP table uses (lower is earlier). The
        autopick style then ranks the players by it, both in reading the picks made
        and in simulating the ones to come; the other styles still go by the ADP
        table. Without it (or with a list that places too few of the table's
        players) autopick is taken to follow the ADP order, as the model was fitted.

        ``presence``: what the user said about who is picking for a manager id, over
        what the model reads from the picks (see :meth:`LogitMixture.hold`). Managers
        not named, and ids not in this draft, are left to the model.

        ``priors`` gives starting log-probabilities over draft styles per manager id
        (from :func:`ontheclock.prediction.priors.starting_points`); managers without
        one start from the model's population shares. ``history`` is that function's
        report, passed through to the result so the user can see what was matched.
        ``stop`` is passed to the simulation (see :func:`simulate_availability`).

        ``memo``: kept by the caller from one prediction of a draft to the next, so
        that only the new picks are replayed. The report is the same without it.
        """
        context = engine.context
        if stop is not None and stop():
            raise SimulationStopped  # before the pass over the picks so far, too
        live = (
            self.rebuild(engine, priors, room_list)
            if memo is None
            else self._remembered(engine, priors, room_list, memo)
        )
        teams, universe, spec, model = live.teams, live.universe, live.spec, live.model
        if manager_id not in teams:
            raise KeyError(f"no manager {manager_id!r} in draft {context.draft_id}")
        me = teams[manager_id]
        state = live.state
        said = {teams[m]: word for m, word in (presence or {}).items() if m in teams}
        posteriors = self._held(model, live.beliefs(), said)

        first, second, third, my_picks = _turns(engine, teams, me)
        current = engine.on_the_clock()
        on_the_clock = current is not None and teams[current.manager_id] == me
        next_pick_no = my_picks[0] if my_picks else None
        following_pick_no = my_picks[1] if len(my_picks) > 1 else None
        after_pick_no = my_picks[2] if len(my_picks) > 2 else None
        ahead = [*first, *second, *third]
        # On the clock the first window is empty, and so is the second between two turns
        # in a row: the picks to name are the first that any other team makes.
        counted = first or (second or third if on_the_clock else [])

        correction = model.availability_calibration if isinstance(model, LogitMixture) else None
        picked: Array | None = None
        p_next = np.ones(universe.size)
        p_following: Array | None = None
        p_after: Array | None = None
        if next_pick_no is not None:
            result = simulate_availability(
                model,
                universe,
                state,
                ahead,
                runs=self.runs,
                rng=rng,
                log_posteriors=posteriors,
                offsets=live.offsets,
                checkpoints=[len(first), len(first) + len(second)],
                count_picks=len(counted),
                stop=stop,
            )
            picked = result.picked
            if result.at_checkpoints is None:  # pragma: no cover - requested just above
                raise RuntimeError("simulation returned no checkpoint")
            # Still there after the first window, after the second, and at the end.
            there = [*result.at_checkpoints, result.p_available]
            if correction is not None:
                there = _corrected(there, (first, second, third), correction, universe, spec)
            p_next = there[0]
            p_following = there[1] if following_pick_no is not None else None
            p_after = there[2] if after_pick_no is not None else None

        expected = universe.expected_pick(spec.teams)
        players = tuple(
            PlayerOdds(
                player_id=universe.player_ids[j],
                name=universe.names[j],
                position=POSITION_GROUPS[int(universe.group[j])],
                nfl_team=universe.nfl_team(int(j)),
                adp=round(float(expected[j]), 1),
                p_next=float(np.clip(p_next[j], 0.0, 1.0)),
                p_following=None if p_following is None else float(np.clip(p_following[j], 0, 1)),
                p_after=None if p_after is None else float(np.clip(p_after[j], 0, 1)),
            )
            for j in np.flatnonzero(state.available[0])
        )
        return AvailabilityReport(
            draft_id=context.draft_id,
            engine_version=engine.version,
            manager_id=manager_id,
            model_name=self.model.name,
            adp_key=self.adp.key,
            room_list_used=universe.list_order is not None
            and isinstance(model, LogitMixture)
            and model.autopick is not None,
            runs=self.runs if next_pick_no is not None else 0,
            on_the_clock=on_the_clock,
            next_pick_no=next_pick_no,
            following_pick_no=following_pick_no,
            picks_before_next=len(first),
            picks_before_following=len(first) + len(second) if following_pick_no else None,
            after_pick_no=after_pick_no,
            picks_before_after=len(ahead) if after_pick_no else None,
            players=players,
            opponents=self._opponents(model, teams, me, first, posteriors, said),
            current_pick_likely=self._likely(
                model, engine, universe, state, teams, me, posteriors, live.offsets
            ),
            upcoming_picks=_upcoming(teams, universe, counted, picked),
            unknown_players_drafted=live.unknown_players_drafted,
            players_from_list=sum(pid not in self._known for pid in universe.player_ids),
            position_limits=spec.position_limits,
            odds_corrected=correction is not None and next_pick_no is not None,
            history=history,
        )

    def room_to_the_end(
        self,
        engine: DraftEngine,
        manager_id: str,
        *,
        runs: int,
        rng: np.random.Generator,
        priors: Mapping[str, Array] | None = None,
        presence: Mapping[str, Presence] | None = None,
        room_list: Mapping[str, float] | None = None,
        memo: RebuildMemo | None = None,
        stop: Callable[[], bool] | None = None,
    ) -> tuple[tuple[str, ...], NDArray[np.int64]]:
        """``(player ids, taken[run, player])``: the pick at which each player goes when
        every other team's pick after ``manager_id``'s next one is simulated to the end
        of the draft, our seat taking nobody (the whole-draft planner). Beliefs about the
        teams as :meth:`predict` uses them; no calibration."""
        live = (
            self.rebuild(engine, priors, room_list)
            if memo is None
            else self._remembered(engine, priors, room_list, memo)
        )
        if manager_id not in live.teams:
            raise KeyError(f"no manager {manager_id!r} in draft {engine.context.draft_id}")
        said = {live.teams[m]: word for m, word in (presence or {}).items() if m in live.teams}
        remaining = list(engine.remaining_picks())
        first = next((p.pick_no for p in remaining if p.manager_id == manager_id), None)
        upcoming = [
            (live.teams[p.manager_id], p.pick_no)
            for p in remaining
            if p.manager_id != manager_id and first is not None and p.pick_no > first
        ]
        taken = simulate_room(
            live.model,
            live.universe,
            live.state,
            upcoming,
            runs=runs,
            rng=rng,
            log_posteriors=self._held(live.model, live.beliefs(), said),
            offsets=live.offsets,
            stop=stop,
        )
        return live.universe.player_ids, taken

    def early_picks(
        self,
        engine: DraftEngine,
        rounds: int,
        *,
        priors: Mapping[str, Array] | None = None,
        rng: np.random.Generator | None = None,
        room_list: Mapping[str, float] | None = None,
    ) -> tuple[UpcomingPickOutlook, ...]:
        """Every pick still to come in the first ``rounds`` rounds, with the players
        each took most often in the simulation: the scouting report's "who they'll take
        in rounds 1-2" before the draft (:mod:`ontheclock.scouting`). ``priors`` as in
        :meth:`predict`.

        ``room_list`` is used only when the ADP table is an earlier season's than the
        draft's, to bring it up to date as :meth:`predict` does: with the season's own
        table the report is made from that alone."""
        context = engine.context
        if not _is_stand_in(self.adp, context.season):
            room_list = None
        live = self.rebuild(engine, priors, room_list)
        last = min(rounds * context.settings.teams, context.settings.total_picks)
        made = {pick.pick_no for pick in engine.picks}
        ahead = [
            (live.teams[context.owner_of_pick(n)], n) for n in range(1, last + 1) if n not in made
        ]
        if not ahead:
            return ()
        result = simulate_availability(
            live.model,
            live.universe,
            live.state,
            ahead,
            runs=self.runs,
            rng=rng,
            log_posteriors=live.beliefs(),
            offsets=live.offsets,
            count_picks=len(ahead),
        )
        return _upcoming(live.teams, live.universe, ahead, result.picked)

    @staticmethod
    def _held(
        model: PickModel, posteriors: Mapping[int, Array], said: Mapping[int, Presence]
    ) -> Mapping[int, Array]:
        """The beliefs with the user's word about a team put over the model's own."""
        if not said or not isinstance(model, LogitMixture):
            return posteriors
        return {
            team: model.hold(belief, said.get(team, Presence.AUTO))
            for team, belief in posteriors.items()
        }

    @staticmethod
    def _opponents(
        model: PickModel,
        teams: Mapping[str, int],
        me: int,
        first: list[tuple[int, int]],
        posteriors: Mapping[int, Array],
        said: Mapping[int, Presence],
    ) -> tuple[OpponentOutlook, ...]:
        has_autopick = isinstance(model, LogitMixture) and model.autopick is not None
        out = []
        for manager_id, team in sorted(teams.items(), key=lambda item: item[1]):
            if team == me:
                continue
            probs = (
                np.exp(model.weights(posteriors[team]))
                if isinstance(model, LogitMixture) and team in posteriors
                else np.zeros(0)
            )
            out.append(
                OpponentOutlook(
                    manager_id=manager_id,
                    picks_before_next=sum(1 for t, _ in first if t == team),
                    style_probabilities=tuple(round(float(p), 4) for p in probs),
                    autopick_probability=round(float(probs[-1]), 4) if has_autopick else None,
                    presence=said.get(team, Presence.AUTO),
                )
            )
        return tuple(out)

    def _likely(
        self,
        model: PickModel,
        engine: DraftEngine,
        universe: Universe,
        state: BatchState,
        teams: Mapping[str, int],
        me: int,
        posteriors: Mapping[int, Array],
        offsets: Mapping[int, NDArray[np.float32]] | None = None,
    ) -> tuple[LikelyPick, ...]:
        current = engine.on_the_clock()
        if current is None or teams[current.manager_id] == me or self.likely_picks < 1:
            return ()
        team = teams[current.manager_id]
        if isinstance(model, LogitMixture):
            log_p = model.log_probs(
                universe,
                state,
                team,
                current.pick_no,
                log_posterior=posteriors[team],
                lean=None if offsets is None else offsets.get(team),
            )
        else:
            log_p = model.log_probs(universe, state, team, current.pick_no)
        top = np.argsort(-log_p)[: self.likely_picks]
        return tuple(
            LikelyPick(
                player_id=universe.player_ids[j],
                name=universe.names[j],
                position=POSITION_GROUPS[int(universe.group[j])],
                nfl_team=universe.nfl_team(int(j)),
                probability=float(np.exp(log_p[j])),
            )
            for j in top
            if np.isfinite(log_p[j])
        )


def _fitting(live: LiveState, team: int) -> NDArray[np.bool_]:
    """The players ``team`` can use now: open to it, and of a use to its
    lineup. Kickers and defenses fit only while their own spot is open,
    and nobody else fits once the picks left are only enough for the open spots."""
    state, groups = live.state, live.universe.group
    need = lineup_need(live.spec, state.counts[0, team])
    left = live.spec.rounds - int(state.counts[0, team].sum())
    must = need.open_dedicated > 0
    useful = must.copy() if left <= int(need.open_dedicated.sum()) else np.ones_like(must)
    for position in (Position.K, Position.DEF):
        useful[group_of(position)] = need.open_dedicated[group_of(position)] > 0
    open_to: NDArray[np.bool_] = state.open_to(team, groups)[0]
    fits = open_to & useful[groups]
    return fits if fits.any() else open_to


def _account_known(pick: DraftPick) -> bool | None:
    """Whether the platform recorded an account for the pick, where it says (the
    corpus the switching rates were fitted on reads the same Sleeper field)."""
    return pick.account_recorded


def _turns(
    engine: DraftEngine, teams: Mapping[str, int], me: int
) -> tuple[list[tuple[int, int]], list[tuple[int, int]], list[tuple[int, int]], list[int]]:
    """The remaining picks around team ``me``'s next three turns: the other teams'
    picks (team, pick number) before its next pick, between that and the following
    one, and between the following one and the one after; then the team's own pick
    numbers (fewer than three near the end of the draft). A later window that leads
    to no pick of the team's is empty: there is no later turn to predict for. The
    first window is kept even then (every pick still to come, for a team that has
    none left): the report counts the picks before the next turn from it."""
    windows: tuple[list[tuple[int, int]], ...] = ([], [], [])
    mine: list[int] = []
    for upcoming in engine.remaining_picks():
        team = teams[upcoming.manager_id]
        if team == me:
            mine.append(upcoming.pick_no)
            if len(mine) == len(windows):
                break
        else:
            windows[len(mine)].append((team, upcoming.pick_no))
    for window in windows[max(1, len(mine)) :]:
        window.clear()
    return windows[0], windows[1], windows[2], mine


def _corrected(
    there: Sequence[Array],
    windows: Sequence[Sequence[tuple[int, int]]],
    correction: AvailabilityCalibration,
    universe: Universe,
    spec: DraftSpec,
) -> list[Array]:
    """``there`` (simulated odds of being left after each window in turn) with the
    fitted correction applied. Odds with no simulated pick before them are certain
    and stay so: the correction was fitted on windows in which somebody picks."""
    ahead = [pick for window in windows for pick in window]
    if not ahead:
        return list(there)
    # How far past his expected pick each player already is at the first pick the
    # simulation makes, as the correction was fitted.
    late = ahead[0][1] - universe.expected_pick(spec.teams)
    out: list[Array] = []
    simulated = 0
    for odds, window in zip(there, windows, strict=True):
        simulated += len(window)
        out.append(correction.apply(odds, late) if simulated else odds)
    return out


def _upcoming(
    teams: Mapping[str, int],
    universe: Universe,
    counted: Sequence[tuple[int, int]],
    picked: Array | None,
) -> tuple[UpcomingPickOutlook, ...]:
    """The other teams' next picks with the players each took most often in the
    simulation (``picked``: one row per pick in ``counted``, the first it made)."""
    if picked is None or not counted:
        return ()
    manager_of = {team: manager_id for manager_id, team in teams.items()}
    out = []
    for row, (team, pick_no) in zip(picked, counted, strict=True):
        slot = team + 1
        top = [int(j) for j in np.argsort(-row, kind="stable")[:UPCOMING_LIKELY] if row[j] > 0]
        out.append(
            UpcomingPickOutlook(
                pick_no=pick_no,
                manager_id=manager_of[team],
                team_slot=slot,
                likely=tuple(
                    LikelyPick(
                        player_id=universe.player_ids[j],
                        name=universe.names[j],
                        position=POSITION_GROUPS[int(universe.group[j])],
                        nfl_team=universe.nfl_team(j),
                        probability=float(np.clip(row[j], 0.0, 1.0)),
                    )
                    for j in top
                ),
            )
        )
    return tuple(out)
