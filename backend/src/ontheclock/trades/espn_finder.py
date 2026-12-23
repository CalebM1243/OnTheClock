"""Trade ideas on an ESPN league (docs/TRADES.md, "Trade ideas on ESPN leagues").

The finder is the Sleeper one (:mod:`ontheclock.trades.finder`); only the numbers differ.
Player values are **half ESPN's, half our form estimate** (ESPN's alone failed the test).
The look-alike model reads the form estimate, Sleeper's stats, preseason projections and
ADP, never ESPN's number: that is what it was fitted on and how this was measured.

Those are keyed by Sleeper's ids, so the finder's league is too. An ESPN player with no
sure match keeps an id of his own, counts in lineups at ESPN's number and is never in an
idea. Ideas are turned back into ESPN ids before they leave.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from ontheclock.adapters.espn.mapping import defense_team, map_scoring
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.espn.schemas import EspnScoringItem
from ontheclock.domain.enums import Position
from ontheclock.trades.finder import Idea
from ontheclock.trades.league import TradeLeague
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.espn_news import sleeper_id
from ontheclock.waivers.knowledge import Outlook
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.live_form import LiveForm

HALF_ESPN = 0.5
"""Share of ESPN's per-game number in a skill player's value; the rest is the form
estimate. The measured blend."""
BLENDED = frozenset({Position.QB, Position.RB, Position.WR, Position.TE})
"""Positions that are blended and traded. Kickers and defenses keep ESPN's number."""
UNMATCHED = "espn:"
"""Prefix of the finder's id for a player with no Sleeper match."""


@dataclass(frozen=True)
class Matches:
    """ESPN ids and the finder's ids (Sleeper's where matched)."""

    ids: Mapping[str, str]
    """ESPN id -> finder id, for every player in the snapshot."""
    projected: frozenset[str]
    """Finder ids of players ESPN gives a season projection (0 included)."""

    def finder(self, espn_id: str) -> str:
        return self.ids.get(espn_id, UNMATCHED + espn_id)

    @property
    def sleeper(self) -> list[str]:
        return [p for p in self.ids.values() if not p.startswith(UNMATCHED)]


def scoring_of(snapshot: EspnWaiverSnapshot) -> dict[str, float] | None:
    """The league's scoring in Sleeper's stat keys; ``None`` when the snapshot has no
    rules (an older extension)."""
    if not snapshot.scoring_items:
        return None
    items = [
        EspnScoringItem(statId=i.stat_id, points=i.points, pointsOverrides=dict(i.points_overrides))
        for i in snapshot.scoring_items
    ]
    scoring, _ = map_scoring(items)
    return scoring.raw


def match_players(snapshot: EspnWaiverSnapshot, players: SleeperIndex) -> Matches:
    ids: dict[str, str] = {}
    projected: set[str] = set()
    taken: set[str] = set()
    for player in snapshot.players:
        # A defense is its team's abbreviation on Sleeper.
        found = defense_team(player.id) or sleeper_id(player, players)
        if found is None or found in taken:  # two ESPN players on one: believe the first
            found = UNMATCHED + str(player.id)
        taken.add(found)
        ids[str(player.id)] = found
        if player.season_projected is not None or player.season_per_game is not None:
            projected.add(found)
    return Matches(ids, frozenset(projected))


@dataclass(frozen=True)
class EspnValue:
    """What each player is worth to the finder: an
    :class:`~ontheclock.waivers.knowledge.Outlook` over the finder's ids."""

    chance: LiveForm
    """The form outlook over ESPN's players, for their chance to play: ESPN's status and
    the return tables, else the form estimate's chance."""
    form: Outlook
    """The form estimate's points a game (Sleeper's players)."""
    projected: frozenset[str]

    def per_game(self, player_id: str, week: int) -> float:
        player = self.chance.players.get(player_id)
        if player is None:
            return 0.0
        if player_id.startswith(UNMATCHED):
            return max(player.per_game, player.this_week)
        if player.position not in BLENDED:
            return player.per_game
        form = self.form.per_game(player_id, week)
        if player_id not in self.projected:
            return form
        return HALF_ESPN * player.per_game + (1.0 - HALF_ESPN) * form

    def expected(self, player_id: str, week: int) -> float:
        chance = self.chance.play_chance(player_id)
        return chance * self.per_game(player_id, week) if chance else 0.0

    def outlook(self, player_id: str, week: int, now: int) -> float:
        if week <= now:
            return self.expected(player_id, now)
        chance = self.chance.later_chance(player_id, week, now)
        return chance * self.per_game(player_id, now) if chance else 0.0


@dataclass(frozen=True)
class EspnFinder:
    """What :func:`~ontheclock.trades.finder.find_trades` takes for an ESPN league."""

    league: TradeLeague
    """Keyed by the finder's ids; its ``outlook`` is the half-and-half value (``None``
    without the season's stats)."""
    board: Outlook
    untradeable: frozenset[str]


def espn_finder_league(
    league: TradeLeague,
    matches: Matches,
    board: Outlook,
    adp: Mapping[str, float],
) -> EspnFinder:
    """``league`` (:func:`~ontheclock.trades.espn.espn_trade_league`) as the finder reads
    it. ``board``: the form outlook of the same week over Sleeper's players, in the
    league's scoring. When the season's stats couldn't be read it is not a
    :class:`~ontheclock.waivers.live_form.LiveForm`, and the finder says so rather than
    go on ESPN's numbers alone."""
    players: dict[str, LivePlayer] = {
        matches.finder(p): replace(player, player_id=matches.finder(p))
        for p, player in league.players.items()
    }
    teams = tuple(
        replace(
            t,
            players=tuple(matches.finder(p) for p in t.players),
            reserve=tuple(matches.finder(p) for p in t.reserve),
        )
        for t in league.teams
    )
    # A rostered player the snapshot doesn't describe has no sure match either.
    ids = [*players, *(p for t in teams for p in t.players)]
    value: Outlook | None = None
    if isinstance(board, LiveForm):
        chance = LiveForm(league.week, board.knowledge, players, playing=board.playing)
        value = EspnValue(chance, board, matches.projected)
    made = replace(
        league,
        players=players,
        teams=teams,
        free=frozenset(matches.finder(p) for p in league.free),
        outlook=value,
        adp=adp,
    )
    return EspnFinder(made, board, frozenset(p for p in ids if p.startswith(UNMATCHED)))


def espn_ideas(ideas: list[Idea], matches: Matches) -> list[Idea]:
    """``ideas`` with the finder's ids turned back into ESPN's."""
    back = {ours: espn for espn, ours in matches.ids.items()}

    def ids(players: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(back.get(p, p.removeprefix(UNMATCHED)) for p in players)

    return [
        replace(
            idea,
            sides=(
                replace(
                    idea.sides[0],
                    gives=ids(idea.sides[0].gives),
                    gets=ids(idea.sides[0].gets),
                    dropped=ids(idea.sides[0].dropped),
                ),
                replace(
                    idea.sides[1],
                    gives=ids(idea.sides[1].gives),
                    gets=ids(idea.sides[1].gets),
                    dropped=ids(idea.sides[1].dropped),
                ),
            ),
        )
        for idea in ideas
    ]
