"""The rain rule (lineups/rain.py): who counts for less, where, and when the forecast
can't be had. A saved copy of the 2026 schedule's venues and a stand-in for NOAA."""

from __future__ import annotations

import asyncio
import csv
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.hrrr import WAIT_SECONDS, Hrrr
from ontheclock.config import Settings
from ontheclock.lineups.advice import advise
from ontheclock.lineups.league import Live
from ontheclock.lineups.rain import (
    PLACES,
    STADIUMS,
    candidates,
    rained,
    rains,
    stadium_of,
    with_rain,
)
from ontheclock.main import create_app
from ontheclock.waivers.live import LivePlayer, with_doubt
from ontheclock.waivers.matchup import Game, Venue, WeekLines, _venue, parse_week
from tests.hrrr_helpers import Archive
from tests.unit.test_alerts_loop import player, week
from tests.unit.test_lineup_api import Rested, _espn
from tests.unit.test_waiver_espn import LEAGUE as ESPN_LEAGUE

EASTERN = ZoneInfo("America/New_York")
FIXTURES = Path(__file__).parent.parent / "fixtures"
NOW = datetime(2026, 12, 27, 14, 0, tzinfo=UTC)
KICK = datetime(2026, 12, 27, 13, 0, tzinfo=EASTERN)  # 18:00 UTC: the 15 UTC run, f04 to f07
OUTDOORS = Venue("CHI98", "Soldier Field", "outdoors", "Home")


def game(venue: Venue | None = OUTDOORS, kickoff: datetime = KICK) -> Game:
    return Game(None, None, True, kickoff, venue)


def lines(**games: Game) -> WeekLines:
    return WeekLines(games, NOW)


def forecast(archive: Archive, **kw: Any) -> Hrrr:
    for run in range(4, 15):
        archive.has(datetime(2026, 12, 27, run, tzinfo=UTC), 18 if run % 6 else 48)
    return Hrrr(PLACES, archive.get, clock=lambda: NOW, **kw)


def wet(mm: float = 0.25, degrees: float = 40.0) -> Archive:
    return Archive({"CHI98": mm, "MIA00": 0.0}, {"CHI98": degrees, "MIA00": 80.0})


def shares(found: Any) -> dict[str, float]:
    return {pid: round(p.counted, 2) for pid, p in found.players.items()}


# ------------------------------------------------------------------------- the rule


@pytest.mark.parametrize(
    ("mm", "degrees", "expected"),
    [
        (1.0, 40.0, True),
        (0.9, 40.0, False),
        (5.0, 33.0, False),
        (5.0, 34.0, False),
        (1.0, 34.1, True),
    ],
)
def test_one_millimetre_over_the_four_hours_above_34_degrees_counts(
    mm: float, degrees: float, expected: bool
) -> None:
    assert rains(mm, degrees) is expected


def squad() -> list[LivePlayer]:
    return [
        player("Q", "CHI", 18.0, position="QB"),
        player("W", "CHI", 12.0, position="WR"),
        player("T", "CHI", 8.0, position="TE"),
        player("R", "CHI", 12.0, position="RB"),
        player("K", "CHI", 8.0, position="K"),
        player("D", "CHI", 6.0, position="DEF"),
        player("X", "MIA", 12.0, position="WR"),
    ]


def test_receivers_quarterbacks_and_tight_ends_count_90_percent_and_backs_95() -> None:
    found = with_rain(week(squad(), ["W"]), {"CHI": "Chicago"})
    assert shares(found) == {
        "Q": 16.2, "W": 10.8, "T": 7.2, "R": 11.4, "K": 8.0, "D": 6.0, "X": 12.0,
    }  # fmt: skip
    assert {p for p, x in found.players.items() if x.rain} == {"Q", "W", "T", "R"}
    assert found.players["W"].this_week == 12.0, "the platform's number is left alone"
    assert found.rain_in == {"CHI": "Chicago"}


def test_a_questionable_receiver_counts_for_both() -> None:
    hurt = with_doubt(player("W", "CHI", 10.0, "Questionable", "WR"), None, None)
    found = with_rain(week([hurt], ["W"]), {"CHI": "Chicago"})
    assert round(found.players["W"].counted, 2) == 5.67


