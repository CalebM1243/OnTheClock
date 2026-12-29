"""Average draft position (ADP) and its spread, computed from the corpus.

ADP is stored in **12-team pick units** so drafts of different sizes can be pooled: a
player taken at pick 30 of a 10-team draft counts as pick 36. A draft of ``T`` teams
expects the player at ``adp12 * T / 12``. Players a draft didn't take count as taken
just after that draft's last pick (censored), so a player drafted in only half the
drafts gets a late ADP instead of an optimistic one.

A draft in which a player was **kept** says nothing about where they would have gone:
nobody could draft them. It is left out of that player's average altogether (it is
neither a pick nor a "went undrafted").

ADP is computed separately per season and scoring bucket (``ppr``, ``half``, ``std``,
``-sf`` for superflex), from a different set of drafts than the ones the models are
fitted or tested on, and only from drafts held in weeks before the draft it is used for
(see :class:`ontheclock.prediction.dataset.AdpBook`).
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from ontheclock.domain.enums import Position
from ontheclock.prediction.corpus import CorpusDraft

REFERENCE_TEAMS = 12
MIN_SD = 1.0
"""Floor on the spread, in 12-team picks: even a consensus first pick isn't certain."""


class AdpEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    player_id: str
    name: str = ""
    position: Position | None = None
    nfl_team: str | None = None
    adp: float = Field(gt=0)
    """Mean draft position, 12-team pick units (censored at the end of each draft)."""
    sd: float = Field(ge=0)
    drafted_share: float = Field(ge=0, le=1)
    """Share of the drafts where the player could be drafted (not kept) in which they
    were taken."""


class AdpTable(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str
    """What the table covers, e.g. ``2026/ppr``."""
    drafts: int
    entries: tuple[AdpEntry, ...]
    """Sorted by ADP, best first."""

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=1))

    @classmethod
    def load(cls, path: Path) -> AdpTable:
        return cls.model_validate(json.loads(path.read_text()))


@dataclass(slots=True)
class _Acc:
    name: str = ""
    position: Position | None = None
    nfl_team: str | None = None
    total: float = 0.0
    total_sq: float = 0.0
    drafted: float = 0.0
    kept: float = 0.0
    """Drafts in which the player was a keeper (not part of their average). Like every
    sum here, a weighted count once older weeks are decayed (:meth:`AdpAccumulator.decay`)."""
    end_seen: float = 0.0
    """Sum of the censoring points of the drafts where the player was drafted or kept;
    the drafts that left them undrafted are all the others."""
    end_sq_seen: float = 0.0


