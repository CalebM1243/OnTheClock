"""Replay a finished draft with one seat drafted by a strategy instead of its manager.

The other teams pick what they really picked (the "gone" rule; :func:`replay` also has
"line"). When the seat has already taken that player, the team takes a stand-in: the
player of the same position with the best ADP still on the board (the ADP known before
the draft's week), or the best by ADP of any position if none of his is left. That is the
usual way to replay a draft: everyone else keeps their plan, and only the players the seat
took are missing for them.

Only drafts that can be replayed faithfully are used: complete snake or linear drafts
of real redraft leagues (mock drafts are left out unless asked for), without kept
players, traded picks or defensive-player slots. :func:`left_out` says why a draft is
not used.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, Protocol, get_args

from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Platform, Position
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import (
    DraftContext,
    DraftPick,
    DraftSettings,
    Manager,
    PlayerRef,
    RosterRequirements,
    ScoringSettings,
)
from ontheclock.engine import DraftEngine
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import IDP_SLOTS

MAX_TEAMS = 20
MAX_ROUNDS = 30
"""Larger boards are left out: no real league is that big, and each one costs a replay
per seat."""

_SEEN = datetime(2000, 1, 1, tzinfo=UTC)
"""The time every replayed pick is stamped with (nothing reads it)."""

Room = Literal["gone", "line"]
"""How the rest of the room reacts to the seat's picks (see :func:`replay`)."""
ROOMS: tuple[Room, ...] = get_args(Room)


def manager_id(slot: int) -> str:
    return f"m{slot}"


def player_key(player_id: str) -> str:
    return f"sleeper:{player_id}"


def left_out(
    draft: CorpusDraft,
    *,
    include_mocks: bool = False,
    weeks: tuple[str, str] | None = None,
) -> str | None:
    """Why ``draft`` can't be replayed, or ``None`` if it can. ``weeks``: the first and
    last ISO week (``2025-W34``) a draft may start in."""
    return _league_left_out(draft, include_mocks, weeks) or _board_left_out(draft)


def _league_left_out(
    draft: CorpusDraft, include_mocks: bool, weeks: tuple[str, str] | None
) -> str | None:
    """Why the draft's settings rule it out, if they do."""
    if draft.draft_type not in (DraftType.SNAKE, DraftType.LINEAR):
        return "not a snake or linear draft"
    if draft.is_mock and not include_mocks:
        return "mock draft"
    if draft.league_kind not in (LeagueKind.REDRAFT, LeagueKind.MOCK):
        return "keeper or dynasty league"
    if not 2 <= draft.teams <= MAX_TEAMS or draft.rounds > MAX_ROUNDS:
        return "board too large"
    if any(draft.roster_slots.get(slot) for slot in IDP_SLOTS):
        return "defensive-player slots"
    label = (draft.scoring_type or "").lower()
    if "idp" in label or "dynasty" in label:
        return "defensive-player or dynasty rankings"
    starters = sum(n for slot, n in draft.roster_slots.items() if slot.is_starter)
    if not 1 <= starters <= draft.rounds:
        return "fewer rounds than starting slots"
    if weeks is not None:
        if draft.start_week is None:
            return "start week unknown"
        if not weeks[0] <= draft.start_week <= weeks[1]:
            return "outside the weeks asked for"
    return None


def _board_left_out(draft: CorpusDraft) -> str | None:
    """Why the picks made rule the draft out, if they do."""
    if any(pick.is_keeper for pick in draft.picks):
        return "kept players"
    numbers = [pick.pick_no for pick in draft.picks]
    if numbers != list(range(1, draft.total_picks + 1)):
        return "incomplete board"
    if len({pick.player_id for pick in draft.picks}) != len(draft.picks):
        return "a player taken twice"
    context = context_for(draft)
    for pick in draft.picks:
        if context.owner_of_pick(pick.pick_no) != manager_id(pick.team):
            return "traded picks"
    return None


def context_for(draft: CorpusDraft) -> DraftContext:
    """The draft as the live code sees it: one manager per board column (``m1`` ...).
    An auction keeps its budget."""
    teams = draft.teams
    return DraftContext(
        platform=Platform.SLEEPER,
        draft_id=draft.draft_hash,
        league_id=draft.league_hash,
        season=draft.season,
        league_kind=draft.league_kind,
        status=DraftStatus.DRAFTING,
        settings=DraftSettings(
            draft_type=draft.draft_type,
            teams=teams,
            rounds=draft.rounds,
            reversal_round=draft.reversal_round,
            auction_budget=draft.auction_budget if draft.draft_type is DraftType.AUCTION else None,
        ),
        managers=tuple(
            Manager(
                platform_id=manager_id(slot),
                draft_slot=slot,
                # Known before the first pick, as live: whether an account held the seat.
                has_account=draft.team_managers.get(slot) is not None,
            )
            for slot in range(1, teams + 1)
        ),
        slot_to_manager_id={slot: manager_id(slot) for slot in range(1, teams + 1)},
        roster=RosterRequirements(
            slots=draft.lineup, position_limits=dict(draft.position_limits or {})
        ),
        scoring=ScoringSettings(
            raw=dict(draft.scoring_table or {}),
            points_per_reception=draft.ppr,
            te_reception_bonus=draft.te_premium,
            platform_label=draft.scoring_type,
        ),
    )


@dataclass(frozen=True)
class Ranking:
    """Players best first (by ADP), with their positions, for picking stand-ins."""

    order: tuple[str, ...]
    positions: Mapping[str, Position | None]

    def best(
        self, taken: set[str], position: Position | None = None, *, allow: Callable[[str], bool]
    ) -> str | None:
        """The first player not ``taken`` (of ``position``, if given) that ``allow``
        accepts."""
        for player_id in self.order:
            if player_id in taken or not allow(player_id):
                continue
            if position is None or self.positions.get(player_id) is position:
                return player_id
        return None


