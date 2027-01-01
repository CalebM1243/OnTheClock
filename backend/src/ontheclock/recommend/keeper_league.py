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

import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from typing import Any, Literal

from pydantic import Field
from pydantic.config import JsonDict

from ontheclock.adapters.errors import AdapterError, NotFoundError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.mapping import map_league_kind, map_settings
from ontheclock.adapters.sleeper.schemas import (
    SleeperDraft,
    SleeperLeague,
    SleeperPick,
    SleeperRoster,
    SleeperTradedPick,
)
from ontheclock.domain.enums import DynastyDraftKind, RosterSlot
from ontheclock.domain.models import DomainModel, dynasty_draft_kind
from ontheclock.prediction.dataset import defender_spots
from ontheclock.recommend.keepers import MAX_KEEPERS
from ontheclock.sanity.leagues import MAX_TEAMS

OMITTED: JsonDict = {"x-omitted": True}
"""Left out of the answer unless it applies (the page's types mark it optional)."""
MAX_LEAGUE_HOPS = 2
"""How far back through renewed leagues to look for a complete draft."""
Lineup = Literal["1qb", "sf", "2qb"]
Scoring = Literal["ppr", "half", "std"]
Kind = Literal["snake", "linear", "auction"]
LeftOut = Literal["receptions", "first_downs", "carries", "yardage_bonuses", "quarterback"]
COMPLETE = "complete"
MAX_PER_SLOT = 10
"""The most the pages take of one starting spot (a larger count would be dropped)."""
MAX_BENCH = 30
MAX_ROOKIE_ROUNDS = 10
"""A rookie draft longer than this is taken for another kind of draft."""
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
MAX_NAME = 60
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
    defenders: int = 0
    """Starting spots for individual defenders (DL, LB, DB, IDP flex); we don't rate them."""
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
    scoring_left_out: tuple[LeftOut, ...] = ()
    """Kinds of scoring the league has that the prep pages don't count."""
    catch_points: float | None = None
    """Points a catch, only when it is not one the pages offer (0, a half or 1)."""
    league_teams: int | None = None
    """The league's own number of teams, only when ``teams`` is cut from it."""
    league_budget: int | None = None
    """The draft's own auction budget, only when ``budget`` is cut from it."""
    rookie_draft: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """The coming draft is a dynasty league's draft of rookies."""
    draft_rounds: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """A rookie draft's rounds; left out for any other draft."""
    my_picks: tuple[int, ...] = Field(
        default=(), exclude_if=lambda v: not v, json_schema_extra=OMITTED
    )
    """The overall numbers of your picks in the draft ahead, traded ones counted; left out
    while the order isn't set."""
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
    name: str | None = None
    """The league's name on Sleeper, cut to :data:`MAX_NAME` characters. Other people's
    text: shown to the person who asked, never logged or kept."""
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


_CATCH_BY_LENGTH = re.compile(r"rec_(\d+_\d+|\d+p)")
_LEFT_OUT: tuple[tuple[LeftOut, Callable[[str], bool]], ...] = (
    (
        "receptions",
        lambda key: (
            key in ("bonus_rec_rb", "bonus_rec_wr") or bool(_CATCH_BY_LENGTH.fullmatch(key))
        ),
    ),
    ("first_downs", lambda key: key.endswith("_fd") or key.startswith("bonus_fd_")),
    ("carries", lambda key: key == "rush_att"),
    ("yardage_bonuses", lambda key: key.startswith("bonus_") and "_yd_" in key),
    ("quarterback", lambda key: key in ("pass_cmp", "pass_inc", "pass_att", "pass_sack")),
)


def left_out_of(scoring: dict[str, float]) -> tuple[tuple[LeftOut, ...], float | None]:
    """``(scoring_left_out, catch_points)``. Only rules that pay (or take) something count;
    keys not listed here are not read."""
    paid = [key for key, points in scoring.items() if points != 0]
    ppr = scoring.get("rec", 0.0)
    odd = None if ppr in (0.0, 0.5, 1.0) else ppr
    found = tuple(
        code
        for code, matches in _LEFT_OUT
        if (code == "receptions" and odd is not None) or any(map(matches, paid))
    )
    return found, odd


def format_of(
    league: SleeperLeague,
    upcoming: SleeperDraft | None,
    user_id: str,
    *,
    drafted: bool = False,
    last: SleeperDraft | None = None,
) -> LeagueFormat:
    """``last`` is the last finished draft: while no new one is set up, the league is
    taken to draft the way it did then, for the same budget."""
    lineup, bench, flex, kicker = lineup_of(league.roster_positions)
    scoring, te_premium = scoring_of(league.scoring_settings)
    league_teams = league.total_rosters or league.settings.num_teams or 12
    draft_type: Kind = "snake"
    reversal = 0
    slot = None
    budget = 200
    draft_date = None
    kinds: dict[str, Kind] = {"snake": "snake", "linear": "linear", "auction": "auction"}
    shape = upcoming if upcoming is not None else last
    if shape is not None:
        draft_type = kinds.get(shape.type, "snake")
        budget = shape.settings.budget or 200
    if upcoming is not None:
        start = upcoming.start_time
        draft_date = start if start is not None and _MIN_DATE_MS <= start <= _MAX_DATE_MS else None
        reversal = upcoming.settings.reversal_round or 0
        slot = (upcoming.draft_order or {}).get(user_id)
    teams = max(2, min(20, league_teams))
    left_out, catch_points = left_out_of(league.scoring_settings)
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
        defenders=min(defender_spots(league.roster_positions), 20),
        draft_type=draft_type,
        reversal_round=reversal,
        slot=slot if slot is not None and 1 <= slot <= teams else None,
        budget=max(1, min(1000, budget)),
        scoring_left_out=left_out,
        catch_points=catch_points,
        league_teams=league_teams if league_teams != teams else None,
        league_budget=budget if budget > 1000 else None,
        format_name=format_name(league.settings.type, league.settings.best_ball),
        draft_date=draft_date,
        drafted=drafted,
        max_keepers=(
            max(1, min(MAX_KEEPERS, league.settings.max_keepers))
            if league.settings.max_keepers
            else None
        ),
        **_rookie_draft(league, upcoming),
    )