class AdpAccumulator:
    """Streams drafts in, produces an :class:`AdpTable` (one pass, bounded memory)."""

    def __init__(self, key: str = "") -> None:
        self.key = key
        self._acc: dict[str, _Acc] = defaultdict(_Acc)
        self._drafts = 0
        self._n = 0.0
        """Weighted count of drafts (equal to :attr:`drafts` until :meth:`decay`)."""
        self._sum_end = 0.0
        self._sum_end_sq = 0.0

    @property
    def drafts(self) -> int:
        """Real drafts seen, whatever their weight."""
        return self._drafts

    @property
    def weight(self) -> float:
        """How many drafts the ones seen so far count for."""
        return self._n

    def decay(self, factor: float) -> None:
        """Weigh every draft seen so far ``factor`` times as much as before (0 < factor
        <= 1), so drafts added after count more: fresher ADP where it moves late."""
        if not 0.0 < factor <= 1.0:
            raise ValueError("a decay factor must be in (0, 1]")
        if factor == 1.0:
            return
        self._n *= factor
        self._sum_end *= factor
        self._sum_end_sq *= factor
        for a in self._acc.values():
            a.total *= factor
            a.total_sq *= factor
            a.drafted *= factor
            a.kept *= factor
            a.end_seen *= factor
            a.end_sq_seen *= factor

    def add(self, draft: CorpusDraft) -> None:
        scale = REFERENCE_TEAMS / draft.teams
        end = (draft.total_picks + 1) * scale
        self._drafts += 1
        self._n += 1.0
        self._sum_end += end
        self._sum_end_sq += end * end
        kept = {pick.player_id for pick in draft.picks if pick.is_keeper}
        seen: set[str] = set()
        for pick in draft.picks:
            if pick.player_id in seen:
                continue
            seen.add(pick.player_id)
            a = self._acc[pick.player_id]
            a.end_seen += end
            a.end_sq_seen += end * end
            a.name = a.name or pick.name
            a.position = a.position or pick.position
            a.nfl_team = pick.nfl_team or a.nfl_team
            if pick.player_id in kept:
                a.kept += 1
                continue
            value = pick.pick_no * scale
            a.total += value
            a.total_sq += value * value
            a.drafted += 1

    def absorb(self, other: AdpAccumulator) -> None:
        """Add every draft ``other`` has seen (``other`` is left unchanged)."""
        self._drafts += other._drafts
        self._n += other._n
        self._sum_end += other._sum_end
        self._sum_end_sq += other._sum_end_sq
        for player_id, b in other._acc.items():
            a = self._acc[player_id]
            a.total += b.total
            a.total_sq += b.total_sq
            a.drafted += b.drafted
            a.kept += b.kept
            a.end_seen += b.end_seen
            a.end_sq_seen += b.end_sq_seen
            a.name = a.name or b.name
            a.position = a.position or b.position
            a.nfl_team = b.nfl_team or a.nfl_team

    def table(self, *, min_share: float = 0.05) -> AdpTable:
        """Players taken in fewer than ``min_share`` of the drafts are left out (they
        are noise, and the censoring would dominate their mean)."""
        n = self._n
        if self._drafts == 0 or n <= 0.0:
            return AdpTable(key=self.key, drafts=0, entries=())
        entries: list[AdpEntry] = []
        for player_id, a in self._acc.items():
            could = n - a.kept  # drafts in which the player could be drafted
            if a.drafted <= 0 or could <= 0 or a.drafted / could < min_share:
                continue
            share = a.drafted / could
            # Each draft that left the player undrafted counts at its own end.
            undrafted = could > a.drafted + 1e-9
            late = max(self._sum_end - a.end_seen, 0.0) if undrafted else 0.0
            late_sq = max(self._sum_end_sq - a.end_sq_seen, 0.0) if undrafted else 0.0
            mean = (a.total + late) / could
            var = max((a.total_sq + late_sq) / could - mean * mean, 0.0)
            entries.append(
                AdpEntry(
                    player_id=player_id,
                    name=a.name,
                    position=a.position,
                    nfl_team=a.nfl_team,
                    adp=round(mean, 3),
                    sd=round(max(math.sqrt(var), MIN_SD), 3),
                    drafted_share=round(share, 4),
                )
            )
        entries.sort(key=lambda e: (e.adp, e.player_id))
        return AdpTable(key=self.key, drafts=self._drafts, entries=tuple(entries))


def compute_adp(
    drafts: Iterable[CorpusDraft], *, key: str = "", min_share: float = 0.05
) -> AdpTable:
    """ADP over ``drafts``."""
    acc = AdpAccumulator(key)
    for draft in drafts:
        acc.add(draft)
    return acc.table(min_share=min_share)


# ------------------------------------------------------- players the table lacks

FILL_MIN_SHARED = 30
"""A list that shares fewer players than this with the table can't be lined up with
it: no player is added from it."""
FILL_NEIGHBOURS = 9
"""How many of the table's players nearest in ADP give an added player his spread."""
FILL_MAX_PLACE = 240.0
"""Deepest place on the list that is read. Sleeper's list holds about 300 players at
places drafts really give them and then thousands more at filler places (600 to 700):
past this, a place says nothing about where a player goes."""
FILL_POSITIONS = frozenset(
    {Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF}
)
"""Only players of these positions are added (the models were fitted on them)."""
FILL_MIN_COVERED = 150
"""A list that places fewer players than this (within :data:`FILL_MAX_PLACE`) is too
short for its silence about a player to mean anything, so nobody is moved behind it.
The Sleeper and ESPN rooms' lists both place about 240."""
FILL_SPARSE_POSITIONS = frozenset({Position.K, Position.DEF})
"""A list may leave kickers and defenses out for reasons other than nobody drafting
them. Unless it places at least :data:`FILL_MIN_OF_POSITION` of one of these positions,
that position's players stay where they are."""
FILL_MIN_OF_POSITION = 10
FILL_SD_SCALE = 1.0
"""An added player's spread, as a multiple of his neighbours' (see the measurement in
docs/ROOM_LIST_ADP.md)."""


@dataclass(frozen=True, slots=True)
class ListedPlayer:
    """A player on a draft room's own list (the platform's current draft order)."""

    player_id: str
    place: float
    """Place on the list, lower is earlier (the platform's ADP)."""
    name: str = ""
    position: Position | None = None
    nfl_team: str | None = None