class Drafter(Protocol):
    """A strategy: the player to take for ``manager`` at the pick on the clock.
    ``gone`` holds players that are off the board although no pick on the engine
    took them (see :func:`replay`)."""

    def choose(
        self, engine: DraftEngine, manager: str, gone: frozenset[str] = frozenset()
    ) -> PlayerRef: ...


@dataclass
class Replay:
    """A replayed draft."""

    seat: int
    rosters: dict[int, list[str]]
    """Board column -> the player ids it ended with, in pick order."""
    substitutions: int = 0
    """Picks of other teams that needed a stand-in."""
    seat_picks: list[str] = field(default_factory=list)
    gone: list[str] = field(default_factory=list)
    """The real manager's players that left the board at their real pick (the
    strategy had not taken them). Always empty under the "line" rule."""


class ReplayError(Exception):
    """A strategy chose a player that can't be taken."""


class TakenPlayerError(ReplayError):
    """The seat's strategy chose a player already taken (a fault in the strategy, not
    the board running out)."""


def replay(
    draft: CorpusDraft,
    seat: int,
    drafter: Drafter | None,
    *,
    players: Mapping[str, PlayerRef],
    ranking: Ranking,
    context: DraftContext | None = None,
    room: Room = "gone",
) -> Replay:
    """Replay ``draft`` with ``drafter`` making the picks of column ``seat``.

    ``drafter=None`` replays the draft as it happened. ``players``: what is known of
    every player by id (a player missing from it is built from the corpus pick).
    ``context``: the draft as the strategy sees it (default :func:`context_for`).

    ``room`` says what the other teams do once the seat drafts differently.

    ``"gone"``: they take the players they really took, and the players the seat's
    real manager took leave the board at the pick he took
    them, whether or not the strategy took them. Otherwise a strategy could pass on
    a player the real manager reached for and get him rounds later, because the
    other teams follow their real picks and nobody else would take him. Leaving
    them on the board would flatter every strategy against the real manager; taking
    them away errs the other way. At such a pick two players leave the board (his and
    the strategy's), so the board runs one shorter than the real room's did for every
    disagreement, which counts against any strategy that waits for a player.

    ``"line"``: every pick takes one player. Each other team takes a player of the
    position it really took: the first still there in the order the real room took
    that position, the seat's own real picks included. The real manager's reach goes
    to the next team picking his position, so a strategy can't have him rounds later.
    """
    if not 1 <= seat <= draft.teams:
        raise ValueError(f"seat {seat} is not a column of a {draft.teams}-team board")
    if room not in ROOMS:
        raise ValueError(f"room must be one of {', '.join(ROOMS)}")
    context = context or context_for(draft)
    engine = DraftEngine(context)
    taken: set[str] = set()
    result = Replay(seat=seat, rosters={slot: [] for slot in range(1, draft.teams + 1)})
    known: dict[str, PlayerRef] = dict(players)
    for pick in draft.picks:
        if pick.player_id not in known:
            known[pick.player_id] = PlayerRef(
                platform_id=pick.player_id,
                player_key=player_key(pick.player_id),
                name=pick.name,
                position=pick.position,
                nfl_team=pick.nfl_team,
            )

    # The "line" rule: each position's players in the order the real room took them.
    lines: dict[Position | None, list[str]] = {}
    for pick in draft.picks:
        lines.setdefault(pick.position, []).append(pick.player_id)

    gone: set[str] = set()
    for pick in draft.picks:
        if pick.team == seat and drafter is not None:
            player = drafter.choose(engine, manager_id(seat), frozenset(gone))
            if player.platform_id in taken:
                raise TakenPlayerError(
                    f"pick {pick.pick_no}: {player.platform_id} is already taken"
                )
            known.setdefault(player.platform_id, player)
            result.seat_picks.append(player.platform_id)
            passed = pick.player_id != player.platform_id and pick.player_id not in taken
            if room == "gone" and passed:
                gone.add(pick.player_id)
                taken.add(pick.player_id)
                result.gone.append(pick.player_id)
        elif (
            wanted := pick.player_id
            if room == "gone"
            else next((one for one in lines[pick.position] if one not in taken), None)
        ) is not None and wanted not in taken:
            player = known[wanted]
        else:
            stand_in = ranking.best(taken, pick.position, allow=known.__contains__)
            if stand_in is None:
                stand_in = ranking.best(taken, allow=known.__contains__)
            if stand_in is None:
                raise ReplayError(f"pick {pick.pick_no}: nobody is left to stand in")
            player = known[stand_in]
            result.substitutions += 1
        taken.add(player.platform_id)
        result.rosters[pick.team].append(player.platform_id)
        position = context.position_of(pick.pick_no)
        engine.apply(
            PickMade(
                pick=DraftPick(
                    platform=Platform.SLEEPER,
                    draft_id=context.draft_id,
                    pick_no=pick.pick_no,
                    round=position.round,
                    round_pick=position.round_pick,
                    draft_slot=position.slot,
                    manager=context.manager(manager_id(pick.team)),
                    player=player,
                    account_recorded=pick.picked_by_known,
                    observed_at=_SEEN,
                )
            )
        )
    return result


def ranking_from(
    order: Iterable[str],
    players: Mapping[str, PlayerRef],
    extra: Sequence[str] = (),
) -> Ranking:
    """A ranking of ``order`` and then ``extra`` (each player once)."""
    seen: dict[str, None] = {}
    for player_id in (*order, *extra):
        seen.setdefault(player_id, None)
    ids = tuple(seen)
    return Ranking(
        order=ids,
        positions={pid: players[pid].position if pid in players else None for pid in ids},
    )
