"""The GDELT reader, on made-up files served by a mock transport (no network)."""

from __future__ import annotations

import gzip
import json
import threading
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from ontheclock.news import collect as collect_module
from ontheclock.news import gdelt
from ontheclock.news.collect import NewsDays, collect, news_days
from ontheclock.news.events import EvidenceIndex, check_evidence, parse_event, usable
from ontheclock.news.evidence import EvidenceError, EvidenceStore
from ontheclock.news.fetch import Fetcher
from ontheclock.news.gdelt import (
    Article,
    GdeltError,
    Names,
    Reader,
    build_body,
    day_url,
    dedupe,
    parse_day,
    read_file,
    roster_names,
    staleness,
)
from ontheclock.news.sources import GDELT

DAY = date(2026, 8, 20)
NOW = datetime(2026, 8, 21, 12, 0, tzinfo=UTC)
STAMP = "20260820120000"
STORED = "Thu, 20 Aug 2026 00:03:08 GMT"
ROSTER = (
    b"season,position,full_name,gsis_id\n"
    b"2026,QB,Alan Pass,00-1\n"
    b"2026,WR,Bo Catch Jr.,00-2\n"
    b"2026,DE,Carl Rush,00-3\n"
)
NAMES = roster_names(ROSTER)


def article(n: int, title: str, desc: str | None = "", url: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "date": "2026-08-20T00:00:00Z",
        "url": url or f"https://news.example/{n}",
        "domain": "news.example",
        "title": title,
        "lang": "en",
    }
    if desc is not None:
        out["desc"] = desc
    return out


def packed(*articles: Any) -> bytes:
    lines = [a if isinstance(a, str) else json.dumps(a) for a in articles]
    return gzip.compress(("\n".join(lines) + "\n").encode(), mtime=0)


FILLER = packed(article(0, "Nothing about football here"))


class Server:
    """Minutes 0..99 hold a filler file, the rest are 404, unless ``files`` says so. A
    value may be bytes (served), an int (that status) or an exception (raised)."""

    def __init__(self, files: dict[int, Any] | None = None, filled: int = 100) -> None:
        self.files = {m: FILLER for m in range(filled)} | (files or {})
        self.calls: dict[int, int] = {}
        self.lock = threading.Lock()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "storage.googleapis.com"
        assert request.headers["accept-encoding"] == "gzip"
        stamp = request.url.path.rsplit("/", 1)[-1].split(".")[0]
        minute = int(stamp[8:10]) * 60 + int(stamp[10:12])
        with self.lock:
            self.calls[minute] = self.calls.get(minute, 0) + 1
        got = self.files.get(minute, 404)
        if isinstance(got, list):
            got = got[min(self.calls[minute], len(got)) - 1]
        if isinstance(got, Exception):
            raise got
        if isinstance(got, int):
            return httpx.Response(got, headers={"location": "https://evil.example/x"})
        return httpx.Response(200, stream=httpx.ByteStream(got), headers={"last-modified": STORED})


def reader(handler: Callable[[httpx.Request], httpx.Response], **kwargs: Any) -> Reader:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Reader(client=client, sleep=lambda s: None, **kwargs)


# ---------------------------------------------------------------- names


def test_names_match_whole_words_without_suffixes_or_punctuation() -> None:
    names = Names(
        [
            ("Ja'Marr Chase", "1"),
            ("A.J. Brown", "2"),
            ("Amon-Ra St. Brown", "3"),
            ("Kenneth Walker III", "4"),
            ("Alan Pass", "5"),
            ("Madonna", "6"),
        ]
    )
    assert len(names) == 5  # one word is not a full name
    assert names.find("JA\u2019MARR CHASE limps off") == ["1"]
    assert names.find("AJ Brown's knee", "Amon-Ra St. Brown is fine") == ["2", "3"]
    assert names.find("Kenneth Walker scores; Kenneth Walker Jr. too") == ["4"]
    assert names.find("Alan Passmore", "Alan", "Pass") == []  # part word, split over two


def test_only_skill_positions_of_the_roster_are_looked_for() -> None:
    assert NAMES.find("Alan Pass and Bo Catch and Carl Rush") == ["00-1", "00-2"]


