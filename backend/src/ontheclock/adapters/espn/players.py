"""ESPN players as our players: ESPN's ids mapped onto Sleeper's.

Everything downstream of the adapters knows players by ``player_key``, which is
``sleeper:<sleeper player id>``: the prediction models were trained on Sleeper drafts,
their ADP tables and the projections behind pick advice are Sleeper's, and research is
keyed the same way. So an ESPN pick is useful only once its player has a Sleeper id.

How an ESPN id is matched, best first:

1. **Team defenses** have ids ``-16000 - proTeamId``; Sleeper's id for a defense is the
   team's abbreviation (``DET``).
2. **Sleeper's own record of ESPN ids.** Sleeper's player list (``/players/nfl``) holds
   an ``espn_id`` for most players (unverified how many).
3. **Name and position**, from the player list the extension sends with the league,
   with the NFL team to settle a tie. Two players left after that are not guessed
   between.

A player none of that matches keeps an ESPN key (``espn:<id>``): the board shows him,
predictions count him as "someone we don't know was drafted", and advice can't rank him.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from ontheclock.adapters.espn.mapping import POSITIONS, defense_team, nfl_team
from ontheclock.adapters.espn.schemas import EspnPlayer
from ontheclock.domain.enums import Position
from ontheclock.domain.models import PlayerRef
from ontheclock.domain.nfl import normalize_position, normalize_team

_SUFFIX = re.compile(r"\b(jr|sr|ii|iii|iv|v)\b")
_NOT_LETTERS = re.compile(r"[^a-z ]")
_SPACES = re.compile(r"\s+")

MAX_CATALOG = 6000
"""Players accepted from the extension's list (ESPN lists about 1,100 football players
by draft rank; this only bounds what a client can make the server hold)."""


def name_key(name: str) -> str:
    """A name as it is compared: ASCII, lower case, no punctuation or suffixes
    (``D.J. Moore Jr.`` and ``DJ Moore`` are the same)."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    lowered = ascii_name.lower().replace(".", "").replace("'", "").replace("-", " ")
    cleaned = _SUFFIX.sub(" ", _NOT_LETTERS.sub(" ", lowered))
    return _SPACES.sub(" ", cleaned).strip()


@dataclass(frozen=True, slots=True)
class SleeperPlayer:
    """What the matching needs from one entry of Sleeper's player list."""

    player_id: str
    name: str
    position: Position | None
    team: str | None
    espn_id: int | None = None
    birth_date: date | None = None
    """For dynasty advice (age); ``None`` when the list gives none or an odd one."""


@dataclass(frozen=True, slots=True)
class CatalogPlayer:
    """One ESPN player as the extension's list describes him."""

    espn_id: int
    name: str
    position: Position | None
    team: str | None


def catalog_from(players: Iterable[EspnPlayer]) -> dict[int, CatalogPlayer]:
    out: dict[int, CatalogPlayer] = {}
    for player in players:
        if len(out) >= MAX_CATALOG:
            break
        position = POSITIONS.get(player.default_position_id or -1)
        name = player.full_name or ""
        out[player.id] = CatalogPlayer(player.id, name, position, nfl_team(player.pro_team_id))
    return out


