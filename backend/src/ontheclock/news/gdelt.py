"""The GDELT Article List: free headlines and one-sentence summaries of the world's news.

GDELT writes one gzipped JSON-lines file a minute (``date``, ``url``, ``domain``,
``title``, ``desc``, ``lang``) to a public bucket. A day is all its minutes; an article is
kept when its title or summary holds the full name of an NFL QB, RB, WR or TE and it is not
an old story listed again (:func:`staleness`). Syndicated
repeats are dropped and the raw files are never stored: what goes into the evidence log is
the day's *body* (:func:`build_body`), JSON lines sorted by (file, url), so the same files
and roster always give the same bytes. :func:`parse_day` reads one back.

Guards, because this runs unattended and reads other people's text: one host, no
redirects, at most ``WORKERS`` requests at a time, caps on each file (compressed and
unpacked), on a line, and on a day (bytes and minutes of wall clock). A minute with no
file (404) is normal; a minute that still fails after ``ATTEMPTS`` tries, or a day with
fewer than ``MIN_FILES`` files, loses the whole day, which is then not saved.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import re
import threading
import time
import zlib
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

HOST = "storage.googleapis.com"
BASE = f"https://{HOST}/data.gdeltproject.org/gdeltv3/gal/"
MINUTES = 1440
WORKERS = 8
ATTEMPTS = 3
MIN_FILES = 100
MAX_FILE_BYTES = 20_000_000
MAX_UNPACKED_BYTES = 200_000_000
MAX_LINE_BYTES = 1_000_000
MAX_DAY_BYTES = 500_000_000
DAY_DEADLINE_S = 900.0
MAX_BAD_SHARE = 0.1
MAX_URL = 2_000
MAX_DOMAIN = 253
MAX_TITLE = 500
MAX_DESC = 2_000
MAX_DATE = 40
MAX_LANG = 10
LOOK_UP_EVERY = 200
MAX_AGE = timedelta(hours=72)
STALE = ("later than its file", "over 72 hours old", "an earlier year in the URL")
"""Why :func:`staleness` drops an article."""
TIMEOUT = httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=60.0)
USER_AGENT = "ontheclock-evidence/1 (research, polite, each day read once)"

POSITIONS = frozenset({"QB", "RB", "WR", "TE"})
SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})

_POSSESSIVE = re.compile(r"['\u2019]s\b")
_JOINERS = re.compile(r"['\u2018\u2019`.]")
_WORD = re.compile(r"\w+")
_PATH_YEAR = re.compile(r"/((?:19|20)\d\d)(?=/)")


class GdeltError(Exception):
    """A day that could not be read in full; the message says why."""


class _AbandonedError(Exception):
    """Another minute already lost the day."""


def day_url(day: date) -> str:
    """The address prefix of a day's files: the URL of its line in the evidence log."""
    return f"{BASE}{day:%Y%m%d}"


# ---------------------------------------------------------------- names


def words(text: str) -> list[str]:
    """Lower-case words, with possessives gone and ``A.J.`` / ``Ja'Marr`` read as one."""
    text = _JOINERS.sub("", _POSSESSIVE.sub("", text.casefold()))
    return _WORD.findall(text)


class Names:
    """Player names (without suffixes) looked for as whole words, and their gsis ids."""

    def __init__(self, players: Sequence[tuple[str, str]]) -> None:
        self._ids: dict[tuple[str, ...], set[str]] = {}
        for name, gsis in players:
            parts = words(name)
            while parts and parts[-1] in SUFFIXES:
                parts.pop()
            if len(parts) >= 2 and gsis:
                self._ids.setdefault(tuple(parts), set()).add(gsis)
        self._lengths: dict[str, set[int]] = {}
        for key in self._ids:
            self._lengths.setdefault(key[0], set()).add(len(key))

    def __len__(self) -> int:
        return len(self._ids)

    def find(self, *texts: str) -> list[str]:
        """The sorted ids of every player named in one of ``texts`` (never across two)."""
        found: set[str] = set()
        for text in texts:
            parts = words(text)
            for start, first in enumerate(parts):
                for length in self._lengths.get(first, ()):
                    found |= self._ids.get(tuple(parts[start : start + length]), set())
        return sorted(found)