def test_a_player_whose_game_has_started_or_is_locked_is_left_alone() -> None:
    base = week(squad(), ["W"])
    started = replace(base, live=Live(started=frozenset({"W"})), locked=frozenset({"Q"}))
    found = with_rain(started, {"CHI": "Chicago"})
    assert (found.players["W"].rain, found.players["Q"].rain) == (False, False)
    assert found.players["T"].rain


def test_no_rain_teams_gives_the_same_week() -> None:
    base = week(squad(), ["W"])
    assert with_rain(base, {}) is base
    assert with_rain(base, {"BUF": "Orchard Park"}) is base


def test_the_opponents_players_are_marked_down_too() -> None:
    mine, theirs = [player("A", "CHI", 12.0, position="WR")], [player("B", "CHI", 12.0)]
    base = week(mine + theirs, ["A"])
    found = with_rain(base, {"CHI": "Chicago"})
    assert round(found.players["B"].counted, 2) == 11.4  # win odds use the same numbers


def test_two_close_receivers_one_in_the_rain_swap_once_the_gap_reaches_a_point() -> None:
    both = [player("A", "CHI", 12.0, position="RB"), player("B", "MIA", 12.5, position="RB")]
    dry = advise(week(both, ["A"]))
    assert dry.changes == ()
    wet_ = advise(with_rain(week(both, ["A"]), {"CHI": "Chicago"}))
    assert [(s.start, s.sit) for s in wet_.changes] == [("B", "A")]
    assert wet_.changes[0].points == pytest.approx(1.1)
    close = [player("A", "CHI", 12.0, position="RB"), player("B", "MIA", 12.3, position="RB")]
    assert advise(with_rain(week(close, ["A"]), {"CHI": "Chicago"})).changes == ()


# ----------------------------------------------------------------------- stadiums


@pytest.mark.parametrize(
    "venue",
    [
        Venue("DET00", "Ford Field", "dome", "Home"),
        Venue("MIN01", "U.S. Bank Stadium", "dome", "Home"),
        Venue("CHI98", "Soldier Field", "", "Home"),
        Venue("CHI98", "Soldier Field", "open", "Home"),
        Venue("CHI98", "Soldier Field", "closed", "Home"),
        Venue("ATL97", "Mercedes-Benz Stadium", "open", "Home"),
        Venue("PHO00", "State Farm Stadium", "", "Home"),
        Venue("ZZZ00", "New Stadium", "outdoors", "Home"),
        Venue("JAX00", "Tottenham Hotspur Stadium", "outdoors", "Neutral"),
        Venue("LON00", "Wembley Stadium", "outdoors", "Neutral"),
        Venue("MEX00", "Estadio Banorte", "outdoors", "Neutral"),
        Venue("", "", "", ""),
    ],
)
def test_domes_open_roofs_unknown_stadiums_and_games_abroad_never_count(venue: Venue) -> None:
    assert stadium_of(game(venue)) is None
    assert candidates(lines(CHI=game(venue)), NOW) == {}


def test_a_game_with_no_venue_never_counts() -> None:
    assert stadium_of(game(None)) is None


def test_an_open_air_home_stadium_counts_and_a_neutral_one_only_by_its_own_name() -> None:
    assert stadium_of(game()) == "CHI98"
    same = Venue("PIT00", "Acrisure Stadium", "outdoors", "Neutral")
    assert stadium_of(game(same)) == "PIT00"


def test_a_game_that_has_started_or_is_over_a_day_away_is_not_a_candidate() -> None:
    soon, started, far = KICK, NOW - timedelta(minutes=1), NOW + timedelta(hours=24, minutes=1)
    near = candidates(
        lines(A=game(kickoff=soon), B=game(kickoff=started), C=game(kickoff=far)), NOW
    )
    assert set(near) == {"A"}
    edge = candidates(lines(A=game(kickoff=NOW + timedelta(hours=24))), NOW)
    assert set(edge) == {"A"}


def schedule_rows() -> list[dict[str, str]]:
    with (FIXTURES / "schedule-2026-venues.csv").open(newline="") as f:
        return list(csv.DictReader(f))


