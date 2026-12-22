from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from ontheclock.news.collect import check_body, collect
from ontheclock.news.evidence import EvidenceStore
from ontheclock.news.fetch import Fetcher, FetchError
from ontheclock.news.sources import SOURCES, pick

NOW = datetime(2027, 3, 1, 9, 0, tzinfo=UTC)
TRADES = SOURCES["nflverse.trades"]
PICKS = SOURCES["nflverse.draft_picks"]
INJURIES = SOURCES["nflverse.injuries"]

TRADES_CSV = b"trade_id,season,trade_date,gave,received\n1,2027,2027-03-01,KC,DEN\n"
PICKS_CSV = b"season,round,pick,team,gsis_id,position\n2026,1,1,TEN,x,QB\n"


def fetcher(handler: Callable[[httpx.Request], httpx.Response]) -> Fetcher:
    return Fetcher(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda s: None,
        min_interval=0,
    )


def serve(files: dict[str, bytes]) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        body = files.get(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, content=body) if body is not None else httpx.Response(404)

    return handler


def test_a_run_logs_each_source_and_a_second_run_waits(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path)
    files = {"trades.csv": TRADES_CSV, "draft_picks.csv": PICKS_CSV}
    results = collect(store, fetcher(serve(files)), [TRADES, PICKS], [2026], NOW)
    assert [(r.key, r.status) for r in results] == [
        ("nflverse.trades", "saved"),
        ("nflverse.draft_picks", "saved"),
    ]
    assert [r.source for r in store.records()] == ["nflverse.trades", "nflverse.draft_picks"]
    again = collect(
        store, fetcher(serve(files)), [TRADES, PICKS], [2026], NOW + timedelta(hours=19)
    )
    assert [r.status for r in again] == ["too soon", "too soon"]
    assert len(store.records()) == 2
    later = collect(
        store, fetcher(serve(files)), [TRADES, PICKS], [2026], NOW + timedelta(hours=20)
    )
    assert [r.status for r in later] == ["unchanged", "unchanged"]
    assert store.verify() == []


def test_a_per_season_source_is_read_once_per_season_it_exists_in(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path)
    csv = b"season,week,team,gsis_id,report_status\n2026,1,KC,x,Out\n"
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, content=csv)

    results = collect(store, fetcher(handler), [INJURIES], [2008, 2009, 2026], NOW)
    # injuries start in 2009; each season is its own evidence source
    assert [r.key for r in results] == ["nflverse.injuries.2009", "nflverse.injuries.2026"]
    assert seen == ["injuries_2009.csv", "injuries_2026.csv"]


def test_a_file_not_published_yet_is_not_an_error(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path)
    results = collect(store, fetcher(serve({})), [INJURIES], [2027], NOW)
    assert [(r.status, r.detail) for r in results] == [("not published", "")]
    assert store.records() == []


def test_an_error_page_is_never_evidence(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path)
    for body in (b"", b"<html>rate limited</html>", b"\xff\xfe"):
        results = collect(store, fetcher(serve({"trades.csv": body})), [TRADES], [2026], NOW)
        assert results[0].status == "failed"
    assert store.records() == []  # and a failure does not start the daily gap


def test_one_failing_source_does_not_stop_the_next(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path)
    handler = serve({"draft_picks.csv": PICKS_CSV})

    def mixed(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("trades.csv"):
            return httpx.Response(500)
        return handler(request)

    results = collect(store, fetcher(mixed), [TRADES, PICKS], [2026], NOW)
    assert [r.status for r in results] == ["failed", "saved"]
    assert "500" in results[0].detail


def test_the_clock_must_carry_a_zone(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="time zone"):
        collect(
            EvidenceStore(tmp_path),
            fetcher(serve({})),
            [TRADES],
            [2026],
            datetime(2027, 1, 1),  # noqa: DTZ001
        )


def test_the_body_check() -> None:
    assert "trade_id" in check_body(TRADES, TRADES_CSV)
    for bad, why in ((b"", "empty"), (b"\xff", "UTF-8"), (b"a,b\n1,2\n", "lacks")):
        with pytest.raises(FetchError, match=why):
            check_body(TRADES, bad)
    # any one of a table's column sets will do
    depth = SOURCES["nflverse.depth_charts"]
    assert check_body(depth, b"dt,team,gsis_id\n2026-01-01,KC,x\n")
    assert check_body(depth, b"season,club_code,week,gsis_id\n")


def test_pick_refuses_unknown_and_unchecked_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    assert [s.id for s in pick(None)] == sorted(SOURCES)
    assert [s.id for s in pick(["nflverse.trades"])] == ["nflverse.trades"]
    with pytest.raises(ValueError, match="unknown source"):
        pick(["nope"])
    unchecked = replace(TRADES, terms_checked=None)
    monkeypatch.setitem(SOURCES, "nflverse.trades", unchecked)
    with pytest.raises(ValueError, match="no terms check"):
        pick(["nflverse.trades"])


def test_every_source_has_checked_terms_and_its_own_hosts_only() -> None:
    for source in SOURCES.values():
        assert source.runnable
        assert "CC BY 4.0" in source.terms
        assert source.hosts == frozenset({"github.com", "release-assets.githubusercontent.com"})
        assert all(url.startswith("https://github.com/") for url in source.urls(2026))
    assert TRADES.evidence_id(None) == "nflverse.trades"
    assert INJURIES.evidence_id(2026) == "nflverse.injuries.2026"
