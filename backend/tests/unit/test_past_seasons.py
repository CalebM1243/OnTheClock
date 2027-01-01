"""Earlier seasons (issue #2076): what is read and kept, and what the player view is told.
The sample is Sleeper's real 2025 results for a few players, the whole season and each
week of it; everything else is made up."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.projections import (
    SleeperStatRow,
    league_table,
    played_scorer,
    result_points,
)
from ontheclock.api.player_seasons import NOT_READ, earlier_seasons
from ontheclock.api.turns import Turns
from ontheclock.config import Settings
from ontheclock.domain.models import ScoringSettings
from ontheclock.main import create_app
from ontheclock.waivers.past_seasons import PastSeason, PastSeasons, compact, unpacked
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import LEAGUE, ROUTE, install

SAMPLE = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "past_seasons" / "sample_2025.json").read_text()
)
HALF = ScoringSettings(points_per_reception=0.5)
BONUSES = ScoringSettings(
    raw={
        "pass_yd": 0.04,
        "pass_td": 6.0,
        "pass_int": -2.0,
        "rush_yd": 0.1,
        "rush_td": 6.0,
        "rec": 1.0,
        "rec_yd": 0.1,
        "rec_td": 6.0,
        "bonus_rec_te": 0.5,
        "bonus_rec_yd_100": 3.0,
        "bonus_pass_yd_300": 3.0,
        "fgm_50p": 5.0,
        "fgm_40_49": 4.0,
        "sack": 1.0,
        "int": 2.0,
        "pts_allow_14_20": 1.0,
    }
)


def _row(
    pid: str,
    catches: float = 10,
    *,
    pos: str = "WR",
    team: str | None = "KC",
    games: float = 10,
    rookie: int | None = 2018,
    **stats: float,
) -> dict[str, Any]:
    return {
        "player_id": pid,
        "team": team,
        "category": "stat",
        "stats": {"gp": games, "rec": catches, "rec_yd": 0.0, "pts_std": 0.0, **stats}
        if games
        else {},
        "player": {
            "position": pos,
            "team": team,
            "metadata": {} if rookie is None else {"rookie_year": str(rookie)},
        },
    }


def _season(year: int, *rows: dict[str, Any]) -> PastSeason:
    return unpacked(json.loads(json.dumps(compact(year, list(rows)))))


# ------------------------------------------------------------------------ the scoring


@pytest.mark.parametrize("scoring", [HALF, BONUSES])
def test_a_season_scores_what_its_weeks_do(scoring: ScoringSettings) -> None:
    season = _season(2025, *SAMPLE["season"])
    table = league_table(scoring)
    score = played_scorer(table)
    assert len(season.players) == len(SAMPLE["season"]) == 7
    for pid, player in season.players.items():
        weeks = [
            # Sleeper leaves a stat of 0 out, pts_std too (a defense's bad week).
            result_points(
                SleeperStatRow.model_validate(raw | {"stats": {"pts_std": 0.0} | raw["stats"]}),
                table,
            )
            or 0.0
            for week in SAMPLE["weeks"]
            for raw in week
            if raw["player_id"] == pid and raw["stats"].get("gp", 0) >= 1
        ]
        assert len(weeks) == round(season.stats(player)["gp"])
        assert score(season.stats(player)) == pytest.approx(math.fsum(weeks), abs=0.05), pid


# ------------------------------------------------------------------------- the answer


def _told(seasons: list[PastSeason], pid: str, clubs: dict[str, str | None] | None = None) -> Any:
    return earlier_seasons(seasons, pid, pid, HALF, 2026, {pid: "KC"} if clubs is None else clubs)


def test_each_season_newest_first_with_his_club_place_and_line() -> None:
    old = _season(2023, _row("a", 30, team="OAK"), _row("b", 40), _row("q", 90, pos="QB"))
    new = _season(2025, _row("a", 50, games=8), _row("b", 40))
    told = _told([new, old], "a")
    assert [
        (s.year, s.team, s.games, s.points, s.per_game, s.rank, s.ranked) for s in told.seasons
    ] == [(2025, "KC", 8, 25.0, 3.1, 1, 2), (2023, "LV", 10, 15.0, 1.5, 2, 2)]
    assert told.seasons[0].line == "50 rec, 0 yds"
    assert (told.missed, told.first_season, told.closed) == ([], False, None)


def test_a_year_missed_between_and_a_retired_player() -> None:
    held = [
        _season(2025, _row("z")),
        _season(2024, _row("a", games=0), _row("z")),
        _season(2023, _row("a"), _row("z")),
    ]
    assert _told(held, "a").missed == [2025, 2024]
    # No club now: only the years between seasons he played are said.
    assert _told(held, "a", {"a": None}).missed == []
    between = [_season(2025, _row("a")), held[1], held[2]]
    assert _told(between, "a", {}).missed == [2024]


def test_a_rookie_who_missed_his_first_year_and_one_who_is_new() -> None:
    held = [
        _season(2025, _row("a", rookie=2024), _row("new", games=0, rookie=2026)),
        _season(2024, _row("a", games=0, rookie=2024), _row("z")),
        _season(2023, _row("z")),
    ]
    assert _told(held, "a").missed == [2024]
    new = _told(held, "new")
    assert (new.seasons, new.first_season) == ([], True)
    # Sleeper lists him, no season does, and it gives no rookie year.
    assert _told(held, "late", {"late": "KC"}).first_season is True
    assert _told(held, "nobody", {}).first_season is False


def test_a_defense_and_a_kicker() -> None:
    season = _season(2025, *SAMPLE["season"])
    defense = _told([season], "DET")
    assert defense.seasons[0].line == "411 pts allowed, 49 sacks, 19 takeaways"
    kicker = next(p for p, v in season.players.items() if v.position == "K")
    assert "FG" in (_told([season], kicker).seasons[0].line or "")


def test_a_bonus_the_totals_dont_have_is_said() -> None:
    season = _season(2025, _row("a", bonus_rec_yd_100=2.0))
    paid = ScoringSettings(raw={"bonus_rec_yd_100": 3.0, "rec": 1.0})
    told = earlier_seasons([season], "a", "a", paid, 2026, {})
    assert (told.seasons[0].points, told.seasons[0].without_bonuses) == (16.0, False)
    unknown = ScoringSettings(raw={"bonus_pass_yd_300": 3.0, "rec": 1.0})
    assert earlier_seasons([season], "a", "a", unknown, 2026, {}).seasons[0].without_bonuses


def test_nothing_held_says_so() -> None:
    assert _told([], "a").closed == NOT_READ


# -------------------------------------------------------------------- reading, keeping


class Client:
    def __init__(self, season: str = "2026", fail: bool = False) -> None:
        self.season, self.fail = season, fail
        self.asked: list[int] = []

    async def get_raw_nfl_state(self) -> Any:
        return {"season": self.season, "season_type": "regular"}

    async def get_raw_season_stats(self, season: str) -> Any:
        self.asked.append(int(season))
        if self.fail:
            raise ValueError("no answer")
        return [_row("a"), _row("b")]


def _store(folder: Path | None, client: Client, least: int = 2) -> PastSeasons:
    return PastSeasons(folder, lambda: client, min_players=least, between=0)


async def test_the_last_five_finished_seasons_are_read_once(tmp_path: Path) -> None:
    client = Client()
    store = _store(tmp_path, client)
    assert await store.refresh()
    assert client.asked == [2025, 2024, 2023, 2022, 2021]  # never the one being played
    assert await store.refresh()
    assert len(client.asked) == 5

    again = Client()
    restarted = _store(tmp_path, again)
    restarted.load()
    assert [s.year for s in restarted.held()] == [2025, 2024, 2023, 2022, 2021]
    assert await restarted.refresh()
    assert again.asked == []


async def test_a_new_season_drops_the_oldest(tmp_path: Path) -> None:
    client = Client()
    store = _store(tmp_path, client)
    await store.refresh()
    client.season = "2027"
    await store.refresh()
    assert client.asked[5:] == [2026]
    assert [s.year for s in store.held()] == [2026, 2025, 2024, 2023, 2022]


async def test_a_broken_file_is_read_again_once(tmp_path: Path) -> None:
    await _store(tmp_path, Client()).refresh()
    (tmp_path / "past_seasons" / "2023.json").write_text('{"version": 1, "ye')
    (tmp_path / "past_seasons" / "2022.json").write_text(
        '{"version":1,"year":2022,"keys":[],"players":{"a":[null,null,null,[9,1]]},"rookies":{}}'
    )
    client = Client()
    store = _store(tmp_path, client)
    store.load()
    await store.refresh()
    await store.refresh()
    assert client.asked == [2023, 2022]


async def test_sleeper_failing_or_cut_off_keeps_nothing(tmp_path: Path) -> None:
    down = _store(tmp_path, Client(fail=True))
    assert not await down.refresh()
    short = _store(tmp_path, Client(), least=3)
    assert not await short.refresh()
    assert down.held() == short.held() == []
    assert not (tmp_path / "past_seasons").exists()
    assert not await PastSeasons(None, lambda: None).refresh()


# -------------------------------------------------------------------------- the routes


def _api() -> TestClient:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    app.state.past_seasons._held = {2025: _season(2025, _row("fa", 20), _row("q1", 5, pos="QB"))}
    return TestClient(app)


def test_a_sleeper_league_scores_in_its_own_rules(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)  # a point a catch
    with _api() as api:
        body = api.get(f"{ROUTE}/players/fa/seasons").json()
    assert body["seasons"][0]["points"] == 20.0
    assert body["seasons"][0]["perGame"] == 2.0


def test_sleeper_down_says_so(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.router.get(url__regex=rf".*/league/{LEAGUE}$").mock(
        return_value=httpx.Response(500)
    )
    with _api() as api:
        body = api.get(f"{ROUTE}/players/fa/seasons").json()
    assert body["seasons"] == []
    assert body["closed"]


def test_without_a_league_the_settings_asked_for_are_used(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    with _api() as api:
        half = api.get("/api/v1/players/fa/seasons").json()
        full = api.get("/api/v1/players/fa/seasons", params={"scoring": "ppr"}).json()
        odd = api.get("/api/v1/players/fa/seasons", params={"scoring": "x"})
    assert (half["seasons"][0]["points"], full["seasons"][0]["points"]) == (10.0, 20.0)
    assert odd.status_code == 422


def test_the_answer_waits_for_the_callers_turn(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    callers: list[str] = []
    real = Turns.run

    async def run(self: Turns, caller: str, work: Any, *args: Any) -> Any:
        callers.append(caller)
        return await real(self, caller, work, *args)

    monkeypatch.setattr(Turns, "run", run)
    with _api() as api:
        assert api.get("/api/v1/players/fa/seasons").status_code == 200
    assert len(callers) == 1


@pytest.mark.parametrize("pass_td", [4, 6])
def test_the_exact_address_the_page_builds_is_answered(pass_td: int) -> None:
    """``seasonsPath`` in ``player/EarlierSeasons.tsx`` (issue #2773)."""
    with _api() as api:
        answer = api.get(f"/api/v1/players/q1/seasons?scoring=ppr&passTd={pass_td}&tePremium=0")
    assert answer.status_code == 200, answer.text
    assert answer.json()["seasons"]


def test_six_point_passing_touchdowns_change_a_quarterbacks_total() -> None:
    thrown = _row("q1", 5, pos="QB")
    thrown["stats"]["pass_td"] = 3.0
    with _api() as api:
        api.app.state.past_seasons._held = {2025: _season(2025, thrown)}  # type: ignore[attr-defined]
        path = "/api/v1/players/q1/seasons?scoring=ppr&tePremium=0&passTd="
        four, six, five = (api.get(f"{path}{n}") for n in (4, 6, 5))
    totals = [a.json()["seasons"][0]["points"] for a in (four, six)]
    assert totals[1] - totals[0] == pytest.approx(6.0)
    assert five.status_code == 422
