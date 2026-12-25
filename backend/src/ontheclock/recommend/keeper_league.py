"""Reading a Sleeper keeper league for the keeper calculator: its format, your team's
players, and what each would cost.

Sleeper has no keeper prices of its own: leagues set their own rule. The most common one
is used to fill the costs in, and the page lets the person change any of them: a player
costs the round he was drafted in last season (in an auction, his price), less
``rounds_earlier``; a player nobody drafted last season (a waiver pickup) has no cost
filled in.

"Last season's draft" is the newest complete draft of the league, or else of the league
it was renewed from (``previous_league_id``), so the same reading works for a league
before its new season starts and for the one renewed for next season.

Nothing is kept. League, team and player ids only go to Sleeper.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Literal

from pydantic import Field

from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.schemas import (
    SleeperDraft,
    SleeperLeague,
    SleeperPick,
    SleeperRoster,
)
from ontheclock.domain.enums import RosterSlot
from ontheclock.domain.models import DomainModel
from ontheclock.recommend.keepers import MAX_KEEPERS

MAX_LEAGUE_HOPS = 2
"""How far back through renewed leagues to look for a complete draft."""
Lineup = Literal["1qb", "sf", "2qb"]
Scoring = Literal["ppr", "half", "std"]
Kind = Literal["snake", "linear", "auction"]
COMPLETE = "complete"
MAX_PER_SLOT = 10
"""The most the pages take of one starting spot (a larger count would be dropped)."""
MAX_BENCH = 30
SETUP_SLOTS = (
    RosterSlot.QB,
    RosterSlot.RB,
    RosterSlot.WR,
    RosterSlot.TE,
    RosterSlot.FLEX,
    RosterSlot.WRRB_FLEX,
    RosterSlot.REC_FLEX,
    RosterSlot.SUPER_FLEX,
    RosterSlot.K,
    RosterSlot.DEF,
    RosterSlot.BENCH,
)
STARTED = frozenset({"drafting", "paused", COMPLETE})
_MIN_DATE_MS = 1_577_836_800_000  # 2020-01-01
_MAX_DATE_MS = 4_102_444_800_000  # 2100-01-01


def format_name(kind: int | None, best_ball: int | None) -> str:
    """ "guillotine", "best ball", "dynasty", "keeper" or "best ball dynasty" from Sleeper's
    ``settings.type`` (1 keeper, 2 dynasty, 3 guillotine) and ``best_ball``; "" for a
    one-year league."""
    if kind == 3:
        return "guillotine"
    if best_ball == 1:
        return "best ball dynasty" if kind == 2 else "best ball"
    return {1: "keeper", 2: "dynasty"}.get(kind or 0, "")


class LeagueFormat(DomainModel):
    """The calculator's league format, as read (same fields as the page's form)."""

    teams: int
    lineup: Lineup
    scoring: Scoring
    bench: int
    flex: int
    te_premium: float
    kicker: bool
    slots: dict[RosterSlot, int] = Field(default_factory=dict)
    """Starting spots (and the bench) by kind, as Sleeper lists them: every flex kind and
    D/ST has its own count. Positions the pages don't hold (defenders) are left out."""
    pass_td: float | None = None
    """Points for a passing touchdown (``None``: Sleeper didn't say)."""
    draft_type: Kind
    reversal_round: int = 0
    slot: int | None = None
    budget: int = 200
    max_keepers: int | None = None
    draft_date: int | None = None
    """When Sleeper says the draft starts, epoch milliseconds; ``None`` when no date is set."""
    drafted: bool = False
    """True once one of the league's drafts has started (drafting, paused or complete).
    A league with no draft at all has not drafted."""
    format_name: str = ""
    """What sets the league apart, for its settings line (see :func:`format_name`)."""


class ReadCandidate(DomainModel):
    player_id: str
    round: int | None = None
    price: int | None = None
    drafted: bool
    """Whether he was drafted last season (else no cost is filled in)."""


class LeagueRead(DomainModel):
    format: LeagueFormat
    candidates: tuple[ReadCandidate, ...]
    cost_season: str | None = None
    """The season of the draft the costs come from (``None``: none was found)."""
    rounds_earlier: int = Field(default=0, ge=0)


class NotYourLeagueError(Exception):
    """The user has no team in the league."""


def lineup_of(positions: Sequence[str]) -> tuple[Lineup, int, int, bool]:
    """``(lineup, bench, flex, kicker)`` from Sleeper's ``roster_positions``."""
    count = Counter(positions)
    lineup: Lineup
    if count["SUPER_FLEX"] > 0:
        lineup = "sf"
    elif count["QB"] >= 2:
        lineup = "2qb"
    else:
        lineup = "1qb"
    flex = count["FLEX"] + count["WRRB_FLEX"] + count["REC_FLEX"]
    return lineup, count["BN"], min(flex, 3), count["K"] > 0


def slots_of(positions: Sequence[str]) -> dict[RosterSlot, int]:
    """Spots by kind from Sleeper's ``roster_positions`` (kinds the pages don't hold, such
    as defenders, are left out)."""
    count = Counter(positions)
    return {
        slot: min(count[slot.value], MAX_BENCH if slot is RosterSlot.BENCH else MAX_PER_SLOT)
        for slot in SETUP_SLOTS
        if count[slot.value] > 0
    }


def pass_td_of(scoring: dict[str, float]) -> float | None:
    """Points per passing touchdown; Sleeper leaves a zero out, and a league that pays
    nothing for one is not read as one (``None``)."""
    points = scoring.get("pass_td", 0.0)
    return points if 0 < points <= 20 else None