# ---------------------------------------------------------------- one file


def test_a_file_keeps_matches_and_counts_lines_it_cannot_read() -> None:
    data = packed(
        article(1, "Alan Pass hurt", None),
        "not json",
        "[1, 2]",
        {"title": "no url Alan Pass"},
        "",
        article(2, "Camp notes", "Bo Catch is back"),
        article(3, "Weather"),
        article(4, "Alan Pass \ud800 odd"),
    )
    got = read_file(data, STAMP, "t", NAMES)
    assert (got.lines, got.bad_lines) == (7, 3)
    assert [(a.title, a.desc, a.players) for a in got.articles] == [
        ("Alan Pass hurt", "", ("00-1",)),
        ("Camp notes", "Bo Catch is back", ("00-2",)),
        ("Alan Pass ? odd", "", ("00-1",)),
    ]
    build_body(got.articles)  # a lone surrogate would not encode


@pytest.mark.parametrize("data", [FILLER[:-10], b"<html>no</html>", FILLER[:12] + b"\xff" * 30])
def test_a_cut_off_or_broken_gzip_is_refused(data: bytes) -> None:
    with pytest.raises(GdeltError, match="not a whole gzip file"):
        read_file(data, STAMP, "t", NAMES)


def test_a_bomb_or_an_endless_line_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gdelt, "MAX_UNPACKED_BYTES", 1000)
    with pytest.raises(GdeltError, match="unpacks past 1000"):
        read_file(gzip.compress(b"{}\n" * 1000), STAMP, "t", NAMES)
    monkeypatch.setattr(gdelt, "MAX_LINE_BYTES", 100)
    with pytest.raises(GdeltError, match="a line is over 100"):
        read_file(gzip.compress(b"x" * 101), STAMP, "t", NAMES)


def test_syndicated_repeats_keep_the_earliest() -> None:
    def made(file: str, title: str, desc: str) -> Article:
        return Article(file, "t", f"https://{file}.example", "d", title, desc, ("00-1",), "p", True)

    lead = "x" * 60
    kept = dedupe(
        [
            made("3", "Pass hurt | Gazette", lead + " other tail"),
            made("1", "Pass  HURT - Herald", lead + " tail"),
            made("2", "Pass hurt - knee - Times", lead),  # only the last separator is cut
            made("4", "Pass hurt - Post", "a different summary"),
        ]
    )
    assert [a.file for a in kept] == ["1", "2", "4"]


# ---------------------------------------------------------------- old stories

MINUTE = datetime(2026, 8, 20, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("published", "path", "reason"),
    [
        (MINUTE, "/a", None),
        (MINUTE + timedelta(milliseconds=1), "/a", "later than its file"),
        (MINUTE - timedelta(hours=72), "/a", None),
        (MINUTE - timedelta(hours=72, seconds=1), "/a", "over 72 hours old"),
        (MINUTE, "/2026/08/story", None),
        (MINUTE, "/news/2025/story", "an earlier year in the URL"),
        (MINUTE, "/2025-preview/story", None),  # not a year on its own
        (MINUTE, "/story/1999", None),  # a number at the end is an id
        (MINUTE, "/story?y=/2023/", None),
    ],
)
def test_each_rule_for_an_old_story(published: datetime, path: str, reason: str | None) -> None:
    assert staleness(published, f"https://news.example{path}", MINUTE) == reason


def test_old_stories_are_dropped_and_counted_and_the_rest_are_dated() -> None:
    def made(n: int, date: str | None, url: str | None = None) -> dict[str, Any]:
        out = article(n, f"Alan Pass {n}", url=url)
        out["date"] = date
        return out

    data = packed(
        made(1, "2026-08-20T12:00:00.000Z"),
        made(2, "2026-08-20T11:59:59.000Z"),
        made(3, "2026-08-20T12:00:01.000Z"),
        made(4, "2026-08-01T00:00:00.000Z"),
        made(5, "2026-08-20T11:00:00.000Z", "https://x.example/2023/a"),
        made(6, None),
        made(7, "soon"),
        made(8, "2026-08-20T11:00:00"),  # no time zone
        made(9, "2026-08-20T11:00:00Z", "https://[bad"),
    )
    got = read_file(data, STAMP, "t", NAMES)
    assert [(a.title, a.published, a.dated) for a in got.articles] == [
        ("Alan Pass 1", "2026-08-20T12:00:00+00:00", False),
        ("Alan Pass 2", "2026-08-20T11:59:59+00:00", True),
    ]
    assert got.stale == ["later than its file", "over 72 hours old", "an earlier year in the URL"]
    assert got.bad_lines == 4


