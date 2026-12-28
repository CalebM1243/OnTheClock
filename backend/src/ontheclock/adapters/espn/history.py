"""A private ESPN league's earlier drafts, so each manager can start from their own
history.

ESPN keeps every finished season of a league under the same league id
(``seasons/<season>/segments/0/leagues/<id>``), but only for its members: the read API
answers 401 without the person's login. So the browser extension reads the past
seasons from the draft room with the page's own login, when it reads this season's
league, and sends them with the feed (:class:`EspnPastSeason`). Nobody types a password
and the server never holds an ESPN cookie.

Each past season is turned into the platform-free corpus format, which is what
:func:`ontheclock.prediction.priors.starting_points` replays, exactly as a Sleeper
league's earlier seasons are (:mod:`ontheclock.adapters.sleeper.history`).

Managers are matched by **owner key** (see :mod:`.schemas`): the same person has the
same key in every season of one league, whatever their team is called that year. Team
names, team ids and draft slots are never used to match. A team with no owner key (an
older extension, an empty team) has no history.

Players are matched to Sleeper's ids the way the live draft's are
(:class:`~.players.PlayerResolver`), from the list of drafted players the extension
sends with each season. A player that can't be matched stays ``espn:<id>``; the ADP
table doesn't know him, so his pick says nothing about style (it is skipped, as in a
live draft).

Nothing here is written anywhere: the drafts live with the feed, in memory.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from typing import Annotated

from pydantic import Field

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.espn.mapping import map_draft_type, map_roster, map_scoring
from ontheclock.adapters.espn.players import PlayerResolver, SleeperIndex, catalog_from
from ontheclock.adapters.espn.schemas import EspnLeague, EspnModel, EspnPlayer
from ontheclock.domain.enums import DraftType, LeagueKind
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick

log = logging.getLogger(__name__)

MAX_PAST_SEASONS = 5
"""Most past seasons one feed may bring. Older drafts count for almost nothing
(:class:`~ontheclock.prediction.priors.PriorConfig` halves their weight per season)."""
MAX_PAST_PLAYERS = 1000
"""Players listed with one past season: the drafted ones (a 16-team, 30-round board is
480), with room to spare."""
SLEEPER_PREFIX = "sleeper:"

Season = Annotated[str, Field(pattern=r"^\d{4}$")]


class EspnPastSeason(EspnModel):
    """One earlier season of the league, as the extension sends it."""

    season: Season
    league: EspnLeague
    """That season's league JSON (``mSettings``, ``mTeam``, ``mDraftDetail``), cut down
    like this season's, with owner keys."""
    players: list[EspnPlayer] = Field(default_factory=list, max_length=MAX_PAST_PLAYERS)
    """The players drafted that season (id, name, position, team), for matching."""


def _slots(league: EspnLeague) -> dict[int, int]:
    """Team id -> draft slot (board column), from the first round's picks; ESPN's
    ``pickOrder`` when the board has no full first round."""
    first = sorted(
        (pick.round_pick_number, pick.team_id)
        for pick in league.draft_detail.picks
        if pick.round_id == 1 and pick.round_pick_number is not None and pick.team_id is not None
    )
    order = [team for _, team in first]
    if len(order) != len(set(order)) or len(order) != len(league.teams):
        order = list(league.settings.draft_settings.pick_order)
    known = {team.id for team in league.teams}
    if len(order) != len(set(order)) or set(order) != known:
        raise UnexpectedPayloadError("the draft's order of teams can't be read")
    return {team: slot for slot, team in enumerate(order, start=1)}


