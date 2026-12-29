"""What each player was given to do, on All players (issue #2080): the sums against the
player view's weeks, what the stats don't say, a change of clubs, the weeks asked for and
every sort."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, get_args

import httpx
import pytest

from ontheclock.domain.enums import Position
from ontheclock.waivers.player_list import UseSort
from ontheclock.waivers.use_totals import USE_NAMES, Use, use_of, use_totals
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import install
from tests.unit.test_api_player_list import EXTRA, _every, _list, _named
from tests.unit.test_api_player_view import (
    ESPN,
    STATS,
    _api,
    _espn_body,
    _espn_player,
    _Players,
    _view,
)


def _line(snaps: float, team: float = 60.0, **more: float) -> dict[str, float]:
    return {"off_snp": snaps, "tm_off_snp": team, **more}


def test_the_uses_named_are_the_sorts_offered() -> None:
    assert get_args(UseSort) == USE_NAMES


def test_counts_are_summed_and_the_share_weighs_each_game_by_its_snaps() -> None:
    lines = {
        1: _line(10, 40, rec_tgt=3, rec=2, rec_yd=20, rec_rz_tgt=1, rec_td=1),
        # Traded: the other club ran twice as many plays that week.
        2: _line(60, 80, rush_att=5, rush_yd=-4, rush_rz_att=2),
    }
    found = use_of(lines, Position.WR)
    assert found == Use(
        snaps=58,  # 70 of 120, not the mean of 25% and 75%
        touches=7,
        targets=3,
        carries=5,
        near_goal=3,
        catches=2,
        yards=16,
        touchdowns=1,
    )


def test_what_no_row_says_is_none_not_nought() -> None:
    found = use_of({1: {"rec_tgt": 4.0}}, Position.TE)
    assert found == Use(targets=4)
    assert (found.touches, found.snaps, found.yards) == (None, None, None)


def test_a_bad_number_is_left_out() -> None:
    found = use_of({1: _line(30, rec_tgt=float("nan"), rec_yd=float("inf"), rec=1)}, Position.WR)
    assert found == Use(snaps=50, catches=1, touches=1)


def test_a_quarterback_has_his_passing_and_no_snaps_or_targets() -> None:
    line = _line(60, pass_att=30, pass_yd=250, pass_td=2, pass_int=1, rush_att=3, rush_yd=12)
    found = use_of({1: line, 2: line}, Position.QB)
    assert found == Use(
        passes=60,
        pass_yards=500,
        pass_touchdowns=4,
        interceptions=2,
        carries=6,
        touches=6,
        yards=24,
    )


@pytest.mark.parametrize("position", [Position.K, Position.DEF, None])
def test_no_use_for_a_kicker_a_defense_or_nobody_rated(position: Position | None) -> None:
    assert use_of({1: _line(30, rec_tgt=2)}, position) is None


def test_no_use_without_a_game_on_offense() -> None:
    assert use_of({1: _line(0)}, Position.RB) is None


def test_only_the_weeks_asked_for_and_the_players_asked_for_are_summed() -> None:
    def row(pid: str, targets: float) -> Any:
        return SimpleNamespace(player_id=pid, keys=("rec_tgt",), values=(targets,))

    weeks = [[row("a", 1), row("a", 9), row("b", 5)], [row("a", 2)], []]
    both = use_totals(weeks, 1, {"a": Position.WR})
    assert both == {"a": Use(targets=3)}  # his first row of a week, and nobody else
    assert use_totals(weeks, 2, {"a": Position.WR}) == {"a": Use(targets=2)}
    assert use_totals(weeks, 3, {"a": Position.WR}) == {}
    assert use_totals(weeks, -4, {"a": Position.WR}) == both


# -------------------------------------------------------------------------- the API


def _row(pid: str, pos: str, team: str, **stats: float) -> dict[str, Any]:
    return {
        "player_id": pid,
        "team": team,
        "stats": {"rec": 0.0, "pts_std": 0.0, "gms_active": 1.0, **stats},
        "player": {"position": pos, "team": team},
    }


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    """Ten weeks: ``fa`` is busier each week, has week 5 off and moves to BUF in week 8;
    ``q1`` throws; ``theirs`` has a row that only says snaps; then many level receivers."""
    install(fake_sleeper)

    def answer(request: httpx.Request) -> httpx.Response:
        week = int(request.url.path.rsplit("/", 1)[1])
        club = "KC" if week < 8 else "BUF"
        rows = [_row("theirs", "RB", "BUF", off_snp=20, tm_off_snp=60)]
        if week != 5:
            rows.append(
                _row(
                    "fa", "RB", club, off_snp=week, tm_off_snp=50, rec_tgt=week,
                    rush_att=2, rec=1, rush_yd=10, rec_yd=week, rush_td=1,
                )
            )  # fmt: skip
            rows.append(_row("q1", "QB", "KC", off_snp=60, pass_att=30, pass_yd=200, pass_td=1))
        rows += [
            _row(f"x{n:03}", "WR", "LV", off_snp=30, tm_off_snp=60, rec_tgt=n % 7)
            for n in range(EXTRA)
        ]
        return httpx.Response(200, json=rows)

    fake_sleeper.router.get(url__regex=STATS).mock(side_effect=answer)
    return fake_sleeper


def test_points_as_before_carry_no_use(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert {p["use"] for p in _list(api)["players"]} == {None}


@pytest.mark.parametrize(("over", "first"), [("season", 1), ("4", 7), ("1", 10)])
def test_the_sums_are_the_player_views_weeks(league: FakeSleeperAPI, over: str, first: int) -> None:
    with _api() as api:
        _named(api)
        listed = {p["playerId"]: p for p in _every(api, show="use", over=over)}
        for pid in ("fa", "q1", "theirs", "x003"):
            weeks = [w for w in _view(api, pid)["usage"] if w["week"] >= first]
            use = listed[pid]["use"]
            for theirs, ours in (
                ("targets", "targets"),
                ("carries", "carries"),
                ("nearGoal", "nearGoal"),
                ("passes", "passes"),
            ):
                known = [w[theirs] for w in weeks if w.get(theirs) is not None]
                assert use[ours] == (sum(known) if known else None), (pid, ours)


def test_the_share_is_his_snaps_over_the_teams(league: FakeSleeperAPI) -> None:
    with _api() as api:
        rows = {p["playerId"]: p for p in _every(api, show="use")}
    assert rows["fa"]["use"]["snaps"] == round(100 * (55 - 5) / (9 * 50))
    assert rows["theirs"]["use"]["snaps"] == 33
    assert rows["theirs"]["use"]["targets"] is None


@pytest.mark.parametrize("sort", get_args(UseSort))
def test_each_column_sorts_everyone_and_the_unknown_last(league: FakeSleeperAPI, sort: str) -> None:
    head, *rest = sort.split("_")
    key = head + "".join(part.title() for part in rest)
    with _api() as api:
        _named(api)
        found = _every(api, show="use", sort=sort)
        first_page = _list(api, show="use", sort=sort)["players"]
    figures = [None if p["use"] is None else p["use"][key] for p in found]
    known = [f for f in figures if f is not None]
    assert figures == sorted(known, reverse=True) + [None] * (len(figures) - len(known))
    assert first_page == found[:50]
    ids = [p["playerId"] for p in found]
    assert len(ids) == len(set(ids))
    level = [(f, p["name"].casefold()) for f, p in zip(figures, found, strict=True)]
    assert level == sorted(level, key=lambda x: (x[0] is None, -(x[0] or 0), x[1]))


def test_a_sort_by_use_works_without_showing_it(league: FakeSleeperAPI) -> None:
    with _api() as api:
        found = _list(api, sort="targets")["players"]
    assert found[0]["playerId"] == "fa"
    assert found[0]["use"] is None


def test_an_espn_league_has_the_same_columns(league: FakeSleeperAPI) -> None:
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        body = _espn_body(players=[_espn_player(8, 20)])
        assert api.post(f"{ESPN}/waivers", json=body).status_code == 200
        (row,) = api.get(f"{ESPN}/players", params={"show": "use"}).json()["players"]
        weeks = api.get(f"{ESPN}/players/8").json()["usage"]
    assert row["use"]["carries"] == (sum(w.get("carries") or 0 for w in weeks) or None)


@pytest.mark.parametrize("query", [{"show": "every"}, {"sort": "snap"}])
def test_a_bad_question_is_refused(league: FakeSleeperAPI, query: dict[str, Any]) -> None:
    with _api() as api:
        _list(api, 422, **query)