def names_player(full_name: str, *texts: str) -> bool:
    """Whether one of ``texts`` holds this full name as whole words (suffixes and
    punctuation ignored). The rule an item is kept by, for checking what is said of one."""
    return bool(Names([(full_name, "named")]).find(*texts))


def roster_names(*bodies: bytes) -> Names:
    """The QBs, RBs, WRs and TEs of these ``nflverse.rosters`` bodies."""
    players: list[tuple[str, str]] = []
    for body in bodies:
        rows = csv.DictReader(io.StringIO(body.decode("utf-8", errors="replace")))
        players += [
            (row.get("full_name") or "", row.get("gsis_id") or "")
            for row in rows
            if row.get("position") in POSITIONS
        ]
    return Names(players)


# ---------------------------------------------------------------- old stories


def staleness(published: datetime, url: str, minute: datetime) -> str | None:
    """Why an article in the file of ``minute`` is not current news (one of ``STALE``), or
    None. GDELT lists stories it crawls again as if they were new: ``stored_at`` shows an
    item is not too new, never that it is current."""
    if published > minute:
        return STALE[0]  # GDELT found no publication time and these are mostly reposts
    if minute - published > MAX_AGE:
        return STALE[1]
    # the year of the oldest time still current: in early January that is last year
    oldest = (minute - MAX_AGE).year
    if any(int(year) < oldest for year in _PATH_YEAR.findall(urlsplit(url).path)):
        return STALE[2]
    return None


def _when(text: str) -> datetime | None:
    try:
        when = datetime.fromisoformat(text)
        return when.astimezone(UTC) if when.tzinfo else None
    except (ValueError, OverflowError):  # a year 1 or 9999 pushed out of range by its zone
        return None


# ---------------------------------------------------------------- one day


@dataclass(frozen=True)
class Article:
    file: str
    stored_at: str
    url: str
    domain: str
    title: str
    desc: str
    players: tuple[str, ...]
    published: str
    """GDELT's ``date``."""
    dated: bool
    """False when GDELT's date is the file's own minute: the real time is unknown."""


@dataclass(frozen=True)
class Day:
    day: date
    files: int
    lines: int
    bad_lines: int
    bytes: int
    articles: list[Article]
    """The kept articles, repeats dropped, sorted by (file, url)."""
    stale: dict[str, int]
    """Matching articles dropped as old stories, by reason (every one of ``STALE``)."""


@dataclass(frozen=True)
class _Minute:
    size: int
    lines: int
    bad_lines: int
    articles: list[Article]
    stale: list[str]
    langs: list[str]
    """The language GDELT gives each of ``articles`` (``en``), in their order. Beside them,
    not in them: an article's fields are what :func:`build_body` writes."""


def _text(raw: Mapping[str, Any], name: str, limit: int) -> str:
    value = raw.get(name)
    if not isinstance(value, str):
        return ""
    # a lone surrogate (valid in JSON) cannot be written back out as UTF-8
    return value[:limit].encode("utf-8", errors="replace").decode("utf-8").strip()


def _unpacked(data: bytes, file: str, cap: int, going: Callable[[], None]) -> Iterator[bytes]:
    """The lines of a gzipped file that aren't empty, under the caps."""
    unpacked = read = 0
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as handle:
            while line := handle.readline(MAX_LINE_BYTES + 1):
                unpacked += len(line)
                if unpacked > cap:
                    raise GdeltError(f"{file}: unpacks past {cap} bytes")
                if len(line) > MAX_LINE_BYTES:
                    raise GdeltError(f"{file}: a line is over {MAX_LINE_BYTES} bytes")
                read += 1
                if read % LOOK_UP_EVERY == 0:
                    going()
                if line.strip():
                    yield line
    except (OSError, EOFError, zlib.error) as exc:
        raise GdeltError(f"{file}: not a whole gzip file ({exc})") from None