def test_a_day_counts_its_old_stories_and_an_old_copy_does_not_hide_a_new_one() -> None:
    old = article(1, "Alan Pass hurt", url="https://x.example/2023/a")
    server = Server({10: packed(old), 200: packed(article(2, "Alan Pass hurt"))})
    day = reader(server).read_day(DAY, NAMES)
    assert [a.url for a in day.articles] == ["https://news.example/2"]
    assert day.stale == {
        "later than its file": 0,
        "over 72 hours old": 0,
        "an earlier year in the URL": 1,
    }


# ---------------------------------------------------------------- one day


def test_a_day_reads_every_minute_and_404_is_normal() -> None:
    server = Server(
        {
            700: packed(article(2, "Bo Catch signs")),
            1439: packed(article(1, "Alan Pass hurt | A"), article(9, "Alan Pass hurt | B")),
        }
    )
    day = reader(server).read_day(DAY, NAMES)
    assert len(server.calls) == 1440
    assert set(server.calls.values()) == {1}
    assert day.files == 102
    assert [(a.file, a.title) for a in day.articles] == [
        ("20260820114000", "Bo Catch signs"),
        ("20260820235900", "Alan Pass hurt | A"),
    ]
    assert day.articles[0].stored_at == "2026-08-20T00:03:08+00:00"
    assert day.bytes == 100 * len(FILLER) + len(server.files[700]) + len(server.files[1439])


def test_two_reads_of_a_day_give_the_same_bytes() -> None:
    files = {m: packed(article(m, f"Alan Pass news {m}")) for m in range(200, 260)}

    def slow(request: httpx.Request) -> httpx.Response:
        time.sleep(0.0001 * (hash(request.url.path) % 3))  # scramble who finishes first
        return Server(files)(request)

    first = build_body(reader(slow).read_day(DAY, NAMES).articles)
    assert first == build_body(reader(Server(files)).read_day(DAY, NAMES).articles)
    items = parse_day(first)
    assert [i.item for i in items] == list(range(1, 61))
    assert [i.file for i in items] == sorted(i.file for i in items)


def test_a_minute_that_fails_twice_then_works_is_read() -> None:
    server = Server({5: [500, httpx.ReadTimeout("slow"), packed(article(1, "Alan Pass"))]})
    day = reader(server).read_day(DAY, NAMES)
    assert server.calls[5] == 3
    assert len(day.articles) == 1


@pytest.mark.parametrize(
    ("got", "reason"),
    [
        (500, "answered 500"),
        (302, "answered 302"),  # never followed
        (FILLER[:-10], "not a whole gzip"),
        (httpx.ConnectError("down"), "ConnectError"),
    ],
)
def test_one_failed_minute_loses_the_day(got: object, reason: str) -> None:
    server = Server({5: got})

    def slow(request: httpx.Request) -> httpx.Response:
        # Answered at once, the other workers can get through the whole day before the
        # failing minute's thread has run its three tries (seen on a busy CI runner).
        if not request.url.path.rsplit("/", 1)[-1].startswith(f"{DAY:%Y%m%d}000500"):
            time.sleep(0.01)
        return server(request)

    with pytest.raises(GdeltError, match=f"000500: failed 3 times.*{reason}"):
        reader(slow).read_day(DAY, NAMES)
    assert server.calls[5] == 3
    assert len(server.calls) < 1440  # the rest were not fetched once the day was lost


def test_a_file_with_no_stored_time_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=httpx.ByteStream(FILLER))

    with pytest.raises(GdeltError, match="no usable Last-Modified"):
        reader(handler).read_day(DAY, NAMES)


