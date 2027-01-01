"""Who is hurt in one league (issue #2078): everyone on a roster with an injury status,
and the free players good enough to matter, in the order that matters to the person.
Nothing here is new advice: statuses, numbers and owners are the Waivers page's reading of
the league, and no chance that anybody plays is worked out."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import name_key
from ontheclock.handcuffs.keeper import Team
from ontheclock.lineups.live import OVER
from ontheclock.waivers.defenders import Defender
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import Game
from ontheclock.waivers.swap import Context

Group = Literal["mine", "opponent", "others", "free"]
Who = Literal["yours", "taken", "free"]
GROUPS: tuple[Group, ...] = ("mine", "opponent", "others", "free")

FREE_LINE = 100
"""A free player is listed if his season's points per game would put him among the
league's best :data:`FREE_LINE`. Per game, not this week's number: a player who is out is
expected to score nothing, and he is the one to know about."""


@dataclass(frozen=True)
class Opponent:
    """The team the person plays this week."""

    name: str | None
    players: frozenset[str]


@dataclass(frozen=True)
class Facts:
    context: Context
    now: datetime
    games: Mapping[str, Game]
    """This week's games by team; empty when the schedule can't be read."""
    opponent: Opponent | None
    starters: frozenset[str]
    """The person's players in a starting spot."""
    defenders: Mapping[str, Defender]
    """Rostered players the projections don't list."""
    body_parts: Mapping[str, str]
    """What an ESPN league's players hurt, by Sleeper's list."""
    handcuffs: tuple[Team, ...]


@dataclass(frozen=True)
class Handcuff:
    name: str
    status: Who
    owner: str | None


@dataclass(frozen=True)
class Hurt:
    player_id: str
    name: str
    position: str | None
    team: str | None
    injury: str
    body_part: str | None
    group: Group
    owner: str | None
    starter: bool
    kickoff: datetime | None
    played: bool
    bye: bool
    handcuff: Handcuff | None


def _injury(injury: str | None) -> str | None:
    said = (injury or "").strip()
    return None if said.lower() in ("", "active", "healthy") else said


def _who(context: Context, player_id: str) -> tuple[Who, str | None]:
    if player_id in context.mine:
        return "yours", None
    owner = context.owners.get(player_id)
    return ("free", None) if owner is None else ("taken", owner)


def _handcuff(facts: Facts, player: LivePlayer) -> Handcuff | None:
    """A starting running back's backup, as the Handcuffs page names him."""
    if player.position is not Position.RB or player.team is None:
        return None
    name = name_key(player.name)
    listed = next(
        (t for t in facts.handcuffs if t.team == player.team and name_key(t.starter) == name), None
    )
    if listed is None:
        return None
    backup = name_key(listed.backup)
    found = next(
        (
            p.player_id
            for p in facts.context.players.values()
            if p.team == player.team and name_key(p.name) == backup
        ),
        None,
    )
    if found is None:
        return None  # not in the league's list: nothing says who has him
    status, owner = _who(facts.context, found)
    return Handcuff(listed.backup, status, owner)


def _free_line(context: Context) -> float:
    """The points per game of the league's :data:`FREE_LINE`th best player."""
    every = sorted((p.per_game for p in context.players.values()), reverse=True)
    return every[FREE_LINE - 1] if len(every) >= FREE_LINE else 0.0


def _group(facts: Facts, player_id: str) -> tuple[Group, str | None]:
    status, owner = _who(facts.context, player_id)
    if status == "yours":
        return "mine", None
    if status == "free":
        return "free", None
    opponent = facts.opponent
    if opponent is not None and player_id in opponent.players:
        return "opponent", owner
    return "others", owner


def _entry(
    facts: Facts,
    player_id: str,
    name: str,
    position: str | None,
    team: str | None,
    injury: str,
    known: LivePlayer | None,
    bye_week: int | None,
) -> Hurt:
    group, owner = _group(facts, player_id)
    game = None if team is None else facts.games.get(team)
    kickoff = None if game is None else game.kickoff
    body = None if known is None else known.body_part
    return Hurt(
        player_id=player_id,
        name=name,
        position=position,
        team=team,
        injury=injury,
        body_part=facts.body_parts.get(player_id) or body,
        group=group,
        owner=owner,
        starter=group == "mine" and player_id in facts.starters,
        kickoff=kickoff,
        played=kickoff is not None and facts.now - kickoff >= OVER,
        bye=bye_week == facts.context.view.week,
        handcuff=None if known is None else _handcuff(facts, known),
    )


def hurt(facts: Facts) -> list[Hurt]:
    """By group; within one, the person's starters who can't play, then the worse status,
    then the better player. A player whose game is over goes last."""
    context = facts.context
    line = _free_line(context)
    found: list[tuple[tuple[object, ...], Hurt]] = []
    for player_id, known in context.players.items():
        injury = _injury(known.injury)
        rostered = player_id in context.mine or player_id in context.owners
        if injury is None or not (rostered or (known.per_game > 0 and known.per_game >= line)):
            continue
        position = None if known.position is None else known.position.value
        entry = _entry(
            facts, player_id, known.name, position, known.team, injury, known, known.bye_week
        )
        found.append((_order(entry, known.chance, known.per_game), entry))
    for player_id, defender in facts.defenders.items():
        injury = _injury(defender.injury)
        rostered = player_id in context.mine or player_id in context.owners
        if injury is None or not rostered or player_id in context.players:
            continue
        entry = _entry(
            facts,
            player_id,
            defender.name,
            defender.position,
            defender.team,
            injury,
            None,
            defender.bye_week,
        )
        found.append((_order(entry, 1.0, 0.0), entry))
    return [entry for _, entry in sorted(found, key=lambda pair: pair[0])]


def _order(entry: Hurt, chance: float, per_game: float) -> tuple[object, ...]:
    out_starter = entry.starter and chance == 0.0
    return (GROUPS.index(entry.group), entry.played, not out_starter, chance, -per_game, entry.name)
