"""Defenses and kickers four weeks ahead (issue #2204)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.api.streamers import _espn_holder
from ontheclock.backtest.scoring import league_scoring
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.main import create_app
from ontheclock.waivers.matchup import Candidate, Game, WeekLines, defense_points, picks
from ontheclock.waivers.streamers import streamers, weeks_shown
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import LEAGUE, ROUTE, install
from tests.unit.test_api_swap_espn import WAIVERS as ESPN_WAIVERS
from tests.unit.test_api_swap_espn import _body as espn_body

SUNDAY = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)
NOW = SUNDAY - timedelta(days=2)


def _row(player_id: str, team: str, position: str, points: float) -> dict[str, Any]:
    return {
        "player_id": player_id,
        "player": {"first_name": team, "last_name": player_id, "position": position, "team": team},
        "stats": {"gp": 1, "pts_std": points, "pts_ppr": points, "pts_half_ppr": points},
    }


def _rows(*given: dict[str, Any]) -> list[SleeperStatRow]:
    return [SleeperStatRow.model_validate(r) for r in given]


KC, BUF, NYJ = "KC", "BUF", "NYJ"
LINES = WeekLines(
    {
        KC: Game(10, 44, True, SUNDAY),
        BUF: Game(-10, 44, False, SUNDAY),
        NYJ: Game(None, None, True, SUNDAY),
    },
    NOW - timedelta(days=1),
)
GAMES = {
    11: [(BUF, KC, SUNDAY), ("MIA", NYJ, SUNDAY)],
    12: [(KC, NYJ, SUNDAY)],
    13: [],
}
PROJECTIONS = {
    11: _rows(_row(KC, KC, "DEF", 9), _row("k1", KC, "K", 7), _row("k2", KC, "K", 9)),
    12: _rows(_row(KC, KC, "DEF", 6), _row("k2", KC, "K", 8.5)),
}


def _grid(position: str = "DEF", week: int = 11) -> dict[str, Any]:
    found = streamers(position, week, LINES, GAMES, PROJECTIONS, league_scoring(0.0), NOW)
    return {row.team: row for row in found}


def test_every_club_has_a_row_and_this_week_and_three_more() -> None:
    grid = _grid()
    assert set(grid) == set(NFL_TEAMS)
    assert [c.week for c in grid[KC].cells] == [11, 12, 13, 14]
    assert weeks_shown(17) == (17, 18)
    assert weeks_shown(18) == (18,)


def test_a_defense_this_week_is_priced_from_the_line_and_later_from_sleeper() -> None:
    this, later, *_ = _grid()[KC].cells
    assert this.points == defense_points(10, 44, True)
    assert (this.opponent, this.home) == (BUF, True)
    assert (later.points, later.opponent, later.home) == (6, NYJ, False)
    assert _grid()[KC].opponent_total == 17


def test_a_bye_an_unknown_week_and_a_game_with_no_line() -> None:
    grid = _grid()
    assert grid["MIA"].cells[1].bye
    assert grid["MIA"].cells[1].points is None
    # No games read for week 13: unknown, not a bye.
    assert not grid[KC].cells[2].bye
    assert grid[KC].cells[2].opponent is None
    assert grid[NYJ].cells[0].points is None
    assert grid[NYJ].opponent_total is None


def test_a_club_that_has_played_says_so() -> None:
    found = streamers("DEF", 11, LINES, GAMES, {}, league_scoring(0.0), SUNDAY)
    assert {r.team for r in found if r.started} == {KC, BUF, NYJ}


def test_the_kicker_is_the_one_projected_highest_this_week() -> None:
    row = _grid("K")[KC]
    assert row.player_id == "k2"
    assert row.name == "KC k2"
    assert [c.points for c in row.cells[:2]] == [9, 8.5]
    assert _grid("K")["MIA"].player_id is None


def test_a_kicker_on_bye_is_named_from_a_later_week() -> None:
    later = {12: PROJECTIONS[12]}
    games = {11: [("MIA", NYJ, SUNDAY)], 12: GAMES[12]}
    found = streamers("K", 11, LINES, games, later, league_scoring(0.0), NOW)
    row = next(r for r in found if r.team == KC)
    assert (row.player_id, row.name) == ("k2", "KC k2")
    assert row.cells[0].bye
    assert row.cells[1].points == 8.5


def test_an_espn_kicker_is_found_by_name_and_a_defense_by_club() -> None:
    def player(player_id: str, name: str, position: Position) -> Any:
        return SimpleNamespace(player_id=player_id, name=name, position=position, team=KC)

    context: Any = SimpleNamespace(
        players={"9": player("9", "K.C. K-Two", Position.K), "-1": player("-1", "d", Position.DEF)},
        mine=frozenset({"9"}),
        owners={"-1": "The Rivals"},
    )
    row: Any = SimpleNamespace(team=KC, name="KC KTwo")
    assert _espn_holder(row, context, Position.K) == ("yours", None)
    assert _espn_holder(row, context, Position.DEF) == ("taken", "The Rivals")
    other: Any = SimpleNamespace(team=KC, name="Somebody Else")
    assert _espn_holder(other, context, Position.K) == (None, None)


def test_the_order_is_the_one_waivers_picks_from() -> None:
    """The first free defense in the grid is the one Waivers names for a team without."""
    teams = {
        team: Game(spread, 40 + spread % 3, spread % 2 == 0, SUNDAY)
        for spread, team in enumerate(sorted(NFL_TEAMS)[:20])
    }
    lines = WeekLines(teams, NOW)
    games = {11: [(a, b, SUNDAY) for a, b in zip(list(teams)[::2], list(teams)[1::2], strict=True)]}
    order = [
        row.team
        for row in streamers("DEF", 11, lines, games, {}, league_scoring(0.0), NOW)
        if row.cells[0].points is not None
    ]
    taken = set(order[:3])
    free = [Candidate(team, team) for team in teams if team not in taken]
    named = picks(lines, 1, [], free, NOW)
    assert named[0].add == next(team for team in order if team not in taken)


# ------------------------------------------------------------------------ the routes


class Lines:
    """Stands in for :class:`~ontheclock.waivers.matchup.GameLines`."""

    def now(self) -> datetime:
        return NOW

    async def byes(self, season: int) -> None:
        return None

    async def week(self, season: int, week: int) -> WeekLines:
        return LINES

    async def pairs(self, season: int, week: int) -> list[tuple[str, str, datetime]]:
        return GAMES.get(week, [])


def _app(**settings: Any) -> TestClient:
    given = {"environment": "test", "api_requests_per_minute": 100_000, **settings}
    api = TestClient(create_app(Settings(**given)))
    api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
    return api


ROWS = [_row(KC, KC, "DEF", 9), _row(BUF, BUF, "DEF", 5), _row("k2", KC, "K", 9)]


def _rows_without(team: str) -> list[dict[str, Any]]:
    return [row for row in ROWS if row["player"]["team"] != team]


def _with_defenses(sleeper: FakeSleeperAPI) -> None:
    install(sleeper)
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=ROWS)
        )
    info = sleeper.responses[f"/league/{LEAGUE}"]
    info["roster_positions"] = [*info["roster_positions"], "DEF", "K"]
    rosters = sleeper.responses[f"/league/{LEAGUE}/rosters"]
    rosters[0]["players"] = [*rosters[0]["players"], KC]
    rosters[1]["players"] = [*rosters[1]["players"], BUF]


def _by_team(body: dict[str, Any]) -> dict[str, Any]:
    return {row["team"]: row for row in body["rows"]}


def test_without_a_league(fake_sleeper: FakeSleeperAPI) -> None:
    _with_defenses(fake_sleeper)
    with _app() as api:
        response = api.get("/api/v1/streamers", params={"position": "K"})
        assert response.status_code == 200, response.text
        assert api.get("/api/v1/streamers", params={"position": "QB"}).status_code == 422
    body = response.json()
    assert body["week"] == 11
    assert body["weeks"] == [11, 12, 13, 14]
    assert body["scoring"] == "standard"
    assert len(body["rows"]) == 32
    assert _by_team(body)[KC]["holder"] is None


def test_a_sleeper_league_says_who_has_each(fake_sleeper: FakeSleeperAPI) -> None:
    _with_defenses(fake_sleeper)
    with _app() as api:
        response = api.get(f"{ROUTE}/streamers", params={"user": "me_user"})
        assert response.status_code == 200, response.text
    body = response.json()
    rows = _by_team(body)
    assert body["scoring"] == "league"
    assert rows[KC]["holder"] == "yours"
    assert (rows[BUF]["holder"], rows[BUF]["holderName"]) == ("taken", "The Rivals")


@pytest.mark.parametrize("spot", ["DEF", "K"])
def test_a_league_that_does_not_start_one_gets_no_grid_of_it(
    fake_sleeper: FakeSleeperAPI, spot: str
) -> None:
    _with_defenses(fake_sleeper)
    info = fake_sleeper.responses[f"/league/{LEAGUE}"]
    info["roster_positions"] = [p for p in info["roster_positions"] if p != spot]
    with _app() as api:
        body = api.get(f"{ROUTE}/streamers", params={"user": "me_user", "position": spot}).json()
    assert body["rows"] == []
    assert body["week"] == 11
    assert body["spots"] == [other for other in ("DEF", "K") if other != spot]


def test_a_club_on_bye_still_says_who_has_it(fake_sleeper: FakeSleeperAPI) -> None:
    _with_defenses(fake_sleeper)
    # No projection this week for my defense: its club is on bye.
    later = _rows_without(KC)
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        fake_sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(
                200, json=later if request.url.path.endswith("/11") else ROWS
            )
        )
    with _app() as api:
        body = api.get(f"{ROUTE}/streamers", params={"user": "me_user"}).json()
    assert _by_team(body)[KC]["holder"] == "yours"


def test_sleeper_down_leaves_the_line_numbers(fake_sleeper: FakeSleeperAPI) -> None:
    _with_defenses(fake_sleeper)
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        fake_sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            return_value=httpx.Response(500)
        )
    with _app() as api:
        response = api.get("/api/v1/streamers")
        assert response.status_code == 200, response.text
    body = response.json()
    assert body["projectionsRead"] is False
    cells = _by_team(body)[KC]["cells"]
    assert cells[0]["points"] is not None
    assert cells[1]["points"] is None


def test_signed_out_is_a_401() -> None:
    with _app(api_token=SecretStr("secret-token-0123456789")) as api:
        assert api.get("/api/v1/streamers").status_code == 401
        assert api.get(f"{ROUTE}/streamers?user=me_user").status_code == 401


def test_an_espn_league_read_and_not_read(fake_sleeper: FakeSleeperAPI) -> None:
    _with_defenses(fake_sleeper)
    with _app() as api:
        route = "/api/v1/espn/leagues/42/streamers"
        assert api.get(route).status_code == 404
        assert api.post(ESPN_WAIVERS, json=espn_body()).status_code == 200
        response = api.get(route)
        assert response.status_code == 200, response.text
    assert response.json()["scoring"] == "standard"


def _defense(team: str, allowed: float, yards: float, sacks: float = 0.0) -> dict[str, Any]:
    """A projected defense: Sleeper's own band stat beside the totals, as sent."""
    stats = {"gp": 1, "pts_allow": allowed, "yds_allow": yards, "sack": sacks}
    stats |= {"pts_allow_14_20": 1, "pts_std": sacks + 1.0}
    row = _row(team, team, "DEF", 0)
    return row | {"category": "proj", "week": 12, "stats": stats}