def test_too_few_files_is_not_a_day() -> None:
    with pytest.raises(GdeltError, match="only 99 files"):
        reader(Server(filled=99)).read_day(DAY, NAMES)


def test_mostly_unreadable_lines_is_not_a_day() -> None:
    server = Server({m: packed("junk", article(1, "x")) for m in range(30)})
    with pytest.raises(GdeltError, match="30 of 130 lines"):
        reader(server).read_day(DAY, NAMES)


@pytest.mark.parametrize(
    ("constant", "reason"), [("MAX_FILE_BYTES", "over 10"), ("MAX_DAY_BYTES", "day is over")]
)
def test_byte_caps(monkeypatch: pytest.MonkeyPatch, constant: str, reason: str) -> None:
    monkeypatch.setattr(gdelt, constant, 10)
    with pytest.raises(GdeltError, match=reason):
        reader(Server()).read_day(DAY, NAMES)


def test_a_day_has_a_deadline() -> None:
    ticks = iter(range(10_000))
    with pytest.raises(GdeltError, match="took too long"):
        reader(Server(), clock=lambda: next(ticks), deadline=50).read_day(DAY, NAMES)


@pytest.mark.parametrize("body", [b"[]\n", b"{}\n", b'{"item": 1}\n', b"\xff"])
def test_a_body_that_is_not_a_day_is_refused(body: bytes) -> None:
    with pytest.raises(GdeltError, match="not a day body"):
        parse_day(body)


def test_a_body_round_trips_a_line_separator_in_text() -> None:
    made = Article("f", "t", "u", "d", "Alan\u2028Pass", "", ("00-1",), "p", False)
    (item,) = parse_day(build_body([made]))
    assert (item.item, item.title, item.players) == (1, "Alan\u2028Pass", ("00-1",))


# ---------------------------------------------------------------- into the log


def fetcher() -> Fetcher:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    return Fetcher(client=httpx.Client(transport=httpx.MockTransport(handler)), min_interval=0)


def rostered(root: Path, *seasons: tuple[int, bytes]) -> EvidenceStore:
    store = EvidenceStore(root)
    for season, body in seasons or ((2026, ROSTER),):
        store.append(
            f"nflverse.rosters.{season}",
            f"https://example/{season}",
            body,
            NOW - timedelta(days=2),
        )
    return store


def run(store: EvidenceStore, news: NewsDays, now: datetime = NOW) -> list[Any]:
    return collect(store, fetcher(), [], [], lambda: now, news=news).results


NEWS = {10: packed(article(1, "Alan Pass hurt", "Out for the season with a torn knee."))}


def test_a_named_day_is_logged_once_and_checkpointed(tmp_path: Path) -> None:
    store = rostered(tmp_path)
    news = NewsDays(reader(Server(NEWS)), DAY)
    (result,) = run(store, news)
    assert (result.key, result.status) == ("gdelt.gal 2026-08-20", "saved")
    assert "1 items naming 1 players, from 100 files" in result.detail
    assert "kB stored, seq 2" in result.detail
    assert "old stories dropped: 0 later than its file, 0 over 72 hours old" in result.detail
    record = store.records()[-1]
    assert (record.source, record.url) == ("gdelt.gal", day_url(DAY))
    assert record.url.endswith("/gdeltv3/gal/20260820")
    assert [i.title for i in parse_day(store.load(record))] == ["Alan Pass hurt"]
    assert store.digests()[-1].through_seq == 2
    (again,) = run(store, news)
    assert again.status == "unchanged"
    assert store.verify().problems == []


def test_names_come_from_the_two_newest_rosters(tmp_path: Path) -> None:
    def roster(name: str, gsis: str) -> bytes:
        return f"position,full_name,gsis_id\nRB,{name},{gsis}\n".encode()

    store = rostered(
        tmp_path,
        (2024, roster("Old Timer", "a")),
        (2025, roster("Free Agent", "b")),
        (2026, roster("New Man", "c")),
    )
    server = Server({1: packed(article(1, "Old Timer, Free Agent and New Man"))})
    run(store, NewsDays(reader(server), DAY))
    assert parse_day(store.load(store.records()[-1]))[0].players == ("b", "c")