def _rookie_draft(league: SleeperLeague, upcoming: SleeperDraft | None) -> dict[str, Any]:
    """The rookie fields of :class:`LeagueFormat`, by the rule the live draft uses."""
    if upcoming is None or not 1 <= upcoming.settings.rounds <= MAX_ROOKIE_ROUNDS:
        return {}
    label = upcoming.metadata.scoring_type if upcoming.metadata else None
    kind = dynasty_draft_kind(
        map_league_kind(league),
        label,
        map_settings(upcoming).player_pool,
        upcoming.settings.rounds,
        sum(n for slot, n in slots_of(league.roster_positions).items() if slot.is_starter),
    )
    if kind is not DynastyDraftKind.ROOKIE:
        return {}
    return {"rookie_draft": True, "draft_rounds": upcoming.settings.rounds}


def picks_of_roster(
    draft: SleeperDraft, traded: Sequence[SleeperTradedPick], roster_id: int
) -> tuple[int, ...]:
    """The overall numbers of the picks ``roster_id`` holds in ``draft``. Empty while
    Sleeper hasn't set who drafts from which spot: it then still puts every roster in a
    column (the first in column 1), which is nobody's pick yet."""
    if not draft.draft_order:
        return ()
    spots = {
        spot: owner for spot, owner in (draft.slot_to_roster_id or {}).items() if owner is not None
    }
    teams, rounds = draft.settings.teams, draft.settings.rounds
    if not spots or draft.type == "auction" or not 1 <= teams <= MAX_TEAMS:
        return ()
    moved = {(t.round, t.roster_id): t.owner_id for t in traded if t.season == draft.season}
    reversal = draft.settings.reversal_round or 0
    picks = []
    for round_ in range(1, rounds + 1):
        turn = round_ - 1 if reversal and round_ >= reversal else round_
        forward = draft.type == "linear" or turn % 2 == 1
        for spot, original in spots.items():
            if 1 <= spot <= teams and moved.get((round_, original), original) == roster_id:
                place = spot if forward else teams + 1 - spot
                picks.append((round_ - 1) * teams + place)
    return tuple(sorted(picks))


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


def newest_draft(drafts: Iterable[SleeperDraft], *, complete: bool) -> SleeperDraft | None:
    """The newest finished draft, or (``complete=False``) the newest one not finished
    yet: the coming draft, before or while it runs."""
    chosen = [d for d in drafts if (d.status == COMPLETE) == complete]
    return max(chosen, key=lambda d: (d.season, d.start_time or 0), default=None)


def has_drafted(upcoming: SleeperDraft | None, drafts: Sequence[SleeperDraft]) -> bool:
    """Whether the draft the person is waiting for has started. A draft still to come
    (a rookie draft after a finished startup draft) means not yet; with none to come, a
    finished draft means it is over, and no draft at all means it hasn't happened."""
    if upcoming is not None:
        return upcoming.status in STARTED
    return any(d.status == COMPLETE for d in drafts)


async def last_complete(
    client: SleeperClient, league: SleeperLeague, drafts: Sequence[SleeperDraft]
) -> SleeperDraft | None:
    found = newest_draft(drafts, complete=True)
    previous = league.previous_league_id
    for _ in range(MAX_LEAGUE_HOPS):
        if found is not None or not previous:
            break
        try:
            older = await client.get_league(previous)
        except NotFoundError:
            break
        found = newest_draft(await client.get_league_drafts(previous), complete=True)
        previous = older.previous_league_id
    return found


async def _picks_ahead(
    client: SleeperClient, draft: SleeperDraft, roster_id: int, rookie: bool
) -> tuple[int, ...]:
    """The person's picks in ``draft``. Empty when the traded ones can't be read, unless
    it is a rookie draft, which the calculator can't do without."""
    try:
        traded = await client.get_traded_picks(draft.draft_id)
    except NotFoundError:
        traded = []  # Sleeper's answer for a draft with none
    except AdapterError:
        if rookie:
            raise
        return ()
    return picks_of_roster(draft, traded, roster_id)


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
    upcoming = newest_draft(drafts, complete=False)
    last = await last_complete(client, league, drafts)
    drafted = has_drafted(upcoming, drafts)
    fmt = format_of(league, upcoming, user.user_id, drafted=drafted, last=last)
    picks = await client.get_draft_picks(last.draft_id) if last is not None else []
    auction = (last.type if last is not None else fmt.draft_type) == "auction"
    players = list(dict.fromkeys(roster.players or ()))
    # Every draft still ahead: the League page shows these picks, traded ones counted.
    ahead = not fmt.drafted and fmt.draft_type != "auction"
    if (fmt.rookie_draft or ahead) and upcoming is not None:
        picks_ahead = await _picks_ahead(client, upcoming, roster.roster_id, fmt.rookie_draft)
        fmt = fmt.model_copy(update={"my_picks": picks_ahead})
    return LeagueRead(
        format=fmt,
        name=(league.name or "").strip()[:MAX_NAME] or None,
        candidates=costs_of(players, picks, auction, rounds_earlier),
        cost_season=last.season if last is not None else None,
        rounds_earlier=rounds_earlier,
    )
