"""The League pages check against real Sleeper leagues (tests/sleeper_live/leagues.py),
run here on a made-up Sleeper: it passes on good answers, fails on broken ones, and
nothing that came from Sleeper reaches the log."""

from __future__ import annotations

import asyncio
import logging
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from ontheclock.adapters.sleeper.weeks import NO_MATCHUPS
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.rivalry import service as rivalry_service
from tests.sleeper_live import fake_leagues, leagues
from tests.sleeper_live.fake_leagues import LEAGUES, WEEK, user_id

Handler = Callable[[httpx.Request], httpx.Response]


def _run(handler: Handler = fake_leagues.handle, breakage: str = "") -> leagues.Report:
    transport = httpx.MockTransport(handler)
    return asyncio.run(leagues.run(transport, breakage=breakage, paced=False))


def _changed(path_end: str, change: Callable[[Any], Any]) -> Handler:
    """The made-up Sleeper with one kind of answer changed."""

    def handle(request: httpx.Request) -> httpx.Response:
        response = fake_leagues.handle(request)
        if request.url.path.endswith(path_end):
            return httpx.Response(200, json=change(response.json()))
        return response

    return handle


def _assert_private(text: str) -> None:
    low = text.lower()
    assert "zzsecret" not in low
    for secret in (*LEAGUES, *(user_id(n) for n in range(1, 9))):
        assert secret not in low


@pytest.mark.rule
def test_good_answers_pass_on_every_league_route() -> None:
    report = _run()
    assert report.problems == []
    routes = leagues.league_routes(create_app(Settings(environment="test")).openapi())
    assert {"waivers", "lineup", "trade-league", "trade-analysis"} <= {r[0] for r in routes}
    assert report.tried == {"L1": len(routes), "L2": len(routes)}
    assert report.passed == report.tried
    assert report.kinds["L1"] == ("standard", "faab", "injured reserve", "team defense")
    assert report.kinds["L2"] == ("superflex", "waiver order", "team defense")
    assert "Kinds not found: median game, guillotine." in report.text()
    assert report.text().endswith("result: ok")
    assert 0 < report.calls <= leagues.MAX_CALLS
    _assert_private(report.text())


@pytest.mark.parametrize(
    ("breakage", "line"),
    [
        ("field", "run [-] missing-field: rosters.players"),
        ("stats", "run [-] weekly-stats-empty: week 1"),
        ("week", f"L1 [state] wrong-week: week {WEEK - 3}, the league has scored week 8"),
    ],
)
def test_each_injected_fault_fails_with_a_clear_line(breakage: str, line: str) -> None:
    report = _run(breakage=breakage)
    assert line in report.problems
    assert f"FAIL {line}" in report.text()
    assert report.text().endswith("result: failed")
    _assert_private(report.text())