def read_file(
    data: bytes,
    file: str,
    stored_at: str,
    names: Names,
    *,
    going: Callable[[], None] = lambda: None,
    most_unpacked: int | None = None,
    most_found: int | None = None,
) -> _Minute:
    """The matching articles of one gzipped file; :class:`GdeltError` when it cannot be
    read whole (cut off, not gzip, or unpacking past the caps).

    For a reader that must not take long: ``going`` is called every :data:`LOOK_UP_EVERY`
    lines and may raise to stop, and the caps can be set lower."""
    if not data:
        raise GdeltError(f"{file}: an empty answer")
    lines = bad = 0
    found: list[Article] = []
    langs: list[str] = []
    stale: list[str] = []
    minute = datetime.strptime(file, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    cap = MAX_UNPACKED_BYTES if most_unpacked is None else most_unpacked
    for line in _unpacked(data, file, cap, going):
        lines += 1
        try:
            raw = json.loads(line)
        except (ValueError, RecursionError):
            raw = None
        if not isinstance(raw, dict):
            bad += 1
            continue
        url = _text(raw, "url", MAX_URL)
        title = _text(raw, "title", MAX_TITLE)
        if not url or not title:
            bad += 1
            continue
        desc = _text(raw, "desc", MAX_DESC)
        players = names.find(title, desc)
        if not players:
            continue
        published = _when(_text(raw, "date", MAX_DATE))
        try:
            reason = published and staleness(published, url, minute)
        except ValueError:  # not a URL
            published = None
        if published is None:
            bad += 1
        elif reason:
            stale.append(reason)
        elif len(found) == most_found:
            raise GdeltError(f"{file}: over {most_found} matching articles")
        else:
            langs.append(_text(raw, "lang", MAX_LANG))
            found.append(
                Article(
                    file,
                    stored_at,
                    url,
                    _text(raw, "domain", MAX_DOMAIN),
                    title,
                    desc,
                    tuple(players),
                    published.isoformat(),
                    published != minute,
                )
            )
    return _Minute(len(data), lines, bad, found, stale, langs)


def title_key(title: str) -> str:
    """A title as repeats are told by: without the part after its last ``|`` or ``-``
    separator (the site's name), and without case."""
    title = re.split(r" [|-] (?!.* [|-] )", title, maxsplit=1)[0]
    return " ".join(title.casefold().split())


def _dedupe_key(article: Article) -> tuple[str, str]:
    """The title's key and the first 60 characters of the summary: a syndicated copy
    differs in neither."""
    return title_key(article.title), " ".join(article.desc.casefold().split())[:60]


def dedupe(articles: Sequence[Article]) -> list[Article]:
    """Sorted by (file, url) and every repeat of an earlier article dropped."""
    seen: set[tuple[str, str]] = set()
    out: list[Article] = []
    for article in sorted(articles, key=lambda a: (a.file, a.url, a.title, a.desc)):
        key = _dedupe_key(article)
        if key not in seen:
            seen.add(key)
            out.append(article)
    return out


def file_url(stamp: str) -> str:
    """The address of the file of one minute, named ``YYYYMMDDHHMMSS``."""
    return f"{BASE}{stamp}.gal.json.gz"


def download(
    client: httpx.Client, url: str, arrived: Callable[[int], None]
) -> tuple[bytes, str] | None:
    """(the file as stored, when the server stored it), or None for a 404. ``arrived`` is
    told the size of each piece and may raise to stop."""
    headers = {"Accept-Encoding": "gzip"}  # as stored: never unpacked on the way
    with client.stream("GET", url, headers=headers, follow_redirects=False) as response:
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise GdeltError(f"answered {response.status_code}")
        try:
            stored = parsedate_to_datetime(response.headers["last-modified"])
            stored_at = stored.astimezone(UTC).isoformat()
        except (KeyError, ValueError, TypeError, OverflowError):
            raise GdeltError("no usable Last-Modified time") from None
        chunks: list[bytes] = []
        size = 0
        for chunk in response.iter_raw():
            size += len(chunk)
            if size > MAX_FILE_BYTES:
                raise GdeltError(f"over {MAX_FILE_BYTES} bytes")
            arrived(len(chunk))
            chunks.append(chunk)
    return b"".join(chunks), stored_at


class Reader:
    """Reads days. ``client``, ``clock`` and ``sleep`` are replaceable so tests need no
    network and no waiting."""

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        deadline: float = DAY_DEADLINE_S,
    ) -> None:
        self._client = client
        self.clock = clock
        self._sleep = sleep
        self._deadline = deadline

    def read_day(self, day: date, names: Names) -> Day:
        client = self._client or httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
        try:
            return _DayRun(client, self.clock, self._sleep, self._deadline, names).run(day)
        finally:
            if self._client is None:
                client.close()


