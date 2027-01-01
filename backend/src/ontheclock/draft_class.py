"""The new draft class: combine numbers, where each player was picked, and earlier players
built like him (#2234).

Two free nflverse files (CC BY 4.0, credited on the page): ``combine.csv`` (since 2000)
and ``draft_picks.csv``. Read once a day from February to May, otherwise what was last
read is kept. A failed or thin download changes nothing. Only QBs, RBs, WRs and TEs.
No grade and no forecast: where a player was picked, what he measured, and what three
earlier players of his size and speed became.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import os
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from statistics import pstdev
from typing import Final

import httpx

log = logging.getLogger(__name__)

BASE: Final = "https://github.com/nflverse/nflverse-data/releases/download"
COMBINE_URL: Final = f"{BASE}/combine/combine.csv"
PICKS_URL: Final = f"{BASE}/draft_picks/draft_picks.csv"
TIMEOUT: Final = httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0)
MAX_BYTES: Final = 30 * 1024 * 1024
FIRST_DELAY_S: Final = 45.0
EVERY_S: Final = 24 * 60 * 60
AFTER_FAILURE_S: Final = 60 * 60
READ_MONTHS: Final = (2, 3, 4, 5)
POSITIONS: Final = ("QB", "RB", "WR", "TE")
FIRST_YEAR: Final = 2000
FULL_ENOUGH: Final = 1000
"""Fewer skill players than this across all years is a broken file."""
ALIKE: Final = 3
_SUFFIXES: Final = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})
SETTLED_YEARS: Final = 3
"""A player built like another is from at least this many years before: he has a record."""

TESTS: Final = ("forty", "bench", "vertical", "broad_jump", "cone", "shuttle")
LOWER_IS_BETTER: Final = frozenset({"forty", "cone", "shuttle"})


@dataclass(frozen=True)
class Prospect:
    year: int
    name: str
    position: str
    college: str
    height: int | None
    """Inches."""
    weight: int | None
    forty: float | None = None
    bench: float | None = None
    vertical: float | None = None
    broad_jump: float | None = None
    cone: float | None = None
    shuttle: float | None = None
    pfr_id: str = ""
    round: int | None = None
    pick: int | None = None
    club: str | None = None
    games: int | None = None
    starts: int | None = None
    """Seasons as his club's starter."""
    pro_bowls: int | None = None


def _number(text: str | None) -> float | None:
    try:
        return float(text) if text and text != "NA" else None
    except ValueError:
        return None


def _whole(text: str | None) -> int | None:
    value = _number(text)
    return None if value is None else int(value)


def inches(text: str | None) -> int | None:
    """``6-4`` is 76."""
    feet, _, rest = (text or "").partition("-")
    if not feet.isdecimal() or not rest.isdecimal():
        return None
    return int(feet) * 12 + int(rest)


def _text(row: Mapping[str, str], name: str) -> str:
    value = (row.get(name) or "").strip()
    return "" if value == "NA" else value


def _plain(name: str) -> str:
    """A name without its punctuation and "Jr." or "III", to match across the two files."""
    words = [w.strip(".,").lower() for w in name.split()]
    return "".join(c for w in words if w not in _SUFFIXES for c in w if c.isalpha())


plain_name = _plain
"""For matching this year's picks to another list of players."""


def _key(row: Mapping[str, str], name: str, position: str) -> tuple[int | None, str, str]:
    return _whole(row.get("season")), _plain(_text(row, name)), _text(row, position)


def _by_name(
    combine: Sequence[Mapping[str, str]], drafted: Mapping[str, Mapping[str, str]]
) -> dict[tuple[int | None, str, str], str]:
    """The pick of a measured man the combine file gives no id (or another one): the one
    pick of that year, name and position that no combine row claims by id, where only one
    such combine row asks for it."""
    claimed = {_text(row, "pfr_id") for row in combine} & drafted.keys()
    picks: dict[tuple[int | None, str, str], list[str]] = {}
    for pfr, row in drafted.items():
        if pfr not in claimed:
            picks.setdefault(_key(row, "pfr_player_name", "position"), []).append(pfr)
    asking = Counter(
        _key(row, "player_name", "pos") for row in combine if _text(row, "pfr_id") not in drafted
    )
    return {key: ids[0] for key, ids in picks.items() if len(ids) == 1 and asking[key] == 1}