def test_names_and_ids_cannot_reach_the_log(
    capfd: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    def chatty(request: httpx.Request) -> httpx.Response:
        secret = f"Zzsecret {user_id(1)} {request.url}"
        print(secret)
        print(secret, file=sys.stderr)
        logging.getLogger("ontheclock.anything").error(secret)
        if "/rosters" in request.url.path:
            raise RuntimeError(secret)
        return fake_leagues.handle(request)

    report = _run(chatty)
    assert report.problems
    _assert_private(report.text())
    out, err = capfd.readouterr()
    _assert_private(out + err + caplog.text)


def test_a_broken_check_says_only_what_kind_of_error() -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        raise RuntimeError("Zzsecret")

    report = _run(broken)
    assert report.problems[0].startswith("run [-] check-broke: RuntimeError in leagues.py")
    _assert_private(report.text())


def test_a_line_with_a_long_number_is_withheld() -> None:
    report = leagues.Report()
    report.problem("status", league="L1", route="power", detail=user_id(3))
    assert report.problems == ["L1 [power] status: (withheld)"]


def test_slot_and_setting_names_are_logged_only_when_they_look_like_sleepers() -> None:
    def odd(league: dict[str, Any]) -> dict[str, Any]:
        league["roster_positions"] += ["MEGA_FLEX", "Zzsecret Slot"]
        league["settings"] |= {"zz_new_setting": 1, "Zzsecret Key": 1}
        return league

    found = leagues.League(LEAGUES[0], user_id(1), (), odd(fake_leagues.league(LEAGUES[0])))
    report = leagues.Report()
    leagues.check_names(report, [found])
    assert sorted(report.problems) == [
        "L1 [-] unknown-slot: (unreadable)",
        "L1 [-] unknown-slot: MEGA_FLEX",
    ]
    assert "run [-] settings nothing of ours names: zz_new_setting" in report.notes
    _assert_private(report.text())


@pytest.mark.parametrize(
    "state",
    [
        {"season_type": "off", "season": "2027", "week": 0},
        {"season_type": "regular", "season": "2026", "week": 18},
        {"season_type": "post", "season": "2026", "week": 1},
    ],
)
def test_between_seasons_it_ends_green_with_no_season(state: dict[str, Any]) -> None:
    report = _run(_changed("/state/nfl", lambda _: state))
    assert report.problems == []
    assert report.text() == "no season: nothing to check"
    assert report.calls == 1


def test_main_writes_the_table_and_fails_on_a_fault(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    async def fake_run(*_: object, breakage: str, **__: object) -> leagues.Report:
        report = leagues.Report()
        if breakage:
            report.problem("missing-field", detail=breakage)
        return report

    summary = tmp_path / "summary.md"
    monkeypatch.setattr(leagues, "run", fake_run)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert leagues.main() == 0
    monkeypatch.setenv("OTC_SLEEPER_BREAK", "field")
    assert leagues.main() == 1
    assert "FAIL run [-] missing-field: field" in capsys.readouterr().out
    assert "## Sleeper League pages" in summary.read_text()
    monkeypatch.setenv("OTC_SLEEPER_BREAK", "nonsense")
    with pytest.raises(SystemExit):
        leagues.main()


def test_calls_stop_at_the_budget_and_each_address_is_read_once() -> None:
    async def go() -> None:
        recorder = leagues.Recorder(fake_leagues.sleeper(), cap=1)
        async with httpx.AsyncClient(transport=recorder) as client:
            await client.get(f"{leagues.API}/state/nfl?_=1")
            await client.get(f"{leagues.API}/state/nfl?_=2")
            assert recorder.calls == 1
            with pytest.raises(leagues.CallBudgetError):
                await client.get(f"{leagues.API}/league/{LEAGUES[0]}")
            with pytest.raises(leagues.CallBudgetError):
                await client.post(f"{leagues.API}/state/nfl")

    asyncio.run(go())


def test_the_leagues_picked_cover_the_most_kinds() -> None:
    def found(name: str, *kinds: str) -> leagues.League:
        return leagues.League(name, "1", kinds, {})

    candidates = [found("1", "standard"), found("2", "standard"), found("3", "guillotine")]
    assert [c.league_id for c in leagues.pick(candidates, 2)] == ["1", "3"]


def _context(**changes: Any) -> leagues.Context:
    rosters = fake_leagues.rosters(LEAGUES[0])
    league = leagues.League(LEAGUES[0], user_id(1), (), fake_leagues.league(LEAGUES[0]))
    values: dict[str, Any] = {
        "report": leagues.Report(),
        "tally": leagues.Tally(),
        "label": "L1",
        "league": league,
        "week": WEEK,
        "playing": frozenset(fake_leagues.NFL),
        "rosters": rosters,
    }
    return leagues.Context(**(values | changes))


def test_an_add_that_is_taken_and_a_drop_that_is_not_ours_fail() -> None:
    context = _context()
    taken, theirs = fake_leagues.roster_of(1)[:2]
    context.waivers(
        {
            "week": WEEK,
            "starters": [theirs],
            "moves": [{"add": {"playerId": taken}, "drop": {"playerId": theirs}}],
        }
    )
    assert context.report.problems == [
        "L1 [waivers] unknown-starter: 1",
        "L1 [waivers] add-not-free: 1",
        "L1 [waivers] drop-not-on-roster: 1",
    ]


def test_too_many_healthy_starters_without_points_fail() -> None:
    context = _context()
    zero = {"team": "KC", "projected": 0.0, "name": "a", "playerId": "b", "position": "RB"}
    seats = [{"player": zero}] * 8
    context.lineup({"week": WEEK, "best": seats, "pointsBest": 1.0})
    context.tally.check(context.report)
    assert context.report.problems == ["run [-] points-missing: this week, lineup: 0 of 8"]


def test_an_answer_the_check_cannot_read_names_only_the_kind_of_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def explode(*_: object) -> None:
        raise RuntimeError(f"Zzsecret {user_id(1)}")

    monkeypatch.setattr(leagues.Context, "power", explode)
    report = _run()
    assert any(p.startswith("L1 [power] unreadable-answer: RuntimeError") for p in report.problems)
    _assert_private(report.text())


def test_a_wrong_record_says_which_weeks_add_up() -> None:
    off = _changed("/rosters", lambda rosters: [
        {**r, "settings": {**r["settings"], "wins": r["settings"]["wins"] + 1}} for r in rosters
    ])  # fmt: skip
    report = _run(off)
    assert "L1 [transactions] records-differ: 8 of 8 teams" in report.problems
    (note,) = [n for n in report.notes if n.startswith("L1 [transactions] records:")]
    assert "ours weeks 1-8 (8), median no" in note
    assert "matchup points of weeks 1-8 give Sleeper's total for 8 teams" in note
    _assert_private(report.text())


def test_a_team_with_no_players_is_not_the_one_looked_at() -> None:
    rosters = fake_leagues.rosters(LEAGUES[0])
    rosters[0]["players"] = None
    league = leagues.League(LEAGUES[0], user_id(1), (), {})
    assert leagues.with_players(league, rosters).user_id == user_id(2)
    assert leagues.with_players(league, []).user_id == user_id(1)


def test_a_guillotine_league_says_which_fields_it_has() -> None:
    raw = fake_leagues.league(LEAGUES[0])
    raw["settings"] |= {"type": 3, "last_chopped_leg": 8}
    rosters = fake_leagues.rosters(LEAGUES[0])
    rosters[0] |= {"players": None}
    rosters[0]["settings"]["eliminated"] = 8
    report = leagues.Report()
    leagues.note_guillotine(report, "L1", leagues.League(LEAGUES[0], user_id(1), (), raw), rosters)
    (note,) = report.notes
    assert "type 3, last_chopped_leg 8, last_scored_leg 8; eliminated set on 1 of 8" in note
    assert "(weeks 8-8, 1 different); 1 teams have no players" in note
    assert "eliminated" in note.split("roster settings: ")[1]
    _assert_private(report.text())


def test_totals_sleepers_own_matchups_never_add_up_to_are_a_note_not_a_failure() -> None:
    # One more game in the standings than was scored, so the Luck tab keeps its own
    # table (where the counts match it shows the standings' numbers, #647).
    def more(r: dict[str, Any]) -> dict[str, Any]:
        settings = r["settings"]
        fpts = settings["fpts"] + 6 + r["roster_id"]
        return {**r, "settings": {**settings, "fpts": fpts, "wins": settings["wins"] + 1}}

    off = _changed("/rosters", lambda rosters: [more(r) for r in rosters])
    report = _run(off)
    assert report.problems == []
    assert "L1 [transactions] points-differ: 8 of 8 teams" in report.notes
    assert report.text().endswith("result: ok")


def _scored(context: leagues.Context, weeks: int) -> None:
    context.scores = {
        week: {m["roster_id"]: m["points"] for m in fake_leagues.matchups(week)}
        for week in range(1, weeks + 1)
    }


def _off(context: leagues.Context, teams: int) -> None:
    """Sleeper's season total off by 50 for the first ``teams`` teams."""
    for roster in context.rosters[:teams]:
        roster["settings"]["fpts"] += 50


@pytest.mark.parametrize(
    ("weeks_read", "teams_off", "ours"),
    [
        (WEEK - 1, 8, False),  # no run of weeks gives the totals: Sleeper's own numbers
        (WEEK - 2, 8, True),  # a scored week wasn't read: we can't say that
        (WEEK - 1, 4, True),  # the weeks add up for exactly half the teams
        (WEEK - 1, 5, False),  # for fewer than half
        (0, 8, True),
    ],
)
def test_when_a_difference_is_laid_on_our_table(
    weeks_read: int, teams_off: int, ours: bool
) -> None:
    context = _context()
    _scored(context, weeks_read)
    _off(context, teams_off)
    assert context.explain_differences(range(1, weeks_read + 1), median=False) is ours


def test_a_league_with_no_scored_week_said_keeps_a_difference_a_failure() -> None:
    context = _context()
    context.league.raw["settings"].pop("last_scored_leg")
    _scored(context, WEEK - 1)
    _off(context, 8)
    assert context.explain_differences(range(1, WEEK), median=False) is True


def test_a_trade_idea_with_a_player_the_team_does_not_have_fails() -> None:
    context = _context()
    mine, theirs = fake_leagues.roster_of(0)[0], fake_leagues.roster_of(1)[0]
    good = {"teamId": "2", "gives": [{"playerId": mine}], "gets": [{"playerId": theirs}]}
    context.trade_ideas({"week": WEEK, "ideas": [good]})
    assert context.report.problems == []
    bad = {"teamId": "2", "gives": [{"playerId": theirs}], "gets": [{"playerId": mine}]}
    context.trade_ideas({"week": WEEK, "ideas": [bad]})
    assert context.report.problems == ["L1 [trade-ideas] players-differ: 1"]


def test_standings_the_weekly_scores_disagree_with_are_what_the_luck_tab_shows() -> None:
    off = _changed("/rosters", lambda rosters: [
        {**r, "settings": {**r["settings"], "fpts": r["settings"]["fpts"] + 20}} for r in rosters
    ])  # fmt: skip
    report = _run(off)
    assert report.problems == []
    assert not [n for n in report.notes if "differ" in n]


# ---------------------------------------------------------- leagues whose season is over


def _over(*ids: str, week: int | None = None, plays_on: bool = False) -> Handler:
    """The made-up Sleeper in which the leagues ``ids`` ended their season in week 8 (the
    playoffs start in week 7, four teams) but Sleeper still says ``post_season``; the
    server answers 409 for them. ``plays_on``: they still play, yet answer 409 on waivers."""

    def change(value: Any) -> Any:
        if isinstance(value, list):
            return [change(v) for v in value]
        if isinstance(value, dict) and str(value.get("league_id")) in ids:
            settings = {**value["settings"], "playoff_week_start": 7, "playoff_teams": 4}
            return {**value, "status": "post_season", "settings": settings}
        if isinstance(value, dict) and week is not None and value.get("season_type"):
            return {**value, "week": week}
        return value

    def handle(request: httpx.Request) -> httpx.Response:
        response = fake_leagues.handle(request)
        if response.status_code == 200 and not plays_on:
            return httpx.Response(200, json=change(response.json()))
        return response

    return handle


def test_a_league_whose_season_is_over_is_not_picked_and_the_run_is_ok() -> None:
    report = _run(_over(LEAGUES[0]))
    assert report.problems == []
    assert set(report.tried) == {"L1"}  # the other league (it still plays) is the one checked
    assert report.passed == report.tried


def test_a_league_that_is_picked_and_answers_409_still_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If the check thought the league still plays while the server says it is over, the
    409 is a failure, as it was: only a finished league is left out."""
    monkeypatch.setattr(leagues, "finished", lambda *_: False)
    report = _run(_over(LEAGUES[0]))
    assert any("[waivers]" in line and "409" in line for line in report.problems)


def _unpaired(rows: Any) -> Any:
    """As Sleeper answers for a guillotine league: every team alone in its own matchup."""
    return [{**row, "matchup_id": row["roster_id"]} for row in rows]


def test_history_and_records_may_refuse_a_league_whose_teams_never_play_each_other() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        response = fake_leagues.handle(request)
        if f"/league/{LEAGUES[0]}/matchups/" in request.url.path:
            return httpx.Response(200, json=_unpaired(response.json()))
        return response

    report = _run(handle)
    assert not [p for p in report.problems if "[history]" in p or "[records]" in p]
    assert "L1 [history] no-matchups: 409" in report.notes
    assert "L1 [records] no-matchups: 409" in report.notes
    assert not [n for n in report.notes if n.startswith("L2 [history]")]


@pytest.mark.parametrize("median", [0, 1])
def test_every_league_route_reads_a_league_with_no_games(median: int) -> None:
    """Points only, and median only: each team alone in a matchup of its own."""

    def handle(request: httpx.Request) -> httpx.Response:
        response = fake_leagues.handle(request)
        path = request.url.path
        if f"/league/{LEAGUES[0]}/matchups/" in path:
            return httpx.Response(200, json=_unpaired(response.json()))
        if path.endswith(f"/league/{LEAGUES[0]}"):
            found = response.json()
            settings = {**found["settings"], "league_average_match": median}
            return httpx.Response(200, json={**found, "settings": settings})
        return response

    report = _run(handle)
    assert [p for p in report.problems if p.startswith("L1")] == []
    refused = {n.split()[1] for n in report.notes if n.startswith("L1") and "409" in n}
    assert {"[rivalries]", "[history]", "[records]", "[playoff-odds]"} <= refused


def test_a_refusal_the_weeks_do_not_bear_out_still_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    async def never(*_: object, **__: object) -> object:
        raise rivalry_service.RivalriesNotReadyError(f"{NO_MATCHUPS}, so no.")

    monkeypatch.setattr(rivalry_service.RivalryService, "report", never)
    report = _run()
    assert "L1 [history] status: 409" in report.problems
    assert "L1 [records] status: 409" in report.problems


def test_a_league_without_playoffs_or_a_guillotine_league_is_still_picked_in_week_17() -> None:
    base = fake_leagues.league(LEAGUES[0])
    none = {**base, "settings": {**base["settings"], "playoff_week_start": 0}}
    chop = {**base, "settings": {**base["settings"], "type": 3, "playoff_week_start": 7}}
    late = {**base, "settings": {**base["settings"], "playoff_week_start": 7, "playoff_teams": 4}}
    assert leagues.usable(none, fake_leagues.SEASON, 17)
    assert leagues.usable(chop, fake_leagues.SEASON, 17)
    assert not leagues.usable(late, fake_leagues.SEASON, 17)
    assert leagues.usable(late, fake_leagues.SEASON, None)


def test_with_every_league_over_it_is_a_pass_from_week_17_and_a_fault_before() -> None:
    both = _over(*LEAGUES, week=17)
    report = _run(both)
    assert report.problems == []
    assert any("no-league-still-playing" in line for line in report.notes)
    early = _run(_over(*LEAGUES, week=9))
    assert early.problems == ["run [-] no-leagues-found"]
