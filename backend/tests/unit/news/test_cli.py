from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx

from ontheclock.cli import main
from ontheclock.news import cli as news_cli
from ontheclock.news.evidence import EvidenceStore
from ontheclock.news.fetch import Fetcher
from ontheclock.news.gdelt import Reader
from ontheclock.nflverse.cache import Cache
from ontheclock.nflverse.tables import BASE_URL

NOW = datetime(2027, 3, 1, 9, 0, tzinfo=UTC)
TRADES = "trade_id,season,trade_date,gave,received\n1,2027,2027-03-01,KC,DEN\n"
PICKS = "season,round,pick,team,gsis_id,position\n2026,1,1,TEN,x,QB\n"
ROSTER = "season,team,position,gsis_id\n2026,KC,QB,x\n"


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(news_cli, "_now", lambda: NOW)


@pytest.fixture(autouse=True)
def no_timestamp_authorities(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never reach a real timestamp authority from a test."""
    monkeypatch.setattr(news_cli, "AUTHORITIES", {})


@pytest.fixture(autouse=True)
def no_news_feed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never reach the real news feed from a test."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(news_cli, "Reader", lambda: Reader(client=client))


def fake_fetcher(files: dict[str, str]) -> Fetcher:
    def handler(request: httpx.Request) -> httpx.Response:
        body = files.get(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, text=body) if body is not None else httpx.Response(404)

    return Fetcher(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda s: None,
        min_interval=0,
    )


def test_collect_logs_checkpoints_and_verifies(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    clock: None,
) -> None:
    files = {"trades.csv": TRADES, "draft_picks.csv": PICKS, "roster_2026.csv": ROSTER}
    monkeypatch.setattr(news_cli, "Fetcher", lambda: fake_fetcher(files))
    out = str(tmp_path / "news")
    code = main(["news", "collect", "--out", out, "--seasons", "2026", "--sources",
                 "nflverse.trades", "nflverse.draft_picks", "nflverse.rosters"])  # fmt: skip
    text = capsys.readouterr().out
    assert code == 0
    assert "nflverse.trades: saved" in text
    assert "nflverse.rosters.2026: saved" in text
    assert "checkpoint 2027-03-01: through seq 3" in text
    assert "store size: " in text
    store = EvidenceStore(Path(out))
    assert len(store.records()) == 3
    assert len(store.digests()) == 1
    head = store.records()[-1].hash
    # the line to keep outside the folder is printed whole, ready to paste
    assert f"keep outside this folder: 3:{head}" in text
    assert main(["news", "verify", "--out", out]) == 0
    assert capsys.readouterr().out.strip().endswith("ok")
    assert main(["news", "verify", "--out", out, "--expect", f"3:{head}", "--recent", "1"]) == 0
    assert "bodies checked for the last 1 of 3 lines only" in capsys.readouterr().out
    assert main(["news", "verify", "--out", out, "--expect", f"3:{'0' * 64}"]) == 1
    assert "does not hold the checkpoint" in capsys.readouterr().out


def test_a_failed_source_makes_the_run_exit_1_but_the_rest_is_kept(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    clock: None,
) -> None:
    monkeypatch.setattr(news_cli, "Fetcher", lambda: fake_fetcher({"trades.csv": "<html>"}))
    out = str(tmp_path / "news")
    code = main(["news", "collect", "--out", out, "--sources", "nflverse.trades"])
    assert code == 1
    assert "failed" in capsys.readouterr().out
    assert EvidenceStore(Path(out)).records() == []


def test_default_seasons_are_this_year_and_last(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    clock: None,
) -> None:
    monkeypatch.setattr(news_cli, "Fetcher", lambda: fake_fetcher({}))
    main(["news", "collect", "--out", str(tmp_path), "--sources", "nflverse.injuries"])
    text = capsys.readouterr().out
    assert "nflverse.injuries.2026: not published" in text
    assert "nflverse.injuries.2027: not published" in text
    assert "injuries.2025" not in text


def test_verify_reports_damage_and_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = EvidenceStore(tmp_path)
    record = store.append("nflverse.trades", "https://x", b"a", NOW)
    (tmp_path / record.file).unlink()
    assert main(["news", "verify", "--out", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "cannot be read" in out
    assert "1 problem(s)" in out


@pytest.mark.parametrize("bad", ["3", "3:abc", "x:" + "0" * 64, "0:" + "0" * 64, "3:" + "G" * 64])
def test_a_checkpoint_to_expect_must_look_like_what_collect_prints(bad: str) -> None:
    with pytest.raises(SystemExit):
        main(["news", "verify", "--expect", bad])


def test_a_naive_clock_is_refused_at_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(news_cli, "_now", lambda: datetime(2027, 3, 1))  # noqa: DTZ001
    monkeypatch.setattr(news_cli, "Fetcher", lambda: fake_fetcher({}))
    assert main(["news", "collect", "--out", str(tmp_path), "--sources", "nflverse.trades"]) == 1
    assert "time zone" in capsys.readouterr().err


def test_list_names_every_source_and_its_terms(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["news", "list"]) == 0
    out = capsys.readouterr().out
    assert "nflverse.trades" in out
    assert "terms checked 2026-12-22" in out
    assert "CC BY 4.0" in out


def test_coverage_counts_teams_in_a_past_window(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with respx.mock(assert_all_called=False) as router:
        router.get(f"{BASE_URL}/trades/trades.csv").respond(200, text=TRADES)
        router.get(f"{BASE_URL}/draft_picks/draft_picks.csv").respond(200, text=PICKS)
        router.get(f"{BASE_URL}/rosters/roster_2026.csv").respond(200, text=ROSTER)
        cache = Cache(tmp_path, sleep=lambda _s: None)
        cache.fetch("trades")
        cache.fetch("draft_picks")
        cache.fetch("rosters", 2026)
    args = ["news", "coverage", "--data", str(tmp_path), "--season", "2026"]
    assert main([*args, "--from", "2027-02-01", "--to", "2027-03-31"]) == 0
    out = capsys.readouterr().out
    assert "nflverse.trades: 2/32 teams, 1 items" in out
    assert "nflverse.draft_picks: 1/32 teams, 1 items" in out
    assert "nflverse.rosters: 1/32 teams, 1 items" in out
    assert "nflverse.injuries: in-season only" in out
    assert "nflverse.depth_charts: not in the cache" in out  # named, not fatal
    assert main([*args, "--from", "2027-04-01", "--to", "2027-03-31"]) == 1
    assert "--to is before --from" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main([*args, "--from", "March", "--to", "2027-03-31"])


@pytest.mark.parametrize("bad", ["0", "-3", "x"])
def test_recent_must_be_one_or_more(bad: str) -> None:
    with pytest.raises(SystemExit):
        main(["news", "verify", "--recent", bad])


def stamping_fixture(monkeypatch: pytest.MonkeyPatch, seen: list[str], when: datetime) -> None:
    from ontheclock.news.anchor import request_stamp
    from tests.unit.news.test_anchor_store import AUTH, tsa_handler

    monkeypatch.setattr(news_cli, "AUTHORITIES", AUTH[:1])
    http = httpx.Client(transport=httpx.MockTransport(tsa_handler(seen, when=when)))
    monkeypatch.setattr(
        "ontheclock.news.collect.request_stamp",
        lambda url, imprint, client=None, **more: request_stamp(url, imprint, http, **more),
    )


def test_collect_stamps_the_head_unless_told_not_to(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    now = datetime.now(UTC)  # verify holds a stamp to the real clock
    monkeypatch.setattr(news_cli, "_now", lambda: now)
    seen: list[str] = []
    stamping_fixture(monkeypatch, seen, now + timedelta(seconds=5))
    monkeypatch.setattr(news_cli, "Fetcher", lambda: fake_fetcher({"trades.csv": TRADES}))
    out = str(tmp_path / "n")
    year = str(now.year)
    base = ["news", "collect", "--out", out, "--sources", "nflverse.trades", "--seasons", year]
    assert main([*base, "--no-anchor"]) == 0
    assert seen == []
    assert "anchor " not in capsys.readouterr().out
    assert main(base) == 0
    assert seen == ["a.example"]
    assert "anchor a: stamped seq 1 at " in capsys.readouterr().out
    assert main(["news", "verify", "--out", out]) == 0
    shown = capsys.readouterr().out
    assert "no timestamp anchor is signature-checked" in shown  # this test authority has no root
    assert "1 anchor(s) NOT signature-checked or not good" in shown


# ------------------------------------------------------------------ check-events

EVENTS_URL = "https://github.com/nflverse/nflverse-data/releases/download/trades/trades.csv"
EVENTS_BODY = b"trade_id,season\n1,2027\nWR Jordan Example traded from KC to DEN\n"
EVENTS_AT = datetime(2027, 6, 1, 12, 0, tzinfo=UTC)


def events_file(tmp_path: Path, *items: dict[str, object]) -> tuple[str, str]:
    store = EvidenceStore(tmp_path / "log")
    store.append("nflverse.trades", EVENTS_URL, EVENTS_BODY, EVENTS_AT)
    path = tmp_path / "events.json"
    path.write_text(json.dumps(list(items)))
    return str(path), str(tmp_path / "log")


def good_event(quote: str = "WR Jordan Example traded") -> dict[str, object]:
    return {
        "class": "injury",
        "player_id": "4881",
        "player_name": "Jordan Example",
        "detail": "out_long",
        "confidence": "high",
        "evidence": [{"seq": 1, "url": EVENTS_URL, "quote": quote}],
    }


def test_check_events_passes_good_events_and_reports_each_kind_of_problem(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, log = events_file(tmp_path, good_event())
    assert main(["news", "check-events", path, "--out", log]) == 0
    assert "1 event(s) read, 0 rejected, 0 with evidence problems" in capsys.readouterr().out
    path, log = events_file(
        tmp_path / "b", good_event(), {"class": "nope"}, good_event("not in it at all")
    )
    assert main(["news", "check-events", path, "--out", log]) == 1
    out = capsys.readouterr().out
    assert "event 1: rejected: class or confidence is not one of the closed lists" in out
    assert "seq 1: the quote is not in the stored body" in out
    assert "2 event(s) read, 1 rejected, 1 with evidence problems" in out
    path, log = events_file(tmp_path / "c", good_event(), {"class": "nope"})
    assert main(["news", "check-events", path, "--out", log]) == 1  # a rejection alone fails
    assert "1 event(s) read, 1 rejected, 0 with evidence problems" in capsys.readouterr().out


def test_check_events_holds_evidence_to_the_cutoff(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, log = events_file(tmp_path, good_event())
    at = ["news", "check-events", path, "--out", log, "--cutoff"]
    assert main([*at, "2027-06-01T12:00:00+00:00"]) == 0  # fetched exactly then
    capsys.readouterr()
    assert main([*at, "2027-06-01T11:59:59+00:00"]) == 1
    assert "evidence fetched after the cutoff (2027-06-01 12:00 UTC)" in capsys.readouterr().out
    assert main([*at, "2027-06-01T04:59:59-07:00"]) == 1  # another zone: 11:59:59 UTC
    with pytest.raises(SystemExit):
        main([*at, "2027-06-01T12:00:00"])  # no zone
    with pytest.raises(SystemExit):
        main([*at, "June"])


def test_check_events_fails_cleanly_on_a_bad_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    path, log = events_file(tmp_path)
    Path(path).write_text("not json")
    assert main(["news", "check-events", path, "--out", log]) == 1
    assert "failed: the output is not JSON" in capsys.readouterr().err
    assert main(["news", "check-events", str(tmp_path / "missing.json"), "--out", log]) == 1
    assert "failed:" in capsys.readouterr().err
    Path(path).write_bytes(b"\xff\xfe")
    assert main(["news", "check-events", path, "--out", log]) == 1
    monkeypatch.setattr(news_cli, "MAX_EVENTS_FILE", 2)
    Path(path).write_text("[]")
    assert main(["news", "check-events", path, "--out", log]) == 0  # exactly the limit
    Path(path).write_text("[ ]")
    assert main(["news", "check-events", path, "--out", log]) == 1
    assert "too large" in capsys.readouterr().err


def test_day_is_only_for_the_news_feed_and_must_be_over(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], clock: None
) -> None:
    out = str(tmp_path / "news")
    args = ["news", "collect", "--out", out, "--day", "2027-02-27"]
    assert main([*args, "--source", "nflverse.trades"]) == 1
    assert "--day is only for gdelt.gal" in capsys.readouterr().err
    # no roster in the log yet: said plainly, exit 1
    assert main([*args, "--source", "gdelt.gal"]) == 1
    assert "gdelt.gal: failed (no season roster" in capsys.readouterr().out
    assert main(["news", "collect", "--out", out, "--day", "2027-03-01"]) == 1
    assert "not over yet" in capsys.readouterr().out
