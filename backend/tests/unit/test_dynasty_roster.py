"""``/sleeper/leagues/{id}/dynasty-roster``: a team's players at the Dynasty page's values,
their total and its place in the league."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.config import Settings
from ontheclock.dynasty.roster_value import age_at, format_of, shown
from ontheclock.dynasty.trade_value import TradeFormat
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

LEAGUE = "1180"
ME, PARTNER, RIVAL = "100000000000000001", "100000000000000002", "100000000000000003"
ONE_QB = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "BN"]
MINE = ["p3", "p10", "PHI", "p41"]


def _rows(count: int = 80) -> list[dict[str, Any]]:
    """The dynasty list: p0 first for 1 QB, last for superflex."""
    return [
        {
            "player_id": f"p{n}",
            "season": "2026",
            "stats": {"adp_dynasty_ppr": n + 1.0, "adp_dynasty_2qb": float(count - n)},
            "player": {
                "first_name": "P",
                "last_name": f"p{n}",
                "position": ("QB", "RB", "WR", "TE")[n % 4],
                "team": "KC",
            },
        }
        for n in range(count)
    ]


def _roster(
    number: int, owner: str | None, players: list[str] | None, **more: Any
) -> dict[str, Any]:
    return {"roster_id": number, "owner_id": owner, "players": players, **more}


@pytest.fixture
def sleeper(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=lambda request: httpx.Response(200, json=_rows())
    )
    _league(fake_sleeper)
    fake_sleeper.responses[f"/league/{LEAGUE}/rosters"] = [
        _roster(1, RIVAL, ["p0", "p1", "p2"]),
        _roster(2, ME, MINE, co_owners=[PARTNER]),
        _roster(3, None, None),
    ]
    for name, user_id in (("me_user", ME), ("partner", PARTNER), ("visitor", "9")):
        fake_sleeper.responses[f"/user/{name}"] = {"user_id": user_id, "username": name}
    return fake_sleeper


def _league(sleeper: FakeSleeperAPI, lineup: object = ONE_QB, kind: int = 2) -> None:
    sleeper.responses[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE,
        "season": "2026",
        "status": "pre_draft",
        "settings": {"type": kind},
        "roster_positions": lineup,
    }


def _get(user: str = "me_user") -> tuple[int, dict[str, Any], dict[str, dict[str, float]]]:
    """The answer, and the Dynasty page's own values by format."""
    settings = Settings(
        environment="test", api_requests_per_minute=100_000, advice_projections="sleeper"
    )
    with TestClient(create_app(settings)) as api:
        got = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/dynasty-roster?user={user}")
        page = {
            fmt: {
                p["playerId"]: p["value"]
                for p in api.get(f"/api/v1/dynasty/trade-values?format={fmt}").json()["players"]
            }
            for fmt in ("1qb", "sf")
        }
    return got.status_code, got.json(), page


@pytest.mark.parametrize(
    ("lineup", "fmt"),
    [(ONE_QB, "1qb"), ([*ONE_QB, "SUPER_FLEX"], "sf"), (["QB", *ONE_QB], "sf"), (None, "1qb")],
)
def test_the_values_are_the_dynasty_pages_for_the_leagues_format(
    sleeper: FakeSleeperAPI, lineup: object, fmt: str
) -> None:
    _league(sleeper, lineup)
    status, body, page = _get()
    assert (status, body["format"]) == (200, fmt)
    values = {p["playerId"]: p["value"] for p in body["players"]}
    assert values == {"PHI": None, **{p: page[fmt][p] for p in ("p3", "p10", "p41")}}
    assert body["total"] == sum(shown(v) for v in values.values() if v is not None)


def test_most_valuable_first_and_nobody_without_a_value_gets_a_nought(
    sleeper: FakeSleeperAPI,
) -> None:
    _, body, _ = _get()
    assert [p["playerId"] for p in body["players"]] == ["p3", "p10", "p41", "PHI"]
    assert body["players"][-1]["value"] is None
    assert body["players"][0]["name"] == "P p3"


def test_the_place_counts_every_team_and_sends_nobody_elses_players(
    sleeper: FakeSleeperAPI,
) -> None:
    _, body, _ = _get()
    assert (body["rank"], body["teams"]) == (2, 3)
    assert "p0" not in str(body)
    assert RIVAL not in str(body)


def test_a_co_owner_sees_the_same_team(sleeper: FakeSleeperAPI) -> None:
    assert _get("partner")[1] == _get("me_user")[1]


def test_ages_and_names_come_from_sleepers_player_list(
    sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
    from ontheclock.domain.enums import Position
    from ontheclock.sessions.espn_players import SleeperPlayerList

    held = {
        "p3": SleeperPlayer("p3", "P p3", Position.TE, "KC", birth_date=date(2000, 1, 1)),
        "PHI": SleeperPlayer("PHI", "Philadelphia Eagles", Position.DEF, "PHI"),
    }
    index = SleeperIndex(held.values())

    async def held_list(self: SleeperPlayerList) -> SleeperIndex:
        return index

    monkeypatch.setattr(SleeperPlayerList, "index", held_list)
    _, body, _ = _get()
    by_id = {p["playerId"]: p for p in body["players"]}
    assert by_id["p3"]["age"] >= 26
    assert (by_id["PHI"]["name"], by_id["PHI"]["position"]) == ("Philadelphia Eagles", "DEF")
    assert by_id["p10"]["age"] is None


@pytest.mark.parametrize("players", [None, []])
def test_a_team_without_players_has_nothing_to_show(
    sleeper: FakeSleeperAPI, players: list[str] | None
) -> None:
    sleeper.responses[f"/league/{LEAGUE}/rosters"] = [_roster(2, ME, players)]
    assert _get()[0] == 409


@pytest.mark.parametrize("kind", [0, 1, 3])
def test_only_a_dynasty_league_has_dynasty_values(sleeper: FakeSleeperAPI, kind: int) -> None:
    _league(sleeper, kind=kind)
    assert _get()[0] == 409


def test_a_user_without_a_team_and_reads_that_fail(sleeper: FakeSleeperAPI) -> None:
    assert _get("visitor")[0] == 404
    assert _get("nobody")[0] == 404
    assert _get("bad%20name")[0] == 422
    sleeper.broken[f"/league/{LEAGUE}/rosters"] = 500
    assert _get()[0] == 503


def test_an_age_is_whole_years_and_an_odd_birth_date_is_none() -> None:
    born = date(2000, 5, 12)
    assert age_at(born, date(2027, 5, 11)) == 26
    assert age_at(born, date(2027, 5, 12)) == 27
    assert age_at(date(2026, 1, 1), date(2027, 5, 12)) is None
    assert age_at(None, date(2027, 5, 12)) is None


def test_a_half_goes_up_as_the_pages_write_it() -> None:
    assert [shown(v) for v in (0.4, 0.5, 2.5, 12.4)] == [0, 1, 3, 12]
    assert format_of([]) is TradeFormat.ONE_QB