def joined(
    combine: Sequence[Mapping[str, str]], picks: Sequence[Mapping[str, str]]
) -> tuple[Prospect, ...]:
    """Everyone at the four positions who was measured or picked, from 2000 on. A man picked
    without a combine entry has no numbers; the files are joined on Pro Football Reference's
    id, else on year, name and position where that names one man (see :func:`_by_name`)."""
    drafted = {
        _text(row, "pfr_player_id"): row
        for row in picks
        if (_whole(row.get("season")) or 0) >= FIRST_YEAR and _text(row, "pfr_player_id")
    }
    named = _by_name(combine, drafted)
    found: list[Prospect] = []
    measured: set[str] = set()
    for row in combine:
        year, position = _whole(row.get("season")), _text(row, "pos")
        if year is None or year < FIRST_YEAR or position not in POSITIONS:
            continue
        pfr = _text(row, "pfr_id")
        if pfr not in drafted:
            pfr = named.get(_key(row, "player_name", "pos"), pfr)
        pick = drafted.get(pfr) if pfr else None
        if pfr:
            measured.add(pfr)
        found.append(
            Prospect(
                year=year,
                name=_text(row, "player_name"),
                position=position,
                college=_text(row, "school"),
                height=inches(row.get("ht")),
                weight=_whole(row.get("wt")),
                forty=_number(row.get("forty")),
                bench=_number(row.get("bench")),
                vertical=_number(row.get("vertical")),
                broad_jump=_number(row.get("broad_jump")),
                cone=_number(row.get("cone")),
                shuttle=_number(row.get("shuttle")),
                pfr_id=pfr,
                round=_whole(pick.get("round") if pick else row.get("draft_round")),
                pick=_whole(pick.get("pick") if pick else row.get("draft_ovr")),
                club=(_text(pick, "team") if pick else _text(row, "draft_team")) or None,
                **_became(pick),
            )
        )
    for pfr, row in drafted.items():
        position = _text(row, "position")
        year = _whole(row.get("season"))
        if pfr in measured or position not in POSITIONS or year is None:
            continue
        found.append(
            Prospect(
                year=year,
                name=_text(row, "pfr_player_name"),
                position=position,
                college=_text(row, "college"),
                height=None,
                weight=None,
                pfr_id=pfr,
                round=_whole(row.get("round")),
                pick=_whole(row.get("pick")),
                club=_text(row, "team") or None,
                **_became(row),
            )
        )
    return tuple(found)


def _became(pick: Mapping[str, str] | None) -> dict[str, int | None]:
    if pick is None:
        return {"games": None, "starts": None, "pro_bowls": None}
    return {
        "games": _whole(pick.get("games")),
        "starts": _whole(pick.get("seasons_started")),
        "pro_bowls": _whole(pick.get("probowls")),
    }


def better_than(value: float, earlier: Sequence[float], test: str) -> int | None:
    """The percent of ``earlier`` results this one beats, rounded down; ties aren't beaten."""
    if not earlier:
        return None
    lower = test in LOWER_IS_BETTER
    beaten = sum(1 for other in earlier if (other > value if lower else other < value))
    return 100 * beaten // len(earlier)


class Position:
    """The players of one position, ready to be compared with."""

    def __init__(self, players: Sequence[Prospect]) -> None:
        self.players = tuple(players)
        self._spread = {
            name: pstdev(values) or 1.0
            for name in ("height", "weight", "forty")
            if len(values := [v for p in players if (v := getattr(p, name)) is not None]) > 1
        }

    def percents(self, player: Prospect) -> dict[str, int]:
        """For each test he did, the share of earlier players at his position he beat."""
        earlier = [p for p in self.players if p.year < player.year]
        found = {}
        for test in TESTS:
            value = getattr(player, test)
            if value is None:
                continue
            others = [v for p in earlier if (v := getattr(p, test)) is not None]
            percent = better_than(value, others, test)
            if percent is not None:
                found[test] = percent
        return found

    def _apart(self, one: Prospect, other: Prospect) -> float | None:
        """How different two players' size and speed are, in spreads of the position; speed
        counts only when both ran."""
        total, counted = 0.0, 0
        for name, spread in self._spread.items():
            a, b = getattr(one, name), getattr(other, name)
            if a is None or b is None:
                if name == "forty" and a is None:
                    continue
                return None
            total += ((a - b) / spread) ** 2
            counted += 1
        return total / counted if counted else None

    def alike(self, player: Prospect) -> tuple[Prospect, ...]:
        """The three earlier players closest in size and speed, whatever became of them."""
        apart = [
            (distance, -other.year, other.name, other)
            for other in self.players
            if other.year <= player.year - SETTLED_YEARS
            and (distance := self._apart(player, other)) is not None
        ]
        apart.sort(key=lambda item: item[:3])
        return tuple(item[3] for item in apart[:ALIKE])


