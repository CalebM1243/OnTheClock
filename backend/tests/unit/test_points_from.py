"""What a week's points are made of: the parts, their words, and the two routes."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from ontheclock.waivers.points_from import OTHER, Part, points_from
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import ROUTE, install
from tests.unit.test_api_player_view import (
    ESPN,
    STATS,
    USER,
    _api,
    _espn_body,
    _Players,
    _weeks,
)

TABLE = {
    "pass_yd": 0.04,
    "pass_td": 4.0,
    "pass_int": -2.0,
    "pass_2pt": 2.0,
    "rush_yd": 0.1,
    "rec": 0.5,
    "bonus_rec_te": 0.5,
    "rec_yd": 0.1,
    "rec_td": 6.0,
    "bonus_rec_yd_100": 3.0,
    "rec_40p": 1.0,
    "fum_lost": -2.0,
    "fgm_30_39": 3.0,
    "xpm": 1.0,
    "pts_allow_7_13": 4.0,
    "yds_allow_300_349": -1.0,
    "sack": 1.0,
    "idp_tkl_solo": 1.0,
}


@pytest.mark.parametrize(
    ("stats", "parts"),
    [
        (  # a quarterback, with two-point tries and a minus
            {"pass_yd": 263.0, "pass_td": 1.0, "pass_int": 1.0, "pass_2pt": 1.0},
            [
                ("263 passing yards", 10.52),
                ("1 passing touchdown", 4.0),
                ("1 two-point pass", 2.0),
                ("1 interception lost", -2.0),
            ],
        ),
        (  # a tight end: half catches, his bonus, a long one, a hundred yards
            {
                "rec": 6.0,
                "bonus_rec_te": 6.0,
                "rec_yd": 104.0,
                "rec_40p": 1.0,
                "bonus_rec_yd_100": 1.0,
                "fum_lost": 2.0,
            },
            [
                ("6 catches", 3.0),
                ("104 receiving yards", 10.4),
                ("6 tight end catch bonuses", 3.0),
                ("2 fumbles lost", -4.0),
                ("1 catch of 40 yards or more", 1.0),
                ("100-yard receiving bonus", 3.0),
            ],
        ),
        (  # a kicker
            {"fgm_30_39": 2.0, "xpm": 3.0},
            [("2 field goals, 30-39 yards", 6.0), ("3 extra points", 3.0)],
        ),
        (  # a defense: by steps
            {
                "pts_allow": 13.0,
                "pts_allow_7_13": 1.0,
                "yds_allow": 320.0,
                "yds_allow_300_349": 1.0,
                "sack": 3.0,
            },
            [("3 sacks", 3.0), ("Allowed 13 points", 4.0), ("Allowed 320 yards", -1.0)],
        ),
        (  # a defender
            {"idp_tkl_solo": 1.0},
            [("1 solo tackle", 1.0)],
        ),
        ({"rush_yd": 0.0, "gms_active": 1.0}, []),
    ],
)
def test_each_stat_the_league_pays_for(
    stats: dict[str, float], parts: list[tuple[str, float]]
) -> None:
    found = points_from(stats, TABLE)
    assert sorted((p.what, p.points) for p in found) == sorted(parts)


def test_what_has_no_words_goes_in_one_line_at_the_end() -> None:
    found = points_from(
        {"rec": 1.0, "new_a": 1.0, "new_b": 2.0}, {"rec": 1.0, "new_a": 2.0, "new_b": 0.5}
    )
    assert found == (Part("1 catch", 1.0), Part(OTHER, 3.0))


# ---------------------------------------------------------------------------- the routes


def _points(api: Any, player: str, week: int, status: int = 200) -> dict[str, Any]:
    response = api.get(f"{ROUTE}/players/{player}/weeks/{week}/points")
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    return body


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    install(fake_sleeper)
    _weeks(fake_sleeper)
    return fake_sleeper


def test_the_parts_add_up_to_every_week_the_view_shows(league: FakeSleeperAPI) -> None:
    with _api() as api:
        for player in ("fa", "theirs", "q1"):
            view = api.get(f"{ROUTE}/players/{player}", params=USER).json()
            for game in view["games"]:
                if game["points"] is None:
                    continue
                found = _points(api, player, game["week"])
                assert round(sum(p["points"] for p in found["parts"]), 2) == found["total"]
                assert found["total"] == game["points"]
                assert found["differs"] is False
        assert _points(api, "fa", 1)["parts"] == [{"what": "10 catches", "points": 10.0}]


@pytest.mark.parametrize("week", [5, 7, 12, 18])
def test_a_bye_a_missed_week_and_weeks_ahead_have_nothing(
    league: FakeSleeperAPI, week: int
) -> None:
    with _api() as api:
        found = _points(api, "fa", week)
    assert (found["parts"], found["total"]) == ([], None)


def test_a_week_outside_the_season_is_refused(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _points(api, "fa", 0, 422)
        _points(api, "fa", 19, 422)


def test_the_week_being_played_and_what_the_site_counts(league: FakeSleeperAPI) -> None:
    """Week 11 is on: the live rows, against the site's own matchup number."""

    def answer(request: httpx.Request) -> httpx.Response:
        week = int(request.url.path.rsplit("/", 1)[1])
        row = {"rec": 3.0, "pts_std": 0.0} if week == 11 else {"rec": 1.0, "pts_std": 0.0}
        return httpx.Response(
            200,
            json=[
                {
                    "player_id": "theirs",
                    "team": "BUF",
                    "stats": row,
                    "player": {"position": "RB", "team": "BUF"},
                }
            ],
        )

    league.router.get(url__regex=STATS).mock(side_effect=answer)
    with _api() as api:
        found = _points(api, "theirs", 11)
    assert found["parts"] == [{"what": "3 catches", "points": 3.0}]
    assert found["differs"] is (found["total"] != 3.0)


def test_an_espn_league_takes_its_own_rules(league: FakeSleeperAPI) -> None:
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        assert api.post(f"{ESPN}/waivers", json=_espn_body()).status_code == 200
        response = api.get(f"{ESPN}/players/8/weeks/1/points")
        unmatched = api.get(f"{ESPN}/players/1/weeks/1/points")
    assert response.status_code == 200, response.text
    assert response.json()["parts"] == [{"what": "10 catches", "points": 20.0}]
    assert (response.json()["total"], response.json()["differs"]) == (20.0, False)
    assert unmatched.json()["parts"] == []
