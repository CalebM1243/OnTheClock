"""News headlines about players (issue #3107): title, site, address and time, each opening
the story where it was written. Found in the GDELT Article List (:mod:`.news.gdelt`, whose
reader and rules for old stories are used as they are); never the story, its summary or its
picture.

A headline is kept only when it is in English, a player's full name is in the *title*, and
the site is on the list in ``news/sites.json``: without that list one story comes a hundred
times from radio stations, and some sites make reports up. Gossip, betting and profile
pages are dropped, and so is a title already held.

* Every :data:`EVERY_S` the minutes not read yet are read, up to :data:`BEHIND` ago, one
  file at a time on a worker thread. A start goes back :data:`BACK` at most, with a pause
  after each minute.
* A minute without a file is normal (about seven of eight). A file that can't be read is
  left out. When the bucket itself doesn't answer the round ends and the next one goes on
  from there; after :data:`TRIES` rounds at one minute that minute is given up.
* A title is a stranger's text. It is for showing as plain text only: never in an alert, a
  shared picture or advice.
* Nothing here writes to the evidence log of the research tests.
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import re
import threading
import time
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from importlib.resources import files
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit

import httpx

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.domain.enums import Position
from ontheclock.handcuffs.keeper import TEAMS
from ontheclock.news.gdelt import (
    SUFFIXES,
    Article,
    GdeltError,
    Names,
    download,
    file_url,
    read_file,
    title_key,
    words,
)

log = logging.getLogger(__name__)

HEADLINES_FILE: Final = "headlines.json"
KEEP: Final = timedelta(days=14)
MAX_ROWS: Final = 6000
MAX_TITLE: Final = 200
MAX_URL: Final = 1000
MOST_MARKS: Final = 2
MAX_FILE_BYTES: Final = 20_000_000
"""A file bigger than this is not read (it is not ours)."""

FIRST_DELAY_S: Final = 90.0
EVERY_S: Final = 300.0
BEHIND: Final = timedelta(minutes=3)
"""A file is there about two minutes after the minute it is named for."""
BACK: Final = timedelta(hours=24)
PAUSE_S: Final = 0.5
SAVE_EVERY: Final = 30
"""Minutes read between two saves, so a restart in the middle loses little."""
TRIES: Final = 3
FILE_DEADLINE_S: Final = 120.0
READ_DEADLINE_S: Final = 5.0
"""For unpacking and reading one file, which takes a tenth of a second."""
MOST_PACKED: Final = 8_000_000
MOST_UNPACKED: Final = 30_000_000
MOST_FOUND: Final = 2_000
"""Far under what the research reader allows, as this runs in the live server. The biggest
file of three days had 2.2 MB, 6 MB unpacked and 7,836 lines."""
TIMEOUT: Final = httpx.Timeout(connect=10.0, read=20.0, write=10.0, pool=10.0)
USER_AGENT: Final = "headline-reader/1"
_MINUTE: Final = timedelta(minutes=1)

_FANTASY: Final = frozenset({Position.QB, Position.RB, Position.WR, Position.TE, Position.K})


def _sites() -> frozenset[str]:
    lists = json.loads(files("ontheclock.news").joinpath("sites.json").read_text("utf-8"))
    return frozenset(site for group in lists.values() for site in group)


SITES: Final = _sites()

_OFF_FIELD: Final = re.compile(
    r"\b(wedding|girlfriend|wife|fianc[eé]e?|dating|kardashian|swift|swifties|podcast"
    r"|promo|promos|bonus code|odds|parlays?|props?|betting|sportsbook|best bets"
    r"|(?<!new )jerseys?|net worth)\b",
    re.IGNORECASE,
)
"""Gossip, betting and shopping, looked for with the players' own names taken out
(D'Andre Swift is a running back)."""
_PROFILE: Final = re.compile(
    r"\bnews, stats\b|\bstats, bio\b|\bnews, rumou?rs\b|: breaking news\b", re.IGNORECASE
)
"""A standing page about one player, listed again and again as if it were new."""
_COLLEGE: Final = re.compile(r"\b(freshman|class of|recruits?|recruiting)\b", re.IGNORECASE)
"""Said of a namesake who isn't in the NFL yet."""
_HOST: Final = re.compile(r"(?:[a-z0-9-]+\.)+[a-z]+")
_YEAR: Final = re.compile(r"\b(?:19|20)\d\d\b")


@dataclass(frozen=True)
class Headline:
    time: str
    """When it was published, ISO in UTC."""
    site: str
    title: str
    url: str
    players: tuple[str, ...]
    """Sleeper ids."""


# ---------------------------------------------------------------- what is kept


class Players:
    """The players a title may be about, by the names on Sleeper's list: those at a
    fantasy position who have a club. One without a club shares his name with a coach, a
    college player or somebody else too often. A name two of them have says nothing."""

    def __init__(self, listed: Mapping[str, SleeperPlayer]) -> None:
        by_name: dict[tuple[str, ...], list[SleeperPlayer]] = {}
        for player in listed.values():
            if player.team and (key := _name_key(player.name)):
                by_name.setdefault(key, []).append(player)
        self._names: list[tuple[str, str]] = []
        self._clubs: dict[str, tuple[str, tuple[str, ...]]] = {}
        for key, held in by_name.items():
            ours = [p for p in held if p.position in _FANTASY]
            if len(ours) != 1:
                continue
            him = ours[0]
            self._names.append((" ".join(key), him.player_id))
            if others := tuple(_club(p) for p in held if p is not him):
                self._clubs[him.player_id] = (_club(him), others)
        self.names = Names(self._names)
        self._spelled = {pid: name.split() for name, pid in self._names}

    def in_title(self, title: str) -> tuple[str, ...]:
        said = set(words(title))
        return tuple(pid for pid in self.names.find(title) if not self._namesake(pid, said))

    def _namesake(self, player_id: str, said: set[str]) -> bool:
        """The title names the club of a defender with the same name, and not his."""
        club, others = self._clubs.get(player_id, ("", ()))
        return club not in said and any(other in said for other in others)

    def without(self, title: str, players: Iterable[str]) -> str:
        """The title's words with these players' names taken out."""
        text = f" {' '.join(words(title))} "
        for player in players:
            text = text.replace(f" {' '.join(self._spelled[player])} ", " ")
        return text


def _name_key(name: str) -> tuple[str, ...]:
    parts = words(name)
    while parts and parts[-1] in SUFFIXES:
        parts.pop()
    return tuple(parts) if len(parts) > 1 else ()


def _club(player: SleeperPlayer) -> str:
    return TEAMS.get(player.team or "", "").rpartition(" ")[2].casefold()


def plain(title: str) -> str:
    """One line of visible characters, at most :data:`MAX_TITLE`: no control or
    direction-changing characters, no HTML entities, and no pile of accents on one letter
    that would paint over the lines around it."""
    text = " ".join(html.unescape(title).split())
    kept: list[str] = []
    marks = 0
    for c in unicodedata.normalize("NFC", text):
        kind = unicodedata.category(c)[0]
        if kind == "C":
            continue
        marks = marks + 1 if kind == "M" else 0
        if marks <= MOST_MARKS:
            kept.append(c)
    text = "".join(kept).strip()
    if len(text) <= MAX_TITLE:
        return text
    return text[: MAX_TITLE - 1].rsplit(" ", 1)[0].rstrip(" ,;:-") + "\u2026"


def without_site(title: str, site: str) -> str:
    """The title without the site's own name at its end ("... - AOL"): it is shown beside."""
    text, mark, tail = title.rpartition(" - " if title.rfind(" - ") > title.rfind(" | ") else " | ")
    label = site.partition(".")[0]
    said = "".join(words(tail))
    return text.rstrip() if mark and said.startswith(label) and len(words(tail)) <= 5 else title


def on_its_site(url: str, site: str) -> bool:
    """An ordinary https address of this site (or of a name under it) and no other."""
    if len(url) > MAX_URL or not url.isascii() or not url.isprintable() or set(url) & set(' "<>\\'):
        return False
    try:
        parts = urlsplit(url)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        return False
    return (
        parts.scheme == "https"
        and port is None
        and "@" not in parts.netloc
        and _HOST.fullmatch(host) is not None
        and (host == site or host.endswith(f".{site}"))
    )


def _earlier_season(title: str, minute: datetime) -> bool:
    """It names a season before the last one that is still talked about: this one, and
    until April the one that just ended."""
    oldest = minute.year - (1 if minute.month <= 4 else 0)
    return any(int(year) < oldest for year in _YEAR.findall(title))


def headline(article: Article, lang: str, players: Players) -> Headline | None:
    """The row for one article, or ``None`` when a rule leaves it out."""
    site = article.domain.casefold().removeprefix("www.")
    if lang.casefold() != "en" or site not in SITES or not on_its_site(article.url, site):
        return None
    title = plain(without_site(article.title, site))
    found = players.in_title(title)
    if not found or _PROFILE.search(title) or _COLLEGE.search(title):
        return None
    published = datetime.fromisoformat(article.published)
    if _OFF_FIELD.search(players.without(title, found)) or _earlier_season(title, published):
        return None
    return Headline(published.isoformat(), site, title, article.url, found)


# ---------------------------------------------------------------- what is held


class Headlines:
    """The headlines of the last :data:`KEEP`, in memory and in one small file."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._rows: list[Headline] = []
        self._read_to: datetime | None = None
        self._last_file: datetime | None = None
        self._load()
        self._titles = {title_key(row.title) for row in self._rows}

    def rows(self) -> list[Headline]:
        """Newest first."""
        with self._lock:
            return list(self._rows)

    def read_to(self) -> datetime | None:
        """The newest minute looked at."""
        with self._lock:
            return self._read_to

    def last_file(self) -> datetime | None:
        """The newest minute that had a file: until then we know what was written."""
        with self._lock:
            return self._last_file

    def add(self, minute: datetime, found: Iterable[Headline] | None) -> int:
        """What the file of ``minute`` held (``None``: no file); how many were new."""
        with self._lock:
            self._read_to = minute
            if found is None:
                return 0
            self._last_file = minute
            self._prune(minute)
            new = []
            for row in found:
                key = title_key(row.title)
                if key not in self._titles:
                    self._titles.add(key)
                    new.append(row)
            if new:
                self._rows = sorted([*self._rows, *new], key=lambda r: r.time, reverse=True)
            self._prune(minute)
            return len(new)

    def _prune(self, now: datetime) -> None:
        cutoff = (now - KEEP).isoformat()
        kept = [row for row in self._rows if row.time >= cutoff][:MAX_ROWS]
        if len(kept) != len(self._rows):
            self._rows = kept
            self._titles = {title_key(row.title) for row in kept}

    def _load(self) -> None:
        if self._path is None or not self._path.is_file():
            return
        try:
            if self._path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError("file too large")
            raw = json.loads(self._path.read_text("utf-8"))
            rows = [
                Headline(
                    datetime.fromisoformat(r["time"]).astimezone(UTC).isoformat(),
                    str(r["site"]),
                    str(r["title"])[:MAX_TITLE],
                    str(r["url"]),
                    tuple(str(p) for p in r["players"]),
                )
                for r in raw["rows"]
            ]
            read_to, last_file = _time(raw["readTo"]), _time(raw["lastFile"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            # Nothing is lost: the last day is read again.
            log.warning("the headlines file could not be read; starting over")
            return
        # A site taken off the list takes its headlines with it.
        self._rows = [r for r in rows if r.site in SITES and on_its_site(r.url, r.site)][:MAX_ROWS]
        self._read_to, self._last_file = read_to, last_file

    def save(self) -> None:
        if self._path is None:
            return
        with self._lock:
            body = {
                "readTo": self._read_to and self._read_to.isoformat(),
                "lastFile": self._last_file and self._last_file.isoformat(),
                "rows": [vars(row) for row in self._rows],
            }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(body, separators=(",", ":")), "utf-8")
            os.replace(temp, self._path)
        except OSError:
            log.warning("the headlines could not be saved")


def _time(value: object) -> datetime | None:
    return None if value is None else datetime.fromisoformat(str(value)).astimezone(UTC)


# ---------------------------------------------------------------- reading on


class _StoppedError(Exception):
    """The server is closing."""


class _TooBigError(Exception):
    """A file no real minute has: left out at once, not tried again."""


class HeadlineKeeper:
    """Reads on, for as long as :meth:`run` runs. ``listed`` gives Sleeper's player list as
    held now (empty: not here yet, so nothing is read); ``on`` is the feature switch."""

    def __init__(
        self,
        held: Headlines,
        listed: Callable[[], Mapping[str, SleeperPlayer]],
        on: Callable[[], bool] = lambda: True,
        *,
        client: httpx.Client | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        pause_s: float = PAUSE_S,
    ) -> None:
        self.held = held
        self._listed = listed
        self._on = on
        self._client = client
        self._now = now
        self._pause_s = pause_s
        self._closing = threading.Event()
        self._list: Mapping[str, SleeperPlayer] = {}
        self._players: Players | None = None
        self._stuck: tuple[datetime | None, int] = (None, 0)

    async def run(self) -> None:
        await asyncio.sleep(FIRST_DELAY_S)
        try:
            while True:
                try:
                    await self.tick()
                except Exception:  # an outage or a bug must not end the loop
                    log.warning("could not look for headlines", exc_info=True)
                await asyncio.sleep(EVERY_S)
        finally:
            self._closing.set()  # a file being read on the worker thread stops too

    async def tick(self) -> int:
        """Read every minute that is due; how many new headlines were found."""
        listed = self._listed() if self._on() else {}
        if not listed:
            return 0
        if self._players is None or listed is not self._list:
            self._players = await asyncio.to_thread(Players, listed)
            self._list = listed
        client = self._client or httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
        try:
            return await self._read_on(client, self._players)
        finally:
            if self._client is None:
                client.close()
            await asyncio.to_thread(self.held.save)

    async def _read_on(self, client: httpx.Client, players: Players) -> int:
        now = self._now().replace(second=0, microsecond=0)
        minute = now - BACK
        if (read_to := self.held.read_to()) is not None and read_to <= now:
            minute = max(minute, read_to + _MINUTE)
        new = done = 0
        while minute <= now - BEHIND:
            try:
                found = await asyncio.to_thread(self._minute, client, minute, players)
            except Exception as error:  # silent, slow or odd: this minute again next round
                if not self._give_up(minute):
                    log.info("no headlines file for %s yet (%s)", minute, type(error).__name__)
                    return new
                found = None
            new += self.held.add(minute, found)
            done += 1
            minute += _MINUTE
            if done % SAVE_EVERY == 0:
                await asyncio.to_thread(self.held.save)
            await asyncio.sleep(self._pause_s)
        return new

    def _give_up(self, minute: datetime) -> bool:
        """Whether this minute has failed in :data:`TRIES` rounds."""
        before, times = self._stuck
        self._stuck = (minute, times + 1 if before == minute else 1)
        return self._stuck[1] >= TRIES

    def _minute(
        self, client: httpx.Client, minute: datetime, players: Players
    ) -> list[Headline] | None:
        """The headlines of one minute, ``None`` when it has no file (or a broken one)."""
        ends = time.monotonic() + FILE_DEADLINE_S
        size = 0

        def going() -> None:
            if self._closing.is_set():
                raise _StoppedError
            if time.monotonic() > ends:
                raise GdeltError("the file took too long")

        def arrived(more: int) -> None:
            nonlocal size
            size += more
            if size > MOST_PACKED:
                raise _TooBigError
            going()

        stamp = f"{minute:%Y%m%d%H%M%S}"
        try:
            got = download(client, file_url(stamp), arrived)
        except _TooBigError:
            log.warning("a headlines file was left out: %s is over %d bytes", stamp, MOST_PACKED)
            return None
        if got is None:
            return None
        ends = time.monotonic() + READ_DEADLINE_S
        try:
            read = read_file(
                got[0],
                stamp,
                got[1],
                players.names,
                going=going,
                most_unpacked=MOST_UNPACKED,
                most_found=MOST_FOUND,
            )
        except GdeltError as error:
            log.warning("a headlines file was left out: %s", error)
            return None
        rows = (
            headline(a, lang, players) for a, lang in zip(read.articles, read.langs, strict=True)
        )
        return [row for row in rows if row is not None]
