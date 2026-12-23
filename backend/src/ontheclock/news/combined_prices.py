"""``ontheclock news combined-prices``: paid drafters' prices for the combined number (#871).

From the round-one file of Underdog's Best Ball Mania picks, which Underdog releases after the
contest "for research and transparency purposes" (amendment 3 and 5 of
``docs/PRESEASON_TEST_2027.md``), to one small file per season::

    season,name,position,adp,share,rooms

Only the pick columns are read. The file also carries results (points, places, who advanced) and
user names; those columns are never looked at, kept, written or printed, and the output has
no user in it. The file is streamed line by line, whether it is a local file or an https address
(several GB), and nothing but the totals is held.

Rules (amendment 5): drafts that started 21 to 27 August of the season, ``tournament_round_number``
1. ``adp`` is the mean overall pick; a room that left the player out counts as pick 217.
``share`` is the share of rooms that took him, ``rooms`` the number that did. A player taken in
under 2% of rooms is dropped.
"""

from __future__ import annotations

import codecs
import csv
import hashlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import httpx

from ontheclock.news.score2027 import ScoreError

POSITIONS = ("QB", "RB", "WR", "TE")
LEFT_OUT_PICK = 217
"""A room of 12 teams and 18 rounds has 216 picks."""
MIN_SHARE = 0.02
FIRST_DAY, LAST_DAY = (8, 21), (8, 27)
MAX_BYTES = 30_000_000_000
MAX_LINE = 1_000_000
"""A line longer than this is not a pick file."""
CONNECT_TIMEOUT = 30.0
READ_TIMEOUT = 120.0
ROUND_COLUMN = "tournament_round_number"
COLUMNS: Mapping[str, tuple[str, ...]] = {
    "draft": ("draft_id",),
    "time": ("draft_time",),
    "round": (ROUND_COLUMN,),
    "pick": ("overall_pick_number", "pick_number"),
    "name": ("player_name", "name"),
    "position": ("position_name", "position"),
}
"""The only columns read, each with the names it may have (the first present is used)."""

Say = Callable[[str], None]


@dataclass(frozen=True)
class Price:
    season: int
    name: str
    position: str
    adp: float
    share: float
    rooms: int


@dataclass(frozen=True)
class Read:
    prices: dict[int, list[Price]]
    sha256: str
    rows: int
    kept: int


def _columns(header: Sequence[str]) -> dict[str, int]:
    found: dict[str, int] = {}
    for key, options in COLUMNS.items():
        index = next((header.index(o) for o in options if o in header), None)
        if index is None and key == "draft":
            index = 0  # the released files start with the draft's id (the study read them so)
        if index is None:
            raise ScoreError(f"the picks file lacks a column for {key}: {' or '.join(options)}")
        found[key] = index
    return found


def in_window(text: str, seasons: frozenset[int]) -> int | None:
    """The season of a draft that started 21 to 27 August, else ``None``."""
    try:
        day = date.fromisoformat(text.strip()[:10])
    except ValueError:
        return None
    if day.year not in seasons or not (FIRST_DAY <= (day.month, day.day) <= LAST_DAY):
        return None
    return day.year


def lines_of(where: str, digest: hashlib._Hash) -> Iterator[str]:
    """The lines of a local file or an https address, streamed and hashed as they come."""
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    pending = ""
    total = 0

    def chunks() -> Iterator[bytes]:
        nonlocal total
        if urlparse(where).scheme == "https":
            timeout = httpx.Timeout(READ_TIMEOUT, connect=CONNECT_TIMEOUT)
            with (
                httpx.Client(timeout=timeout, follow_redirects=True, max_redirects=5) as client,
                client.stream("GET", where) as response,
            ):
                if response.status_code != 200:
                    raise ScoreError(f"the prices source answered {response.status_code}")
                for chunk in response.iter_bytes(1 << 20):
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise ScoreError("the picks file is larger than any real one")
                    yield chunk
        else:
            with Path(where).open("rb") as handle:
                while chunk := handle.read(1 << 20):
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise ScoreError("the picks file is larger than any real one")
                    yield chunk

    for chunk in chunks():
        digest.update(chunk)
        pending += decoder.decode(chunk)
        *done, pending = pending.split("\n")
        if len(pending) > MAX_LINE:
            raise ScoreError("a line of the picks file is far too long")
        yield from done
    pending += decoder.decode(b"", final=True)
    if pending:
        yield pending


def read_picks(where: str, seasons: Sequence[int]) -> Read:
    """Prices of every season in ``seasons``, from the picks file at ``where``."""
    wanted = frozenset(seasons)
    digest = hashlib.sha256()
    reader = csv.reader(lines_of(where, digest))
    try:
        header = next(reader)
    except StopIteration:
        raise ScoreError("the picks file is empty") from None
    index = _columns([h.strip() for h in header])
    need = max(index.values())
    rooms: dict[int, set[str]] = {s: set() for s in wanted}
    totals: dict[tuple[int, str, str], list[int]] = {}
    rows = kept = 0
    for row in reader:
        rows += 1
        if len(row) <= need or row[index["round"]].strip() != "1":
            continue
        season = in_window(row[index["time"]], wanted)
        position = row[index["position"]].strip()
        if season is None or position not in POSITIONS:
            continue
        try:
            pick = int(float(row[index["pick"]]))
        except ValueError:
            continue
        room = row[index["draft"]]
        key = (season, row[index["name"]].strip(), position)
        rooms[season].add(room)
        entry = totals.setdefault(key, [0, 0])
        entry[0] += pick
        entry[1] += 1
        kept += 1
    prices: dict[int, list[Price]] = {}
    for season in sorted(wanted):
        count = len(rooms[season])
        if not count:
            raise ScoreError(f"no round-one drafts that started 21 to 27 August {season}")
        found = []
        for (year, name, position), (total, taken) in totals.items():
            share = taken / count
            if year != season or share < MIN_SHARE:
                continue
            adp = (total + (count - taken) * LEFT_OUT_PICK) / count
            found.append(Price(season, name, position, adp, share, taken))
        prices[season] = sorted(found, key=lambda p: (p.adp, p.name, p.position))
    return Read(prices, digest.hexdigest(), rows, kept)


def write_prices(read: Read, out: Path) -> list[Path]:
    """One ``prices-<season>.csv`` per season in ``out`` (a git-ignored folder)."""
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for season, prices in read.prices.items():
        path = out / f"prices-{season}.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["season", "name", "position", "adp", "share", "rooms"])
            for p in prices:
                writer.writerow(
                    [p.season, p.name, p.position, f"{p.adp:.3f}", f"{p.share:.4f}", p.rooms]
                )
        written.append(path)
    return written


def build(where: str, seasons: Sequence[int], out: Path, say: Say) -> None:
    read = read_picks(where, seasons)
    say(f"picks file sha256:{read.sha256}")
    say(f"{read.rows} lines read, {read.kept} picks of the window kept")
    for path in write_prices(read, out):
        season = int(path.stem.split("-")[1])
        say(f"{season}: {len(read.prices[season])} players -> {path}")