def test_every_2026_open_air_home_game_has_its_stadium_in_the_table() -> None:
    seen = set()
    for row in schedule_rows():
        if row["roof"] == "outdoors" and row["location"] == "Home":
            found = _venue(row)
            assert found is not None, row
            assert found.stadium_id in STADIUMS, row
            assert stadium_of(game(found)) == found.stadium_id
            assert STADIUMS[found.stadium_id].name == found.stadium, row
            seen.add(found.stadium_id)
    assert seen == set(STADIUMS), "and the table holds no stadium that isn't played in"


def test_the_2026_games_abroad_and_roofs_never_count() -> None:
    for row in schedule_rows():
        found = _venue(row)
        if row["location"] == "Neutral" or row["roof"] in ("dome", "open", "closed", ""):
            assert stadium_of(game(found)) is None, row


def test_the_schedule_file_gives_the_game_its_venue() -> None:
    rows = [
        {**r, "spread_line": r["spread_line"], "total_line": r["total_line"]}
        for r in schedule_rows()
    ]
    games = parse_week(rows, 2026, 1)
    assert games
    assert any(g.venue is not None and g.venue.roof for g in games.values())
    home = next(t for t, g in games.items() if g.home and g.venue and g.venue.roof == "outdoors")
    away = next(t for t, g in games.items() if not g.home and g.venue == games[home].venue)
    assert away != home


# --------------------------------------------------------------------- the forecast


async def test_rain_marks_down_both_teams_and_asks_noaa_once_for_ten_leagues() -> None:
    archive = wet()
    noaa = forecast(archive)
    base = week(squad(), ["W"])
    found = await asyncio.gather(
        *(rained(base, lines(CHI=game()), noaa, NOW, wait=5) for _ in range(10))
    )
    assert all(f.players["W"].rain and f.rain_in == {"CHI": "Chicago"} for f in found)
    assert noaa.reads == 1


async def test_less_than_a_millimetre_marks_nobody_down() -> None:
    noaa = forecast(wet(mm=0.225))
    base = week(squad(), ["W"])
    assert await rained(base, lines(CHI=game()), noaa, NOW, wait=5) is base


async def test_cold_rain_is_snow_and_marks_nobody_down() -> None:
    base = week(squad(), ["W"])
    assert await rained(base, lines(CHI=game()), forecast(wet(degrees=33.0)), NOW, wait=5) is base


async def test_switched_off_or_no_schedule_means_no_read() -> None:
    archive = wet()
    noaa = forecast(archive)
    base = week(squad(), ["W"])
    assert await rained(base, lines(CHI=game()), None, NOW) is base
    assert await rained(base, None, noaa, NOW) is base
    assert archive.calls == []


async def test_no_open_air_game_for_anyone_in_the_week_means_no_read() -> None:
    archive = wet()
    noaa = forecast(archive)
    base = week(squad(), ["W"])
    dome = Venue("DET00", "Ford Field", "dome", "Home")
    assert await rained(base, lines(CHI=game(dome)), noaa, NOW) is base
    assert await rained(base, lines(BUF=game()), noaa, NOW) is base  # nobody of mine is in it
    assert archive.calls == []


async def test_a_forecast_that_fails_is_slow_old_or_wrongly_shaped_changes_nothing() -> None:
    base = week(squad(), ["W"])
    failing = wet()
    failing.fail = True
    assert await rained(base, lines(CHI=game()), forecast(failing), NOW, wait=5) is base
    old = Archive({"CHI98": 1.0}, {"CHI98": 40.0})
    old.has(NOW - timedelta(hours=12), 48)
    assert (
        await rained(base, lines(CHI=game()), Hrrr(PLACES, old.get, clock=lambda: NOW), NOW) is base
    )

    async def garbage(url: str, span: tuple[int, int] | None) -> bytes | None:
        return b"nonsense" if url.endswith(".idx") else b"GRIB"

    assert (
        await rained(base, lines(CHI=game()), Hrrr(PLACES, garbage, clock=lambda: NOW), NOW, wait=5)
        is base
    )


