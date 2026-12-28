"""Whom the other teams of a Sleeper keeper league will probably keep (docs/KEEPERS.md).

Each team's roster is read with what every player would cost, as
:mod:`ontheclock.recommend.keeper_league` does for your own, and the calculator of the
Keepers page finds its best set. It is a guess about other people: they keep their
favorites. Players already named on Sleeper are kept in every set, and once the draft
has started only those count.

Nothing is kept here, and nothing fetches beyond Sleeper's public league data.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.schemas import (
    SleeperDraft,
    SleeperRoster,
    SleeperTradedPick,
    SleeperUser,
)
from ontheclock.domain.enums import DraftType
from ontheclock.recommend.keeper_league import (
    MAX_NAME,
    STARTED,
    LeagueFormat,
    ReadCandidate,
    costs_of,
    format_of,
    has_drafted,
    last_complete,
    newest_draft,
    roster_of,
)
from ontheclock.recommend.keepers import (
    MAX_CANDIDATES,
    MAX_KEEPERS,
    KeeperCandidate,
    pick_number,
)

DYNASTY = 2
"""Sleeper's ``settings.type`` of a dynasty league."""

LIKELY_POINTS = 15.0
"""A kept player is "likely" when his team's best set loses this many season points
without him (snake), else "maybe"."""
LIKELY_DOLLARS = 5.0
"""The same in an auction, in dollars."""


class DynastyLeagueError(Exception):
    """Dynasty leagues keep most of the roster: not guessed."""


@dataclass(frozen=True)
class TeamRead:
    roster_id: int
    name: str
    """Other people's text: shown to the person who asked, never logged or kept."""
    mine: bool
    candidates: tuple[ReadCandidate, ...]
    """Every player on the roster, and anyone named as a keeper."""
    named: tuple[str, ...]
    """The players already named as keepers on Sleeper."""
    slot: int | None
    """The team's place in the first round; ``None`` while Sleeper hasn't set it."""


@dataclass(frozen=True)
class EveryoneRead:
    format: LeagueFormat
    name: str | None
    teams: tuple[TeamRead, ...]
    cost_season: str | None
    final: bool
    """The draft has started: the named keepers are the keepers."""
    season: str | None = None
    """The coming draft's season, for its traded picks."""
    traded: tuple[SleeperTradedPick, ...] = ()
    slots: Mapping[int, int] = field(default_factory=dict)
    """Each roster's place in the first round, where the order is set."""


def _slots_of(draft: SleeperDraft | None) -> dict[int, int]:
    """Roster id to draft spot; empty while the order isn't set (Sleeper then lists a
    made-up one, see :func:`~ontheclock.recommend.keeper_league.picks_of_roster`)."""
    if draft is None or not draft.draft_order:
        return {}
    return {
        owner: spot
        for spot, owner in (draft.slot_to_roster_id or {}).items()
        if owner is not None and 1 <= spot <= draft.settings.teams
    }


def _team_name(roster: SleeperRoster, users: Mapping[str, SleeperUser]) -> str:
    user = users.get(roster.owner_id or "")
    name = ""
    if user is not None:
        own = user.metadata.team_name if user.metadata else None
        name = (own or user.display_name or user.username or "").strip()
    return name[:MAX_NAME] or f"Team {roster.roster_id}"