def _picks(league: EspnLeague, slots: dict[int, int], resolver: PlayerResolver) -> list[CorpusPick]:
    picks: list[CorpusPick] = []
    teams = len(slots)
    auction = map_draft_type(league.settings.draft_settings.type) is DraftType.AUCTION
    for pick in sorted(league.draft_detail.picks, key=lambda p: p.overall_pick_number or 0):
        number, player = pick.overall_pick_number, pick.player_id
        if number is None or number < 1 or player is None or player == -1 or player == 0:
            continue
        # The board column the pick belongs to, so a traded pick still counts for the
        # team that made it (``team``) in the right place in the order.
        round_no = pick.round_id or (number - 1) // teams + 1
        team = slots.get(pick.team_id) if pick.team_id is not None else None
        if team is None:
            continue
        ref = resolver.resolve(player)
        key = ref.player_key
        picks.append(
            CorpusPick(
                pick_no=number,
                round=round_no,
                team=team,
                player_id=key.removeprefix(SLEEPER_PREFIX),
                name=ref.name,
                position=ref.position,
                nfl_team=ref.nfl_team,
                is_keeper=pick.keeper or pick.reserved_for_keeper,
                amount=(pick.bid_amount or None) if auction else None,
            )
        )
    return picks


def past_season_draft(
    past: EspnPastSeason, index: SleeperIndex | None, *, league_id: str
) -> CorpusDraft:
    """One past season's finished draft in the corpus format. ``team_managers`` holds
    owner keys. Raises :class:`UnexpectedPayloadError` (or ``ValueError``) for a season
    that can't be read: the caller notes it and goes on."""
    league = past.league
    if not league.draft_detail.drafted:
        raise UnexpectedPayloadError("its draft was not finished")
    draft_type = map_draft_type(league.settings.draft_settings.type)
    slots = _slots(league)
    resolver = PlayerResolver(index, catalog_from(past.players))
    picks = _picks(league, slots, resolver)
    if not picks:
        raise UnexpectedPayloadError("its draft has no picks")
    roster = map_roster(league)
    scoring, _ = map_scoring(league.settings.scoring_settings.scoring_items)
    owner_of = {team.id: team.owner_key for team in league.teams}
    rounds = max(max(p.round for p in picks), 1)
    keepers = league.settings.draft_settings.keeper_count or 0
    return CorpusDraft(
        platform="espn",
        # Local labels: these drafts are never stored, and the corpus checks need some.
        draft_hash=f"espn-{league_id}-{past.season}",
        league_hash=f"espn-{league_id}",
        season=past.season,
        draft_type=draft_type,
        league_kind=LeagueKind.KEEPER if keepers > 0 else LeagueKind.REDRAFT,
        best_ball=False,
        teams=len(slots),
        rounds=rounds,
        scoring_type=None,
        ppr=scoring.points_per_reception,
        superflex=roster.is_superflex,
        te_premium=scoring.te_reception_bonus,
        scoring_table={k: v for k, v in scoring.raw.items() if math.isfinite(v)} or None,
        roster_slots=dict(roster.slots),
        position_limits={},
        auction_budget=(
            league.settings.draft_settings.auction_budget
            if draft_type is DraftType.AUCTION
            else None
        ),
        team_managers={slot: owner_of.get(team) for team, slot in slots.items()},
        picks=tuple(picks),
    )


def past_drafts(
    seasons: Sequence[EspnPastSeason],
    index: SleeperIndex | None,
    *,
    league_id: str,
    current_season: str,
) -> tuple[tuple[CorpusDraft, ...], tuple[str, ...]]:
    """Every past season that can be read, newest first, and a note for each one that
    can't (no ids or names in the notes)."""
    drafts: list[CorpusDraft] = []
    notes: list[str] = []
    seen: set[str] = set()
    for past in sorted(seasons, key=lambda p: p.season, reverse=True)[:MAX_PAST_SEASONS]:
        if past.season in seen:
            continue
        seen.add(past.season)
        if past.season >= current_season:
            notes.append(f"{past.season}: not an earlier season than this draft's")
            continue
        try:
            drafts.append(past_season_draft(past, index, league_id=league_id))
        except (UnexpectedPayloadError, ValueError) as exc:
            # The message is ours (UnexpectedPayloadError) or pydantic's; neither is
            # shown: the season and a plain reason are enough.
            reason = str(exc) if isinstance(exc, UnexpectedPayloadError) else "it can't be read"
            log.info("ESPN past season %s left out (%s)", past.season, type(exc).__name__)
            notes.append(f"{past.season}: {reason}")
    return tuple(drafts), tuple(notes)
