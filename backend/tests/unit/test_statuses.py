"""Draft-day injury status: kept with each pick, windowed by the crawl, tabled by season."""

from __future__ import annotations

import csv
import gzip
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from ontheclock import cli
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.corpus import to_corpus_draft
from ontheclock.adapters.sleeper.crawler import CrawlFilter, SleeperCrawler
from ontheclock.adapters.sleeper.schemas import SleeperDraft, SleeperPick
from ontheclock.domain.enums import LeagueKind, Position
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick, read_drafts, write_drafts
from ontheclock.prediction.statuses import season_statuses
from tests.conftest import FakeSleeperAPI
from tests.sleeper_graph import add_draft, draft_json, list_drafts, picks_json, user_id
from tests.unit.test_corpus import HASH, make_draft

USERS = [user_id(n) for n in range(1, 5)]


def ms(month: int, day: int, year: int = 2026) -> int:
    return int(datetime(year, month, day, 12, tzinfo=UTC).timestamp() * 1000)


def convert(metadata: list[dict[str, Any]], **draft: Any) -> CorpusDraft:
    raw = draft_json("D", USERS) | {"start_time": ms(8, 25), "last_picked": ms(8, 26)} | draft
    picks = picks_json("D", USERS)
    for pick, extra in zip(picks, metadata, strict=False):
        pick["metadata"] |= extra
    return to_corpus_draft(
        SleeperDraft.model_validate(raw),
        [SleeperPick.model_validate(p) for p in picks],
        league=None,
        hasher=HASH,
    )


class TestPickStatus:
    def test_kept_with_the_pick(self) -> None:
        stamp = ms(8, 20)
        corpus = convert(
            [
                {"status": "Active", "injury_status": "PUP", "news_updated": str(stamp)},
                {"status": "Active", "injury_status": "", "news_updated": ""},
            ]
        )
        hurt, healthy, silent = corpus.picks[:3]
        assert (hurt.status, hurt.injury_status, hurt.news_updated) == ("Active", "PUP", stamp)
        assert (healthy.status, healthy.injury_status, healthy.news_updated) == (
            "Active",
            None,
            None,
        )
        assert (silent.status, silent.injury_status, silent.status_late) == (None, None, False)

    def test_a_stamp_after_the_draft_drops_the_status(self) -> None:
        corpus = convert(
            [
                {"status": "Inactive", "injury_status": "IR", "news_updated": ms(8, 27)},
                {"injury_status": "Out", "news_updated": ms(8, 26)},  # as the last pick
            ]
        )
        late, on_time = corpus.picks[:2]
        assert (late.status, late.injury_status, late.news_updated) == (None, None, None)
        assert late.status_late
        assert on_time.injury_status == "Out"
        assert not on_time.status_late

    def test_without_a_last_pick_the_start_bounds_the_stamp(self) -> None:
        metadata = [{"injury_status": "Out", "news_updated": ms(8, 26)}]
        assert convert(metadata, last_picked=None).picks[0].status_late
        assert convert(metadata, last_picked=None, start_time=None).picks[0].status_late

    def test_odd_values_never_lose_the_draft(self) -> None:
        pick = convert([{"status": 7.5, "injury_status": [], "news_updated": "soon"}]).picks[0]
        assert (pick.status, pick.injury_status, pick.news_updated) == (None, None, None)

    def test_old_corpus_lines_still_load(self, tmp_path: Path) -> None:
        old = make_draft("old").model_dump(mode="json") | {"version": 3}
        for pick in old["picks"]:
            for name in ("status", "injury_status", "news_updated", "status_late"):
                del pick[name]
        with gzip.open(tmp_path / "old.jsonl.gz", "wt", encoding="utf-8") as fh:
            fh.write(json.dumps(old) + "\n")
        (draft,) = read_drafts(tmp_path, skip_invalid=False)
        assert draft.picks[0].injury_status is None
        assert not draft.picks[0].status_late


async def _no_sleep(_: float) -> None:
    return None


@pytest.fixture
async def client(fake_sleeper: FakeSleeperAPI) -> AsyncIterator[SleeperClient]:
    async with SleeperClient(sleep=_no_sleep, backoff_seconds=0, max_attempts=1) as c:
        yield c


