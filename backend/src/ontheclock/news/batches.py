"""What each agent is given: the news items in the evidence log, the players they are
about (from the newest roster in the log), split into one batch per team.

Nothing is left out to save allowance. An item about players of two teams goes to both;
players without a team go to the ``NONE`` batch; a team too big for one call is split
by player.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from ontheclock.domain.nfl import NFL_TEAMS, normalize_team
from ontheclock.news.evidence import EvidenceError, EvidenceStore, Record

NEWS_SOURCE = "gdelt.gal"
ROSTER_SOURCE = "nflverse.rosters"
NO_TEAM = "NONE"
MAX_TITLE = 300
MAX_DESC = 1_000
_ID = re.compile(r"[0-9]{1,12}")

Ref = tuple[int, int]
"""(log line, item number): one news item."""


@dataclass(frozen=True)
class Item:
    seq: int
    item: int
    log_url: str
    stored_at: datetime
    title: str
    desc: str
    players: tuple[str, ...]
    """gsis ids."""
    published: str = ""
    """When the site says it was published; '' when that is not known."""
    article: str = ""
    """The article's own address."""

    @property
    def key(self) -> str:
        """The same article with the same words in every copy of its day: a page that
        comes back with new text is news again."""
        words = hashlib.sha256(f"{self.title}\n{self.desc}".encode()).hexdigest()[:12]
        return f"{self.article or f'{self.seq}:{self.item}'}#{words}"

    @property
    def ref(self) -> Ref:
        return self.seq, self.item


@dataclass(frozen=True)
class Player:
    id: str
    """Sleeper id, the one events carry."""
    name: str
    position: str
    team: str


@dataclass(frozen=True)
class Batch:
    name: str
    team: str
    players: tuple[Player, ...]
    items: tuple[Item, ...]
    of: Mapping[Ref, tuple[str, ...]] = field(default_factory=dict)
    """Each item's players among ``players`` (Sleeper ids)."""
    cutoff: str = ""
    hide_team: bool = False
    """The roster is newer than the cutoff, so its team holds later moves: it only groups
    the players, and the agent is not told it."""

    @property
    def refs(self) -> list[Ref]:
        return [item.ref for item in self.items]


def _item(raw: object, record: Record) -> Item | None:
    if not isinstance(raw, dict):
        return None
    try:
        number, players = raw["item"], raw["players"]
        stored = datetime.fromisoformat(raw["stored_at"])
        title, desc = raw["title"], raw.get("desc") or ""
    except (KeyError, TypeError, ValueError):
        return None
    if type(number) is not int or number < 1 or not isinstance(players, list):
        return None
    if not isinstance(title, str) or not isinstance(desc, str) or stored.tzinfo is None:
        return None
    ids = tuple(p for p in players if isinstance(p, str))
    published = raw.get("published")
    if not isinstance(published, str) or raw.get("dated") is False:
        published = ""
    return Item(
        record.seq,
        number,
        record.url,
        stored,
        title[:MAX_TITLE],
        desc[:MAX_DESC],
        ids,
        published[:40],
        str(raw.get("url") or ""),
    )


def read_items(
    store: EvidenceStore, records: Iterable[Record], seqs: frozenset[int] | None = None
) -> tuple[list[Item], int]:
    """Every item of the news lines, and how many lines of a body could not be read. The
    lines are the newest of each day, or exactly ``seqs`` (a saved run's)."""
    news = [r for r in records if r.source == NEWS_SOURCE]
    if seqs is None:
        lines = list({r.url: r for r in news}.values())
    else:
        lines = [r for r in news if r.seq in seqs]
    items: list[Item] = []
    bad = 0
    for record in sorted(lines, key=lambda r: r.seq):
        for line in store.load(record).decode("utf-8", errors="replace").split("\n"):
            if not line.strip():
                continue
            try:
                item = _item(json.loads(line), record)
            except ValueError:
                item = None
            if item is None:
                bad += 1
            else:
                items.append(item)
    return items, bad


def roster_record(records: Iterable[Record], seq: int | None = None) -> Record:
    """The roster line to use: line ``seq``, or the newest one of the latest season."""
    rosters = [r for r in records if r.source.startswith(ROSTER_SOURCE)]
    if seq is not None:
        rosters = [r for r in rosters if r.seq == seq]
    if not rosters:
        raise EvidenceError("the log holds no roster: run `ontheclock news collect` first")
    return max(rosters, key=lambda r: (r.source, r.seq))