async def test_a_slow_forecast_costs_no_more_than_the_wait() -> None:
    assert WAIT_SECONDS == 2.0
    slow = wet()
    slow.delay = 5.0
    base = week(squad(), ["W"])
    started = asyncio.get_running_loop().time()
    slowed = await rained(base, lines(CHI=game()), forecast(slow), NOW, wait=0.05)
    assert replace(slowed, rain_pending=False) == base  # nothing counted; only "still reading"
    assert asyncio.get_running_loop().time() - started < 1.0


async def test_two_kickoff_hours_are_two_reads_and_each_game_gets_its_own() -> None:
    archive = Archive({"CHI98": 0.25, "MIA00": 0.0}, {"CHI98": 40.0, "MIA00": 80.0})
    noaa = forecast(archive)
    later = KICK + timedelta(hours=3)
    miami = Venue("MIA00", "Hard Rock Stadium", "outdoors", "Home")
    base = week(squad(), ["W"])
    found = await rained(base, lines(CHI=game(), MIA=game(miami, later)), noaa, NOW, wait=5)
    assert noaa.reads == 2
    assert found.rain_in == {"CHI": "Chicago"}
    assert found.players["X"].rain is False


# ---------------------------------------------------------------- the tab and alerts


def test_the_lineup_tab_marks_rain_players_and_the_switch_turns_it_off() -> None:
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    kickoff = datetime(2026, 12, 15, 5, tzinfo=UTC)  # 2026-12-15 is AT: five hours on

    class Scheduled(Rested):
        async def week(self, season: int, week: int) -> Any:
            venue = Venue("KAN00", "GEHA Field at Arrowhead Stadium", "outdoors", "Home")
            return WeekLines({"KC": Game(None, None, True, kickoff, venue)}, kickoff)

        def now(self) -> datetime:
            return datetime(2026, 12, 15, tzinfo=UTC)

    def ask(rain: bool) -> tuple[list[Any], int]:
        archive = Archive({"KAN00": 0.25}, {"KAN00": 40.0})
        for hour in range(-4, 1):
            archive.has(datetime(2026, 12, 15, tzinfo=UTC) + timedelta(hours=hour), 18)
        noaa = Hrrr(
            PLACES,
            archive.get,
            clock=lambda: datetime(2026, 12, 15, 0, 5, tzinfo=UTC),
            wait_seconds=10,
        )
        settings = Settings(environment="test", api_requests_per_minute=100_000, rain=rain)
        with TestClient(create_app(settings)) as api:
            api.app.state.game_lines = Scheduled()  # type: ignore[attr-defined]
            api.app.state.hrrr = noaa  # type: ignore[attr-defined]
            snapshot = _espn()
            for p in snapshot["players"]:
                p["proTeamId"] = 12  # Kansas City
            assert api.post(f"{route}/waivers", content=json.dumps(snapshot)).status_code == 200
            body = api.get(f"{route}/lineup").json()
        players = [s["player"] for s in body["best"] if s["player"] is not None]
        return players, len(archive.calls)

    marked, calls = ask(rain=True)
    assert marked
    assert all(p["rain"] for p in marked if p["position"] in ("QB", "WR", "TE", "RB"))
    assert all(p["counted"] < p["projected"] for p in marked if p["rain"])
    assert calls > 0
    unmarked, calls = ask(rain=False)
    assert calls == 0
    assert not any("rain" in p for p in unmarked)
    assert [p["projected"] for p in marked] == [p["projected"] for p in unmarked]


# ------------------------------------------------------ pending, and the review's gaps


async def test_a_forecast_still_being_read_says_so_and_a_failed_one_does_not() -> None:
    base = week(squad(), ["W"])
    slow = wet()
    slow.delay = 0.1
    noaa = forecast(slow)
    first = await rained(base, lines(CHI=game()), noaa, NOW, wait=0.01)
    assert first.rain_pending is True
    assert first.players == base.players
    await asyncio.sleep(1.5)
    second = await rained(base, lines(CHI=game()), noaa, NOW, wait=0.01)
    assert second.rain_pending is False
    assert second.players["W"].rain
    failing = wet()
    failing.fail = True
    broken = await rained(base, lines(CHI=game()), forecast(failing), NOW, wait=5)
    assert broken is base
    assert base.rain_pending is False