@pytest.mark.parametrize(
    ("files", "roster", "reason"),
    [
        ({5: 500}, ROSTER, "failed 3 times"),
        ({}, ROSTER, "no article names a player"),
        (NEWS, b"position,full_name,gsis_id\n", "no season roster"),
    ],
)
def test_a_day_that_cannot_be_read_is_not_logged(
    tmp_path: Path, files: dict[int, Any], roster: bytes, reason: str
) -> None:
    store = rostered(tmp_path, (2026, roster))
    (result,) = run(store, NewsDays(reader(Server(files)), DAY))
    assert result.status == "failed"
    assert reason in result.detail
    assert len(store.records()) == 1


def test_a_day_is_read_only_once_it_is_over(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path)
    end = datetime(2026, 8, 21, 6, 0, tzinfo=UTC)
    assert news_days(store, end, None)[0] == DAY
    assert news_days(store, end - timedelta(seconds=1), None)[0] == DAY - timedelta(days=1)
    with pytest.raises(EvidenceError, match="not over yet"):
        news_days(store, end - timedelta(seconds=1), DAY)


def test_missing_days_are_read_newest_first_within_limits(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path)
    days = news_days(store, NOW, None)
    assert days == [DAY - timedelta(days=n) for n in range(7)]
    store.append(GDELT.id, day_url(DAY), b"x", NOW)
    assert news_days(store, NOW, None)[0] == DAY - timedelta(days=1)
    for n in range(1, 30):
        store.append(GDELT.id, day_url(DAY - timedelta(days=n)), b"%d" % n, NOW)
    assert news_days(store, NOW, None) == []  # nothing older than 30 days


