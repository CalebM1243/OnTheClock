"""Every team of an ESPN keeper league, as the guess at whom each will keep reads it (issue
#2279): the rosters of the last read, and each player's cost from the last finished draft.

Before the league drafts, a team that holds no more players than the league lets it keep has
kept those (:mod:`ontheclock.waivers.espn_keepers`); what ESPN really sends then has not
been seen (issue #1635). Nothing here says who was named after that: the guess is a guess.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ontheclock.adapters.espn.mapping import defense_team, map_scoring
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.espn.schemas import EspnScoringItem
from ontheclock.domain.enums import RosterSlot
from ontheclock.recommend.keeper_league import (
    MAX_BENCH,
    MAX_PER_SLOT,
    LeagueFormat,
    ReadCandidate,
)
from ontheclock.recommend.keepers import MAX_KEEPERS
from ontheclock.recommend.keepers_everyone import EveryoneRead, TeamRead
from ontheclock.rewind.espn import EspnDraft, lineup
from ontheclock.waivers.espn import EspnSnapshotPlayer, EspnWaiverSnapshot
from ontheclock.waivers.espn_news import sleeper_id

_FLEX = (RosterSlot.FLEX, RosterSlot.WRRB_FLEX, RosterSlot.REC_FLEX)


class NoRulesError(Exception):
    """The read came without the league's scoring."""


@dataclass(frozen=True)
class EspnEveryone:
    read: EveryoneRead
    unmatched: int
    """Rostered players we couldn't match, left out."""


def _format_of(snapshot: EspnWaiverSnapshot, auction: bool, keepers: int | None) -> LeagueFormat:
    if not snapshot.scoring_items:
        raise NoRulesError
    scoring, _ = map_scoring(
        [
            EspnScoringItem(
                statId=item.stat_id, points=item.points, pointsOverrides=item.points_overrides
            )
            for item in snapshot.scoring_items
        ]
    )
    slots = lineup(snapshot.lineup_slot_counts)
    catch = scoring.points_per_reception
    quarterbacks = slots.get(RosterSlot.QB, 0)
    teams = max(2, min(20, len(snapshot.teams)))
    return LeagueFormat(
        teams=teams,
        lineup="sf" if slots.get(RosterSlot.SUPER_FLEX) else "2qb" if quarterbacks >= 2 else "1qb",
        scoring="ppr" if catch >= 0.75 else "half" if catch >= 0.25 else "std",
        bench=min(slots.get(RosterSlot.BENCH, 0), MAX_BENCH),
        flex=min(sum(slots.get(x, 0) for x in _FLEX), 3),
        te_premium=max(0.0, min(2.0, scoring.te_reception_bonus)),
        kicker=slots.get(RosterSlot.K, 0) > 0,
        slots={
            slot: min(n, MAX_BENCH if slot is RosterSlot.BENCH else MAX_PER_SLOT)
            for slot, n in slots.items()
        },
        pass_td=scoring.passing_td_points,
        draft_type="auction" if auction else "snake",
        max_keepers=None if not keepers else min(MAX_KEEPERS, keepers),
    )


def _sleeper_id(player: EspnSnapshotPlayer, index: SleeperIndex) -> str | None:
    club = defense_team(player.id)
    return club if club is not None else sleeper_id(player, index)


def _cost(
    player_id: str, pick: tuple[int, int | None] | None, auction: bool, earlier: int
) -> ReadCandidate:
    if pick is None:
        return ReadCandidate(player_id=player_id, drafted=False)
    round_, amount = pick
    if auction:
        return ReadCandidate(player_id=player_id, price=amount, drafted=True)
    return ReadCandidate(player_id=player_id, round=max(1, round_ - earlier), drafted=True)


def espn_everyone(
    snapshot: EspnWaiverSnapshot,
    draft: EspnDraft,
    index: SleeperIndex,
    names: Mapping[int, str],
    *,
    keepers: int | None,
    drafted: bool | None,
    name: str | None,
    rounds_earlier: int = 0,
) -> EspnEveryone:
    """Raises :class:`NoRulesError`. ``keepers``: the league's own number; ``drafted``:
    whether this season's draft has happened (``None``: not known)."""
    by_id = {player.id: player for player in snapshot.players}
    picks = {p.player: (p.round, p.amount) for p in draft.picks}
    teams, unmatched = [], 0
    for team in snapshot.teams:
        held: dict[str, ReadCandidate] = {}
        for espn_id in team.players:
            player = by_id.get(espn_id)
            found = None if player is None else _sleeper_id(player, index)
            if found is None:
                unmatched += 1
                continue
            held[found] = _cost(found, picks.get(str(espn_id)), draft.auction, rounds_earlier)
        named = tuple(held) if drafted is False and keepers and len(team.players) <= keepers else ()
        teams.append(
            TeamRead(
                roster_id=team.id,
                name=names.get(team.id) or f"Team {team.id}",
                mine=team.id == snapshot.team_id,
                candidates=tuple(held.values()),
                named=named,
                slot=None,
            )
        )
    read = EveryoneRead(
        format=_format_of(snapshot, draft.auction, keepers),
        name=name,
        teams=tuple(teams),
        cost_season=draft.season,
        final=False,
    )
    return EspnEveryone(read, unmatched)
