"""Yahoo players as our players: Yahoo's ids mapped onto Sleeper's.

Everything downstream of the adapters knows players by ``player_key``, which is
``sleeper:<sleeper player id>`` (see :mod:`ontheclock.adapters.espn.players`). A Yahoo
pick is useful only once its player has a Sleeper id. How a Yahoo id is matched, best
first:

1. **Team defenses**: the player list says ``DEF`` and a team; Sleeper's id for a
   defense is the team's abbreviation.
2. **Sleeper's own record of Yahoo ids** (``yahoo_id`` in its player list). Measured
   24 December 2026: only 69 of its top 200 players by search rank have one (18 of the
   top 60), so this is a help, not the way.
3. **Name, position and NFL team**, from the player list the extension sends with the
   league. Two players left after that are not guessed between.

A player none of that matches keeps a Yahoo key (``yahoo:<id>``): the board shows him,
predictions count him as "someone we don't know was drafted", and advice can't rank him.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.adapters.yahoo.schemas import YahooPlayer
from ontheclock.domain.enums import Position
from ontheclock.domain.models import PlayerRef
from ontheclock.domain.nfl import normalize_position, normalize_team
from ontheclock.prediction.adp import ListedPlayer, RoomList

MAX_CATALOG = 6000
"""Players accepted from the extension's list."""
MAX_PLACE = 1000
"""Ranks past this are not read."""
KEY_PREFIX = "yahoo:"

_PREFERRED = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF)


@dataclass(frozen=True, slots=True)
class CatalogPlayer:
    """One Yahoo player as the extension's list describes him."""

    yahoo_id: int
    name: str
    position: Position | None
    team: str | None
    rank: float | None = None


def position_of(label: str | None) -> Position | None:
    """A Yahoo eligibility string (``WR``, ``RB,WR``, ``RB WR``) as one position: the
    first of the standard positions in it, else the first one we know."""
    if not label:
        return None
    parts = [normalize_position(p) for p in label.replace("/", ",").replace(" ", ",").split(",")]
    known = [p for p in parts if p is not None]
    return next((p for p in known if p in _PREFERRED), known[0] if known else None)


def catalog_from(players: Iterable[YahooPlayer]) -> dict[int, CatalogPlayer]:
    out: dict[int, CatalogPlayer] = {}
    for player in players:
        if len(out) >= MAX_CATALOG:
            break
        out[player.id] = CatalogPlayer(
            player.id,
            player.name or "",
            position_of(player.position),
            normalize_team(player.team),
            player.rank,
        )
    return out


def _no_name(yahoo_id: int | str) -> str:
    return f"Yahoo player {yahoo_id}"


def is_unnamed(player: PlayerRef) -> bool:
    """Neither matched to Sleeper nor in Yahoo's list: nothing but a number."""
    return player.player_key.startswith(KEY_PREFIX) and player.name == _no_name(player.platform_id)


class YahooPlayerResolver:
    """Yahoo id -> :class:`PlayerRef`, for one followed draft."""

    def __init__(self, index: SleeperIndex | None, catalog: Mapping[int, CatalogPlayer]) -> None:
        self._index = index
        self._catalog = catalog
        self._cache: dict[int, PlayerRef] = {}
        self.matched_by: dict[str, int] = {"defense": 0, "yahooId": 0, "name": 0, "none": 0}
        """How each resolved player was matched (for the feed's status and logs)."""

    @property
    def has_index(self) -> bool:
        return self._index is not None

    def use(self, index: SleeperIndex) -> None:
        """Match with this list from now on; everyone is matched again when next asked."""
        self._index = index
        self._cache.clear()
        self.matched_by = dict.fromkeys(self.matched_by, 0)

    def match_again(self, yahoo_id: int) -> None:
        """The catalog now describes this player: match him afresh when next asked."""
        self._cache.pop(yahoo_id, None)

    @property
    def unmatched(self) -> int:
        return self.matched_by["none"]

    def resolve(self, yahoo_id: int) -> PlayerRef:
        known = self._cache.get(yahoo_id)
        if known is None:
            known = self._cache[yahoo_id] = self._resolve(yahoo_id)
        return known

    def _resolve(self, yahoo_id: int) -> PlayerRef:
        listed = self._catalog.get(yahoo_id)
        if listed is not None and listed.position is Position.DEF and listed.team:
            self.matched_by["defense"] += 1
            return PlayerRef(
                platform_id=str(yahoo_id),
                player_key=f"sleeper:{listed.team}",
                name=listed.name or f"{listed.team} D/ST",
                position=Position.DEF,
                nfl_team=listed.team,
            )
        match: SleeperPlayer | None = None
        how = "none"
        if self._index is not None:
            match = self._index.by_yahoo_id(yahoo_id)
            how = "yahooId" if match is not None else "none"
            if match is None and listed is not None and listed.position and listed.name:
                match = self._index.by_name(listed.name, listed.position, listed.team)
                how = "name" if match is not None else "none"
        self.matched_by[how] += 1
        if match is not None:
            return PlayerRef(
                platform_id=str(yahoo_id),
                player_key=f"sleeper:{match.player_id}",
                name=(listed.name if listed and listed.name else match.name) or match.player_id,
                position=match.position or (listed.position if listed else None),
                nfl_team=match.team
                if match.team is not None
                else (listed.team if listed else None),
            )
        return PlayerRef(
            platform_id=str(yahoo_id),
            player_key=f"{KEY_PREFIX}{yahoo_id}",
            name=(listed.name if listed and listed.name else _no_name(yahoo_id)),
            position=listed.position if listed else None,
            nfl_team=listed.team if listed else None,
        )


def _advice_name(index: SleeperIndex | None, key: str) -> str | None:
    """Sleeper's spelling of the player ``key``, which is the advice's."""
    known = None if index is None else index.players.get(key)
    return None if known is None else known.name


def room_places(
    players: Iterable[YahooPlayer],
    resolver: YahooPlayerResolver,
    index: SleeperIndex | None = None,
) -> RoomList:
    """Yahoo's own overall rank as a room list: each player's place, by the id the pick
    models know him by (his Sleeper id, a defense's team), with his name, position and
    team so the players the models' ADP table lacks can be added to it. A player's place
    is his rank, or his average pick when Yahoo gives no rank. Players matched to no
    Sleeper player are left out: the models can't place them anyway."""
    best: dict[str, ListedPlayer] = {}
    for player in players:
        place = player.rank if player.rank is not None else player.adp
        if place is None or not 1 <= place <= MAX_PLACE:
            continue
        ref = resolver.resolve(player.id)
        if not ref.player_key.startswith("sleeper:"):
            continue
        key = ref.player_key.removeprefix("sleeper:")
        if key in best and best[key].place <= place:
            continue
        best[key] = ListedPlayer(
            player_id=key,
            place=float(place),
            name=_advice_name(index, key) or ref.name,
            position=ref.position,
            nfl_team=ref.nfl_team,
        )
    return RoomList(sorted(best.values(), key=lambda p: (p.place, p.player_id)))