async def test_window_keeps_only_drafts_between_its_days(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    starts = {
        "first": ms(8, 20),
        "last": ms(9, 9),
        "early": ms(8, 19),
        "late": ms(9, 10),
        "other-year": ms(8, 25, 2025),
        "unknown": None,
    }
    listed = []
    for name, start in starts.items():
        draft = add_draft(fake_sleeper, name, USERS, league_id=f"L-{name}")
        draft["start_time"] = start
        listed.append(draft)
    list_drafts(fake_sleeper, USERS[0], "2026", listed)
    # The list carries one start time: that draft is dropped without a call.
    fake_sleeper.responses[f"/user/{USERS[0]}/drafts/nfl/2026"][2]["start_time"] = ms(8, 19)
    out: list[CorpusDraft] = []
    crawl_filter = CrawlFilter(seasons=("2026",), window=((8, 20), (9, 9)))
    stats = await SleeperCrawler(client, HASH, crawl_filter=crawl_filter).run(
        [USERS[0]], out.append
    )
    assert {d.draft_hash for d in out} == {HASH("first"), HASH("last")}
    assert stats.skipped["outside the date window"] == 4
    assert "/draft/early" not in fake_sleeper.calls
    assert "/draft/late" in fake_sleeper.calls


def test_window_must_run_forwards() -> None:
    with pytest.raises(ValueError, match="window"):
        CrawlFilter(seasons=("2026",), window=((9, 9), (8, 20)))


def pick(n: int, player: str, position: Position | None = Position.RB, **kw: Any) -> CorpusPick:
    return CorpusPick(
        pick_no=n, round=1, team=1, player_id=player, name=player, position=position, **kw
    )


def test_statuses_by_season() -> None:
    hurt: dict[str, Any] = {"status": "Active", "injury_status": "PUP", "news_updated": ms(8, 1)}
    drafts = [
        make_draft("a", start_week="2026-W35", picks=(pick(1, "p1", **hurt), pick(2, "p2"))),
        make_draft(
            "b",
            start_week="2026-W35",
            picks=(
                pick(1, "p1", **hurt | {"news_updated": ms(8, 3)}),
                pick(2, "DEF1", Position.DEF),
            ),
        ),
        make_draft(
            "c", season="2025", start_week="2025-W35", picks=(pick(1, "p2", status_late=True),)
        ),
        make_draft("m", league_kind=LeagueKind.MOCK, picks=(pick(1, "p3", status="Active"),)),
    ]
    seasons = season_statuses(drafts)
    now = seasons["2026"]
    assert now.drafts == 2
    assert dict(now.seen) == {("2026-W35", "p1", "Active", "PUP"): 2}
    assert now.news == {("2026-W35", "p1", "Active", "PUP"): ms(8, 3)}
    assert now.top_players() == ["p1", "p2"]  # no team defense
    assert now.coverage() == 0.5
    assert (seasons["2025"].late, seasons["2025"].coverage()) == (1, 0.0)


def test_news_after_the_starting_week_is_left_out() -> None:
    # 2026-W35 runs from 24 to 30 August.
    sunday = int(datetime(2026, 8, 30, 23, 59, 59, tzinfo=UTC).timestamp() * 1000)
    picks = (
        pick(1, "p1", injury_status="Out", news_updated=sunday),
        pick(2, "p2", injury_status="Out", news_updated=sunday + 1000),
    )
    statuses = season_statuses([make_draft("a", start_week="2026-W35", picks=picks)])["2026"]
    assert [key[1] for key in statuses.seen] == ["p1"]
    assert (statuses.after_week, statuses.coverage()) == (1, 0.5)


def test_a_status_or_a_tag_alone_is_enough_and_a_week_is_needed() -> None:
    picks = (pick(1, "p1", status="Active"), pick(2, "p2", injury_status="PUP"))
    drafts = [
        make_draft("a", start_week="2026-W35", picks=picks),
        make_draft("b", picks=(pick(1, "p3", status="Active"),)),  # no start week
    ]
    statuses = season_statuses(drafts)["2026"]
    assert sorted(key[1:] for key in statuses.seen) == [("p1", "Active", ""), ("p2", "", "PUP")]
    assert statuses.dated == {"p1", "p2"}


def test_top_players_counts_drafts_that_left_a_player_out() -> None:
    often = (pick(30, "often"),)
    drafts = [make_draft(f"d{n}", picks=often) for n in range(99)]
    drafts.append(make_draft("last", picks=(pick(5, "once"), pick(30, "often"))))
    statuses = season_statuses(drafts)["2026"]
    assert statuses.top_players() == ["often", "once"]
    assert statuses.top_players(1) == ["often"]


def test_a_window_may_be_a_single_day() -> None:
    assert CrawlFilter(seasons=("2026",), window=((8, 20), (8, 20))).window


def test_the_command_writes_a_table_per_season(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    corpus = tmp_path / "corpus"
    hurt = pick(1, "p1", status="Inactive", injury_status="IR", news_updated=ms(8, 1))
    write_drafts(corpus, [make_draft("a", start_week="2026-W35", picks=(hurt,))])
    out = tmp_path / "tables"
    assert cli.main(["sleeper", "statuses", "--corpus", str(corpus), "--out", str(out)]) == 0
    assert "100.0% of the top 150" in capsys.readouterr().out
    with (out / "statuses-2026.csv").open(newline="", encoding="utf-8") as fh:
        (row,) = csv.DictReader(fh)
    assert row == {
        "week": "2026-W35",
        "player_id": "p1",
        "name": "p1",
        "position": "RB",
        "status": "Inactive",
        "injury_status": "IR",
        "news_date": "2026-08-01",
        "drafts": "1",
    }
    with pytest.raises(SystemExit, match="no drafts"):
        cli.main(["sleeper", "statuses", "--corpus", str(tmp_path / "none"), "--out", str(out)])


def test_the_crawl_command_takes_a_window(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ONTHECLOCK_CORPUS_SALT", raising=False)
    draft = add_draft(fake_sleeper, "D1", USERS)  # starts 6 August 2026
    list_drafts(fake_sleeper, USERS[0], "2026", [draft])
    fake_sleeper.responses["/user/seeduser"] = {"user_id": USERS[0], "username": "seeduser"}
    args = [
        "sleeper", "crawl", "--seed", "seeduser", "--season", "2026",
        "--salt-file", str(tmp_path / "salt"), "--per-minute", "900", "--max-hours", "0.01",
        "--min-teams", "4",
    ]  # fmt: skip
    assert cli.main([*args, "--out", str(tmp_path / "a"), "--from-day", "08-20"]) == 0
    assert "outside the date window 1" in capsys.readouterr().out
    assert cli.main([*args, "--out", str(tmp_path / "b"), "--to-day", "08-20"]) == 0
    assert "1 drafts written" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="--to-day"):
        cli.main([*args, "--out", str(tmp_path / "c"), "--from-day", "09-01", "--to-day", "08-01"])
    with pytest.raises(SystemExit):
        cli.main([*args, "--out", str(tmp_path / "d"), "--from-day", "13-01"])