class _DayRun:
    def __init__(
        self,
        client: httpx.Client,
        clock: Callable[[], float],
        sleep: Callable[[float], None],
        deadline: float,
        names: Names,
    ) -> None:
        self._client = client
        self._clock = clock
        self._sleep = sleep
        self._names = names
        self._ends = clock() + deadline
        self._lost = threading.Event()
        self._lock = threading.Lock()
        self._bytes = 0

    def run(self, day: date) -> Day:
        start = datetime(day.year, day.month, day.day, tzinfo=UTC)
        stamps = [f"{start + timedelta(minutes=m):%Y%m%d%H%M%S}" for m in range(MINUTES)]
        with ThreadPoolExecutor(WORKERS) as pool:
            futures = [pool.submit(self._minute, stamp) for stamp in stamps]
            try:
                wait(futures, return_when=FIRST_EXCEPTION)
            finally:  # also on Ctrl-C: whatever has not started yet need not
                self._lost.set()
        for future in futures:
            error = future.exception()
            if error is not None and not isinstance(error, _AbandonedError):
                raise error
        minutes = [found for f in futures if (found := f.result()) is not None]
        lines = sum(m.lines for m in minutes)
        bad = sum(m.bad_lines for m in minutes)
        if len(minutes) < MIN_FILES:
            raise GdeltError(f"only {len(minutes)} files (at least {MIN_FILES} expected)")
        if bad > lines * MAX_BAD_SHARE:
            raise GdeltError(f"{bad} of {lines} lines cannot be read: has the format changed?")
        articles = dedupe([a for m in minutes for a in m.articles])
        dropped = Counter(reason for m in minutes for reason in m.stale)
        stale = {reason: dropped[reason] for reason in STALE}
        return Day(day, len(minutes), lines, bad, self._bytes, articles, stale)

    def _minute(self, stamp: str) -> _Minute | None:
        """One minute's matches, None when it has no file."""
        url = file_url(stamp)
        problem = ""
        for attempt in range(ATTEMPTS):
            self._check_going()
            if attempt:
                self._sleep(2.0 * attempt)
            try:
                got = self._get(url)
                if got is None:
                    return None
                return read_file(got[0], stamp, got[1], self._names)
            except (GdeltError, httpx.HTTPError) as exc:
                problem = f"{type(exc).__name__}: {exc}"
        raise GdeltError(f"{stamp}: failed {ATTEMPTS} times ({problem})")

    def _check_going(self) -> None:
        if self._lost.is_set():
            raise _AbandonedError
        if self._clock() > self._ends:
            raise GdeltError("the day took too long")

    def _get(self, url: str) -> tuple[bytes, str] | None:
        def arrived(size: int) -> None:
            self._count(size)
            self._check_going()

        return download(self._client, url, arrived)

    def _count(self, size: int) -> None:
        with self._lock:
            self._bytes += size
            if self._bytes > MAX_DAY_BYTES:
                raise GdeltError(f"the day is over {MAX_DAY_BYTES} bytes")


# ---------------------------------------------------------------- the body in the log


@dataclass(frozen=True)
class Item:
    item: int
    file: str
    stored_at: str
    url: str
    domain: str
    title: str
    desc: str
    players: tuple[str, ...]
    published: str
    dated: bool


def build_body(articles: Sequence[Article]) -> bytes:
    """JSON lines, one article each, numbered from 1 in the order given."""
    lines = [
        json.dumps({"item": n, **asdict(a)}, sort_keys=True, ensure_ascii=False)
        for n, a in enumerate(articles, start=1)
    ]
    return "".join(line + "\n" for line in lines).encode("utf-8")


def parse_day(body: bytes) -> list[Item]:
    """The items of a stored day; :class:`GdeltError` if it is not one."""
    items: list[Item] = []
    try:
        for line in body.decode("utf-8").split("\n"):
            if line:
                raw = json.loads(line)
                raw["players"] = tuple(raw["players"])
                items.append(Item(**raw))
    except (ValueError, KeyError, TypeError) as exc:
        raise GdeltError(f"not a day body: {exc}") from None
    return items