@dataclass(frozen=True)
class Row:
    player: Prospect
    percents: Mapping[str, int]
    alike: tuple[Prospect, ...]


class DraftClasses:
    """Every class, worked out year by year as asked."""

    def __init__(self, players: tuple[Prospect, ...]) -> None:
        self.players = players
        self.years = tuple(sorted({p.year for p in players}, reverse=True))
        self._positions = {
            position: Position([p for p in players if p.position == position])
            for position in POSITIONS
        }
        self._classes: dict[int, tuple[Row, ...]] = {}

    def year(self, year: int) -> tuple[Row, ...]:
        """One year's players, picked ones first in the order picked."""
        if year not in self.years:
            return ()
        if year not in self._classes:
            chosen = sorted(
                (p for p in self.players if p.year == year),
                key=lambda p: (p.pick is None, p.pick or 0, p.name),
            )
            self._classes[year] = tuple(
                Row(
                    p, self._positions[p.position].percents(p), self._positions[p.position].alike(p)
                )
                for p in chosen
            )
        return self._classes[year]


def _read_csv(client: httpx.Client, url: str) -> list[dict[str, str]]:
    held = bytearray()
    with client.stream("GET", url) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            held += chunk
            if len(held) > MAX_BYTES:
                raise RuntimeError("the file is too big")
    return list(csv.DictReader(io.StringIO(held.decode("utf-8"))))


def download() -> tuple[Prospect, ...]:
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        return joined(_read_csv(client, COMBINE_URL), _read_csv(client, PICKS_URL))


def _today() -> date:
    return datetime.now(UTC).date()


class ClassKeeper:
    def __init__(
        self,
        folder: Path | None,
        *,
        fetch: Callable[[], tuple[Prospect, ...]] = download,
        today: Callable[[], date] = _today,
    ) -> None:
        # A new name whenever the join changes: outside spring a kept list is not read again.
        self._path = folder / "draft-class-2.json" if folder else None
        self._fetch = fetch
        self._today = today
        self.classes: DraftClasses | None = self._read()

    def _read(self) -> DraftClasses | None:
        if self._path is None or not self._path.is_file():
            return None
        try:
            kept = json.loads(self._path.read_text("utf-8"))
            return DraftClasses(tuple(Prospect(**row) for row in kept))
        except (OSError, ValueError, TypeError) as exc:
            log.warning("the kept draft classes can't be read (%s)", type(exc).__name__)
            return None

    def due(self) -> bool:
        """Whether today is a day to read the files again."""
        return self.classes is None or self._today().month in READ_MONTHS

    def refresh(self) -> bool:
        """Read the files; ``False`` leaves what was held. Never raises."""
        try:
            players = self._fetch()
            if len(players) < FULL_ENOUGH:
                raise ValueError(f"only {len(players)} players")
        except Exception as exc:  # an extra: the last good list stays
            log.warning("the draft class was not refreshed (%s)", type(exc).__name__)
            return False
        self.classes = DraftClasses(players)
        if self._path is not None:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                part = self._path.with_suffix(".part")
                part.write_text(json.dumps([asdict(p) for p in players]), "utf-8")
                os.replace(part, self._path)
            except OSError as exc:
                log.warning("the draft classes could not be kept (%s)", type(exc).__name__)
        return True

    async def run(self) -> None:
        wait = FIRST_DELAY_S
        while True:
            await asyncio.sleep(wait)
            done = not self.due() or await asyncio.to_thread(self.refresh)
            wait = EVERY_S if done else AFTER_FAILURE_S