async def read_everyone(
    client: SleeperClient, league_id: str, username: str, rounds_earlier: int = 0
) -> EveryoneRead:
    """Every team's players with their costs. Raises ``NotFoundError`` for an unknown
    league or user, ``NotYourLeagueError`` when the user has no team in it, and
    :class:`DynastyLeagueError` for a dynasty league."""
    user = await client.get_user(username)
    league = await client.get_league(league_id)
    if league.settings.type == DYNASTY:
        raise DynastyLeagueError("Dynasty leagues aren't covered here.")
    drafts = await client.get_league_drafts(league_id)
    rosters = await client.get_league_rosters(league_id)
    mine = roster_of(rosters, user.user_id).roster_id
    users = {u.user_id: u for u in await client.get_league_users(league_id)}
    upcoming = newest_draft(drafts, complete=False)
    last = await last_complete(client, league, drafts)
    drafted = has_drafted(upcoming, drafts)
    fmt = format_of(league, upcoming, user.user_id, drafted=drafted, last=last)
    picks = await client.get_draft_picks(last.draft_id) if last is not None else []
    auction = (last.type if last is not None else fmt.draft_type) == "auction"
    coming = await client.get_draft_picks(upcoming.draft_id) if upcoming is not None else []
    traded = await client.get_traded_picks(upcoming.draft_id) if upcoming is not None else []
    slots = _slots_of(upcoming)
    teams = []
    for roster in rosters:
        placed = [p.player_id for p in coming if p.is_keeper and p.roster_id == roster.roster_id]
        named = tuple(dict.fromkeys([*(roster.keepers or ()), *placed]))
        players = list(dict.fromkeys([*named, *(roster.players or ())]))
        teams.append(
            TeamRead(
                roster_id=roster.roster_id,
                name=_team_name(roster, users),
                mine=roster.roster_id == mine,
                candidates=costs_of(players, picks, auction, rounds_earlier),
                named=named,
                slot=slots.get(roster.roster_id),
            )
        )
    return EveryoneRead(
        format=fmt,
        name=(league.name or "").strip()[:MAX_NAME] or None,
        teams=tuple(teams),
        cost_season=last.season if last is not None else None,
        final=upcoming is not None and upcoming.status in STARTED,
        season=upcoming.season if upcoming is not None else None,
        traded=tuple(traded),
        slots=slots,
    )


def held_picks(read: EveryoneRead, team: TeamRead, rounds: int, teams: int) -> dict[int, int]:
    """The overall pick the team holds in each round (the latest of two), traded picks
    counted. A round it traded away is left out; the middle of the round stands for a
    pick whose draft spot isn't set."""
    moved = {(t.round, t.roster_id): t.owner_id for t in read.traded if t.season == read.season}
    draft_type = DraftType.LINEAR if read.format.draft_type == "linear" else DraftType.SNAKE
    held: dict[int, int] = {}
    for round_ in range(1, rounds + 1):
        for original in (t.roster_id for t in read.teams):
            if moved.get((round_, original), original) != team.roster_id:
                continue
            slot = read.slots.get(original)
            pick = pick_number(
                round_,
                teams,
                slot if slot is not None and slot <= teams else None,
                draft_type=draft_type,
                reversal_round=read.format.reversal_round,
            )
            held[round_] = max(pick, held.get(round_, 0))
    return held


@dataclass(frozen=True)
class Ask:
    """What the calculator is asked about one team."""

    candidates: tuple[KeeperCandidate, ...]
    kept: tuple[str, ...]
    """Named players among the candidates: in every set."""
    unvalued: tuple[str, ...]
    """Named players without a projection or a cost: kept, but not counted."""
    most: int
    """The most keepers the calculator may choose."""


def ask_of(
    team: TeamRead,
    points: Mapping[str, float],
    *,
    auction: bool,
    rounds: int,
    most: int,
) -> Ask | None:
    """The team's candidates, as the page offers its own: those with a projection and a
    cost, the most projected first, at most :data:`MAX_CANDIDATES`. ``points`` and the
    ids returned are Sleeper ids. ``None``: there is nothing to work out."""
    costed: list[KeeperCandidate] = []
    for one in team.candidates:
        cost = one.price if auction else one.round
        if cost is None or one.player_id not in points:
            continue
        if not auction and cost > rounds:
            continue
        costed.append(KeeperCandidate(player_id=one.player_id, round=one.round, price=one.price))
    costed.sort(key=lambda c: (c.player_id not in team.named, -points[c.player_id], c.player_id))
    costed = costed[:MAX_CANDIDATES]
    kept = tuple(c.player_id for c in costed if c.player_id in team.named)
    unvalued = tuple(p for p in team.named if p not in kept)
    spare = min(MAX_KEEPERS, most - len(unvalued))
    if not costed or len(kept) > MAX_KEEPERS or (spare <= 0 and not kept):
        return None
    return Ask(tuple(costed), kept, unvalued, max(1, spare, len(kept)))


def likely(gain: float, auction: bool) -> Literal["likely", "maybe"]:
    return "likely" if gain >= (LIKELY_DOLLARS if auction else LIKELY_POINTS) else "maybe"


def back_in_the_draft(
    places: Mapping[str, float], known: Collection[str], kept: Collection[str], most: int
) -> Sequence[tuple[str, float]]:
    """The best ``most`` players on no team's list, by their place on the ADP list."""
    free = [(p, place) for p, place in places.items() if p in known and p not in kept]
    return sorted(free, key=lambda one: (one[1], one[0]))[:most]
