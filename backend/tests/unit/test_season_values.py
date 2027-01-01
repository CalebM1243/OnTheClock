"""Steals and busts of a season (issue #2183): hand-worked small cases, and the route."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.api.season_values import which_season
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.report.season_values import season_values, tally_season
from ontheclock.transactions.draft import slot_curve
from tests.conftest import FakeSleeperAPI


def _row(
    pid: str, position: str, stats: dict[str, float], team: str = "KC", **more: Any
) -> dict[str, Any]:
    name = {"first_name": "Made", "last_name": pid}
    return {
        "player_id": pid,
        "stats": stats,
        "team": team,
        "player": {**name, "position": position, "team": team, **more},
    }


def _listed(pid: str, position: str, adp: float) -> dict[str, Any]:
    return _row(pid, position, {"adp_ppr": adp, "adp_half_ppr": adp, "adp_std": adp})


def _week(pid: str, position: str, points: float, team: str = "KC") -> dict[str, Any]:
    stats = {"pts_ppr": points, "pts_half_ppr": points - 1, "pts_std": points - 2, "gp": 1.0}
    return _row(pid, position, stats, team)


def _rows(raw: list[dict[str, Any]]) -> list[SleeperStatRow]:
    return [SleeperStatRow.model_validate(row) for row in raw]


def _season(listed: list[dict[str, Any]], weeks: list[list[dict[str, Any]]]):  # type: ignore[no-untyped-def]
    return tally_season(_rows(listed), [_rows(week) for week in weeks])


def _backs(points: list[float]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Running backs picked in the order given, each scoring these in one week."""
    listed = [_listed(f"rb{n}", "RB", n + 1) for n in range(len(points))]
    return listed, [_week(f"rb{n}", "RB", p) for n, p in enumerate(points)]


def test_over_is_what_he_gave_less_the_line_at_his_pick() -> None:
    listed, week = _backs([100.0, 90.0, 80.0, 70.0, 60.0, 50.0])
    values = season_values(_season(listed, [week]), "ppr", 4)
    # Four teams start ten backs: six can't fill them, so nobody is a free player.
    assert [v.gave for v in values] == [100.0, 90.0, 80.0, 70.0, 60.0, 50.0]
    curve = dict(slot_curve([(n + 1, v.gave) for n, v in enumerate(values)], 4, 6))
    assert [v.over for v in values] == [
        round(v.gave - curve[i + 1], 1) for i, v in enumerate(values)
    ]
    assert all(v.over == pytest.approx(0.0) for v in values)  # a straight line fits exactly
    assert [(v.picked_rank, v.finished_rank, v.round) for v in values][:2] == [(1, 1, 1), (2, 2, 1)]


def test_a_free_player_sets_what_gave_counts_from_and_nobody_goes_below_zero() -> None:
    # A quarterback, a kicker and a defense: with four teams the fifth best is free.
    listed = [_listed(f"qb{n}", "QB", n + 1) for n in range(6)]
    listed += [_listed("k0", "K", 7), _listed("KC", "DEF", 8)]
    week = [_week(f"qb{n}", "QB", 30.0 - n) for n in range(6)]
    week += [_week("k0", "K", 9.0), _week("KC", "DEF", 7.0)]
    values = {v.player_id: v for v in season_values(_season(listed, [week]), "ppr", 4)}
    assert [values[f"qb{n}"].gave for n in range(6)] == [4.0, 3.0, 2.0, 1.0, 0.0, 0.0]
    assert values["k0"].gave == 9.0
    assert values["KC"].position == "DEF"


def test_each_scoring_and_league_size_reads_its_own_columns() -> None:
    listed, week = _backs([20.0, 10.0])
    season = _season(listed, [week, week])
    assert [v.points for v in season_values(season, "ppr", 8)] == [40.0, 20.0]
    assert [v.points for v in season_values(season, "half", 8)] == [38.0, 18.0]
    assert [v.points for v in season_values(season, "std", 14)] == [36.0, 16.0]


def test_nobodys_pick_stands_with_the_best_who_were_not_taken() -> None:
    listed, week = _backs([20.0])
    week.append(_week("free", "WR", 50.0))
    week.append(_week("idle", "WR", 0.0))
    values = season_values(_season(listed, [week]), "ppr", 4)
    assert [v.player_id for v in values] == ["rb0", "free"]
    free = values[1]
    assert (free.pick, free.round, free.picked_rank) == (None, None, None)
    assert free.over == pytest.approx(50.0 - 20.0)


def test_games_missed_leave_out_the_bye() -> None:
    listed, week = _backs([10.0, 10.0])
    bye: list[dict[str, Any]] = []
    second = [week[0]]  # rb1 sits out while his team plays
    values = {v.player_id: v for v in season_values(_season(listed, [week, bye, second]), "ppr", 8)}
    assert (values["rb0"].missed, values["rb1"].missed) == (0, 1)


def test_a_rookie_counts_as_anybody_and_no_week_gives_nothing() -> None:
    listed = [_row("new", "WR", {"adp_ppr": 3.0}, years_exp=0)]
    played = _season(listed, [[_week("new", "WR", 5)]])
    assert [v.player_id for v in season_values(played, "ppr", 12)]
    assert season_values(_season(listed, []), "ppr", 12) == []


@pytest.mark.parametrize(
    ("state", "shown"),
    [
        ({"season": "2026", "season_type": "regular", "week": 16}, (2026, 15)),
        ({"season": "2026", "season_type": "regular", "week": 18}, (2026, 17)),
        ({"season": "2026", "season_type": "post", "week": 1}, (2026, 17)),
        ({"season": "2026", "season_type": "off", "season_has_scores": True}, (2026, 17)),
        # August, and the first weeks of the next season: still the one before.
        ({"season": "2027", "season_type": "pre", "week": 2}, (2026, 17)),
        ({"season": "2027", "season_type": "regular", "week": 4}, (2026, 17)),
        ({"season": "2027", "season_type": "regular", "week": 5}, (2027, 4)),
    ],
)
def test_the_season_shown(state: dict[str, Any], shown: tuple[int, int]) -> None:
    assert which_season(state) == shown


def test_the_route_reads_each_week_once(fake_sleeper: FakeSleeperAPI) -> None:
    listed, week = _backs([20.0, 10.0])
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(200, json=listed if "/projections/" in request.url.path else week)

    fake_sleeper.router.get(url__regex=r"https://api\.sleeper\.com/(projections|stats)/.*").mock(
        side_effect=answer
    )
    fake_sleeper.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 6}
    with TestClient(create_app(Settings(environment="test"))) as api:
        first = api.get("/api/v1/season-values", params={"teams": 10})
        assert first.status_code == 200, first.text
        again = api.get("/api/v1/season-values", params={"scoring": "std", "teams": 8})
        assert again.status_code == 200
    body = first.json()
    assert (body["season"], body["weeks"], body["teams"]) == ("2026", 5, 10)
    assert [p["playerId"] for p in body["players"]] == ["rb0", "rb1"]
    assert sorted(asked) == sorted(
        ["/projections/nfl/2026", *(f"/stats/nfl/2026/{n}" for n in range(1, 6))]
    )


def test_the_route_says_so_when_sleeper_cant_be_read(fake_sleeper: FakeSleeperAPI) -> None:
    with TestClient(create_app(Settings(environment="test"))) as api:
        assert api.get("/api/v1/season-values").status_code == 503