ESPN_BANDS = {89: 5.0, 90: 4.0, 91: 3.0, 92: 1.0, 121: 0.0, 122: 0.0, 123: -1.0, 124: -3.0,
              125: -5.0, 128: 5.0, 129: 3.0, 130: 2.0, 131: 0.0, 132: -1.0, 133: -3.0,
              134: -5.0, 135: -6.0, 136: -7.0}  # fmt: skip
"""ESPN's stock rules for points and yards allowed."""


@pytest.mark.parametrize(
    ("allowed", "yards", "sacks", "expected"),
    [
        (13.4, 290.0, 3.0, 3.0 + 3.0 + 2.0),  # 13 points: 7 to 13; 290 yards: 200 to 299
        (17.6, 310.2, 2.0, 2.0 + 0.0 + 0.0),  # 18: ESPN's own band, not Sleeper's 14 to 20
        (35.0, 420.0, 1.0, 1.0 - 3.0 - 3.0),  # 35: 35 to 45; 420 yards: 400 to 449
    ],
)
def test_an_espn_league_pays_its_own_bands(
    allowed: float, yards: float, sacks: float, expected: float
) -> None:
    rules = league_scoring(0.0, table={"sack": 1.0, "pts_allow_14_20": 1.0})
    rows = {12: _rows(_defense(KC, allowed, yards, sacks))}
    found = streamers("DEF", 11, LINES, GAMES, rows, rules, NOW, ESPN_BANDS)
    later = next(row for row in found if row.team == KC).cells[1]
    assert later.points == pytest.approx(expected)


def test_odd_bands_change_the_order_and_this_week_stays_the_lines() -> None:
    games = {11: [(BUF, KC, SUNDAY)], 12: [(BUF, KC, SUNDAY)]}
    rows = {12: _rows(_defense(KC, 13, 300), _defense(BUF, 24, 250))}
    rules = league_scoring(0.0, table={"sack": 1.0})
    odd = {122: 20.0}
    found = {r.team: r for r in streamers("DEF", 11, LINES, games, rows, rules, NOW, odd)}
    assert (found[BUF].cells[1].points, found[KC].cells[1].points) == (20.0, 0.0)
    assert found[KC].cells[0].points == _grid()[KC].cells[0].points


def test_an_espn_league_that_sent_its_rules_is_counted_by_them(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    _with_defenses(fake_sleeper)
    items = [{"statId": 86, "points": 1.0}, {"statId": 92, "points": 1.0}]
    with _app() as api:
        assert api.post(ESPN_WAIVERS, json=espn_body(scoringItems=items)).status_code == 200
        response = api.get("/api/v1/espn/leagues/42/streamers")
        assert response.status_code == 200, response.text
    assert response.json()["scoring"] == "league"