class RoomList(Mapping[str, float]):
    """A draft room's own list: each player's place on it by player id (what
    :meth:`~ontheclock.prediction.universe.Universe.with_list` reads), and who the
    players are, so the ones the ADP table lacks can be added (:func:`fill_from_list`).
    A plain mapping of places works wherever a list is taken; it only adds nobody."""

    __slots__ = ("_places", "players")

    def __init__(self, players: Iterable[ListedPlayer]) -> None:
        self.players: tuple[ListedPlayer, ...] = tuple(players)
        self._places = {p.player_id: p.place for p in self.players}

    def __getitem__(self, player_id: str) -> float:
        return self._places[player_id]

    def __iter__(self) -> Iterator[str]:
        return iter(self._places)

    def __len__(self) -> int:
        return len(self._places)

    def __repr__(self) -> str:
        return f"RoomList({len(self.players)} players)"


def _move_unlisted_last(
    entries: list[AdpEntry],
    added: list[AdpEntry],
    shared: Mapping[str, float],
    missing: Iterable[ListedPlayer],
) -> None:
    """Move the table ``entries`` the list doesn't place (not in ``shared``) behind the
    deepest of the ones it does, ``added`` included, keeping their order. ``missing``
    are the listed players the table lacks. See :func:`fill_from_list` for when the
    list is too short, or too thin in a position, for that."""
    listed_missing = [p for p in missing if p.place <= FILL_MAX_PLACE]
    if len(shared) + len(listed_missing) < FILL_MIN_COVERED:
        return
    positions = Counter(e.position for e in entries if e.player_id in shared)
    positions.update(p.position for p in listed_missing)
    stay = {p for p in FILL_SPARSE_POSITIONS if positions[p] < FILL_MIN_OF_POSITION}
    deepest = max([e.adp for e in entries if e.player_id in shared] + [e.adp for e in added])
    for i, e in enumerate(entries):
        if e.player_id not in shared and e.position not in stay:
            # The thousandth of his own ADP keeps these players in their order.
            entries[i] = e.model_copy(update={"adp": deepest + 1.0 + e.adp / 1000.0})


def _listed_names(table: AdpTable, listed: Iterable[ListedPlayer]) -> AdpTable:
    """``table`` with each player ``listed`` also names spelled as the list spells him:
    the table was built from past drafts, whose names lack a "Jr." or "III" the lists
    and the advice have. Matched by id only; no number changes."""
    names = {p.player_id: p.name for p in listed if p.name}
    entries = tuple(
        e
        if names.get(e.player_id, e.name) == e.name
        else e.model_copy(update={"name": names[e.player_id]})
        for e in table.entries
    )
    if all(a is b for a, b in zip(entries, table.entries, strict=True)):
        return table
    return table.model_copy(update={"entries": entries})


