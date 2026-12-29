"""A person's own notes on their leaguemates (#3047): what is kept for one league, and how
it follows people when teams change hands or the league is renewed.

A note belongs to a team, and on Sleeper to the person who has it. When a later look at the
league can't say that a note's person is still there, the note becomes a question
(:class:`Asked`), answered once in Scouting. Nothing here reads or changes any advice.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import Field, ValidationError, model_validator

from ontheclock.domain.models import DomainModel

MAX_MATES = 32
"""Notes in one league, questions counted."""
MAX_MATE_NOTE = 280
MAX_MARKS = 3

MarkKind = Literal["qb_early", "qb_waits", "rookies", "site_list", "reaches"]
TeamId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,40}$")]


class MateMark(DomainModel):
    """A quick mark. ``reaches`` says for whom: a club or a player."""

    kind: MarkKind
    club: str | None = Field(default=None, pattern=r"^[A-Z]{2,3}$")
    player_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_:]{1,48}$")
    player: str | None = Field(default=None, min_length=1, max_length=60)

    @model_validator(mode="after")
    def _for_whom(self) -> MateMark:
        if (self.player_id is None) != (self.player is None):
            raise ValueError("a player needs an id and a name")
        named = (self.club is not None) + (self.player_id is not None)
        if named != (1 if self.kind == "reaches" else 0):
            raise ValueError("one club or player for 'reaches', none for the others")
        return self


class MateBody(DomainModel):
    name: str = Field(min_length=1, max_length=80)
    """The team's name when the note was last looked at."""
    note: str = Field(default="", max_length=MAX_MATE_NOTE)
    marks: list[MateMark] = Field(default_factory=list, max_length=MAX_MARKS)

    @model_validator(mode="after")
    def _once_each(self) -> MateBody:
        if len({m.kind for m in self.marks}) != len(self.marks):
            raise ValueError("a mark is there twice")
        return self


class Mate(MateBody):
    person: str | None = None
    """The Sleeper user who had the team; ``None`` elsewhere or when it wasn't known."""
    season: int


class Asked(Mate):
    """A note whose person may have changed: "Is this the same person?"."""

    id: str
    team: str | None
    """The team that may be theirs now: the note shows there until the answer."""


class Mates(DomainModel):
    mates: dict[TeamId, Mate] = Field(default_factory=dict)
    asked: list[Asked] = Field(default_factory=list)

    @property
    def held(self) -> int:
        return len(self.mates) + len(self.asked)

    def shown(self) -> dict[str, Mate]:
        """The note to show for each team."""
        out: dict[str, Mate] = {a.team: a for a in self.asked if a.team is not None}
        return {**out, **self.mates}


@dataclass(frozen=True)
class League:
    """What is known of a league's teams now."""

    season: int
    people: Mapping[str, str | None] | None = None
    """Team -> the person who has it, where the site says (Sleeper)."""
    names: Mapping[str, str] | None = None
    """Team -> its name now."""


def read(text: str | None) -> Mates:
    """The kept notes; as if there were none when they can't be read."""
    try:
        return Mates() if text is None else Mates.model_validate(json.loads(text))
    except (ValueError, ValidationError):
        return Mates()


def write(mates: Mates) -> str:
    return mates.model_dump_json(by_alias=True)


def _ask(mate: Mate, team: str | None) -> Asked:
    return Asked(**dict(mate), id=secrets.token_hex(4), team=team)


def _plain(asked: Asked) -> Mate:
    return Mate(**{k: v for k, v in dict(asked).items() if k not in ("id", "team")})


def settle(kept: Mates, league: League, *, renewed: bool = False) -> Mates:
    """The notes against the league as it is now. ``renewed``: they come from the league
    this one was renewed from, whose team numbers may be other people's."""
    if league.people:
        return _renamed(_by_person(kept, league.people, renewed=renewed), league.names or {})
    if league.names:
        return _by_name(kept, league.names, league.season)
    return kept


def _renamed(kept: Mates, names: Mapping[str, str]) -> Mates:
    mates = {
        team: mate.model_copy(update={"name": names.get(team, mate.name)})
        for team, mate in kept.mates.items()
    }
    return Mates(mates=mates, asked=kept.asked)


def _by_person(kept: Mates, people: Mapping[str, str | None], *, renewed: bool) -> Mates:
    team_of = {person: team for team, person in people.items() if person is not None}
    mates: dict[str, Mate] = {}
    asked: list[Asked] = []
    for team, mate in kept.mates.items():
        sure = mate.person is not None or not (renewed or team not in people)
        person = people.get(team) if mate.person is None else mate.person
        now = team if mate.person is None else team_of.get(mate.person)
        if sure and now is not None and now not in mates:
            mates[now] = mate.model_copy(update={"person": person})
        else:
            asked.append(_ask(mate, team if mate.person is None and team in people else None))
    for one in kept.asked:
        back = None if one.person is None else team_of.get(one.person)
        if back is not None and back not in mates:
            mates[back] = _plain(one)
        else:
            asked.append(one)
    return Mates(mates=mates, asked=asked)


def _by_name(kept: Mates, names: Mapping[str, str], season: int) -> Mates:
    """ESPN keeps a team's number from season to season, but not always its person: a new
    season with another name on the team is asked about."""
    mates: dict[str, Mate] = {}
    asked = list(kept.asked)
    for team, mate in kept.mates.items():
        if mate.season >= season or names.get(team) == mate.name:
            mates[team] = mate.model_copy(update={"season": max(mate.season, season)})
        else:
            asked.append(_ask(mate, team if team in names else None))
    return _renamed(Mates(mates=mates, asked=asked), names)


def put(kept: Mates, team: str, body: MateBody, league: League) -> Mates:
    """The note on a team replaced; one with nothing in it is removed. Writing on a team
    that a question points to answers it."""
    mates = {t: m for t, m in kept.mates.items() if t != team}
    if body.note or body.marks:
        person = None if league.people is None else league.people.get(team)
        mates[team] = Mate(
            name=body.name, note=body.note, marks=body.marks, person=person, season=league.season
        )
    return Mates(mates=mates, asked=[a for a in kept.asked if a.team != team])


class NoteTakenError(ValueError):
    """The team already has a note of its own."""


def answer(kept: Mates, asked_id: str, team: str | None, name: str, league: League) -> Mates:
    """A question answered: the note is now ``team``'s, or (``None``) thrown away. Raises
    ``KeyError`` for a question that is gone."""
    one = next((a for a in kept.asked if a.id == asked_id), None)
    if one is None:
        raise KeyError(asked_id)
    # Another question about the same team stays, with the team no longer a guess for it.
    others = [
        a.model_copy(update={"team": None}) if team is not None and a.team == team else a
        for a in kept.asked
        if a.id != asked_id
    ]
    rest = Mates(mates=kept.mates, asked=others)
    if team is None:
        return rest
    if team in rest.mates:
        raise NoteTakenError(team)
    body = MateBody(name=name, note=one.note, marks=one.marks)
    return put(rest, team, body, league)