def test_a_run_reads_several_days_and_stops_starting_them_after_a_while(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = rostered(tmp_path)
    clock = [0.0]
    days_read: list[date] = []
    real = collect_module._news_day

    def timed(*args: Any) -> Any:
        days_read.append(args[2])
        clock[0] += 250
        return real(*args)

    monkeypatch.setattr(collect_module, "_news_day", timed)
    monkeypatch.setattr(gdelt, "staleness", lambda *a: None)  # one article serves every day
    server = Server(NEWS)
    client = reader(server)
    client.clock = lambda: clock[0]
    client._deadline = 10_000
    results = run(store, NewsDays(client))
    assert days_read == [DAY, DAY - timedelta(days=1), DAY - timedelta(days=2)]
    assert [r.status for r in results] == ["saved"] * 3


# ---------------------------------------------------------------- evidence points at an item


TWO = build_body(
    [
        Article(
            "1", "t", "u", "d", "Alan Pass hurts knee", "He is out for weeks.", ("00-1",), "p", True
        ),
        Article(
            "2",
            "t",
            "v",
            "d",
            "Bo Catch\u2019s big camp",
            "Chiefs name a starter",
            ("00-2",),
            "p",
            True,
        ),
    ]
)


def logged(root: Path) -> EvidenceStore:
    store = EvidenceStore(root)
    store.append(GDELT.id, day_url(DAY), TWO, NOW)
    store.append("nflverse.trades", "https://example/t", b"Alan Pass hurts knee\n", NOW)
    return store


def event(player: str | None, quote: str, item: int | None = 1, seq: int = 1, **more: Any) -> Any:
    cited: dict[str, Any] = {
        "seq": seq,
        "url": day_url(DAY) if seq == 1 else "https://example/t",
        "quote": quote,
    }
    if item is not None:
        cited["item"] = item
    raw: dict[str, Any] = {"class": "camp_report", "detail": "positive", "confidence": "high"}
    if player is not None:
        raw |= {"player_id": "1", "player_name": player}
    return parse_event(raw | more | {"evidence": [cited]})


@pytest.mark.parametrize(
    ("made", "problem"),
    [
        (event("Alan Pass", "Pass hurts knee"), None),
        (event("Alan Pass", "out for weeks"), None),  # quote in the summary, name in the title
        (event("Bo Catch", "Catch's big camp", 2), None),  # either shape of apostrophe
        # the quote is in item 1 about player A, the event names player B from item 2
        (event("Bo Catch", "Pass hurts knee"), "item 1 never names 'Bo Catch'"),
        (event("Alan Pass", "Pass hurts knee", 2), "quote is not in item 2"),
        (event("Alan Pass", "knee He is out"), "quote is not in item 1"),  # across the two
        (event("Alan Pass", "Pass hurts knee", 3), "no item 3"),
        (event("Alan Pass", "Pass hurts knee", None), "needs the item"),
        (event("Alan Pass", "Pass hurts knee", 1, 2), "only evidence on a news feed line"),
        (event("Alan Pass", "Pass hurts knee", None, 2), None),
    ],
)
def test_evidence_on_a_news_line_is_checked_inside_its_item(
    tmp_path: Path, made: Any, problem: str | None
) -> None:
    found = check_evidence(made, EvidenceIndex(logged(tmp_path)))
    if problem is None:
        assert found == []
    else:
        assert len(found) == 1
        assert problem in found[0]


def test_a_team_event_on_a_news_line_is_matched_on_the_nickname(tmp_path: Path) -> None:
    index = EvidenceIndex(logged(tmp_path))
    team: dict[str, Any] = {"class": "qb_change", "detail": "competition", "team": "KC"}
    assert check_evidence(event(None, "name a starter", 2, **team), index) == []
    other = team | {"team": "NO"}
    assert check_evidence(event(None, "name a starter", 2, **other), index) == [
        "seq 1: item 2 never mentions 'saints'"
    ]


def test_item_is_part_of_the_event_and_usable_reads_it(tmp_path: Path) -> None:
    good = event("Alan Pass", "Pass hurts knee")
    assert good.to_dict()["evidence"][0]["item"] == 1
    assert parse_event(good.to_dict()) == good
    assert good.id != event("Alan Pass", "Pass hurts knee", 2).id
    assert usable([good], logged(tmp_path), NOW) == [good]


@pytest.mark.parametrize("item", [0, "1", True, 1.0, None])
def test_a_bad_item_is_refused(item: object) -> None:
    cited = {"seq": 1, "url": "https://x", "quote": "long enough", "item": item}
    raw = {
        "class": "retirement",
        "player_id": "1",
        "player_name": "Alan Pass",
        "confidence": "low",
        "evidence": [cited],
    }
    with pytest.raises(ValueError, match="item must be"):
        parse_event(raw)


# ---------------------------------------------------------------- review findings (PR 462)


@pytest.mark.parametrize("date", ["0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-12:00"])
def test_a_date_out_of_range_is_a_bad_line_not_a_crash(date: str) -> None:
    got = read_file(packed(article(1, "Alan Pass") | {"date": date}), STAMP, "t", NAMES)
    assert (got.articles, got.bad_lines) == ([], 1)


def test_a_stored_time_out_of_range_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        headers = {"last-modified": "Fri, 31 Dec 9999 23:59:00 -1200"}
        return httpx.Response(200, stream=httpx.ByteStream(FILLER), headers=headers)

    with pytest.raises(GdeltError, match="no usable Last-Modified"):
        reader(handler).read_day(DAY, NAMES)


def test_an_empty_answer_is_not_a_file() -> None:
    with pytest.raises(GdeltError, match="an empty answer"):
        reader(Server({5: b""})).read_day(DAY, NAMES)


@pytest.mark.parametrize(
    ("minute", "url_year", "stale"),
    [
        (datetime(2027, 1, 1, 0, 30, tzinfo=UTC), 2026, False),
        (datetime(2027, 1, 1, 0, 30, tzinfo=UTC), 2025, True),
        (datetime(2027, 1, 3, 23, 59, tzinfo=UTC), 2026, False),
        (datetime(2027, 1, 4, 0, 0, tzinfo=UTC), 2026, True),
    ],
)
def test_the_url_year_rule_across_new_year(minute: datetime, url_year: int, stale: bool) -> None:
    url = f"https://news.example/{url_year}/12/31/story"
    assert (staleness(minute, url, minute) is not None) is stale


def test_an_interrupt_stops_the_day(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupted(*args: Any, **kwargs: Any) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(gdelt, "wait", interrupted)

    def slow(request: httpx.Request) -> httpx.Response:
        time.sleep(0.005)
        return server(request)

    server = Server()
    with pytest.raises(KeyboardInterrupt):
        reader(slow).read_day(DAY, NAMES)
    assert len(server.calls) < 200


def test_a_same_surname_is_not_the_same_player(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path)
    body = build_body(
        [Article("1", "t", "u", "d", "A.J. Brown tears ACL", "", ("00-9",), "p", True)]
    )
    store.append(GDELT.id, day_url(DAY), body, NOW)
    index = EvidenceIndex(store)
    other = event("Chase Brown", "Brown tears ACL")
    assert check_evidence(other, index) == ["seq 1: item 1 never names 'Chase Brown'"]
    assert check_evidence(event("AJ Brown Jr.", "Brown tears ACL"), index) == []


def test_a_damaged_roster_fails_the_news_not_the_run(tmp_path: Path) -> None:
    damaged = b'position,full_name,gsis_id\nQB,"' + b"x" * 200_000
    store = rostered(tmp_path, (2026, damaged))
    (result,) = run(store, NewsDays(reader(Server(NEWS)), DAY))
    assert result.status == "failed"
    assert "damaged" in result.detail


def test_a_day_body_has_a_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = rostered(tmp_path)
    news = NewsDays(reader(Server(NEWS)), DAY)
    run(store, news)
    size = store.records()[-1].size
    monkeypatch.setattr(collect_module, "MAX_DAY_BODY", size)
    assert run(store, news)[0].status == "unchanged"
    monkeypatch.setattr(collect_module, "MAX_DAY_BODY", size - 1)
    (result,) = run(store, news)
    assert result.status == "failed"
    assert f"over {size - 1}" in result.detail


@pytest.mark.parametrize(
    ("constant", "exact"),
    [("MAX_FILE_BYTES", len(FILLER)), ("MAX_DAY_BYTES", 100 * len(FILLER))],
)
def test_the_download_caps_are_inclusive(
    monkeypatch: pytest.MonkeyPatch, constant: str, exact: int
) -> None:
    monkeypatch.setattr(gdelt, constant, exact)
    assert reader(Server()).read_day(DAY, NAMES).files == 100
    monkeypatch.setattr(gdelt, constant, exact - 1)
    with pytest.raises(GdeltError):
        reader(Server()).read_day(DAY, NAMES)


@pytest.mark.parametrize("constant", ["MAX_UNPACKED_BYTES", "MAX_LINE_BYTES"])
def test_the_unpacked_caps_are_inclusive(monkeypatch: pytest.MonkeyPatch, constant: str) -> None:
    data = gzip.compress(b"x" * 99 + b"\n")
    monkeypatch.setattr(gdelt, constant, 100)
    assert read_file(data, STAMP, "t", NAMES).bad_lines == 1
    monkeypatch.setattr(gdelt, constant, 99)
    with pytest.raises(GdeltError):
        read_file(data, STAMP, "t", NAMES)


def test_one_line_in_ten_unreadable_is_still_a_day() -> None:
    good = article(1, "x")
    server = Server({m: packed("junk", *[good] * 9) for m in range(100)})
    assert reader(server).read_day(DAY, NAMES).bad_lines == 100


def test_it_waits_longer_before_each_retry() -> None:
    waits: list[float] = []
    client = httpx.Client(transport=httpx.MockTransport(Server({5: 500})))
    with pytest.raises(GdeltError):
        Reader(client=client, sleep=waits.append).read_day(DAY, NAMES)
    assert waits == [2.0, 4.0]


@pytest.mark.parametrize(("shared", "kept"), [(60, 1), (59, 2)])
def test_a_repeat_shares_the_first_60_characters(shared: int, kept: int) -> None:
    def made(file: str, desc: str) -> Article:
        return Article(file, "t", "u", "d", "Same title", desc, ("00-1",), "p", True)

    lead = "x" * shared
    assert len(dedupe([made("1", lead + "a" * 9), made("2", lead + "b" * 9)])) == kept