def fill_from_list(
    table: AdpTable,
    listed: Iterable[ListedPlayer],
    *,
    refresh: float = 0.0,
    sd_scale: float = FILL_SD_SCALE,
    unlisted_last: bool = True,
) -> AdpTable:
    """``table`` plus the players on ``listed`` it doesn't know: rookies, and anyone
    else the drafts the table was made from never took (a mock in December for next
    season stands in last season's table, which has none of next season's rookies).

    The list and the table rank players on different scales, so an added player's ADP
    is read off a quantile map between the two, fitted on the players both have: the
    table's ADP at the same quantile as his place on the list. His spread and drafted
    share are those of the table's players nearest in ADP (``sd_scale`` times the
    spread).

    ``refresh`` moves the players the table knows too: each one's ADP becomes
    ``refresh`` times the map's ADP for his place on the list plus ``1 - refresh``
    times his own (their spreads stay). 0 leaves them exactly as they are; 1 puts the
    whole board in the list's order, on the table's scale. A stand-in table is a season
    old, and the list is what drafts look like now (see docs/ROOM_LIST_ADP.md).

    With ``refresh`` above 0 and ``unlisted_last``, a table player the list doesn't
    place is one the room no longer expects to be drafted: he moves behind the deepest
    player the list places, and these players keep their order among themselves. This
    needs a list that places at least :data:`FILL_MIN_COVERED` players, and leaves
    kickers or defenses alone if it places hardly any of them
    (:data:`FILL_SPARSE_POSITIONS`).

    Only list places up to :data:`FILL_MAX_PLACE` are read, only players of
    :data:`FILL_POSITIONS` are added, and none listed deeper than the deepest player
    both share (the map can't place them). Fewer than :data:`FILL_MIN_SHARED` shared
    players: nobody is added or moved.

    Whatever else happens, a player the list names takes the list's spelling."""
    if not 0.0 <= refresh <= 1.0:
        raise ValueError("refresh must be in [0, 1]")
    listed = tuple(listed)
    table = _listed_names(table, listed)
    known = {e.player_id: e for e in table.entries}
    shared: dict[str, float] = {}
    missing: dict[str, ListedPlayer] = {}
    for player in listed:
        if not (math.isfinite(player.place) and 0 < player.place <= FILL_MAX_PLACE):
            continue
        if player.player_id in known:
            shared.setdefault(player.player_id, player.place)
        elif player.position in FILL_POSITIONS and player.player_id not in missing:
            missing[player.player_id] = player
    if len(shared) < FILL_MIN_SHARED:
        return table
    places = np.sort(np.fromiter(shared.values(), dtype=np.float64))
    adps = np.sort(np.asarray([known[pid].adp for pid in shared], dtype=np.float64))
    by_adp = np.asarray([e.adp for e in table.entries], dtype=np.float64)
    sds = np.asarray([e.sd for e in table.entries], dtype=np.float64)
    shares = np.asarray([e.drafted_share for e in table.entries], dtype=np.float64)
    k = min(FILL_NEIGHBOURS, len(table.entries))
    added: list[AdpEntry] = []
    for player in missing.values():
        if player.place > places[-1]:
            continue
        adp = float(np.interp(player.place, places, adps))
        near = np.argsort(np.abs(by_adp - adp), kind="stable")[:k]
        added.append(
            AdpEntry(
                player_id=player.player_id,
                name=player.name,
                position=player.position,
                nfl_team=player.nfl_team,
                adp=round(max(adp, 1e-3), 3),
                sd=round(max(float(np.median(sds[near])) * sd_scale, MIN_SD), 3),
                drafted_share=round(float(np.median(shares[near])), 4),
            )
        )
    entries = list(table.entries)
    if refresh > 0.0:
        for i, e in enumerate(entries):
            place = shared.get(e.player_id)
            if place is None:
                continue
            mapped = float(np.interp(place, places, adps))
            adp = round(max(refresh * mapped + (1.0 - refresh) * e.adp, 1e-3), 3)
            if adp != e.adp:
                entries[i] = e.model_copy(update={"adp": adp})
    elif not added:
        return table
    if refresh > 0.0 and unlisted_last:
        _move_unlisted_last(entries, added, shared, missing.values())
    entries.extend(added)
    entries.sort(key=lambda e: (e.adp, e.player_id))
    return AdpTable(key=table.key, drafts=table.drafts, entries=tuple(entries))


def fill_from_season(table: AdpTable, season: AdpTable) -> AdpTable:
    """``table`` (one scoring format) plus the players of ``season``, the same season's
    table over every format, that it doesn't know. For a draft whose room gave no list.

    A format's table leaves out everyone taken in few of its drafts (``min_share`` of
    :func:`compute_adp`), so it can hold fewer players than a draft takes: a superflex
    table of 198 for a board of 238 picks. The simulated room then never takes the ones
    left out and runs out of players before the end, so anyone can be had for free later
    and even a kicker costs nothing early (the whole-draft planner put one first in
    round 6). Players it already knows keep their numbers.

    The added ones are placed as :func:`fill_from_list` places a list's, by their order
    in ``season``; the ones deeper than any player both tables have go behind everyone,
    in that order."""
    known = {e.player_id for e in table.entries}
    missing = [e for e in season.entries if e.player_id not in known]
    if not missing or len(season.entries) - len(missing) < FILL_MIN_SHARED:
        return table
    entries = list(
        fill_from_list(
            table,
            (
                ListedPlayer(
                    player_id=e.player_id,
                    place=float(place),
                    # Without a name, a known player keeps the table's spelling.
                    name="" if e.player_id in known else e.name,
                    position=e.position,
                    nfl_team=e.nfl_team,
                )
                for place, e in enumerate(season.entries, start=1)
            ),
        ).entries
    )
    placed = {e.player_id for e in entries}
    deepest = max(e.adp for e in entries)
    sd = float(np.median([e.sd for e in entries[-FILL_NEIGHBOURS:]]))
    share = float(np.median([e.drafted_share for e in entries[-FILL_NEIGHBOURS:]]))
    entries.extend(
        AdpEntry(
            player_id=e.player_id,
            name=e.name,
            position=e.position,
            nfl_team=e.nfl_team,
            # The thousandth of his place keeps these players in their order.
            adp=round(deepest + 1.0 + place / 1000.0, 3),
            sd=round(max(sd, MIN_SD), 3),
            drafted_share=round(share, 4),
        )
        for place, e in enumerate(missing, start=1)
        if e.player_id not in placed and e.position in FILL_POSITIONS
    )
    return AdpTable(key=table.key, drafts=table.drafts, entries=tuple(entries))