def scoring_of(scoring: dict[str, float]) -> tuple[Scoring, float]:
    """``(scoring, te_premium)``: points per reception bucketed as the page offers it."""
    ppr = scoring.get("rec", 0.0)
    label: Scoring = "ppr" if ppr >= 0.75 else "half" if ppr >= 0.25 else "std"
    return label, max(0.0, min(2.0, scoring.get("bonus_rec_te", 0.0)))


def format_of(
    league: SleeperLeague,
    upcoming: SleeperDraft | None,
    user_id: str,
    *,
    drafted: bool = False,
) -> LeagueFormat:
    lineup, bench, flex, kicker = lineup_of(league.roster_positions)
    scoring, te_premium = scoring_of(league.scoring_settings)
    teams = league.total_rosters or league.settings.num_teams or 12
    draft_type: Kind = "snake"
    reversal = 0
    slot = None
    budget = 200
    draft_date = None
    if upcoming is not None:
        start = upcoming.start_time
        draft_date = start if start is not None and _MIN_DATE_MS <= start <= _MAX_DATE_MS else None
        kinds: dict[str, Kind] = {"snake": "snake", "linear": "linear", "auction": "auction"}
        draft_type = kinds.get(upcoming.type, "snake")
        reversal = upcoming.settings.reversal_round or 0
        slot = (upcoming.draft_order or {}).get(user_id)
        budget = upcoming.settings.budget or 200
    teams = max(2, min(20, teams))
    return LeagueFormat(
        teams=teams,
        lineup=lineup,
        scoring=scoring,
        bench=min(bench, 30),
        flex=flex,
        te_premium=te_premium,
        kicker=kicker,
        slots=slots_of(league.roster_positions),
        pass_td=pass_td_of(league.scoring_settings),
        draft_type=draft_type,
        reversal_round=reversal,
        slot=slot if slot is not None and 1 <= slot <= teams else None,
        budget=max(1, min(1000, budget)),
        format_name=format_name(league.settings.type, league.settings.best_ball),
        draft_date=draft_date,
        drafted=drafted,
        max_keepers=(
            max(1, min(MAX_KEEPERS, league.settings.max_keepers))
            if league.settings.max_keepers
            else None
        ),
    )


def roster_of(rosters: Iterable[SleeperRoster], user_id: str) -> SleeperRoster:
    for roster in rosters:
        if roster.owner_id == user_id or user_id in (roster.co_owners or ()):
            return roster
    raise NotYourLeagueError("you have no team in this league")


def costs_of(
    players: Sequence[str],
    picks: Sequence[SleeperPick],
    auction: bool,
    rounds_earlier: int,
) -> tuple[ReadCandidate, ...]:
    """Each player's cost from last season's picks (see the module docstring)."""
    by_player = {pick.player_id: pick for pick in picks}
    out = []
    for player_id in players:
        pick = by_player.get(player_id)
        if pick is None:
            out.append(ReadCandidate(player_id=player_id, drafted=False))
        elif auction:
            out.append(ReadCandidate(player_id=player_id, price=pick.metadata.amount, drafted=True))
        else:
            out.append(
                ReadCandidate(
                    player_id=player_id, round=max(1, pick.round - rounds_earlier), drafted=True
                )
            )
    return tuple(out)


def _newest(drafts: Iterable[SleeperDraft], *, complete: bool) -> SleeperDraft | None:
    """The newest finished draft, or (``complete=False``) the newest one not finished
    yet: the coming draft, before or while it runs."""
    chosen = [d for d in drafts if (d.status == COMPLETE) == complete]
    return max(chosen, key=lambda d: (d.season, d.start_time or 0), default=None)


def _has_drafted(upcoming: SleeperDraft | None, drafts: Sequence[SleeperDraft]) -> bool:
    """Whether the draft the person is waiting for has started. A draft still to come
    (a rookie draft after a finished startup draft) means not yet; with none to come, a
    finished draft means it is over, and no draft at all means it hasn't happened."""
    if upcoming is not None:
        return upcoming.status in STARTED
    return any(d.status == COMPLETE for d in drafts)


async def _last_complete(
    client: SleeperClient, league: SleeperLeague, drafts: Sequence[SleeperDraft]
) -> SleeperDraft | None:
    found = _newest(drafts, complete=True)
    previous = league.previous_league_id
    for _ in range(MAX_LEAGUE_HOPS):
        if found is not None or not previous:
            break
        try:
            older = await client.get_league(previous)
        except NotFoundError:
            break
        found = _newest(await client.get_league_drafts(previous), complete=True)
        previous = older.previous_league_id
    return found


async def read_league(
    client: SleeperClient, league_id: str, username: str, rounds_earlier: int = 0
) -> LeagueRead:
    """The league's format, the user's players and their costs (see the module
    docstring). Raises ``NotFoundError`` for an unknown league or user and
    :class:`NotYourLeagueError` when the user has no team in it."""
    user = await client.get_user(username)
    league = await client.get_league(league_id)
    drafts = await client.get_league_drafts(league_id)
    roster = roster_of(await client.get_league_rosters(league_id), user.user_id)
    upcoming = _newest(drafts, complete=False)
    fmt = format_of(league, upcoming, user.user_id, drafted=_has_drafted(upcoming, drafts))
    last = await _last_complete(client, league, drafts)
    picks = await client.get_draft_picks(last.draft_id) if last is not None else []
    auction = (last.type if last is not None else fmt.draft_type) == "auction"
    players = list(dict.fromkeys(roster.players or ()))
    return LeagueRead(
        format=fmt,
        candidates=costs_of(players, picks, auction, rounds_earlier),
        cost_season=last.season if last is not None else None,
        rounds_earlier=rounds_earlier,
    )