def test_an_unknown_stadium_is_logged_once(caplog: pytest.LogCaptureFixture) -> None:
    import logging

    from ontheclock.lineups import rain

    rain._unknown.discard("ZZZ99")
    odd = game(Venue("ZZZ99", "New Stadium", "outdoors", "Home"))
    with caplog.at_level(logging.INFO, logger=rain.__name__):
        for _ in range(5):
            assert stadium_of(odd) is None
    assert [r.getMessage() for r in caplog.records].count(
        "The rain rule doesn't know stadium ZZZ99"
    ) == 1


def test_the_lineup_answer_leaves_rain_pending_out_unless_it_is() -> None:
    from ontheclock.api.lineup import lineup_out

    base = week(squad(), ["W"])
    assert lineup_out(base).model_dump_json(by_alias=True).count("rainPending") == 0
    waiting = replace(base, rain_pending=True)
    assert '"rainPending":true' in lineup_out(waiting).model_dump_json(by_alias=True)


# ------------------------------------------------------------------- the wiring


def test_one_shared_forecast_reader_lives_on_the_app_and_the_switch_removes_it() -> None:
    from typing import cast

    from fastapi import FastAPI

    from ontheclock.api.lineup import hrrr_of

    with TestClient(create_app(Settings(environment="test"))) as api:
        app = cast(FastAPI, api.app)
        first = hrrr_of(app)
        assert isinstance(first, Hrrr)
        assert hrrr_of(app) is first
        assert app.state.hrrr is first
    with TestClient(create_app(Settings(environment="test", rain=False))) as off:
        app = cast(FastAPI, off.app)
        assert hrrr_of(app) is None
        assert getattr(app.state, "hrrr", None) is None


def test_the_alert_loop_is_built_with_the_same_shared_reader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from typing import cast

    from fastapi import FastAPI

    from ontheclock import main
    from ontheclock.alerts_push import loop as alert_loop
    from ontheclock.api.alerts import Alerts
    from ontheclock.api.lineup import hrrr_of

    built: list[Any] = []
    real = alert_loop.running

    def spy(loop: Any) -> Any:
        built.append(loop)
        return real(None)

    monkeypatch.setattr(alert_loop, "running", spy)
    for rain in (True, False):
        built.clear()
        with TestClient(create_app(Settings(environment="test", rain=rain))) as api:
            app = cast(FastAPI, api.app)
            app.state.alerts = Alerts(store=None, sender=None)  # type: ignore[arg-type]
            built.clear()
            main._alert_loop(app)
            expected = hrrr_of(app)
        assert len(built) == 1
        assert built[0].rain is expected
        assert (built[0].rain is None) is (not rain)


def test_the_schedule_files_venue_columns_reach_the_alert_slate() -> None:
    from ontheclock.waivers.matchup import _rows, next_slate

    header = (FIXTURES / "schedule-2026-venues.csv").read_bytes()
    rows = _rows(header)
    when = datetime(2026, 12, 20, tzinfo=UTC)
    slate = next_slate(rows, when)
    assert slate is not None
    assert slate.venues, "the venue columns were read"
    outdoors = {t: v for t, v in slate.venues.items() if v.roof == "outdoors"}
    assert outdoors
    for team, venue in outdoors.items():
        assert venue.stadium_id in STADIUMS or venue.location == "Neutral", team
    # and the alert loop's own games carry them to the rule
    from ontheclock.alerts_push.loop import _games

    games = _games(slate, when)
    assert {t: g.venue for t, g in games.games.items() if g.venue is not None} == dict(slate.venues)


def test_a_roof_written_with_capitals_still_reaches_the_slate_as_outdoors() -> None:
    from ontheclock.waivers.matchup import next_slate

    row = {
        "season": "2026", "week": "17", "game_type": "REG", "gameday": "2026-12-27",
        "gametime": "13:00", "away_team": "MIA", "home_team": "CHI",
        "stadium_id": " CHI98 ", "stadium": "Soldier Field", "roof": "Outdoors", "location": "Home",
    }  # fmt: skip
    slate = next_slate([row], datetime(2026, 12, 20, tzinfo=UTC))
    assert slate is not None
    assert slate.venues["CHI"].roof == "outdoors"
    assert stadium_of(game(slate.venues["CHI"])) == "CHI98"
    assert slate.venues["MIA"] == slate.venues["CHI"]