class SleeperIndex:
    """Sleeper's player list, indexed for matching ESPN players."""

    def __init__(self, players: Iterable[SleeperPlayer]) -> None:
        self.players: dict[str, SleeperPlayer] = {}
        self._by_espn: dict[int, SleeperPlayer] = {}
        self._by_name: dict[tuple[str, Position], list[SleeperPlayer]] = {}
        duplicated: set[int] = set()
        for player in players:
            self.players[player.player_id] = player
            if player.espn_id is not None:
                if player.espn_id in self._by_espn:
                    duplicated.add(player.espn_id)
                self._by_espn[player.espn_id] = player
            if player.position is not None and player.name:
                key = (name_key(player.name), player.position)
                self._by_name.setdefault(key, []).append(player)
        # Two Sleeper players claiming one ESPN id: believe neither.
        for espn_id in duplicated:
            del self._by_espn[espn_id]

    def __len__(self) -> int:
        return len(self.players)

    def by_espn_id(self, espn_id: int) -> SleeperPlayer | None:
        return self._by_espn.get(espn_id)

    def by_name(self, name: str, position: Position, team: str | None) -> SleeperPlayer | None:
        found = self._by_name.get((name_key(name), position), [])
        if len(found) > 1 and team is not None:
            found = [p for p in found if p.team == team]
        return found[0] if len(found) == 1 else None

    @classmethod
    def from_payload(cls, payload: object) -> SleeperIndex:
        """From Sleeper's ``/players/nfl`` body: a dict of player id -> player. Entries
        that can't be read are skipped (one odd entry must not cost the whole list)."""
        if not isinstance(payload, Mapping):
            raise ValueError("Sleeper's player list is not an object")
        return cls(_sleeper_players(payload))


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _date(value: object) -> date | None:
    if not isinstance(value, str) or len(value) > 10:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _espn_id(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str) and value.strip().isdigit() and len(value.strip()) <= 12:
        return int(value.strip())
    return None


def _sleeper_players(payload: Mapping[object, object]) -> Iterable[SleeperPlayer]:
    for key, entry in payload.items():
        if not isinstance(key, str) or not isinstance(entry, Mapping):
            continue
        position = normalize_position(_text(entry.get("position")))
        if position is Position.DEF:
            name = f"{key} D/ST"
        else:
            name = _text(entry.get("full_name")) or " ".join(
                part
                for part in (_text(entry.get("first_name")), _text(entry.get("last_name")))
                if part
            )
        yield SleeperPlayer(
            player_id=key[:32],
            name=name[:80],
            position=position,
            team=normalize_team(_text(entry.get("team"))),
            espn_id=_espn_id(entry.get("espn_id")),
            birth_date=_date(entry.get("birth_date")),
        )


class PlayerResolver:
    """ESPN id -> :class:`PlayerRef`, for one followed draft."""

    def __init__(self, index: SleeperIndex | None, catalog: Mapping[int, CatalogPlayer]) -> None:
        self._index = index
        self._catalog = catalog
        self._cache: dict[int, PlayerRef] = {}
        self.matched_by: dict[str, int] = {"defense": 0, "espnId": 0, "name": 0, "none": 0}
        """How each resolved player was matched (for the feed's status and logs)."""

    @property
    def unmatched(self) -> int:
        return self.matched_by["none"]

    def resolve(self, espn_id: int) -> PlayerRef:
        known = self._cache.get(espn_id)
        if known is None:
            known = self._cache[espn_id] = self._resolve(espn_id)
        return known

    def _resolve(self, espn_id: int) -> PlayerRef:
        listed = self._catalog.get(espn_id)
        team = defense_team(espn_id)
        if team is not None:
            self.matched_by["defense"] += 1
            sleeper_team = normalize_team(team) or team
            return PlayerRef(
                platform_id=str(espn_id),
                player_key=f"sleeper:{sleeper_team}",
                name=(listed.name if listed and listed.name else f"{sleeper_team} D/ST"),
                position=Position.DEF,
                nfl_team=sleeper_team,
            )
        match: SleeperPlayer | None = None
        how = "none"
        if self._index is not None:
            match = self._index.by_espn_id(espn_id)
            how = "espnId" if match is not None else "none"
            if match is None and listed is not None and listed.position and listed.name:
                match = self._index.by_name(listed.name, listed.position, listed.team)
                how = "name" if match is not None else "none"
        self.matched_by[how] += 1
        if match is not None:
            return PlayerRef(
                platform_id=str(espn_id),
                player_key=f"sleeper:{match.player_id}",
                name=(listed.name if listed and listed.name else match.name) or match.player_id,
                position=match.position or (listed.position if listed else None),
                nfl_team=match.team
                if match.team is not None
                else (listed.team if listed else None),
            )
        return PlayerRef(
            platform_id=str(espn_id),
            player_key=f"espn:{espn_id}",
            name=(listed.name if listed and listed.name else f"ESPN player {espn_id}"),
            position=listed.position if listed else None,
            nfl_team=listed.team if listed else None,
        )
