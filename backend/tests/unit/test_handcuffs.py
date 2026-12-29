"""The handcuffs list: both shapes of nflverse's depth chart, the last good list kept
through a bad download and a restart, the rows in the served page, and the study that
made the page's numbers."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.config import Settings
from ontheclock.handcuffs import keeper as keeper_module
from ontheclock.handcuffs import study
from ontheclock.handcuffs.depth import Backfield, Chart, read_chart
from ontheclock.handcuffs.keeper import (
    NOT_CLEAR,
    TEAMS,
    Keeper,
    NotPublishedError,
    listing_of,
    season_of,
)
from ontheclock.handcuffs.page import filled
from ontheclock.main import create_app

TODAY = date(2026, 12, 25)


def now_row(dt: str, team: str, pos: str, rank: int, name: str) -> dict[str, str]:
    return {
        "dt": dt,
        "team": team,
        "pos_abb": pos,
        "pos_rank": str(rank),
        "player_name": name,
        "gsis_id": name,
    }


def old_row(week: int, team: str, spot: str, depth: int, name: str) -> dict[str, str]:
    return {
        "week": str(week),
        "game_type": "REG",
        "club_code": team,
        "position": "RB",
        "depth_position": spot,
        "depth_team": str(depth),
        "full_name": name,
        "gsis_id": name,
    }


def test_the_newest_snapshot_counts_and_fullbacks_do_not() -> None:
    old, new = "2026-12-23T17:00:00Z", "2026-12-24T17:00:00Z"
    chart = read_chart(
        [
            now_row(old, "SF", "RB", 1, "Gone Back"),
            now_row(new, "SF", "RB", 2, "Second"),
            now_row(new, "SF", "FB", 1, "Full Back"),
            now_row(new, "SF", "RB", 1, "First"),
            now_row(new, "SF", "RB", 3, "Third"),
            now_row(old, "KC", "RB", 1, "Old News"),
        ]
    )
    assert chart == Chart("2026-12-24", {"SF": Backfield("First", "Second")})


def test_the_weekly_shape_is_read_too() -> None:
    chart = read_chart(
        [
            old_row(1, "SEA", "RB", 1, "Week One"),
            old_row(2, "SEA", "RB", 1, "Penny"),
            old_row(2, "SEA", "HB", 2, "Walker"),
            old_row(2, "SEA", "FB", 1, "Full Back"),
        ]
    )
    assert chart == Chart("", {"SEA": Backfield("Penny", "Walker")})


@pytest.mark.parametrize(
    ("ranks", "found"),
    [
        ([1], Backfield("P0", None)),
        ([1, 1, 2], Backfield(None, None)),
        ([1, 2, 2], Backfield("P0", None)),
    ],
)
def test_a_tie_is_not_clear(ranks: list[int], found: Backfield) -> None:
    rows = [now_row("2026-12-24T0", "SF", "RB", rank, f"P{i}") for i, rank in enumerate(ranks)]
    assert read_chart(rows).teams["SF"] == found


def chart_of(taken: str = "2026-12-24", teams: int = 32) -> Chart:
    return Chart(
        taken, {code: Backfield(f"{code} One", f"{code} Two") for code in [*TEAMS][:teams]}
    )


def keeper(folder: Path | None, *charts: Any) -> Keeper:
    queue = list(charts)

    def fetch(_season: int) -> Chart:
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer  # type: ignore[no-any-return]

    return Keeper(folder, fetch=fetch, today=lambda: TODAY)


def test_a_bad_download_keeps_the_last_good_list_and_a_restart_reads_it(tmp_path: Path) -> None:
    bad = [OSError("down"), chart_of(teams=0), chart_of(teams=12)]
    kept = keeper(tmp_path, chart_of(), *bad)
    assert kept.refresh()
    good = kept.listing
    assert good is not None
    assert len(good.teams) == 32
    for _ in bad:
        assert not kept.refresh()
        assert kept.listing == good
    assert keeper(tmp_path).listing == good


def test_the_owner_hears_of_a_chart_that_fails_and_of_one_that_comes_back() -> None:
    kept = keeper(None, OSError("down"), chart_of(), chart_of(teams=27), chart_of())
    assert kept.status.state == "not tried yet"
    for state in ("failed", "ok", "failed", "ok"):
        kept.refresh()
        assert kept.status.state == state


def test_an_older_file_than_the_list_held_is_a_finished_read(tmp_path: Path) -> None:
    kept = keeper(tmp_path, chart_of(), chart_of("2026-01-01"))
    assert kept.refresh()
    good = kept.listing
    # Not a failure: the next read waits the usual time, and the newer list stays.
    assert kept.refresh()
    assert kept.listing == good
    assert keeper(tmp_path).listing == good


def test_a_volume_that_cannot_be_written_still_serves_the_new_list(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the folder should be")
    kept = keeper(blocked, chart_of())
    with caplog.at_level("WARNING"):
        assert kept.refresh()
    assert kept.listing is not None
    assert len(kept.listing.teams) == 32
    assert "could not be kept" in caplog.text
    assert "was not refreshed" not in caplog.text


def test_a_damaged_kept_file_is_no_list(tmp_path: Path) -> None:
    (tmp_path / "handcuffs.json").write_text("{")
    assert keeper(tmp_path).listing is None


def test_last_seasons_file_serves_until_the_new_one_is_published() -> None:
    kept = keeper(None, NotPublishedError("2026"), chart_of())
    assert kept.refresh()
    assert (season_of(date(2027, 2, 1)), season_of(date(2027, 3, 1))) == (2026, 2027)


def test_the_list_says_its_date_and_when_it_is_old() -> None:
    listing = listing_of(chart_of(teams=31))
    assert listing.line(TODAY) == "Depth charts as of 24 December 2026."
    assert listing.line(date(2027, 1, 1)).endswith("Not refreshed since then.")
    missing = next(team for team in listing.teams if team.starter == NOT_CLEAR)
    assert missing.backup == NOT_CLEAR


BUILT = (
    '<html><head></head><body><main id="app"><p class="oth-date"></p>'
    '<ul class="oth-list"><li>not ready</li></ul></main>'
    '<script type="application/json" id="ot-drawn">'
    + json.dumps({"row": "<li>__NAME__ __STARTER__ __BACKUP__</li>"}).replace("<", "\\u003c")
    + "</script></body></html>"
)


def test_the_rows_go_into_the_page_and_no_name_can_break_out_of_it() -> None:
    team = {
        "team": "SF",
        "name": "San Francisco",
        "logo": "sf",
        "starter": "<img src=x>",
        "backup": "</script>",
    }
    html = filled(BUILT, {"line": "Depth charts as of today.", "teams": [team]})
    assert "not ready" not in html
    assert "<img" not in html
    assert html.count("</script>") == 1
    assert '<p class="oth-date">Depth charts as of today.</p>' in html
    assert "San Francisco &lt;img src=x&gt; &lt;/script&gt;" in html


def test_without_a_list_the_page_says_so() -> None:
    html = filled(BUILT, {"line": None, "teams": []})
    assert "not ready" in html
    assert 'id="ot-drawn">null</script>' in html


def test_the_route_and_the_page_answer_from_memory(tmp_path: Path) -> None:
    folder = tmp_path / "dashboard"
    (folder / "handcuffs").mkdir(parents=True)
    (folder / "index.html").write_text("<html></html>")
    (folder / "handcuffs" / "index.html").write_text(BUILT)
    app = create_app(Settings.model_validate({"environment": "test", "dashboard_dir": folder}))
    web = TestClient(app)
    empty = web.get("/api/v1/handcuffs")
    assert empty.json() == {"line": None, "teams": []}
    assert empty.headers["cache-control"] == "no-store"
    app.state.handcuffs.listing = listing_of(chart_of())
    answer = web.get("/api/v1/handcuffs")
    assert len(answer.json()["teams"]) == 32
    assert answer.headers["cache-control"] == "public, max-age=3600"
    for path in ("/app/handcuffs/", "/app/handcuffs/index.html"):
        assert "Arizona Cardinals ARI One ARI Two" in web.get(path).text


def test_the_study_counts_missed_weeks_and_what_the_backup_scored() -> None:
    def stat(player: str, week: int, points: float, carries: int = 5) -> dict[str, str]:
        return {
            "player_id": player,
            "week": str(week),
            "season_type": "REG",
            "team": "SEA",
            "carries": str(carries),
            "targets": "0",
            "fantasy_points_ppr": str(points),
        }

    stats = [
        stat("Penny", 1, 10.0),
        stat("Walker", 1, 2.0),
        stat("Walker", 2, 20.0),
        stat("Penny", 3, 0.0, carries=0),
        stat("Other", 3, 4.0),
    ]
    depth = [old_row(1, "SEA", "RB", 1, "Penny"), old_row(1, "SEA", "RB", 2, "Walker")]
    teams = study.team_seasons(2022, stats, depth)
    assert teams == [study.TeamSeason(2, [10.0], [20.0, None], [2.0])]
    numbers = study.measured(teams)
    assert numbers["missed_1"] == 1.0
    assert numbers["backup_out"] == 10.0
    assert numbers["out_12"] == 0.5
    assert numbers["out_no_touches"] == 0.5


def test_the_download_is_cut_at_the_limit_even_without_line_breaks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lines = keeper_module._lines
    assert list(lines(httpx.Response(200, content=b"a,b\r\n1,2\n3,4"))) == ["a,b", "1,2", "3,4"]
    monkeypatch.setattr(keeper_module, "MAX_BYTES", 100)
    with pytest.raises(RuntimeError):
        list(lines(httpx.Response(200, content=b"x" * 101)))


def test_the_api_adds_sleepers_ids_from_the_held_list_and_the_page_does_not(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "dashboard"
    (folder / "handcuffs").mkdir(parents=True)
    (folder / "index.html").write_text("<html></html>")
    (folder / "handcuffs" / "index.html").write_text(BUILT)
    app = create_app(Settings.model_validate({"environment": "test", "dashboard_dir": folder}))
    chart = chart_of()
    chart.teams["ARI"] = Backfield("ARI One", "ARI Two", "espn:11", "espn:22")
    app.state.handcuffs.listing = listing_of(chart)
    index = SleeperIndex.from_payload(
        {"901": {"full_name": "ARI One", "position": "RB", "espn_id": 11}}
    )
    app.state.sleeper_players = SimpleNamespace(index_now=lambda: index)
    web = TestClient(app)
    first = web.get("/api/v1/handcuffs").json()["teams"][0]
    assert (first["starterSleeperId"], first["backupSleeperId"]) == ("901", None)
    assert "SleeperId" not in web.get("/app/handcuffs/").text