def read_roster(store: EvidenceStore, record: Record) -> dict[str, Player | None]:
    """gsis id to player; None for a player without a Sleeper id (no event can name him)."""
    text = store.load(record).decode("utf-8", errors="replace")
    out: dict[str, Player | None] = {}
    for row in csv.DictReader(io.StringIO(text)):
        gsis = row.get("gsis_id") or ""
        if not gsis:
            continue
        sleeper = (row.get("sleeper_id") or "").removesuffix(".0")
        name = (row.get("full_name") or "").strip()
        if not _ID.fullmatch(sleeper) or not name:
            out.setdefault(gsis, None)
            continue
        team = normalize_team(row.get("team")) or ""
        out[gsis] = Player(
            sleeper, name, row.get("position") or "", team if team in NFL_TEAMS else NO_TEAM
        )
    return out


def item_json(item: Item, players: Sequence[str]) -> str:
    """The item as the agent sees it. ``<`` is escaped so news text cannot close the
    data block."""
    value = {
        "seq": item.seq,
        "item": item.item,
        "url": item.log_url,
        "published": item.published or "date unknown",
        "stored_at": item.stored_at.isoformat(),
        "title": item.title,
        "desc": item.desc,
        "players": list(players),
    }
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")


def _player_json(player: Player) -> str:
    value = {"id": player.id, "name": player.name, "position": player.position}
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")


def render(batch: Batch) -> str:
    """The user message of one batch."""
    players = ",\n".join(_player_json(p) for p in batch.players)
    items = ",\n".join(item_json(i, batch.of[i.ref]) for i in batch.items)
    team = "" if batch.hide_team else f'"team": "{batch.team}",\n'
    return (
        f'<data>\n{{"news_up_to": "{batch.cutoff}",\n{team}"players": [\n{players}\n],\n'
        f'"items": [\n{items}\n]}}\n</data>\n'
    )


class _Packer:
    """Fills batches of one team up to the size limit, player by player."""

    def __init__(self, team: str, players: Mapping[str, Player], limit: int) -> None:
        self.team, self.players, self.limit = team, players, limit
        self.done: list[Batch] = []
        self._reset()

    def _reset(self) -> None:
        self.items: dict[Ref, Item] = {}
        self.of: dict[Ref, set[str]] = {}
        self.named: set[str] = set()
        self.size = 100

    def cost(self, player: str, items: Sequence[Item]) -> int:
        size = 0 if player in self.named else len(_player_json(self.players[player])) + 2
        for item in items:
            if item.ref not in self.items:
                size += len(item_json(item, [player])) + 2
            elif player not in self.of[item.ref]:
                size += len(player) + 4
        return size

    def add(self, player: str, items: Sequence[Item]) -> None:
        cost = self.cost(player, items)
        if self.items and self.size + cost > self.limit:
            self.close()
            cost = self.cost(player, items)
        if self.size + cost > self.limit and len(items) > 1:
            for item in items:  # one player's news alone is too big: item by item
                self.add(player, [item])
            return
        self.size += cost
        self.named.add(player)
        for item in items:
            self.items[item.ref] = item
            self.of.setdefault(item.ref, set()).add(player)

    def close(self) -> None:
        if self.items:
            self.done.append(
                Batch(
                    f"{self.team}-{len(self.done) + 1}",
                    self.team,
                    tuple(self.players[p] for p in sorted(self.named)),
                    tuple(self.items[ref] for ref in sorted(self.items)),
                    {ref: tuple(sorted(ids)) for ref, ids in self.of.items()},
                )
            )
        self._reset()


def make_batches(
    items: Iterable[Item],
    roster: Mapping[str, Player | None],
    limit: int,
    read: frozenset[tuple[str, str]] = frozenset(),
) -> tuple[list[Batch], int]:
    """Batches of at most ``limit`` characters (one item alone may exceed it, which the
    item's own length caps keep small), leaving out what ``read`` says a team's agent has
    already had. Also the number of items none of whose players an event could name."""
    teams: dict[str, dict[str, list[Item]]] = {}
    players: dict[str, Player] = {}
    unnamed = 0
    for item in items:
        known = [p for gsis in item.players if (p := roster.get(gsis)) is not None]
        unnamed += not known
        for player in known:
            if (player.team, item.key) not in read:
                players[player.id] = player
                teams.setdefault(player.team, {}).setdefault(player.id, []).append(item)
    batches: list[Batch] = []
    for team in sorted(teams):
        packer = _Packer(team, players, limit)
        for player_id, mine in sorted(teams[team].items()):
            packer.add(player_id, mine)
        packer.close()
        batches += packer.done
    return batches, unnamed
