"""The Wednesday forecast (#723): the frozen fit, its inputs, and that nothing about it
can break or slow a page."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.main import _stand_in, _wednesday
from ontheclock.nflverse.cache import Cache
from ontheclock.waivers.reports import SeasonReports
from ontheclock.waivers.stand_in import StandIn
from ontheclock.waivers.wednesday import Forecast, WednesdayStore, files, model, panel
from ontheclock.waivers.wednesday import store as store_module
from tests import wednesday_helpers as made

CHECK_ROWS = Path(__file__).parents[1] / "fixtures" / "wednesday" / "check_rows.json"
W = made.WEEK


def test_the_port_gives_the_references_answers() -> None:
    rows = json.loads(CHECK_ROWS.read_text(encoding="utf-8"))
    fit = model.load()
    assert len(rows) == 60
    for row in rows:
        assert model.forecast(fit, row["input"]) == pytest.approx(row["new"], abs=1e-6)


def test_no_preseason_rank_is_worth_nothing() -> None:
    fit = model.load()
    assert model.prior_points(fit, "QB", None) == (0.0, 0.0)
    assert model.prior_points(fit, "RB", 1)[0] > model.prior_points(fit, "RB", 30)[0] > 0


# ------------------------------------------------------------------ the whole path


def _store(root: Path, client: made.Client | None = None, **more: Any) -> WednesdayStore:
    more.setdefault("clock", lambda: made.wednesday(W))
    return WednesdayStore(root, client or made.Client(), **more)  # type: ignore[arg-type]


def _ready(root: Path, client: made.Client | None = None, **more: Any) -> WednesdayStore:
    """A store whose job has run on the made-up files."""
    cache = made.install_all(root)
    made.install(cache, "pbp", made.SEASON, made.pbp_gz(), made.wednesday(W))
    store = _store(root, client, **more)
    store._keep_lines(made.SEASON)
    store._keep_ranks(made.SEASON)
    files.write_copy(
        files.hurt_path(root, made.SEASON),
        {"events": files.hurt_events(cache.path("pbp", made.SEASON))},
    )
    return store


def _ask(store: WednesdayStore, week: int = W) -> Forecast | None:
    return asyncio.run(store.week(str(made.SEASON), week))


def test_a_forecast_for_the_next_four_weeks(tmp_path: Path) -> None:
    got = _ask(_ready(tmp_path))
    assert got is not None
    assert (got.season, got.week) == (made.SEASON, W)
    assert set(got.points) == set(got.app) == {p[0] for p in made.players()}
    for player, team, *_ in made.players():
        bye = team in ("BUF", "MIA")
        for h, (points, app) in enumerate(zip(got.points[player], got.app[player], strict=True)):
            assert (points is None) == (app is None) == (bye and h == 1)
            assert points is None or points >= 0
    assert got.points["101"] != got.app["101"]


def test_no_row_past_week_17(tmp_path: Path) -> None:
    cache = made.install_all(tmp_path, week=17)
    assert cache
    got = _ask(_store(tmp_path, clock=lambda: made.wednesday(17)), 17)
    assert got is not None
    assert all(v[0] is not None and v[1:] == (None, None, None) for v in got.points.values())


@pytest.mark.parametrize("week", [1, 18, 0])
def test_weeks_2_to_17_only(tmp_path: Path, week: int) -> None:
    assert _ask(_ready(tmp_path), week) is None


def test_it_is_made_once_per_week_and_data_copy(tmp_path: Path) -> None:
    store = _ready(tmp_path)

    async def run() -> None:
        first = await store.week(str(made.SEASON), W)
        assert await store.week(str(made.SEASON), W) is first
        store._files += 1  # the job fetched again
        again = await store.week(str(made.SEASON), W)
        assert again is not first
        assert again == first

    asyncio.run(run())


# ------------------------------------------------------------------ as of Wednesday


def _inputs(week: int = W) -> dict[str, Any]:
    games = [
        panel.Game(
            int(r["week"]),
            r["home_team"],
            r["away_team"],
            float(r["spread_line"]),
            float(r["total_line"]),
        )
        for r in made.schedule_rows()
    ]
    ranked = {p[0]: n for n, p in enumerate(made.players(), 1)}
    return {
        "weekly": [made.week_rows(w) for w in range(1, 18)],
        "rosters": made.roster_rows(17),
        "injuries": made.injury_rows(17),
        "events": [(week - 1, "BUF", "3", []), (week - 2, "KC", "19", [])],
        "copies": {w: games for w in range(1, week + 1)},
        "schedule": games,
        "ranks": panel.Ranks(ranked, ranked, ranked),
    }


def _run(data: dict[str, Any], week: int = W) -> Forecast:
    injuries, rosters = panel.cut(week, data["injuries"], data["rosters"])
    games = [
        {"week": str(g.week), "home_team": g.home, "away_team": g.away, "weekday": ""}
        for g in data["schedule"]
    ]
    events = [e for e in data["events"] if e[0] < week]
    return panel.forecast_week(
        season=made.SEASON,
        week=week,
        weekly=data["weekly"],
        preseason=made.season_rows(),
        reports=SeasonReports.build(injuries, rosters, games),
        hurt=panel.hurt_players(events, panel.jerseys_of(rosters)),
        schedule=data["schedule"],
        copies=data["copies"],
        ranks=data["ranks"],
        made_at=made.wednesday(week),
    )


def test_nothing_dated_this_week_or_later_is_read() -> None:
    before = _inputs()
    changed = dict(before)
    changed["weekly"] = before["weekly"][: W - 1] + [
        made.week_rows(w, scale=9.0) for w in range(W, 18)
    ]
    changed["rosters"] = [
        r | {"status": "RES", "team": "SEA"} if int(r["week"]) >= W else r
        for r in before["rosters"]
    ]
    changed["injuries"] = [
        r | {"report_status": "Out"} if int(r["week"]) >= W else r for r in before["injuries"]
    ]
    changed["events"] = [*before["events"], (W, "BUF", "3", []), (W + 1, "KC", "19", [])]
    assert _run(changed) == _run(before)


def test_rows_of_this_week_or_later_and_of_the_playoffs_are_cut() -> None:
    rows = [
        {"game_type": kind, "week": str(week)}
        for kind in ("REG", "POST")
        for week in (W - 1, W, W + 1)
    ]
    injuries, rosters = panel.cut(W, rows, rows)
    assert injuries == rosters == [{"game_type": "REG", "week": str(W - 1)}]


def test_the_season_so_far_holds_no_stats_of_this_week_or_later() -> None:
    games = [
        {"week": str(w), "home_team": h, "away_team": a, "weekday": ""}
        for w in range(1, 19)
        for h, a in made.pairs(w)
    ]
    reports = SeasonReports.build([], [], games)
    weekly = [made.week_rows(w) for w in range(1, 18)]
    stats = panel.season_so_far(W, weekly, made.season_rows(), reports)
    assert stats.week_points(W - 1)
    assert not any(stats.week_points(w) for w in range(W, 18))
    assert stats.teams_playing[W] == reports.playing[W]


def test_injured_plays_of_this_week_or_later_are_not_read(tmp_path: Path) -> None:
    events = [[w, "BUF", "3", []] for w in (W - 1, W, W + 1)]
    files.write_copy(files.hurt_path(tmp_path, made.SEASON), {"events": events})
    assert [e[0] for e in files.read_hurt(tmp_path, made.SEASON, W)] == [W - 1]


def test_lines_copied_in_a_later_week_are_not_read(tmp_path: Path) -> None:
    copies = {str(w): {"games": [[w, "BUF", "MIA", 1.0, 40.0]]} for w in (W - 1, W, W + 1)}
    files.write_copy(files.lines_path(tmp_path, made.SEASON), copies)
    assert set(files.read_lines(tmp_path, made.SEASON, W)) == {W - 1, W}


def test_what_happened_last_week_is_read() -> None:
    before = _inputs()
    base = _run(before).points
    last = [*before["weekly"][: W - 2], made.week_rows(W - 1, scale=3.0)]
    assert _run(before | {"weekly": last}).points != base
    out = [r | {"report_status": "Out"} for r in before["injuries"]]
    assert _run(before | {"injuries": out}).points["101"] != base["101"]
    assert _run(before | {"events": []}).points != base
    assert _run(before | {"copies": {}}).points != base
    assert _run(before | {"ranks": panel.Ranks({}, {}, {})}).points != base


def test_the_next_in_line_behind_a_hurt_starter_gets_a_forecast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(panel, "TOP", dict.fromkeys(panel.POSITIONS, 1))
    monkeypatch.setattr(panel, "RANK_TOP", dict.fromkeys(panel.POSITIONS, 0))
    data = _inputs() | {"events": []}
    assert len(_run(data).points) == len(panel.POSITIONS)
    with_hurt = _run(data | {"events": [(W - 1, "BUF", "3", [])]}).points
    assert {p[0] for p in made.players() if p[1:3] == ("BUF", "RB")} <= set(with_hurt)


# ------------------------------------------------------------------ what is missing


def _drop(root: Path, table: str, season: int | None) -> None:
    cache = Cache(root)
    entries = cache.manifest()
    del entries[table if season is None else f"{table}/{season}"]
    cache._write_manifest(entries)


@pytest.mark.parametrize(
    ("table", "season"), [("schedules", None), ("weekly_rosters", made.SEASON)]
)
def test_without_a_file_it_needs_there_is_no_forecast(
    tmp_path: Path, table: str, season: int | None
) -> None:
    store = _ready(tmp_path)
    _drop(tmp_path, table, season)
    assert _ask(store) is None


@pytest.mark.parametrize("table", ["schedules", "weekly_rosters", "injuries"])
def test_a_cut_off_file(tmp_path: Path, table: str) -> None:
    store = _ready(tmp_path)
    cache = Cache(tmp_path)
    path = cache.path(table, None if table == "schedules" else made.SEASON)
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])
    got = _ask(store)
    assert (got is None) == (table != "injuries")


def test_no_injury_report_counts_as_nobody_listed_and_is_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = _ready(tmp_path)
    _drop(tmp_path, "injuries", made.SEASON)
    with caplog.at_level(logging.WARNING):
        assert _ask(store) is not None
    assert "no injury report for week 5" in caplog.text


def test_rosters_a_week_behind_give_no_forecast(tmp_path: Path) -> None:
    store = _ready(tmp_path)
    rows = made.csv_bytes(made.roster_rows(W - 2))
    made.install(Cache(tmp_path), "weekly_rosters", made.SEASON, rows, made.wednesday(W))
    assert _ask(store) is None


def test_only_the_roster_columns_it_reads_are_held(tmp_path: Path) -> None:
    store = _ready(tmp_path)
    plain = _ask(store)
    wide = [{**row, "college": "x" * 40} for row in made.roster_rows(W - 1)]
    made.install(
        Cache(tmp_path), "weekly_rosters", made.SEASON, made.csv_bytes(wide), made.wednesday(W)
    )
    assert {tuple(row) for row in store._rosters(made.SEASON)} == {store_module.ROSTER_COLUMNS}
    # an injury named in the play by play is matched to a player by team and jersey
    jerseys = panel.jerseys_of(store._rosters(made.SEASON))
    assert jerseys == panel.jerseys_of(wide)
    assert jerseys[W - 1, "BUF", "3"] == ("g103", "103")
    again = _ask(_store(tmp_path))
    assert plain is not None
    assert again is not None
    assert (again.points, again.app) == (plain.points, plain.app)


@pytest.mark.parametrize("copy", ["lines", "ranks", "hurt", "ids"])
@pytest.mark.parametrize("damage", [None, "{", "[1]", '{"6": 3, "wk": 3, "events": [[1]]}'])
def test_a_missing_or_damaged_saved_copy_leaves_a_forecast(
    tmp_path: Path, copy: str, damage: str | None
) -> None:
    store = _ready(tmp_path)
    path = tmp_path / f"wednesday-{copy}-{made.SEASON}.json"
    if damage is None:
        path.unlink()
    else:
        path.write_text(damage, encoding="utf-8")
    assert _ask(store) is not None


def test_a_copy_too_big_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    files.write_copy(tmp_path / "x.json", {"a": 1})
    assert files.read_copy(tmp_path / "x.json") == {"a": 1}
    monkeypatch.setattr(files, "MAX_COPY_BYTES", 3)
    assert files.read_copy(tmp_path / "x.json") == {}


def test_stats_without_last_weeks_games_give_no_forecast(tmp_path: Path) -> None:
    class Partial(made.Client):
        async def get_week_stats(
            self, season: str, week: int, *, fresh: bool = False
        ) -> list[SleeperStatRow]:
            rows = made.week_rows(week)
            return [r for r in rows if r.team != "SEA"] if week == W - 1 else rows

    assert _ask(_ready(tmp_path, Partial())) is None


def test_before_last_weeks_last_game_is_over_there_is_none(tmp_path: Path) -> None:
    monday = made.wednesday(W) - timedelta(days=2)  # week 5's games were Sunday
    early = monday.replace(hour=7)
    store = _ready(tmp_path, clock=lambda: early)
    assert _ask(store) is None
    store = _ready(tmp_path, clock=lambda: early.replace(hour=9))
    assert _ask(store) is not None


def test_stats_read_during_the_last_game_are_not_used(tmp_path: Path) -> None:
    over = (made.wednesday(W) - timedelta(days=2)).replace(hour=8)
    now = [0.0]
    store = _ready(
        tmp_path, clock=lambda: over + timedelta(seconds=now[0] - 60), monotonic=lambda: now[0]
    )

    async def run() -> None:
        await store._weekly.read(str(made.SEASON), W)  # a minute before it was over
        now[0] = 3600.0
        assert await store.week(str(made.SEASON), W) is None
        now[0] += 7 * 3600.0  # the app's store reads the latest week again
        assert await store.week(str(made.SEASON), W) is not None

    asyncio.run(run())


def test_a_failed_week_is_not_tried_again_at_once(tmp_path: Path) -> None:
    now = [0.0]
    store = _ready(tmp_path, monotonic=lambda: now[0])
    good = made.csv_bytes(made.roster_rows(W - 1))
    made.install(
        Cache(tmp_path),
        "weekly_rosters",
        made.SEASON,
        made.csv_bytes(made.roster_rows(W - 2)),
        made.wednesday(W),
    )

    async def run() -> None:
        assert await store.week(str(made.SEASON), W) is None
        made.install(Cache(tmp_path), "weekly_rosters", made.SEASON, good, made.wednesday(W))
        assert await store.week(str(made.SEASON), W) is None
        now[0] += store_module.RETRY_SECONDS + 1
        assert await store.week(str(made.SEASON), W) is not None

    asyncio.run(run())


@pytest.mark.parametrize("what", ["weeks", "season"])
def test_a_slow_sleeper_times_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, what: str
) -> None:
    monkeypatch.setattr(store_module, "READ_SECONDS", 0.05)
    client = made.Client()
    client.hang = {what}
    assert _ask(_ready(tmp_path, client)) is None


def test_a_slow_forecast_is_ready_for_the_next_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _ready(tmp_path)
    release = threading.Event()
    real = store._make

    def slow(*args: Any) -> Any:
        release.wait(10)
        return real(*args)

    monkeypatch.setattr(store, "_make", slow)
    monkeypatch.setattr(store_module, "WAIT_SECONDS", 0.05)
    calls = _counted(store, monkeypatch)

    async def run() -> None:
        assert await store.week(str(made.SEASON), W) is None
        release.set()
        monkeypatch.setattr(store_module, "WAIT_SECONDS", 10.0)
        assert await store.week(str(made.SEASON), W) is not None

    asyncio.run(run())
    assert calls == [W]


def test_anything_unforeseen_is_no_forecast(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _ready(tmp_path)

    def broken(*args: Any) -> Any:
        raise RuntimeError("a bug")

    monkeypatch.setattr(store, "_make", broken)
    assert _ask(store) is None

    async def broken_too(*args: Any) -> Any:
        raise RuntimeError("a bug")

    monkeypatch.setattr(store, "_current", broken_too)
    assert _ask(store) is None


def test_the_preseason_copy_is_preferred(tmp_path: Path) -> None:
    client = made.Client()
    store = _ready(tmp_path, client)
    store._kept.save_projections(str(made.SEASON), made.season_rows(), made.wednesday(1))
    assert _ask(store) is not None
    assert client.season_reads == 0


# ------------------------------------------------------------------ the job


def test_the_injured_named_in_the_play_by_play(tmp_path: Path) -> None:
    path = tmp_path / "pbp.csv.gz"
    path.write_bytes(made.pbp_gz())
    events = files.hurt_events(path)
    assert events == [(5, "BUF", "3", ["g103"]), (5, "BUF", "7", ["g103"])]
    jerseys = {(5, "BUF", "3"): ("g103", "103"), (5, "BUF", "7"): ("g107", "107")}
    assert panel.hurt_players([*events, (5, "KC", "1", [])], jerseys) == {
        ("103", 5): 1,
        ("107", 5): 2,
    }


@pytest.mark.parametrize(
    ("after_wednesday", "kept"),
    [(-22, True), (0, True), (30, True), (37, False), (-48, True)],
)
def test_lines_are_kept_as_wednesday_had_them(
    tmp_path: Path, after_wednesday: int, kept: bool
) -> None:
    cache = made.install_all(tmp_path)
    at = made.wednesday(W) + timedelta(hours=after_wednesday)
    made.install(cache, "schedules", None, made.csv_bytes(made.schedule_rows()), at)
    files.keep_lines(tmp_path, made.SEASON, files.read_schedule(cache, made.SEASON))
    week = W if after_wednesday >= -23 else W - 1  # Monday still belongs to last week
    held = files.read_lines(tmp_path, made.SEASON, W)
    assert (week in held) is (kept and after_wednesday >= -23)


@pytest.mark.parametrize(
    ("hours", "totals"),
    [
        ((-20, 11, 13), [41, 42, 42]),  # the first refresh after 07:00 replaces
        ((-20, 1, 11), [41, 42, 42]),  # and nothing after it does
        ((-20, 13, 14), [41, 41, 41]),  # too late to replace
        ((1, 11, 12), [41, 41, 41]),
    ],
)
def test_a_copy_made_after_wednesday_stands(
    tmp_path: Path, hours: tuple[int, ...], totals: list[int]
) -> None:
    cache = made.install_all(tmp_path)
    got = []
    for after, total in zip(hours, ("41", "42", "43"), strict=True):
        rows = [r | {"total_line": total} for r in made.schedule_rows()]
        at = made.wednesday(W) + timedelta(hours=after)
        made.install(cache, "schedules", None, made.csv_bytes(rows), at)
        files.keep_lines(tmp_path, made.SEASON, files.read_schedule(cache, made.SEASON))
        got.append(files.read_lines(tmp_path, made.SEASON, W)[W][0].total)
    assert got == totals


def test_the_rank_lists_read_for_a_week(tmp_path: Path) -> None:
    cache = made.install_all(tmp_path)
    schedule = files.read_schedule(cache, made.SEASON)
    files.keep_ids(tmp_path, made.SEASON, made.id_rows())
    wed = made.wednesday(W).date()
    rows = made.all_rank_rows()
    # dated that Wednesday, or more than eight days before: not this week's
    for day in (wed, wed - timedelta(days=9)):
        late = made.rank_rows(day, "wp", "/nfl/rankings/ppr-rb.php")
        rows += [r | {"ecr": str(1000 - int(r["ecr"]))} for r in late]
    rows += made.rank_rows(date(2027, 12, 1), "rp", "/nfl/rankings/ppr-cheatsheets.php")
    rows += made.rank_rows(wed - timedelta(days=1), "wp", "/nfl/rankings/dynasty-rb.php")
    files.keep_ranks(tmp_path, made.SEASON, rows)
    got = files.read_ranks(tmp_path, made.SEASON, schedule, W)
    assert got.weekly["101"] == got.rest_of_season["101"] == got.preseason["101"] == 1
    held = files.read_copy(files.ranks_path(tmp_path, made.SEASON))
    assert list(held["pre"]) == ["2027-09-03"]


def test_a_tie_goes_to_the_lower_id_and_a_short_list_is_ignored(tmp_path: Path) -> None:
    cache = made.install_all(tmp_path)
    schedule = files.read_schedule(cache, made.SEASON)
    files.keep_ids(tmp_path, made.SEASON, made.id_rows())
    friday = made.wednesday(W).date() - timedelta(days=5)
    rows = [r | {"ecr": "7"} for r in made.rank_rows(friday, "wp", "/x/ppr-rb.php")]
    files.keep_ranks(tmp_path, made.SEASON, rows)
    got = files.read_ranks(tmp_path, made.SEASON, schedule, W)
    backs = sorted(p[0] for p in made.players() if p[2] == "RB")
    assert [got.weekly[p] for p in backs] == list(range(1, len(backs) + 1))
    short = [r | {"scrape_date": str(friday + timedelta(days=1))} for r in rows[:60]]
    files.keep_ranks(tmp_path, made.SEASON, short)
    assert files.read_ranks(tmp_path, made.SEASON, schedule, W) == got


def _served(tmp_path: Path, status: int = 200) -> Cache:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, content=made.pbp_gz() if status == 200 else b"")

    return Cache(
        tmp_path,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _: None,
    )


def test_the_job_keeps_everything_and_makes_the_forecast(tmp_path: Path) -> None:
    made.install_all(tmp_path)
    client = made.Client()
    preseason = made.wednesday(1) - timedelta(days=3)
    store = _store(tmp_path, client, cache=_served(tmp_path), clock=lambda: preseason)

    async def run() -> None:
        store.bind(asyncio.get_running_loop())
        assert await asyncio.to_thread(store.refresh, made.SEASON)

    asyncio.run(run())
    assert client.season_reads == 1
    assert store._kept.load_projections(str(made.SEASON)) is not None
    assert files.read_hurt(tmp_path, made.SEASON, 18)
    assert files.read_lines(tmp_path, made.SEASON, W)
    assert files.ranks_path(tmp_path, made.SEASON).exists()


def test_the_job_makes_this_weeks_forecast_ahead_of_any_page(tmp_path: Path) -> None:
    made.install_all(tmp_path)
    client = made.Client()
    store = _store(tmp_path, client, cache=_served(tmp_path))

    async def run() -> None:
        store.bind(asyncio.get_running_loop())
        await asyncio.to_thread(store.refresh, made.SEASON)
        for _ in range(200):
            if store._held:
                break
            await asyncio.sleep(0.05)
        assert store._held[str(made.SEASON), W][1] is not None

    asyncio.run(run())


@pytest.mark.parametrize(("status", "ok"), [(404, True), (500, False)])
def test_play_by_play_not_published_yet_is_no_failure(
    tmp_path: Path, status: int, ok: bool
) -> None:
    made.install_all(tmp_path)
    store = _store(tmp_path, cache=_served(tmp_path, status))
    assert store.refresh(made.SEASON) is ok


def test_one_failed_step_does_not_stop_the_others(tmp_path: Path) -> None:
    made.install_all(tmp_path)
    _drop(tmp_path, "player_ids", None)
    store = _store(tmp_path, cache=_served(tmp_path))
    assert not store.refresh(made.SEASON)
    assert files.read_lines(tmp_path, made.SEASON, W)


class _NoFiles:
    def refresh(self, season: int) -> list[str]:
        return []


@pytest.mark.parametrize("ok", [True, False])
def test_the_stand_ins_thread_runs_the_job_in_any_mode(tmp_path: Path, ok: bool) -> None:
    seen: list[int] = []

    def job(season: int) -> bool:
        seen.append(season)
        return ok

    stand_in = StandIn(
        tmp_path,
        made.Client(),  # type: ignore[arg-type]
        mode="sleeper",
        store=_NoFiles(),  # type: ignore[arg-type]
        today=lambda: date(made.SEASON, 10, 1),
        also=job,
    )
    assert stand_in.refresh() is ok
    assert seen == [made.SEASON]
    stand_in.start()
    assert stand_in._thread is not None
    stand_in.stop()


class _Settings:
    own_week_dir: Path | None = None
    in_season_form = True
    weekly_source = "sleeper"
    kept_dir: Path | None = None


def test_when_the_server_builds_it(tmp_path: Path) -> None:
    settings: Any = _Settings()
    client: Any = made.Client()
    assert _wednesday(settings, client) is None
    assert _stand_in(settings, client) is None
    settings.own_week_dir = tmp_path
    job = _wednesday(settings, client)
    assert job is not None
    assert _stand_in(settings, client) is None
    built = _stand_in(settings, client, job)
    assert built is not None
    assert built.mode == "sleeper"
    settings.in_season_form = False
    assert _wednesday(settings, client) is None


def test_after_week_1_has_begun_the_preseason_projections_are_left_alone(tmp_path: Path) -> None:
    made.install_all(tmp_path)
    client = made.Client()
    store = _store(tmp_path, client)

    async def run() -> None:
        store.bind(asyncio.get_running_loop())
        await asyncio.to_thread(store._keep_preseason, made.SEASON)

    asyncio.run(run())
    assert client.season_reads == 0
    assert store._kept.load_projections(str(made.SEASON)) is None


def test_a_cut_off_play_by_play_download_is_refused(tmp_path: Path) -> None:
    made.install_all(tmp_path)
    cache = _served(tmp_path)
    made.install(cache, "pbp", made.SEASON, made.pbp_gz(), made.wednesday(W))
    entries = cache.manifest()
    entries[f"pbp/{made.SEASON}"] = replace(entries[f"pbp/{made.SEASON}"], rows=100)
    cache._write_manifest(entries)
    assert not _store(tmp_path, cache=cache).refresh(made.SEASON)


def test_new_files_make_a_new_forecast(tmp_path: Path) -> None:
    store = _ready(tmp_path, cache=None)

    async def run() -> None:
        first = await store.week(str(made.SEASON), W)
        await asyncio.to_thread(store.refresh, made.SEASON)
        assert await store.week(str(made.SEASON), W) is not first

    store._cache = _served(tmp_path)
    asyncio.run(run())


def _counted(store: WednesdayStore, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []
    real = store._make

    def counting(*args: Any) -> Any:
        calls.append(args[1])
        return real(*args)

    monkeypatch.setattr(store, "_make", counting)
    return calls


def test_pages_asking_together_share_one_making(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _ready(tmp_path)
    calls = _counted(store, monkeypatch)

    async def run() -> None:
        both = await asyncio.gather(*(store.week(str(made.SEASON), W) for _ in range(3)))
        assert both[0] is not None
        assert both[0] is both[1] is both[2]

    asyncio.run(run())
    assert calls == [W]


@pytest.mark.parametrize("week", [0, 1, 18])
def test_outside_weeks_2_to_17_nothing_is_read_or_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, week: int
) -> None:
    store = _ready(tmp_path)

    async def never(*args: Any) -> None:
        raise AssertionError("read")

    monkeypatch.setattr(store._weekly, "read", never)
    monkeypatch.setattr(store, "_current", never)
    assert _ask(store, week) is None


@pytest.mark.parametrize(("week", "asked"), [(1, []), (2, [2]), (17, [17]), (18, [])])
def test_the_job_makes_ahead_only_weeks_2_to_17(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, week: int, asked: list[int]
) -> None:
    made.install_all(tmp_path)
    store = _store(tmp_path, clock=lambda: made.wednesday(week))
    seen: list[int] = []

    async def note(season: str, number: int) -> None:
        seen.append(number)

    monkeypatch.setattr(store, "week", note)

    async def run() -> None:
        store.bind(asyncio.get_running_loop())
        await asyncio.to_thread(store._warm, made.SEASON)
        await asyncio.sleep(0.05)

    asyncio.run(run())
    assert seen == asked


def test_week_1_has_no_week_before_it(tmp_path: Path) -> None:
    store = _ready(tmp_path)
    assert store._make(made.SEASON, 1, [], []) is None


def test_the_limits() -> None:
    assert store_module.WAIT_SECONDS == 10.0
    assert store_module.READ_SECONDS == 20.0
    assert store_module.RETRY_SECONDS == 600.0


@pytest.mark.parametrize(("days_before", "used"), [(8, True), (9, False), (0, False)])
def test_a_rank_list_is_at_most_8_days_old(tmp_path: Path, days_before: int, used: bool) -> None:
    schedule = files.read_schedule(made.install_all(tmp_path), made.SEASON)
    files.keep_ids(tmp_path, made.SEASON, made.id_rows())
    day = made.wednesday(W).date() - timedelta(days=days_before)
    files.keep_ranks(tmp_path, made.SEASON, made.rank_rows(day, "wp", "/x/ppr-rb.php"))
    assert bool(files.read_ranks(tmp_path, made.SEASON, schedule, W).weekly) is used


@pytest.mark.parametrize(("listed", "used"), [(60, False), (61, True)])
def test_a_rank_list_needs_more_than_60_players(tmp_path: Path, listed: int, used: bool) -> None:
    schedule = files.read_schedule(made.install_all(tmp_path), made.SEASON)
    files.keep_ids(tmp_path, made.SEASON, made.id_rows())
    friday = made.wednesday(W).date() - timedelta(days=5)
    rows = made.rank_rows(friday, "wp", "/x/ppr-rb.php")[:listed]
    files.keep_ranks(tmp_path, made.SEASON, rows)
    assert bool(files.read_ranks(tmp_path, made.SEASON, schedule, W).weekly) is used


def test_the_newest_40_dates_are_kept_and_a_players_best_rank_counts(tmp_path: Path) -> None:
    row = made.rank_rows(date(made.SEASON, 9, 1), "wp", "/x/ppr-rb.php")[0]
    days = [date(made.SEASON, 9, 1) + timedelta(days=n) for n in range(41)]
    rows = [row | {"scrape_date": d.isoformat(), "ecr": ecr} for d in days for ecr in "937"]
    files.keep_ranks(tmp_path, made.SEASON, rows)
    held = files.read_copy(files.ranks_path(tmp_path, made.SEASON))["wk"]
    assert list(held) == [d.isoformat() for d in days[1:]]
    assert held[days[-1].isoformat()][row["id"]][1] == 3.0


def test_a_copy_of_exactly_the_size_cap_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "x.json"
    files.write_copy(path, {"a": 1})
    monkeypatch.setattr(files, "MAX_COPY_BYTES", path.stat().st_size)
    assert files.read_copy(path) == {"a": 1}
    monkeypatch.setattr(files, "MAX_COPY_BYTES", path.stat().st_size - 1)
    assert files.read_copy(path) == {}
