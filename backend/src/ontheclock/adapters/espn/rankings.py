"""ESPN's own draft rankings as the draft room's list, for the pick predictions.

An ESPN draft room lists players in ESPN's order and its autodraft takes the best of
them that fits the team, so ESPN's ranking is the list a seat on autopick drafts from
(see :mod:`ontheclock.sessions.room_list`). ESPN publishes one ranking per kind of
league (``draftRanksByRankType``: ``STANDARD``, ``PPR``, ``SUPERFLEX``; read in
December 2026 from ``leaguedefaults/3?view=kona_player_info``, which needs no login).
The extension sends each player's ranks with the player list.

Measured on the recorded ESPN mock (12-team PPR, December 2026, ranks read the same
day): the player taken was ESPN's best ranked one left 37% of the time, Sleeper's best
by ADP 10% of the time.
"""

from __future__ import annotations

from collections.abc import Iterable

from ontheclock.adapters.espn.players import PlayerResolver
from ontheclock.adapters.espn.schemas import EspnPlayer
from ontheclock.domain.models import DraftContext

PPR = "PPR"
STANDARD = "STANDARD"
SUPERFLEX = "SUPERFLEX"

MAX_PLACE = 1000
"""Places past this are not read (ESPN ranks about 1,000 players; the rest is noise)."""


def rank_type(context: DraftContext) -> str:
    """The ranking an ESPN room shows for this league: superflex for a league that can
    start two quarterbacks, PPR when a reception pays at least half a point (ESPN has
    no half-PPR ranking; which one a half-PPR room shows is unverified), else standard."""
    if context.roster.is_superflex:
        return SUPERFLEX
    if context.scoring.points_per_reception >= 0.5:
        return PPR
    return STANDARD


def room_places(
    players: Iterable[EspnPlayer], resolver: PlayerResolver, kind: str
) -> dict[str, float]:
    """Each player's place on ESPN's ``kind`` ranking, by the id the pick models know
    him by (his Sleeper id, a defense's team). Players matched to no Sleeper player
    are left out: the models can't place them anyway."""
    places: dict[str, float] = {}
    for player in players:
        rank = player.draft_ranks.get(kind)
        if rank is None or not 1 <= rank <= MAX_PLACE:
            continue
        ref = resolver.resolve(player.id)
        if not ref.player_key.startswith("sleeper:"):
            continue
        key = ref.player_key.removeprefix("sleeper:")
        if key not in places or rank < places[key]:
            places[key] = float(rank)
    return places
